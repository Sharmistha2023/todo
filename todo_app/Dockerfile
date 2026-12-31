# Todo app — DKubeX platform app image. Pushed to ghcr.io (see README).
#
# Runtime only: the app's container is defined by the chart's deployment.yaml,
# which injects DATABASE_URL (from the auto-provisioned postgres),
# DKUBEX_BASE_PATH and GATEWAY_TOKEN as environment.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py ./
COPY static/ ./static/

# The pod runs as a non-root user (1000:1000) per the chart's deployment; match it here.
RUN useradd -u 1000 -m appuser && chown -R 1000:1000 /app
USER 1000:1000

EXPOSE 8080

# PORT and DKUBEX_BASE_PATH come from the chart's ConfigMap.
# --root-path makes FastAPI generate correct URLs behind the base-path prefix.
CMD ["sh", "-c", "exec python -m uvicorn main:app --host 0.0.0.0 --port \"${PORT}\" --root-path \"${DKUBEX_BASE_PATH}\""]
