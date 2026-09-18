"""Build the Windows portable zip and overwrite the rolling GitHub Release.

From the repository root (Linux cloud agent or a Windows box):

    python pack/publish_rolling.py

After a merge, pack the merged main (not the feature branch):

    python pack/publish_rolling.py --ref origin/main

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
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "pack" / "_cache"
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


def _git(args: list[str], *, check: bool = True) -> str:
    kw: dict = {"cwd": str(ROOT), "text": True}
    if check:
        return subprocess.check_output(["git", *args], **kw).strip()
    proc = subprocess.run(["git", *args], capture_output=True, **kw)
    if proc.returncode != 0:
        return ""
    return (proc.stdout or "").strip()


def _same_sha(a: str, b: str) -> bool:
    a = (a or "").strip()
    b = (b or "").strip()
    if not a or not b:
        return False
    return a == b or a.startswith(b) or b.startswith(a)


def resolve_ref(ref: str) -> str:
    text = (ref or "").strip()
    if not text:
        return _git(["rev-parse", "HEAD"])
    if text in {"main", "origin/main", "refs/heads/main"}:
        _git(["fetch", "origin", "main"], check=False)
        sha = _git(["rev-parse", "origin/main"], check=False)
        if sha:
            return sha
        raise SystemExit("could not resolve origin/main")
    return _git(["rev-parse", text])


def _share_cache(worktree: Path) -> None:
    dest = worktree / "pack" / "_cache"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest == CACHE:
        return
    if dest.is_symlink() or dest.is_file():
        dest.unlink()
    elif dest.is_dir():
        shutil.rmtree(dest)
    dest.symlink_to(CACHE)


def prepare_tree(sha: str) -> Path:
    """Return a checkout of ``sha`` (this repo or a throwaway worktree)."""
    head = _git(["rev-parse", "HEAD"], check=False)
    if _same_sha(head, sha):
        return ROOT
    worktree = CACHE / "ref-tree"
    subprocess.run(
        ["git", "worktree", "remove", "--force", str(worktree)],
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if worktree.exists():
        shutil.rmtree(worktree)
    worktree.parent.mkdir(parents=True, exist_ok=True)
    subprocess.check_call(
        ["git", "worktree", "add", "--detach", str(worktree), sha],
        cwd=str(ROOT),
    )
    _share_cache(worktree)
    return worktree


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Build and publish the rolling Windows zip")
    p.add_argument(
        "--skip-build",
        action="store_true",
        help="publish dist/GerberOCR-windows.zip without rebuilding",
    )
    p.add_argument(
        "--ref",
        default="",
        help="git ref to pack (use origin/main after a merge)",
    )
    args = p.parse_args(argv)
    sha = ""
    if args.ref:
        sha = resolve_ref(args.ref)
        os.environ["GITHUB_SHA"] = sha
        tree = prepare_tree(sha)
        if tree != ROOT:
            if args.skip_build:
                print("--skip-build needs HEAD to already be --ref", file=sys.stderr)
                return 2
            cmd = [sys.executable, str(tree / "pack" / "publish_rolling.py")]
            env = os.environ.copy()
            env["GITHUB_SHA"] = sha
            return int(subprocess.call(cmd, cwd=str(tree), env=env))
    os.chdir(ROOT)
    if not args.skip_build:
        ensure_dotnet()
        from pack.build_windows_portable import build

        build()
    zip_path = ZIP_PATH
    if not zip_path.is_file():
        print(f"missing zip: {zip_path}", file=sys.stderr)
        return 2
    from pack.publish_github_release import main as publish_main

    return publish_main([str(zip_path)])


if __name__ == "__main__":
    raise SystemExit(main())
