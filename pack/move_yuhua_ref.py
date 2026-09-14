"""Move the yuhua layout/speed zip from tag yuhua-ref into refs-media.

Does not touch windows-portable. Uploads only yuhua-smt-install.zip
(the duplicate garbled SMT.-.zip is the same bytes and is not copied).
"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

from pack.publish_github_release import (
    API,
    delete_asset,
    find_named_asset,
    get_release_by_tag,
    update_release,
    upload_asset,
    _request,
)

REPO = "DireSabbath/gerber-ocr-export"
YUHUA_NAME = "yuhua-smt-install.zip"
MANIFEST_NAME = "MANIFEST.txt"
REFS_TAG = "refs-media"
YUHUA_TAG = "yuhua-ref"
REFS_NAME = "\u53c2\u8003\u8d44\u6599 / \u5927\u6587\u4ef6\uff08\u975e\u4ea7\u54c1\uff09"
YUHUA_SHA256 = "9d7c65ec3a6a286a9fdf0a9c9eef1c87a026d470cc8bd09e685bbcbaa2edce4c"
YUHUA_SIZE = 33118048
REMOVED_MEDIA_ASSETS = frozenset({"demo.mp4", "video.zip"})
KEEP_ASSETS = (
    "smt-mes.zip",
    "yuhua-smt-install.zip",
    "business-gerber-data.zip",
)

REFS_BODY = """\u53c2\u8003\u8d44\u6599\u4e0e\u5927\u6587\u4ef6\uff08\u4e0d\u662f\u4ea7\u54c1\uff09\u3002\u79c1\u6709\u9884\u53d1\u5e03\uff0c**\u4e0d\u8981\u8986\u76d6** `windows-portable`\u3002\u539f\u72ec\u7acb\u6807\u7b7e `yuhua-ref` \u5df2\u5e76\u5165\u672c Release\uff08`yuhua-smt-install.zip`\uff09\u3002

## \u8d44\u6e90

| \u8d44\u6e90 | \u539f\u8def\u5f84 | \u8bf4\u660e |
|------|--------|------|
| `smt-mes.zip` | `SMT\u751f\u4ea7\u7ba1\u7406\u7cfb\u7edf/` | \u53c2\u8003\u7528 MES\uff08\u7ea6 41MB exe + \u5378\u8f7d\u5668\uff09\u3002\u4ec5\u73b0\u573a\u5bf9\u7167\uff0c**\u4e0d\u8981\u6253\u8fdb\u4ea7\u54c1\u4fbf\u643a\u5305**\u3002 |
| `yuhua-smt-install.zip` | \u539f `yuhua-ref` | \u7fbd\u534e SMT \u5feb\u901f\u7f16\u7a0b\u7cfb\u7edf / GerView \u5b89\u88c5\u5305\uff08\u5e03\u5c40\u4e0e Gerber \u7ba1\u7ebf\u5bf9\u7167\uff09\u3002**\u4e0d\u662f\u4ea7\u54c1\uff0c\u4e0d\u8981\u6253\u8fdb\u4fbf\u643a\u5305\u3002** \u542b SQL \u914d\u7f6e\uff0c\u52ff\u628a ini \u63d0\u4ea4\u8fdb Git\u3002 |
| `business-gerber-data.zip` | `111/`\u3001`DS2L02196A/`\u3001`\u706f\u677f.gbx` | \u4e1a\u52a1 Gerber \u6570\u636e\uff08\u4e00\u4e2a zip\uff09 |
| `MANIFEST.txt` | - | \u539f\u8def\u5f84\u3001\u5b57\u8282\u6570\u3001SHA256 |

## \u4e0b\u8f7d

```bash
gh release download refs-media --dir refs-media
```

\u4e1a\u52a1 Gerber \u89e3\u538b\u5230\u4ed3\u5e93\u6839\u76ee\u5f55\uff1a

```bash
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
unzip -o business-gerber-data.zip
```

\u6d4b\u8bd5\u4e0e CI \u4e0d\u4f9d\u8d56\u8fd9\u4e9b\u6587\u4ef6\uff1b\u7f3a\u7701\u65f6\u76f8\u5173\u7528\u4f8b\u4f1a skip\u3002Git \u5386\u53f2\u672a\u6539\u5199\uff0c\u65e7\u63d0\u4ea4\u4ecd\u542b LFS \u5bf9\u8c61\u3002`demo.mp4` \u4e0e `video.zip` \u5df2\u4ece\u672c Release \u5220\u9664\uff0c\u8bf7\u52ff\u518d\u4e0a\u4f20\u3002
"""


def is_removed_media_manifest_line(line: str) -> bool:
    raw = line.strip()
    if not raw:
        return False
    first = raw.split("\t", 1)[0]
    dest = raw.rsplit("\t-> ", 1)[-1].strip() if "\t-> " in raw else ""
    if first in REMOVED_MEDIA_ASSETS or dest in REMOVED_MEDIA_ASSETS:
        return True
    return first == "video" or first.startswith("video/")


def strip_removed_media_from_manifest(text: str) -> str:
    lines = text.replace("\r\n", "\n").split("\n")
    return "\n".join(line for line in lines if not is_removed_media_manifest_line(line))


def prepare_purged_manifest(text: str) -> str:
    new_man = strip_removed_media_from_manifest(text)
    missing = [name for name in KEEP_ASSETS if name not in new_man]
    if missing:
        raise RuntimeError("manifest missing remaining assets: " + ", ".join(missing))
    if any(name in new_man for name in REMOVED_MEDIA_ASSETS):
        raise RuntimeError("manifest still lists removed media")
    return new_man


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def delete_release(repo: str, token: str, release_id: int) -> None:
    status, raw = _request("DELETE", f"{API}/repos/{repo}/releases/{release_id}", token)
    if status not in (204, 200):
        raise RuntimeError(f"delete release {release_id} HTTP {status}: {raw[:400]!r}")


def delete_tag(repo: str, token: str, tag: str) -> None:
    status, raw = _request("DELETE", f"{API}/repos/{repo}/git/refs/tags/{tag}", token)
    if status not in (204, 200, 404):
        raise RuntimeError(f"delete tag {tag} HTTP {status}: {raw[:400]!r}")


def patch_manifest(old: str, *, size: int, digest: str) -> str:
    lines = old.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    skip_assets = False
    inserted_orig = False
    for line in lines:
        if line.startswith("Tag:"):
            out.append(
                "Tag: refs-media (prerelease). Do not overwrite windows-portable. "
                "Former yuhua-ref zip lives here as yuhua-smt-install.zip."
            )
            continue
        if line.startswith("Release assets:"):
            out.append(line)
            out.append(f"  {YUHUA_NAME}\t{size}\tsha256:{digest}")
            skip_assets = True
            continue
        if skip_assets and line.startswith("  ") and "\t" in line:
            if YUHUA_NAME in line:
                continue
            out.append(line)
            continue
        skip_assets = False
        if line.startswith("Original paths:") and not inserted_orig:
            out.append(line)
            out.append(f"  yuhua-smt-install.zip\t{size}\tsha256:{digest}\t-> {YUHUA_NAME}")
            inserted_orig = True
            continue
        out.append(line)
    text = "\n".join(out).rstrip() + "\n"
    if f"sha256:{digest}" not in text:
        text += f"  {YUHUA_NAME}\t{size}\tsha256:{digest}\n"
    return strip_removed_media_from_manifest(text)


def _download_manifest_asset(repo: str, token: str, asset: dict) -> str | None:
    aid = asset.get("id")
    urls = []
    if aid:
        urls.append(f"{API}/repos/{repo}/releases/assets/{aid}")
    if asset.get("url"):
        urls.append(str(asset["url"]))
    if asset.get("browser_download_url"):
        urls.append(str(asset["browser_download_url"]))
    seen: set[str] = set()
    for url in urls:
        if url in seen:
            continue
        seen.add(url)
        status, raw = _request(
            "GET",
            url,
            token,
            extra_headers={"Accept": "application/octet-stream"},
        )
        if status == 200 and len(raw) > 200:
            return raw.decode("utf-8", "replace")
    return None


def _load_old_manifest(assets: list, token: str, *, repo: str = REPO) -> str:
    man = find_named_asset(assets, MANIFEST_NAME)
    if man:
        text = _download_manifest_asset(repo, token, man)
        if text:
            return text
    for fallback in (
        Path("/tmp/refs-move/MANIFEST.txt"),
        Path("/tmp/refs-media-dl/MANIFEST.txt"),
        Path("/tmp/MANIFEST.txt"),
    ):
        if fallback.is_file():
            text = fallback.read_text(encoding="utf-8")
            if len(text) > 200:
                return text
    return "Release assets:\n"


def move(zip_path: Path, *, token: str, repo: str = REPO) -> None:
    digest = sha256_file(zip_path)
    if digest != YUHUA_SHA256:
        raise RuntimeError(f"unexpected sha256 {digest} (want {YUHUA_SHA256})")
    refs = get_release_by_tag(repo, token, REFS_TAG)
    if refs is None:
        raise RuntimeError("missing refs-media release")
    rid = int(refs["id"])
    assets = refs.get("assets") or []
    existing = find_named_asset(assets, YUHUA_NAME)
    if existing and int(existing.get("size") or 0) == zip_path.stat().st_size:
        print(f"keep existing {YUHUA_NAME} id={existing.get('id')}")
    else:
        if existing:
            delete_asset(repo, token, int(existing["id"]))
        upload_asset(repo, token, rid, zip_path, YUHUA_NAME)
        refs = get_release_by_tag(repo, token, REFS_TAG) or refs
        assets = refs.get("assets") or []
        rid = int(refs["id"])
    old = _load_old_manifest(assets, token)
    new_man = patch_manifest(old, size=zip_path.stat().st_size, digest=digest)
    tmp = zip_path.with_name("refs-media-" + MANIFEST_NAME)
    tmp.write_text(new_man, encoding="utf-8")
    man = find_named_asset(assets, MANIFEST_NAME)
    if man:
        delete_asset(repo, token, int(man["id"]))
    upload_asset(
        repo,
        token,
        rid,
        tmp,
        MANIFEST_NAME,
        content_type="text/plain; charset=utf-8",
        min_size=20,
    )
    update_release(repo, token, rid, name=REFS_NAME, body=REFS_BODY)
    yuhua = get_release_by_tag(repo, token, YUHUA_TAG)
    if yuhua is not None:
        delete_release(repo, token, int(yuhua["id"]))
    delete_tag(repo, token, YUHUA_TAG)
    print(f"moved {YUHUA_NAME} sha256:{digest} into {REFS_TAG}; retired {YUHUA_TAG}")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    zip_path = Path(argv[0] if argv else "/tmp/refs-move/yuhua-ref/yuhua-smt-install.zip")
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    if not token:
        tok_file = Path("/tmp/ghtoken")
        if tok_file.is_file():
            token = tok_file.read_text(encoding="utf-8").strip()
    if not token:
        print("need GH_TOKEN or /tmp/ghtoken", file=sys.stderr)
        return 2
    if not zip_path.is_file():
        print(f"missing {zip_path}", file=sys.stderr)
        return 2
    move(zip_path, token=token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
