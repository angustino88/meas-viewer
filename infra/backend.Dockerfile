FROM python:3.14-slim

RUN useradd --uid 10001 --create-home app && mkdir /data && chown app:app /data
WORKDIR /srv
COPY backend/requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY backend/ .

USER app
ENV PYTHONUNBUFFERED=1 MV_DATA_DIR=/data MV_JOB_BACKEND=celery
VOLUME /data
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
