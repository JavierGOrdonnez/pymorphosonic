"""Measure out-of-grid amplitude behavior of a pinned MorphoSONIC runtime.

SPEC V14br: whether the pinned runtime silently CLAMPS, extrapolates, or
errors past the LUT A-grid max (R1xp) must be MEASURED, not assumed.

Run inside a service image (which ships PySONIC/MorphoSONIC + FHnode LUTs):

    docker run --rm -v $PWD/src:/mnt/src:ro -v $PWD/scripts:/mnt/scripts:ro \
      -v $PWD/validation/out-of-range:/out -e PYTHONPATH=/mnt/src \
      --entrypoint /bin/sh IMAGE -c \
      "python3 /mnt/scripts/probe_lut_clamp.py /out/probe-IMAGE.json"

The probe simulates the SAME uniform-drive fibre (gamma=1 -> A_node = A) at
amplitudes straddling the FHnode 32 nm / 500 kHz grid max (600 kPa). If the
response above the grid max is byte-identical to the response AT the max, the
runtime clamps silently; if it keeps changing, it extrapolates; raising
counts as loud rejection (the behavior our guard also enforces pre-sim).
"""

import json
import sys
import traceback

import numpy as np
from PySONIC.core import PulsedProtocol
from MorphoSONIC.models import SennFiber

from pymorphosonic.sources import GammaAcousticSource

AMPS_PA = [0.0, 300e3, 600e3, 600001.0, 900e3, 1.5e6]
GRID_MAX_PA = 600e3
A_M, F_HZ, FS, D_M, N_NODES = 3.2e-8, 500e3, 1.0, 10e-6, 3
VARS = ("Vm", "Qm")  # Vm saturates when spiking; Qm tracks the acoustic->charge drive
N_RESAMPLE = 2001


def series_arrays(data) -> dict:
    """Collect {t, var...: arrays resampled onto a COMMON time grid.

    Pinned MorphoSONIC returns a SpatiallyExtendedTimeSeries keyed by section
    (node0, node1, ...); each section is a TimeSeries whose 'Vm'/'Qm'/'t'
    entries are pandas Series. Adaptive stepping gives different lengths per
    run, so bitwise array comparison is meaningless — resample instead.
    """
    sections = list(data.keys())
    t_ref = np.asarray(data[sections[0]]["t"], dtype=float)
    lo, hi = float(t_ref.min()), float(t_ref.max())
    grid = np.linspace(lo, hi, N_RESAMPLE)
    out = {}
    for var in VARS:
        vals = []
        for section in sections:
            col = data[section][var]
            ts = np.asarray(data[section]["t"], dtype=float)
            vs = col.to_numpy() if hasattr(col, "to_numpy") else np.asarray(col, dtype=float)
            vals.append(np.interp(grid, ts, vs))
        out[var] = np.concatenate(vals)
    out["t_grid"] = grid
    out["t_span"] = [lo, hi]
    return out


def run_one(amp_pa: float) -> dict:
    fiber = SennFiber(D_M, nnodes=N_NODES, a=A_M, fs=FS)
    source = GammaAcousticSource({"node": np.ones(N_NODES)}, f=F_HZ, A=amp_pa)
    data, _meta = fiber.simulate(source, PulsedProtocol(1e-4, 5e-4))
    arrays = series_arrays(data)
    return {
        "peak_abs_mV": float(np.nanmax(np.abs(arrays["Vm"]))),
        "peak_Qm": float(np.nanmax(np.abs(arrays["Qm"]))),
        "n_raw": {sec: len(data[sec]["Vm"]) for sec in data.keys()},
        "_arrays": {k: arrays[k].tolist() for k in VARS},
    }


def _max_diff(a: dict, b: dict, var: str) -> float:
    import numpy as _np

    xa = _np.asarray(a["_arrays"][var])
    xb = _np.asarray(b["_arrays"][var])
    if xa.shape != xb.shape:
        return float("inf")
    return float(_np.max(_np.abs(xa - xb))) if xa.size else 0.0


def main() -> int:
    out_path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/probe-lut-clamp.json"
    results = {}
    for amp in AMPS_PA:
        try:
            results[str(amp)] = run_one(amp)
        except Exception as err:  # noqa: BLE001 — probe records any failure mode
            results[str(amp)] = {"error": f"{type(err).__name__}: {err}",
                                 "trace": traceback.format_exc(limit=4)}
        shown = {k: v for k, v in results[str(amp)].items() if not k.startswith("_")}
        print(f"A={amp:>12.1f} Pa -> {shown}", flush=True)

    at_max = results[str(GRID_MAX_PA)]
    above_amps = (600001.0, 900e3, 1.5e6)
    above = [results[str(a)] for a in above_amps]

    if "error" in at_max:
        verdict = f"INCONCLUSIVE: runtime failed even AT grid max: {at_max['error']}"
    elif any("error" in r for r in above):
        n_ok = sum(1 for r in above if "error" not in r)
        verdict = ("RAISES past grid max (loud rejection) for "
                   f"{3 - n_ok}/3 above-grid amplitudes, ok for {n_ok}/3")
    else:
        diffs = {
            str(a): {v: _max_diff(at_max, results[str(a)], v) for v in VARS}
            for a in above_amps
        }
        results["max_abs_diff_vs_grid_max"] = diffs
        # Decision rule: measure in-grid sensitivity (300->600 kPa response
        # change) and compare it to the drift observed above the grid max.
        below = results.get(str(300e3), {})
        s_v = abs(at_max["peak_abs_mV"] - below.get("peak_abs_mV", 0.0))  # mV / 300kPa
        peaks = {a: results[str(a)]["peak_abs_mV"] for a in above_amps}
        drift = max(abs(p - at_max["peak_abs_mV"]) for p in peaks.values())
        monotonic = (peaks[900e3] - peaks[600001.0]) * (peaks[1.5e6] - peaks[900e3]) >= 0
        results["in_grid_sensitivity_mV_per_300kPa"] = s_v
        results["above_grid_drift_mV"] = drift
        if s_v > 0 and drift < 0.01 * s_v:
            verdict = (
                f"CLAMPED/SATURATES: above grid max the response drifts only "
                f"{drift:.3f} mV vs {s_v:.1f} mV in-grid sensitivity, and is "
                f"{'monotonic' if monotonic else 'NON-monotonic'} in A above the "
                "grid -> the LUT-mediated drive saturates at the 600 kPa edge and "
                "the runtime NEVER raises: out-of-grid results are SILENTLY invalid"
            )
        elif s_v > 0 and drift > 0.5 * s_v:
            verdict = ("EXTRAPOLATES: responses above grid max keep scaling with A "
                       "(same order as in-grid sensitivity)")
        else:
            verdict = "INCONCLUSIVE: sub-threshold deviations — inspect raw results"
        print("diffs vs 600 kPa:", diffs, flush=True)
        print("diffs vs 600 kPa:", diffs, flush=True)

    results["verdict"] = verdict
    print("VERDICT:", verdict, flush=True)
    for entry in results.values():
        if isinstance(entry, dict):
            entry.pop("_arrays", None)  # keep the committed evidence file small
    with open(out_path, "w") as fp:
        json.dump(results, fp, indent=2)
    print("wrote", out_path, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
