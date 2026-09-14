"""Delete demo.mp4 and video.zip from the refs-media GitHub Release.

Does not touch windows-portable or remaining refs-media assets.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from pack.move_yuhua_ref import (
    MANIFEST_NAME,
    REFS_BODY,
    REFS_NAME,
    REFS_TAG,
    REMOVED_MEDIA_ASSETS,
    REPO,
    _load_old_manifest,
    prepare_purged_manifest,
)
from pack.publish_github_release import (
    delete_asset,
    find_named_asset,
    get_release_by_tag,
    update_release,
    upload_asset,
)


def removed_media_assets(assets: list) -> list[dict]:
    return [asset for asset in assets if asset.get("name") in REMOVED_MEDIA_ASSETS]


def _token() -> str:
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    if token:
        return token
    tok_file = Path("/tmp/ghtoken")
    if tok_file.is_file():
        return tok_file.read_text(encoding="utf-8").strip()
    return ""


def replace_manifest(
    *,
    repo: str,
    token: str,
    release_id: int,
    assets: list,
    text: str,
) -> None:
    tmp = Path("/tmp") / ("refs-media-purged-" + MANIFEST_NAME)
    tmp.write_text(text, encoding="utf-8")
    man = find_named_asset(assets, MANIFEST_NAME)
    if man:
        delete_asset(repo, token, int(man["id"]))
    upload_asset(
        repo,
        token,
        release_id,
        tmp,
        MANIFEST_NAME,
        content_type="text/plain; charset=utf-8",
        min_size=200,
    )


def purge(*, token: str, repo: str = REPO) -> list[str]:
    refs = get_release_by_tag(repo, token, REFS_TAG)
    if refs is None:
        raise RuntimeError("missing refs-media release")
    rid = int(refs["id"])
    assets = refs.get("assets") or []
    new_man = prepare_purged_manifest(_load_old_manifest(assets, token, repo=repo))
    deleted: list[str] = []
    for asset in removed_media_assets(assets):
        name = str(asset.get("name") or "")
        delete_asset(repo, token, int(asset["id"]))
        deleted.append(name)
        print(f"deleted {name} id={asset.get('id')}")
    refs = get_release_by_tag(repo, token, REFS_TAG) or refs
    assets = refs.get("assets") or []
    rid = int(refs["id"])
    leftover = removed_media_assets(assets)
    if leftover:
        names = [str(item.get("name")) for item in leftover]
        raise RuntimeError(f"still present after delete: {names}")
    replace_manifest(
        repo=repo,
        token=token,
        release_id=rid,
        assets=assets,
        text=new_man,
    )
    update_release(repo, token, rid, name=REFS_NAME, body=REFS_BODY)
    print(f"updated {REFS_TAG} body and {MANIFEST_NAME}; removed {deleted or 'nothing pending'}")
    return deleted


def main(argv: list[str] | None = None) -> int:
    del argv
    token = _token()
    if not token:
        print("need GH_TOKEN or /tmp/ghtoken", file=sys.stderr)
        return 2
    purge(token=token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
