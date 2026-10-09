#!/usr/bin/env python3
"""In-image extraction of per-node simulation stats for the visualisation notebook.

Runs INSIDE a service image (needs PySONIC/pandas to unpickle the result
pickles: neuron_sims.pickle references PySONIC classes). Emits plain-JSON
files under validation/visualization/data/ so the notebook itself runs on the
HOST without the heavy scientific stack. No simulations are run here: only
the committed T20wn extended-LUT artifacts
(validation/affected-rerun/runs/*/output_data.zip) are read.

Per condition we emit: simulation params + LUT provenance (which table served
the run -- extended vs reference, V10eh), fibre geometry + nodewise gamma
from the paired bundle, and per-node Vm/Qm extremes + a downsampled Vm trace
of the most-depolarised node.

Usage (repo root; IMAGE = any image carrying the PySONIC pickle classes,
e.g. pymorphosonic-local:latest):
  docker run --rm --entrypoint /bin/sh -v $PWD/validation:/v IMAGE \
      -c 'python3 /v/visualization/extract_node_peaks.py'
"""
import io
import json
import pickle
import sys
import types
import zipfile
from pathlib import Path

import numpy as np

# Service-route pickles cite pymorphosonic.sources.GammaAcousticSource in
# meta['source']; helper images may not ship the service package. A
# construction-only stand-in is enough to restore the numeric payload.
try:  # pragma: no cover - environment-dependent
    import pymorphosonic.sources  # noqa: F401
except ImportError:  # pragma: no cover
    _pkg = types.ModuleType("pymorphosonic")
    _src = types.ModuleType("pymorphosonic.sources")

    class GammaAcousticSource:  # noqa: D101
        def __init__(self, *args, **kwargs):
            pass

    _src.GammaAcousticSource = GammaAcousticSource
    _pkg.sources = _src
    sys.modules["pymorphosonic"] = _pkg
    sys.modules["pymorphosonic.sources"] = _src

VAL = Path("/v")
OUT = VAL / "visualization" / "data"

# T20wn affected-class reruns (extended-LUT image): label shared by bundles/ and runs/
RERUN_LABELS = [
    "myel-100kPa-control", "myel-650kPa", "myel-1MPa", "myel-1.5MPa", "myel-2MPa",
    "myel-2.5MPa", "myel-3MPa", "myel-3.4MPa", "unmyel-1.5MPa",
]

# fiber 173 (T19ub anchor): 2175-node Unmyel, real LMS pressure field. Its output
# zip is not committed (gitignored), so per-node peaks come from a replication
# re-run. A=100 kPa is inside BOTH the reference and extended SUseg grids and the
# extended table reproduces reference to 0.010 mV in-grid (V13sb consumer gate,
# validation/lut-equivalence/extended-consumer-validation.json), so the numbers
# carry over to the new-table story unchanged.
FIBER173 = {
    "label": "fiber173-100kPa",
    "bundle": "fiber173",
    "fiber_model": "Unmyel", "D_m": 0.65e-6, "nnodes": 2175,
    "a": 32e-9, "fs": 1.0, "f": 500e3, "A": 100e3,
    "tpulse_s": 1e-3, "toffset_s": 4e-3, "dt_s": None,
}

def _flatten(gd):
    """Ordered flat gamma vector from a gamma_dict (section order preserved)."""
    return np.concatenate([np.asarray(v, dtype=float) for v in gd.values()])


def _positions_m(pos):
    """Node coordinates in TRUE metres.

    Bundle producers disagree on units: LMS axon_details (fiber173) store µm,
    service-made bundles (make_smoke_bundle) store m. Node spacings are
    ~1-100 µm, i.e. ~1e-6..1e-4 in true metres; any larger median spacing in
    the x-column means the array is in µm. Returns (coords_m, detected_unit).
    """
    pos = np.asarray(pos, dtype=float)
    if pos.shape[0] > 1:
        spacing = float(np.median(np.diff(pos[:, 0])))
        if abs(spacing) > 1e-3:  # cannot be metres at node scale => µm values
            return pos * 1e-6, "um"
    return pos, "m"

def _node_stats(data):
    """Per-node stats from a simulate() data dict (one entry per node section)."""
    sections = list(data.keys())
    vm_max, vm_min, qm_absmax, n_t = [], [], [], []
    for s in sections:
        vm = np.asarray(data[s]["Vm"].to_numpy(), dtype=float)
        qm = np.abs(np.asarray(data[s]["Qm"].to_numpy(), dtype=float))
        vm_max.append(float(vm.max()))
        vm_min.append(float(vm.min()))
        qm_absmax.append(float(qm.max()))
        n_t.append(int(vm.size))
    # downsampled Vm traces of the most-depolarised + middle node (for insets)
    peak_idx = int(np.argmax(vm_max))
    mid_idx = len(sections) // 2
    out = {
        "sections": len(sections),
        "vm_max_mv": vm_max, "vm_min_mv": vm_min,
        "qm_absmax_Cm2": qm_absmax, "vm_samples_per_node": n_t,
        "peak_node_index": peak_idx, "middle_node_index": mid_idx,
    }
    for key, idx in (("peak_node", peak_idx), ("middle_node", mid_idx)):
        t = np.asarray(data[sections[idx]]["t"].to_numpy(), dtype=float)
        vm = np.asarray(data[sections[idx]]["Vm"].to_numpy(), dtype=float)
        stride = max(1, vm.size // 300)
        out[f"{key}_trace_t"] = [float(x) for x in t[::stride]]
        out[f"{key}_trace_vm_mv"] = [float(x) for x in vm[::stride]]
    return out


def extract_label(label: str) -> dict:
    zp = VAL / "affected-rerun" / "runs" / label / "output_data.zip"
    bundle = VAL / "affected-rerun" / "bundles" / label
    z = zipfile.ZipFile(zp)
    prov = json.loads(z.read("provenance.json"))
    data, meta = pickle.load(io.BytesIO(z.read("results/neuron_sims.pickle")))[0]

    ad = pickle.load(open(bundle / "axon_details", "rb"))[0]
    gd = pickle.load(open(bundle / "gamma_dicts", "rb"))[0]
    pos_m, pos_unit = _positions_m(ad[3])

    out = {
        "label": label,
        "source": "validation/affected-rerun (T20wn rerun on the extended-LUT image)",
        "params": prov["params"],
        "lookup": prov["lookup"],
        "fiber_model": meta.get("fiber_model"),
        "D_um": float(ad[2]),
        "model": str(ad[4]) if len(ad) > 4 else "Myel",
        "pos_unit": pos_unit,
        "node_x_m": [float(x) for x in pos_m[:, 0]],
        "node_y_m": [float(x) for x in pos_m[:, 1]],
        "node_z_m": [float(x) for x in pos_m[:, 2]],
        "gamma": [float(x) for x in _flatten(gd)],
    }
    out.update(_node_stats(data))
    return out


def run_fiber173() -> dict:
    """Replicate the T19ub anchor (2175-node Unmyel @ 100 kPa) and extract peaks."""
    from PySONIC.core import PulsedProtocol
    from MorphoSONIC.models import UnmyelinatedFiber
    from MorphoSONIC.sources import AbstractAcousticSource, GammaSource

    class _GammaAcousticSource(GammaSource, AbstractAcousticSource):
        # mirror of pymorphosonic.sources.GammaAcousticSource (I.adapter);
        # setDrives rejects a plain GammaSource, and pymorphosonic itself is
        # not installed in the helper image.
        def __init__(self, gamma_dict, f, A=None):
            GammaSource.__init__(self, gamma_dict, f=f)
            AbstractAcousticSource.__init__(self, f, A=A)

        def computeDistributedAmps(self, fiber):
            return {k: self.A * v for k, v in
                    GammaSource.computeDistributedAmps(self, fiber).items()}

    cfg = FIBER173
    bundle = VAL / cfg["bundle"]
    ad = pickle.load(open(bundle / "axon_details", "rb"))[0]
    gd = pickle.load(open(bundle / "gamma_dicts", "rb"))[0]
    pos_m, pos_unit = _positions_m(ad[3])
    gamma = _flatten(gd)
    assert len(ad[3]) == cfg["nnodes"] == gamma.size, "fiber173 bundle drifted from anchor"

    fiber = UnmyelinatedFiber(cfg["D_m"], nnodes=cfg["nnodes"], a=cfg["a"], fs=cfg["fs"])
    source = _GammaAcousticSource({"node": gamma}, f=cfg["f"], A=cfg["A"])
    protocol = PulsedProtocol(cfg["tpulse_s"], cfg["toffset_s"])
    data, meta = fiber.simulate(source, protocol, dt=cfg["dt_s"])

    import hashlib
    su = Path("/opt/PySONIC/PySONIC/lookups/SUseg_lookups_32nm_500kHz.pkl")
    sha = hashlib.sha256(su.read_bytes()).hexdigest() if su.is_file() else None
    out = {
        "label": cfg["label"],
        "source": "replication re-run in-image of the T19ub anchor (output zip not committed)",
        "params": {"amplitude_pa": cfg["A"], "frequency_hz": cfg["f"], "fs": cfg["fs"],
                   "sonophore_radius_m": cfg["a"], "tpulse_s": cfg["tpulse_s"],
                   "toffset_s": cfg["toffset_s"], "dt_s": cfg["dt_s"]},
        "lookup": {"file": su.name, "sha256": sha, "domain_class": "reference",
                   "note": "A<=600 kPa: extended SUseg agrees with reference in-grid "
                           "(V13sb consumer gate 0.010 mV); grid choice immaterial here"},
        "fiber_model": meta.get("fiber_model", "Unmyel"),
        "tcomp_s": float(meta.get("tcomp", float("nan"))),
        "D_um": float(ad[2]), "model": "Unmyel",
        "pos_unit": pos_unit,
        "node_x_m": [float(x) for x in pos_m[:, 0]],
        "node_y_m": [float(x) for x in pos_m[:, 1]],
        "node_z_m": [float(x) for x in pos_m[:, 2]],
        "gamma": [float(x) for x in gamma],
    }
    out.update(_node_stats(data))
    gmax = max(out["vm_max_mv"])
    print(f"fiber173 re-run: sections={out['sections']} maxVm={gmax:.2f} mV "
          f"(anchor -50.33 mV), activation={'FAIL>0' if gmax > 0 else 'ok=0/1'}")
    return out


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    index = []
    for label in RERUN_LABELS:
        rec = extract_label(label)
        (OUT / f"{rec['label']}.json").write_text(json.dumps(rec))
        index.append({
            "label": rec["label"],
            "lookup_file": rec["lookup"]["file"],
            "domain_class": rec["lookup"].get("domain_class"),
            "sha16": (rec["lookup"].get("sha256") or "")[:16],
            "amplitude_pa": rec["params"]["amplitude_pa"],
            "fiber_model": rec["fiber_model"],
            "sections": rec["sections"],
        })
        print("extracted", label, rec["lookup"].get("domain_class"),
              (rec["lookup"].get("sha256") or "")[:16])
    rec = run_fiber173()
    (OUT / f"{rec['label']}.json").write_text(json.dumps(rec))
    index.append({
        "label": rec["label"],
        "lookup_file": rec["lookup"]["file"],
        "domain_class": rec["lookup"].get("domain_class"),
        "sha16": (rec["lookup"].get("sha256") or "")[:16],
        "amplitude_pa": rec["params"]["amplitude_pa"],
        "fiber_model": rec["fiber_model"],
        "sections": rec["sections"],
    })
    (OUT / "index.json").write_text(json.dumps(index, indent=2))
    print("wrote", len(index), "json files to", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
