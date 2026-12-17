# syntax=docker/dockerfile:1.7
# Checkoutclock web app: Django + gunicorn + WhiteNoise, data on a /data volume.

ARG PYTHON_VERSION=3.12

# ---------------------------------------------------------------- build stage
FROM python:${PYTHON_VERSION}-slim AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 UV_NO_CACHE=1
RUN pip install "uv>=0.5,<1"
WORKDIR /src

COPY pyproject.toml uv.lock README.md LICENSE CHANGELOG.md ./
COPY importers ./importers
COPY src ./src
COPY scripts ./scripts

ARG BUILD_NUMBER=dev
ARG GIT_SHA=""
ARG BUILD_DATE=""
RUN python scripts/write_build_info.py --build-number "${BUILD_NUMBER}" --commit "${GIT_SHA}" --built-at "${BUILD_DATE}"

# Locked third-party dependencies, then the two project wheels without resolving again.
RUN uv export --frozen --no-dev --no-emit-workspace --extra postgres --format requirements-txt -o /tmp/requirements.txt \
 && uv build --all-packages --wheel -o /wheels \
 && python -m venv /opt/venv \
 && /opt/venv/bin/pip install --require-hashes -r /tmp/requirements.txt \
 && /opt/venv/bin/pip install --no-deps /wheels/*.whl

# -------------------------------------------------------------- runtime stage
FROM python:${PYTHON_VERSION}-slim

ARG BUILD_NUMBER=dev
ARG GIT_SHA=""
ARG BUILD_DATE=""
ARG VERSION=0.1.0
LABEL org.opencontainers.image.title="Checkoutclock" \
      org.opencontainers.image.description="E-book license expiry and renewal forecasts for libraries" \
      org.opencontainers.image.source="https://github.com/lobojoel2003/Checkoutclock" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${GIT_SHA}" \
      org.opencontainers.image.created="${BUILD_DATE}"

ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    CHECKOUTCLOCK_DATA_DIR=/data \
    CHECKOUTCLOCK_STATIC_ROOT=/opt/checkoutclock/static \
    CHECKOUTCLOCK_STATIC_MANIFEST=1 \
    GUNICORN_CMD_ARGS="--bind=0.0.0.0:8000 --workers=3 --timeout=120 --access-logfile=-"

RUN groupadd --system --gid 10001 checkoutclock \
 && useradd --system --uid 10001 --gid checkoutclock --home-dir /data --no-create-home checkoutclock \
 && mkdir -p /data /opt/checkoutclock/static \
 && chown checkoutclock:checkoutclock /data

COPY --from=build /opt/venv /opt/venv
RUN checkoutclock collectstatic --noinput --verbosity 0
COPY --chmod=0755 docker/entrypoint.sh /usr/local/bin/checkoutclock-entrypoint

USER checkoutclock
WORKDIR /data
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status != 200)"]

ENTRYPOINT ["checkoutclock-entrypoint"]
CMD ["gunicorn", "checkoutclock.wsgi"]
