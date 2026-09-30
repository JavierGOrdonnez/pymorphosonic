"""One-shot probe: does 0.8um/5mm unmyelinated fiber conduct at 300 kPa?"""
import logging

import numpy as np
from PySONIC.core import PulsedProtocol
from PySONIC.postpro import detectSpikes
from PySONIC.utils import logger
from MorphoSONIC.models import UnmyelinatedFiber
from MorphoSONIC.sources import GaussianAcousticSource

logger.setLevel(logging.WARNING)

for maxL in (None, 2e-6):
    fib = UnmyelinatedFiber(0.8e-6, fiberL=5e-3, maxNodeL=maxL, a=32e-9, fs=0.8)
    src = GaussianAcousticSource(0, fib.length / 10.0, 500e3, 300e3)
    pp = PulsedProtocol(9 / 1000 + 8e-4, 3e-3, PRF=1000, DC=0.8)
    data, meta = fib.simulate(src, pp, dt=1e-5)
    ids = fib.nodeIDs
    per = [len(detectSpikes(data[i])[0]) for i in ids]
    print("maxNodeL=%s nnodes=%d tcomp=%.1fs spikes first/mid/last=%d/%d/%d "
          "sections_with_spikes=%d/%d"
          % (maxL, len(ids), meta.get("tcomp", 0.0), per[0], per[len(per) // 2],
             per[-1], sum(1 for x in per if x), len(per)))
