# pymorphosonic

oSPARC computational service running PySONIC/MorphoSONIC fibre (sonoporation)
simulations with lookup-table (LUT) domain safety and per-run provenance.

## Usage

```console
$ make help

$ make test           # unit/contract suite (host python3 + pytest; no docker)
$ make build          # docker image
$ make test-image     # run built image against validation/ bundle
$ make run-local      # interactive local run with validation mounts
```

## Service contract

- Env (oSPARC mounts): `INPUT_FOLDER`, `OUTPUT_FOLDER`. Lifecycle:
  `python3 -m pymorphosonic {setup|run|teardown}` via `service.cli/run`; any
  phase failing ⇒ non-zero exit and **no** success output packaged.
- Input `input_1` (zip): **service route** = `manifest.json` (`simulation`
  block: `sonophore_radius_m`, `frequency_hz`, `fs`, `amplitude_pa`,
  `tpulse_s`, `toffset_s`, optional `dt_s`, `fiber_model=auto`,
  `axon_file=axon_details`, `gamma_file=gamma_dicts`) + pickled
  `axon_details`/`gamma_dicts` (regenerate a sample: `python3
  scripts/make_smoke_bundle.py validation/smoke`). **Legacy route** = uploaded
  `main.py` — deprecated smoke-only; the fixed scientific stack comes from the
  image, never from user code.
- Pre-simulation gate: every nodewise drive `A_node = A * gamma_node` must lie
  inside the bundled LUT's pressure grid, and the LUT identity (neuron model,
  radius, f_US) must match the request — otherwise the run fails loudly
  (`pymorphosonic/lookup_guard.py`). The pinned runtime silently saturates
  out-of-grid (measured; see VALIDATION.md), so rejection is enforced here.
- Output `output_1`: `$OUTPUT_FOLDER/output_data.zip` = `results/` +
  `provenance.json` (params, bundle sha256, loaded LUT digest) +
  `validation_report.json`.
- LUTs are bundled in the image with a manifest (`lookups-manifest.json`:
  SHA256 + axis grids + identity); user-supplied LUTs are not a supported
  surface.

## Validation & scope

- Service contract, LUT domain safety and provenance are specified in [SPEC.md](SPEC.md); scientific scope/limits and the evidence ledger in [VALIDATION.md](VALIDATION.md).
- CI runs the contract suite plus the image build on every push/PR.
- Supported input: simulation bundle with `manifest.json` (service route). The legacy uploaded-`main.py` route is deprecated smoke-test only.

## Repo layout

| path | role |
|---|---|
| `src/pymorphosonic/` | service package (runner, guard, manifest tooling, sources, provenance) |
| `docker/python/Dockerfile` | uv-locked build (`uv sync --frozen`, py3.9, vendored LUTs) |
| `service.cli/` | oSPARC `run` → `execute.sh` lifecycle |
| `scripts/` | smoke-bundle generator, LUT clamp probe |
| `validation/` | input fixtures: `input/` legacy, `smoke/` service bundle, `out-of-range/` probe evidence |
| `.osparc/` | metadata/runtime source of truth (`make compose-spec` regenerates compose) |

## Have an issue or question?
Please open an issue [in this repository](https://github.com/ITISFoundation/cookiecutter-osparc-service/issues/).
---
<p align="center">
<image src="https://github.com/ITISFoundation/osparc-simcore-python-client/blob/4e8b18494f3191d55f6692a6a605818aeeb83f95/docs/_media/mwl.png" alt="Made with love at www.z43.swiss" width="20%" />
</p>
