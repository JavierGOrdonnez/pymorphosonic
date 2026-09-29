"""Pre-simulation lookup-table (LUT) domain validation.

Implements SPEC V5gr (local drive inside LUT pressure grid), V6mw (LUT
identity matches fibre config) and V7fm (unmyelinated runs fail pre-sim if
their required LUT is absent/incompatible).

Pure python + the LUT manifest only: importable and testable without
PySONIC/NEURON installed. The expensive simulation must never start with an
out-of-domain coordinate — the pinned runtime's out-of-range behavior is not
assumed to be safe (SPEC V14br / R1xp).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Optional, Sequence

__all__ = [
    "LookupRangeError",
    "SimRequest",
    "find_lookup",
    "validate_drives",
    "validate_request",
]

# Relative tolerance for radius/frequency identity comparisons.
_REL_TOL = 1e-9


class LookupRangeError(ValueError):
    """Raised when a simulation request cannot be served by the bundled LUTs."""


@dataclass(frozen=True)
class SimRequest:
    """One simulation condition to validate against the LUT manifest."""

    fiber_model: str  # "Myel" (SennFiber) | "Unmyel" (UnmyelinatedFiber/Sundt)
    sonophore_radius_m: float
    frequency_hz: float
    fs: float  # sonophore coverage fraction, LUT axis
    amplitude_pa: float  # reference amplitude A
    gamma_min: float = 0.0  # nodewise relative pressure bounds (field shape)
    gamma_max: float = 1.0

    @property
    def amp_node_min(self) -> float:
        return self.amplitude_pa * self.gamma_min

    @property
    def amp_node_max(self) -> float:
        return self.amplitude_pa * self.gamma_max


def _close(a: float, b: float) -> bool:
    if a == b:
        return True
    scale = max(abs(a), abs(b))
    if scale == 0.0:
        return True
    return abs(a - b) / scale <= _REL_TOL


def _axis(entry: Mapping, name: str) -> Mapping:
    axes = entry.get("axes") or {}
    axis = axes.get(name)
    if not isinstance(axis, Mapping) or "min" not in axis or "max" not in axis:
        raise LookupRangeError(
            f"LUT manifest entry for '{entry.get('file', '?')}' lacks axis '{name}'"
        )
    return axis


def _a_span(entry: Mapping) -> tuple:
    axis = _axis(entry, "A_Pa")
    return float(axis["min"]), float(axis["max"])


def _covers(entry: Mapping, request: SimRequest) -> bool:
    """True if the request lies inside this table's fs + A_node grids."""
    fs_axis = _axis(entry, "fs")
    if request.fs < float(fs_axis["min"]) or request.fs > float(fs_axis["max"]):
        return False
    lo, hi = _a_span(entry)
    return request.amp_node_min >= lo and request.amp_node_max <= hi


def _identity_matches(entry: Mapping, request: SimRequest) -> bool:
    if request.fiber_model not in (entry.get("fiber_models") or []):
        return False
    if not _close(float(entry.get("sonophore_radius_m", -1.0)), request.sonophore_radius_m):
        return False
    return _close(float(entry.get("frequency_hz", -1.0)), request.frequency_hz)


def find_lookup(request: SimRequest, entries: Sequence[Mapping]) -> Optional[Mapping]:
    """Return the manifest entry serving this request, or None.

    Identity match requires: fibre model supported, sonophore radius equal,
    carrier frequency equal (SPEC C1/V6mw). Among identity-matched tables
    (e.g. reference-domain and extended-pressure variants of the same a/f,
    SPEC V10eh), the table must COVER the request (V5gr) and the tightest
    pressure domain wins — most conservative table choice, deterministic
    regardless of manifest order.
    """
    matched = [e for e in entries if _identity_matches(e, request)]
    covering = [e for e in matched if _covers(e, request)]
    if not covering:
        if not matched:
            return None
        # nothing serves the request: surface the WIDEST identity table so the
        # rejection diagnostic names the best achievable grid
        return max(matched, key=lambda e: _a_span(e)[1] - _a_span(e)[0])
    return min(covering, key=lambda e: _a_span(e)[1] - _a_span(e)[0])


def _describe(request: SimRequest) -> str:
    return (
        f"fiber_model={request.fiber_model} a={request.sonophore_radius_m!r}m "
        f"f_US={request.frequency_hz!r}Hz fs={request.fs!r} "
        f"A={request.amplitude_pa!r}Pa A_node=[{request.amp_node_min!r},{request.amp_node_max!r}]Pa"
    )


def validate_request(request: SimRequest, manifest: Mapping) -> Mapping:
    """Validate one request against a manifest dict; return the matched entry.

    Raises LookupRangeError with a diagnostic naming the condition and the
    offending axis. SPEC V5gr/V6mw/V7fm.
    """
    entries = manifest.get("entries") or []
    entry = find_lookup(request, entries)
    if entry is None:
        if request.fiber_model == "Unmyel":
            raise LookupRangeError(
                "unmyelinated lookup missing or model-incompatible in bundled manifest; "
                "SennFiber (FHnode) tables MUST NOT be assumed valid for Sundt cables "
                f"(SPEC V7fm). request: {_describe(request)}"
            )
        raise LookupRangeError(
            "no bundled lookup table matches the requested identity "
            f"(fiber model / sonophore radius / f_US). request: {_describe(request)}. "
            f"available: {[e.get('file') for e in entries]}"
        )

    fs_axis = _axis(entry, "fs")
    if request.fs < float(fs_axis["min"]) or request.fs > float(fs_axis["max"]):
        raise LookupRangeError(
            f"fs={request.fs!r} outside LUT fs axis [{fs_axis['min']},{fs_axis['max']}] "
            f"in table '{entry.get('file')}'. request: {_describe(request)}"
        )

    a_axis = _axis(entry, "A_Pa")
    lo, hi = float(a_axis["min"]), float(a_axis["max"])
    if request.amp_node_min < lo or request.amp_node_max > hi:
        raise LookupRangeError(
            f"local drive A_node=[{request.amp_node_min!r},{request.amp_node_max!r}]Pa "
            f"(A * gamma) exceeds LUT pressure grid [{lo},{hi}]Pa of table "
            f"'{entry.get('file')}'. Out-of-range simulation is rejected: the pinned "
            "runtime SILENTLY saturates past the grid edge (measured, SPEC R1xp/B1up). "
            f"request: {_describe(request)}"
        )
    return entry


def gamma_bounds(gamma_values: Iterable) -> tuple:
    """Return (min, max) over a flat iterable of gamma values."""
    lo = None
    hi = None
    seen = False
    for raw in gamma_values:
        v = float(raw)
        seen = True
        if lo is None or v < lo:
            lo = v
        if hi is None or v > hi:
            hi = v
    if not seen:
        raise LookupRangeError("empty gamma input")
    return lo, hi


def validate_drives(
    request_params: Mapping,
    manifest: Mapping,
    per_fiber_gamma: Sequence[Mapping[str, Sequence]],
) -> Mapping:
    """Validate a whole population before simulation.

    request_params: condition dict — sonophore_radius_m, frequency_hz, fs,
    amplitude_pa, plus fiber_model (scalar) or fiber_models (per-fibre list).
    per_fiber_gamma: list of dicts {section: gamma values} as fed to
    GammaAcousticSource. Returns the matched manifest entry (condition-wide
    identity). Raises LookupRangeError naming the first offending fibre.
    """
    if "fiber_models" in request_params:
        models = list(request_params["fiber_models"])
        if len(models) != len(per_fiber_gamma):
            raise LookupRangeError(
                f"fiber_models count {len(models)} != fibres {len(per_fiber_gamma)}"
            )
    else:
        models = [request_params.get("fiber_model", "Myel")] * len(per_fiber_gamma)

    matched_files = set()
    entry = None
    for idx, (model, gamma_dict) in enumerate(zip(models, per_fiber_gamma)):
        if not gamma_dict:
            raise LookupRangeError(f"fiber#{idx} has no gamma data")
        lo_all: Optional[float] = None
        hi_all: Optional[float] = None
        for section, values in gamma_dict.items():
            vals = list(values)
            if not vals:
                raise LookupRangeError(f"fiber#{idx} section='{section}' has empty gamma")
            lo, hi = gamma_bounds(vals)
            lo_all = lo if lo_all is None else min(lo_all, lo)
            hi_all = hi if hi_all is None else max(hi_all, hi)
        request = SimRequest(
            fiber_model=model,
            sonophore_radius_m=float(request_params["sonophore_radius_m"]),
            frequency_hz=float(request_params["frequency_hz"]),
            fs=float(request_params["fs"]),
            amplitude_pa=float(request_params["amplitude_pa"]),
            gamma_min=lo_all,
            gamma_max=hi_all,
        )
        try:
            entry = validate_request(request, manifest)
        except LookupRangeError as err:
            raise LookupRangeError(f"fiber#{idx}: {err}") from err
        matched_files.add(entry.get("file"))
    if entry is None:
        raise LookupRangeError("no fibres to validate")
    if len(matched_files) > 1:
        raise LookupRangeError(
            "mixed lookup identities within one run are not supported in this "
            f"version: {sorted(matched_files)}"
        )
    return entry
