"""Wrapper contract tests: SPEC V1rj (fail loud), V2fn (input never mutated)."""

import zipfile

import pytest

from pymorphosonic import runner
from pymorphosonic.runner import ServiceError, detect_route, require_env, stage_inputs


def _zip(path, names_to_bytes):
    with zipfile.ZipFile(path, "w") as zh:
        for name, payload in names_to_bytes.items():
            zh.writestr(name, payload)


def test_require_env_missing():
    with pytest.raises(ServiceError, match="INPUT_FOLDER"):
        require_env({}, "INPUT_FOLDER")


def test_require_env_empty():
    with pytest.raises(ServiceError, match="INPUT_FOLDER"):
        require_env({"INPUT_FOLDER": "  "}, "INPUT_FOLDER")


def test_require_env_not_dir(tmp_path):
    f = tmp_path / "file"
    f.write_text("x")
    with pytest.raises(ServiceError, match="not an existing directory"):
        require_env({"INPUT_FOLDER": str(f)}, "INPUT_FOLDER")


def test_stage_extracts_zip_without_touching_input(tmp_path):
    inp = tmp_path / "input"
    inp.mkdir()
    _zip(inp / "weird_zip_name.zip", {"main.py": b"print(1)", "axon_details": b"A"})
    (inp / "inputs.json").write_text("{}")
    before = sorted(p.name for p in inp.iterdir())
    bundle = stage_inputs(inp, tmp_path / "work")
    assert (bundle / "main.py").read_bytes() == b"print(1)"
    assert (bundle / "axon_details").read_bytes() == b"A"
    assert (bundle / "inputs.json").read_text() == "{}"
    assert sorted(p.name for p in inp.iterdir()) == before  # V2fn


def test_stage_prefers_loose_files_over_zip(tmp_path):
    inp = tmp_path / "input"
    inp.mkdir()
    _zip(inp / "job.zip", {"manifest.json": b'{"v": "zip"}'})
    (inp / "manifest.json").write_text('{"v": "loose"}')
    bundle = stage_inputs(inp, tmp_path / "work")
    assert (bundle / "manifest.json").read_text() == '{"v": "loose"}'


def test_stage_rejects_unsafe_zip(tmp_path):
    inp = tmp_path / "input"
    inp.mkdir()
    _zip(inp / "evil.zip", {"../escape.py": b"boom"})
    with pytest.raises(ServiceError, match="unsafe zip member"):
        stage_inputs(inp, tmp_path / "work")


def test_route_service_manifest(tmp_path):
    (tmp_path / "manifest.json").write_text("{}")
    assert detect_route(tmp_path) == runner.ROUTE_SERVICE


def test_route_legacy_main(tmp_path):
    (tmp_path / "main.py").write_text("print(1)")
    assert detect_route(tmp_path) == runner.ROUTE_LEGACY


def test_route_none_raises(tmp_path):
    with pytest.raises(ServiceError, match="no runnable input"):
        detect_route(tmp_path)


def test_route_many_py_no_main(tmp_path):
    (tmp_path / "a.py").write_text("1")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.py").write_text("2")
    with pytest.raises(ServiceError, match="many python entrypoints"):
        detect_route(tmp_path)
