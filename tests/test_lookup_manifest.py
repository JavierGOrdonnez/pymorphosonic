"""Manifest tooling tests: SPEC V11yv, V13sb."""

import json
import pickle

import pytest

np = pytest.importorskip("numpy")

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


# ── pinned-pysonic pickle layout (measured in image 0.1.2) ───────────────────


def _write_lut_pkl(tmp_path, name):
    import pickle

    np = pytest.importorskip("numpy")
    refs = {
        "a": np.array([32e-9]),
        "f": np.array([500e3]),
        "A": np.linspace(0.0, 600e3, 51),
        "Q": np.linspace(-1.9e-3, 1.0e-3, 5),
        "fs": np.linspace(0.01, 1.0, 4),
    }
    tables = {"V": np.zeros((1, 1, 51, 5, 4))}
    path = tmp_path / name
    path.write_bytes(pickle.dumps({"refs": refs, "tables": tables}))
    return path


def test_load_pkl_entry_real_layout(tmp_path):
    from pymorphosonic.lookup_manifest import load_pkl_entry

    path = _write_lut_pkl(tmp_path, "FHnode_lookups_32nm_500kHz.pkl")
    entry = load_pkl_entry(path)
    assert entry["neuron_model"] == "FHnode"
    assert entry["fiber_models"] == ["Myel"]
    assert entry["axes"]["A_Pa"]["n"] == 51
    assert entry["axes"]["A_Pa"]["max"] == pytest.approx(600e3)
    assert entry["axes"]["fs"]["min"] == pytest.approx(0.01)
    assert entry["sonophore_radius_m"] == pytest.approx(32e-9)
    assert entry["frequency_hz"] == pytest.approx(500e3)


def test_load_pkl_entry_suseg_routes_unmyelinated(tmp_path):
    # R7un: SUseg (SundtSegment) identity infers from the file stem and
    # defaults to serving Unmyel fibre models.
    from pymorphosonic.lookup_manifest import load_pkl_entry

    path = _write_lut_pkl(tmp_path, "SUseg_lookups_32nm_500kHz.pkl")
    entry = load_pkl_entry(path)
    assert entry["neuron_model"] == "SUseg"
    assert entry["fiber_models"] == ["Unmyel"]


def test_cli_merge_appends_and_refuses_duplicates(tmp_path):
    # T20wn: extended-class tables live BESIDE reference ones in ONE manifest
    # (guard selects tightest covering domain; V10eh identity-distinctness).
    from pymorphosonic import lookup_manifest as lm

    _write_lut_pkl(tmp_path, "FHnode_lookups_32nm_500kHz.pkl")
    ext = np.linspace(0.0, 3.5e6, 51)
    p = tmp_path / "FHnode_lookups_32nm_500kHz_ext3500.pkl"
    p.write_bytes(pickle.dumps({"refs": {
        "a": np.array([32e-9]), "f": np.array([500e3]), "A": ext,
        "Q": np.linspace(-1.9e-3, 1.0e-3, 5), "fs": np.linspace(0.01, 1.0, 4)},
        "tables": {"V": np.zeros((1, 1, 51, 5, 4))}}, protocol=2))
    out = tmp_path / "m.json"
    assert lm.main([str(tmp_path), "--out", str(out),
                    "--include", "FHnode_lookups_32nm_500kHz.pkl"]) == 0
    assert lm.main([str(tmp_path), "--out", str(out), "--merge",
                    "--domain-class", "extended",
                    "--include", "FHnode_lookups_32nm_500kHz_ext3500.pkl"]) == 0
    m = json.loads(out.read_text())
    classes = {e["file"]: e["domain_class"] for e in m["entries"]}
    assert classes["FHnode_lookups_32nm_500kHz.pkl"] == "reference"
    assert classes["FHnode_lookups_32nm_500kHz_ext3500.pkl"] == "extended"
    # re-merging the same file must fail (no silent duplication)
    assert lm.main([str(tmp_path), "--out", str(out), "--merge",
                    "--include", "FHnode_lookups_32nm_500kHz.pkl"]) != 0


def test_load_pkl_entry_unknown_model(tmp_path):
    from pymorphosonic.lookup_manifest import load_pkl_entry

    path = _write_lut_pkl(tmp_path, "Cm_lkp_32nm.pkl")
    with pytest.raises(ValueError, match="mapping unknown for neuron model 'Cm'"):
        load_pkl_entry(path)
    # explicit override is allowed
    entry = load_pkl_entry(path, neuron_model="FHnode")
    assert entry["neuron_model"] == "FHnode"


def test_load_pkl_entry_rejects_foreign_layout(tmp_path):
    import pickle

    from pymorphosonic.lookup_manifest import load_pkl_entry

    path = tmp_path / "FHnode_lookups_x.pkl"
    path.write_bytes(pickle.dumps({"not_refs": {}}))
    with pytest.raises(ValueError, match="unexpected pickle layout"):
        load_pkl_entry(path)
