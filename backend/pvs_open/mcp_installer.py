"""1-Click MCP client registration helper for Antigravity and ChatGPT / Codex."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from pvs_open.config import is_frozen


SUPPORTED_CLIENTS = ("antigravity", "codex")

_CODEX_SECTION_RE = re.compile(r'^\s*\[mcp_servers\.(?:"pvs-open"|pvs-open)\]\s*$')
_ANY_TABLE_RE = re.compile(r"^\s*\[.*\]\s*$")


def get_client_config_path(client: str) -> Path:
    """Resolve the MCP configuration file path for a supported desktop AI client."""
    home = Path.home()
    if client == "antigravity":
        return home / ".gemini" / "antigravity" / "mcp_config.json"
    if client == "codex":
        return home / ".codex" / "config.toml"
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


def _upsert_codex_toml(existing_text: str, entry: dict[str, Any]) -> str:
    """Losslessly insert or replace [mcp_servers.pvs-open] in ~/.codex/config.toml."""
    lines = existing_text.splitlines()
    kept: list[str] = []
    skipping = False
    for line in lines:
        if _CODEX_SECTION_RE.match(line):
            skipping = True
            continue
        if skipping and _ANY_TABLE_RE.match(line):
            skipping = False
        if not skipping:
            kept.append(line)

    # Trim trailing blank lines for tidy formatting
    while kept and not kept[-1].strip():
        kept.pop()

    block = [
        "[mcp_servers.pvs-open]",
        f"command = {json.dumps(entry['command'])}",
        f"args = {json.dumps(entry['args'])}",
    ]
    if kept:
        return "\n".join(kept) + "\n\n" + "\n".join(block) + "\n"
    return "\n".join(block) + "\n"


def register_mcp_client(client: str, python_executable: str | None = None) -> dict[str, Any]:
    """Register or update the 'pvs-open' MCP server entry in the target desktop AI client."""
    cfg_path = get_client_config_path(client)
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    entry = build_mcp_server_entry(python_executable=python_executable)

    if client == "codex":
        existing = cfg_path.read_text(encoding="utf-8") if cfg_path.is_file() else ""
        updated = _upsert_codex_toml(existing, entry)
        cfg_path.write_text(updated, encoding="utf-8")
    else:
        data: dict[str, Any] = {}
        if cfg_path.is_file():
            try:
                data = json.loads(cfg_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                data = {}
        servers = data.setdefault("mcpServers", {})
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
            text = cfg_path.read_text(encoding="utf-8")
            if client == "codex":
                registered = any(_CODEX_SECTION_RE.match(ln) for ln in text.splitlines())
            else:
                try:
                    data = json.loads(text)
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
