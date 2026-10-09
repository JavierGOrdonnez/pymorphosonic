#!/usr/bin/env python3
"""In-image amplitude sweep for the recruitment curve (visualisation notebook).

Runs INSIDE a helper image carrying the scientific stack (e.g.
pymorphosonic-local:latest; the golden 32 nm tables' digests are re-checked
here against vendor-manifest to prove table identity before any run).

Domain policy (SPEC V5gr/V14br): the tables available in this image cover
A <= 600 kPa. This script NEVER drives beyond that edge -- points above
600 kPa must come from the committed extended-LUT service runs
(T20wn, validation/affected-rerun; table d248faf9/e40e3a2e), and in-grid
points are table-immaterial (V13sb consumer gate: extended reproduces
reference to 0.010 mV below the golden edge,
validation/lut-equivalence/extended-consumer-validation.json).

Conditions swept:
  myel-fixture   3-node SennFiber (T20wn geometry, gamma [0, .5, 1])
                 x = 10/25/50/75/200/400/600 kPa (threshold search; the
                 committed T20wn set already covers 100 kPa + 650 kPa..3.4 MPa)
  fiber173       2175-node UnmyelinatedFiber, real LMS field
                 x = 200/300/400/500/600 kPa (100 kPa anchor replication
                 already exists as fiber173-100kPa.json)

Emits validation/visualization/data/sweep.json (one record per run:
per-node vm peaks, activation, fraction recruited, table identity).

Usage (repo root):
  docker run --rm --entrypoint /bin/sh -v $PWD/validation:/v \
      -v $PWD/vendor-manifest:/vm:ro pymorphosonic-local:latest \
      -c 'python3 /v/visualization/recruitment_sweep.py'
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
TABLES = {
    "Myel": "FHnode_lookups_32nm_500kHz.pkl",
    "Unmyel": "SUseg_lookups_32nm_500kHz.pkl",
}
A_MAX_LOCAL = 600e3  # golden 32 nm grid edge (VALIDATION layer 2); never exceeded here


def _golden_sha(name: str) -> str:
    """Authoritative golden digest from the committed vendor manifest (V11yv)."""
    for line in (VM / "lookups-0.1.2.sha256").read_text().splitlines():
        sha, _, f = line.partition("  ")
        if f.strip() == name:
            return sha
    raise SystemExit(f"no vendor-manifest digest for {name}")


def _check_table(model: str) -> dict:
    path = LOOKUP_DIR / TABLES[model]
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    want = _golden_sha(TABLES[model])
    if sha != want:
        raise SystemExit(f"{path.name}: digest {sha[:16]} != manifest {want[:16]}")
    return {"file": path.name, "sha256": sha, "domain_class": "reference",
            "note": "golden reference grid (A<=600 kPa); extended table "
                    "agrees in-grid per V13sb consumer gate"}


def _source_class():
    from MorphoSONIC.sources import AbstractAcousticSource, GammaSource

    class GammaAcousticSource(GammaSource, AbstractAcousticSource):
        # mirror of pymorphosonic.sources.GammaAcousticSource (I.adapter)
        def __init__(self, gamma_dict, f, A=None):
            GammaSource.__init__(self, gamma_dict, f=f)
            AbstractAcousticSource.__init__(self, f, A=A)

        def computeDistributedAmps(self, fiber):
            return {k: self.A * v for k, v in
                    GammaSource.computeDistributedAmps(self, fiber).items()}

    return GammaAcousticSource


def _run_one(model: str, bundle: Path, amplitude_pa: float,
             fiber_kwargs: dict) -> dict:
    from PySONIC.core import PulsedProtocol

    if amplitude_pa > A_MAX_LOCAL:
        raise SystemExit(
            f"refusing A={amplitude_pa}: beyond golden grid (V5gr) -- use the "
            "extended-LUT service image for this point")
    manifest = json.loads((bundle / "manifest.json").read_text())["simulation"]
    ad = pickle.load(open(bundle / "axon_details", "rb"))[0]
    # service-boundary coercion (SPEC B4wq): GammaSource.gamma_range needs numpy
    gd = {k: np.asarray(v, dtype=float)
          for k, v in pickle.load(open(bundle / "gamma_dicts", "rb"))[0].items()}
    gamma = np.concatenate(list(gd.values()))
    nnodes = len(ad[3])
    assert gamma.size == nnodes, "V12xn node misalignment"

    lookup = _check_table(model)
    Source = _source_class()
    cls = fiber_kwargs["cls"]
    fiber = cls(fiber_kwargs["D_m"], nnodes=nnodes,
                a=manifest["sonophore_radius_m"], fs=manifest["fs"])
    source = Source(gd, f=manifest["frequency_hz"], A=amplitude_pa)
    protocol = PulsedProtocol(manifest["tpulse_s"], manifest["toffset_s"])
    # adaptive CVODE first; unmyelinated fibres hit recorded corrector failures
    # at strong drives -> fixed step dt=1e-5 (repro_fig3.py workaround)
    try:
        data, meta = fiber.simulate(source, protocol, dt=None)
        dt_used = None
    except RuntimeError as err:
        if "variable step integrator error" not in str(err):
            raise
        data, meta = fiber.simulate(source, protocol, dt=1e-5)
        dt_used = 1e-5

    sections = list(data.keys())
    vm_max = [float(np.asarray(data[s]["Vm"].to_numpy(), float).max()) for s in sections]
    activated = int(max(vm_max) >= 0.0)  # repo AP convention (evaluate_fiber173)
    return {
        "amplitude_pa": amplitude_pa,
        "fiber_model": model, "sections": len(list(data.keys())),
        "dt_s": dt_used,
        "integration": "adaptive CVODE" if dt_used is None else "fixed-step 1e-5 s",
        "vm_max_mv": vm_max,
        "activation": activated,
        "node_fraction_recruited": float(
            np.mean([v >= 0.0 for v in vm_max])),
        "lookup": lookup,
        "tcomp_s": float(meta.get("tcomp", float("nan"))),
        "origin": "local sweep (reference grid, in-domain)",
    }


def main() -> int:
    from MorphoSONIC.models import SennFiber, UnmyelinatedFiber

    sys.path.insert(0, str(VAL / "visualization"))
    OUT.mkdir(parents=True, exist_ok=True)

    records = []
    fixture = VAL / "affected-rerun" / "bundles" / "myel-100kPa-control"
    for amp in [10e3, 25e3, 50e3, 75e3, 200e3, 400e3, 600e3]:
        rec = _run_one("Myel", fixture, amp, {"cls": SennFiber, "D_m": 10e-6})
        rec.update(label="myel-fixture", bundle=str(fixture.relative_to(VAL)))
        records.append(rec)
        print(f"myel-fixture {amp/1e3:>6.0f} kPa -> act={rec['activation']} "
              f"frac={rec['node_fraction_recruited']:.2f} "
              f"vmmax={max(rec['vm_max_mv']):.1f} mV", flush=True)

    b173 = VAL / "fiber173"
    for amp in [200e3, 300e3, 400e3, 500e3, 600e3]:
        rec = _run_one("Unmyel", b173, amp, {"cls": UnmyelinatedFiber, "D_m": 0.65e-6})
        rec.update(label="fiber173", bundle="fiber173")
        records.append(rec)
        print(f"fiber173 {amp/1e3:>6.0f} kPa -> act={rec['activation']} "
              f"frac={rec['node_fraction_recruited']:.4f} "
              f"vmmax={max(rec['vm_max_mv']):.1f} mV", flush=True)

    (OUT / "sweep.json").write_text(json.dumps({
        "domain_policy": "local runs only <= 600 kPa (golden grid edge, V5gr); "
                         ">600 kPa points come from committed T20wn extended-LUT "
                         "service runs; in-grid extended==reference (V13sb, 0.010 mV)",
        "runs": records,
    }, indent=1))
    print("wrote", len(records), "sweep runs to", OUT / "sweep.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
