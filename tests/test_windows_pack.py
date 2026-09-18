import os
import shutil
import subprocess
from pathlib import Path

import pytest

from pack.build_windows_portable import (
    README_NAME,
    REQ_FILE,
    RUNTIME_MARKERS,
    WHEEL_MARKERS,
    write_launchers,
    write_pth,
)


def test_windows_pack_recipe_covers_runtime_and_ocr():
    req = REQ_FILE.read_text(encoding="utf-8")
    assert "rapidocr-onnxruntime" in req
    assert "xlrd" not in req
    assert "xlrd" not in WHEEL_MARKERS
    assert "opencv-python-headless" in req
    assert "numpy" in req
    assert "flask" not in req
    assert "pytest" not in req
    assert "pytesseract" not in req
    assert "runtime/_tkinter.pyd" not in RUNTIME_MARKERS
    assert "runtime/python312._pth" in RUNTIME_MARKERS
    assert "runtime/vcruntime140.dll" in RUNTIME_MARKERS
    assert "GerberOCR-smoke.cmd" in RUNTIME_MARKERS
    assert "smoke.py" in RUNTIME_MARKERS
    assert "GerberOcr.Desktop.exe" in RUNTIME_MARKERS
    assert "rapidocr_onnxruntime" in WHEEL_MARKERS
    assert "gerber_ocr/fonts/DejaVuSans-Bold.ttf" in RUNTIME_MARKERS
    font = Path("gerber_ocr/fonts/DejaVuSans-Bold.ttf")
    assert font.is_file() and font.stat().st_size > 100_000


def test_windows_launchers_are_self_contained(tmp_path):
    write_launchers(tmp_path)
    write_pth(tmp_path)
    bat = (tmp_path / "GerberOCR.bat").read_text(encoding="ascii")
    console = (tmp_path / "GerberOCR-console.bat").read_text(encoding="ascii")
    smoke_cmd = (tmp_path / "GerberOCR-smoke.cmd").read_text(encoding="ascii")
    smoke_py = (tmp_path / "smoke.py").read_text(encoding="utf-8")
    pth = (tmp_path / "python312._pth").read_text(encoding="utf-8")
    readme = (tmp_path / README_NAME).read_text(encoding="utf-8-sig")
    pth_lines = [ln.strip() for ln in pth.splitlines() if ln.strip()]
    assert "python.exe" in console
    assert "GerberOcr.Desktop.exe" in bat
    pack = Path("pack/build_windows_portable.py").read_text(encoding="utf-8")
    assert "_winforms_sources_newer" in pack
    assert "st_mtime" in pack
    assert "GerberOcr.Desktop.exe.config" in pack
    assert "--python" in bat
    assert "--root" in bat
    # "%~dp0" as a quoted dir is C:\foo\" on Windows (backslash escapes ").
    assert '--samples "%~dp0."' in bat
    assert '--root "%~dp0."' in bat
    assert '--samples "%~dp0"' not in bat.replace('%~dp0.', '')
    assert '--samples "%~dp0."' in console
    assert '--root "%~dp0."' in console
    assert "GerberOcr.Desktop.exe" in bat
    assert "--home" not in bat
    assert "-m gerber_ocr serve" not in bat
    assert "TCL_LIBRARY" not in bat and "TK_LIBRARY" not in bat
    assert "PYTHONUTF8=1" in bat and "PYTHONUTF8=1" in console
    assert "PYTHONIOENCODING=utf-8" in bat
    assert "PYTHONUTF8=1" in smoke_cmd
    assert "PYTHONUTF8" in smoke_py
    assert "Lib\\site-packages" in pth
    assert "import site" in pth
    assert ".." in pth_lines
    assert "Python" in readme
    assert "Tesseract" in readme
    assert "GerberOCR.bat" in readme
    assert "GerberOCR-smoke.cmd" in readme
    assert "runtime\\python.exe" in smoke_cmd
    assert "smoke.py" in smoke_cmd
    assert "not bundled python" in smoke_py
    assert "RapidOCR" in smoke_py
    assert "import xlrd" not in smoke_py
    assert "--no-ocr" in smoke_py
    assert "no-sample-skip-cli" in smoke_py
    assert "winforms-ok" in smoke_py
    assert "GerberOcr.Desktop.exe" in smoke_py
    assert "WinForms" in readme


def test_windows_portable_workflow_packs_on_main_merge():
    """Merge to main republishes on ubuntu (Linux already cross-builds the Windows zip)."""
    yml = Path(".github/workflows/windows-portable.yml").read_text(encoding="utf-8")
    on = yml[yml.find("\non:") : yml.find("\njobs:")]
    assert "cursor/" not in on
    assert "workflow_dispatch:" in on
    assert "branches: [main]" in on
    assert "ubuntu-latest" in yml
    assert "windows-latest" not in yml
    assert "python pack/publish_rolling.py" in yml
    assert "pull_request:" not in on


def test_windows_cli_forces_utf8_stdio():
    from gerber_ocr.__main__ import _configure_stdio

    src = Path("gerber_ocr/__main__.py").read_text(encoding="utf-8")
    assert "_configure_stdio" in src
    assert "PYTHONUTF8" in src
    assert 'errors="replace"' in src
    _configure_stdio()


def test_desktop_structs_avoid_cs8983_pack_fail() -> None:
    """Windows pack `dotnet publish` fails CS8983 if a struct has field initializers but no ctor."""
    import re

    for path in Path("desktop_win").glob("*.cs"):
        src = path.read_text(encoding="utf-8")
        for m in re.finditer(r"(?:readonly\s+)?struct\s+(\w+)\s*\{", src):
            name = m.group(1)
            brace = src.find("{", m.end() - 1)
            depth = 0
            end = None
            for i, ch in enumerate(src[brace:], brace):
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        end = i
                        break
            assert end is not None, name
            body = src[m.start() : end + 1]
            field_inits = re.findall(r"public\s+(?:readonly\s+)?[\w.<>,\[\]?]+\s+\w+\s*=\s*[^;]+;", body)
            if not field_inits:
                continue
            assert (
                f"{name}(" in body
            ), f"{path.name} struct {name} has field initializers but no constructor (CS8983): {field_inits}"


def test_winforms_dotnet_publish_for_pack(tmp_path: Path) -> None:
    """Pack CI runs `dotnet publish` first; keep this green on Linux too."""
    dotnet = shutil.which("dotnet")
    if not dotnet:
        home = Path.home() / ".dotnet" / "dotnet"
        dotnet = str(home) if home.is_file() else ""
    if not dotnet:
        pytest.skip("dotnet SDK not installed")
    env = os.environ.copy()
    root = str(Path(dotnet).resolve().parent)
    env.setdefault("DOTNET_ROOT", root)
    env["PATH"] = root + os.pathsep + env.get("PATH", "")
    env.setdefault("DOTNET_CLI_TELEMETRY_OPTOUT", "1")
    out = tmp_path / "pub"
    subprocess.check_call(
        [
            dotnet,
            "publish",
            "desktop_win/GerberOcr.Desktop.csproj",
            "-c",
            "Release",
            "-o",
            str(out),
            "/p:EnableWindowsTargeting=true",
            "--nologo",
            "-v",
            "q",
        ],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
    )
    assert (out / "GerberOcr.Desktop.exe").is_file()
