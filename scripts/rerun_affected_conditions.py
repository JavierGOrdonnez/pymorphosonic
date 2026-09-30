#!/usr/bin/env python3
"""T20wn: rerun the affected 32 nm >600 kPa class through the SERVICE on the
extended-LUT image, and mark the old 0.1.2-era artifacts superseded (V14br).

The affected class (SPEC B1up/R1xp): drives above the 600 kPa golden grid edge
(1.5-3.5 MPa sweeps) — under 0.1.2 they were SILENTLY saturated (invalid, not
errors). This orchestrator runs, per condition: bundle -> real entrypoint ->
assert provenance lookup identity (V10eh: extended digest above the golden
edge, reference digest at/below it) -> extract Vm stats in-image.
Beyond-ext (4 MPa) MUST still be rejected (V5gr).

Runs on the HOST (docker orchestration only; heavy stack stays in-image).

  python3 scripts/rerun_affected_conditions.py
"""
import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "validation" / "affected-rerun"
IMAGE = "simcore/services/comp/pymorphosonic:0.2.0"

sys.path.insert(0, str(ROOT / "scripts"))
import make_smoke_bundle as msb  # noqa: E402

# authoritative digests from committed manifests (never from the remote)
GOLDEN = {}
for line in (ROOT / "vendor-manifest/lookups-0.1.2.sha256").read_text().splitlines():
    sha, _, name = line.partition("  ")
    GOLDEN[name.strip()] = sha
GEN = {e["file"]: e["sha256"] for e in json.loads(
    (ROOT / "vendor-manifest/lookups-generated-20260930.manifest.json")
    .read_text())["entries"]}

FH_REF, FH_EXT = GOLDEN["FHnode_lookups_32nm_500kHz.pkl"], GEN["FHnode_lookups_32nm_500kHz_ext3500.pkl"]
SU_REF, SU_EXT = GOLDEN["SUseg_lookups_32nm_500kHz.pkl"], GEN["SUseg_lookups_32nm_500kHz_ext3500.pkl"]

CONDITIONS = [
    # (label, model, amplitude_pa, expected_rc, expected_file, expected_sha)
    ("myel-100kPa-control",  "Myel",   100e3, 0, "FHnode_lookups_32nm_500kHz.pkl", FH_REF),
    ("myel-650kPa",          "Myel",   650e3, 0, "FHnode_lookups_32nm_500kHz_ext3500.pkl", FH_EXT),
    ("myel-1MPa",            "Myel",   1e6,   0, "FHnode_lookups_32nm_500kHz_ext3500.pkl", FH_EXT),
    ("myel-1.5MPa",          "Myel",   1.5e6, 0, "FHnode_lookups_32nm_500kHz_ext3500.pkl", FH_EXT),
    ("myel-2MPa",            "Myel",   2e6,   0, "FHnode_lookups_32nm_500kHz_ext3500.pkl", FH_EXT),
    ("myel-2.5MPa",          "Myel",   2.5e6, 0, "FHnode_lookups_32nm_500kHz_ext3500.pkl", FH_EXT),
    ("myel-3MPa",            "Myel",   3e6,   0, "FHnode_lookups_32nm_500kHz_ext3500.pkl", FH_EXT),
    ("myel-3.4MPa",          "Myel",   3.4e6, 0, "FHnode_lookups_32nm_500kHz_ext3500.pkl", FH_EXT),
    ("myel-4MPa-beyond-ext", "Myel",   4e6,   1, None, None),
    ("unmyel-1.5MPa",        "Unmyel", 1.5e6, 0, "SUseg_lookups_32nm_500kHz_ext3500.pkl", SU_EXT),
]


def build_bundle(bundle_dir: Path, model: str, amp_pa: float) -> None:
    msb.main(bundle_dir, model)
    mpath = bundle_dir / "manifest.json"
    manifest = json.loads(mpath.read_text())
    manifest["simulation"]["amplitude_pa"] = amp_pa
    mpath.write_text(json.dumps(manifest, indent=2) + "\n")
    # make_smoke_bundle zips before our patch; rewrite zip so loose==zipped
    with zipfile.ZipFile(bundle_dir / "input_bundle.zip", "w", zipfile.ZIP_DEFLATED) as zh:
        for name in ("manifest.json", "axon_details", "gamma_dicts"):
            zh.write(bundle_dir / name, arcname=name)


def run_service(bundle_dir: Path, out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["docker", "run", "--rm", "-v", f"{bundle_dir}:/input:ro",
         "-v", f"{out_dir}:/output", IMAGE],
        capture_output=True, text=True)
    return proc.returncode


def inspect_zips() -> dict:
    """Vm stats per produced zip, computed in-image (needs the heavy stack)."""
    script = (
        "python3 - <<'PY'\n"
        "import zipfile, pickle, io, json, numpy as np, glob, os\n"
        "out = {}\n"
        "for zp in sorted(glob.glob('/w/runs/*/output_data.zip')):\n"
        "    z = zipfile.ZipFile(zp); rec = pickle.load(io.BytesIO(z.read('results/neuron_sims.pickle')))\n"
        "    data, meta = rec[0][0], rec[0][1]\n"
        "    vm = np.concatenate([np.asarray(data[s]['Vm'].to_numpy(), float) for s in data.keys()])\n"
        "    out[os.path.basename(os.path.dirname(zp))] = {'vm_finite': bool(np.isfinite(vm).all()),\n"
        "        'peak_abs_vm_mv': float(np.abs(vm).max()), 'fiber_model': meta.get('fiber_model')}\n"
        "json.dump(out, open('/w/vm-stats.json', 'w'))\n"
        "PY\n"
    )
    subprocess.run(["docker", "run", "--rm", "-v", f"{WORK}:/w", "--entrypoint",
                    "/bin/sh", IMAGE, "-c", script], check=True)
    return json.loads((WORK / "vm-stats.json").read_text())


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    results, fails = [], []
    for label, model, amp, want_rc, want_file, want_sha in CONDITIONS:
        bdir, odir = WORK / "bundles" / label, WORK / "runs" / label
        build_bundle(bdir, model, amp)
        rc = run_service(bdir, odir)
        entry = {"label": label, "fiber_model": model, "amplitude_pa": amp,
                 "rc": rc, "expected_rc": want_rc}
        if rc != want_rc:
            fails.append(f"{label}: rc={rc}, expected {want_rc}")
        zpath = odir / "output_data.zip"
        if want_rc == 0:
            if not zpath.is_file():
                fails.append(f"{label}: no output_data.zip")
                results.append(entry)
                continue
            prov = json.loads(zipfile.ZipFile(zpath).read("provenance.json"))
            lk = prov.get("lookup") or {}
            entry.update(lookup_file=lk.get("file"),
                         lookup_sha256_16=(lk.get("sha256") or "")[:16],
                         domain_class=lk.get("domain_class"))
            if lk.get("file") != want_file:
                fails.append(f"{label}: lookup {lk.get('file')!r} != {want_file!r}")
            if not (lk.get("sha256") or "").startswith(want_sha[:16]):
                fails.append(f"{label}: sha mismatch vs authoritative manifest (V11yv)")
            if want_file.endswith(("ext3500.pkl", "gen.pkl")) and lk.get("domain_class") != "extended":
                fails.append(f"{label}: expected extended domain_class (V10eh)")
        else:
            entry["note"] = "beyond extended grid: rejected fail-closed (V5gr)"
        results.append(entry)
        print(label, "->", json.dumps(entry), flush=True)

    vm = inspect_zips()
    for entry in results:
        stats = vm.get(entry["label"])
        if stats:
            entry.update(stats)
            if entry.get("rc") == 0 and not stats["vm_finite"]:
                fails.append(f"{entry['label']}: non-finite Vm")

    report = {
        "task": "T20wn affected 32nm >600 kPa class rerun on extended-LUT image",
        "supersedes": "0.1.2-era results at A>600 kPa with the 32nm reference "
                      "LUT (SILENTLY saturated per B1up/R1xp -> NOT valid)",
        "reference_digests": {"FH_ref": FH_REF[:16], "FH_ext": FH_EXT[:16],
                              "SUseg_ref": SU_REF[:16], "SUseg_ext": SU_EXT[:16]},
        "conditions": results, "violations": fails, "ok": not fails,
    }
    (WORK / "rerun-report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("AFFECTED-RERUN:", "PASS" if not fails else "FAIL")
    for f_ in fails:
        print("FAIL:", f_)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
