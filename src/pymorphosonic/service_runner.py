"""Service-owned simulation route (SPEC C8, I.adapter, V5gr).

Activated when the input bundle contains manifest.json. Heavy MorphoSONIC/
NEURON imports happen inside run_service() so parameter handling stays unit-
testable on the host.
"""

from __future__ import annotations

import json
import pickle
import os
from pathlib import Path
from typing import Mapping

from .lookup_guard import LookupRangeError, validate_drives  # noqa: F401 (re-export)
from .runner import ServiceError

__all__ = ["params_from_manifest", "run_service"]

DEFAULT_LOOKUPS_MANIFEST = "/opt/pysonic-src/PySONIC/lookups/lookups-manifest.json"

_REQUIRED = ("sonophore_radius_m", "frequency_hz", "fs", "amplitude_pa", "tpulse_s", "toffset_s")


def params_from_manifest(manifest: Mapping, env: Mapping[str, str] | None = None) -> dict:
    """Extract + validate simulation params from bundle manifest.json (v1)."""
    env = env or {}
    raw = manifest.get("simulation") or {}
    missing = [k for k in _REQUIRED if k not in raw]
    if missing:
        raise ServiceError(f"manifest.json simulation block missing keys: {missing}")
    try:
        params = {k: float(raw[k]) for k in _REQUIRED}
    except (TypeError, ValueError) as err:
        raise ServiceError(f"manifest.json simulation params not numeric: {err}") from err
    params["dt_s"] = float(raw["dt_s"]) if raw.get("dt_s") not in (None, "") else None
    params["fiber_model"] = str(raw.get("fiber_model", "auto"))
    params["axon_file"] = str(raw.get("axon_file", "axon_details"))
    params["gamma_file"] = str(raw.get("gamma_file", "gamma_dicts"))
    if params["fs"] <= 0.0 or params["fs"] > 1.0:
        raise ServiceError(f"fs must be in (0,1]; got {params['fs']}")
    if params["amplitude_pa"] < 0:
        raise ServiceError("amplitude_pa must be >= 0")
    if params["tpulse_s"] <= 0:
        raise ServiceError("tpulse_s must be > 0")
    return params


def _load_pickle(path: Path):
    if not path.is_file():
        raise ServiceError(f"required bundle file missing: {path.name}")
    with path.open("rb") as fp:
        return pickle.load(fp)


def _coerce_gamma_arrays(gamma_dicts: list) -> list:
    """Normalize gamma members to numpy arrays at the service boundary.

    MorphoSONIC's GammaSource calls v.min() per section (numpy API); producers
    that pickle plain lists would otherwise crash deep inside simulate().
    """
    import numpy as np

    return [
        {section: np.asarray(values, dtype=float) for section, values in gd.items()}
        for gd in gamma_dicts
    ]


def _fiber_models(axon_details: list) -> list:
    models = []
    for idx, ad in enumerate(axon_details):
        if not isinstance(ad, (list, tuple)) or len(ad) < 4 or not isinstance(ad[3], (list, tuple)):
            raise ServiceError(f"axon_details[{idx}] malformed: expected [fascicle, spline, D_um, nodes, type]")
        models.append("Unmyel" if (len(ad) > 4 and ad[4] == "Unmyel") else "Myel")
    return models


def _check_node_alignment(axon_details: list, gamma_dicts: list) -> None:
    if len(axon_details) != len(gamma_dicts):
        raise ServiceError(
            f"axon_details ({len(axon_details)}) and gamma_dicts ({len(gamma_dicts)}) length differ"
        )
    for idx, (ad, gd) in enumerate(zip(axon_details, gamma_dicts)):
        nnodes = len(ad[3])
        total = sum(len(v) for v in gd.values())
        if total != nnodes:
            raise ServiceError(
                f"fiber#{idx}: gamma node count {total} != axon node count {nnodes} (V12xn)"
            )


def run_service(bundle: Path, results_dir: Path, params: dict) -> dict:
    """Run the service route; return the matched LUT manifest entry.

    Raises ServiceError/LookupRangeError before any expensive simulation when
    alignment or LUT domain checks fail.
    """
    bundle = Path(bundle)
    axon_details = _load_pickle(bundle / params["axon_file"])
    gamma_dicts = _coerce_gamma_arrays(_load_pickle(bundle / params["gamma_file"]))
    _check_node_alignment(axon_details, gamma_dicts)
    models = _fiber_models(axon_details)

    manifest_path = Path(os.environ.get("PYMORPHOSONIC_LOOKUPS_MANIFEST", DEFAULT_LOOKUPS_MANIFEST))
    if not manifest_path.is_file():
        raise ServiceError(
            f"bundled lookups manifest missing: {manifest_path}; the service image must "
            "ship lookups + manifest (SPEC C3/V11yv)"
        )
    lut_manifest = json.loads(manifest_path.read_text())

    auto = params["fiber_model"] == "auto"
    request_params = {
        "sonophore_radius_m": params["sonophore_radius_m"],
        "frequency_hz": params["frequency_hz"],
        "fs": params["fs"],
        "amplitude_pa": params["amplitude_pa"],
    }
    if auto:
        request_params["fiber_models"] = models
    else:
        request_params["fiber_model"] = params["fiber_model"]
    lookup_entry = validate_drives(request_params, lut_manifest, gamma_dicts)

    # ── heavy scientific stack: image-only ───────────────────────────────────
    from PySONIC.core import PulsedProtocol  # noqa: WPS433
    from MorphoSONIC.models import SennFiber, UnmyelinatedFiber  # noqa: WPS433

    from .sources import GammaAcousticSource  # noqa: WPS433

    protocol = PulsedProtocol(params["tpulse_s"], params["toffset_s"])
    results = []
    for idx, (ad, gamma_dict) in enumerate(zip(axon_details, gamma_dicts)):
        d_um, nnodes = float(ad[2]), len(ad[3])
        model = models[idx]
        if model == "Unmyel":
            fiber = UnmyelinatedFiber(d_um * 1e-6, nnodes=nnodes,
                                      a=params["sonophore_radius_m"], fs=params["fs"])
        else:
            fiber = SennFiber(d_um * 1e-6, nnodes=nnodes,
                              a=params["sonophore_radius_m"], fs=params["fs"])
        source = GammaAcousticSource(gamma_dict, f=params["frequency_hz"], A=params["amplitude_pa"])
        data, meta = fiber.simulate(source, protocol, dt=params["dt_s"])
        meta = dict(meta)
        meta["fiber_index"] = idx
        meta["fiber_model"] = model
        meta["service_lookup_sha256"] = lookup_entry.get("sha256")
        results.append((data, meta))

    out = Path(results_dir) / "neuron_sims.pickle"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as fp:
        pickle.dump(results, fp, protocol=4)
    return lookup_entry
