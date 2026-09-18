"""Publish the Windows zip to a rolling GitHub Release (not Actions artifacts).

Release assets do not count against Actions artifact storage quota.
The tag ``windows-portable`` is overwritten on every successful pack.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

API = "https://api.github.com"
UPLOADS = "https://uploads.github.com"
API_VERSION = "2022-11-28"
TAG = "windows-portable"
ASSET_NAME = "GerberOCR-windows.zip"
RELEASE_NAME = "Windows portable (latest)"
PUBLISHED_STAMP = ROOT / "pack" / "_cache" / "published-sha"


def published_stamp_path() -> Path:
    return PUBLISHED_STAMP


def read_published_stamp() -> str:
    try:
        return PUBLISHED_STAMP.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def write_published_stamp(sha: str) -> None:
    text = (sha or "").strip()
    if not text:
        return
    PUBLISHED_STAMP.parent.mkdir(parents=True, exist_ok=True)
    PUBLISHED_STAMP.write_text(text + "\n", encoding="utf-8")


def find_named_asset(assets: list[dict], name: str) -> dict | None:
    for asset in assets:
        if asset.get("name") == name:
            return asset
    return None


def release_body(*, sha: str, run_url: str) -> str:
    lines = [
        "Latest Windows portable zip. Overwritten on every successful pack.",
        "Does not use Actions artifact storage.",
        "",
        f"commit: {sha}",
    ]
    if run_url:
        lines.append(f"run: {run_url}")
    lines.extend(
        [
            "",
            "Unzip and double-click GerberOCR.bat. Keep the runtime folder intact.",
        ]
    )
    return "\n".join(lines) + "\n"


def _headers(token: str, extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + token,
        "X-GitHub-Api-Version": API_VERSION,
        "User-Agent": "gerber-ocr-publish-release",
    }
    if extra:
        headers.update(extra)
    return headers


def _request(
    method: str,
    url: str,
    token: str,
    *,
    data: bytes | None = None,
    extra_headers: dict[str, str] | None = None,
    timeout: int = 120,
) -> tuple[int, bytes]:
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers=_headers(token, extra_headers),
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def get_release_by_tag(repo: str, token: str, tag: str) -> dict | None:
    status, raw = _request("GET", f"{API}/repos/{repo}/releases/tags/{tag}", token)
    if status == 404:
        return None
    if status != 200:
        raise RuntimeError(f"get release {tag} HTTP {status}: {raw[:400]!r}")
    return json.loads(raw.decode("utf-8"))


def create_release(
    repo: str,
    token: str,
    *,
    tag: str,
    sha: str,
    name: str,
    body: str,
) -> dict:
    payload = json.dumps(
        {
            "tag_name": tag,
            "target_commitish": sha,
            "name": name,
            "body": body,
            "draft": False,
            "prerelease": True,
            "make_latest": "false",
        }
    ).encode("utf-8")
    status, raw = _request(
        "POST",
        f"{API}/repos/{repo}/releases",
        token,
        data=payload,
        extra_headers={"Content-Type": "application/json"},
    )
    if status not in (201, 200):
        raise RuntimeError(f"create release HTTP {status}: {raw[:400]!r}")
    return json.loads(raw.decode("utf-8"))


def update_release(
    repo: str,
    token: str,
    release_id: int,
    *,
    name: str,
    body: str,
    sha: str = "",
) -> None:
    payload_obj = {
        "name": name,
        "body": body,
        "prerelease": True,
        "make_latest": "false",
    }
    if sha:
        payload_obj["target_commitish"] = sha
    payload = json.dumps(payload_obj).encode("utf-8")
    status, raw = _request(
        "PATCH",
        f"{API}/repos/{repo}/releases/{release_id}",
        token,
        data=payload,
        extra_headers={"Content-Type": "application/json"},
    )
    if status != 200:
        raise RuntimeError(f"update release {release_id} HTTP {status}: {raw[:400]!r}")


def delete_asset(repo: str, token: str, asset_id: int) -> None:
    status, raw = _request(
        "DELETE", f"{API}/repos/{repo}/releases/assets/{asset_id}", token
    )
    if status not in (204, 200):
        raise RuntimeError(f"delete asset {asset_id} HTTP {status}: {raw[:400]!r}")


def upload_asset(
    repo: str,
    token: str,
    release_id: int,
    zip_path: Path,
    name: str,
    *,
    content_type: str | None = None,
    min_size: int | None = None,
) -> dict:
    blob = zip_path.read_bytes()
    if min_size is None:
        min_size = 1000 if name.lower().endswith(".zip") else 20
    if len(blob) < min_size:
        raise RuntimeError(f"asset too small: {zip_path} {len(blob)} bytes")
    if content_type is None:
        content_type = "application/zip" if name.lower().endswith(".zip") else "application/octet-stream"
    query = urllib.parse.urlencode({"name": name})
    url = f"{UPLOADS}/repos/{repo}/releases/{release_id}/assets?{query}"
    status, raw = _request(
        "POST",
        url,
        token,
        data=blob,
        extra_headers={
            "Accept": "application/vnd.github+json",
            "Content-Type": content_type,
            "Content-Length": str(len(blob)),
        },
        timeout=600,
    )
    if status not in (201, 200):
        raise RuntimeError(f"upload asset HTTP {status}: {raw[:400]!r}")
    return json.loads(raw.decode("utf-8"))


def publish(
    repo: str,
    token: str,
    zip_path: Path,
    *,
    sha: str,
    run_url: str,
    tag: str = TAG,
    name: str = RELEASE_NAME,
    asset_name: str = ASSET_NAME,
) -> str:
    body = release_body(sha=sha, run_url=run_url)
    release = get_release_by_tag(repo, token, tag)
    if release is None:
        release = create_release(
            repo, token, tag=tag, sha=sha, name=name, body=body
        )
        print(f"created release id={release.get('id')} tag={tag}")
    else:
        rid = int(release["id"])
        update_release(repo, token, rid, name=name, body=body, sha=sha)
        existing = find_named_asset(release.get("assets") or [], asset_name)
        if existing:
            print(f"delete asset {existing.get('id')} {existing.get('name')}")
            delete_asset(repo, token, int(existing["id"]))
        print(f"updated release id={rid} tag={tag}")
    rid = int(release["id"])
    uploaded = upload_asset(repo, token, rid, zip_path, asset_name)
    html = str(release.get("html_url") or "")
    print(
        f"uploaded {asset_name} size={uploaded.get('size')} "
        f"url={uploaded.get('browser_download_url') or html}"
    )
    print(f"release {html}")
    write_published_stamp(sha)
    return html


def repo_from_remote(url: str) -> str:
    """owner/repo from a GitHub remote URL (https, git@, or token-in-URL)."""
    text = (url or "").strip()
    if not text:
        return ""
    key = "github.com/"
    alt = "github.com:"
    if key in text:
        rest = text.split(key, 1)[1]
    elif alt in text:
        rest = text.split(alt, 1)[1]
    else:
        return ""
    rest = rest.strip().removesuffix(".git").strip("/")
    parts = [p for p in rest.split("/") if p]
    if len(parts) < 2:
        return ""
    return parts[0] + "/" + parts[1]


def _git(args: list[str]) -> str:
    return subprocess.check_output(args, cwd=str(ROOT), text=True).strip()


def _gh_auth_token() -> str:
    try:
        return subprocess.check_output(
            ["gh", "auth", "token"],
            cwd=str(ROOT),
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def in_github_actions() -> bool:
    return os.environ.get("GITHUB_ACTIONS", "").lower() in {"1", "true"}


def resolve_token() -> str:
    """Actions job token in CI; `gh auth token` locally (GH_TOKEN is often stale)."""
    if in_github_actions():
        return os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    tok = _gh_auth_token()
    if tok:
        return tok
    return os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""


def resolve_repo() -> str:
    env = (os.environ.get("GITHUB_REPOSITORY") or "").strip()
    if env:
        return env
    try:
        return repo_from_remote(_git(["git", "remote", "get-url", "origin"]))
    except (OSError, subprocess.CalledProcessError):
        return ""


def resolve_sha() -> str:
    env = (os.environ.get("GITHUB_SHA") or "").strip()
    if env:
        return env
    try:
        return _git(["git", "rev-parse", "HEAD"])
    except (OSError, subprocess.CalledProcessError):
        return ""


def resolve_run_url(repo: str) -> str:
    server = (os.environ.get("GITHUB_SERVER_URL") or "https://github.com").rstrip("/")
    run_id = os.environ.get("GITHUB_RUN_ID") or ""
    if repo and run_id:
        return f"{server}/{repo}/actions/runs/{run_id}"
    return ""


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    zip_arg = ""
    for item in argv:
        if not item.startswith("-"):
            zip_arg = item
            break
    zip_path = Path(zip_arg or "dist/GerberOCR-windows.zip")
    token = resolve_token()
    repo = resolve_repo()
    sha = resolve_sha()
    run_url = resolve_run_url(repo)
    if not token or not repo:
        print("need GitHub token (gh auth login) and origin remote", file=sys.stderr)
        return 2
    if not zip_path.is_file():
        print(f"missing zip: {zip_path}", file=sys.stderr)
        return 2
    if not sha:
        print("need git HEAD or GITHUB_SHA", file=sys.stderr)
        return 2
    publish(repo, token, zip_path, sha=sha, run_url=run_url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
