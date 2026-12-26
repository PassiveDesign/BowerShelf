# Alpine is used for its SQLite, which has the fix for the WAL-reset bug.
ARG BASE=python:3.12.16-alpine3.24@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89

FROM ${BASE} AS builder
WORKDIR /app
RUN pip install --no-cache-dir uv==0.14.0
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy
COPY pyproject.toml uv.lock /app/
RUN uv sync --locked --no-dev

FROM builder AS test
RUN uv sync --locked
COPY server /app/server
COPY web /app/web
COPY scripts /app/scripts
COPY tests /app/tests
ENV PATH="/opt/venv/bin:$PATH"

FROM ${BASE} AS runtime
WORKDIR /app
RUN apk add --no-cache su-exec=0.3-r0
COPY --from=builder /opt/venv /opt/venv
COPY server /app/server
COPY web/index.html /app/web/index.html
COPY docker/entrypoint.sh /app/entrypoint.sh
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH=/app/server \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
LABEL org.opencontainers.image.source="https://github.com/PassiveDesign/BowerShelf" \
      org.opencontainers.image.licenses="MIT"
EXPOSE 8485
VOLUME /config
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --start-interval=2s \
    CMD ["python", "-m", "bowershelf.healthcheck"]
# Naming the shell avoids relying on an executable bit.
ENTRYPOINT ["/bin/sh", "/app/entrypoint.sh"]
