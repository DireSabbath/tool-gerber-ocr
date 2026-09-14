import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_business_gerber_paths_are_gitignored():
    out = subprocess.check_output(
        [
            "git",
            "check-ignore",
            "-v",
            "111/LV46260.gtl.gbx",
            "DS2L02196A/x.GBR",
            "灯板.gbx",
        ],
        cwd=ROOT,
        text=True,
    )
    assert "111/" in out
    assert "DS2L02196A/" in out
    assert "灯板.gbx" in out


def test_readme_documents_business_gerber_release():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "refs-media" in text
    assert "business-gerber-data.zip" in text
    assert "gh release download refs-media" in text
    assert "yuhua-smt-install.zip" in text
    assert "windows-portable" in text


def test_readme_does_not_offer_removed_media_downloads():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "--pattern 'demo.mp4'" not in text
    assert "--pattern 'video.zip'" not in text
    assert "| `demo.mp4`" not in text
    assert "| `video.zip`" not in text
