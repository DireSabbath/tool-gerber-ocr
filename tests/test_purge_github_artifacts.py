from pack.purge_github_artifacts import artifacts_to_delete, should_delete


def _art(aid, *, run=1, name="GerberOCR-windows"):
    return {
        "id": aid,
        "name": name,
        "created_at": "2026-09-09T12:00:00Z",
        "workflow_run": {"id": run},
    }


def test_deletes_every_artifact_from_other_runs():
    arts = [_art(1, run=10), _art(2, run=11), _art(3, run=12)]
    doomed = artifacts_to_delete(arts, protect_run_id="12")
    assert {a["id"] for a in doomed} == {1, 2}


def test_keeps_only_current_run():
    art = _art(9, run=77)
    assert not should_delete(art, protect_run_id="77")
    assert should_delete(art, protect_run_id="76")


def test_deletes_all_when_no_run_to_keep():
    arts = [_art(1, run=1), _art(2, run=2)]
    doomed = artifacts_to_delete(arts, protect_run_id=None)
    assert {a["id"] for a in doomed} == {1, 2}
