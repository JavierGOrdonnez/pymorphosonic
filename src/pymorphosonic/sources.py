"""Service-owned stimulus sources (SPEC I.adapter).

``GammaAcousticSource`` replaces the class previously re-defined inline in every
generated / uploaded ``main.py``. It is defined at module level so pickled
``meta['source']`` resolves by name on analysis (the pipeline already depends on
this), and so the A*gamma invariant can be unit-tested (SPEC V12xn).
"""

from __future__ import annotations

from MorphoSONIC.sources import AbstractAcousticSource, GammaSource

__all__ = ["GammaAcousticSource"]


class GammaAcousticSource(GammaSource, AbstractAcousticSource):
    """Nodewise acoustic drive: distributed amplitude per node = A * gamma_node."""

    def __init__(self, gamma_dict, f, A=None):
        GammaSource.__init__(self, gamma_dict, f=f)
        AbstractAcousticSource.__init__(self, f, A=A)

    def computeDistributedAmps(self, fiber):  # noqa: N802 (upstream API case)
        return {
            k: self.A * v
            for k, v in GammaSource.computeDistributedAmps(self, fiber).items()
        }

    def copy(self):
        return self.__class__(self.gamma_dict, self.f, A=self.A)

    @staticmethod
    def inputs():
        return {**GammaSource.inputs(), **AbstractAcousticSource.inputs()}
