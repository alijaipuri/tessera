# Tessera public web demo on Hugging Face Spaces (Docker SDK).
# Read-only for visitors, paper trading only, OKX public market data (Bybit blocks US servers).
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends g++ curl \
    && rm -rf /var/lib/apt/lists/*
# Spaces run the container as uid 1000
RUN useradd --create-home --uid 1000 user
WORKDIR /home/user/app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt numba

COPY --chown=user:user tessera ./tessera
COPY --chown=user:user pyproject.toml ./
USER user
RUN python -c "from tessera.native import build; build()" || echo "native core will build on first use"
RUN mkdir -p data

# TESSERA_AUTH=on + TESSERA_PUBLIC=1: anonymous visitors may read everything and change nothing.
# No admin account exists, and the first admin can only be created from inside the container.
# TESSERA_AUTOSETUP=1: on first start, download 21 days of history and train (a few minutes).
ENV TESSERA_VENUE=okx \
    TESSERA_AUTH=on \
    TESSERA_PUBLIC=1 \
    TESSERA_AUTOSETUP=1 \
    PYTHONUNBUFFERED=1
EXPOSE 7860
CMD ["python", "-m", "tessera", "serve", "--host", "0.0.0.0", "--port", "7860"]
