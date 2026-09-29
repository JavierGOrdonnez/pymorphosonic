"""Full lifecycle through the CLI: SPEC V1rj, V3bm, V4bv.

Legacy route is exercised with a synthetic user script that behaves like the
real fixture (writes results under the platform-mapped output path, which the
entrypoint symlinks into OUTPUT_FOLDER).
"""

import zipfile
import pytest

from pymorphosonic import __main__ as cli

LEGACY_OK = """
import os, pathlib
out = pathlib.Path(os.environ['OUTPUT_FOLDER']) / 'results'
out.mkdir(parents=True, exist_ok=True)
(out / 'neuron_sims.pickle').write_bytes(b'pickled')
"""

LEGACY_ROOT_WRITE = """
import os, pathlib
# Real LMS main.py writes to the OUTPUT_FOLDER ROOT (hardcoded platform path).
(pathlib.Path(os.environ['OUTPUT_FOLDER']) / 'neuron_sims.pickle').write_bytes(b'pickled')
"""

LEGACY_FAILS = "import sys; sys.exit(3)"
LEGACY_SILENT = "print('no outputs')"


def _mk_input(tmp_path, script: str):
    inp = tmp_path / "input"
    inp.mkdir()
    import zipfile as zf

    with zf.ZipFile(inp / "job.zip", "w") as z:
        z.writestr("main.py", script)
    out = tmp_path / "output"
    out.mkdir()
    return inp, out


def _run_cli(monkeypatch, tmp_path, inp, out):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("INPUT_FOLDER", str(inp))
    monkeypatch.setenv("OUTPUT_FOLDER", str(out))
    code_setup = cli.main(["setup"])
    code_run = cli.main(["run"]) if code_setup == 0 else 1
    code_teardown = cli.main(["teardown"]) if code_run == 0 else 1
    return code_setup, code_run, code_teardown


def test_legacy_success_packaged(monkeypatch, tmp_path):
    inp, out = _mk_input(tmp_path, LEGACY_OK)
    assert _run_cli(monkeypatch, tmp_path, inp, out) == (0, 0, 0)
    zip_path = out / "output_data.zip"
    assert zip_path.is_file()
    with zipfile.ZipFile(zip_path) as z:
        names = set(z.namelist())
    assert {"provenance.json", "validation_report.json", "results/neuron_sims.pickle"} <= names


def test_legacy_root_written_results_adopted(monkeypatch, tmp_path):
    # Real LMS main.py pickles to OUTPUT_FOLDER root; the legacy route must
    # adopt loose root artifacts into results/ and package them (real-fixture
    # regression: they were silently invisible to the results guard before).
    inp, out = _mk_input(tmp_path, LEGACY_ROOT_WRITE)
    assert _run_cli(monkeypatch, tmp_path, inp, out) == (0, 0, 0)
    with zipfile.ZipFile(out / "output_data.zip") as z:
        assert {"provenance.json", "validation_report.json",
                "results/neuron_sims.pickle"} <= set(z.namelist())


def test_legacy_user_code_failure_no_zip(monkeypatch, tmp_path):
    inp, out = _mk_input(tmp_path, LEGACY_FAILS)
    code_setup, code_run, code_teardown = _run_cli(monkeypatch, tmp_path, inp, out)
    assert (code_setup, code_run, code_teardown) == (0, 1, 1)
    assert not (out / "output_data.zip").exists()  # V1rj


def test_legacy_no_results_refuses_zip(monkeypatch, tmp_path):
    inp, out = _mk_input(tmp_path, LEGACY_SILENT)
    code_setup, code_run, code_teardown = _run_cli(monkeypatch, tmp_path, inp, out)
    assert (code_setup, code_run, code_teardown) == (0, 0, 1)
    assert not (out / "output_data.zip").exists()


def test_setup_missing_env_exits_1(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("INPUT_FOLDER", raising=False)
    monkeypatch.delenv("OUTPUT_FOLDER", raising=False)
    assert cli.main(["setup"]) == 1


def test_setup_bad_output_env_exits_1(monkeypatch, tmp_path):
    inp = tmp_path / "input"
    inp.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("INPUT_FOLDER", str(inp))
    monkeypatch.setenv("OUTPUT_FOLDER", str(tmp_path / "does-not-exist"))
    assert cli.main(["setup"]) == 1
