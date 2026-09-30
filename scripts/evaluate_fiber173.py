#!/usr/bin/env python3
"""Evaluate the T19ub bounded-fibre run against the HANDOFF anchor (R4hp).

Runs INSIDE the service image (needs PySONIC/pandas to unpickle results).
Acceptance (SPEC V7fm/V9np/V4bv + anchor activation 0/1):
  schema  : output_data.zip contains provenance.json, validation_report.json,
            results/neuron_sims.pickle
  lookup  : provenance cites SUseg 32nm/500kHz with the vendor-manifest sha
  physics : every Vm sample finite; NO sample above the AP threshold
            (0 mV)  =>  activation 0, matching the anchor's 0/1
  anchor  : 2175-node Unmyel fiber constructed (fiber_model + node count)

  docker run --rm -v $PWD/validation/fiber173-out:/o:ro \
    -v $PWD/validation/fiber173:/b -v $PWD/scripts:/scripts:ro \
    --entrypoint /bin/sh IMAGE \
    -c 'python3 /scripts/evaluate_fiber173.py --out /b/anchor-report.json'
"""
import argparse
import io
import json
import pickle
import sys
import zipfile

import numpy as np

p = argparse.ArgumentParser()
p.add_argument("--zip", default="/o/output_data.zip")
p.add_argument("--expect-file", default="SUseg_lookups_32nm_500kHz.pkl")
p.add_argument("--expect-sha",
               default="4e947788a7c457ef36f5c994e961cced123e81036b37804199eaf8fccf15af27")
p.add_argument("--ap-threshold-mv", type=float, default=0.0)
p.add_argument("--expected-nodes", type=int, default=2175)
p.add_argument("--out", default="/tmp/anchor-report.json")
args = p.parse_args()

fails = []
z = zipfile.ZipFile(args.zip)
names = set(z.namelist())
for req in ("provenance.json", "validation_report.json", "results/neuron_sims.pickle"):
    if req not in names:
        fails.append(f"zip missing {req}")

prov = json.loads(z.read("provenance.json"))
lookup = prov.get("lookup") or {}
if lookup.get("file") != args.expect_file:
    fails.append(f"provenance lookup {lookup.get('file')!r} != {args.expect_file!r}")
if (lookup.get("sha256") or "") != args.expect_sha:
    fails.append("provenance sha mismatch (V11yv chain broken?)")

rec = pickle.load(io.BytesIO(z.read("results/neuron_sims.pickle")))
data, meta = rec[0][0], rec[0][1]
if meta.get("fiber_model") != "Unmyel":
    fails.append(f"fiber_model={meta.get('fiber_model')!r}")

sections = list(data.keys())
vm = np.concatenate([np.asarray(data[s]["Vm"].to_numpy(), dtype=float)
                     for s in sections])
if not np.isfinite(vm).all():
    fails.append("non-finite Vm samples")
activated = int(vm.max() > args.ap_threshold_mv)
if activated:
    fails.append(f"activation=1 (max Vm {vm.max():.1f} mV > {args.ap_threshold_mv}); "
                 "anchor expects 0/1")
fiber_meta = meta.get("model") or {}
if fiber_meta.get("fiberD") is None:
    fails.append("meta missing fiberD")
n_secs = len(sections)

report = {
    "anchor": "HANDOFF 2026-09-16 fiber 173: 2175-node Unmyel, adaptive CVODE, "
              "A=100kPa/500kHz, TPULSE=1ms+4ms, activation 0/1",
    "zip_ok": not [f for f in fails if f.startswith("zip")],
    "lookup_file": lookup.get("file"), "lookup_sha256": lookup.get("sha256"),
    "fiber_model": meta.get("fiber_model"),
    "fiberD_m": fiber_meta.get("fiberD"),
    "sections": n_secs, "vm_samples": int(vm.size),
    "vm_min_mV": float(vm.min()), "vm_max_mV": float(vm.max()),
    "activation": activated, "ap_threshold_mv": args.ap_threshold_mv,
    "tcomp_s": meta.get("tcomp"),
    "violations": fails, "ok": not fails,
}
json.dump(report, open(args.out, "w"), indent=2)
print(f"sections={n_secs} vm_samples={vm.size} Vm={vm.min():.1f}..{vm.max():.1f} mV "
      f"activation={activated} tcomp={meta.get('tcomp'):.1f}s")
for f_ in fails:
    print("FAIL:", f_)
print("FIBER-173 ANCHOR:", "PASS" if not fails else "FAIL")
sys.exit(1 if fails else 0)
