# Asks GitHub Copilot for people who have signed in with GitHub, see backend/app/llm/copilot_service.py.
# It is a container of its own, because the program of Copilot is not ours: it gets no data and no settings.
FROM python:3.15-slim-trixie
RUN useradd --uid 10001 --create-home app
WORKDIR /srv
COPY infra/copilot.lock .
RUN pip install --no-cache-dir -r copilot.lock
# The version that belongs to the SDK. It checks the download with the list of GitHub.
ENV COPILOT_CLI_EXTRACT_DIR=/opt/copilot PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN python -m copilot download-runtime && chmod -R a+rX /opt/copilot
COPY backend/app/llm/copilot_service.py .

USER app
CMD ["python", "-m", "uvicorn", "copilot_service:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
