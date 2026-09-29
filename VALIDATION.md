# VALIDATION.md — pymorphosonic evidence ledger & release gates

Companion to [SPEC.md](SPEC.md). Every claim of validity needs a ledger row
with an artifact; artifacts without evidence are **unvalidated**, and results
built on silently-clamped LUT lookups are **invalid (superseded)**.

Legend: `valid` = evidence below · `unvalidated` = no evidence yet ·
`INVALID(superseded)` = known broken, kept only for provenance.

## Validation layers

| L | layer | oracle | CI tier |
|---|---|---|---|
| 1 | service contract (env, staging, failures, output schema) | `make test` (pytest) | fast, every push |
| 2 | LUT baseline (identity, digests, grids, guard) | manifest + guard tests; probe script | fast + on LUT/runtime change |
| 3 | image integration (built image + smoke bundle, legacy fixture) | `make test-image` / CI job | on Dockerfile/uv.lock change |
| 4 | paper reproduction (Fig 3 myel+unmyel, Fig 4 sweeps) | repro harness, ≤600 kPa reference LUTs | medium/nightly |
| 5 | LMS field-adapter equivalence (A·γ semantics, chunking) | adapter tests + shared-reference checks | medium |
| 6 | population/CAP scope | downstream LMS pipeline gates | external |

## Evidence ledger

| date | layer | evidence | artifact | verdict |
|---|---|---|---|---|
| 2026-09-28 | 1 | 53 contract/unit tests green (V1rj,V2fn,V3bm,V4bv,V5gr,V6mw,V7fm,V11yv,V12xn) | tests/ @ repo HEAD | valid |
| 2026-09-28 | 2 | PySONIC Git-LFS objects MISSING on GitHub remote; golden LUTs recoverable ONLY from image `pymorphosonic:0.1.2@sha256:89c0ef71…` (22 tables, 789 MB → vendor/lookups/0.1.2) | SPEC §R6rg; uv lock failure log | valid (finding) |
| 2026-09-28 | 2 | golden 32 nm/500 kHz table digested: sha256 `9c5177ef…`, A-grid 0→600 kPa (n=51), Q −1.9e-3→1.0e-3 C/m², fs 0.01→1 (n=100) | vendor/lookups/0.1.2 + manifest tool | valid — confirms colleague range finding numerically |
| 2026-09-28 | 2 | out-of-grid behavior MEASURED in pinned runtime: NEVER raises past 600 kPa; response saturates (drift 0.038 mV vs 49.5 mV/300 kPa in-grid sensitivity; non-monotonic ⇒ silent clamp, not extrapolation) | scripts/probe_lut_clamp.py + validation/out-of-range/probe-0.1.2.json (§B B1up) | valid (finding) |
| 2026-09-28 | 3 | image 0.2.0 built via `uv sync --frozen` + build-time manifest | docker build log | *pending* |
| — | 3 | service-route smoke bundle runs end-to-end in built image; output_data.zip schema + provenance cites LUT digest | validation/smoke/ | *pending* |
| — | 3 | out-of-domain request rejected pre-sim by built image (non-zero, no zip) | guard integration | *pending* |
| — | 3 | legacy fixture route smoke (validation/input) | compose-local run | *pending* |
| — | 4 | Fig-3 reproduction (10 µm myel 1 ms / 0.8 µm unmyel 10 ms @ 120 kPa) | harness T21km | *pending* |
| — | 2 | unmyelinated LUT identity + reproduction | T18xj/T19ub | *pending — service fails closed meanwhile (V7fm)* |

## Status of existing scientific artifacts (as of 2026-09-28)

| artifact | status | why |
|---|---|---|
| LMS sweeps at 32 nm, applied 1.5–3.5 MPa (run_acoustic_subsampled; "FIXED" in DIAMETER_FIX_STATUS) | **INVALID(superseded)** | LUT grid ends at 600 kPa; runtime silently clamps (B1up). Diameter fix does not repair this. Re-run with extended 32 nm LUT (T17qe→T20wn) before any publication use |
| ≤600 kPa results (e.g. paper-Fig3-style 120 kPa) | unvalidated (in-domain, but no reproduction evidence yet) | layer-4 pending (T21km) |
| unmyelinated simulations in service | not enabled | no Sundt/unmyel LUT (R5ys); guard rejects fail-closed (V7fm) |

## Release gate (all required per service version bump)

- [ ] `make test` green (layer 1)
- [ ] image builds from committed `uv.lock` (`uv sync --frozen`); build-time manifest `verify_manifest` clean
- [ ] built image: smoke bundle exit 0 + output_data.zip layout + provenance cites loaded LUT digest
- [ ] built image: out-of-domain bundle rejected pre-sim (non-zero, no success zip)
- [ ] legacy fixture smoke passes (C8 deprecation notice recorded)
- [ ] ledger + SPEC §T updated; unvalidated claims marked as such

## Scope boundaries (do not over-claim)

- Activation/recruitment results are NOT CAP predictions; ex-vivo CAP
  comparison (12 acoustic conditions, 100 Hz–3 kHz zero-phase bandpass) lives
  in the downstream LMS pipeline.
- Rectangular temporal-envelope mismatch is a stimulus-model limitation,
  independent of LUT-domain errors; report separately.
- Units boundary: S4L uses mm, service/LMS use SI (see LMS UNITS.md).
- LUT identity invariant (SPEC C1): f_US = 500 kHz fixed; a ∈ {16, 32} nm;
  variable axes A (Pa), Qm, fs — "extending" 32 nm means pressure range, not
  a frequency axis.
