"""Launch the WinForms viewer (GerView stack: System.Windows.Forms + GDI 1px hair)."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_TITLE = "Gerber 位号识别"
EXE_NAME = "GerberOcr.Desktop.exe"


def find_desktop_exe() -> Path | None:
    root = Path(__file__).resolve().parents[1]
    candidates = [
        root / EXE_NAME,
        root / "desktop_win" / "publish" / EXE_NAME,
        root / "desktop_win" / "bin" / "Release" / "net472" / EXE_NAME,
        root / "desktop_win" / "bin" / "Debug" / "net472" / EXE_NAME,
        root / "desktop_win" / "bin" / "Release" / "net8.0-windows" / EXE_NAME,
        root / "desktop_win" / "bin" / "Debug" / "net8.0-windows" / EXE_NAME,
    ]
    env = os.environ.get("GERBER_OCR_WINFORMS_EXE")
    if env:
        candidates.insert(0, Path(env))
    for path in candidates:
        if path.is_file():
            return path
    return None


def winforms_argv(samples_root: Path, *, python: str | None = None, home: bool = False) -> list[str] | None:
    """Command line for the GerView-stack viewer, or None if the stack is unavailable."""
    exe = find_desktop_exe()
    if exe is None:
        return None
    app_root = Path(__file__).resolve().parents[1]
    tail = [
        str(exe),
        "--samples",
        str(samples_root),
        "--python",
        python or sys.executable,
        "--root",
        str(app_root),
    ]
    if home:
        tail.append("--home")
    if sys.platform == "win32":
        return tail
    mono = shutil.which("mono")
    if not mono:
        return None
    return [mono, *tail]


def launch_winforms(samples_root: Path, *, python: str | None = None, home: bool = False) -> bool:
    """Start GerView-stack viewer. Returns False when the exe/runtime is missing."""
    cmd = winforms_argv(samples_root, python=python, home=home)
    if not cmd:
        return False
    import subprocess

    subprocess.call(cmd)
    return True
