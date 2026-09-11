"""Build a portable Windows folder with embedded CPython, Tcl/Tk, and wheels.

Run from the repository root (Linux or Windows):

    python pack/build_windows_portable.py

Output:

    dist/GerberOCR-windows/          copy this folder to a Windows PC
    dist/GerberOCR-windows.zip       same content, zipped
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "pack" / "_cache"
DIST_NAME = "GerberOCR-windows"
PYTHON_VERSION = "3.12.10"
PY_TAG = "cp312"
EMBED_URL = (
    f"https://www.python.org/ftp/python/{PYTHON_VERSION}/"
    f"python-{PYTHON_VERSION}-embed-amd64.zip"
)
TKINTER_EMBED_URL = (
    "https://files.pythonhosted.org/packages/"
    "3b/21/d2b18c7be4dc27ba2ddf92c0af1e37ced502a8754c04cf2eabf02c7a5d67/"
    "tkinter_embed-3.12.0.tar.gz"
)
REQ_FILE = ROOT / "pack" / "windows-requirements.txt"
README_NAME = "\u4f7f\u7528\u8bf4\u660e.txt"

RUNTIME_MARKERS = (
    "runtime/python.exe",
    "runtime/pythonw.exe",
    "runtime/python312.dll",
    "runtime/python312._pth",
    "runtime/_tkinter.pyd",
    "runtime/vcruntime140.dll",
    "runtime/tcl86t.dll",
    "runtime/tk86t.dll",
    "runtime/tcl/tcl8.6/init.tcl",
    "runtime/tkinter/__init__.py",
    "runtime/Lib/site-packages",
    "gerber_ocr/desktop.py",
    "gerber_ocr/fonts/DejaVuSans-Bold.ttf",
    "GerberOCR.bat",
    "GerberOCR-console.bat",
    "GerberOCR-smoke.cmd",
    "smoke.py",
    "GerberOcr.Desktop.exe",
    README_NAME,
)

WHEEL_MARKERS = (
    "numpy",
    "cv2",
    "scipy",
    "PIL",
    "openpyxl",
    "xlrd",
    "reportlab",
    "rapidocr_onnxruntime",
    "onnxruntime",
)


def _download(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and dest.stat().st_size > 1000:
        return dest
    tmp = dest.with_suffix(dest.suffix + ".part")
    subprocess.check_call(
        ["curl", "-fL", "--retry", "3", "-o", str(tmp), url],
        cwd=str(ROOT),
    )
    tmp.replace(dest)
    return dest


def write_pth(runtime: Path) -> None:
    # Embeddable CPython ignores PYTHONPATH when a ._pth file exists.
    # `..` is the portable folder (parent of runtime/) so `-m gerber_ocr` works.
    (runtime / "python312._pth").write_text(
        "python312.zip\n"
        ".\n"
        "..\n"
        "Lib\\site-packages\n"
        "import site\n",
        encoding="utf-8",
    )


def _launcher_env(*, pythonpath: bool) -> str:
    path_line = (
        "set \"PYTHONPATH=%~dp0;%~dp0runtime;%~dp0runtime\\Lib\\site-packages\"\r\n"
        if pythonpath
        else "set \"PYTHONPATH=\"\r\n"
    )
    return (
        "@echo off\r\n"
        "setlocal EnableExtensions\r\n"
        "cd /d \"%~dp0\"\r\n"
        "set \"PYTHONHOME=%~dp0runtime\"\r\n"
        "set \"PYTHONUTF8=1\"\r\n"
        "set \"PYTHONIOENCODING=utf-8\"\r\n"
        + path_line
        + "set \"TCL_LIBRARY=%~dp0runtime\\tcl\\tcl8.6\"\r\n"
        "set \"TK_LIBRARY=%~dp0runtime\\tcl\\tk8.6\"\r\n"
    )


def write_launchers(folder: Path) -> None:
    bat = (
        _launcher_env(pythonpath=True)
        + "if exist \"%~dp0GerberOcr.Desktop.exe\" (\r\n"
        "  \"%~dp0GerberOcr.Desktop.exe\" --python \"%~dp0runtime\\python.exe\" --samples \"%~dp0.\" --root \"%~dp0.\"\r\n"
        ") else (\r\n"
        "  \"%~dp0runtime\\pythonw.exe\" -m gerber_ocr serve --samples \"%~dp0.\"\r\n"
        ")\r\n"
        "if errorlevel 1 (\r\n"
        "  echo Launch failed, retrying with a console window...\r\n"
        "  \"%~dp0runtime\\python.exe\" -m gerber_ocr serve --samples \"%~dp0.\"\r\n"
        "  pause\r\n"
        ")\r\n"
    )
    console = (
        _launcher_env(pythonpath=True)
        + "if exist \"%~dp0GerberOcr.Desktop.exe\" (\r\n"
        "  \"%~dp0GerberOcr.Desktop.exe\" --python \"%~dp0runtime\\python.exe\" --samples \"%~dp0.\" --root \"%~dp0.\"\r\n"
        ") else (\r\n"
        "  \"%~dp0runtime\\python.exe\" -m gerber_ocr serve --samples \"%~dp0.\"\r\n"
        ")\r\n"
        "if errorlevel 1 pause\r\n"
    )
    (folder / "GerberOCR.bat").write_bytes(bat.encode("ascii"))
    (folder / "GerberOCR-console.bat").write_bytes(console.encode("ascii"))
    smoke_cmd = (
        _launcher_env(pythonpath=False)
        + "\"%~dp0runtime\\python.exe\" \"%~dp0smoke.py\"\r\n"
        "if errorlevel 1 (\r\n"
        "  echo smoke failed\r\n"
        "  exit /b 1\r\n"
        ")\r\n"
    )
    (folder / "GerberOCR-smoke.cmd").write_bytes(smoke_cmd.encode("ascii"))
    (folder / "smoke.py").write_text(
        "from __future__ import annotations\n"
        "\n"
        "import os\n"
        "import pathlib\n"
        "import subprocess\n"
        "import sys\n"
        "\n"
        "ROOT = pathlib.Path(__file__).resolve().parent\n"
        "\n"
        "\n"
        "def main() -> int:\n"
        "    os.environ['PYTHONUTF8'] = '1'\n"
        "    os.environ['PYTHONIOENCODING'] = 'utf-8'\n"
        "    exe = pathlib.Path(sys.executable).resolve()\n"
        "    if exe.parent.name.lower() != 'runtime':\n"
        "        print('not bundled python', exe, file=sys.stderr)\n"
        "        return 1\n"
        "    paths = [pathlib.Path(p).resolve() for p in sys.path if p]\n"
        "    if ROOT not in paths:\n"
        "        print('app root not on sys.path', ROOT, sys.path, file=sys.stderr)\n"
        "        return 1\n"
        "    import tkinter\n"
        "    import numpy\n"
        "    import cv2\n"
        "    import scipy\n"
        "    import PIL\n"
        "    import openpyxl\n"
        "    import xlrd\n"
        "    import reportlab\n"
        "    import rapidocr_onnxruntime\n"
        "    import gerber_ocr\n"
        "\n"
        "    print('imports-ok', gerber_ocr.__version__)\n"
        "    exe_ui = ROOT / 'GerberOcr.Desktop.exe'\n"
        "    if not exe_ui.is_file():\n"
        "        print('missing winforms exe', exe_ui, file=sys.stderr)\n"
        "        return 1\n"
        "    print('winforms-ok', exe_ui)\n"
        "    print('executable', exe)\n"
        "    from rapidocr_onnxruntime import RapidOCR\n"
        "\n"
        "    RapidOCR()\n"
        "    print('ocr-engine-ok')\n"
        "    sample = ROOT / 'DS2L02196A'\n"
        "    if not sample.is_dir():\n"
        "        print('no-sample-skip-cli')\n"
        "        print('smoke-ok')\n"
        "        return 0\n"
        "    out = ROOT / 'out-smoke'\n"
        "    subprocess.check_call(\n"
        "        [str(exe), '-m', 'gerber_ocr', 'run', str(sample), '--no-ocr', '-o', str(out)],\n"
        "        cwd=str(ROOT),\n"
        "    )\n"
        "    csv_path = out / 'DS2L02196A.csv'\n"
        "    xlsx_path = out / 'DS2L02196A.xlsx'\n"
        "    if not csv_path.is_file() or not xlsx_path.is_file():\n"
        "        print('missing export', csv_path, xlsx_path, file=sys.stderr)\n"
        "        return 1\n"
        "    print('cli-ok', csv_path)\n"
        "    print('smoke-ok')\n"
        "    return 0\n"
        "\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    raise SystemExit(main())\n",
        encoding="utf-8",
    )
    readme = (
        "Gerber \u4f4d\u53f7\u8bc6\u522b \u2014 Windows \u4fbf\u643a\u7248\r\n"
        "================================\r\n"
        "\r\n"
        "\u672c\u6587\u4ef6\u5939\u5df2\u5185\u7f6e 64 \u4f4d Python 3.12\u3001Tcl/Tk\u3001OCR \u6a21\u578b\u4e0e\u5168\u90e8 Python \u5e93\u3002\r\n"
        "\u4e0d\u9700\u8981\u5b89\u88c5 Python\u3001pip\u3001Tesseract \u6216\u5176\u5b83\u8f6f\u4ef6\u3002\r\n\u56fe\u7eb8\u7a97\u53e3\u4e3a WinForms\uff08\u4e0e\u53c2\u8003 GerView \u540c\u6808\uff09\uff0c\u51c6\u5fc3\u4e3a GDI XOR \u7ec6\u7ebf\u3002\r\n"
        "\r\n"
        "\u7cfb\u7edf\u8981\u6c42\uff1aWindows 10/11 64 \u4f4d\u3002\u628a\u6574\u4e2a\u6587\u4ef6\u5939\u62f7\u5230\u4efb\u610f\u76d8\u5373\u53ef\uff0c\u4e0d\u8981\u62c6\u6563 runtime\u3002\r\n"
        "\r\n"
        "\u542f\u52a8\uff1a\u53cc\u51fb GerberOCR.bat\r\n"
        "\u82e5\u7a97\u53e3\u4e00\u95ea\u800c\u8fc7\uff0c\u6539\u53cc\u51fb GerberOCR-console.bat \u67e5\u770b\u62a5\u9519\u3002\r\n"
        "\u81ea\u68c0\uff1a\u53cc\u51fb GerberOCR-smoke.cmd\uff08\u7528\u6587\u4ef6\u5939\u5185\u7f6e python.exe\uff0c\u4e0d\u8bfb\u7cfb\u7edf Python\uff09\u3002\r\n"
        "\r\n"
        "\u6f14\u793a\uff1a\r\n"
        "  1. \u542f\u52a8\u540e\u82e5\u6587\u4ef6\u5939\u5185\u6709 DS2L02196A \u4f1a\u81ea\u52a8\u52a0\u8f7d\uff08\u9ed1\u8272\u753b\u5e03\u3001\u54c1\u7ea2\u710a\u76d8\u3001\u767d\u4e1d\u5370\uff09\uff1b\u5426\u5219\u70b9\u300c\u6253\u5f00\u300d\u9009 Gerber\u3002\r\n"
        "  2. \u79fb\u52a8\u9f20\u6807\u67e5\u770b\u5341\u5b57\u5149\u6807\u4e0e\u5de6\u4e0a\u89d2\u5750\u6807\u3002\r\n"
        "  3. \u70b9\u300c\u6293\u5750\u6807\u300d\uff0c\u518d\u70b9\u300c\u8bc6\u522b\u300d\uff08\u7ea6 1\u20133 \u5206\u949f\uff09\u3002\r\n"
        "  4. \u5728\u300c\u4f4d\u53f7OCR\u5b9e\u65f6\u6821\u6b63\u300d\u91cc\u7528 F1/F2 \u5207\u6362\uff0c\u6539\u4f4d\u53f7\u540e\u56de\u8f66\u3002\r\n"
        "  5. \u70b9\u300c\u5bfc\u51fa\u300d\uff0c\u9762\u522b\u9009 T\uff0c\u9009\u4e00\u4e2a\u6587\u4ef6\u5939\uff0c\u5f97\u5230 CSV / Excel / \u4f4d\u53f7\u56fe PDF\u3002\r\n"
        "\r\n"
        "\u6362\u677f\uff1a\u70b9\u300c\u6253\u5f00\u300d\u6216\u300c\u6587\u4ef6 \u2192 \u793a\u4f8b\u5de5\u7a0b \u2192 111\u300d\u3002\r\n"
        "\u547d\u4ee4\u884c\uff08\u5728\u672c\u6587\u4ef6\u5939\u6253\u5f00 cmd\uff09\uff1a\r\n"
        "  runtime\\python.exe -m gerber_ocr run DS2L02196A -o out\r\n"
    )
    (folder / README_NAME).write_bytes(b"\xef\xbb\xbf" + readme.encode("utf-8"))


def extract_embed(zip_path: Path, runtime: Path) -> None:
    if runtime.exists():
        shutil.rmtree(runtime)
    runtime.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(runtime)
    write_pth(runtime)


def extract_tkinter(tarball: Path, runtime: Path) -> None:
    import tarfile
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(tarball, "r:gz") as tf:
            tf.extractall(tmp)
        data_zip = next(Path(tmp).rglob("data.zip"))
        with zipfile.ZipFile(data_zip) as zf:
            for member in zf.namelist():
                if not member.startswith(f"{PY_TAG}/"):
                    continue
                rel = member[len(f"{PY_TAG}/") :]
                if not rel:
                    continue
                dest = runtime / rel
                if member.endswith("/"):
                    dest.mkdir(parents=True, exist_ok=True)
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member) as src, dest.open("wb") as out:
                    shutil.copyfileobj(src, out)


def download_wheels(wheel_dir: Path) -> list[Path]:
    wheel_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "download",
        "-r",
        str(REQ_FILE),
        "-d",
        str(wheel_dir),
        "--platform",
        "win_amd64",
        "--python-version",
        "312",
        "--implementation",
        "cp",
        "--abi",
        "cp312",
        "--only-binary=:all:",
    ]
    subprocess.check_call(cmd, cwd=str(ROOT))
    return sorted(wheel_dir.glob("*.whl"))


def unpack_wheels(wheels: list[Path], site: Path) -> None:
    if site.exists():
        shutil.rmtree(site)
    site.mkdir(parents=True)
    for whl in wheels:
        with zipfile.ZipFile(whl) as zf:
            zf.extractall(site)


def copy_winforms(folder: Path) -> None:
    """Ship the GerView-stack WinForms viewer next to the portable Python runtime."""
    csproj = ROOT / "desktop_win" / "GerberOcr.Desktop.csproj"
    pub = ROOT / "desktop_win" / "publish"
    exe = pub / "GerberOcr.Desktop.exe"

    def _winforms_sources_newer(built: Path) -> bool:
        latest = 0.0
        for p in (ROOT / "desktop_win").glob("*.cs"):
            latest = max(latest, p.stat().st_mtime)
        csproj_t = csproj.stat().st_mtime if csproj.is_file() else 0
        return max(latest, csproj_t) > built.stat().st_mtime

    if not exe.is_file() or _winforms_sources_newer(exe):
        subprocess.check_call(
            [
                "dotnet",
                "publish",
                str(csproj),
                "-c",
                "Release",
                "-o",
                str(pub),
                "/p:EnableWindowsTargeting=true",
            ],
            cwd=str(ROOT),
        )
    if not exe.is_file():
        raise SystemExit("WinForms viewer missing: " + str(exe))
    shutil.copy2(exe, folder / "GerberOcr.Desktop.exe")
    cfg = pub / "GerberOcr.Desktop.exe.config"
    if cfg.is_file():
        shutil.copy2(cfg, folder / "GerberOcr.Desktop.exe.config")


def copy_app(folder: Path) -> None:
    dest = folder / "gerber_ocr"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(
        ROOT / "gerber_ocr",
        dest,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "static"),
    )
    for sample in ("DS2L02196A", "111"):
        src = ROOT / sample
        if not src.is_dir():
            continue
        target = folder / sample
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(src, target)


def verify_tree(folder: Path) -> list[str]:
    missing = []
    for rel in RUNTIME_MARKERS:
        if not (folder / rel).exists():
            missing.append(rel)
    pth = folder / "runtime" / "python312._pth"
    if pth.is_file():
        lines = [ln.strip() for ln in pth.read_text(encoding="utf-8").splitlines()]
        if ".." not in lines:
            missing.append("python312._pth missing '..' (app root on sys.path)")
        if "import site" not in lines:
            missing.append("python312._pth missing 'import site'")
    site = folder / "runtime" / "Lib" / "site-packages"
    for name in WHEEL_MARKERS:
        hits = list(site.glob(name)) + list(site.glob(f"{name}*"))
        if not hits:
            missing.append(f"site-packages/{name}")
    models = (
        list((site / "rapidocr_onnxruntime").glob("models/*.onnx"))
        if (site / "rapidocr_onnxruntime").exists()
        else []
    )
    if len(models) < 2:
        missing.append("rapidocr_onnxruntime/models/*.onnx")
    return missing


def zip_folder(folder: Path, zip_path: Path) -> Path:
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in folder.rglob("*"):
            if path.is_file():
                zf.write(path, path.relative_to(folder.parent).as_posix())
    return zip_path


def build(out_dir: Path | None = None) -> Path:
    out_dir = Path(out_dir) if out_dir else ROOT / "dist" / DIST_NAME
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    runtime = out_dir / "runtime"

    embed_zip = _download(EMBED_URL, CACHE / Path(EMBED_URL).name)
    tk_tar = _download(TKINTER_EMBED_URL, CACHE / "tkinter_embed-3.12.0.tar.gz")
    extract_embed(embed_zip, runtime)
    extract_tkinter(tk_tar, runtime)

    wheels = download_wheels(CACHE / "wheels")
    unpack_wheels(wheels, runtime / "Lib" / "site-packages")
    copy_app(out_dir)
    copy_winforms(out_dir)
    write_launchers(out_dir)

    missing = verify_tree(out_dir)
    if missing:
        raise SystemExit("portable tree incomplete:\n  " + "\n  ".join(missing))

    manifest = [
        p.relative_to(out_dir).as_posix()
        for p in sorted(out_dir.rglob("*"))
        if p.is_file()
    ]
    (out_dir / "MANIFEST.txt").write_text("\n".join(manifest) + "\n", encoding="utf-8")
    zip_path = out_dir.with_suffix(".zip")
    zip_folder(out_dir, zip_path)
    print(f"folder: {out_dir}")
    print(f"zip:    {zip_path} ({zip_path.stat().st_size} bytes)")
    print(f"files:  {len(manifest)}")
    return out_dir


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Build Windows portable Gerber OCR folder")
    p.add_argument("-o", "--out", default="", help="output folder")
    args = p.parse_args(argv)
    build(Path(args.out) if args.out else None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
