"""LUT domain safety tests: SPEC V5gr, V6mw, V7fm."""

import pytest

from pymorphosonic.lookup_guard import (
    LookupRangeError,
    SimRequest,
    validate_drives,
    validate_request,
)
from pymorphosonic.lookup_manifest import build_entry, build_manifest


def _fh_entry(file="FHnode_lookups_32nm_500kHz.pkl", radius=32e-9, amax=600e3):
    return build_entry(
        file=file,
        sha256="0" * 64,
        neuron_model="FHnode",
        fiber_models=["Myel"],
        sonophore_radius_m=radius,
        frequency_hz=500e3,
        a_grid_pa=[0.0, 100.0, amax],
        qm_grid_cm2=[-1.9e-3, 0.0, 1.0e-3],
        fs_grid=[0.01, 0.5, 1.0],
        domain_class="reference" if amax <= 600e3 else "extended",
    )


def _manifest(*entries):
    return build_manifest(list(entries))


def _req(**over):
    base = dict(fiber_model="Myel", sonophore_radius_m=32e-9, frequency_hz=500e3,
                fs=0.8, amplitude_pa=100e3, gamma_min=0.0, gamma_max=1.0)
    base.update(over)
    return SimRequest(**base)


def test_in_range_passes_and_returns_entry():
    m = _manifest(_fh_entry())
    entry = validate_request(_req(), m)
    assert entry["file"].startswith("FHnode_lookups_32nm")


def test_two_tables_prefer_tightest_covering_domain():
    # V10eh: reference + extended share a/f identity; guard must pick the
    # tightest table that COVERS the request, deterministically (V5gr).
    ref = _fh_entry(amax=600e3)
    ext = _fh_entry(file="FHnode_lookups_32nm_500kHz_ext3500.pkl", amax=3.5e6)
    for manifest in (_manifest(ref, ext), _manifest(ext, ref)):  # order-independent
        assert validate_request(_req(amplitude_pa=100e3), manifest)["file"] == ref["file"]
        picked = validate_request(_req(amplitude_pa=1.5e6), manifest)
        assert picked["file"] == ext["file"]  # only extended covers 1.5 MPa


def test_two_tables_reject_beyond_widest_cites_widest_grid():
    ref = _fh_entry(amax=600e3)
    ext = _fh_entry(file="FHnode_lookups_32nm_500kHz_ext3500.pkl", amax=3.5e6)
    m = _manifest(ref, ext)
    with pytest.raises(LookupRangeError) as exc:
        validate_request(_req(amplitude_pa=4.0e6), m)
    # diagnostic cites the best achievable grid (extended), never silently passes
    assert "3500000" in str(exc.value)
    assert ext["file"] in str(exc.value)


def test_above_pressure_domain_rejected():
    m = _manifest(_fh_entry())
    with pytest.raises(LookupRangeError, match="exceeds LUT pressure grid"):
        validate_request(_req(amplitude_pa=1.5e6), m)
    # boundary equality is fine
    assert validate_request(_req(amplitude_pa=600e3), m)


def test_extended_table_accepts_high_amplitude():
    m = _manifest(_fh_entry(amax=3500e3, file="FHnode_lookups_32nm_500kHz_extended.pkl"))
    assert validate_request(_req(amplitude_pa=3.0e6), m)


def test_unmyelinated_fails_pre_sim():
    m = _manifest(_fh_entry())
    with pytest.raises(LookupRangeError, match="unmyelinated lookup missing"):
        validate_request(_req(fiber_model="Unmyel"), m)


def _useg_entry(file="SUseg_lookups_32nm_500kHz.pkl", radius=32e-9, amax=600e3):
    return build_entry(
        file=file,
        sha256="1" * 64,
        neuron_model="SUseg",
        fiber_models=["Unmyel"],
        sonophore_radius_m=radius,
        frequency_hz=500e3,
        a_grid_pa=[0.0, 100.0, amax],
        qm_grid_cm2=[-8.5e-4, 0.0, 5.0e-4],
        fs_grid=[0.01, 0.5, 1.0],
        domain_class="reference" if amax <= 600e3 else "extended",
    )


def test_unmyelinated_routes_to_suseg_entry():
    # R7un: a manifested SUseg table (SundtSegment) serves Unmyel requests;
    # myelinated requests must never be served by it and vice versa.
    m = _manifest(_fh_entry(), _useg_entry())
    entry = validate_request(_req(fiber_model="Unmyel"), m)
    assert entry["file"] == "SUseg_lookups_32nm_500kHz.pkl"
    assert entry["neuron_model"] == "SUseg"
    assert validate_request(_req(), m)["file"].startswith("FHnode")


def test_unmyelinated_respects_suseg_pressure_domain():
    m = _manifest(_fh_entry(), _useg_entry())
    with pytest.raises(LookupRangeError, match="exceeds LUT pressure grid"):
        validate_request(_req(fiber_model="Unmyel", amplitude_pa=1.5e6), m)


def test_radius_mismatch_rejected():
    m = _manifest(_fh_entry(radius=16e-9))
    with pytest.raises(LookupRangeError, match="identity"):
        validate_request(_req(), m)


def test_fs_out_of_axis_rejected():
    m = _manifest(_fh_entry())
    with pytest.raises(LookupRangeError, match="outside LUT fs axis"):
        validate_request(_req(fs=1.5), m)


def test_frequency_mismatch_rejected():
    m = _manifest(_fh_entry())
    with pytest.raises(LookupRangeError, match="identity"):
        validate_request(_req(frequency_hz=1e6), m)


def _params(**over):
    base = dict(sonophore_radius_m=32e-9, frequency_hz=500e3, fs=0.8, amplitude_pa=100e3)
    base.update(over)
    return base


def test_population_validate_ok():
    m = _manifest(_fh_entry())
    gammas = [{"node": [0.0, 0.5, 1.0]}, {"node": [0.2, 0.4]}]
    entry = validate_drives(_params(), m, gammas)
    assert entry["domain_class"] == "reference"


def test_population_flags_offending_fiber():
    m = _manifest(_fh_entry())
    # fiber#0 in range (max 0.5*1e6=500e3 Pa); fiber#1 violates (1.7*1e6 Pa > 600e3)
    gammas = [{"node": [0.0, 0.5]}, {"node": [1.7]}]
    with pytest.raises(LookupRangeError, match="fiber#1"):
        validate_drives(_params(amplitude_pa=1e6), m, gammas)


def test_mixed_models_require_both_tables():
    m = _manifest(_fh_entry())
    gammas = [{"node": [0.5]}, {"node": [0.5]}]
    params = _params(fiber_models=["Myel", "Unmyel"])
    with pytest.raises(LookupRangeError, match="fiber#1: unmyelinated lookup missing"):
        validate_drives(params, m, gammas)


def test_empty_gamma_rejected():
    m = _manifest(_fh_entry())
    with pytest.raises(LookupRangeError, match="empty gamma"):
        validate_drives(_params(), m, [{"node": []}])
