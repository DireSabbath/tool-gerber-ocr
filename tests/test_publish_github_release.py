from pathlib import Path

from pack.publish_github_release import find_named_asset, release_body, repo_from_remote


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


def test_repo_from_remote_strips_credentials_and_git_suffix():
    assert (
        repo_from_remote("https://github.com/DireSabbath/gerber-ocr-export.git")
        == "DireSabbath/gerber-ocr-export"
    )
    assert (
        repo_from_remote("https://x-access-token:secret@github.com/DireSabbath/gerber-ocr-export")
        == "DireSabbath/gerber-ocr-export"
    )
    assert (
        repo_from_remote("git@github.com:DireSabbath/gerber-ocr-export.git")
        == "DireSabbath/gerber-ocr-export"
    )
    assert repo_from_remote("") == ""


def test_rolling_pack_is_one_local_command():
    rolling = Path("pack/publish_rolling.py").read_text(encoding="utf-8")
    pub = Path("pack/publish_github_release.py").read_text(encoding="utf-8")
    assert "from pack.build_windows_portable import build" in rolling
    assert "ensure_dotnet" in rolling
    assert "--skip-build" in rolling
    assert "--ref" in rolling
    assert "prepare_tree" in rolling
    assert "sys.path.insert" in rolling
    assert "def resolve_token" in pub
    assert "def write_published_stamp" in pub
    assert '["gh", "auth", "token"]' in pub
    assert "rev-parse" in pub
    assert "def repo_from_remote" in pub
    assert "need GH_TOKEN/GITHUB_TOKEN and GITHUB_REPOSITORY" not in pub
    yml = Path(".github/workflows/windows-portable.yml").read_text(encoding="utf-8")
    assert "python pack/publish_rolling.py" in yml
    assert "ubuntu-latest" in yml
    assert "windows-latest" not in yml
    hook = Path(".cursor/hooks.json").read_text(encoding="utf-8")
    assert "pack/agent_stop_publish.py" in hook
    assert '"sessionStart"' in hook
    stop = Path("pack/agent_stop_publish.py").read_text(encoding="utf-8")
    assert "python pack/publish_rolling.py --ref origin/main" in stop
    assert "windows-portable" in stop
