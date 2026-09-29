"""Service route parameter + alignment tests: SPEC V12xn, guard ordering."""

import pickle

import pytest

from pymorphosonic import service_runner
from pymorphosonic.lookup_guard import LookupRangeError
from pymorphosonic.lookup_manifest import build_entry, build_manifest
from pymorphosonic.runner import ServiceError

GOOD = dict(sonophore_radius_m=32e-9, frequency_hz=500e3, fs=0.8,
            amplitude_pa=100e3, tpulse_s=1e-4, toffset_s=5e-4)


def _manifest_json():
    e = build_entry(
        file="FHnode_lookups_32nm_500kHz.pkl", sha256="0" * 64, neuron_model="FHnode",
        fiber_models=["Myel"], sonophore_radius_m=32e-9, frequency_hz=500e3,
        a_grid_pa=[0.0, 600e3], qm_grid_cm2=[-1.9e-3, 1.0e-3], fs_grid=[0.01, 1.0],
    )
    return build_manifest([e])


def test_params_happy():
    p = service_runner.params_from_manifest({"simulation": GOOD})
    assert p["dt_s"] is None and p["fiber_model"] == "auto"


def test_params_missing_key():
    bad = dict(GOOD)
    del bad["amplitude_pa"]
    with pytest.raises(ServiceError, match="amplitude_pa"):
        service_runner.params_from_manifest({"simulation": bad})


@pytest.mark.parametrize("key,value", [("fs", 0.0), ("fs", 1.5), ("amplitude_pa", -1), ("tpulse_s", 0)])
def test_params_range_checks(key, value):
    bad = dict(GOOD)
    bad[key] = value
    with pytest.raises(ServiceError):
        service_runner.params_from_manifest({"simulation": bad})


def _mk_bundle(tmp_path, amplitude):
    sim = dict(GOOD, amplitude_pa=amplitude)
    (tmp_path / "manifest.json").write_text('{"simulation": %s}' % __import__("json").dumps(sim))
    axons = [[1, 2, 10.0, [[0.0], [1.0], [2.0]], "Myel"]]
    gammas = [{"node": [0.0, 0.5, 1.0]}]
    with (tmp_path / "axon_details").open("wb") as f:
        pickle.dump(axons, f)
    with (tmp_path / "gamma_dicts").open("wb") as f:
        pickle.dump(gammas, f)
    lut_dir = tmp_path / "lut"
    lut_dir.mkdir()
    mpath = lut_dir / "lookups-manifest.json"
    mpath.write_text(__import__("json").dumps(_manifest_json()))
    return mpath


def test_gamma_lists_coerced_to_arrays():
    # MorphoSONIC GammaSource.gamma_range calls v.min() per section (numpy API);
    # plain-list producers must be normalized at the boundary.
    import numpy as np

    out = service_runner._coerce_gamma_arrays([{"node": [0.0, 0.5, 1.0]}])
    assert isinstance(out[0]["node"], np.ndarray)
    assert out[0]["node"].min() == 0.0 and out[0]["node"].max() == 1.0


def test_guard_blocks_before_heavy_import(tmp_path, monkeypatch):
    mpath = _mk_bundle(tmp_path, amplitude=1.5e6)
    monkeypatch.setenv("PYMORPHOSONIC_LOOKUPS_MANIFEST", str(mpath))
    params = service_runner.params_from_manifest({"simulation": dict(GOOD, amplitude_pa=1.5e6)})
    with pytest.raises(LookupRangeError, match="fiber#0"):
        service_runner.run_service(tmp_path, tmp_path / "results", params)


def test_guard_passes_then_reaches_heavy_stack(tmp_path, monkeypatch):
    mpath = _mk_bundle(tmp_path, amplitude=100e3)
    monkeypatch.setenv("PYMORPHOSONIC_LOOKUPS_MANIFEST", str(mpath))
    params = service_runner.params_from_manifest({"simulation": dict(GOOD, amplitude_pa=100e3)})
    # Host has no PySONIC: guard must have passed, then the image-only import fails.
    with pytest.raises(ModuleNotFoundError):
        service_runner.run_service(tmp_path, tmp_path / "results", params)


def test_missing_lookups_manifest_fails(monkeypatch, tmp_path):
    monkeypatch.setenv("PYMORPHOSONIC_LOOKUPS_MANIFEST", str(tmp_path / "nope.json"))
    axons = [[1, 2, 10.0, [[0.0]], "Myel"]]
    gammas = [{"node": [0.5]}]
    with (tmp_path / "axon_details").open("wb") as f:
        pickle.dump(axons, f)
    with (tmp_path / "gamma_dicts").open("wb") as f:
        pickle.dump(gammas, f)
    params = service_runner.params_from_manifest({"simulation": GOOD})
    with pytest.raises(ServiceError, match="lookups manifest missing"):
        service_runner.run_service(tmp_path, tmp_path / "results", params)


def test_alignment_node_count():
    axons = [[1, 2, 10.0, [[0.0], [1.0]], "Myel"]]
    gammas = [{"node": [0.5]}]
    with pytest.raises(ServiceError, match="node count"):
        service_runner._check_node_alignment(axons, gammas)


def test_alignment_length_mismatch():
    with pytest.raises(ServiceError, match="length differ"):
        service_runner._check_node_alignment([], [{"node": [0.1]}])


def test_fiber_models_mapping():
    axons = [[1, 2, 10.0, [0.0], "Myel"], [1, 3, 0.8, [0.0], "Unmyel"], [1, 4, 5.0, [0.0]]]
    assert service_runner._fiber_models(axons) == ["Myel", "Unmyel", "Myel"]
    with pytest.raises(ServiceError, match="malformed"):
        service_runner._fiber_models([["junk"]])
