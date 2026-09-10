"""Reclaim Actions storage: delete other artifacts and completed workflow runs."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"
API_VERSION = "2022-11-28"


def should_delete(art: dict, *, protect_run_id: str | None) -> bool:
    run = art.get("workflow_run") or {}
    if protect_run_id and str(run.get("id") or "") == str(protect_run_id):
        return False
    return True


def artifacts_to_delete(
    artifacts: list[dict],
    *,
    protect_run_id: str | None = None,
) -> list[dict]:
    return [art for art in artifacts if should_delete(art, protect_run_id=protect_run_id)]


def should_delete_run(run: dict, *, protect_run_id: str | None) -> bool:
    if str(run.get("id") or "") == str(protect_run_id or ""):
        return False
    return (run.get("status") or "") == "completed"


def runs_to_delete(
    runs: list[dict],
    *,
    protect_run_id: str | None = None,
) -> list[dict]:
    return [run for run in runs if should_delete_run(run, protect_run_id=protect_run_id)]


def _request(method: str, url: str, token: str) -> tuple[int, bytes]:
    req = urllib.request.Request(
        url,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + token,
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": "gerber-ocr-purge-artifacts",
        },
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def list_artifacts(repo: str, token: str) -> list[dict]:
    out: list[dict] = []
    page = 1
    while True:
        url = f"{API}/repos/{repo}/actions/artifacts?per_page=100&page={page}"
        status, raw = _request("GET", url, token)
        if status != 200:
            raise RuntimeError(f"list artifacts HTTP {status}: {raw[:400]!r}")
        payload = json.loads(raw.decode("utf-8"))
        batch = payload.get("artifacts") or []
        out.extend(batch)
        if len(batch) < 100 or len(out) >= int(payload.get("total_count") or 0):
            break
        page += 1
    return out


def delete_artifact(repo: str, token: str, artifact_id: int) -> None:
    url = f"{API}/repos/{repo}/actions/artifacts/{artifact_id}"
    status, raw = _request("DELETE", url, token)
    if status not in (204, 200):
        raise RuntimeError(f"delete artifact {artifact_id} HTTP {status}: {raw[:400]!r}")


def list_runs(repo: str, token: str) -> list[dict]:
    out: list[dict] = []
    page = 1
    while True:
        url = f"{API}/repos/{repo}/actions/runs?per_page=100&page={page}"
        status, raw = _request("GET", url, token)
        if status != 200:
            raise RuntimeError(f"list runs HTTP {status}: {raw[:400]!r}")
        payload = json.loads(raw.decode("utf-8"))
        batch = payload.get("workflow_runs") or []
        out.extend(batch)
        if len(batch) < 100 or len(out) >= int(payload.get("total_count") or 0):
            break
        page += 1
    return out


def delete_run(repo: str, token: str, run_id: int) -> None:
    url = f"{API}/repos/{repo}/actions/runs/{run_id}"
    status, raw = _request("DELETE", url, token)
    if status not in (204, 200):
        raise RuntimeError(f"delete run {run_id} HTTP {status}: {raw[:400]!r}")


def purge_runs(repo: str, token: str, *, protect_run_id: str | None, dry: bool) -> int:
    runs = list_runs(repo, token)
    doomed = runs_to_delete(runs, protect_run_id=protect_run_id)
    print(
        f"runs={len(runs)} delete={len(doomed)} keep_run={protect_run_id or '-'} dry_run={dry}"
    )
    failed = 0
    for run in doomed:
        rid = run.get("id")
        print(f"delete-run {rid} {run.get('name')} {run.get('status')} {run.get('created_at')}")
        if dry:
            continue
        try:
            delete_run(repo, token, int(rid))
        except RuntimeError as exc:
            failed += 1
            print(f"failed run {rid}: {exc}", file=sys.stderr)
    if failed:
        print(f"failed_runs={failed}", file=sys.stderr)
        return 1
    return 0


def purge(repo: str, token: str, *, protect_run_id: str | None, dry: bool) -> int:
    arts = list_artifacts(repo, token)
    doomed = artifacts_to_delete(arts, protect_run_id=protect_run_id)
    print(
        f"artifacts={len(arts)} delete={len(doomed)} keep_run={protect_run_id or '-'} dry_run={dry}"
    )
    failed = 0
    for art in doomed:
        aid = art.get("id")
        print(f"delete {aid} {art.get('name')} {art.get('created_at')}")
        if dry:
            continue
        try:
            delete_artifact(repo, token, int(aid))
        except RuntimeError as exc:
            failed += 1
            print(f"failed {aid}: {exc}", file=sys.stderr)
    if failed:
        print(f"failed={failed}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    dry = "--dry-run" in argv or os.environ.get("DRY_RUN") == "1"
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    repo = os.environ.get("GITHUB_REPOSITORY") or ""
    protect_run_id = os.environ.get("GITHUB_RUN_ID") or None
    if not token or not repo:
        print("need GH_TOKEN/GITHUB_TOKEN and GITHUB_REPOSITORY", file=sys.stderr)
        return 2
    art_rc = purge(repo, token, protect_run_id=protect_run_id, dry=dry)
    run_rc = purge_runs(repo, token, protect_run_id=protect_run_id, dry=dry)
    if art_rc or run_rc:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
