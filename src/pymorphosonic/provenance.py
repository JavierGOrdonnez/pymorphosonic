"""Provenance + validation report writers (SPEC V4bv, V11yv).

provenance.json answers: which image/code ran, on which input bytes, with
which parameters, against which lookup table digest, with what outcome.
validation_report.json answers: which checks ran and their status.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

__all__ = ["collect_provenance", "digest_path", "write_json", "RunRecorder"]


def digest_path(path: Path) -> str:
    """sha256 of a file, or of a directory tree (sorted relative paths+digests)."""
    path = Path(path)
    if path.is_file():
        h = hashlib.sha256()
        with path.open("rb") as fp:
            for chunk in iter(lambda: fp.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    if path.is_dir():
        h = hashlib.sha256()
        for p in sorted(path.rglob("*")):
            if p.is_file():
                h.update(str(p.relative_to(path)).encode())
                h.update(digest_path(p).encode())
        return h.hexdigest()
    raise FileNotFoundError(str(path))


def collect_provenance(*, route: str, params: dict, bundle_digest: str,
                       lookup_entry: dict | None, extra: dict | None = None) -> dict:
    """Assemble a provenance record from runtime-visible facts only."""
    from . import __version__  # local import: keeps module importable standalone

    prov = {
        "schema": "pymorphosonic.provenance/1",
        "service_version": os.environ.get("SC_SERVICE_VERSION", __version__),
        "image": {
            "vcs_ref": os.environ.get("SC_VCS_REF", "unknown"),
            "build_date": os.environ.get("SC_BUILD_DATE", "unknown"),
            "digest": os.environ.get("SC_IMAGE_DIGEST", "unknown"),
        },
        "python": {
            "version": sys.version.split()[0],
            "executable": sys.executable,
            "platform": platform.platform(),
        },
        "route": route,
        "params": dict(params),
        "bundle_sha256": bundle_digest,
        "utc_started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if lookup_entry is not None:
        prov["lookup"] = {
            "file": lookup_entry.get("file"),
            "sha256": lookup_entry.get("sha256"),
            "neuron_model": lookup_entry.get("neuron_model"),
            "sonophore_radius_m": lookup_entry.get("sonophore_radius_m"),
            "frequency_hz": lookup_entry.get("frequency_hz"),
            "domain_class": lookup_entry.get("domain_class"),
            "pressure_domain_pa": lookup_entry.get("axes", {}).get("A_Pa", {}),
        }
    if extra:
        prov.update(extra)
    return prov


def write_json(path: Path, payload: dict) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n")
    return path


class RunRecorder:
    """Collects validation check results during a run (validation_report.json)."""

    def __init__(self):
        self.checks: list = []
        self.summary: dict = {}

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.checks.append({"name": name, "status": "pass" if ok else "fail", "detail": detail})
        return ok

    def set(self, key: str, value) -> None:
        self.summary[key] = value

    @property
    def ok(self) -> bool:
        return all(c["status"] == "pass" for c in self.checks)

    def report(self) -> dict:
        return {
            "schema": "pymorphosonic.validation_report/1",
            "ok": self.ok,
            "checks": self.checks,
            "summary": self.summary,
        }
