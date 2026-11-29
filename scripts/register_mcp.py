"""Register PVS-Open MCP server with Antigravity, ChatGPT / Codex, Claude Desktop, or Cursor."""

from __future__ import annotations

import argparse
import sys

from pvs_open.mcp_installer import SUPPORTED_CLIENTS, register_mcp_client


def main() -> int:
    parser = argparse.ArgumentParser(description="Register PVS-Open MCP server in desktop AI clients.")
    parser.add_argument(
        "--client",
        choices=list(SUPPORTED_CLIENTS),
        default="antigravity",
        help="Target AI companion client",
    )
    parser.add_argument("--python", default=sys.executable, help="Python executable to run pvs_open.cli")
    args = parser.parse_args()

    res = register_mcp_client(args.client, python_executable=args.python)
    print(f"Registered 'pvs-open' MCP server for {res['client']} at {res['config_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
