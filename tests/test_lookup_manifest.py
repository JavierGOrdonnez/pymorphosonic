"""Manifest tooling tests: SPEC V11yv, V13sb."""

import json

import pytest

from pymorphosonic.lookup_manifest import (
    axis_summary,
    build_entry,
    build_manifest,
    sha256_file,
    verify_manifest,
)


def test_axis_summary():
    s = axis_summary([0.0, 0.5, 2.0])
    assert s["min"] == 0.0 and s["max"] == 2.0 and s["n"] == 3 and s["grid"] == [0.0, 0.5, 2.0]
    with pytest.raises(ValueError):
        axis_summary([])


def test_build_entry_rejects_unknown_domain_class():
    with pytest.raises(ValueError, match="domain_class"):
        build_entry(
            file="x.pkl", sha256="0" * 64, neuron_model="FHnode", fiber_models=["Myel"],
            sonophore_radius_m=32e-9, frequency_hz=500e3, a_grid_pa=[0, 1],
            qm_grid_cm2=[0, 1], fs_grid=[0.01, 1], domain_class="whatever",
        )


def test_manifest_roundtrip_and_dupes(tmp_path):
    p = tmp_path / "a.pkl"
    p.write_bytes(b"table")
    e1 = build_entry(
        file="a.pkl", sha256=sha256_file(p), neuron_model="FHnode", fiber_models=["Myel"],
        sonophore_radius_m=16e-9, frequency_hz=500e3, a_grid_pa=[0, 10], qm_grid_cm2=[-1, 1],
        fs_grid=[0.01, 1.0],
    )
    m = build_manifest([e1], lookups_dir=str(tmp_path))
    assert m["entries"][0]["axes"]["A_Pa"]["max"] == 10
    assert verify_manifest(m, tmp_path) == []
    with pytest.raises(ValueError, match="duplicate"):
        build_manifest([e1, dict(e1)])


def test_verify_flags_hash_and_missing(tmp_path):
    p = tmp_path / "a.pkl"
    p.write_bytes(b"table")
    e = build_entry(
        file="a.pkl", sha256="f" * 64, neuron_model="FHnode", fiber_models=["Myel"],
        sonophore_radius_m=16e-9, frequency_hz=500e3, a_grid_pa=[0, 10], qm_grid_cm2=[-1, 1],
        fs_grid=[0.01, 1.0],
    )
    m = build_manifest([e], lookups_dir=str(tmp_path))
    problems = verify_manifest(m, tmp_path)
    assert len(problems) == 1 and "sha256 mismatch" in problems[0]
    e["sha256"] = sha256_file(p)
    p.unlink()
    problems = verify_manifest(m, tmp_path)
    assert len(problems) == 1 and "missing lookup file" in problems[0]
