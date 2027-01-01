# The part in Rust, see backend/native/README.md. The compiler does not get into the image of the backend.
FROM rust:1-slim-trixie AS native
COPY --from=python:3.14-slim-trixie /usr/local /usr/local
RUN ldconfig
COPY backend/native /native
RUN pip wheel --no-cache-dir --wheel-dir /wheels /native

# trixie: the internal wheels need glibc 2.38
FROM python:3.14-slim-trixie

# git reads repositories with source code. With HTTPS, as pip below: some proxies let nothing else through
RUN sed -i 's|http://|https://|' /etc/apt/sources.list.d/debian.sources \
    && apt-get update && apt-get install -y --no-install-recommends ca-certificates git libgomp1 \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --uid 10001 --create-home app && mkdir /data /local && chown app:app /data /local
WORKDIR /srv
COPY backend/install_models.py .
RUN python install_models.py
COPY backend/requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY --from=native /wheels /tmp/native
RUN pip install --no-cache-dir /tmp/native/*.whl && python -c "import meadas_native"
# Reads ByteSoup files. It is internal and optional, see infra/wheels/README.md.
COPY infra/wheels/ /tmp/wheels/
RUN set -e; if ls /tmp/wheels/*.whl > /dev/null 2>&1; then \
      apt-get update; \
      apt-get install -y --no-install-recommends libzstd1 liblz4-1 libgomp1; \
      rm -rf /var/lib/apt/lists/*; \
      pip install --no-cache-dir -c requirements.lock /tmp/wheels/*.whl; \
      python -c "import bytesoup_reader"; \
    fi
COPY backend/ .
# The sample recordings, for the workspace “Examples”. The address is the same as in the project,
# seen from here, see app/services/examples.py.
COPY docs/example /docs/example

USER app
# WEB_CONCURRENCY: processes of the API. uvicorn reads it
ENV PYTHONUNBUFFERED=1 DATA_DIR=/data JOB_BACKEND=celery WEB_CONCURRENCY=2
VOLUME /data
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
