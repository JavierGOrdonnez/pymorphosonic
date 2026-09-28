"""CLI entry: python3 -m pymorphosonic {setup|run|teardown} (SPEC I.cli).

Exit codes: 0 ok, 1 service failure (V1rj). execute.sh relies on them.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

from .provenance import RunRecorder
from .runner import (
    RESULT_DIRNAME,
    ROUTE_SERVICE,
    RunState,
    ServiceError,
    collect_results,
    default_state_path,
    detect_route,
    package_output,
    require_env,
    run_route,
    stage_inputs,
)

__all__ = ["main"]


def _setup(env: dict, state: RunState) -> int:
    workdir = None
    recorder = RunRecorder()
    try:
        input_folder = require_env(env, "INPUT_FOLDER")
        output_folder = require_env(env, "OUTPUT_FOLDER")
        workdir = Path(tempfile.mkdtemp(prefix="pymorphosonic_"))
        bundle = stage_inputs(input_folder, workdir)
        recorder.check("bundle_staged", True, str(bundle))
        route = detect_route(bundle)
        recorder.check("route_detected", True, route)
        run_state = {
            "route": route,
            "bundle_dir": str(bundle),
            "workdir": str(workdir),
            "output_folder": str(output_folder),
            "results_dir": str(output_folder / RESULT_DIRNAME),
            "bundle_sha256": _bundle_digest(bundle),
            "checks": recorder.checks,
        }
        if route == ROUTE_SERVICE:
            from . import service_runner

            manifest = json.loads((bundle / "manifest.json").read_text())
            params = service_runner.params_from_manifest(manifest, env)
            run_state["params"] = params
        state.save(run_state)
        return 0
    except Exception as err:  # noqa: BLE001 — single conversion boundary to exit code
        print(f"SETUP FAILED: {err}", file=sys.stderr)
        shutil.rmtree(workdir, ignore_errors=True)
        return 1


def _load_checks(state_data: dict, recorder: RunRecorder) -> None:
    recorder.checks.extend(state_data.get("checks", []))


def _run(env: dict, state: RunState) -> int:
    recorder = RunRecorder()
    try:
        data = state.load()
        _load_checks(data, recorder)
        result = run_route(data, env)
        data["params"] = result["params"]
        data["lookup_entry"] = result["lookup_entry"]
        recorder.check("simulation_completed", True, f"route={data['route']}")
        data["checks"] = recorder.checks
        state.save(data)
        return 0
    except Exception as err:  # noqa: BLE001
        print(f"RUN FAILED: {err}", file=sys.stderr)
        return 1


def _teardown(env: dict, state: RunState) -> int:
    try:
        data = state.load()
        recorder = RunRecorder()
        _load_checks(data, recorder)
        collect_results(data, recorder)  # results check + provenance + report
        zip_path = package_output(data)  # refuses to zip unless report.ok
        print(f"DONE: {zip_path}")
        shutil.rmtree(Path(data["workdir"]), ignore_errors=True)
        return 0
    except Exception as err:  # noqa: BLE001
        print(f"TEARDOWN FAILED: {err}", file=sys.stderr)
        return 1


def _bundle_digest(bundle: Path) -> str:
    from .provenance import digest_path

    return digest_path(bundle)


_ACTIONS = {"setup": _setup, "run": _run, "teardown": _teardown}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    action = argv[0] if argv else "setup"
    handler = _ACTIONS.get(action)
    if handler is None:
        print(f"unknown action {action!r}; expected {sorted(_ACTIONS)}", file=sys.stderr)
        return 2
    import os

    return handler(dict(os.environ), RunState(default_state_path()))


if __name__ == "__main__":
    sys.exit(main())
