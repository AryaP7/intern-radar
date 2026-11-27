FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    VIRTUAL_ENV=/app/.venv \
    PATH="/app/.venv/bin:$PATH"

# Dependencies in their own layer so editing a source file does not reinstall them.
# Quote the specifiers -- an unquoted ">=" is a shell redirect, not a version pin.
RUN uv venv /app/.venv \
 && uv pip install --no-cache "httpx>=0.27" "rich>=13.7" "pyyaml>=6.0"

COPY radar/ ./radar/
COPY config.yaml boards.yaml ./

# The database must live on the mounted volume. Without it, every scheduled run
# starts from an empty DB, sees all ~365 postings as new, and re-alerts forever.
ENV RADAR_DB=/data/radar.db \
    RADAR_DESKTOP_TOAST=false

# Secrets are never baked in -- RADAR_WEBHOOK_URL and RADAR_DISCORD_USER_ID come
# from Railway service variables at runtime.

CMD ["python", "-m", "radar.cli", "poll"]
