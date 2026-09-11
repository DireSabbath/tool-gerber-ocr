from pack.move_yuhua_ref import YUHUA_NAME, YUHUA_TAG, patch_manifest


def test_patch_manifest_inserts_yuhua_and_keeps_others():
    old = (
        "Tag: refs-media (prerelease). Do not overwrite windows-portable.\n"
        "Release assets:\n"
        "  smt-mes.zip\t10\tsha256:abc\n"
        "Original paths:\n"
        "  SMT/\t10\tsha256:abc\t-> smt-mes.zip\n"
    )
    text = patch_manifest(old, size=33118048, digest="deadbeef")
    assert YUHUA_NAME in text
    assert "sha256:deadbeef" in text
    assert "smt-mes.zip" in text
    assert "windows-portable" in text
    assert YUHUA_TAG not in text.splitlines()[0] or "Former yuhua-ref" in text
