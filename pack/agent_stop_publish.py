"""Cursor ``stop`` hook: cloud agents publish the rolling Windows zip.

GitHub Actions ``windows-portable`` is limited to ``main`` and currently fails
when the Windows runner quota is exhausted. Cloud agents already have
``python pack/publish_rolling.py``; this hook asks them to run it when a turn
ends with unpublished desktop/pack changes.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CACHE = ROOT / "pack" / "_cache"
ASKED_STAMP = CACHE / "publish-asked-sha"
COMMIT_RE = re.compile(r"^commit:\s*([0-9a-f]{7,40})\s*$", re.M | re.I)

PRODUCT_PREFIXES = ("gerber_ocr/", "desktop_win/")
PRODUCT_FILES = {
    "pack/build_windows_portable.py",
    "pack/publish_rolling.py",
    "pack/publish_github_release.py",
    "pack/windows-requirements.txt",
    ".github/workflows/windows-portable.yml",
}

FOLLOWUP = (
    "云端收尾自动打包：在仓库根目录运行 python pack/publish_rolling.py，"
    "把 dist/GerberOCR-windows.zip 覆盖到 GitHub Release 标签 windows-portable。"
    "不要改功能。若 gerber_ocr/desktop_win/pack 还有未提交改动，先 commit 并 push 再打包。"
    "不要走 GitHub Actions windows-portable。成功后只汇报 Release 链接。"
)


def is_product_path(rel: str) -> bool:
    text = (rel or "").replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    text = text.lstrip("/")
    if text in PRODUCT_FILES:
        return True
    return any(text == p.rstrip("/") or text.startswith(p) for p in PRODUCT_PREFIXES)


def is_cloud_agent(env: dict[str, str] | os._Environ[str] | None = None) -> bool:
    env = os.environ if env is None else env
    cid = str(env.get("CURSOR_CONVERSATION_ID") or "").strip()
    if cid.startswith("bc-"):
        return True
    agent = str(env.get("CURSOR_AGENT") or "").strip()
    return agent in {"1", "true", "TRUE"} and Path("/workspace").is_dir()


def parse_release_commit(body: str) -> str:
    m = COMMIT_RE.search(body or "")
    return (m.group(1) if m else "").strip()


def _same_sha(a: str, b: str) -> bool:
    a = (a or "").strip()
    b = (b or "").strip()
    if not a or not b:
        return False
    return a == b or a.startswith(b) or b.startswith(a)


def asked_for_head(asked: str, head: str, conversation_id: str) -> bool:
    text = (asked or "").strip()
    if not text:
        return False
    parts = text.split()
    if len(parts) >= 2:
        conv, sha = parts[0], parts[-1]
        if conversation_id and conv != conversation_id:
            return False
        return _same_sha(sha, head)
    return _same_sha(text, head)


def decide(
    *,
    status: str,
    loop_count: int,
    cloud: bool,
    head: str,
    published_sha: str,
    asked_sha: str,
    product_changed: bool,
    unmerged: bool,
    conversation_id: str = "",
) -> dict:
    """Return the stop-hook JSON object (possibly with followup_message)."""
    if not cloud:
        return {}
    if status != "completed":
        return {}
    if unmerged:
        return {}
    if loop_count >= 10:
        return {}
    head = (head or "").strip()
    if not head:
        return {}
    if _same_sha(head, published_sha):
        return {}
    if asked_for_head(asked_sha, head, conversation_id) and loop_count >= 2:
        return {}
    if not product_changed:
        return {}
    return {"followup_message": FOLLOWUP}


def _git(args: list[str]) -> str:
    return subprocess.check_output(
        ["git", *args],
        cwd=str(ROOT),
        text=True,
        stderr=subprocess.DEVNULL,
    ).strip()


def git_head() -> str:
    try:
        return _git(["rev-parse", "HEAD"])
    except (OSError, subprocess.CalledProcessError):
        return ""


def git_unmerged() -> bool:
    try:
        return bool(_git(["diff", "--name-only", "--diff-filter=U"]))
    except (OSError, subprocess.CalledProcessError):
        return False


def git_changed_names(*rev: str) -> list[str]:
    args = ["diff", "--name-only", *rev]
    try:
        out = _git(args)
    except (OSError, subprocess.CalledProcessError):
        return []
    return [ln.strip() for ln in out.splitlines() if ln.strip()]


def git_dirty_names() -> list[str]:
    try:
        out = _git(["status", "--porcelain"])
    except (OSError, subprocess.CalledProcessError):
        return []
    names = []
    for ln in out.splitlines():
        if len(ln) < 4:
            continue
        path = ln[3:].strip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        names.append(path)
    return names


def product_changed(head: str, published_sha: str) -> bool:
    names: list[str] = []
    names.extend(git_dirty_names())
    if published_sha:
        names.extend(git_changed_names(published_sha, head))
    else:
        for base in ("origin/main", "main"):
            names.extend(git_changed_names(base, head))
            if names:
                break
    return any(is_product_path(n) for n in names)


def read_stamp(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def write_stamp(path: Path, sha: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(sha.strip() + "\n", encoding="utf-8")


def read_published_sha() -> str:
    from pack.publish_github_release import read_published_stamp

    stamped = read_published_stamp()
    if stamped:
        return stamped
    try:
        body = subprocess.check_output(
            ["gh", "release", "view", "windows-portable", "--json", "body", "--jq", ".body"],
            cwd=str(ROOT),
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=12,
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return ""
    return parse_release_commit(body)


def hook_output(payload: dict) -> dict:
    status = str(payload.get("status") or "")
    try:
        loop_count = int(payload.get("loop_count") or 0)
    except (TypeError, ValueError):
        loop_count = 0
    head = git_head()
    published = read_published_sha()
    asked = read_stamp(ASKED_STAMP)
    conv = str(os.environ.get("CURSOR_CONVERSATION_ID") or "").strip()
    out = decide(
        status=status,
        loop_count=loop_count,
        cloud=is_cloud_agent(),
        head=head,
        published_sha=published,
        asked_sha=asked,
        product_changed=product_changed(head, published),
        unmerged=git_unmerged(),
        conversation_id=conv,
    )
    if out.get("followup_message") and head:
        write_stamp(ASKED_STAMP, f"{conv} {head}".strip())
    return out


def main(argv: list[str] | None = None) -> int:
    del argv
    raw = sys.stdin.read() if not sys.stdin.isatty() else ""
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    json.dump(hook_output(payload), sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
