"""Build and verify SHA256+grid manifests for bundled lookup tables (SPEC V11yv).

The pure core (``build_entry``/``axis_summary``/``verify_manifest``) is
importable without PySONIC. The ``load_pkl_entry`` helper runs inside the
service image where PySONIC is installed and reads a pickled SONIC lookup.

Usage inside image:
    python3 -m pymorphosonic.lookup_manifest /opt/pysonic-src/PySONIC/lookups \
        --out /opt/pysonic-src/PySONIC/lookups/lookups-manifest.json \
        --include FHnode_lookups_32nm_500kHz.pkl
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Sequence

MANIFEST_VERSION = 1
DEFAULT_FIBER_MODELS_BY_NEURON = {
    # Neuron model identity used by PySONIC -> fibre models it may serve.
    # SUseg = SundtSegment, the _pneuron of MorphoSONIC's UnmyelinatedFiber
    # (SPEC R7un, measured in pinned image 0.2.0); still fails closed (V7fm)
    # whenever the manifest lacks a SUseg entry with the requested identity.
    "FHnode": ["Myel"],
    "SUseg": ["Unmyel"],
}

__all__ = [
    "MANIFEST_VERSION",
    "axis_summary",
    "build_entry",
    "build_manifest",
    "sha256_file",
    "verify_manifest",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fp:
        for chunk in iter(lambda: fp.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _flat_floats(values: Sequence) -> list:
    return [float(v) for v in values]


def axis_summary(values: Sequence) -> dict:
    grid = _flat_floats(values)
    if not grid:
        raise ValueError("empty axis grid")
    return {"min": min(grid), "max": max(grid), "n": len(grid), "grid": grid}


def build_entry(
    *,
    file: str,
    sha256: str,
    neuron_model: str,
    fiber_models: Sequence[str],
    sonophore_radius_m: float,
    frequency_hz: float,
    a_grid_pa: Sequence,
    qm_grid_cm2: Sequence,
    fs_grid: Sequence,
    domain_class: str = "reference",
    generator: Mapping | None = None,
) -> dict:
    if domain_class not in {"reference", "extended"}:
        raise ValueError(f"unknown domain_class {domain_class!r} (V10eh)")
    return {
        "file": file,
        "sha256": sha256,
        "neuron_model": neuron_model,
        "fiber_models": sorted(set(fiber_models)),
        "sonophore_radius_m": float(sonophore_radius_m),
        "frequency_hz": float(frequency_hz),
        "domain_class": domain_class,
        "axes": {
            "A_Pa": axis_summary(a_grid_pa),
            "Qm_Cm2": axis_summary(qm_grid_cm2),
            "fs": axis_summary(fs_grid),
        },
        "generator": dict(generator or {}),
    }


def build_manifest(entries: Sequence[Mapping], *, lookups_dir: str = "") -> dict:
    files = [e["file"] for e in entries]
    dupes = {f for f in files if files.count(f) > 1}
    if dupes:
        raise ValueError(f"duplicate lookup files in manifest: {sorted(dupes)}")
    return {
        "version": MANIFEST_VERSION,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tool": "pymorphosonic.lookup_manifest",
        "lookups_dir": str(lookups_dir),
        "entries": [dict(e) for e in entries],
    }


def verify_manifest(manifest: Mapping, lookups_dir: Path) -> list:
    """Return a list of integrity problems ([] == ok). SPEC V13sb."""
    problems = []
    lookups_dir = Path(lookups_dir)
    for entry in manifest.get("entries", []):
        path = lookups_dir / entry.get("file", "")
        if not path.is_file():
            problems.append(f"missing lookup file: {path}")
            continue
        digest = sha256_file(path)
        if digest != entry.get("sha256"):
            problems.append(
                f"sha256 mismatch for {entry['file']}: manifest={entry.get('sha256')} actual={digest}"
            )
    return problems


# ── lookup pickle loader ──────────────────────────────────────────────────────
#
# Pinned-pysonic format (measured in image 0.1.2, 2026-09-28): the .pkl holds a
# plain dict {"refs": {a,f,A,Q,fs: ndarrays}, "tables": {var: ndarray}}. It
# unpickles with numpy alone (no PySONIC import needed). EffectiveVariablesLookup
# reports dims (1, 1, nA, nQ, nfs) and extrapolate=False.


def _infer_neuron_model(stem: str) -> str:
    """FHnode_lookups_32nm_500kHz -> FHnode; raise if not inferable."""
    for sep in ("_lookups", "_lkp"):
        if sep in stem:
            return stem.split(sep, 1)[0]
    raise ValueError(
        f"cannot infer neuron model from file name {stem!r}; pass --neuron-model"
    )


def _first(value) -> float:
    if hasattr(value, "flat"):
        return float(value.flat[0])
    return float(next(iter(value)))


def load_pkl_entry(path: Path, *, domain_class: str = "reference", generator=None,
                   fiber_models=None, neuron_model=None) -> dict:
    """Read one pickled SONIC lookup into a manifest entry."""
    import pickle  # local: mirrors pickle-time numpy dependency only here

    path = Path(path)
    with path.open("rb") as fp:
        data = pickle.load(fp)
    refs = data.get("refs") if isinstance(data, dict) else None
    if not refs or not {"a", "f", "A", "Q", "fs"} <= set(refs):
        raise ValueError(
            f"{path.name}: unexpected pickle layout (expected dict with 'refs' "
            "axes a/f/A/Q/fs); refusing to guess (SPEC V11yv)"
        )
    model = neuron_model or _infer_neuron_model(path.stem)
    models = fiber_models or DEFAULT_FIBER_MODELS_BY_NEURON.get(model)
    if not models:
        raise ValueError(
            f"fiber-model mapping unknown for neuron model {model!r}; refusing to "
            "assume FHnode coverage for unmyelinated fibres (SPEC V7fm)"
        )
    return build_entry(
        file=path.name,
        sha256=sha256_file(path),
        neuron_model=model,
        fiber_models=models,
        sonophore_radius_m=_first(refs["a"]),
        frequency_hz=_first(refs["f"]),
        a_grid_pa=refs["A"],
        qm_grid_cm2=refs["Q"],
        fs_grid=refs["fs"],
        domain_class=domain_class,
        generator=generator,
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="pymorphosonic.lookup_manifest")
    parser.add_argument("lookups_dir", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--domain-class", default="reference", choices=["reference", "extended"])
    parser.add_argument("--command", default="", help="generation command recorded in provenance")
    parser.add_argument("--revision", default="", help="generator source revision")
    parser.add_argument("--neuron-model", default=None, help="override model identity")
    parser.add_argument("--include", action="append", default=None,
                        help="only this file name (repeatable); guards against "
                             "ambiguous same-identity variants (20celsius etc.)")
    parser.add_argument("--skip-unmatched", action="store_true",
                        help="skip tables whose neuron model is unknown (e.g. Cm_lkp)")
    parser.add_argument("--merge", action="store_true",
                        help="append entries into an existing --out manifest "
                             "(e.g. adding extended-class tables beside the "
                             "reference ones); duplicate files are refused")
    args = parser.parse_args(argv)

    pkls = sorted(args.lookups_dir.glob("*.pkl"))
    if args.include:
        wanted = set(args.include)
        found = {p.name for p in pkls}
        missing = sorted(wanted - found)
        if missing:
            print(f"ERROR: --include files not present: {missing}", file=sys.stderr)
            return 1
        pkls = [p for p in pkls if p.name in wanted]
    if not pkls:
        print(f"no lookup .pkl files under {args.lookups_dir}", file=sys.stderr)
        return 2
    entries = []
    for pkl in pkls:
        try:
            entries.append(load_pkl_entry(
                pkl,
                domain_class=args.domain_class,
                generator={"command": args.command, "revision": args.revision},
                neuron_model=args.neuron_model,
            ))
        except ValueError as err:
            if not args.skip_unmatched:
                print(f"ERROR: {pkl.name}: {err}", file=sys.stderr)
                return 1
            print(f"SKIP: {pkl.name}: {err}", file=sys.stderr)
    if not entries:
        print("no manifest-able lookup tables", file=sys.stderr)
        return 2
    if args.merge and args.out.is_file():
        existing = json.loads(args.out.read_text()).get("entries", [])
        entries = existing + entries  # build_manifest enforces file-uniqueness
    try:
        manifest = build_manifest(entries, lookups_dir=str(args.lookups_dir))
    except ValueError as err:
        print(f"ERROR: {err}", file=sys.stderr)
        return 1
    problems = verify_manifest(manifest, args.lookups_dir)
    if problems:
        for problem in problems:
            print(f"ERROR: {problem}", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(f"wrote {args.out} ({len(entries)} entries)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
