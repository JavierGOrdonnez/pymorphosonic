# pymorphosonic

ComputatiPysonic and Morphosonic

## Usage

```console
$ make help

$ make test           # unit/contract suite (host python3 + pytest; no docker)
$ make build          # docker image
$ make test-image     # run built image against validation/ bundle
$ make run-local      # interactive local run with validation mounts
```

## Validation & scope

- Service contract, LUT domain safety and provenance are specified in [SPEC.md](SPEC.md); scientific scope/limits in [VALIDATION.md](VALIDATION.md).
- CI runs the contract suite plus the image build on every push/PR.
- Supported input: simulation bundle with `manifest.json` (service route). The legacy uploaded-`main.py` route is deprecated smoke-test only.

## Workflow

1. The source code shall be copied to the [src](pymorphosonic/src/pymorphosonic) folder.
2. The [Dockerfile](pymorphosonic/src/Dockerfile) shall be modified to compile the source code.
3. The [.osparc](.osparc) is the configuration folder and source of truth for metadata: describes service info and expected inputs/outputs of the service.
4. The [execute](pymorphosonic/service.cli/execute) shell script shall be modified to run the service using the expected inputs and retrieve the expected outputs.
5. The test input/output shall be copied to [validation](pymorphosonic/validation).
6. The service docker image may be built and tested as ``make build tests`` (see usage above)
7. Optional: if your code requires specific CPU/RAM resources, edit [runtime.yml](.osparc/runtime.yml). In doubt, leave it as default.

## Have an issue or question?
Please open an issue [in this repository](https://github.com/ITISFoundation/cookiecutter-osparc-service/issues/).
---
<p align="center">
<image src="https://github.com/ITISFoundation/osparc-simcore-python-client/blob/4e8b18494f3191d55f6692a6a605818aeeb83f95/docs/_media/mwl.png" alt="Made with love at www.z43.swiss" width="20%" />
</p>
