import pytest

from pack.move_yuhua_ref import (
    REFS_BODY,
    REMOVED_MEDIA_ASSETS,
    patch_manifest,
    prepare_purged_manifest,
    strip_removed_media_from_manifest,
)
from pack.purge_refs_media_videos import removed_media_assets


def test_strip_removed_media_drops_demo_video_and_inner_paths():
    old = (
        "Release assets:\n"
        "  smt-mes.zip\t10\tsha256:abc\n"
        "  demo.mp4\t11\tsha256:def\n"
        "  video.zip\t12\tsha256:ghi\n"
        "  business-gerber-data.zip\t13\tsha256:jkl\n"
        "Original paths:\n"
        "  demo.mp4\t11\tsha256:def\t-> demo.mp4\n"
        "  video/foo.mp4\t12\tsha256:ghi\t-> video.zip\n"
        "  111/x.gbx\t13\tsha256:jkl\t-> business-gerber-data.zip\n"
    )
    text = strip_removed_media_from_manifest(old)
    assert "demo.mp4" not in text
    assert "video.zip" not in text
    assert "video/foo.mp4" not in text
    assert "smt-mes.zip" in text
    assert "business-gerber-data.zip" in text


def test_patch_manifest_also_drops_removed_media():
    old = (
        "Tag: refs-media (prerelease). Do not overwrite windows-portable.\n"
        "Release assets:\n"
        "  smt-mes.zip\t10\tsha256:abc\n"
        "  demo.mp4\t11\tsha256:def\n"
        "  video.zip\t12\tsha256:ghi\n"
        "Original paths:\n"
        "  SMT/\t10\tsha256:abc\t-> smt-mes.zip\n"
        "  video/a.mp4\t12\tsha256:ghi\t-> video.zip\n"
    )
    text = patch_manifest(old, size=33118048, digest="deadbeef")
    assert "demo.mp4" not in text
    assert "video.zip" not in text
    assert "video/a.mp4" not in text
    assert "smt-mes.zip" in text
    assert "sha256:deadbeef" in text


def test_removed_media_assets_selects_only_demo_and_video_zip():
    assets = [
        {"id": 1, "name": "smt-mes.zip"},
        {"id": 2, "name": "demo.mp4"},
        {"id": 3, "name": "video.zip"},
        {"id": 4, "name": "MANIFEST.txt"},
    ]
    doomed = removed_media_assets(assets)
    assert {item["id"] for item in doomed} == {2, 3}
    assert REMOVED_MEDIA_ASSETS == frozenset({"demo.mp4", "video.zip"})


def test_refs_body_does_not_list_removed_media_as_assets():
    assert "| `demo.mp4`" not in REFS_BODY
    assert "| `video.zip`" not in REFS_BODY
    assert "已从本 Release 删除" in REFS_BODY


def test_prepare_purged_manifest_rejects_stub():
    with pytest.raises(RuntimeError, match="missing remaining assets"):
        prepare_purged_manifest("Release assets:\n")


def test_prepare_purged_manifest_keeps_zips_and_drops_videos():
    old = (
        "Release assets:\n"
        "  smt-mes.zip\t10\tsha256:abc\n"
        "  yuhua-smt-install.zip\t11\tsha256:def\n"
        "  demo.mp4\t12\tsha256:ghi\n"
        "  video.zip\t13\tsha256:jkl\n"
        "  business-gerber-data.zip\t14\tsha256:mno\n"
    )
    text = prepare_purged_manifest(old)
    assert "smt-mes.zip" in text
    assert "yuhua-smt-install.zip" in text
    assert "business-gerber-data.zip" in text
    assert "demo.mp4" not in text
    assert "video.zip" not in text
