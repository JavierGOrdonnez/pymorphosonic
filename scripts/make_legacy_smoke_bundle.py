"""Create a 2-fibre LEGACY-route smoke fixture from the real validation input.

The shipped legacy fixture (validation/input/weird_zip_name.zip) carries 524
axons — fine as a local equivalence anchor, too slow for CI. This writes
validation/input-legacy/ with the SAME main.py and the first two fibres of the
original pickles (C8: legacy route stays smoke-tested, cheaply).
"""

import pickle
import shutil
import sys
import zipfile
from pathlib import Path


def _first(payload, n):
    return payload[:n]


def main(root: Path) -> int:
    src_zip = root / "validation/input/weird_zip_name.zip"
    dst = root / "validation/input-legacy"
    if not src_zip.is_file():
        print(f"missing legacy fixture: {src_zip}", file=sys.stderr)
        return 1
    dst.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(src_zip) as z:
        axon_details = pickle.loads(z.read("axon_details"))
        gamma_dicts = pickle.loads(z.read("gamma_dicts"))
        main_py = z.read("main.py")

    axon_small = _first(axon_details, 2)
    gamma_small = _first(gamma_dicts, 2)
    with (dst / "axon_details").open("wb") as fp:
        pickle.dump(axon_small, fp, protocol=2)
    with (dst / "gamma_dicts").open("wb") as fp:
        pickle.dump(gamma_small, fp, protocol=2)
    (dst / "main.py").write_bytes(main_py)
    shutil.rmtree(dst / "__pycache__", ignore_errors=True)
    print(f"wrote legacy smoke fixture ({len(axon_small)} fibres) to {dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")))
