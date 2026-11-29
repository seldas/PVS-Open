"""Configuration and runtime path management for PVS-Open (source & PyInstaller frozen modes)."""

from __future__ import annotations

import json
import os
import socket
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any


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


def _read_user_settings(data_dir: Path) -> dict[str, Any]:
    path = data_dir / "settings.json"
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def save_openfda_api_key(data_dir: Path, api_key: str | None) -> dict[str, Any]:
    """Persist or clear the user's openFDA API key in data_dir/settings.json."""
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / "settings.json"
    cfg = _read_user_settings(data_dir)
    cleaned = (api_key or "").strip()
    if cleaned:
        cfg["openfda_api_key"] = cleaned
    else:
        cfg.pop("openfda_api_key", None)
    path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return {
        "has_openfda_api_key": bool(cleaned),
        "masked_key": mask_api_key(cleaned or None),
    }


def mask_api_key(api_key: str | None) -> str | None:
    if not api_key:
        return None
    if len(api_key) <= 8:
        return "****"
    return f"{api_key[:4]}••••{api_key[-4:]}"


def _runtime_state_path(data_dir: Path) -> Path:
    return data_dir / "runtime.json"


def write_runtime_state(data_dir: Path, host: str, port: int) -> Path:
    """Persist the currently listening local server host/port/pid for cross-process discovery."""
    data_dir.mkdir(parents=True, exist_ok=True)
    path = _runtime_state_path(data_dir)
    payload = {"host": host, "port": int(port), "pid": os.getpid()}
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def read_runtime_state(data_dir: Path) -> dict[str, Any] | None:
    """Read the last recorded local server runtime state, if any."""
    path = _runtime_state_path(data_dir)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "port" in data:
            return data
    except (json.JSONDecodeError, OSError):
        pass
    return None


def clear_runtime_state(data_dir: Path, expected_pid: int | None = None) -> None:
    """Remove runtime.json on clean shutdown (only if it belongs to expected_pid when given)."""
    path = _runtime_state_path(data_dir)
    if not path.is_file():
        return
    if expected_pid is not None:
        current = read_runtime_state(data_dir)
        if current and current.get("pid") != expected_pid:
            return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def is_port_in_use(host: str, port: int, timeout: float = 0.4) -> bool:
    """Return True if any TCP process is listening on host:port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        return sock.connect_ex((host, port)) == 0


def pick_available_port(host: str, preferred_port: int, span: int = 20) -> int:
    """Find the first free TCP port starting from preferred_port."""
    for port in range(preferred_port, preferred_port + span):
        if not is_port_in_use(host, port):
            return port
    return preferred_port


def is_pvs_open_running(host: str, port: int, timeout: float = 0.7) -> bool:
    """Verify that a PVS-Open instance (not another app) is serving /api/health on host:port."""
    url = f"http://{host}:{port}/api/health"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return False
            body = json.loads(resp.read().decode("utf-8"))
            return isinstance(body, dict) and body.get("status") == "ok" and (
                body.get("app") == "pvs-open" or "public_data_notice" in body
            )
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return False


def discover_running_server(data_dir: Path, preferred_host: str, preferred_port: int) -> tuple[str, int] | None:
    """Locate an already-running PVS-Open local server via runtime.json or the preferred port."""
    rt = read_runtime_state(data_dir)
    if rt:
        rt_host = str(rt.get("host") or preferred_host)
        try:
            rt_port = int(rt["port"])
        except (TypeError, ValueError):
            rt_port = preferred_port
        if is_pvs_open_running(rt_host, rt_port):
            return (rt_host, rt_port)
    if is_pvs_open_running(preferred_host, preferred_port):
        return (preferred_host, preferred_port)
    return None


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
    cloud_mode: bool
    public_url: str | None
    chatgpt_gpt_url: str | None
    rate_limit_per_min: int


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

    cloud_mode = os.environ.get("PVS_OPEN_CLOUD_MODE", "").strip().lower() in {"1", "true", "yes", "on"}
    raw_public_url = os.environ.get("PVS_OPEN_PUBLIC_URL", "").strip().rstrip("/")
    public_url = raw_public_url or None
    chatgpt_gpt_url = os.environ.get("PVS_OPEN_CHATGPT_GPT_URL", "").strip() or None

    raw_data_dir = os.environ.get("PVS_OPEN_DATA_DIR", "").strip()
    data_dir = Path(raw_data_dir).expanduser().resolve() if raw_data_dir else default_data_dir.resolve()
    exports_dir = data_dir / "exports"
    data_dir.mkdir(parents=True, exist_ok=True)
    exports_dir.mkdir(parents=True, exist_ok=True)

    # User-saved key in settings.json takes priority over .env in local mode; in cloud mode prefer env var
    user_cfg = _read_user_settings(data_dir)
    saved_key = str(user_cfg.get("openfda_api_key") or "").strip()
    env_key = os.environ.get("OPENFDA_API_KEY", "").strip()
    api_key = (env_key or saved_key or None) if cloud_mode else (saved_key or env_key or None)

    default_host = "0.0.0.0" if cloud_mode else "127.0.0.1"
    host = os.environ.get("PVS_OPEN_HOST", default_host).strip() or default_host
    raw_port = os.environ.get("PORT") or os.environ.get("PVS_OPEN_PORT") or "8788"
    port = int(raw_port.strip() or "8788")
    cache_ttl = int(os.environ.get("PVS_OPEN_CACHE_TTL", "3600").strip() or "3600")
    default_rl = "60" if cloud_mode else "0"
    rate_limit = int(os.environ.get("PVS_OPEN_RATE_LIMIT_PER_MIN", default_rl).strip() or default_rl)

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
        cloud_mode=cloud_mode,
        public_url=public_url,
        chatgpt_gpt_url=chatgpt_gpt_url,
        rate_limit_per_min=rate_limit,
    )
