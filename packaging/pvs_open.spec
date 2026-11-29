# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for building standalone onedir PVS-Open bundle (no UPX, lower AV false positives)."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

root = Path(SPECPATH).parent
static_dir = root / "backend" / "pvs_open" / "static"
version_file = Path(SPECPATH) / "version_info.txt"

hidden_imports = (
    collect_submodules("uvicorn")
    + collect_submodules("mcp.server")
    + collect_submodules("mcp.shared")
    + ["mcp.types", "pvs_open.web_api", "pvs_open.mcp_server"]
)

a = Analysis(
    [str(root / "backend" / "pvs_open" / "cli.py")],
    pathex=[str(root / "backend")],
    binaries=[],
    datas=[(str(static_dir), "pvs_open/static")],
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pandas", "numpy", "scipy"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PVS-Open",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    version=str(version_file) if version_file.is_file() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="PVS-Open",
)
