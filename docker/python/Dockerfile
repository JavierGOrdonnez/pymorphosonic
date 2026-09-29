FROM python:3.9.10 as base
#
#  pymorphosonic oSPARC compute service — uv-locked build (SPEC V8tp/V9np).
#  Numeric stack frozen to the 0.1.2 pins; lookup tables are VENDORED (the
#  PySONIC Git-LFS objects are missing from the GitHub remote, 2026-09-28),
#  extracted from pymorphosonic:0.1.2@sha256:89c0ef71... into vendor/lookups/.
#
#     make build          # or: docker compose build
#

LABEL maintainer=lmoyasans

# simcore-user uid=8004(${SC_USER_NAME}) gid=8004(${SC_USER_NAME}) groups=8004(${SC_USER_NAME})
ENV SC_USER_ID 8004
ENV SC_USER_NAME scu
RUN adduser --uid ${SC_USER_ID} --disabled-password --gecos "" --shell /bin/sh --home /home/${SC_USER_NAME} ${SC_USER_NAME}
# (no apt deps: jq was unused cookiecutter boilerplate; the deprecated apt
#  bullseye-security mirror no longer serves its indexed jq — 2026-09-28)

FROM base as production

ENV SC_BUILD_TARGET production
ENV SC_BOOT_MODE production
ENV SC_SERVICE_VERSION 0.2.0

ENV INPUT_FOLDER="/input" \
    OUTPUT_FOLDER="/output"

# ── locked environment via uv sync --frozen (V8tp; no ad-hoc pip, no ~/.venv) ─
COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT="/opt/venv" \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    GIT_LFS_SKIP_SMUDGE=1 \
    PATH="/opt/venv/bin:${PATH}"

WORKDIR /build
COPY pyproject.toml uv.lock ./
COPY src/ src/
# --no-editable: uv sync defaults to EDITABLE project installs (.pth -> /build/src);
# the project is baked as a real wheel so /build can be removed afterwards.
RUN uv sync --frozen --no-dev --no-editable

# ── pinned scientific-stack checkouts (V8tp amended 2026-09-28) ───────────────
# PySONIC/MorphoSONIC setup.py declares packages=['<pkg>'] only: non-editable
# wheels DROP all subpackages (measured: ModuleNotFoundError 'PySONIC.core').
# 0.1.2 worked because it used pip install -e. We mirror that with source
# checkouts at pinned revs on PYTHONPATH — never mutable, never per-job.
ENV SC_PYSONIC_REV=6ee5e571edba358dbfa8436c066846fc5d787632 \
    SC_MORPHOSONIC_REV=19c86216da7939065bc6e719c03d41024a21c3ca \
    PYTHONPATH="/opt/pysonic-src:/opt/morphosonic-src" \
    PYMORPHOSONIC_LOOKUPS_MANIFEST="/opt/pysonic-src/PySONIC/lookups/lookups-manifest.json"

RUN git clone https://github.com/tjjlemaire/PySONIC.git /opt/pysonic-src \
    && cd /opt/pysonic-src && git checkout "${SC_PYSONIC_REV}" \
    && git clone https://github.com/tjjlemaire/MorphoSONIC.git /opt/morphosonic-src \
    && cd /opt/morphosonic-src && git checkout "${SC_MORPHOSONIC_REV}"

# NMODL mechanisms compiled IN-PACKAGE: MorphoSONIC getNmodlDir() resolves
# <pkg>/nmodl relative to its own file and loads x86_64/libnrnmech.so from it.
RUN cd /opt/morphosonic-src/MorphoSONIC/nmodl && nrnivmodl

# ── bundled lookup tables + identity manifest (C3, V11yv) ────────────────────
# Overwrite the LFS pointer stubs in the pinned checkout with the golden blobs
# (GitHub LFS objects are missing upstream — SPEC R6rg), then manifest them.
ENV SC_LUT_SOURCE="vendor blob from registry.speag.com/ci/osparc-sparc-internal/main/pymorphosonic:0.1.2@sha256:89c0ef71dafdf3a2db3b7406545111124b3235a5f36434829372bf4b012eceec"
COPY --chown=${SC_USER_NAME}:${SC_USER_NAME} vendor/lookups/0.1.2/ /opt/lookups-vendor/
RUN LOOKUP_DIR=/opt/pysonic-src/PySONIC/lookups \
    && mkdir -p "${LOOKUP_DIR}" \
    && cp /opt/lookups-vendor/*.pkl "${LOOKUP_DIR}/" \
    && python -m pymorphosonic.lookup_manifest "${LOOKUP_DIR}" \
         --out "${LOOKUP_DIR}/lookups-manifest.json" \
         --include FHnode_lookups_32nm_500kHz.pkl \
         --include SUseg_lookups_32nm_500kHz.pkl \
         --domain-class reference \
         --command "${SC_LUT_SOURCE}" \
    && rm -rf /opt/lookups-vendor

# copy docker bootup scripts + simcore service cli into the runtime home
# (0.1.2 layout: WORKDIR /home/${SC_USER_NAME}; /build is build-only)
WORKDIR /home/${SC_USER_NAME}
COPY --chown=${SC_USER_NAME}:${SC_USER_NAME} docker/python/*.sh docker/
COPY --chown=${SC_USER_NAME}:${SC_USER_NAME} service.cli/ service.cli/
RUN rm -rf /build
# necessary to be able to call run directly without sh in front
ENV PATH="/home/${SC_USER_NAME}/service.cli:${PATH}"

ENTRYPOINT [ "/bin/sh", "docker/entrypoint.sh", "/bin/sh", "-c" ]
## only for computational (also the "/bin/sh", "-c" above)
CMD ["run"]
