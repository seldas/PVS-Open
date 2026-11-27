"""1-Click MCP client registration helper for Antigravity, Claude Desktop, and Cursor."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from pvs_open.config import is_frozen


SUPPORTED_CLIENTS = ("antigravity", "claude", "cursor")


def get_client_config_path(client: str) -> Path:
    """Resolve the MCP configuration file path for a supported desktop AI client."""
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
    if client == "antigravity":
        return home / ".gemini" / "antigravity" / "mcp_config.json"
    if client == "claude":
        if sys.platform == "win32":
            return appdata / "Claude" / "claude_desktop_config.json"
        return home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    if client == "cursor":
        return home / ".cursor" / "mcp.json"
    raise ValueError(f"Unsupported client '{client}'. Choose one of: {', '.join(SUPPORTED_CLIENTS)}")


def build_mcp_server_entry(python_executable: str | None = None) -> dict[str, Any]:
    """Build the stdio MCP server entry for frozen PVS-Open.exe or Python source runtime."""
    if is_frozen() and python_executable is None:
        return {
            "command": str(Path(sys.executable).resolve()),
            "args": ["mcp"],
        }
    exe = str(Path(python_executable or sys.executable).resolve())
    return {
        "command": exe,
        "args": ["-m", "pvs_open.cli", "mcp"],
    }


def register_mcp_client(client: str, python_executable: str | None = None) -> dict[str, Any]:
    """Register or update the 'pvs-open' MCP server entry in the target desktop AI client."""
    cfg_path = get_client_config_path(client)
    cfg_path.parent.mkdir(parents=True, exist_ok=True)

    data: dict[str, Any] = {}
    if cfg_path.is_file():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = {}

    servers = data.setdefault("mcpServers", {})
    entry = build_mcp_server_entry(python_executable=python_executable)
    servers["pvs-open"] = entry
    cfg_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    return {
        "client": client,
        "config_path": str(cfg_path),
        "entry": entry,
        "registered": True,
    }


def inspect_mcp_clients() -> list[dict[str, Any]]:
    """Inspect registration status across supported desktop AI clients."""
    statuses: list[dict[str, Any]] = []
    for client in SUPPORTED_CLIENTS:
        cfg_path = get_client_config_path(client)
        registered = False
        if cfg_path.is_file():
            try:
                data = json.loads(cfg_path.read_text(encoding="utf-8"))
                registered = "pvs-open" in (data.get("mcpServers") or {})
            except json.JSONDecodeError:
                registered = False
        statuses.append(
            {
                "client": client,
                "config_path": str(cfg_path),
                "registered": registered,
            }
        )
    return statuses
