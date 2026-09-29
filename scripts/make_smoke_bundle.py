"""Generate the service-route smoke input bundle (SPEC I.io-in target layout).

Writes validation/smoke/{manifest.json, axon_details, gamma_dicts}. The fibre
geometry + protocol MIRROR the legacy fixture (validation/input/main.py:
D=10 um, a=32 nm, fs=1.0, A=100 kPa, tpulse=100 us, toffset=500 us) so that
service-route output can be compared against the legacy route as an
equivalence anchor (CI integration, T15qs).
"""

import json
import pickle
import sys
from pathlib import Path


def main(out_dir: Path, fiber_model: str = "Myel") -> int:
    out_dir.mkdir(parents=True, exist_ok=True)

    # [fascicle, spline, D_um, node_positions(m), type] — same shape as the
    # legacy axon_details entries produced by the LMS pipeline.
    axon_details = [
        [1, [[0.0, 0.0], [10e-6, 0.0]], 10.0,
         [[0.0, 0.0, 0.0], [10e-6, 0.0, 0.0], [20e-6, 0.0, 0.0]], fiber_model],
    ]
    # nodewise relative pressure (gamma); |gamma| <= 1 keeps A_node <= A.
    gamma_dicts = [{"node": [0.0, 0.5, 1.0]}]

    with (out_dir / "axon_details").open("wb") as fp:
        pickle.dump(axon_details, fp, protocol=2)
    with (out_dir / "gamma_dicts").open("wb") as fp:
        pickle.dump(gamma_dicts, fp, protocol=2)

    manifest = {
        "schema": "pymorphosonic.bundle/1",
        "simulation": {
            "sonophore_radius_m": 32e-9,
            "frequency_hz": 500e3,
            "fs": 1.0,
            "amplitude_pa": 100e3,
            "tpulse_s": 100e-6,
            "toffset_s": 500e-6,
            "dt_s": None,
            "fiber_model": "auto",
        },
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    # Platform fidelity: oSPARC delivers uploaded ports as zip files inside
    # INPUT_FOLDER; ship the same bundle as input_bundle.zip as well.
    import zipfile

    with zipfile.ZipFile(out_dir / "input_bundle.zip", "w", zipfile.ZIP_DEFLATED) as zh:
        for name in ("manifest.json", "axon_details", "gamma_dicts"):
            zh.write(out_dir / name, arcname=name)
    print(f"wrote smoke bundle to {out_dir}")
    return 0


if __name__ == "__main__":
    argv = sys.argv[1:]
    sys.exit(main(Path(argv[0]) if argv else Path("validation/smoke"),
                  fiber_model=argv[1] if len(argv) > 1 else "Myel"))
