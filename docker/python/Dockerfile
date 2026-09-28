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

RUN apt-get update \
    && apt-get -y install --no-install-recommends \
    jq \
    && rm --recursive --force /var/lib/apt/lists/*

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
RUN uv sync --frozen --no-dev

# ── NMODL mechanisms compiled inside the installed package (mirrors 0.1.2) ───
ENV SC_MORPHOSONIC_REV=19c86216da7939065bc6e719c03d41024a21c3ca
RUN git clone https://github.com/tjjlemaire/MorphoSONIC.git /opt/MorphoSONIC-src \
    && cd /opt/MorphoSONIC-src && git checkout "${SC_MORPHOSONIC_REV}" \
    && SP="$(python -c 'import MorphoSONIC, os; print(os.path.dirname(MorphoSONIC.__file__))')" \
    && rm -rf "${SP}/nmodl" && cp -r MorphoSONIC/nmodl "${SP}/nmodl" \
    && cd "${SP}/nmodl" && nrnivmodl \
    && rm -rf /opt/MorphoSONIC-src

# ── bundled lookup tables + identity manifest (C3, V11yv) ────────────────────
ENV SC_LUT_SOURCE="vendor blob from registry.speag.com/ci/osparc-sparc-internal/main/pymorphosonic:0.1.2@sha256:89c0ef71dafdf3a2db3b7406545111124b3235a5f36434829372bf4b012eceec"
COPY --chown=${SC_USER_NAME}:${SC_USER_NAME} vendor/lookups/0.1.2/ /opt/lookups-vendor/
RUN SP="$(python -c 'import PySONIC, os; print(os.path.dirname(PySONIC.__file__))')" \
    && mkdir -p "${SP}/lookups" \
    && cp /opt/lookups-vendor/*.pkl "${SP}/lookups/" \
    && python -m pymorphosonic.lookup_manifest "${SP}/lookups" \
         --out "${SP}/lookups/lookups-manifest.json" \
         --include FHnode_lookups_32nm_500kHz.pkl \
         --domain-class reference \
         --command "${SC_LUT_SOURCE}" \
    && rm -rf /opt/lookups-vendor

# copy docker bootup scripts
COPY --chown=${SC_USER_NAME}:${SC_USER_NAME} docker/python/*.sh docker/
# copy simcore service cli
COPY --chown=${SC_USER_NAME}:${SC_USER_NAME} service.cli/ service.cli/
# necessary to be able to call run directly without sh in front
ENV PATH="/home/${SC_USER_NAME}/service.cli:${PATH}"

ENTRYPOINT [ "/bin/sh", "docker/entrypoint.sh", "/bin/sh", "-c" ]
## only for computational (also the "/bin/sh", "-c" above)
CMD ["run"]
