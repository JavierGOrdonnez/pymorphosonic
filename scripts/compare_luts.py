#!/usr/bin/env python3
"""Grid-point comparison of two SONIC lookup pickles -> tolerance report.

SPEC V13sb: regeneration/regression is judged by grid-point value drift, not
by eyeballing curves. Pure-numpy (no NEURON needed): compares `tables` arrays
of two pickles sharing reference axes.

Usage:
  python3 scripts/compare_luts.py REGEN.pkl GOLDEN.pkl --out REPORT.json \
      [--shared-nodes]     # compare only nodes shared by both A grids
  Exit 0 within tolerance, 2 on violation, 1 on structural mismatch.

Tolerances are explicit constants below so CI and humans read the same gate.
V is the scientific output (mV); gate-rate tables are O(1..1000) /ms.
"""
import argparse
import hashlib
import json
import pickle
import sys

import numpy as np

# V13sb gates: V is in mV. Same-stack same-grid regeneration should be
# solver-jitter only; these bounds are the CI-regression line.
# Measured regen-vs-golden (2026-09-29): V max 7.5e-2 mV; every table's max
# drift <= 5.1e-4 of its value span. Rates span orders of magnitude, so gate
# tables are judged RELATIVE to their own span, not absolute units.
V_TOL_MAX_MV = 0.1        # max |dV| anywhere on the shared grid
V_TOL_MEAN_MV = 0.01      # mean |dV|
GATE_REL_TOL = 1e-2       # max |d(table)| / table value range, per gate table


def load(path):
    with open(path, "rb") as fp:
        return pickle.load(fp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("a"), ap.add_argument("b")
    ap.add_argument("--out", required=True)
    ap.add_argument("--shared-nodes", action="store_true")
    args = ap.parse_args()

    A, B = load(args.a), load(args.b)
    report = {"a": args.a, "b": args.b,
              "a_sha256": hashlib.sha256(open(args.a, "rb").read()).hexdigest(),
              "b_sha256": hashlib.sha256(open(args.b, "rb").read()).hexdigest()}

    ra, rb = A["refs"], B["refs"]
    ident = {k: bool(np.array_equal(np.asarray(ra[k], float), np.asarray(rb[k], float)))
             for k in ("a", "f", "Q", "fs")}
    report["identity_match"] = ident
    if not all(ident.values()):
        report["fatal"] = "a/f/Q/fs axes must match node-for-node"
        json.dump(report, open(args.out, "w"), indent=2)
        return 1

    Aa, Ab = np.asarray(ra["A"], float), np.asarray(rb["A"], float)
    if args.shared_nodes and Aa.shape != Ab.shape:
        common = np.intersect1d(Aa, Ab)
        ia = [int(np.where(np.isclose(Aa, x))[0][0]) for x in common]
        ib = [int(np.where(np.isclose(Ab, x))[0][0]) for x in common]
        report["shared_A_nodes"] = int(len(common))
    else:
        if Aa.shape != Ab.shape:
            report["fatal"] = "A grids differ; use --shared-nodes"
            json.dump(report, open(args.out, "w"), indent=2)
            return 1
        ia = ib = np.arange(len(Aa))
        report["shared_A_nodes"] = int(len(ia))

    stats = {}
    worst_A_by_key = {}
    for key in sorted(set(A["tables"]) & set(B["tables"])):
        if key == "tcomp":  # wall-clock, not a scientific value
            continue
        xa = A["tables"][key][:, :, ia].astype(float)
        xb = B["tables"][key][:, :, ib].astype(float)
        d = np.abs(xa - xb)
        per_A = d.max(axis=(0, 1, 3, 4)) if d.ndim == 5 else None
        stats[key] = {"max_abs": float(d.max()), "mean_abs": float(d.mean()),
                      "rel_max_vs_range": float(d.max() / (xa.max() - xa.min() + 1e-30))}
        if per_A is not None:
            worst_A_by_key[key] = {"A_node_index_max": int(np.argmax(per_A)),
                                   "A_value": float(Aa[ia][int(np.argmax(per_A))]),
                                   "drift": float(per_A.max())}
    report["drift"] = stats
    report["worst_by_A"] = worst_A_by_key

    v = stats.get("V", {})
    violations = []
    if v:
        if v["max_abs"] > V_TOL_MAX_MV:
            violations.append(f"V max |dV|={v['max_abs']:.4g} mV > {V_TOL_MAX_MV}")
        if v["mean_abs"] > V_TOL_MEAN_MV:
            violations.append(f"V mean |dV|={v['mean_abs']:.4g} mV > {V_TOL_MEAN_MV}")
    gates = [k for k in stats if k.startswith(("alpha", "beta"))]
    for k in gates:
        if stats[k]["rel_max_vs_range"] > GATE_REL_TOL:
            violations.append(
                f"{k} max drift {stats[k]['max_abs']:.4g} "
                f"= {stats[k]['rel_max_vs_range']:.3g} of span > {GATE_REL_TOL}")
    report["tolerances"] = {"V_max_abs_mV": V_TOL_MAX_MV, "V_mean_abs_mV": V_TOL_MEAN_MV,
                            "gate_rel_max": GATE_REL_TOL}
    report["violations"] = violations
    report["ok"] = not violations
    json.dump(report, open(args.out, "w"), indent=2)
    print(("OK" if report["ok"] else "VIOLATION"), "->", args.out)
    for k in ("V",):
        if k in stats:
            print(f"V: max|dV|={stats[k]['max_abs']:.3e} mV  mean|dV|={stats[k]['mean_abs']:.3e} mV")
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
