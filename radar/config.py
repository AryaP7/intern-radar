from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config.yaml"
DEFAULT_BOARDS = ROOT / "boards.yaml"
DOTENV = ROOT / ".env"


def _bool(v: str) -> bool:
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def _csv(v: str) -> list[str]:
    return [x.strip() for x in v.split(",") if x.strip()]


# Anything secret or environment-specific is overridable, so the same config.yaml
# works on a laptop and in a container. Railway supplies these as service variables;
# locally they come from .env (gitignored).
ENV_MAP: dict[str, tuple[str, object]] = {
    "RADAR_DB": ("db", str),
    "RADAR_WEBHOOK_URL": ("webhook_url", str),
    "RADAR_DISCORD_USER_ID": ("discord_user_id", str),
    "RADAR_DISCORD_HANDLE": ("discord_handle", str),
    "RADAR_MIN_SCORE": ("min_score", float),
    "RADAR_PING_MIN_SCORE": ("ping_min_score", float),
    "RADAR_DESKTOP_TOAST": ("desktop_toast", _bool),
    "RADAR_INTERVAL": ("interval_seconds", int),
    "RADAR_CONCURRENCY": ("concurrency", int),
    "RADAR_LOCATIONS": ("locations", _csv),
    "RADAR_LOCATION_MODE": ("location_mode", str),
}


def load_dotenv(path: Path | None = None) -> None:
    """Minimal .env reader. Real environment variables always win."""
    p = Path(path or DOTENV)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def load_config(path: Path | None = None) -> dict:
    load_dotenv()
    p = Path(path or DEFAULT_CONFIG)
    if not p.exists():
        raise SystemExit(f"missing config: {p}  (copy the shipped config.yaml)")
    cfg = yaml.safe_load(p.read_text(encoding="utf-8")) or {}

    for env_key, (cfg_key, cast) in ENV_MAP.items():
        raw = os.environ.get(env_key)
        if raw not in (None, ""):
            try:
                cfg[cfg_key] = cast(raw)
            except (TypeError, ValueError):
                raise SystemExit(f"{env_key}={raw!r} is not a valid {cast.__name__}")

    cfg.setdefault("db", str(ROOT / "radar.db"))
    cfg.setdefault("concurrency", 12)
    cfg.setdefault("timeout", 25)
    cfg.setdefault("min_score", 0)
    return cfg


def digest_path(cfg: dict) -> Path:
    """Write the digest beside the database so it lands on the mounted volume."""
    return Path(cfg["db"]).resolve().parent / "digest.html"


def load_boards(path: Path | None = None) -> list[dict]:
    p = Path(path or DEFAULT_BOARDS)
    if not p.exists():
        return []
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    boards = data.get("boards", [])
    out = []
    for b in boards:
        if not isinstance(b, dict) or "source" not in b:
            continue
        if b.get("enabled") is False:
            continue
        out.append(b)
    return out


def save_boards(boards: list[dict], path: Path | None = None) -> None:
    p = Path(path or DEFAULT_BOARDS)
    p.write_text(yaml.safe_dump({"boards": boards}, sort_keys=False,
                                allow_unicode=True), encoding="utf-8")
