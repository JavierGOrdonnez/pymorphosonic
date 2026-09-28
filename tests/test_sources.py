"""GammaAcousticSource invariant tests with a stubbed MorphoSONIC: SPEC V12xn."""

import importlib
import sys
import types

import pytest


@pytest.fixture()
def sources_mod(monkeypatch):
    pkg = types.ModuleType("MorphoSONIC")
    mod = types.ModuleType("MorphoSONIC.sources")

    class GammaSource:
        def __init__(self, gamma_dict, f=None):
            self.gamma_dict = gamma_dict
            self.f = f

        def computeDistributedAmps(self, fiber):
            # emulate upstream: flat {nodeID: gamma} scalars
            out = {}
            nid = 0
            for sec, vals in self.gamma_dict.items():
                for v in vals:
                    out[(sec, nid)] = v
                    nid += 1
            return out

        @staticmethod
        def inputs():
            return {"gamma_dict": "GammaSource", "f": "f"}

    class AbstractAcousticSource:
        def __init__(self, f, A=None):
            self.f = f
            self.A = A

        @staticmethod
        def inputs():
            return {"A": "A"}

    mod.GammaSource = GammaSource
    mod.AbstractAcousticSource = AbstractAcousticSource
    pkg.sources = mod
    monkeypatch.setitem(sys.modules, "MorphoSONIC", pkg)
    monkeypatch.setitem(sys.modules, "MorphoSONIC.sources", mod)
    sys.modules.pop("pymorphosonic.sources", None)
    m = importlib.import_module("pymorphosonic.sources")
    yield m
    sys.modules.pop("pymorphosonic.sources", None)


def test_distributed_amplitudes_are_A_times_gamma(sources_mod):
    gamma = {"node": [0.0, 0.5, 1.0]}
    src = sources_mod.GammaAcousticSource(gamma, f=500e3, A=100e3)
    amps = src.computeDistributedAmps(fiber=None)
    assert len(amps) == 3
    assert list(amps.values()) == [0.0, 50e3, 100e3]


def test_uniform_gamma_scales_linearly_with_A(sources_mod):
    gamma = {"node": [1.0] * 4}
    for amp, expect in ((0.0, [0.0] * 4), (250e3, [250e3] * 4), (1.5e6, [1.5e6] * 4)):
        src = sources_mod.GammaAcousticSource(gamma, f=500e3, A=amp)
        assert list(src.computeDistributedAmps(None).values()) == expect


def test_copy_preserves_identity(sources_mod):
    gamma = {"node": [0.25]}
    src = sources_mod.GammaAcousticSource(gamma, f=500e3, A=120e3)
    dup = src.copy()
    assert dup.A == src.A and dup.f == src.f and dup.gamma_dict is gamma


def test_inputs_merged_from_bases(sources_mod):
    assert sources_mod.GammaAcousticSource.inputs() == {"gamma_dict": "GammaSource", "f": "f", "A": "A"}


def test_module_level_class_is_picklable_by_name(sources_mod):
    import pickle

    src = sources_mod.GammaAcousticSource({"node": [1.0]}, f=500e3, A=1.0)
    payload = pickle.dumps(src)
    restored = pickle.loads(payload)
    assert type(restored).__name__ == "GammaAcousticSource"
    assert type(restored).__module__ == "pymorphosonic.sources"
