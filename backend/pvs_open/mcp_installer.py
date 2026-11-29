"""1-Click MCP client registration helper for Antigravity, ChatGPT / Codex, Claude Desktop, and Cursor."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from pvs_open.config import is_frozen


SUPPORTED_CLIENTS = ("antigravity", "codex", "claude_desktop", "cursor")

_CODEX_SECTION_RE = re.compile(r'^\s*\[mcp_servers\.(?:"pvs-open"|pvs-open)\]\s*$')
_ANY_TABLE_RE = re.compile(r"^\s*\[.*\]\s*$")
_TOML_CMD_RE = re.compile(r'^\s*command\s*=\s*("(?:[^"\\]|\\.)*"|\'[^\']*\')\s*$')


def get_client_config_path(client: str) -> Path:
    """Resolve the MCP configuration file path for a supported desktop AI client."""
    home = Path.home()
    if client == "antigravity":
        return home / ".gemini" / "antigravity" / "mcp_config.json"
    if client == "codex":
        return home / ".codex" / "config.toml"
    if client == "claude_desktop":
        if sys.platform == "win32":
            appdata = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
            return appdata / "Claude" / "claude_desktop_config.json"
        if sys.platform == "darwin":
            return home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
        return home / ".config" / "Claude" / "claude_desktop_config.json"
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


def build_generic_mcp_config_json(python_executable: str | None = None) -> str:
    """Build a copy-pasteable standard MCP JSON snippet compatible with any MCP client."""
    payload = {
        "mcpServers": {
            "pvs-open": build_mcp_server_entry(python_executable=python_executable),
        }
    }
    return json.dumps(payload, indent=2)


def _paths_match(a: str, b: str) -> bool:
    try:
        return os.path.normcase(str(Path(a).resolve())) == os.path.normcase(str(Path(b).resolve()))
    except OSError:
        return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def _extract_codex_command(text: str) -> tuple[bool, str | None]:
    """Return (registered, command) from ~/.codex/config.toml."""
    in_section = False
    registered = False
    command: str | None = None
    for line in text.splitlines():
        if _CODEX_SECTION_RE.match(line):
            in_section = True
            registered = True
            continue
        if in_section and _ANY_TABLE_RE.match(line):
            in_section = False
            continue
        if in_section:
            m = _TOML_CMD_RE.match(line)
            if m:
                raw = m.group(1)
                if raw.startswith('"'):
                    try:
                        command = json.loads(raw)
                    except json.JSONDecodeError:
                        command = raw.strip('"')
                else:
                    command = raw.strip("'")
    return (registered, command)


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


def inspect_mcp_clients(python_executable: str | None = None) -> list[dict[str, Any]]:
    """Inspect registration status and command path drift across supported desktop AI clients."""
    expected_entry = build_mcp_server_entry(python_executable=python_executable)
    expected_cmd = str(expected_entry["command"])
    statuses: list[dict[str, Any]] = []
    for client in SUPPORTED_CLIENTS:
        cfg_path = get_client_config_path(client)
        registered = False
        registered_cmd: str | None = None
        if cfg_path.is_file():
            text = cfg_path.read_text(encoding="utf-8")
            if client == "codex":
                registered, registered_cmd = _extract_codex_command(text)
            else:
                try:
                    data = json.loads(text)
                    entry = (data.get("mcpServers") or {}).get("pvs-open")
                    if isinstance(entry, dict):
                        registered = True
                        raw_cmd = entry.get("command")
                        registered_cmd = str(raw_cmd) if raw_cmd else None
                except json.JSONDecodeError:
                    registered = False
        path_mismatch = bool(registered and registered_cmd and not _paths_match(registered_cmd, expected_cmd))
        statuses.append(
            {
                "client": client,
                "config_path": str(cfg_path),
                "registered": registered,
                "registered_command": registered_cmd,
                "expected_command": expected_cmd,
                "path_mismatch": path_mismatch,
            }
        )
    return statuses
