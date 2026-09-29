"""Service runner: bundle staging, route selection, execution, collection.

SPEC contract implemented here:
- V1rj: every failure raises ServiceError -> __main__ exits non-zero; teardown
  only ever packages output for a run whose earlier phases succeeded.
- V2fn: input mount is copied/extracted into a disposable workspace; it is
  never written to.
- V3bm: every result write goes under OUTPUT_FOLDER.
- V4bv: teardown emits output_data.zip with results/ + provenance.json +
  validation_report.json.
- C8: uploaded main.py is a deprecated legacy smoke route; service-owned
  runner activates when the bundle contains manifest.json.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Mapping

from .provenance import RunRecorder, collect_provenance, digest_path, write_json

__all__ = [
    "ROUTE_LEGACY",
    "ROUTE_SERVICE",
    "ServiceError",
    "RunState",
    "collect_results",
    "detect_route",
    "package_output",
    "require_env",
    "run_route",
    "stage_inputs",
]

ROUTE_SERVICE = "service"
ROUTE_LEGACY = "legacy"
OUTPUT_ZIP = "output_data.zip"
RUN_STATE_NAME = "run.json"
RESULT_DIRNAME = "results"


class ServiceError(RuntimeError):
    """Any condition that must abort the run with a non-zero exit."""


def require_env(env: Mapping[str, str], name: str) -> Path:
    raw = env.get(name, "").strip()
    if not raw:
        raise ServiceError(f"required environment variable {name} is not set or empty")
    path = Path(raw)
    if not path.is_dir():
        raise ServiceError(f"{name}={path} is not an existing directory")
    return path


def _safe_extract(zf: zipfile.ZipFile, dest: Path) -> None:
    """Extract rejecting traversal/absolute member names."""
    dest = dest.resolve()
    for member in zf.infolist():
        target = (dest / member.filename).resolve()
        if not str(target).startswith(str(dest)):
            raise ServiceError(f"unsafe zip member path: {member.filename!r}")
    zf.extractall(dest)


def stage_inputs(input_folder: Path, workdir: Path) -> Path:
    """Copy loose files + extract every zip into a disposable bundle dir.

    The mounted input folder is never mutated (V2fn). Loose files take
    precedence over zip members of the same name (explicit wins over archive).
    """
    bundle = workdir / "bundle"
    archive = workdir / "archive"
    bundle.mkdir(parents=True, exist_ok=True)
    archive.mkdir(parents=True, exist_ok=True)
    for archive_path in sorted(input_folder.rglob("*.zip")):
        if not zipfile.is_zipfile(archive_path):
            continue
        with zipfile.ZipFile(archive_path) as zf:
            _safe_extract(zf, archive)
    for item in sorted(archive.rglob("*")):
        if item.is_file():
            shutil.copy2(item, bundle / item.relative_to(archive))
    for item in sorted(input_folder.iterdir()):
        if item.name.startswith(".") or item.name == "__pycache__":
            continue
        if item.is_file() and item.suffix.lower() == ".zip":
            continue
        if item.is_file():
            bundle.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, bundle / item.name)
    return bundle


def detect_route(bundle: Path) -> str:
    if (bundle / "manifest.json").is_file():
        return ROUTE_SERVICE
    if (bundle / "main.py").is_file():
        return ROUTE_LEGACY
    pys = sorted(bundle.rglob("*.py"))
    if not pys:
        raise ServiceError("no runnable input found: expected manifest.json or main.py")
    if len(pys) > 1:
        raise ServiceError(f"many python entrypoints found, no main.py: {pys}")
    return ROUTE_LEGACY


def _entrypoint(bundle: Path) -> Path:
    main_py = bundle / "main.py"
    if not main_py.is_file():
        pys = sorted(bundle.rglob("*.py"))
        if not pys:
            raise ServiceError("no python entrypoint found in bundle")
        main_py = pys[0]
    return main_py


class RunState:
    """Cross-phase state persisted in the (ephemeral) home directory."""

    def __init__(self, path: Path):
        self.path = path
        self.data: dict = {}

    def load(self) -> dict:
        if self.path.is_file():
            self.data = json.loads(self.path.read_text())
        else:
            raise ServiceError(f"run state {self.path} missing — 'setup' must run first")
        return self.data

    def save(self, data: dict) -> None:
        self.data = data
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2, sort_keys=True, default=str))


def default_state_path() -> Path:
    return Path.home() / ".pymorphosonic" / RUN_STATE_NAME


def run_route(state: dict, env: Mapping[str, str]) -> dict:
    """Execute the selected route. Returns params used + recorder additions."""
    route = state["route"]
    bundle = Path(state["bundle_dir"])
    workdir = Path(state["workdir"])
    results_dir = Path(state["results_dir"])
    results_dir.mkdir(parents=True, exist_ok=True)

    if route == ROUTE_SERVICE:
        from . import service_runner  # heavy imports stay image-side

        params = dict(state["params"])
        lookup_entry = service_runner.run_service(bundle, results_dir, params)
        return {"params": params, "lookup_entry": lookup_entry}

    if route == ROUTE_LEGACY:
        entry = _entrypoint(bundle)
        child_env = dict(os.environ)
        child_env["INPUT_FOLDER"] = str(bundle)
        child_env["OUTPUT_FOLDER"] = str(Path(state["output_folder"]))
        proc = subprocess.run(
            [sys.executable, str(entry)],
            cwd=str(workdir),
            env=child_env,
            check=False,
        )
        if proc.returncode != 0:
            raise ServiceError(
                f"legacy user code {entry.name} exited with {proc.returncode}; "
                "no success output will be packaged (V1rj)"
            )
        # 0.1.2-era user code (real LMS main.py) writes artifacts to the
        # OUTPUT_FOLDER ROOT, via its hardcoded platform path that the
        # entrypoint symlinks in. Move loose artifacts into results/ so both
        # routes share one zip layout (V4bv); control files are not artifacts.
        output_dir = Path(state["output_folder"])
        control = {OUTPUT_ZIP, "provenance.json", "validation_report.json"}
        moved = []
        for src in sorted(output_dir.iterdir()):
            if src.is_file() and src.name not in control:
                shutil.move(str(src), str(results_dir / src.name))
                moved.append(src.name)
        return {
            "params": {"route": ROUTE_LEGACY, "entrypoint": entry.name,
                       "adopted_root_files": moved},
            "lookup_entry": None,
        }

    raise ServiceError(f"unknown route {route!r}")


def collect_results(state: dict, recorder: RunRecorder) -> None:
    """Write provenance + validation report; require non-empty results (V4bv)."""
    output_dir = Path(state["output_folder"])
    results_dir = Path(state["results_dir"])
    files = [p for p in results_dir.rglob("*") if p.is_file()]
    recorder.check("results_nonempty", bool(files), f"{len(files)} file(s) in results/")
    if not files:
        raise ServiceError("simulation produced no result files; refusing to package success")
    provenance = collect_provenance(
        route=state["route"],
        params=state.get("params", {}),
        bundle_digest=state.get("bundle_sha256", "unknown"),
        lookup_entry=state.get("lookup_entry"),
    )
    write_json(output_dir / "provenance.json", provenance)
    write_json(output_dir / "validation_report.json", recorder.report())


def package_output(state: dict) -> Path:
    """Zip OUTPUT_FOLDER into output_data.zip with deterministic layout (V3bm/V4bv)."""
    output_dir = Path(state["output_folder"])
    report = output_dir / "validation_report.json"
    if report.is_file():
        payload = json.loads(report.read_text())
        if not payload.get("ok"):
            raise ServiceError("validation report not ok; refusing to package success output")
    zip_path = output_dir / OUTPUT_ZIP
    tmp_path = Path(tempfile.mkstemp(prefix="out_", suffix=".zip", dir=str(output_dir))[1])
    with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zh:
        for name in ("provenance.json", "validation_report.json"):
            src = output_dir / name
            if src.is_file():
                zh.write(src, arcname=name)
        results_dir = output_dir / RESULT_DIRNAME
        for src in sorted(results_dir.rglob("*")):
            if src.is_file():
                zh.write(src, arcname=src.relative_to(output_dir).as_posix())
    for name in ("provenance.json", "validation_report.json"):
        src = output_dir / name
        if src.is_file():
            src.unlink()
    for child in (output_dir / RESULT_DIRNAME,):
        if child.is_dir():
            shutil.rmtree(child)
    zip_path.unlink(missing_ok=True)
    tmp_path.replace(zip_path)
    return zip_path
