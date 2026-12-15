# Tessera terminal. Paper trading by default; venue keys are read from the mounted data/ volume, never baked in.
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends g++ curl \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 tessera
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt numba

COPY --chown=tessera:tessera tessera ./tessera
COPY --chown=tessera:tessera pyproject.toml README.md ./
RUN python -c "from tessera.native import build; build()" || echo "native core will build on first use"

RUN mkdir -p /app/data && chown tessera:tessera /app/data
USER tessera
VOLUME ["/app/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s CMD curl -sf http://localhost:8000/api/t/state > /dev/null || exit 1

# Build the harness once:  docker run --rm -v tessera-data:/app/data tessera python -m tessera harness backfill --days 35
CMD ["python", "-m", "tessera", "serve", "--host", "0.0.0.0", "--port", "8000"]
