from pathlib import Path

from pack.agent_stop_publish import (
    FOLLOWUP,
    asked_for_head,
    decide,
    is_cloud_agent,
    is_product_path,
    parse_release_commit,
)
from pack.publish_github_release import (
    read_published_stamp,
    write_published_stamp,
)


def test_product_paths_are_desktop_and_pack_recipe():
    assert is_product_path("gerber_ocr/ocr.py")
    assert is_product_path("desktop_win/MainForm.cs")
    assert is_product_path("pack/build_windows_portable.py")
    assert is_product_path("pack/publish_rolling.py")
    assert is_product_path(".github/workflows/windows-portable.yml")
    assert is_product_path("./gerber_ocr/ocr.py")
    assert not is_product_path("pack/agent_stop_publish.py")
    assert not is_product_path("README.md")
    assert not is_product_path(".cursor/hooks.json")
    assert not is_product_path("tests/test_yuhua_align.py")


def test_parse_release_commit():
    body = "Latest zip.\n\ncommit: abcdef1234567890\nrun: https://example\n"
    assert parse_release_commit(body) == "abcdef1234567890"
    assert parse_release_commit("no commit here") == ""


def test_asked_stamp_is_per_conversation():
    head = "abc123def"
    assert asked_for_head(f"bc-aaaa {head}", head, "bc-aaaa")
    assert not asked_for_head(f"bc-aaaa {head}", head, "bc-bbbb")
    assert asked_for_head(head, head, "")


def test_decide_followup_on_cloud_product_change():
    out = decide(
        status="completed",
        loop_count=0,
        cloud=True,
        head="aaa111",
        published_sha="bbb000",
        asked_sha="",
        product_changed=True,
        unmerged=False,
        conversation_id="bc-1",
    )
    assert out["followup_message"] == FOLLOWUP


def test_decide_skips_local_ide_and_aborted_and_conflicts():
    base = dict(
        loop_count=0,
        head="aaa111",
        published_sha="",
        asked_sha="",
        product_changed=True,
        conversation_id="bc-1",
    )
    assert decide(status="completed", cloud=False, unmerged=False, **base) == {}
    assert decide(status="aborted", cloud=True, unmerged=False, **base) == {}
    assert decide(status="error", cloud=True, unmerged=False, **base) == {}
    assert decide(status="completed", cloud=True, unmerged=True, **base) == {}
    assert decide(status="completed", cloud=True, unmerged=False, **{**base, "product_changed": False}) == {}
    assert decide(status="completed", cloud=True, unmerged=False, **{**base, "published_sha": "aaa111"}) == {}
    assert decide(
        status="completed",
        cloud=True,
        unmerged=False,
        **{**base, "asked_sha": "bc-1 aaa111", "loop_count": 10},
    ) == {}


def test_cloud_agent_detects_bc_conversation():
    assert is_cloud_agent({"CURSOR_CONVERSATION_ID": "bc-56c35e13-2981-44d0-9977-59c85db25933"})
    assert not is_cloud_agent({"CURSOR_CONVERSATION_ID": "local-composer-1"})


def test_hooks_json_wires_stop_to_publish_rolling():
    text = Path(".cursor/hooks.json").read_text(encoding="utf-8")
    assert "pack/agent_stop_publish.py" in text
    assert '"stop"' in text
    assert "publish_rolling.py" in Path("pack/agent_stop_publish.py").read_text(encoding="utf-8")
    assert "loop_limit" in text


def test_published_stamp_roundtrip(tmp_path, monkeypatch):
    stamp = tmp_path / "published-sha"
    monkeypatch.setattr("pack.publish_github_release.PUBLISHED_STAMP", stamp)
    assert read_published_stamp() == ""
    write_published_stamp("deadbeef")
    assert read_published_stamp() == "deadbeef"
