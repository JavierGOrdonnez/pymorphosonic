#!/usr/bin/env python3
"""Regenerate SONIC lookup tables with the PINNED build stack (M6: T16wr/T17qe).

Runs INSIDE the service image (PySONIC/MorphoSONIC checkouts + nrnivmodl on
PYTHONPATH), e.g.:

  docker run --rm -v $PWD/scripts:/scripts -v $PWD/validation:/validation \
    -v $PWD/vendor-out:/out simcore/services/comp/pymorphosonic:0.2.0 \
    /bin/sh -c 'python3 /scripts/regen_lut.py --mode equiv32 --mpi \
                --out /out/FHnode_lookups_32nm_500kHz_regen.pkl'

Modes (grid sources, SPEC V13sb / V10eh):
  equiv32   : reference-identity grid READ FROM the golden pickle (a/f/A/Q/fs
              reproduced node-for-node) -> regenerate for grid-point comparison
              vs the bundled table. This is the V13sb pipeline-fidelity gate.
  extended  : same identity as golden but A grid = golden nodes UNION extra
              log nodes up to --amax-pa (default 3.5 MPa). Shared-node
              equivalence with golden is exact by construction of the grid;
              output file must carry an identity-distinct name (V10eh).
  gen16nm   : the LMS sweep grid (0 + 59 log nodes 0.1 kPa..3.5 MPa, 16 nm
              radius): ORIGINAL 16 nm tables are unreachable (dead archive
              symlinks, SPEC B6..), so this produces a fresh table.

--neuron mrg selects the MRGnode point neuron (base LUT of the MRG double
cable fibre); --neuron useg the SundtSegment (C-fibre).

Temperature (--celsius, default: the pinned model default 36.0): every
bundled table (goldens, _gen, _ext3500) is a 36 C table. PySONIC binds
T = celsius + CELSIUS_2_KELVIN at IMPORT time in core/pneuron.py, and the
per-gate Q10 rules (FH q10; MRG q10_mp/q10_h/q10_s) are evaluated at
instantiation — so a temperature imprint MUST set celsius AND T on the
class BEFORE instantiation, else the GHK/Nernst drives silently stay at
310.15 K. This script does exactly that and asserts the imprint. When the
requested celsius departs from the class default, the --out name must carry
a "<c>celsius"/"<c>C" token so the artifact is identity-distinct (V10eh).

The generator function is upstream run_lookups.computeAStimLookup from the
pinned checkout (/opt/pysonic-src/scripts) — same code that made the golden
tables; no numeric-stack deviation (V9np).
"""
import argparse
import os
import pickle
import sys

import numpy as np

sys.path.insert(0, "/opt/pysonic-src/scripts")  # pinned generator

parser = argparse.ArgumentParser()
parser.add_argument("--mode", choices=["equiv32", "extended", "gen16nm", "smoke"], required=True)
parser.add_argument("--neuron", choices=["fh", "useg", "mrg"], default="fh",
                    help="fh=FrankenhaeuserHuxleyNode (myelinated node) | "
                         "useg=SundtSegment (unmyelinated C-fibre segment) | "
                         "mrg=MRGNode (MRG myelinated node)")
parser.add_argument("--golden", default="/validation/lookup-ref/FHnode_lookups_32nm_500kHz.pkl")
parser.add_argument("--out", required=True)
parser.add_argument("--amax-pa", type=float, default=3.5e6, help="extension ceiling (mode=extended)")
parser.add_argument("--n-extra", type=int, default=24, help="extra A nodes above golden max")
parser.add_argument("--celsius", type=float, default=None,
                    help="simulation temperature (C); default = pinned model default (36.0). "
                         "Sets celsius AND the import-time-bound Kelvin T before instantiation "
                         "so the q10 rate rules and GHK drives both imprint. Non-default "
                         "values require a '<c>celsius'/'<c>C' token in --out (V10eh).")
parser.add_argument("--mpi", action="store_true", help="multiprocess batch")
args = parser.parse_args()

from PySONIC.constants import CELSIUS_2_KELVIN, DQ_LOOKUP  # noqa: E402
from PySONIC.core import NeuronalBilayerSonophore  # noqa: E402
from PySONIC.neurons import (  # noqa: E402
    FrankenhaeuserHuxleyNode,
    MRGNode,
    SundtSegment,
)
from PySONIC.utils import logger  # noqa: E402
from run_lookups import computeAStimLookup  # noqa: E402

import logging  # noqa: E402

logger.setLevel(logging.INFO)

_NEURONS = {"fh": (FrankenhaeuserHuxleyNode, "FHnode"),
            "useg": (SundtSegment, "SUseg"),
            "mrg": (MRGNode, "MRGnode")}
pneuron_cls, want_name = _NEURONS[args.neuron]

# ── temperature imprint (must precede instantiation: q10 rules run in __new__) ──
default_celsius = float(pneuron_cls.celsius)  # pinned class default (36.0)
if args.celsius is not None:
    if float(args.celsius) != default_celsius and args.mode != "smoke":
        tok = f"{args.celsius:g}"
        base = os.path.basename(args.out)
        if f"{tok}celsius" not in base and f"{tok}C" not in base:
            sys.exit(
                f"ERROR: --celsius {args.celsius} departs from the model default "
                f"({default_celsius:g}) — every bundled table is a {default_celsius:g} C "
                f"table, so the artifact MUST be identity-distinct (V10eh): include "
                f"'{tok}celsius' or '{tok}C' in the --out name ('{base}' has neither)")
    # T is bound at import time (core/pneuron.py: T = celsius + CELSIUS_2_KELVIN):
    # overriding celsius alone would leave GHK/Nernst drives at the import-time
    # temperature. Override BOTH on the subclass, then instantiate so that the
    # per-gate q10 rules (FH q10; MRG q10_mp/q10_h/q10_s) evaluate at the
    # requested temperature.
    pneuron_cls.celsius = float(args.celsius)
    pneuron_cls.T = float(args.celsius) + CELSIUS_2_KELVIN
pneuron = pneuron_cls()
assert pneuron.name == want_name, f"unexpected neuron model {pneuron.name!r}"
if args.celsius is not None:
    assert float(pneuron.celsius) == float(args.celsius), "celsius not imprinted"
    assert abs(pneuron.T - (float(args.celsius) + CELSIUS_2_KELVIN)) < 1e-9, \
        "Kelvin T not recomputed with celsius (import-time binding override failed)"
    q10s = {k: float(v) for k, v in vars(pneuron_cls).items() if k.startswith("q10")}
    assert q10s, f"no q10* rate rules found on {pneuron_cls.__name__}"
    print(f"temperature imprint: celsius={pneuron.celsius:g} "
          f"T={pneuron.T:.2f}K | " + ", ".join(f"{k}={v:.6g}" for k, v in sorted(q10s.items())),
          flush=True)

if args.mode == "smoke":
    # tiny calibration grid: 3 A x 3 Q x 2 fs — validates the whole chain fast
    a = 32e-9
    f = 500e3
    Aref = np.array([0.0, 100e3, 600e3])
    fsref = np.array([0.01, 1.0])
    qmid = (pneuron.Qbounds[0] + pneuron.Qbounds[1]) / 2
    Qref = np.arange(qmid - DQ_LOOKUP, qmid + 2 * DQ_LOOKUP, DQ_LOOKUP)
elif args.mode in ("equiv32", "extended"):
    with open(args.golden, "rb") as fp:
        refs = pickle.load(fp)["refs"]
    a, f = float(refs["a"][0]), float(refs["f"][0])
    Aref = np.asarray(refs["A"], dtype=float)
    fsref = np.asarray(refs["fs"], dtype=float)
    Qref = np.asarray(refs["Q"], dtype=float)
    if args.mode == "extended":
        assert Aref[-1] < args.amax_pa, "extension ceiling must exceed golden max"
        extra = np.logspace(np.log10(Aref[-1] * 1.05), np.log10(args.amax_pa), args.n_extra)
        Aref = np.unique(np.concatenate([Aref, extra]))
        assert np.all(np.isin(np.asarray(refs["A"], dtype=float), Aref)), "shared nodes lost"
else:  # gen16nm — LMS sweep grid
    a, f = 16e-9, 500e3
    Aref = np.insert(np.logspace(np.log10(100.0), np.log10(args.amax_pa), num=59), 0, 0.0)
    fsref = np.linspace(0.01, 1.0, 100)
    qmin, qmax = pneuron.Qbounds
    Qref = np.arange(qmin, qmax + DQ_LOOKUP, DQ_LOOKUP)

for name, arr in [("A", Aref), ("fs", fsref), ("Q", Qref)]:
    assert all(isinstance(x, float) for x in arr), f"{name} must be float-typed (upstream check)"

nruns = len(Aref) * len(Qref)
print(f"mode={args.mode} neuron={pneuron.name} celsius={pneuron.celsius:g} "
      f"T={pneuron.T:.2f}K a={a*1e9:.0f}nm f={f/1e3:.0f}kHz "
      f"A:{len(Aref)} Q:{len(Qref)} fs:{len(fsref)} -> {nruns} batch runs "
      f"(x{len(fsref)} fs sub-sim each)", flush=True)

lkp = computeAStimLookup(pneuron, np.array([a]), np.array([f]), Aref, fsref, Qref,
                        mpi=args.mpi, loglevel=logging.INFO)

os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
lkp.toPickle(args.out)
print("saved:", args.out, "| sha256:", __import__("hashlib").sha256(
    open(args.out, "rb").read()).hexdigest()[:16], flush=True)
