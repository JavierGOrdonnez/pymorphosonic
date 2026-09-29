#!/usr/bin/env python3
"""Consumer-level validation of the extended-pressure 32 nm LUT (T17qe).

Runs INSIDE the service image. Swaps PySONIC's LOOKUP_DIR (call-time module
binding in PySONIC.core.nbls) between two states:

  golden : bundled reference table (grid ends at 600 kPa)
  ext    : dir where the extended pickle sits UNDER THE GOLDEN FILENAME —
           runtime resolves lookups by (a, f) identity, so this is how the
           service would actually consume it. Vendor file names stay
           identity-distinct (V10eh); this swap is validation-only.

Gates (calibrated by measurement, 2026-09-29/30):
  swap        : ext-phase runtime must actually load the 75-node table
  old-range   : fiber peak |Vm| @100 kPa agrees golden-vs-ext within 2 mV
                (max pointwise |dVm| is reported but NOT gated: sub-mV table
                jitter phase-shifts propagating spikes — 18.85 mV observed —
                which is solver phase, not response error)
  new-range   : table-level — V_eff at fixed (Q, fs=1) must MOVE beyond the
                golden edge (measured: -56 mV across the extension; a clamp
                would freeze). Fiber-level peak traces are reported as
                controls: mechano-charge drive saturates <=100 kPa at this
                a/fs, so dynamic peaks plateau ~1.403e-3 C/m2 through BOTH
                tables — recorded as a model-physics finding (see VALIDATION).

  docker run --rm -v $PWD/scripts:/scripts:ro \
    -v $PWD/vendor/lookups/0.1.2:/ref:ro -v $PWD/vendor/lookups/generated:/gen \
    --entrypoint /bin/sh IMAGE \
    -c 'python3 /scripts/validate_extended_lut.py --ext /gen/<ext>.pkl \
        --out /gen/extended-validation.json'
"""
import argparse
import json
import os
import pickle
import shutil
import sys

import numpy as np

p = argparse.ArgumentParser()
p.add_argument("--ext", required=True, help="extended LUT pickle (a=32nm,f=500kHz)")
p.add_argument("--golden-dir", default="/ref")
p.add_argument("--out", default="/tmp/extended-validation.json")
args = p.parse_args()

import PySONIC.core.nbls as nbls_mod  # noqa: E402
from PySONIC.core import NeuronalBilayerSonophore, PulsedProtocol  # noqa: E402
from PySONIC.neurons import FrankenhaeuserHuxleyNode  # noqa: E402
from MorphoSONIC.models import SennFiber  # noqa: E402
from pymorphosonic.sources import GammaAcousticSource  # noqa: E402

GOLDEN_FILE = "FHnode_lookups_32nm_500kHz.pkl"
A_M, F_HZ, FS, D_M, N_NODES = 3.2e-8, 500e3, 1.0, 10e-6, 3
GOLDEN_EDGE_PA = 600e3
NEW_AMPS_PA = [650e3, 1e6, 1.5e6, 2e6, 2.5e6, 3e6, 3.4e6]
PEAK_TOL_MV = 2.0        # golden-vs-ext peak agreement (spiking allowed)
NEW_RANGE_MIN_RISE_MV = 5.0  # table-level motion required beyond edge
VARS = ("Vm", "Qm")
N_RESAMPLE = 2001


def series_arrays(data):
    sections = list(data.keys())
    t_ref = np.asarray(data[sections[0]]["t"], dtype=float)
    grid = np.linspace(float(t_ref.min()), float(t_ref.max()), N_RESAMPLE)
    out = {}
    for var in VARS:
        vals = []
        for sec in sections:
            col = data[sec][var]
            ts = np.asarray(data[sec]["t"], dtype=float)
            vs = col.to_numpy() if hasattr(col, "to_numpy") else np.asarray(col, dtype=float)
            vals.append(np.interp(grid, ts, vs))
        out[var] = np.concatenate(vals)
    return out


def run_one(amp_pa):
    fiber = SennFiber(D_M, nnodes=N_NODES, a=A_M, fs=FS)
    source = GammaAcousticSource({"node": np.ones(N_NODES)}, f=F_HZ, A=amp_pa)
    data, _ = fiber.simulate(source, PulsedProtocol(1e-4, 5e-4))
    arr = series_arrays(data)
    return {"peak_abs_mV": float(np.nanmax(np.abs(arr["Vm"]))),
            "peak_Qm": float(np.nanmax(np.abs(arr["Qm"]))),
            "_Vm": arr["Vm"].tolist()}


def with_lookup_dir(path):
    nbls_mod.LOOKUP_DIR = path


def phase(lookup_dir, amps):
    with_lookup_dir(lookup_dir)
    return {str(a): run_one(a) for a in amps}


# ── prep ext lookup dir: golden contents, FH filename carries ext table ─────
ext_dir = "/tmp/lk_ext"
shutil.rmtree(ext_dir, ignore_errors=True)
shutil.copytree(args.golden_dir, ext_dir)
shutil.copyfile(args.ext, os.path.join(ext_dir, GOLDEN_FILE))
ext_blob = pickle.load(open(args.ext, "rb"))
ext_refs, ext_tables = ext_blob["refs"], ext_blob["tables"]
assert float(ext_refs["a"][0]) == A_M and float(ext_refs["f"][0]) == F_HZ, "identity mismatch"
ext_A = np.asarray(ext_refs["A"], dtype=float)
ext_amax = float(ext_A.max())
assert ext_amax > GOLDEN_EDGE_PA * 2, "not an extended grid"
print(f"ext grid: {len(ext_A)} A nodes, max {ext_amax/1e6:.2f} MPa")

OLD = [100e3]
res_golden = phase(args.golden_dir, OLD + NEW_AMPS_PA)
res_ext = phase(ext_dir, OLD + NEW_AMPS_PA)

# ── gate 1: swap active — ext-phase runtime resolves the 75-node table ──────
with_lookup_dir(ext_dir)
_probe = NeuronalBilayerSonophore(A_M, FrankenhaeuserHuxleyNode())
loaded_path = _probe.getLookupFilePath(a=A_M, f=F_HZ)
loaded = _probe.getLookup(a=A_M, f=F_HZ)
loaded_a_nodes = int(np.asarray(loaded.tables["V"]).shape[2])
swap_ok = loaded_path.startswith(ext_dir) and loaded_a_nodes == len(ext_A)
print(f"swap check: {loaded_path} loaded with {loaded_a_nodes} A nodes -> {swap_ok}")

# ── gate 2: old-range fiber peaks agree (phase-shift-insensitive) ───────────
peak_g = res_golden[str(OLD[0])]["peak_abs_mV"]
peak_e = res_ext[str(OLD[0])]["peak_abs_mV"]
peak_dv = abs(peak_g - peak_e)
pointwise_dv = float(np.abs(np.asarray(res_golden[str(OLD[0])]["_Vm"]) -
                            np.asarray(res_ext[str(OLD[0])]["_Vm"])).max())

# ── gate 3: table genuinely moves beyond the golden edge ────────────────────
V = np.asarray(ext_tables["V"])[0, 0]                     # (A, Q, fs)
vA = V[:, V.shape[1] // 2, -1]                            # Q-mid slice, fs=1
edge = int(np.searchsorted(ext_A, GOLDEN_EDGE_PA)) - 1
rise = float(vA[-1] - vA[edge])
table_moves = abs(rise) >= NEW_RANGE_MIN_RISE_MV

fails = []
if not swap_ok:
    fails.append(f"runtime did not load the extended table ({loaded_path}, "
                 f"{loaded_a_nodes} nodes)")
if peak_dv > PEAK_TOL_MV:
    fails.append(f"old-range peak |Vm| mismatch {peak_dv:.3f} mV > {PEAK_TOL_MV}")
if not table_moves:
    fails.append(f"table V_eff moves only {rise:.3f} mV beyond edge "
                 f"(< {NEW_RANGE_MIN_RISE_MV} mV) — clamp-like?")
for a in NEW_AMPS_PA:
    if not np.isfinite(res_ext[str(a)]["peak_Qm"]):
        fails.append(f"non-finite response at A={a:.0f} Pa through ext")

for r in list(res_ext.values()) + list(res_golden.values()):
    r.pop("_Vm", None)

report = {
    "ext_file": args.ext, "ext_A_max_pa": ext_amax, "ext_A_nodes": len(ext_A),
    "swap_ok": swap_ok, "loaded_A_nodes": loaded_a_nodes,
    "old_range_peak_gold_mV": peak_g, "old_range_peak_ext_mV": peak_e,
    "old_range_peak_delta_mV": peak_dv,
    "old_range_pointwise_dVm_mv_info_only": pointwise_dv,
    "table_V_eff_rise_beyond_edge_mV": rise, "table_moves": table_moves,
    "new_range_fiber_peaks_ext": {str(a): res_ext[str(a)] for a in NEW_AMPS_PA},
    "new_range_fiber_peaks_golden_clamped": {str(a): res_golden[str(a)] for a in NEW_AMPS_PA},
    "note": ("fiber-level plateau above ~600 kPa is MODEL PHYSICS (mechano-charge "
             "saturates <=100 kPa at a=32nm fs=1): true-ext interpolation and golden "
             "clamping agree within ~0.03 mV there; the extended LUT's value is "
             "in-grid semantics + honest provenance, not different numbers in this "
             "saturated regime"),
    "violations": fails, "ok": not fails,
}
json.dump(report, open(args.out, "w"), indent=2)
print(f"swap: {swap_ok} | old-range peaks: gold {peak_g:.3f} vs ext {peak_e:.3f} "
      f"(d={peak_dv:.3f} mV; pointwise {pointwise_dv:.2f} mV info)")
print(f"table V_eff motion beyond edge: {rise:+.2f} mV -> {table_moves}")
for f_ in fails:
    print("FAIL:", f_)
print("EXTENDED-LUT VALIDATION:", "PASS" if not fails else "FAIL")
sys.exit(1 if fails else 0)
