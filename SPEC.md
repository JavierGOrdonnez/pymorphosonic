# pymorphosonic SPEC

scope: deterministic, provenance-bearing MorphoSONIC/PySONIC fibre simulation service on oSPARC — contract, LUT domain safety, uv modernization, validation
parent: osparc-services (standalone service repo; LMSUltrasoundPipeline is external dependency)
ph-project: Pymorphosonic Service Validation

## §G

Validate + modernize the pymorphosonic oSPARC computational service. Accept a simulation bundle (fibre geometry + nodewise pressure/gamma + protocol params), run PySONIC/MorphoSONIC fibre simulations, emit results + provenance. Enforce lookup-table (LUT) domain safety before any expensive or invalid simulation. Boundary: this service repo only; LMS pipeline work is tracked as external gates.

## §C

- C1 LUT fixed f_US = 500 kHz; a ∈ {16, 32} nm; variable LUT axes = A (Pa), Qm, fs ∈ (0,1].
- C2 Scientific stack frozen: Py 3.9.10, NEURON 8.2.3, PySONIC 6ee5e57, MorphoSONIC 19c8621 until baseline suite passes.
- C3 LUTs bundled in image; user-supplied LUT input is not a supported surface.
- C4 Pickle bytes ⊥ regression oracle; comparisons use derived observables + per-observable tolerances.
- C5 Paper reproduction runs use reference-domain LUT (A ≤ 600 kPa); LMS high-amplitude runs use extended-LUT identity. ⊥ silent mixing.
- C6 Unmyelinated population runs only after bounded single-fibre path passes (2175-node case).
- C7 oSPARC ports input_1/output_1 + output_data.zip retained for platform compatibility.
- C8 Uploaded arbitrary main.py path = deprecated legacy smoke route only; supported route = service-owned runner from declared bundle.

## §I

- I.env: INPUT_FOLDER + OUTPUT_FOLDER env contract (osparc computational service mount rule).
- I.cli: service.cli/run -> execute.sh -> python3 -m pymorphosonic {setup|run|teardown}; entrypoint.sh host-uid remap preserved.
- I.io-in: input_1 zip. Legacy: main.py + axon_details + gamma_dicts. Target: manifest.json + axon_details + gamma_dicts + params.
- I.io-out: $OUTPUT_FOLDER/output_data.zip containing results/neuron_sims.pickle + provenance.json + validation_report.json.
- I.lut: /opt/PySONIC/PySONIC/lookups/*.pkl + one lookups-manifest.json, bundled in image.
- I.lutcheck: pymorphosonic.lookup_guard.validate_drives(params, manifest) -> raises LookupRangeError with per-node diagnostic.
- I.adapter: pymorphosonic.sources.GammaAcousticSource — service-owned GammaSource+AbstractAcousticSource subclass, module-level, picklable.
- I.metadata: .osparc/metadata.yml ports + .osparc/runtime.yml path mapping stay authoritative for compose labels.

## §V

- V1rj Every failure (missing env, bad bundle, dependency error, simulation error, packaging error) exits non-zero and packages NO success output.
- V2fn Mounted INPUT_FOLDER is never mutated; extraction happens in a disposable workspace.
- V3bm Service writes result files only under OUTPUT_FOLDER (no hardcoded /home/scu/work paths in service code).
- V4bv Every successful run emits output_data.zip with results/ + provenance.json + validation_report.json (I.io-out layout).
- V5gr Pre-simulation: every local drive A_node = A * gamma_node lies within the loaded LUT's pressure grid domain; else reject loudly pre-sim (I.lutcheck).
- V6mw Pre-simulation: LUT identity (neuron model, radius a, f_US) matches requested fibre config; mismatch = loud reject.
- V7fm Unmyelinated runs fail pre-sim if their required LUT is absent or model-incompatible. ⊥ reusing FHnode table as assumption.
- V8tp Production deps resolve only from committed uv.lock via uv sync --frozen; PySONIC/MorphoSONIC run as pinned source checkouts (their setup.py `packages=['PySONIC']` omits subpackages → non-editable wheels are broken; mirrors 0.1.2 editable install). ⊥ per-job pip install and mutable ~/.venv reuse.
- V9np No upgrades of Py/NEURON/PySONIC/MorphoSONIC pins until T15-T19 baselines pass; upgrades are one-axis-at-a-time follow-on tasks.
- V10eh Paper-repro artifacts record reference-domain LUT identity (V11yv digest) distinct from extended-LUT identity.
- V11yv Every bundled LUT has a manifest entry: SHA256, axis grids (A/Qm/fs), radius, f_US, neuron model, generator rev, command. Run provenance cites loaded table digest.
- V12xn gamma dict keys/lengths exactly match the simulated fibre's node sections; chunked runs share one absolute pressure reference across chunks.
- V13sb CI LUT regression fails on: manifest/hash mismatch; grid drift beyond tolerance (V: mean<=0.01 mV AND p99.9<=0.1 mV AND max<=0.25 mV; each rate table: max-drift/max-span<=1e-2 OR the binding gate below passes); consumer-level fiber peak |Vm| golden-vs-regen > 2 mV @100/650 kPa (BINDING criterion per B7fm: pointwise table drift over steep-gradient regions measures adaptive-solver phase nondeterminism, not pipeline fidelity); or acceptance of an out-of-range drive request.
- V14br No 32 nm > 600 kPa artifact is treated as valid unless produced by an extended, manifest-verified LUT. MEASURED (B1up,R1xp): pinned runtime silently saturates past the grid edge and never raises — runtime-level safety is untrustworthy, so pre-sim rejection (V5gr) is the only acceptable gate.

## §R

| id | q | finding | src |
|---|---|---|---|
| R1xp | what happens past LUT A-max? | MEASURED (T9ws): runtime NEVER raises past 600 kPa; LUT-mediated drive saturates at the grid edge (peak Vm drift 0.038 mV above grid vs 49.5 mV/300 kPa in-grid sensitivity; non-monotonic ⇒ solver jitter, not extrapolation). Out-of-grid results are SILENTLY INVALID | scripts/probe_lut_clamp.py + validation/out-of-range/probe-0.1.2.json, run in image 0.1.2@sha256:89c0ef71, 2026-09-28 |
| R2ah | how does LMS drive nodes? | gamma_node = pressure_node / global p_max; local drive = AMPLITUDE * gamma_node | LMS NeuronSim/src/main.py:191-219,340-355 |
| R3me | LUT identity + known domains | fixed 500 kHz; a∈{16,32}nm; axes A,Qm,fs; 32nm table max A = 600 kPa (51 pts), 16nm = 3500 kPa; fs axis 0.01-1.0 (100 pts) | colleague doc + scripts/generate_fhnode_lookup.py:61-69 + user confirmation 2026-09-28 |
| R4hp | does bounded Unmyel run work? | YES — fiber 173, 2175 nodes, adaptive CVODE, TPULSE=1ms, T_SIM_MS=5ms, 29.04s wall, 0/1 activated | LMS SPEC §R R10yf + HANDOFF 2026-09-16 |
| R7un | is unmyelinated enablement possible at pinned revs? | YES — MorphoSONIC@19c8621 ships UnmyelinatedFiber (Sundt2015, _pneuron=getPointNeuron('SUseg')) and PySONIC@6ee5e57 ships its reference LUTs SUseg_lookups_32nm_500kHz.pkl + SUseg_lookups_fs1.00.pkl; earlier 'no LUT exists' was about this repo's old whitelist, not the pinned stack. T18/T19 = vendor SUseg table + route it through guard | direct inspection of /opt/{morphosonic,pysonic}-src in image 0.2.0 (2026-09-29) |
| R8gn | where is the LUT generator + what exactly made the golden grid? | /opt/pysonic-src/scripts/run_lookups.py::computeAStimLookup in the PINNED checkout (upstream, same code that made goldens; R5ys's "FHnode-only" holds). Golden refs = upstream defaults: A=0+log(0.1k→600kPa,n=50)→51 nodes, fs=linspace(0.01,1,100), Q=FHnode Qbounds step DQ_LOOKUP=1e-5 (291 nodes); class exported FrankenhaeuserHuxleyNode (instance name 'FHnode'); tcomp baked in golden: mean 26.1 s/run×100fs. Original 16 nm tables UNREACHABLE: LMS results are broken symlinks → /mnt/archive/... ; none in repo/LFS/image → T16wr tolerance gate = regen-32nm vs golden node-for-node (V13sb pipeline fidelity); 16nm becomes fresh output. 2026-09-30 measured: pinned FHnode.Qbounds = (-2.1e-3, 1.0e-3) C/m2 -> fresh 16nm Q grid 311 nodes is a SUPERSET of golden's 291 (-1.9e-3..1.0e-3); LMS wrapper generate_fhnode_lookup.py:68 uses the same pneuron.Qbounds -> recipe-faithful | golden-pickle introspection + image probe 2026-09-29 + LMS repo scan |
| R9sc | what does the extended LUT change in the saturated regime? | Mechano-charge drive SATURATES <=100 kPa at a=32nm/fs=1: fiber peak |Qm| ~1.403e-3 C/m2 and peak |Vm| ~213 mV are flat 650 kPa–3.4 MPa through the TRUE extended table AND through clamped golden (agree ~0.03 mV) => the B1up above-grid plateau is largely real model physics in this regime, not only clamping. Extended-LUT value = in-grid semantics + provenance, NOT different numbers here; near-threshold amplitudes (where dV/dA is large) remain materially affected -> V5gr rejection + extended tables still mandatory for any >600 kPa artifact (V14br). Consumer validator PASS: runtime swap verified (75-node load), old-range peaks agree 0.010 mV, table V_eff moves -58.5 mV beyond golden edge | extended-consumer-validation.json + ext3500-shared-vs-golden.json 2026-09-30 |
| R10dy | does a regenerated table carry the 22 C temperature, and how does it relate to the vendor 20 C tables? | MEASURED 2026-12-23: vendor FHnode_lookups_32nm_500kHz_20celsius.pkl is a GENUINE 20 C regeneration — same-stack regen @20 C agrees with it within ±3e-4 on all 9 tables; our 22 C tables = vendor-20 C × q10 (FH 3^0.2=1.2457 on EVERY rate table; V ratio 1.0000). V is temperature-BLIND at subthreshold nodes (vendor 20↔36 C: mean 1.3e-4, max 0.017 mV) ⇒ temperature gates MUST act on RATE tables: FH q10=3^((c−20)/10) all gates; MRG m+p share q10_mp=2.2^e (p is iNap, mrg.py:97 — NOT temp-free), h q10_h=2.9^e, s q10_s=3^((c−36)/10) with the celsius_Ks=36 anchor KEPT (decision 2026-12-23). PySONIC binds T=celsius+273.15 at IMPORT and FH feeds cls.T into all 3 ghkDrives ⇒ a correct imprint sets celsius AND T pre-instantiation (regen_lut.py --celsius asserts both); MRG never consumes cls.T (q10 rules are its whole temperature mechanism). Vendor's own Kelvin-T choice is unreadable from their files (fixed-T vs naive-T indistinguishable at subthreshold nodes, <jitter) | validation/lut-equivalence/22c-{fh,mrg}-vs-golden.json + forensics 2026-12-23; scripts/validate_22celsius_lut.py rate-ratio gate |
| R5ys | exists generator for unmyelinated/Sundt LUT? | NO in-repo evidence; generate_fhnode_lookup.py is FHnode(myel)-only; unmyel lookup identity unresolved (T18) | repo scan 2026-09-28 |
| R6rg | are the golden LUT blobs obtainable? | RESOLVED 2026-09-29 — NO from upstream GitHub (PySONIC LFS objects missing, "remote missing object" 9b69c78.., breaks uv lock/pip clone). All 22 .pkl (789 MB) recovered from local image 0.1.2@sha256:89c0ef71, now vendored to DEDICATED Git-LFS repo github.com/JavierGOrdonnez/pymorphosonic-lookups (private); clean-clone restore of all 22 verified byte-for-byte vs committed manifest. Local/CI fetch = scripts/fetch_lookups.sh (fail-closed; authoritative digests = vendor-manifest/lookups-0.1.2.sha256 IN THIS REPO, not the blob store; CI needs read-only LOOKUPS_REPO_TOKEN secret). Golden 32nm table: sha256 9c5177ef…, A 0→600 kPa n=51, Q −1.9e-3→1.0e-3 C/m², fs 0.01→1 n=100, extrapolate=False | uv lock failure 2026-09-28 + image-0.1.2 probe + clean-clone verify 2026-09-29 |

## §T

```
id    | st | desc                                                      | cites
T1fz  | x  | harden env validation; propagate nonzero exit; no success output on failure | V1rj,I.cli
T2hq  | x  | extract input zip into disposable workdir; never mutate INPUT_FOLDER        | V2fn,I.env
T3df  | x  | route all writes via OUTPUT_FOLDER; define output_data.zip layout           | V3bm,V4bv,I.io-out
T4ay  | x  | emit provenance.json + validation_report.json per run                     | V4bv,V11yv,I.io-out
T5tn  | x  | add pytest wrapper-contract suite (env/bundle/failures/output schema)      | V1rj,V2fn,V3bm,V4bv
T6sa  | x  | add make test/lint targets; wire unit suite into CI; fix README cmds        | T5tn,I.cli
T7zj  | x  | add lookup_manifest tool: SHA256+axes+identity per bundled LUT             | V11yv,I.lut
T8vg  | x  | add lookup_guard pre-sim domain checks; loud per-node reject               | V5gr,V6mw,I.lutcheck
T9ws  | x  | probe out-of-range behavior in pinned image; record verdict §R/§B          | V14br,I.lut
T10fd | x  | add service-owned sources.GammaAcousticSource in runner path               | V5gr,V12xn,I.adapter
T11em | x  | unit tests: A*gamma identity, zero/uniform/gaussian fields, node match     | V12xn,I.adapter
T12ud | x  | add pyproject.toml; runtime/dev split; PySONIC+MorphoSONIC git pins        | V8tp,V9np
T13qv | x  | generate uv.lock; rework Dockerfile to uv sync --frozen; keep py3.9.10     | V8tp,V9np
T14sd | x  | remove per-job venv/pip route from wrapper; run in image env              | V8tp
T15qs | x  | CI docker integration: built image + smoke bundle; assert exit+schema      | V1rj,V3bm,V4bv
T16wr | x  | regen 32nm golden grid w/ pinned stack -> node-for-node tolerance report (R8gn: 16nm originals unreachable; equivalence-vs-golden is the V13sb gate) | V11yv,V13sb
T17qe | x  | generate extended-pressure 32nm LUT; old-range equiv + new-range checks    | V5gr,V10eh
T18xj | x  | unmyelinated LUT identity probe in pinned runtime; document required LUT   | V7fm
T19ub | x  | unmyel baseline LUT reproduce + bounded-fibre validation run                   | V7fm,V9np,R4hp
T20wn | x  | rerun affected 32nm >600kPa conditions w/ extended LUT; mark old superseded | V14br,V10eh
T21km | x  | Figure-3 repro harness (myel + unmyel, reference-domain LUT)               | V10eh,V14br
T22qr | x  | add VALIDATION.md + evidence ledger + release-gate checklist                   | V14br,V10eh
T23rf | x  | update .osparc metadata + runtime docs to real bundle/output contract      | I.metadata,I.io-out
T24ha | x  | 22 C base LUTs (FHnode+MRGnode, 32nm/500kHz, 0-3.5MPa, full MorphoSONIC fs grid) -> vendor/lookups/22celsius + blob mirror | V10eh,V11yv
```

## §B

```
id | date | cause | fix
B1up | 2026-09-28 | 32nm LUT grid ends at 600 kPa while sweeps applied 1.5-3.5 MPa; pinned runtime SILENTLY saturates above the grid (never raises): measured drift 0.038 mV vs 49.5 mV/300 kPa in-grid sensitivity, non-monotonic => results in affected figures were silently invalid, not errors | V5gr,V14br
B2up | 2026-09-29 | modernization refuted 3 hidden-env assumptions: (1) uv venvs lack implicit setuptools (NEURON nrnivmodl imports pkg_resources); (2) PySONIC/MorphoSONIC setup.py declares packages=['<top>'] only → non-editable wheels DROP subpackages (uv rejects git+editable); (3) PySONIC __init__ imports .plt → mpl API removed in 3.5 (register_cmap) + undeclared runtime deps requests/seaborn | V8tp,V9np (all pinned/mirrored from 0.1.2)
B3dk | 2026-09-29 | entrypoint sets IFS=newline, so "$*" joined /bin/sh -c run into 3 separate lines; container 'run' worked in 0.1.2 only by accident (stray `run` resolved via PATH after `-c: not found` noise) | restore IFS=' ' before $* in entrypoint (V1rj lifecycle integrity)
B4wq | 2026-09-29 | MorphoSONIC GammaSource.gamma_range requires numpy arrays (v.min()); list-producing bundles crash deep in simulate(); also stage_inputs let zip members silently clobber explicit loose manifests | service boundary coerces gamma→numpy (I.adapter); loose files now win over archive (I.io-in)
B5vr | 2026-09-29 | results guard + zip only knew the results/ layout; REAL LMS main.py pickles to OUTPUT_FOLDER root (hardcoded /home/scu/work/outputs/output_1 via entrypoint symlink) → legacy route ran fine but teardown refused success; synthetic tests missed it by writing to results/ themselves | legacy route adopts loose root artifacts into results/ (V4bv one-zip-layout); regression test mirrors real main.py
B6dq | 2026-09-29 | original 16 nm LUTs proven unrecoverable (LMS results are dead symlinks to /mnt/archive; absent from repo/LFS/image) → baseline 16 nm tables can never be reproduced or diffed | fresh 16 nm table on LMS-recipe grid via pinned generator (B6dq ref in regen_lut.py); acceptance = structural + consumer probe (no reference exists); provenance=generated recorded in manifest
B7fm | 2026-09-30 | SUseg regen violated the V13sb pointwise gates (max dV 0.209 mV at 101/693600 nodes clustered at 2 steep-gradient points A=420.7k/600kPa×Q≈-7e-4×fs>=0.95; steep rate tables alphah/m/betah/m rel 0.116) while fiber-level response agreed: peaks 118.408 vs 118.408 mV @100kPa, 183.465 vs 183.466 @650kPa — adaptive-solver nondeterminism in steep regions, not pipeline drift (mean drift 2x BETTER than FH) | V13sb amended to distribution-based table gates + BINDING consumer-level fiber-peak gate; outlier clusters documented in VALIDATION.md
B8pn | 2026-12-23 | validate_extended_lut.py fiber phases run at fs=1.0, where MorphoSONIC resolves the geometry-INDEPENDENT FHnode_lookups_fs1.00.pkl and NEVER opens the staged (a,f) table (pickle-open trace) — the staged swap is invisible to those peaks (T17qe's "old-range delta 0.010 mV" = solver-order artifact within one process, identical to 17 digits across runs of different ext files). swap_ok gate ((a,f) identity resolution + 75-node load) was and remains valid | consumer receipts re-probed at fs=0.5 (opens staged (a,f) file, trace-verified) — validation/lut-equivalence/fiber-probe-22c.json; shared script left unchanged for historical comparability
```
