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


def test_product_paths_are_desktop_and_pack_recipe() -> None:
    assert is_product_path("gerber_ocr/ocr.py")
    assert is_product_path("desktop_win/MainForm.cs")
    assert is_product_path("pack/build_windows_portable.py")
    assert is_product_path("pack/publish_rolling.py")
    assert is_product_path("pack/windows-requirements.txt")
    assert is_product_path("./gerber_ocr/ocr.py")
    assert not is_product_path("pack/agent_stop_publish.py")
    assert not is_product_path("README.md")
    assert not is_product_path(".cursor/hooks.json")
    assert not is_product_path(".github/workflows/windows-portable.yml")
    assert not is_product_path("tests/test_yuhua_align.py")


def test_parse_release_commit() -> None:
    body = "Latest zip.\n\ncommit: abcdef1234567890\nrun: https://example\n"
    assert parse_release_commit(body) == "abcdef1234567890"
    assert parse_release_commit("no commit here") == ""


def test_asked_stamp_is_per_conversation() -> None:
    head = "abc123def"
    assert asked_for_head(f"bc-aaaa {head}", head, "bc-aaaa")
    assert not asked_for_head(f"bc-aaaa {head}", head, "bc-bbbb")
    assert asked_for_head(head, head, "")


def _base(**extra):
    data = dict(
        loop_count=0,
        main_sha="aaa111",
        published_sha="bbb000",
        asked_sha="",
        product_changed=True,
        conversation_id="bc-1",
        unmerged=False,
        cloud=True,
        status="completed",
        event="",
    )
    data.update(extra)
    return data


def test_decide_followup_on_unpublished_main() -> None:
    out = decide(**_base())
    assert out["followup_message"] == FOLLOWUP
    assert "--ref origin/main" in FOLLOWUP


def test_decide_session_start_injects_context() -> None:
    out = decide(**_base(status="", event="sessionStart"))
    assert out.get("additional_context") == FOLLOWUP
    assert "followup_message" not in out


def test_decide_skips_local_ide_and_aborted_and_conflicts() -> None:
    assert decide(**_base(cloud=False)) == {}
    assert decide(**_base(status="aborted")) == {}
    assert decide(**_base(status="error")) == {}
    assert decide(**_base(unmerged=True)) == {}
    assert decide(**_base(product_changed=False)) == {}
    assert decide(**_base(published_sha="aaa111")) == {}
    assert decide(**_base(asked_sha="bc-1 aaa111", loop_count=10)) == {}
    assert decide(**_base(asked_sha="bc-1 aaa111", loop_count=2)) == {}


def test_decide_does_not_pack_feature_head_when_main_published() -> None:
    # Feature-branch HEAD can differ; packing waits until origin/main moves.
    assert decide(**_base(main_sha="ccc999", published_sha="ccc999", product_changed=True)) == {}


def test_cloud_agent_detects_bc_conversation() -> None:
    assert is_cloud_agent({"CURSOR_CONVERSATION_ID": "bc-56c35e13-2981-44d0-9977-59c85db25933"})
    assert not is_cloud_agent({"CURSOR_CONVERSATION_ID": "local-composer-1"})


def test_hooks_json_wires_stop_and_session_to_publish_main() -> None:
    text = Path(".cursor/hooks.json").read_text(encoding="utf-8")
    assert "pack/agent_stop_publish.py" in text
    assert '"stop"' in text
    assert '"sessionStart"' in text
    stop = Path("pack/agent_stop_publish.py").read_text(encoding="utf-8")
    assert "python pack/publish_rolling.py --ref origin/main" in stop
    assert "不要走 GitHub Actions" in stop
    assert "git_origin_main" in stop
    assert not Path(".github/workflows/windows-portable.yml").exists()
    rolling = Path("pack/publish_rolling.py").read_text(encoding="utf-8")
    assert "--ref" in rolling
    assert "origin/main" in rolling


def test_published_stamp_roundtrip(tmp_path, monkeypatch) -> None:
    stamp = tmp_path / "published-sha"
    monkeypatch.setattr("pack.publish_github_release.PUBLISHED_STAMP", stamp)
    assert read_published_stamp() == ""
    write_published_stamp("deadbeef")
    assert read_published_stamp() == "deadbeef"
