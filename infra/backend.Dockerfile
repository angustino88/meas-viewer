# trixie: the internal wheels need glibc 2.38
FROM python:3.14-slim-trixie

RUN useradd --uid 10001 --create-home app && mkdir /data && chown app:app /data
WORKDIR /srv
COPY backend/requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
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

USER app
ENV PYTHONUNBUFFERED=1 MV_DATA_DIR=/data MV_JOB_BACKEND=celery
VOLUME /data
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
