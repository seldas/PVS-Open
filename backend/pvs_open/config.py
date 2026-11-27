"""Configuration and runtime path management for PVS-Open (source & PyInstaller frozen modes)."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(env_path: Path) -> None:
    """Load simple KEY=VALUE pairs from a .env file without external dependencies."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def is_frozen() -> bool:
    """Return True when running from a PyInstaller-packaged executable."""
    return bool(getattr(sys, "frozen", False))


@dataclass(frozen=True)
class Settings:
    """Resolved runtime settings for PVS-Open."""

    project_root: Path
    data_dir: Path
    db_path: Path
    exports_dir: Path
    static_dir: Path
    openfda_api_key: str | None
    host: str
    port: int
    cache_ttl_seconds: int
    frozen: bool


def get_settings() -> Settings:
    """Resolve and ensure all runtime directories exist."""
    frozen = is_frozen()
    default_base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    default_data_dir = default_base / "PVS-Open" / "data"
    if frozen:
        bundle_dir = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
        project_root = Path(sys.executable).resolve().parent
        static_dir = bundle_dir / "pvs_open" / "static"
    else:
        package_dir = Path(__file__).resolve().parent
        project_root = package_dir.parent.parent
        static_dir = package_dir / "static"

    _load_dotenv(project_root / ".env")

    raw_data_dir = os.environ.get("PVS_OPEN_DATA_DIR", "").strip()
    data_dir = Path(raw_data_dir).expanduser().resolve() if raw_data_dir else default_data_dir.resolve()
    exports_dir = data_dir / "exports"
    data_dir.mkdir(parents=True, exist_ok=True)
    exports_dir.mkdir(parents=True, exist_ok=True)

    api_key = os.environ.get("OPENFDA_API_KEY", "").strip() or None
    host = os.environ.get("PVS_OPEN_HOST", "127.0.0.1").strip() or "127.0.0.1"
    port = int(os.environ.get("PVS_OPEN_PORT", "8788").strip() or "8788")
    cache_ttl = int(os.environ.get("PVS_OPEN_CACHE_TTL", "3600").strip() or "3600")

    return Settings(
        project_root=project_root,
        data_dir=data_dir,
        db_path=data_dir / "pvs_open.db",
        exports_dir=exports_dir,
        static_dir=static_dir,
        openfda_api_key=api_key,
        host=host,
        port=port,
        cache_ttl_seconds=cache_ttl,
        frozen=frozen,
    )
