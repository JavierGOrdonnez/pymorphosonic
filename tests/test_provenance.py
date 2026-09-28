"""Provenance + report tests: SPEC V4bv, V11yv provenance citation."""

from pymorphosonic.provenance import (
    RunRecorder,
    collect_provenance,
    digest_path,
    write_json,
)


def test_digest_file(tmp_path):
    f = tmp_path / "x.bin"
    f.write_bytes(b"abc")
    d = digest_path(f)
    assert len(d) == 64 and d == digest_path(f)


def test_digest_dir_order_independent(tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    for d in (a, b):
        (d / "sub").mkdir(parents=True)
        (d / "sub" / "f.bin").write_bytes(b"same")
        (d / "top.bin").write_bytes(b"top")
    assert digest_path(a) == digest_path(b)
    (b / "top.bin").write_bytes(b"changed")
    assert digest_path(a) != digest_path(b)


def test_provenance_cites_lookup_digest():
    entry = {
        "file": "FHnode_lookups_32nm_500kHz.pkl",
        "sha256": "a" * 64,
        "neuron_model": "FHnode",
        "sonophore_radius_m": 32e-9,
        "frequency_hz": 500e3,
        "domain_class": "reference",
        "axes": {"A_Pa": {"min": 0.0, "max": 600e3, "n": 51}},
    }
    prov = collect_provenance(route="service", params={"fs": 0.8}, bundle_digest="b" * 64,
                              lookup_entry=entry)
    assert prov["lookup"]["sha256"] == "a" * 64
    assert prov["lookup"]["pressure_domain_pa"]["max"] == 600e3
    assert prov["bundle_sha256"] == "b" * 64
    assert prov["schema"] == "pymorphosonic.provenance/1"


def test_recorder_report_and_write(tmp_path):
    rec = RunRecorder()
    rec.check("a", True)
    assert rec.ok
    rec.check("b", False, "why")
    assert not rec.ok
    report = rec.report()
    assert [c["status"] for c in report["checks"]] == ["pass", "fail"]
    path = write_json(tmp_path / "nested" / "report.json", report)
    assert path.is_file()
