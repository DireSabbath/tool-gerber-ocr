"""Launch the WinForms viewer (GerView stack: System.Windows.Forms + GDI XOR)."""

from __future__ import annotations

import os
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


def launch_winforms(samples_root: Path, *, python: str | None = None) -> bool:
    """Start GerView-stack viewer. Returns False when the exe is missing or not Windows."""
    if os.environ.get("GERBER_OCR_TK") == "1":
        return False
    if sys.platform != "win32" and not os.environ.get("GERBER_OCR_WINFORMS"):
        return False
    exe = find_desktop_exe()
    if exe is None:
        return False
    import subprocess

    app_root = Path(__file__).resolve().parents[1]
    cmd = [
        str(exe),
        "--samples",
        str(samples_root),
        "--python",
        python or sys.executable,
        "--root",
        str(app_root),
    ]
    subprocess.call(cmd)
    return True
