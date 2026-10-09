#!/usr/bin/env python3
"""Which lookup file does the runtime ACTUALLY open during a simulate()?

Patches NeuronalBilayerSonophore.getLookupFilePath to log every path opened,
then runs one small fiber simulation at (32nm, 500kHz) for fs=1.0 and fs=0.5
against the ext3500 swap dir. Prints the distinct files opened.

  docker run --rm --entrypoint /bin/sh -v $PWD/validation:/v \
      -v $PWD/vendor-manifest:/vgen:ro -v $PWD/vendor/lookups/generated:/gen:ro \
      pymorphosonic-local:latest -c 'python3 /v/visualization/_probe_fs1_serving.py'
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np

GEN = Path("/gen")
VGEN = Path("/vgen")
LOOKUP_DIR = Path("/opt/PySONIC/PySONIC/lookups")
SWAP = Path("/tmp/lk_probe")

import PySONIC.core.nbls as nbls  # noqa: E402
from PySONIC.core import NeuronalBilayerSonophore, PulsedProtocol  # noqa: E402
from PySONIC.neurons import FrankenhaeuserHuxleyNode  # noqa: E402
from MorphoSONIC.models import SennFiber  # noqa: E402
from MorphoSONIC.sources import AbstractAcousticSource, GammaSource  # noqa: E402

OPENED = []


def _log_getLookupFilePath(self, *args, **kwargs):
    fname = self.getLookupFileName(*args, **kwargs)
    p = Path(nbls.LOOKUP_DIR) / fname
    OPENED.append((str(args), str(kwargs), fname,
                  hashlib.sha256(p.read_bytes()).hexdigest()[:16] if p.exists() else "MISSING"))
    return p


NeuronalBilayerSonophore.getLookupFilePath = _log_getLookupFilePath


def main():
    mani = json.loads((VGEN / "lookups-generated-20260930.manifest.json").read_text())
    ext = "FHnode_lookups_32nm_500kHz_ext3500.pkl"
    want = {e["file"]: e["sha256"] for e in mani["entries"]}[ext]
    src = GEN / ext
    assert hashlib.sha256(src.read_bytes()).hexdigest() == want
    shutil.rmtree(SWAP, ignore_errors=True)
    shutil.copytree(LOOKUP_DIR, SWAP)
    shutil.copyfile(src, SWAP / "FHnode_lookups_32nm_500kHz.pkl")
    # deliberately do NOT overwrite FHnode_lookups_fs1.00.pkl here: if the
    # runtime opens it at fs=1.0, the probe shows the GOLDEN digest -> bug
    nbls.LOOKUP_DIR = str(SWAP)
    print("ext3500 digest:", want[:16])

    class GammaAcousticSource(GammaSource, AbstractAcousticSource):
        def __init__(self, gamma_dict, f, A=None):
            GammaSource.__init__(self, gamma_dict, f=f)
            AbstractAcousticSource.__init__(self, f, A=A)

        def computeDistributedAmps(self, fiber):
            return {k: self.A * v for k, v in
                    GammaSource.computeDistributedAmps(self, fiber).items()}

    for fs, amp in [(1.0, 2e6), (0.5, 2e6), (1.0, 1e5)]:
        OPENED.clear()
        gd = {k: np.ones(len(v)) for k, v in
              SennFiber(10e-6, nnodes=1, a=32e-9, fs=fs).sections.items()}
        fiber = SennFiber(10e-6, nnodes=1, a=32e-9, fs=fs)
        try:
            fiber.simulate(GammaAcousticSource(gd, f=500e3, A=amp),
                           PulsedProtocol(1e-4, 5e-4), dt=1e-5)
        except Exception as err:
            print("  (simulate raised:", str(err)[:80], ")")
        print(f"\nfs={fs} amp={amp:.0e}:")
        seen = {}
        for a_, k_, fname, sha in OPENED:
            seen.setdefault(fname, set()).add((a_, k_, sha))
        for fname, hits in seen.items():
            for a_, k_, sha in hits:
                print(f"  opened {fname}  sha={sha}  args={a_} kwargs={k_}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
