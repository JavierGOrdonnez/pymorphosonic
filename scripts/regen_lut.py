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
parser.add_argument("--neuron", choices=["fh", "useg"], default="fh",
                    help="fh=FrankenhaeuserHuxleyNode (myelinated node) | "
                         "useg=SundtSegment (unmyelinated C-fibre segment)")
parser.add_argument("--golden", default="/validation/lookup-ref/FHnode_lookups_32nm_500kHz.pkl")
parser.add_argument("--out", required=True)
parser.add_argument("--amax-pa", type=float, default=3.5e6, help="extension ceiling (mode=extended)")
parser.add_argument("--n-extra", type=int, default=24, help="extra A nodes above golden max")
parser.add_argument("--mpi", action="store_true", help="multiprocess batch")
args = parser.parse_args()

from PySONIC.constants import DQ_LOOKUP  # noqa: E402
from PySONIC.core import NeuronalBilayerSonophore  # noqa: E402
from PySONIC.neurons import FrankenhaeuserHuxleyNode, SundtSegment  # noqa: E402
from PySONIC.utils import logger  # noqa: E402
from run_lookups import computeAStimLookup  # noqa: E402

import logging  # noqa: E402

logger.setLevel(logging.INFO)

_NEURONS = {"fh": (FrankenhaeuserHuxleyNode, "FHnode"),
            "useg": (SundtSegment, "SUseg")}
pneuron_cls, want_name = _NEURONS[args.neuron]
pneuron = pneuron_cls()
assert pneuron.name == want_name, f"unexpected neuron model {pneuron.name!r}"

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
print(f"mode={args.mode} a={a*1e9:.0f}nm f={f/1e3:.0f}kHz "
      f"A:{len(Aref)} Q:{len(Qref)} fs:{len(fsref)} -> {nruns} batch runs "
      f"(x{len(fsref)} fs sub-sim each)", flush=True)

lkp = computeAStimLookup(pneuron, np.array([a]), np.array([f]), Aref, fsref, Qref,
                        mpi=args.mpi, loglevel=logging.INFO)

os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
lkp.toPickle(args.out)
print("saved:", args.out, "| sha256:", __import__("hashlib").sha256(
    open(args.out, "rb").read()).hexdigest()[:16], flush=True)
