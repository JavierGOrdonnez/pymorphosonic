#!/usr/bin/env python3
"""In-image PARAMETRIC sweep EXTENDED to 3 MPa (fs, D; a x f stays golden).

Runs INSIDE the helper image on the restored extended tables:
vendor/lookups/generated/*_ext3500.pkl (regenerated 2026-09-30, digests
d248faf9/e40e3a2e — verified on fetch against
vendor-manifest/lookups-generated-20260930.manifest.json, and previously
consumer-gated in validation/lut-equivalence/: in-grid agreement 0.010 mV
with the golden reference, V13sb).

Mechanism (validation-only swap, exactly scripts/validate_extended_lut.py):
PySONIC.core.nbls.LOOKUP_DIR is pointed at a directory holding the golden
tables plus the extended pickle written UNDER THE GOLDEN FILENAME — runtime
resolves lookups by (a, f) identity, so (32 nm, 500 kHz) picks the extended
75-node grid (A 0..3.5 MPa, fs 0.01..1.0). Vendor names stay identity-
distinct (V10eh). Any condition whose (a, f) routes to the fs1.00 family
(a != 32 nm or f != 500 kHz) has NO extended variant and is refused above
600 kPa (V5gr), which is exercised here on purpose.

Sweeps (gamma == 1 => A_node == A; protocol 0.1 ms / 0.5 ms):
  fs-ext   : fs {0.1..1.0} x A {1,2,3} MPa          (both models, 32 nm/500k)
  D-ext    : fibre D x A = 2 MPa                     (both models, 32 nm/500k)
  af-ext   : a=16 nm x fs x A {1,2,3} MPa            (FH gen16 ext table; the
             third LFS blob — pairs with fs-ext for the a-dependence at MPa)
  fsD-ext  : fs x every diameter, A = 2 MPa          (Myel a=32nm+16nm x D
             {1..20}um, Unmyel a=32nm x D {0.32..2}um — is the fs gate D-
             invariant under gamma=1?)
  refusal  : SUseg a=16nm / Myel a=64nm / f=1MHz above 600 kPa, A=4 MPa
             beyond the 3.5 MPa edge (identities with no extended table)

Isolation: one pristine process per condition (maxtasksperchild=1) — a
failed adaptive CVODE run corrupts global NEURON state for later runs.

Usage (repo root):
  docker run --rm --entrypoint /bin/sh -v $PWD/validation:/v \
      -v $PWD/vendor-manifest:/vm:ro -v $PWD/vendor/lookups/generated:/gen:ro \
      pymorphosonic-local:latest \
      -c 'python3 /v/visualization/param_sweep_ext.py'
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
VM = Path("/vm")
GEN = Path("/gen")
VGEN = Path("/vgen")
OUT = VAL / "visualization" / "data"
LOOKUP_DIR = Path("/opt/PySONIC/PySONIC/lookups")

# model -> (extended file in /gen, golden filename it swaps in)
EXT = {"Myel": ("FHnode_lookups_32nm_500kHz_ext3500.pkl",
                "FHnode_lookups_32nm_500kHz.pkl"),
       "Unmyel": ("SUseg_lookups_32nm_500kHz_ext3500.pkl",
                  "SUseg_lookups_32nm_500kHz.pkl")}
# a=16 nm @ 500 kHz has its own extended table (FH only; no SUseg 16nm ext).
# getLookupFileName builds the name literally from the request args, and the
# simulation requests (a, f, fs=None) -> FHnode_lookups_16nm_500kHz.pkl —
# which does not exist in the golden image (only a=16nm, f=20kHz is there),
# so the gen16 pickle is served under that exact name IN THE 16nm SWAP DIR
# ONLY; the golden dir and the 32nm swap dir stay untouched.
A16_F500K = (16e-9, 500e3)
EXT16 = {"Myel": ("FHnode_lookups_16nm_500kHz_gen.pkl",
                  "FHnode_lookups_16nm_500kHz.pkl")}
T_FSMAX = {"Myel": "FHnode_lookups_fs1.00.pkl",
           "Unmyel": "SUseg_lookups_fs1.00.pkl"}
A32_F500K = (32e-9, 500e3)
TPULSE_S, TOFFSET_S = 1e-4, 5e-4
# swap dirs live on the shared filesystem: parent builds them, spawn workers
# reuse and digest-verify the swapped file per task
SWAP_DIR = {"Myel": "/tmp/lk_ext_Myel", "Unmyel": "/tmp/lk_ext_Unmyel"}
SWAP_DIR16 = {"Myel": "/tmp/lk_ext16_Myel"}

_REFS_CACHE = {}


def _gen_sha(name: str) -> str:
    mani = json.loads((VGEN / "lookups-generated-20260930.manifest.json").read_text())
    for e in mani["entries"]:
        if e["file"] == name:
            return e["sha256"]
    raise SystemExit(f"no generated-manifest digest for {name}")


def _golden_sha(name: str) -> str:
    for line in (VM / "lookups-0.1.2.sha256").read_text().splitlines():
        sha, _, f = line.partition("  ")
        if f.strip() == name:
            return sha
    raise SystemExit(f"no vendor-manifest digest for {name}")


def _axes(path: Path):
    if path not in _REFS_CACHE:
        refs = pickle.loads(path.read_bytes())["refs"]
        _REFS_CACHE[path] = {k: np.asarray(refs[k], dtype=float)
                             for k in ("a", "f", "A", "fs")}
    return _REFS_CACHE[path]


def _prepare_swap_dirs() -> dict:
    """Digest-check /gen/<ext>.pkl, then build /tmp/lk_ext_<model>: golden
    table dir with the extended pickle under the golden filename."""
    info = {}
    for model, (gen_name, golden_name) in EXT.items():
        src = GEN / gen_name
        want = _gen_sha(gen_name)
        got = hashlib.sha256(src.read_bytes()).hexdigest()
        if got != want:
            raise SystemExit(f"{gen_name}: digest {got[:16]} != manifest {want[:16]}")
        d = Path(SWAP_DIR[model])
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(LOOKUP_DIR, d)  # golden bytes untouched in the image dir
        shutil.copyfile(src, d / golden_name)
        # getLookup2D resolves fs == 1.0 requests to the *_fs1.00 filename
        # (PySONIC nbls.py:258), so the ext table must cover BOTH names the
        # runtime may open. Overwriting only the identity name silently left
        # fs=1.0 runs on the clamped golden fs1.00 grid (<=600 kPa).
        shutil.copyfile(src, d / T_FSMAX[model])
        info[model] = {"dir": str(d), "ext_file": gen_name, "sha256": want,
                      "swapped_over": [golden_name, T_FSMAX[model]],
                      "ext_axes": _axes(src)}
    # swap-active proof: loader resolves the 75-node ext grid through the dir
    import PySONIC.core.nbls as nbls
    from PySONIC.neurons import FrankenhaeuserHuxleyNode, SundtSegment
    from PySONIC.core import NeuronalBilayerSonophore
    neurons = {"Myel": FrankenhaeuserHuxleyNode, "Unmyel": SundtSegment}
    for model, meta in info.items():
        nbls.LOOKUP_DIR = meta["dir"]
        probe = NeuronalBilayerSonophore(32e-9, neurons[model]())
        tab = probe.getLookup(a=32e-9, f=500e3)
        n_A = int(np.asarray(tab.tables["V"]).shape[2])
        tab1 = probe.getLookup(fs=1.0)  # the file opened at fs == 1.0
        n_A1 = int(np.asarray(tab1.tables["V"]).shape[2])
        meta["loaded_A_nodes"] = [n_A, n_A1]
        if n_A != len(meta["ext_axes"]["A"]) or n_A1 != len(meta["ext_axes"]["A"]):
            raise SystemExit(f"{model}: swap not active (fs<1 name {n_A} / "
                             f"fs=1 name {n_A1} A nodes, ext has "
                             f"{len(meta['ext_axes']['A'])})")
    nbls.LOOKUP_DIR = str(LOOKUP_DIR)
    # a=16 nm extended table (FH only): served under the exact name the
    # runtime requests for a (a, f, fs=None) lookup at (16nm, 500kHz)
    gen16, target16 = EXT16["Myel"]
    src16 = GEN / gen16
    want16 = _gen_sha(gen16)
    if hashlib.sha256(src16.read_bytes()).hexdigest() != want16:
        raise SystemExit(f"{gen16}: digest != manifest")
    d16 = Path(SWAP_DIR16["Myel"])
    shutil.rmtree(d16, ignore_errors=True)
    shutil.copytree(LOOKUP_DIR, d16)
    shutil.copyfile(src16, d16 / target16)
    shutil.copyfile(src16, d16 / T_FSMAX["Myel"])  # fs == 1.0 name too
    nbls.LOOKUP_DIR = str(d16)
    probe16 = NeuronalBilayerSonophore(16e-9, FrankenhaeuserHuxleyNode())
    n16 = int(np.asarray(probe16.getLookup(a=16e-9, f=500e3).tables["V"]).shape[2])
    n16fs1 = int(np.asarray(probe16.getLookup(fs=1.0).tables["V"]).shape[2])
    nbls.LOOKUP_DIR = str(LOOKUP_DIR)
    ax16 = _axes(src16)
    if n16 != len(ax16["A"]) or n16fs1 != len(ax16["A"]):
        raise SystemExit(f"16nm swap not active ({n16}/{n16fs1} A nodes, "
                         f"gen has {len(ax16['A'])})")
    info["Myel@16nm"] = {"dir": str(d16), "ext_file": gen16, "sha256": want16,
                        "swapped_over": [target16, T_FSMAX["Myel"]],
                        "loaded_A_nodes": [n16, n16fs1]}
    return info


def _table_info(model, a, f, ext):
    """Route by (a, f) identity; return table path/manifest digest/axes.
    Spawn workers use only module-level constants here (no parent globals)."""
    if ext and (a, f) == A32_F500K:
        gen_name, golden_name = EXT[model]
        d = Path(SWAP_DIR[model])
        if not d.is_dir():
            raise SystemExit(f"swap dir {d} missing (parent must prepare it)")
        return {"dir": str(d), "path": d / golden_name,
                "report": {"file": gen_name, "sha256": _gen_sha(gen_name),
                           "domain_class": "extended",
                           "note": f"served under golden name {golden_name} "
                                   "via LOOKUP_DIR swap (V10eh)"},
                "sha": _gen_sha(gen_name)}
    if ext and model in EXT16 and (a, f) == A16_F500K:
        gen_name, target = EXT16[model]
        d = Path(SWAP_DIR16[model])
        if not d.is_dir():
            raise SystemExit(f"swap dir {d} missing (parent must prepare it)")
        return {"dir": str(d), "path": d / target,
                "report": {"file": gen_name, "sha256": _gen_sha(gen_name),
                           "domain_class": "extended",
                           "note": f"served under {target} (the file the "
                                   "runtime resolves for 16nm/500kHz) via "
                                   "LOOKUP_DIR swap (V10eh)"},
                "sha": _gen_sha(gen_name)}
    name = ({"Myel": "FHnode_lookups_32nm_500kHz.pkl",
            "Unmyel": "SUseg_lookups_32nm_500kHz.pkl"}[model]
            if (a, f) == A32_F500K else T_FSMAX[model])
    return {"dir": str(LOOKUP_DIR), "path": LOOKUP_DIR / name,
            "report": {"file": name, "domain_class": "reference"},
            "sha": _golden_sha(name)}


def _check_domain(ax, a, f, fs, amp_node_max, fname):
    if not any(np.isclose(v, a) for v in ax["a"]):
        raise SystemExit(f"V6mw: a={a} not on grid of {fname}")
    if not any(np.isclose(v, f) for v in ax["f"]):
        raise SystemExit(f"V6mw: f={f} not on grid of {fname}")
    if not (ax["fs"].min() <= fs <= ax["fs"].max()):
        raise SystemExit(f"V5gr: fs={fs} outside [{ax['fs'].min()},{ax['fs'].max()}] of {fname}")
    if not (ax["A"].min() <= amp_node_max <= ax["A"].max()):
        raise SystemExit(f"V5gr: A_node={amp_node_max} outside "
                         f"[{ax['A'].min()},{ax['A'].max()}] of {fname}")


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


def run_one(series, model, a, f, fs, amp, D, nnodes, ext):
    import PySONIC.core.nbls as nbls
    from MorphoSONIC.models import SennFiber, UnmyelinatedFiber
    from PySONIC.core import PulsedProtocol

    Source = _source_class()
    route = _table_info(model, a, f, ext)
    nbls.LOOKUP_DIR = route["dir"]
    ax = _axes(route["path"])
    fname = route["report"]["file"]
    # the file the runtime actually opens (getLookup2D): fs == 1.0 ->
    # *_fs1.00.pkl, fs < 1 -> the (a, f) identity filename
    serve = T_FSMAX[model] if fs == 1.0 else Path(route["path"]).name
    if hashlib.sha256(route["path"].read_bytes()).hexdigest() != route["sha"]:
        raise SystemExit(f"{fname}: digest mismatch at load time")
    want_serve = (_golden_sha(serve)
                  if route["report"]["domain_class"] == "reference"
                  else route["sha"])
    if hashlib.sha256((Path(route["dir"]) / serve).read_bytes()).hexdigest() != want_serve:
        raise SystemExit(f"{serve}: served-file digest mismatch")
    _check_domain(ax, a, f, fs, amp, fname)  # gamma=1 -> A_node = amp (V5gr)

    cls = SennFiber if model == "Myel" else UnmyelinatedFiber
    gd = {k: np.ones(len(v)) for k, v in
          cls(D, nnodes=nnodes, a=a, fs=fs).sections.items()}
    protocol = PulsedProtocol(TPULSE_S, TOFFSET_S)

    def attempt(dt):  # fresh fiber per attempt (failed adaptive poisons state)
        fiber = cls(D, nnodes=nnodes, a=a, fs=fs)
        return fiber.simulate(Source(gd, f=f, A=amp), protocol, dt=dt)

    try:
        data, meta = attempt(None)
        dt_used = None
    except Exception as err:
        if "variable step integrator error" not in str(err):
            raise
        data, meta = attempt(1e-5)
        dt_used = 1e-5

    sections = list(data.keys())
    vm_max = [float(np.asarray(data[s]["Vm"].to_numpy(), float).max()) for s in sections]
    report = dict(route["report"], digest_verified=True, served_as=serve)
    return {
        "series": series, "model": model,
        "a_m": a, "f_hz": f, "fs": fs, "amplitude_pa": amp,
        "D_m": D, "nodes": nnodes,
        "vm_max_mv": vm_max, "vm_max_overall_mv": max(vm_max),
        "activation": int(max(vm_max) >= 0.0),
        "node_fraction_recruited": float(np.mean([v >= 0.0 for v in vm_max])),
        "dt_s": dt_used,
        "integration": "adaptive CVODE" if dt_used is None else "fixed-step 1e-5 s",
        "lookup": report,
        "axes_served": {"a": ax["a"].tolist(), "f": ax["f"].tolist(),
                        "fs_min": float(ax["fs"].min()),
                        "fs_max": float(ax["fs"].max()),
                        "A_max_pa": float(ax["A"].max())},
        "tcomp_s": float(meta.get("tcomp", float("nan"))),
    }


def _conditions():
    MY, UN = "Myel", "Unmyel"
    FIX = {MY: dict(D=10e-6, nn=3), UN: dict(D=0.65e-6, nn=10)}
    conds = []

    def add(series, model, a, f, fs, amp, D=None, nn=None, ext=True):
        d = FIX[model]
        conds.append((series, model, a, f, fs, amp,
                      D if D is not None else d["D"],
                      nn if nn is not None else d["nn"], ext))

    # --- fs extension to 3 MPa (ext table carries fs 0.01..1.0) -------------
    for model in (MY, UN):
        for amp in (1e6, 2e6, 3e6):
            for fs in [0.1, 0.2, 0.3, 0.5, 0.6, 0.8, 1.0]:
                add("fs-ext", model, 32e-9, 500e3, fs, amp)

    # --- D extension at 2 MPa -----------------------------------------------
    for D in (1e-6, 2e-6, 5e-6, 10e-6, 20e-6):
        add("D-ext", MY, 32e-9, 500e3, 1.0, 2e6, D=D)
    for D in (0.32e-6, 0.5e-6, 0.65e-6, 1.0e-6, 2.0e-6):
        add("D-ext", UN, 32e-9, 500e3, 1.0, 2e6, D=D)

    # --- a-comparison: a=16 nm x fs at 1/2/3 MPa (extended gen16 table) ----
    # paired against the fs-ext a=32 nm runs above (same fs grid, same amps)
    for amp in (1e6, 2e6, 3e6):
        for fs in [0.1, 0.2, 0.3, 0.5, 0.6, 0.8, 1.0]:
            add("af-ext", MY, 16e-9, 500e3, fs, amp)

    # --- full a x D x fs grid at 1/2/3 MPa: does the fs gate move with D? ---
    # Myel gets both radii (ext3500 + gen16); SUseg has no 16nm ext table, so
    # Unmyel runs a=32 only. Same D sets as D-ext. Points already covered by
    # fs-ext / af-ext / D-ext are re-run here on purpose: identical config =
    # identical bytes in and out, so overlaps double as a reproducibility check.
    DSET = {MY: (1e-6, 2e-6, 5e-6, 10e-6, 20e-6),
            UN: (0.32e-6, 0.5e-6, 0.65e-6, 1.0e-6, 2.0e-6)}
    for model in (MY, UN):
        a_list = (32e-9, 16e-9) if model == MY else (32e-9,)
        for a in a_list:
            for D in DSET[model]:
                for amp in (1e6, 2e6, 3e6):
                    for fs in [0.1, 0.2, 0.3, 0.5, 0.6, 0.8, 1.0]:
                        add("fsD-ext", model, a, 500e3, fs, amp, D=D)

    # --- documented refusals (domain policy must hold here too) -------------
    add("refusal", UN, 16e-9, 500e3, 1.0, 2e6)   # SUseg: NO 16nm extended table
    add("refusal", MY, 64e-9, 500e3, 1.0, 2e6)   # a=64nm: no extended table exists
    add("refusal", MY, 32e-9, 1e6, 1.0, 2e6)     # f=1MHz : no extended variant
    add("refusal", MY, 32e-9, 500e3, 1.0, 4e6)   # A=4MPa : beyond 3.5 MPa edge
    return conds


def _worker(cond):
    try:
        return run_one(*cond)
    except (SystemExit, Exception) as err:
        kind = "refused" if isinstance(err, SystemExit) else "failed"
        return {"series": cond[0], "model": cond[1], "a_m": cond[2],
                "f_hz": cond[3], "fs": cond[4], "amplitude_pa": cond[5],
                "D_m": cond[6], "nodes": cond[7], "ext": cond[8], kind: True,
                "error": str(err)[:300]}


def main() -> int:
    swap = _prepare_swap_dirs()
    conds = _conditions()
    ctx = mp.get_context("spawn")
    nproc = min(12, mp.cpu_count(), len(conds))
    records = []
    with ctx.Pool(nproc, maxtasksperchild=1) as pool:
        for i, rec in enumerate(pool.imap_unordered(_worker, conds), 1):
            records.append(rec)
            hdr = (f"[{i:>3}/{len(conds)}] {rec['series']:7s} {rec['model']:6s} "
                   f"fs={rec['fs']:>4.2f} A={rec['amplitude_pa']/1e6:>4.2f}MPa "
                   f"D={rec['D_m']*1e6:>5.2f}um")
            if rec.get("failed") or rec.get("refused"):
                print(hdr + f" -> {'FAILED' if rec.get('failed') else 'REFUSED'} "
                      f"{rec['error'][:70]}", flush=True)
            else:
                print(hdr + f" -> act={rec['activation']} "
                      f"vmmax={rec['vm_max_overall_mv']:7.2f} mV dt={rec['dt_s']}",
                      flush=True)

    records.sort(key=lambda r: (r["series"], r["model"], r["amplitude_pa"],
                                r["fs"], r["D_m"]))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "param_sweep_ext.json").write_text(json.dumps({
        "protocol": {"tpulse_s": TPULSE_S, "toffset_s": TOFFSET_S},
        "tables": {m: {k: (v.tolist() if isinstance(v, np.ndarray) else v)
                       for k, v in meta.items() if k != "ext_axes"}
                   for m, meta in swap.items()},
        "domain_policy": "32 nm/500 kHz conditions load the extended grid "
                         "(A 0..3.5 MPa) via the validation-only golden-name "
                         "swap; every run digest-checked then grid-checked "
                         "(V5gr/V6mw). a/f outside that identity has NO "
                         "extended variant: >600 kPa refusals recorded "
                         "(series=refusal). Extended tables consumer-gated "
                         "vs golden at 0.010 mV in-grid "
                         "(validation/lut-equivalence/).",
        "isolation": "one pristine process per condition (maxtasksperchild=1).",
        "runs": records,
    }, indent=1, default=str))
    ok = sum(1 for r in records if not r.get("failed") and not r.get("refused"))
    print("wrote", len(records), "ext runs to", OUT / "param_sweep_ext.json",
          f"({ok} ok)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
