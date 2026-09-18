import json
from pathlib import Path

from pack.agent_stop_publish import (
    FOLLOWUP,
    asked_for_head,
    decide,
    event_kind,
    hook_output,
    is_cloud_agent,
    is_product_path,
    needs_pack,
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


def test_event_kind_normalizes_cursor_names() -> None:
    assert event_kind("stop") == "stop"
    assert event_kind("Stop") == "stop"
    assert event_kind("") == "stop"
    assert event_kind("sessionStart") == "sessionStart"
    assert event_kind("afterAgentResponse") == "afterAgentResponse"
    assert event_kind("AgentResponse") == "afterAgentResponse"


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


def test_decide_after_agent_response_has_no_followup() -> None:
    out = decide(**_base(status="", event="afterAgentResponse"))
    assert out == {}
    assert needs_pack(
        status="",
        loop_count=0,
        cloud=True,
        main_sha="aaa111",
        published_sha="bbb000",
        product_changed=True,
        unmerged=False,
    )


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


def test_hooks_json_wires_cloud_events_to_publish_main() -> None:
    text = Path(".cursor/hooks.json").read_text(encoding="utf-8")
    assert "pack/agent_stop_publish.py" in text
    assert '"stop"' in text
    assert '"sessionStart"' in text
    assert '"afterAgentResponse"' in text
    assert '"timeout": 600' in text
    stop = Path("pack/agent_stop_publish.py").read_text(encoding="utf-8")
    assert "python pack/publish_rolling.py --ref origin/main" in stop
    assert "run_pack" in stop
    assert "PACK_TIMEOUT_SEC" in stop
    assert "不要走 GitHub Actions" in stop
    assert "git_origin_main" in stop
    assert "sessionStart" in stop
    assert "afterAgentResponse" in stop
    assert not Path(".github/workflows/windows-portable.yml").exists()
    rolling = Path("pack/publish_rolling.py").read_text(encoding="utf-8")
    assert "--ref" in rolling
    assert "origin/main" in rolling


def test_hook_output_packs_on_this_machine_and_stays_quiet(monkeypatch) -> None:
    calls = []

    monkeypatch.setattr("pack.agent_stop_publish.is_cloud_agent", lambda: True)
    monkeypatch.setattr("pack.agent_stop_publish.git_origin_main", lambda: "aaa111")
    monkeypatch.setattr("pack.agent_stop_publish.read_published_sha", lambda: "bbb000")
    monkeypatch.setattr("pack.agent_stop_publish.product_changed", lambda *_a, **_k: True)
    monkeypatch.setattr("pack.agent_stop_publish.git_unmerged", lambda: False)
    monkeypatch.setattr("pack.agent_stop_publish.read_stamp", lambda _p: "")
    monkeypatch.setattr(
        "pack.agent_stop_publish.run_pack",
        lambda: calls.append("pack") or 0,
    )

    out = hook_output({"hook_event_name": "stop", "status": "completed", "loop_count": 0}, pack=lambda: calls.append("pack") or 0)
    assert out == {}
    assert calls == ["pack"]

    calls.clear()
    out = hook_output(
        {"hook_event_name": "afterAgentResponse", "status": "", "loop_count": 0},
        pack=lambda: calls.append("pack") or 0,
    )
    assert out == {}
    assert calls == ["pack"]


def test_hook_output_followup_only_when_pack_fails(monkeypatch, tmp_path) -> None:
    stamp = tmp_path / "asked"
    monkeypatch.setattr("pack.agent_stop_publish.ASKED_STAMP", stamp)
    monkeypatch.setattr("pack.agent_stop_publish.is_cloud_agent", lambda: True)
    monkeypatch.setattr("pack.agent_stop_publish.git_origin_main", lambda: "aaa111")
    monkeypatch.setattr("pack.agent_stop_publish.read_published_sha", lambda: "bbb000")
    monkeypatch.setattr("pack.agent_stop_publish.product_changed", lambda *_a, **_k: True)
    monkeypatch.setattr("pack.agent_stop_publish.git_unmerged", lambda: False)
    monkeypatch.setattr("pack.agent_stop_publish.read_stamp", lambda _p: "")

    out = hook_output(
        {"hook_event_name": "stop", "status": "completed", "loop_count": 0},
        pack=lambda: 1,
    )
    assert out["followup_message"] == FOLLOWUP
    assert "aaa111" in stamp.read_text(encoding="utf-8")

    out = hook_output(
        {"hook_event_name": "afterAgentResponse"},
        pack=lambda: 1,
    )
    assert out == {}


def test_hook_output_skips_when_main_already_published(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr("pack.agent_stop_publish.is_cloud_agent", lambda: True)
    monkeypatch.setattr("pack.agent_stop_publish.git_origin_main", lambda: "d5fdf8d")
    monkeypatch.setattr("pack.agent_stop_publish.read_published_sha", lambda: "d5fdf8d")
    monkeypatch.setattr("pack.agent_stop_publish.product_changed", lambda *_a, **_k: True)
    monkeypatch.setattr("pack.agent_stop_publish.git_unmerged", lambda: False)
    out = hook_output({"hook_event_name": "stop", "status": "completed"}, pack=lambda: calls.append(1) or 0)
    assert out == {}
    assert calls == []


def test_published_stamp_roundtrip(tmp_path, monkeypatch) -> None:
    stamp = tmp_path / "published-sha"
    monkeypatch.setattr("pack.publish_github_release.PUBLISHED_STAMP", stamp)
    assert read_published_stamp() == ""
    write_published_stamp("deadbeef")
    assert read_published_stamp() == "deadbeef"


def test_hook_stdout_is_json_only() -> None:
    src = Path("pack/agent_stop_publish.py").read_text(encoding="utf-8")
    assert "json.dump(hook_output(payload), sys.stdout" in src
    assert "stderr=subprocess.STDOUT" in src
    assert "sys.stderr.write(out)" in src
    json.loads("{}")
