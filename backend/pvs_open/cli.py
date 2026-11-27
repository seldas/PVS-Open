"""CLI and double-click launcher entrypoints for PVS-Open."""

from __future__ import annotations

import argparse
import ctypes
import socket
import sys
import threading
import time
import webbrowser

import uvicorn

from pvs_open.config import get_settings
from pvs_open.mcp_installer import SUPPORTED_CLIENTS, register_mcp_client


def _is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.4)
        return sock.connect_ex((host, port)) == 0


def _pick_available_port(host: str, preferred_port: int) -> int:
    for port in range(preferred_port, preferred_port + 20):
        if not _is_port_open(host, port):
            return port
    return preferred_port


def _hide_console_window_windows() -> None:
    """Hide the empty Windows console window when double-clicked as a GUI launcher."""
    if sys.platform != "win32":
        return
    try:
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)  # SW_HIDE
    except Exception:
        pass


def _open_browser_soon(url: str, delay: float = 0.9) -> None:
    def _runner() -> None:
        time.sleep(delay)
        webbrowser.open(url)

    threading.Thread(target=_runner, daemon=True).start()


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(
        prog="pvs-open",
        description="PVS-Open: AI-Native openFDA FAERS Public Explorer",
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("mcp", help="Run the MCP server over stdio")

    serve_p = sub.add_parser("serve", help="Run the localhost Web Companion server")
    serve_p.add_argument("--host", default=settings.host)
    serve_p.add_argument("--port", type=int, default=settings.port)
    serve_p.add_argument("--open", action="store_true", help="Open the browser automatically")
    serve_p.add_argument("--reload", action="store_true")

    reg_p = sub.add_parser("register-mcp", help="Register PVS-Open MCP server in a desktop AI client")
    reg_p.add_argument("--client", choices=list(SUPPORTED_CLIENTS), default="antigravity")

    args = parser.parse_args(argv)

    # Default behavior when double-clicked (no subcommand):
    # 1) Hide the Windows console window so no black terminal stays open.
    # 2) If already running on preferred port, simply open the browser Welcome page and exit.
    # 3) Otherwise start the local server silently and open the Welcome page.
    if args.command is None:
        _hide_console_window_windows()
        if _is_port_open(settings.host, settings.port):
            webbrowser.open(f"http://{settings.host}:{settings.port}/")
            return 0

        port = _pick_available_port(settings.host, settings.port)
        url = f"http://{settings.host}:{port}/"
        _open_browser_soon(url, delay=0.9)
        from pvs_open.web_api import app

        uvicorn.run(app, host=settings.host, port=port, log_level="error")
        return 0

    if args.command == "mcp":
        from pvs_open.mcp_server import run_mcp_server

        run_mcp_server()
        return 0

    if args.command == "serve":
        if args.open:
            _open_browser_soon(f"http://{args.host}:{args.port}/", delay=0.9)
        from pvs_open.web_api import app

        if args.reload:
            uvicorn.run("pvs_open.web_api:app", host=args.host, port=args.port, reload=True, log_level="info")
        else:
            uvicorn.run(app, host=args.host, port=args.port, log_level="info")
        return 0

    if args.command == "register-mcp":
        res = register_mcp_client(args.client)
        print(f"Registered 'pvs-open' for {res['client']} at {res['config_path']}")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
