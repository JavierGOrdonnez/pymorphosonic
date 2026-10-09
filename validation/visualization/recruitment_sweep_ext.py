#!/usr/bin/env python3
"""fiber173 recruitment EXTENDED to 3 MPa on the restored extended LUT.

Same fiber/bundle as the golden-edge sweep (data/sweep.json): 2175-node
UnmyelinatedFiber, real LMS sonophore field (validation/fiber173 bundle,
a=32 nm, f=500 kHz, fs=1.0, protocol 1 ms / 4 ms). Above the 600 kPa golden
edge the runtime must consult the extended SUseg grid — this script drives
that path with the validation-only golden-name LOOKUP_DIR swap used in
scripts/validate_extended_lut.py and param_sweep_ext.py (V10eh: vendor names
stay identity-distinct; the swap is validation-only).

Tables: vendor/lookups/generated/SUseg_lookups_32nm_500kHz_ext3500.pkl
(sha256 e40e3a2e..., verified per task against
vendor-manifest/lookups-generated-20260930.manifest.json; consumer-gated
against the golden reference in validation/lut-equivalence/).

In-grid amplitudes (<=600 kPa) are NOT re-run here: V13sb says extended
reproduces the reference table to 0.010 mV in-grid, and those points already
exist in sweep.json.

Isolation: one pristine spawn process per amplitude (maxtasksperchild=1).

Usage (repo root):
  docker run --rm --entrypoint /bin/sh -v $PWD/validation:/v \
      -v $PWD/vendor-manifest:/vgen:ro -v $PWD/vendor/lookups/generated:/gen:ro \
      pymorphosonic-local:latest \
      -c 'python3 /v/visualization/recruitment_sweep_ext.py'
"""
import hashlib
import json
import multiprocessing as mp
import pickle
import shutil
import sys
from pathlib import Path

import numpy as np

VAL = Path("/v")
VGEN = Path("/vgen")
GEN = Path("/gen")
LOOKUP_DIR = Path("/opt/PySONIC/PySONIC/lookups")

EXT_FILE = "SUseg_lookups_32nm_500kHz_ext3500.pkl"
GOLDEN_NAME = "SUseg_lookups_32nm_500kHz.pkl"
# getLookup2D (nbls.py:258) opens the *_fs1.00 filename for fs == 1.0
# requests, which is what this bundle runs (manifest fs=1.0). The ext pickle
# must cover that name too, or the swap is inert for every task here.
FS100_NAME = "SUseg_lookups_fs1.00.pkl"
SERVED_NAME = FS100_NAME  # bundle fs == 1.0
SWAP_DIR = Path("/tmp/lk_ext_Unmyel")
AMPS_PA = [650e3, 1e6, 1.5e6, 2e6, 2.5e6, 3e6]
OUT = VAL / "visualization" / "data"


def _gen_sha(name):
    mani = json.loads((VGEN / "lookups-generated-20260930.manifest.json").read_text())
    for e in mani["entries"]:
        if e["file"] == name:
            return e["sha256"]
    raise SystemExit(f"no generated-manifest digest for {name}")


def _prepare_swap():
    src = GEN / EXT_FILE
    want = _gen_sha(EXT_FILE)
    if hashlib.sha256(src.read_bytes()).hexdigest() != want:
        raise SystemExit(f"{EXT_FILE}: digest != manifest")
    shutil.rmtree(SWAP_DIR, ignore_errors=True)
    shutil.copytree(LOOKUP_DIR, SWAP_DIR)  # golden bytes untouched in image dir
    shutil.copyfile(src, SWAP_DIR / GOLDEN_NAME)
    shutil.copyfile(src, SWAP_DIR / FS100_NAME)  # the fs == 1.0 path
    import PySONIC.core.nbls as nbls
    nbls.LOOKUP_DIR = str(SWAP_DIR)
    from PySONIC.core import NeuronalBilayerSonophore
    from PySONIC.neurons import SundtSegment
    nb = NeuronalBilayerSonophore(32e-9, SundtSegment())
    n_A = int(np.asarray(nb.getLookup(a=32e-9, f=500e3).tables["V"]).shape[2])
    n_1 = int(np.asarray(nb.getLookup(fs=1.0).tables["V"]).shape[2])
    nbls.LOOKUP_DIR = str(LOOKUP_DIR)
    if (n_A, n_1) != (75, 75):
        raise SystemExit(f"swap not active: loaded {n_A}/{n_1} A nodes, ext has 75")
    return want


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


def _run_one(bundle, amp_pa, want_sha):
    import PySONIC.core.nbls as nbls
    from MorphoSONIC.models import UnmyelinatedFiber
    from PySONIC.core import PulsedProtocol

    swapped = SWAP_DIR / SERVED_NAME  # fs == 1.0 -> the fs1.00 filename
    if hashlib.sha256(swapped.read_bytes()).hexdigest() != want_sha:
        raise SystemExit("swapped table digest mismatch at load time")
    refs = pickle.loads(swapped.read_bytes())["refs"]
    A_ax = np.asarray(refs["A"], float)
    nbls.LOOKUP_DIR = str(SWAP_DIR)

    manifest = json.loads((bundle / "manifest.json").read_text())["simulation"]
    ad = pickle.load(open(bundle / "axon_details", "rb"))[0]
    gd = {k: np.asarray(v, dtype=float)
          for k, v in pickle.load(open(bundle / "gamma_dicts", "rb"))[0].items()}
    gamma = np.concatenate([gd[k] for k in sorted(gd)])
    nnodes = len(ad[3])
    assert gamma.size == nnodes, "V12xn node misalignment"

    # V5gr against the table actually served: per-node A = amp * gamma <= edge
    amp_node_max = amp_pa * float(gamma.max())
    if not (A_ax.min() <= amp_node_max <= A_ax.max()):
        raise SystemExit(f"V5gr: A_node={amp_node_max:.3e} outside ext grid "
                         f"[{A_ax.min():.1e},{A_ax.max():.1e}]")

    Source = _source_class()
    fiber = UnmyelinatedFiber(0.65e-6, nnodes=nnodes,
                              a=manifest["sonophore_radius_m"],
                              fs=manifest["fs"])
    missing = set(fiber.sections) - set(gd)
    if missing:
        raise SystemExit(f"gamma_dicts missing groups: {sorted(missing)}")
    source = Source({k: gd[k] for k in fiber.sections},
                    f=manifest["frequency_hz"], A=amp_pa)
    protocol = PulsedProtocol(manifest["tpulse_s"], manifest["toffset_s"])
    try:
        data, meta = fiber.simulate(source, protocol, dt=None)
        dt_used = None
    except RuntimeError as err:
        if "variable step integrator error" not in str(err):
            raise
        data, meta = fiber.simulate(source, protocol, dt=1e-5)
        dt_used = 1e-5

    sections = list(data.keys())
    vm_max = [float(np.asarray(data[s]["Vm"].to_numpy(), float).max())
              for s in sections]
    return {
        "amplitude_pa": amp_pa, "fiber_model": "Unmyel",
        "sections": len(sections), "nodes": nnodes,
        "dt_s": dt_used,
        "integration": "adaptive CVODE" if dt_used is None else "fixed-step 1e-5 s",
        "vm_max_mv": vm_max,
        "activation": int(max(vm_max) >= 0.0),
        "node_fraction_recruited": float(np.mean([v >= 0.0 for v in vm_max])),
        "gamma_max": float(gamma.max()), "amp_node_max_pa": amp_node_max,
        "lookup": {"file": EXT_FILE, "sha256": want_sha,
                   "domain_class": "extended", "A_nodes": int(A_ax.size),
                   "served_as": SERVED_NAME,
                   "note": f"served under {SERVED_NAME} (the file getLookup2D "
                           "opens at fs == 1.0) via LOOKUP_DIR swap (V10eh)"},
        "tcomp_s": float(meta.get("tcomp", float("nan"))),
        "label": "fiber173", "bundle": "fiber173",
        "origin": "local sweep (extended grid, <=3 MPa)",
    }


def _worker(job):
    amp, want = job
    try:
        return _run_one(VAL / "fiber173", amp, want)
    except (SystemExit, Exception) as err:
        return {"amplitude_pa": amp, "label": "fiber173", "bundle": "fiber173",
                "failed": True, "error": str(err)[:300]}


def main() -> int:
    want_sha = _prepare_swap()
    ctx = mp.get_context("spawn")
    with ctx.Pool(min(3, len(AMPS_PA), mp.cpu_count()), maxtasksperchild=1) as pool:
        records = list(pool.imap(_worker, [(a, want_sha) for a in AMPS_PA]))
    records.sort(key=lambda r: r["amplitude_pa"])
    for r in records:
        if r.get("failed"):
            print(f"fiber173 {r['amplitude_pa']/1e3:>6.0f} kPa -> FAILED {r['error'][:80]}", flush=True)
        else:
            print(f"fiber173 {r['amplitude_pa']/1e3:>6.0f} kPa -> act={r['activation']} "
                  f"frac={r['node_fraction_recruited']:.4f} "
                  f"vmmax={max(r['vm_max_mv']):.1f} mV dt={r['dt_s']} "
                  f"t={r['tcomp_s']:.0f}s", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "sweep_ext.json").write_text(json.dumps({
        "domain_policy": "extended SUseg grid (A 0..3.5 MPa) via golden-name "
                         "LOOKUP_DIR swap; per-node A=amp*gamma checked against "
                         "the served grid before simulating (V5gr); digest "
                         "verified per task (V11yv/V14br). In-grid (<=600 kPa) "
                         "points live in sweep.json (V13sb: extended==reference "
                         "to 0.010 mV in-grid).",
        "isolation": "one pristine process per amplitude (maxtasksperchild=1).",
        "runs": records,
    }, indent=1))
    ok = sum(1 for r in records if not r.get("failed"))
    print("wrote", len(records), "fiber173 ext runs to", OUT / "sweep_ext.json",
          f"({ok} ok)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
