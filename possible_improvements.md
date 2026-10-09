# Possible improvements — pressure scaling & proportionality

Context: validation of the claim *"I scaled the k-Wave source pressure and everything
else scaled proportionally."* Verdict (notebook §9, fig 10
`validation/visualization/figures/fig10_proportionality_ledger.png`): the **drive**
scales exactly (`gamma_max` identical to 15 digits across 0.65–3 MPa — one stored
k-Wave solve, A multiplied at sim time), but the **response** does not: voltage
saturates (×2 drive → ×1.28, ×3 → ~×1.0), cable-injected wings run superlinear
(×3–5 median, p90 ×40), and recruitment is sublinear (×3 drive → ×2.54 nodes).

Short answer first: nothing is broken — the non-proportional response is physics
(LUT rectification saturation + cable coupling), not a pipeline bug. The fix lives
at the usage/prediction layer.

## Is there a linear operating window? — No (verified)

Checked every amplitude ladder in `data/`:

- Golden ladder 10–600 kPa (`sweep.json`, myel uniform-γ): sub-threshold end is
  *super*linear (depol/A climbs 0.34 → 1.35 mV/MPa — rectifier turn-on), and by
  200 kPa the response is already at the AP/saturation wall (113 mV, D(2A)/D(A) = 1.00).
- `fs` ladder 200→400 kPa (`param_sweep.json`): ratios 1.28–1.29 (fs ≤ 0.5), 1.00–1.01 (fs ≥ 0.8).
- Extended ladder 1→3 MPa (`param_sweep_ext.json`): ratios 0.97–1.04.

There is **no amplitude window anywhere in the data where ×2 drive → ×2 voltage.**

## 1. Keep the pipeline as-is (no fix needed)

The exact scaling of pressure is a *feature*: one k-Wave solve, γ reused for every A.
That is why `gamma_max` matches to 15 digits (`0.998680887476556`) across all six
extended runs. Don't "fix" it.

## 2. Fix the prediction habit — interpolate, don't multiply

To predict Vm or recruitment at a new amplitude, do **not** scale a known result
by k. γ is unchanged, so `A_node(new) = k · A_node(old)` and the answer comes from
re-reading the LUT / existing run ladder at that pressure. All six extended
fiber173 runs already exist (0.65 / 1 / 1.5 / 2 / 2.5 / 3 MPa) — for anything
inside that range, interpolate per-node between neighbouring runs.

Suggested action: add a small `scale_predict(A_new)` helper to the notebook that
does exactly this and prints a check against the real runs, as a worked demo in §9.

## 3. Use the right knob per job

| Goal | Knob | Why |
| --- | --- | --- |
| Brightness / amplitude of Vm | `fs` (flat in D — figs 6/7) | A barely moves voltage: ×1.28 per ×2 drive, then flat |
| How many nodes fire | A, budgeted sublinearly | ×3 pressure ≈ ×2.54 recruitment — A only slides γ\* (0.59→0.29→0.18) along the γ mass (§7, fig 10C) |
| Graded / partial recruitment | neither knob | All-or-none per node; needs spatial shaping (apodization / off-axis aiming) — the honest fix if graded recruitment is the actual goal |

## 4. Modelling the pressure more accurately in k-Wave

The stored field comes from **one linear, lossless, CW-style solve in water**, and
only the *spatial peak* is kept as γ (a scalar map, with `A` applied afterwards —
which is precisely why pressure proportionality is structural). Each of those four
simplifications has a more accurate alternative, ordered by accuracy gained per
unit of work:

### 4a. Nonlinear propagation (one extra solve per amplitude)

`medium.nonlinear = true`: finite-amplitude propagation builds harmonics, shifts
the focal peak toward the transducer, and makes peak pressure grow **slower than
linearly** with drive. This is the one effect that would make the *pressure itself*
non-proportional. §8 estimates it mild here (shock distance z_s ≈ 191 mm ≫ 43 mm
path — a few % at 1–3 MPa), but at the 3 MPa extended points it is the difference
between "model-consistent extrapolation" and "simulation." Cost: 6 solves instead
of 1, and γ becomes amplitude-dependent.

### 4b. Power-law attenuation (one extra solve, amplitude-independent)

The tank model is lossless. Add `medium.alpha_coeff` / `medium.alpha_power` with
`medium.alpha_mode` (water ≈ 0.0022 dB/cm/MHz^~1.7; tissue ≈ 0.5 dB/cm/MHz).
Frequency-dependent loss slightly reshapes the envelope and defocuses the peak;
because the medium stays linear, A-proportionality survives — it just corrects the
*shape* of γ, and makes the standing-wave/reflection wings (§8's shallow maxima)
quantitative instead of assumed.

### 4c. Real transducer + actual pulse (biggest fidelity gain)

Model the actual source element (`transducer` object — disc/arc, meshed) and drive
it with the real toneburst (ramp + `tpulse`/`toffset`) instead of a CW steady
state, so k-Wave *computes* the focusing, ring-down, and pulse envelope. This
matters for the membrane model: PySONIC's sonophore sees the **pressure envelope
over time**, not just its peak — a 1 ms pulse's rise/fall shapes the integrated
charge. Correspondingly, record time-varying sensor signals at the node positions
and pass the full envelope to the LMS source instead of the static peak-γ map.
Heavier refactor: `GammaAcousticSource.computeDistributedAmps` currently takes a
scalar γ-dict per node.

### 4d. Heterogeneous medium (only if it matches the real setup)

Layered skin/fat/muscle/bone with reflections/refraction would reshape γ near
boundaries — the near-perfect-reflector wings in the current map stand in for
this. Bone especially would break A-proportionality locally (stronger nonlinear
and attenuation effects there).

### 4e. Free accuracy: grid-convergence check on the stored γ

Double `kgrid.k` resolution, same run, compare the γ map at the nodes. If values
move more than a few %, the stored field is resolution-limited — worth knowing
before crediting 15-digit proportionality to physics rather than numerics (the
digits are structural, but the *shape* came from one grid).

**Concrete suggestion:** do **4a + 4b + 4e as one experiment** — 2–3 extra solves,
~10 lines of config — and it turns §8's "nonlinear/attenuation excluded by
estimate" into a measured correction factor on γ. 4c is the right move only if
pulse-shape effects (ramp sensitivity, pulse-width recruitment) ever enter the
sonophore model — that is a pipeline change, not a config change.

## Recommendation

- **(2)** as a tiny helper + one print in §9 — costs nothing, makes the ledger actionable.
- **(4a + 4b + 4e)** one-off k-Wave experiment if the multi-MPa points ever become
  load-bearing for a claim; **4c** only once pulse-shape questions are in scope.
