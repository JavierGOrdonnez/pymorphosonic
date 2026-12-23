#!/usr/bin/env python3
"""Validate a 22 celsius extended-LUT against its 36 C golden ancestor.

Pure-numpy (no NEURON), runs anywhere the pickles are readable. Companion to
compare_luts.py, which gates SAME-temperature regeneration (V13sb); a
re-temperature'd table FAILS those tolerances by design — the temperature IS
the point — so this script gates instead on:

  1. GRID IDENTITY   : a/f/fs/Q reproduced node-for-node from the golden;
                       A = superset of golden nodes (extended shape, V10eh).
  2. FIDELITY        : all tables finite.
  3. TEMPERATURE LAW : every rate table's pointwise ratio (cand/golden) on the
                       shared grid must center on the model's Q10 factor at
                       the requested temperature (per-gate for MRG). Verified
                       against the vendor FHnode_..._20celsius.pkl forensics
                       (2026-12-23): rates scale with q10, V stays temperature-
                       blind at subthreshold nodes (vendor 20<->36 C V max drift
                       0.017 mV), so V drift is REPORTED for review, not gated
                       (only pathological >V_SANITY_MV fails).

Usage:
  python3 scripts/validate_22celsius_lut.py CANDIDATE.pkl GOLDEN.pkl \
      --neuron fh|mrg --celsius 22 --out REPORT.json
Exit 0 pass, 2 gate violation, 1 structural mismatch.
"""
import argparse
import json
import pathlib
import pickle
import sys

import numpy as np

V_SANITY_MV = 50.0        # |dV| anywhere => table is wrong, not re-temperature'd
RATE_RATIO_TOL = 0.05     # relative band on median pointwise rate ratio vs q10
RATE_RATIO_STD = 0.05     # max spread (std/median) of the pointwise ratio


def q10_expected(model: str, celsius: float, golden_celsius: float) -> dict:
    """Expected CANDIDATE/GOLDEN rate ratio = q10(celsius)/q10(golden_celsius),
    per the Q10 rules coded in the pinned PySONIC neurons (anchored offsets
    cancel; every gate reduces to base**((celsius-golden_celsius)/10)):

    fh.py :  q10 = 3**((celsius - 20)/10)                 (FrankenhaeuserHuxleyNode)
    mrg.py:  q10_mp = 2.2**((celsius - 20)/10), q10_h = 2.9**((celsius - 20)/10)
             (Schwarz refs at 20 C); q10_s = 3**((celsius - 36)/10)
             (Ks anchor 36 C KEPT by decision 2026-12-23).
    """
    e = (celsius - golden_celsius) / 10.0
    if model == "fh":
        return {"all": 3.0 ** e}
    if model == "mrg":
        return {"m": 2.2 ** e, "h": 2.9 ** e, "s": 3.0 ** e}
    raise ValueError(f"no q10 model for {model!r}")


def q10_bucket(model: str, table: str, expected: dict) -> float:
    if model == "fh":
        return expected["all"]
    # mrg.py: alpham/betam AND alphap/betap (iNap) carry q10_mp; alphah/betah
    # carry q10_h; alphas/betas (iKs) carry q10_s.
    if table.endswith("p"):
        return expected["m"]
    for gate in ("m", "h", "s"):
        if table.endswith(gate):
            return expected[gate]
    raise ValueError(f"unmapped MRG rate table {table!r} — refusing to guess")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("candidate")
    ap.add_argument("golden")
    ap.add_argument("--neuron", required=True, choices=["fh", "mrg"])
    ap.add_argument("--celsius", required=True, type=float)
    ap.add_argument("--golden-celsius", type=float, default=36.0,
                    help="temperature of the golden table (PySONIC pinned class default 36.0)")
    ap.add_argument("--out", type=pathlib.Path, required=True)
    args = ap.parse_args()

    cand = pickle.load(open(args.candidate, "rb"))
    gold = pickle.load(open(args.golden, "rb"))
    rc, rg = cand["refs"], gold["refs"]

    violations, notes = [], []

    # 1. grid identity ------------------------------------------------------
    for axis in ("a", "f", "fs", "Q"):
        if not np.array_equal(np.asarray(rc[axis], float), np.asarray(rg[axis], float)):
            violations.append(f"{axis} grid differs from golden (must be node-for-node)")
    Ac, Ag = np.asarray(rc["A"], float), np.asarray(rg["A"], float)
    if not np.all([np.any(Ac == g) for g in Ag]):
        return _finish(args, violations, notes,
                       structural={"error": "golden A nodes not all present in candidate A grid"})
    if Ac.size <= Ag.size:
        violations.append(f"A grid not extended: {Ac.size} <= golden {Ag.size}")
    idx = np.array([int(np.flatnonzero(Ac == g)[0]) for g in Ag])

    tc, tg = cand["tables"], gold["tables"]
    if set(tc) != set(tg):
        return _finish(args, violations, notes,
                       structural={"error": f"table keyset differs: {set(tc) ^ set(tg)}"})

    # 2. finiteness ---------------------------------------------------------
    for name, arr in tc.items():
        if not np.all(np.isfinite(np.asarray(arr, float))):
            violations.append(f"table {name}: non-finite entries")

    # 3. temperature law ----------------------------------------------------
    expected = q10_expected(args.neuron, args.celsius, args.golden_celsius)
    report = {"axes": {"A_nodes": int(Ac.size), "golden_A_nodes": int(Ag.size),
                       "Q_nodes": len(rg["Q"]), "fs_nodes": len(rg["fs"])},
              "celsius": args.celsius, "golden_celsius": args.golden_celsius,
              "q10_expected": expected, "rate_ratios": {}}
    for name in sorted(tc):
        Vc = np.asarray(tc[name], float)
        Vg = np.asarray(tg[name], float)
        dV = Vc[0, 0, idx] - Vg[0, 0]            # shared A nodes, full Q/fs slab
        if name == "V":
            report["rate_ratios"][name] = {
                "dV_mean_mV": float(np.abs(dV).mean()),
                "dV_max_mV": float(np.abs(dV).max())}
            if np.abs(dV).max() > V_SANITY_MV:
                violations.append(f"V drift max {np.abs(dV).max():.1f} mV > sanity bound")
            else:
                notes.append(f"V drift mean {np.abs(dV).mean():.4f}/max "
                             f"{np.abs(dV).max():.4f} mV (reported for review)")
        elif name == "tcomp":
            continue
        else:
            ref = Vg[0, 0, idx]
            mask = np.abs(ref) > 1e-9 * max(np.abs(ref).max(), 1.0)
            ratios = Vc[0, 0, idx][mask] / ref[mask]
            med, std = float(np.median(ratios)), float(np.std(ratios))
            exp = q10_bucket(args.neuron, name, expected)
            entry = {"median_ratio": med, "ratio_rel_std": std / med, "expected_q10": exp}
            report["rate_ratios"][name] = entry
            if abs(med - exp) / exp > RATE_RATIO_TOL:
                violations.append(
                    f"{name}: median rate ratio {med:.4f} off expected q10 {exp:.4f}")
            if std / med > RATE_RATIO_STD:
                violations.append(f"{name}: rate-ratio spread {std/med:.3f} too wide")

    return _finish(args, violations, notes, report=report)


def _finish(args, violations, notes, report=None, structural=None) -> int:
    out = {"candidate": str(args.candidate), "golden": str(args.golden),
           "neuron": args.neuron, "violations": violations, "notes": notes}
    if structural:
        out["structural_error"] = structural["error"]
    if report:
        out.update(report)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))
    if structural:
        return 1
    return 2 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
