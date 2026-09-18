"""Publish the rolling Windows zip after main moves, not at task end.

GitHub Actions ``windows-portable`` runs ``python pack/publish_rolling.py``
on every product push to ``main`` (Linux cross-build). Private-repo spending
limits often kill that job before a runner starts. Cloud agents then pack
``origin/main`` via this hook: ``sessionStart`` injects context, ``stop``
queues a follow-up so the zip matches the merged commit.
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
    "main 已有未发布的产品提交。立刻在仓库根目录运行 "
    "python pack/publish_rolling.py --ref origin/main ，"
    "把合进 main 的 dist/GerberOCR-windows.zip 覆盖到 GitHub Release 标签 windows-portable。"
    "不要改功能，不要等任务再结束一次。"
    "不要走 GitHub Actions windows-portable（额度经常起不来）。成功后只汇报 Release 链接。"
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


def hook_event_name(payload: dict) -> str:
    return str(payload.get("hook_event_name") or payload.get("event") or "").strip()


def decide(
    *,
    status: str,
    loop_count: int,
    cloud: bool,
    main_sha: str,
    published_sha: str,
    asked_sha: str,
    product_changed: bool,
    unmerged: bool,
    conversation_id: str = "",
    event: str = "",
) -> dict:
    """Return hook JSON (followup_message or additional_context)."""
    if not cloud:
        return {}
    if status in {"aborted", "error"}:
        return {}
    if unmerged:
        return {}
    if loop_count >= 10:
        return {}
    main_sha = (main_sha or "").strip()
    if not main_sha:
        return {}
    if _same_sha(main_sha, published_sha):
        return {}
    if asked_for_head(asked_sha, main_sha, conversation_id) and loop_count >= 2:
        return {}
    if not product_changed:
        return {}
    key = "additional_context" if event == "sessionStart" else "followup_message"
    return {key: FOLLOWUP}


def _git(args: list[str]) -> str:
    return subprocess.check_output(
        ["git", *args],
        cwd=str(ROOT),
        text=True,
        stderr=subprocess.DEVNULL,
    ).strip()


def git_unmerged() -> bool:
    try:
        return bool(_git(["diff", "--name-only", "--diff-filter=U"]))
    except (OSError, subprocess.CalledProcessError):
        return False


def git_changed_names(*rev: str) -> list[str] | None:
    args = ["diff", "--name-only", *rev]
    try:
        out = _git(args)
    except (OSError, subprocess.CalledProcessError):
        return None
    return [ln.strip() for ln in out.splitlines() if ln.strip()]


def git_origin_main() -> str:
    try:
        _git(["fetch", "origin", "main"])
    except (OSError, subprocess.CalledProcessError):
        pass
    try:
        return _git(["rev-parse", "origin/main"])
    except (OSError, subprocess.CalledProcessError):
        return ""


def product_changed(main_sha: str, published_sha: str) -> bool:
    main_sha = (main_sha or "").strip()
    published_sha = (published_sha or "").strip()
    if not main_sha:
        return False
    if not published_sha:
        return True
    if _same_sha(main_sha, published_sha):
        return False
    names = git_changed_names(published_sha, main_sha)
    if names is None:
        return True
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
    event = hook_event_name(payload)
    main_sha = git_origin_main()
    published = read_published_sha()
    asked = read_stamp(ASKED_STAMP)
    conv = str(os.environ.get("CURSOR_CONVERSATION_ID") or "").strip()
    out = decide(
        status=status,
        loop_count=loop_count,
        cloud=is_cloud_agent(),
        main_sha=main_sha,
        published_sha=published,
        asked_sha=asked,
        product_changed=product_changed(main_sha, published),
        unmerged=git_unmerged(),
        conversation_id=conv,
        event=event,
    )
    if (out.get("followup_message") or out.get("additional_context")) and main_sha:
        write_stamp(ASKED_STAMP, f"{conv} {main_sha}".strip())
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
