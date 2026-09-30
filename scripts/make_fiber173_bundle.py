"""Build the T19ub baseline bundle from the LMS metric_single population (R4hp).

Reproduces the HANDOFF bounded-fibre anchor: fiber index 173 of
ToPymorphosonic/data/outputs/metric_single (D=0.65 um, 2175-node Unmyel),
driven by population-normalised pressure exactly as LMS
NeuronSim/src/main.py does: gamma = pressure_at_nodes[i] / p_max, with p_max
taken over ALL axons (population normalisation, NOT per-axon), then
A_node = AMPLITUDE * gamma at the pinned defaults AMPLITUDE=100 kPa,
FREQ=500 kHz, SONOPHORE_RADIUS=32 nm; protocol TPULSE=1 ms + 4 ms post
(HANDOFF: TPULSE=1e-3 T_SIM_MS=5, adaptive CVODE -> dt None).

Anchor verdict on the LMS host (2026-09-16): completed 29.04 s, one
2175-node result, activation 0/1. Acceptance here: service rc=0, zip schema,
provenance cites the golden SUseg table, zero AP crossings, finite Vm.

Usage: make_fiber173_bundle.py [OUT_DIR] [LMS_SINGLE_OUTPUT_DIR]
"""

import hashlib
import json
import pickle
import sys
import zipfile
from pathlib import Path

import numpy as np

FIBER_INDEX = 173
EXPECTED_NODES = 2175
EXPECTED_MODEL = "Unmyel"

MANIFEST = {
    "schema": "pymorphosonic.bundle/1",
    "simulation": {
        "sonophore_radius_m": 32e-9,
        "frequency_hz": 500e3,
        "fs": 1.0,
        "amplitude_pa": 100e3,          # LMS AMPLITUDE_DEFAULT
        "tpulse_s": 1e-3,               # HANDOFF TPULSE=1e-3
        "toffset_s": 4e-3,              # T_SIM_MS=5 -> 4 ms post-stimulus
        "dt_s": None,                   # adaptive CVODE, as in the anchor run
        "fiber_model": "auto",
    },
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(out_dir: Path, src_dir: Path) -> int:
    ad_path, pn_path = src_dir / "axon_details.pkl", src_dir / "pressure_at_nodes.pkl"
    if not ad_path.is_file() or not pn_path.is_file():
        raise SystemExit(f"missing LMS inputs under {src_dir}")

    axon_details = pickle.load(open(ad_path, "rb"))
    pressure_at_nodes = pickle.load(open(pn_path, "rb"))

    # population normalisation exactly like NeuronSim/src/main.py:196-199
    all_p = np.concatenate([np.asarray(p, dtype=float).ravel()
                            for p in pressure_at_nodes])
    p_max = float(all_p.max()) if all_p.max() > 0.0 else 1.0

    ad = axon_details[FIBER_INDEX]
    assert float(ad[2]) == 0.65 and len(ad[3]) == EXPECTED_NODES, \
        f"fiber[{FIBER_INDEX}] drifted from anchor (D={ad[2]}, nnodes={len(ad[3])})"
    assert len(ad) > 4 and ad[4] == EXPECTED_MODEL, f"model={ad[4]!r}"

    gamma = np.asarray(pressure_at_nodes[FIBER_INDEX], dtype=np.float64) / p_max
    assert len(gamma) == EXPECTED_NODES
    assert (gamma >= 0).all() and (gamma <= 1 + 1e-12).all(), "gamma outside [0,1]"

    bundle = [ad]
    gammas = [{"node": gamma}]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "axon_details").write_bytes(pickle.dumps(bundle, protocol=2))
    (out_dir / "gamma_dicts").write_bytes(pickle.dumps(gammas, protocol=2))
    (out_dir / "manifest.json").write_text(json.dumps(MANIFEST, indent=2) + "\n")
    with zipfile.ZipFile(out_dir / "input_bundle.zip", "w", zipfile.ZIP_DEFLATED) as zh:
        for name in ("manifest.json", "axon_details", "gamma_dicts"):
            zh.write(out_dir / name, arcname=name)

    report = {
        "source_dir": str(src_dir),
        "source_sha256": {"axon_details.pkl": _sha256(ad_path),
                          "pressure_at_nodes.pkl": _sha256(pn_path)},
        "fiber_index": FIBER_INDEX, "D_um": 0.65, "nnodes": EXPECTED_NODES,
        "model": EXPECTED_MODEL, "p_max_pa": p_max,
        "gamma_min": float(gamma.min()), "gamma_max": float(gamma.max()),
        "gamma_mean": float(gamma.mean()),
        "anchor": {"host_wall_s": 29.04, "activation": "0/1",
                   "source": "LMS HANDOFF-NeuronSim-PyMorphoSONIC.md 2026-09-16"},
    }
    (out_dir / "bundle_provenance.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    argv = sys.argv[1:]
    out = Path(argv[0]) if argv else Path("validation/fiber173")
    src = Path(argv[1]) if len(argv) > 1 else Path(
        "/home/ordonez/osparc-pipelines/LMSUltrasoundPipeline"
        "/ToPymorphosonic/data/outputs/metric_single")
    sys.exit(main(out, src))
