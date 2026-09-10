from pack.publish_github_release import find_named_asset, release_body


def test_finds_zip_asset_by_name():
    assets = [
        {"id": 1, "name": "notes.txt"},
        {"id": 2, "name": "GerberOCR-windows.zip"},
    ]
    found = find_named_asset(assets, "GerberOCR-windows.zip")
    assert found is not None
    assert found["id"] == 2


def test_missing_asset_is_none():
    assert find_named_asset([{"id": 1, "name": "other.zip"}], "GerberOCR-windows.zip") is None


def test_release_body_includes_commit_and_run():
    body = release_body(sha="abc123", run_url="https://github.com/o/r/actions/runs/9")
    assert "abc123" in body
    assert "https://github.com/o/r/actions/runs/9" in body
    assert "Actions artifact" in body
