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
| 2026-09-29 | 3 | image 0.2.0 final build: `uv sync --frozen --no-editable` + source-checkout stack + build-time manifest | digest sha256:2f77056b…; valid chain also verified in-image (mpl 2.2.5, PySONIC/MorphoSONIC/plt imports, libnrnmech.so, manifest A_max 600 kPa) | valid |
| 2026-09-29 | 3 | service-route smoke via REAL entrypoint: rc=0, zip = results/+provenance+report, provenance cites LUT `9c5177ef…` domain max 600 kPa; output uid = host uid (entrypoint remap works) | validation/smoke/ + /tmp g1 log | valid |
| 2026-09-29 | 3 | out-of-domain (1.5 MPa) rejected pre-sim by built image: rc=1, guard cites grid + measured-saturation, no zip | /tmp g2 log | valid |
| 2026-09-29 | 3 | legacy fixture route (2 fibres, real LMS main.py): rc=0; root-written 15 MB pickle ADOPTED into results/ (fix §B B5vr); zip schema ok, route=legacy | validation/input-legacy + /tmp g3 log | valid |
| 2026-09-29 | 1 | 56 contract/unit tests green (adds gamma-coercion + legacy root-adoption regressions) | tests/ @ repo HEAD | valid |
| 2026-09-29 | 2 | V13sb pipeline-fidelity PASS: 32 nm/500 kHz grid regenerated node-for-node with pinned stack (14841 runs, ~25 min wall on 20 cores — golden's baked-in tcomp of 26 s/run reflects slower original hardware) ; V drift max 7.5e-2 mV / mean 2.7e-3 mV; every table's max drift ≤ 5.1e-4 of span (gates: V ≤0.1/≤0.01 mV, tables ≤1e-2 rel) | regen c9a982366ee14891 vs golden 9c5177ef5c23829b; validation/lut-equivalence/equiv32-vs-golden.json | valid — generator is faithful; tolerance report is the T16wr equivalence artifact |
| 2026-09-30 | 2 | T17qe extended 32 nm LUT 0→3.5 MPa generated (75 A nodes = golden 51 + 24 log; 21825 runs, 68 min); shared-node equivalence vs golden max abs dV 0.0748 mV OK; consumer validator PASS: runtime 75-node swap verified, old-range fiber peaks agree 0.010 mV, V_eff moves −58.5 mV beyond golden edge | ext d248faf9c62c283f; validation/lut-equivalence/{ext3500-shared-vs-golden,extended-consumer-validation}.json (§R9sc) | valid — extended table sound; NOT yet bundled into image (T20wn phase) |
| 2026-09-30 | 7 | T18xj unmyelinated enablement: golden SUseg (SundtSegment, R7un) mapped SUseg→Unmyel and manifested in the image; V7fm fail-closed still holds when the entry is absent; real-entrypoint smoke Unmyel @100 kPa: rc=0, zip schema intact, provenance cites SUseg sha 4e947788… (matches vendor-manifest), Vm finite −118.4..−40.9 mV, tcomp 0.1 s | validation/smoke-unmyel/ + validation/smoke-unmyel-out/output_data.zip; tests 61/61 (routing + domain + absence) | valid — Unmyel route live on the golden table; extended SUseg regen running |
| 2026-09-30 | 6 | T16wr closed: fresh 16 nm/500 kHz LUT, LMS-recipe grid (60 A nodes 0→3.5 MPa; Q = pinned pneuron.Qbounds −2.1e-3..1.0e-3 → 311 nodes ⊇ golden range; table keyset identical to golden); no reference exists (B6dq) → acceptance = structure (all finite, monotone A) + consumer probe: runtime resolves filename, fiber in-grid @1 MPa (beyond 32 nm golden edge), finite Vm peak 132.9 mV | sha 8b75be9ec439e137; probe log in-session | valid — provenance = fresh generation; bundling policy = T20wn |
| 2026-09-30 | 6 | SUseg pipeline fidelity: regen vs golden — mean dV 0.0013 mV, p99.9 0.040 mV (both better than FH) but 101/693600 localized nodes reach max 0.209 mV at 2 steep-gradient spots (B7fm cluster); rate-table rel drift up to 0.116 co-located with those spots; BINDING consumer gate PASS: UnmyelinatedFiber peaks golden-vs-regen 118.408=118.408 mV @100 kPa, 183.465 vs 183.466 @650 kPa (pointwise 57/121 mV = spike phase) | digests regen 754423ef…, ext e40e3a2e…; validation/lut-equivalence/useg-{equiv-vs-golden,ext3500-shared-vs-golden}.json | valid at consumer tolerance (V13sb amended, B7fm); table-gate outliers documented, not hidden |
| 2026-09-30 | 6 | SUseg extended 0→3.5 MPa generated (75 A nodes, 10200 runs) + verified: runtime 75-node swap confirmed under LOOKUP_DIR, V_eff moves −38.5 mV beyond golden edge | ext e40e3a2e9533182b | valid — extended table sound; not yet bundled (T20wn policy) |
| 2026-09-30 | 7 | T19ub unmyel baseline reproduced through the service: fiber 173 (D=0.65 um, 2175-node Unmyel) from the anchor's own metric_single inputs (source digests 3263e965/f66ace1f), population-normalised gamma (LMS main.py semantics), A=100 kPa/500 kHz, 1 ms+4 ms, adaptive CVODE — real entrypoint rc=0: 2175 sections, 441,525 Vm samples ALL finite, Vm −118.4..−50.3 mV (fully subthreshold) ⇒ activation 0/1 EXACTLY matching the HANDOFF anchor; provenance cites SUseg sha 4e947788…; tcomp 59.1 s (wall 95 s) | validation/fiber173/{bundle_provenance,anchor-report}.json; scripts/{make_fiber173_bundle,evaluate_fiber173}.py | valid — bounded-fibre gate PASSED → population-scale runs are now admissible (V7fm route proven on anchor input) |
| 2026-09-30 | 8 | T21km Fig-3 repro harness (paper's own notebook conditions: GaussianAcousticSource σ=L/10, 300 kPa/500 kHz, fs 0.8; myel 10µm/21-node adaptive; unmyel 0.8µm/5mm [fiberL recovered from MorphoSONIC git history] fixed-step dt=1e-5 per HANDOFF-documented adaptive corrector failures; FR=1/mean ISI @last node, notebook convention). Bounded run (tstim≤0.15s): MYEL 33 pts, FR follows PRF 65→1177 Hz (tracking diagonal); UNMYEL valid FR only in low-PRF/ton=8ms region (max 159 Hz @PRF≤124), ton=0.8ms all <2 spikes, ton=80ms curve physically outside bound — all skips LISTED in artifact (V14br). Guard preflight armed on both models; reference-domain identities recorded: FH 9c5177ef / SUseg 4e947788 (V10eh, distinct from extended). Conduction probe confirmed APs across 229/229 sections (rule-out for the NaN-FR scare) | validation/fig3/fig3-{myel,unmyel}.json; scripts/repro_fig3.py + _probe_fig3_conduction.py; wall 920 s | valid — harness + bounded reproduction; full paper grid deferred (low-PRF windows ≥0.8 s, cost-bound documented) |
| 2026-09-30 | 8 | T20wn extended-LUT bundling + affected-class rerun: image now bundles extended tables (manifest = reference FH/SUseg + extended ext3500/16nm/SUseg-ext via new --merge; conditional COPY so tokenless CI stays reference-only and fail-closed). Service rerun of the B1up-affected class 650 kPa–3.4 MPa (myel) + unmyel@1.5MPa via real entrypoint: ALL rc=0 with provenance citing EXTENDED digests (FH d248faf9 / SUseg e40e3a2e, domain_class=extended — V10eh); 100 kPa control STILL picks golden 9c5177ef (tightest-coverage, no regression); 4 MPa rejected fail-closed citing 3.5 MPa grid (V5gr); Vm finite everywhere; peaks 214.3 mV plateau = R9sc physics. 0.1.2-era >600 kPa artifacts formally SUPERSEDED (registry lists affected classes incl. LMS 1.5–3.5 MPa sweep derivatives) | validation/affected-rerun/rerun-report.json + validation/supersession/supersession-32nm-gt600kPa.json; scripts/rerun_affected_conditions.py; fetch_lookups.sh --generated; 62/62 tests | valid — >600 kPa is now a legal, provenanced service regime ≤3.5 MPa |
| — | 4 | Fig-3 reproduction (10 µm myel 1 ms / 0.8 µm unmyel 10 ms @ 120 kPa) | harness T21km | *pending* |
| — | 2 | unmyelinated LUT identity + reproduction | T18xj/T19ub | *unblocked 2026-09-29 — pinned stack ships UnmyelinatedFiber + SUseg reference LUTs (SPEC R7un); service still fails closed (V7fm) until T18xj vendors+routes SUseg* |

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
| 2026-09-30 | 9 | Infrastructure: canonical hosting = git.speag.com/ordonez/pymorphosonic (code, push-to-create verified) + git.speag.com/ordonez/pymorphosonic-lookups (LFS blob store rebuilt LOCAL-TRUE: 22 golden + 3 generated, 25 LFS objects, 1.2 GB); fetch_lookups.sh default switched to speag; BOTH modes re-verified end-to-end from a fresh clone path with fail-closed digest checks against the committed manifests (22 OK / 3 OK); GitHub blob store retired (integrity never depended on the store, R6rg/V11yv); .gitlab-ci.yml ported (secretless reference-only build + gated extended build & smoke) | glab ls-files=25; fetch verification logs 2026-09-30; this commit | valid — colleague share path live: project membership (or deploy token in LOOKUPS_REPO_URL) |
| 2026-09-30 | 9 | Consolidation: LUT blobs now live IN the service repo via git-lfs (vendor/lookups/{0.1.2,generated}, 25 files, ~1.2 GB; gitignore narrowed to track exactly the 22 golden + 3 service-grade files, diagnostics stay ignored). CI port simplified: no external fetch/secrets; both build jobs re-assert checked-out blobs against the COMMITTED digests (fail-closed, V13sb). fetch_lookups.sh demoted to optional re-verification/mirror-recovery tool; separate store repo kept as mirror | yaml parse OK; git check-ignore spot-checks; standard lfs layout | valid — single-repo clone+smudge reproduces full image inputs |
| 2026-12-23 | 2 | T24ha 22 C base LUTs generated in the pinned image (regen_lut.py --mode extended --celsius 22 --mpi; celsius+T=295.15K imprint asserted pre-instantiation): FHnode 32nm/500kHz A:75 Q:291 fs:100 (61 min, grid node-for-node == vendor ext3500 incl. FULL fs distribution) + MRGnode 32nm/500kHz A:75 Q:311 fs:100 (63 min, Ks celsius_Ks=36 anchor kept). Gates: every rate table median pointwise ratio == expected q10 factor (FH 3^-1.4; MRG m/p 2.2^-1.4, h 2.9^-1.4, s 3^-1.4) rel-std ≤6.4e-4, zero violations; V drift mean ≤0.003/max ≤0.075 mV (temperature-blind by R10dy physics); consumer swap PASS (75-node (a,f) resolution); fs=0.5 fiber probe: 2.5 MPa +3.59 mV true-extension vs golden clamp, peaks temperature-invariant as predicted; temperature forensics vs vendor 20 C table (§R10dy) | FH 97604e80db81cd9c…, MRG 7a10fdbfaf81a74f… (full: vendor-manifest/lookups-22celsius.manifest.json); validation/lut-equivalence/{22c-fh-vs-golden,22c-mrg-vs-golden,consumer-validation-22c-fh,fiber-probe-22c}.json; scripts/{regen_lut.py --celsius/--neuron mrg, validate_22celsius_lut.py}; fetch_lookups.sh --22celsius; blob mirror lookups/22celsius (§B8pn) | valid — 22 C room-temperature domain available identity-distinct (V10eh); golden/36 C ext tables untouched |
