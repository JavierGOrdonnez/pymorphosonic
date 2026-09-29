#!/usr/bin/env python3
"""Consumer-level validation of the extended-pressure 32 nm LUT (T17qe).

Runs INSIDE the service image. Swaps PySONIC's LOOKUP_DIR between two states:

  golden : the bundled reference table (grid ends at 600 kPa)
  ext    : a directory with the extended table installed UNDER THE GOLDEN
           FILENAME (identity by a/f is what runtime resolves — the extended
           pickle keeps refs a=32nm/f=500kHz; V10eh keeps the *vendor* file
           names distinct, this swap is validation-only, never a bundle)

then simulates the same uniform-drive SennFiber (probe_lut_clamp pattern):

  old-range  : A=100 kPa golden vs ext must agree (max |dVm| on common grid)
  new-range  : A in (600 kPa, 3.5 MPa] through ext must RESPOND monotonically
               (peak |Qm| grows with A) — the B1up silent-saturation pathology
               must not exist inside the extended grid.

  docker run --rm -v $PWD/scripts:/scripts:ro \
    -v $PWD/vendor/lookups/0.1.2:/ref:ro -v $PWD/vendor/lookups/generated:/gen:ro \
    --entrypoint /bin/sh IMAGE \
    -c 'python3 /scripts/validate_extended_lut.py --ext /gen/<ext>.pkl \
        --out /gen/extended-validation.json'   # mount writable for --out
"""
import argparse
import json
import os
import shutil
import sys

import numpy as np

p = argparse.ArgumentParser()
p.add_argument("--ext", required=True, help="extended LUT pickle (a=32nm,f=500kHz)")
p.add_argument("--golden-dir", default="/ref")
p.add_argument("--out", default="/tmp/extended-validation.json")
args = p.parse_args()

import PySONIC.core.nbls as nbls_mod  # noqa: E402
from PySONIC.core import PulsedProtocol  # noqa: E402
from MorphoSONIC.models import SennFiber  # noqa: E402
from pymorphosonic.sources import GammaAcousticSource  # noqa: E402

GOLDEN_FILE = "FHnode_lookups_32nm_500kHz.pkl"
A_M, F_HZ, FS, D_M, N_NODES = 3.2e-8, 500e3, 1.0, 10e-6, 3
GOLDEN_EDGE_PA = 600e3
NEW_AMPS_PA = [650e3, 1e6, 1.5e6, 2e6, 2.5e6, 3e6, 3.4e6]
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


# --- ext lookup dir: golden dir contents, FH filename carries ext content ---
ext_dir = "/tmp/lk_ext"
shutil.rmtree(ext_dir, ignore_errors=True)
shutil.copytree(args.golden_dir, ext_dir)
shutil.copyfile(args.ext, os.path.join(ext_dir, GOLDEN_FILE))
import pickle  # noqa: E402

ext_refs = pickle.load(open(args.ext, "rb"))["refs"]
assert float(ext_refs["a"][0]) == A_M and float(ext_refs["f"][0]) == F_HZ, "identity mismatch"
ext_amax = float(np.asarray(ext_refs["A"]).max())
assert ext_amax > GOLDEN_EDGE_PA * 2, "not an extended grid"
print(f"ext table A max: {ext_amax/1e6:.2f} MPa; installed at runtime path as {GOLDEN_FILE}")

OLD = [100e3]
res_golden = phase(args.golden_dir, OLD + NEW_AMPS_PA)
res_ext = phase(ext_dir, OLD + NEW_AMPS_PA)

old_dv = float(np.abs(np.asarray(res_golden[str(OLD[0])]["_Vm"]) -
                      np.asarray(res_ext[str(OLD[0])]["_Vm"])).max())
qm_new = [res_ext[str(a)]["peak_Qm"] for a in NEW_AMPS_PA]
qm_old = [res_golden[str(a)]["peak_Qm"] for a in NEW_AMPS_PA]  # the B1up plateau reference
dq = np.diff(qm_new)
qm_span = max(qm_new) - min(qm_new)
mono = bool((dq >= -1e-3 * max(1.0, qm_span)).all())
responds = qm_span > 0.05 * abs(qm_new[0])  # must meaningfully grow, not plateau

fails = []
if old_dv > 0.5:
    fails.append(f"old-range drift {old_dv:.3f} mV > 0.5 mV")
if not mono:
    fails.append(f"new-range peak_Qm non-monotonic through ext: {dq.tolist()}")
if not responds:
    fails.append(f"new-range response does not grow through ext (span {qm_span:.3g})"
                 " — silent-saturation pathology inside grid?")
for r in res_ext.values():
    r.pop("_Vm", None)
for r in res_golden.values():
    r.pop("_Vm", None)

report = {
    "ext_file": args.ext, "ext_A_max_pa": ext_amax,
    "old_range_dVm_mv": old_dv,
    "new_range_peak_Qm_ext": dict(zip([str(a) for a in NEW_AMPS_PA], qm_new)),
    "new_range_peak_Qm_golden_clamped": dict(zip([str(a) for a in NEW_AMPS_PA], qm_old)),
    "monotone_in_ext": mono, "responds_in_ext": responds,
    "raw_ext": res_ext, "raw_golden": res_golden,
    "violations": fails, "ok": not fails,
}
json.dump(report, open(args.out, "w"), indent=2)
print(f"old-range |dVm| @100kPa: {old_dv:.4f} mV")
print("new-range peak_Qm (ext):    ", [round(q, 4) for q in qm_new])
print("new-range peak_Qm (golden): ", [round(q, 4) for q in qm_old])
for f_ in fails:
    print("FAIL:", f_)
print("EXTENDED-LUT VALIDATION:", "PASS" if not fails else "FAIL")
sys.exit(1 if fails else 0)
