"""Build the Windows portable zip and overwrite the rolling GitHub Release.

One command from the repository root (Linux cloud agent or a Windows box):

    python pack/publish_rolling.py

Does not use Actions runners. Overwrites tag ``windows-portable`` /
``GerberOCR-windows.zip``. Rebuild only:

    python pack/build_windows_portable.py

Publish an already-built zip:

    python pack/publish_rolling.py --skip-build
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ZIP_PATH = ROOT / "dist" / "GerberOCR-windows.zip"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def ensure_dotnet() -> None:
    if shutil.which("dotnet"):
        return
    home = Path.home() / ".dotnet" / "dotnet"
    if home.is_file():
        root = str(home.parent)
        os.environ["DOTNET_ROOT"] = root
        os.environ["PATH"] = root + os.pathsep + os.environ.get("PATH", "")
        os.environ.setdefault("DOTNET_CLI_TELEMETRY_OPTOUT", "1")
        if shutil.which("dotnet"):
            return
    raise SystemExit("dotnet SDK not found (install .NET 8 or put it on PATH)")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Build and publish the rolling Windows zip")
    p.add_argument(
        "--skip-build",
        action="store_true",
        help="publish dist/GerberOCR-windows.zip without rebuilding",
    )
    args = p.parse_args(argv)
    os.chdir(ROOT)
    if not args.skip_build:
        ensure_dotnet()
        from pack.build_windows_portable import build

        build()
    if not ZIP_PATH.is_file():
        print(f"missing zip: {ZIP_PATH}", file=sys.stderr)
        return 2
    from pack.publish_github_release import main as publish_main

    return publish_main([str(ZIP_PATH)])


if __name__ == "__main__":
    raise SystemExit(main())
