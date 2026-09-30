#!/usr/bin/env python3
"""T21km: reproduce the MorphoSONIC paper Figure-3 (FR vs PRF, myel+unmyel).

Runs INSIDE the service image. Conditions are the paper's own notebook
(/opt/morphosonic-src/notebooks/fiber models - firing rate analysis.ipynb):

  myel   : SennFiber(10 um, 21 nodes, a=32nm, fs=0.8), toffset 5 ms,
           ton 760 us,  50 PRF pts
  unmyel : UnmyelinatedFiber(0.8 um, fiberL=5 mm, a=32nm, fs=0.8), toffset 3 ms,
           ton 0.8/8/80 ms, 30 PRF pts each   (fiberL=5 mm = the old ctor
           default the notebook relied on, recovered from MorphoSONIC git
           history: single_cable.py `fiberD, nnodes=None, fiberL=5e-3`)
  drive  : GaussianAcousticSource(x0=0, sigma=fiber.length/10, 500 kHz,
           300 kPa); PulsedProtocol(tstim=9/PRF+ton, toffset, PRF, DC=ton*PRF)
  FR     : 1/mean ISI at the LAST node section (NaN if <2 spikes) — notebook
           FiringRate() convention, cell-by-cell.

Paper-fidelity bound: low-PRF points need ~10 s adaptive sims (tstim=9/PRF);
points with tstim > --max-tstim-s are SKIPPED and listed in the artifact
(bounded harness run; V14br honesty — nothing silently dropped).

Guard integration (V5gr/V6mw/V7fm/V10eh): every model preflights the REAL
lookup_guard against the image's bundled manifest; a 700 kPa self-check MUST
be rejected (guard armed). The picked reference-table entry (file + sha256)
is recorded per artifact, identity-distinct from any extended table.

  docker run --rm -v $PWD/scripts:/scripts:ro -v $PWD/validation/fig3:/out \
    --entrypoint /bin/sh IMAGE \
    -c 'python3 /scripts/repro_fig3.py --out-dir /out --max-tstim-s 0.25 \
        --budget-s 2700'
"""
import argparse
import json
import logging
import os
import time

import numpy as np

p = argparse.ArgumentParser()
p.add_argument("--out-dir", default="/out")
p.add_argument("--max-tstim-s", type=float, default=0.25)
p.add_argument("--budget-s", type=float, default=2700.0)
p.add_argument("--models", default="myel,unmyel")
args = p.parse_args()

from PySONIC.core import PulsedProtocol  # noqa: E402
from PySONIC.postpro import detectSpikes  # noqa: E402
from PySONIC.utils import logger  # noqa: E402
from MorphoSONIC.models import SennFiber, UnmyelinatedFiber  # noqa: E402
from MorphoSONIC.sources import GaussianAcousticSource  # noqa: E402

from pymorphosonic.lookup_guard import LookupRangeError, SimRequest, validate_request  # noqa: E402

# same image location the service runner uses (service_runner.DEFAULT_LOOKUPS_MANIFEST)
DEFAULT_LOOKUPS_MANIFEST = "/opt/pysonic-src/PySONIC/lookups/lookups-manifest.json"

logger.setLevel(logging.WARNING)

A_M, F_HZ, FS, AMP_PA = 32e-9, 500e3, 0.8, 300e3
MODELS = {
    "myel": dict(fiber_model="Myel", toffset_s=5e-3, npts=50, dt=None,
                 tons=[76e-5], build=lambda: SennFiber(10e-6, 21, a=A_M, fs=FS)),
    # fiberL=5 mm: the old default the paper notebook relied on, recovered from
    # MorphoSONIC git history (single_cable.py: `fiberD, nnodes=None, fiberL=5e-3`)
    # dt=1e-5 s: adaptive CVODE corrector failures on unmyelinated fibers are
    # the HANDOFF-documented failure mode (also hit here at PRF-grid start);
    # fixed step is their recorded workaround. Deviation from notebook recorded.
    "unmyel": dict(fiber_model="Unmyel", toffset_s=3e-3, npts=30, dt=1e-5,
                   tons=[8e-4, 8e-3, 8e-2],
                   build=lambda: UnmyelinatedFiber(0.8e-6, fiberL=5e-3, a=A_M, fs=FS)),
}

manifest = json.load(open(os.environ.get("PYMORPHOSONIC_LOOKUPS_MANIFEST",
                                         DEFAULT_LOOKUPS_MANIFEST)))


def guard_preflight(fiber_model):
    """Real V5gr/V6mw/V7fm gate on the paper condition + arming self-check."""
    req = dict(fiber_model=fiber_model, sonophore_radius_m=A_M, frequency_hz=F_HZ,
               fs=FS, amplitude_pa=AMP_PA, gamma_min=0.0, gamma_max=1.0)
    entry = validate_request(SimRequest(**req), manifest)
    armed = False
    try:
        validate_request(SimRequest(**{**req, "amplitude_pa": 700e3}), manifest)
    except LookupRangeError:
        armed = True
    if not armed:
        raise SystemExit(f"GUARD NOT ARMED for {fiber_model}: 700 kPa accepted")
    if entry.get("domain_class") != "reference":
        raise SystemExit(f"expected reference-domain entry, got {entry.get('domain_class')}")
    return {"file": entry["file"], "sha256": entry["sha256"],
            "neuron_model": entry["neuron_model"],
            "pressure_max_pa": entry["axes"]["A_Pa"]["max"],
            "guard_rejected_700kPa": True}


def firing_rate(fiber, source, pp, dt=None):
    """Notebook FiringRate(): 1/mean ISI at last section; NaN if <2 spikes."""
    data, _ = fiber.simulate(source, pp, dt=dt)
    last = data[fiber.nodeIDs[-1]]
    spikes = detectSpikes(last)[0]
    if np.size(spikes) in (0, 1):
        return float("nan"), None
    times = np.asarray(last["t"])
    vm = np.asarray(last["Vm"].to_numpy() if hasattr(last["Vm"], "to_numpy")
                    else last["Vm"], dtype=float)
    return float(1.0 / np.mean(np.diff(times[spikes]))), float(np.abs(vm).max())


os.makedirs(args.out_dir, exist_ok=True)
t0 = time.time()
summary = {}
for key in args.models.split(","):
    cfg = MODELS[key]
    fiber = cfg["build"]()
    source = GaussianAcousticSource(0, fiber.length / 10., F_HZ, AMP_PA)
    identity = guard_preflight(cfg["fiber_model"])
    curves, skipped = [], []
    truncated = False
    for ton in cfg["tons"]:
        prf_max, prf_min = 0.99 / ton, 0.01 / ton
        grid = np.logspace(max(1, np.log10(prf_min)), np.log10(prf_max), cfg["npts"])
        for prf in grid:
            tstim = 9.0 / prf + ton
            if tstim > args.max_tstim_s:
                skipped.append({"ton_s": ton, "prf_hz": float(prf),
                                "tstim_s": round(tstim, 4),
                                "reason": f"tstim > {args.max_tstim_s}s bound"})
                continue
            if time.time() - t0 > args.budget_s:
                truncated = True
                break
            try:
                fr, peak = firing_rate(fiber, source,
                                       PulsedProtocol(tstim, cfg["toffset_s"],
                                                      PRF=prf, DC=ton * prf),
                                       dt=cfg["dt"])
            except (RuntimeError, ValueError) as exc:   # HANDOFF-documented
                curves.append({"ton_s": ton, "prf_hz": float(prf),
                               "tstim_s": round(tstim, 4), "fr_hz": None,
                               "solver_error": str(exc)[:160]})
                continue
            curves.append({"ton_s": ton, "prf_hz": float(prf),
                           "tstim_s": round(tstim, 4), "fr_hz": fr,
                           "peak_abs_vm_mv": peak})
        if truncated:
            break
    report = {
        "task": "T21km paper Fig-3 repro (fiber models - firing rate analysis.ipynb)",
        "model": key, "fiber": str(fiber), "fiber_length_m": fiber.length,
        "conditions": {"a_m": A_M, "f_hz": F_HZ, "fs": FS, "A_pa": AMP_PA,
                       "source": "GaussianAcousticSource sigma=length/10",
                       "toffset_s": cfg["toffset_s"], "tons_s": cfg["tons"],
                       "dt_s": cfg["dt"],
                       "fr_convention": "1/mean ISI @last section, NaN if <2 spikes"},
        "lookup_identity": identity,
        "bounded_run": {"max_tstim_s": args.max_tstim_s,
                        "skipped_low_prf_points": len(skipped),
                        "skipped": skipped[:12], "truncated_by_budget": truncated},
        "curves": curves,
        "fr_points_non_nan": sum(1 for c in curves
                                 if c.get("fr_hz") is not None
                                 and np.isfinite(c["fr_hz"])),
    }
    with open(os.path.join(args.out_dir, f"fig3-{key}.json"), "w") as fp:
        json.dump(report, fp, indent=2)
    summary[key] = {"points": len(curves), "non_nan": report["fr_points_non_nan"],
                    "skipped": len(skipped), "lookup": identity["file"],
                    "sha16": identity["sha256"][:16]}
    print(key, "->", json.dumps(summary[key]))

print(json.dumps({"wall_s": round(time.time() - t0, 1), "models": summary}))
