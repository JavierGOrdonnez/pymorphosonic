#!/usr/bin/env python3
"""In-image PARAMETRIC sweep (fs, sonophore radius a, frequency f, fibre D).

Companion of recruitment_sweep.py (which sweeps only amplitude A). Runs
INSIDE the helper image with the scientific stack; every run is validated
against the LUT grid it actually loads BEFORE simulating (same V5gr/V6mw
logic the service applies in src/pymorphosonic/lookup_guard.py, inlined here
because that package is not installed in this image).

Two golden table families ship in the image, both digest-verified against
vendor-manifest/lookups-0.1.2.sha256 (V11yv):

  FH/SUseg_lookups_32nm_500kHz.pkl : a=32 nm, f=500 kHz fixed;
                                     fs axis 0.01..1.00 (100 pts); A <= 600 kPa
  FH/SUseg_lookups_fs1.00.pkl      : a in {16,32,64} nm x f in {20k..4M} Hz
                                     (7 pts); fs = 1.0 only;      A <= 600 kPa

Routing (empirically verified by spying on the loader): MorphoSONIC selects
the table by the fibre's (a, f) identity; fs/A are interpolated inside the
selected table's grid. A request outside the selected table's fs x A grid is
refused here BEFORE the sim (V5gr), exactly like the service guard.

Sweeps (all gamma == 1 => A_node == A; protocol fixed 0.1 ms / 0.5 ms):
  fs-series : fs 0.05..1.0  x A {200,400} kPa        (a=32 nm, f=500 kHz)
  af-series : a {16,32,64} nm x f {20k,100k,500k,1M,2M,3M,4M} Hz
              at fs=1, A=400 kPa                     (identity grid)
  D-series  : fibre diameter (Myel 1..20 um, Unmyel 0.32..2 um)
              at a=32 nm, f=500 kHz, fs=1, A=400 kPa  (D is a model parameter,
              not a LUT axis)
  both models: Myel = SennFiber (3 nodes, D=10 um default),
               Unmyel = UnmyelinatedFiber (10 nodes, D=0.65 um default)

Usage (repo root):
  docker run --rm --entrypoint /bin/sh -v $PWD/validation:/v \
      -v $PWD/vendor-manifest:/vm:ro pymorphosonic-local:latest \
      -c 'python3 /v/visualization/param_sweep.py'
"""
import hashlib
import json
import pickle
import sys
from pathlib import Path

import numpy as np

VAL = Path("/v")
VM = Path("/vm")
OUT = VAL / "visualization" / "data"
LOOKUP_DIR = Path("/opt/PySONIC/PySONIC/lookups")

T_32NM = {"Myel": "FHnode_lookups_32nm_500kHz.pkl",
          "Unmyel": "SUseg_lookups_32nm_500kHz.pkl"}
T_FSMAX = {"Myel": "FHnode_lookups_fs1.00.pkl",
           "Unmyel": "SUseg_lookups_fs1.00.pkl"}
A32_F500K = (32e-9, 500e3)
TPULSE_S, TOFFSET_S = 1e-4, 5e-4  # same protocol as the T20wn fixtures

_REFS_CACHE = {}


def _golden_sha(name: str) -> str:
    for line in (VM / "lookups-0.1.2.sha256").read_text().splitlines():
        sha, _, f = line.partition("  ")
        if f.strip() == name:
            return sha
    raise SystemExit(f"no vendor-manifest digest for {name}")


def _route(model: str, a: float, f: float) -> Path:
    """Mirror the runtime's identity routing: (a, f) == 32 nm/500 kHz -> the
    dedicated table; anything else on the a x f grid -> the fs1.00 table."""
    fam = T_32NM if (a, f) == A32_F500K else T_FSMAX
    return LOOKUP_DIR / fam[model]


def _table(model: str, a: float, f: float) -> dict:
    path = _route(model, a, f)
    if not path.is_file():
        raise SystemExit(f"table missing in image: {path.name}")
    if path.name not in _REFS_CACHE:
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        want = _golden_sha(path.name)
        if sha != want:
            raise SystemExit(f"{path.name}: digest {sha[:16]} != manifest {want[:16]}")
        refs = pickle.loads(path.read_bytes())["refs"]
        ax = {k: np.asarray(refs[k], dtype=float) for k in ("a", "f", "A", "fs")}
        _REFS_CACHE[path.name] = (sha, ax)
    sha, ax = _REFS_CACHE[path.name]
    return {"file": path.name, "sha256": sha, "axes": ax,
            "domain_class": "reference"}


def _check_domain(table: dict, a: float, f: float, fs: float, amp_node_max: float):
    """V6mw identity + V5gr coverage against the table actually loaded."""
    ax = table["axes"]
    if not any(np.isclose(v, a) for v in ax["a"]):
        raise SystemExit(f"V6mw: a={a} not on grid of {table['file']}")
    if not any(np.isclose(v, f) for v in ax["f"]):
        raise SystemExit(f"V6mw: f={f} not on grid of {table['file']}")
    if not (ax["fs"].min() <= fs <= ax["fs"].max()):
        raise SystemExit(f"V5gr: fs={fs} outside [{ax['fs'].min()},{ax['fs'].max()}] "
                         f"of {table['file']}")
    if not (ax["A"].min() <= amp_node_max <= ax["A"].max()):
        raise SystemExit(f"V5gr: A_node={amp_node_max} outside "
                         f"[{ax['A'].min()},{ax['A'].max()}] of {table['file']}")


def _source_class():
    from MorphoSONIC.sources import AbstractAcousticSource, GammaSource

    class GammaAcousticSource(GammaSource, AbstractAcousticSource):
        def __init__(self, gamma_dict, f, A=None):
            GammaSource.__init__(self, gamma_dict, f=f)
            AbstractAcousticSource.__init__(self, f, A=A)

        def computeDistributedAmps(self, fiber):
            return {k: self.A * v for k, v in
                    GammaSource.computeDistributedAmps(self, fiber).items()}

    return GammaAcousticSource


def run_one(series, model, a, f, fs, amp, D, nnodes):
    from MorphoSONIC.models import SennFiber, UnmyelinatedFiber
    from PySONIC.core import PulsedProtocol

    Source = _source_class()
    table = _table(model, a, f)          # digest-verified identity route
    _check_domain(table, a, f, fs, amp)  # gamma=1 -> A_node = amp (V5gr)

    cls = SennFiber if model == "Myel" else UnmyelinatedFiber
    gd = {k: np.ones(len(v)) for k, v in
          cls(D, nnodes=nnodes, a=a, fs=fs).sections.items()}
    protocol = PulsedProtocol(TPULSE_S, TOFFSET_S)

    def attempt(dt):
        # fresh fiber per attempt: a failed adaptive run corrupts NEURON state
        fiber = cls(D, nnodes=nnodes, a=a, fs=fs)
        src = Source(gd, f=f, A=amp)
        return fiber.simulate(src, protocol, dt=dt)

    try:
        data, meta = attempt(None)
        dt_used = None
    except Exception as err:
        if "variable step integrator error" not in str(err):
            raise
        data, meta = attempt(1e-5)  # recorded workaround (repro_fig3.py)
        dt_used = 1e-5

    sections = list(data.keys())
    vm_max = [float(np.asarray(data[s]["Vm"].to_numpy(), float).max()) for s in sections]
    axes = table.pop("axes")
    return {
        "series": series, "model": model,
        "a_m": a, "f_hz": f, "fs": fs, "amplitude_pa": amp,
        "D_m": D, "nodes": nnodes,
        "vm_max_mv": vm_max, "vm_max_overall_mv": max(vm_max),
        "activation": int(max(vm_max) >= 0.0),
        "node_fraction_recruited": float(np.mean([v >= 0.0 for v in vm_max])),
        "dt_s": dt_used,
        "integration": "adaptive CVODE" if dt_used is None else "fixed-step 1e-5 s",
        "lookup": table,
        "axes_served": {"a": axes["a"].tolist(), "f": axes["f"].tolist(),
                        "fs_min": float(axes["fs"].min()),
                        "fs_max": float(axes["fs"].max()),
                        "A_max_pa": float(axes["A"].max())},
        "tcomp_s": float(meta.get("tcomp", float("nan"))),
    }


def _conditions():
    MY, UN = "Myel", "Unmyel"
    FIX = {MY: dict(D=10e-6, nn=3), UN: dict(D=0.65e-6, nn=10)}
    conds = []

    def add(series, model, a, f, fs, amp, D=None, nn=None):
        d = FIX[model]
        conds.append((series, model, a, f, fs, amp,
                      D if D is not None else d["D"],
                      nn if nn is not None else d["nn"]))

    # --- fs sweep (LUT axis; 32nm/500kHz family only) -----------------------
    for model in (MY, UN):
        for amp in (200e3, 400e3):
            for fs in [0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0]:
                add("fs", model, 32e-9, 500e3, fs, amp)

    # --- a x f identity sweep (fs1.00 family; 32nm/500k routes to its table)
    for model in (MY, UN):
        for a in (16e-9, 32e-9, 64e-9):
            for f in (20e3, 100e3, 500e3, 1e6, 2e6, 3e6, 4e6):
                add("af", model, a, f, 1.0, 400e3)

    # --- fibre diameter sweep (model parameter, not a LUT axis) ------------
    for D in (1e-6, 2e-6, 5e-6, 10e-6, 20e-6):
        add("D", MY, 32e-9, 500e3, 1.0, 400e3, D=D)
    for D in (0.32e-6, 0.5e-6, 0.65e-6, 1.0e-6, 2.0e-6):
        add("D", UN, 32e-9, 500e3, 1.0, 400e3, D=D)
    return conds


def _worker(cond):
    """One condition per pristine process (pool workers retire after each
    task): a failed adaptive NEURON run poisons global h.fcurrent() state and
    subsequent valid runs in the same process then crash (verified: the same
    conditions run fine — even adaptively — in a fresh process)."""
    try:
        return run_one(*cond)
    except (SystemExit, Exception) as err:  # domain refusal or crash: record
        kind = "refused" if isinstance(err, SystemExit) else "failed"
        return {"series": cond[0], "model": cond[1], "a_m": cond[2],
                "f_hz": cond[3], "fs": cond[4], "amplitude_pa": cond[5],
                "D_m": cond[6], "nodes": cond[7], kind: True,
                "error": str(err)[:300]}


def main() -> int:
    import multiprocessing as mp

    conds = _conditions()
    ctx = mp.get_context("spawn")
    nproc = min(16, mp.cpu_count(), len(conds))
    records = []
    with ctx.Pool(nproc, maxtasksperchild=1) as pool:
        for i, rec in enumerate(pool.imap_unordered(_worker, conds), 1):
            records.append(rec)
            hdr = (f"[{i:>3}/{len(conds)}] {rec['series']:2s} {rec['model']:6s} "
                   f"a={rec['a_m']*1e9:>4.0f}nm f={rec['f_hz']/1e3:>5.0f}kHz "
                   f"fs={rec['fs']:>4.2f} A={rec['amplitude_pa']/1e3:>4.0f}kPa "
                   f"D={rec['D_m']*1e6:>5.2f}um")
            if rec.get("failed") or rec.get("refused"):
                print(hdr + f" -> {'FAILED' if rec.get('failed') else 'REFUSED'} "
                      f"{rec['error'][:60]}", flush=True)
            else:
                print(hdr + f" -> act={rec['activation']} "
                      f"vmmax={rec['vm_max_overall_mv']:7.2f} mV dt={rec['dt_s']}",
                      flush=True)

    key = lambda r: (r["series"], r["model"], r["a_m"], r["f_hz"],
                     r["fs"], r["amplitude_pa"], r["D_m"])
    records.sort(key=key)

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "param_sweep.json").write_text(json.dumps({
        "protocol": {"tpulse_s": TPULSE_S, "toffset_s": TOFFSET_S},
        "gamma": "uniform 1.0 => A_node == amplitude_pa (max-drive condition; "
                 "real fields have gamma<=1, see the fiber173/bundle profiles)",
        "domain_policy": "every run checked against the grid of the table it "
                         "actually loads (V5gr/V6mw); amplitudes never exceed "
                         "the 600 kPa golden edge (V14br: no extrapolation). "
                         "Routing verified by loader spy: (a,f) identity picks "
                         "the file; fs is interpolated inside it.",
        "isolation": "one pristine process per condition (maxtasksperchild=1): "
                     "failed adaptive CVODE runs corrupt global NEURON state "
                     "for subsequent runs in the same process.",
        "runs": records,
    }, indent=1))
    print("wrote", len(records), "param runs to", OUT / "param_sweep.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
