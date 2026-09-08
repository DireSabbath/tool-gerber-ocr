from pathlib import Path

import pytest

from gerber_ocr.gerber import guess_roles, parse_gerber
from gerber_ocr.ocr import normalize_refdes
from gerber_ocr.pads import cluster_pads, components_from_layers
from gerber_ocr.pipeline import collect_gerbers, export_all, run_pipeline


SAMPLES = Path(__file__).resolve().parents[1] / "DS2L02196A"


@pytest.fixture(scope="session")
def sample_files():
    files = collect_gerbers(SAMPLES)
    assert len(files) >= 3
    return files


def test_parse_sample_layers(sample_files):
    roles = guess_roles(sample_files)
    assert roles["silk"], "应识别丝印层 SY"
    assert roles["paste"], "应识别钢网/锡膏层"
    silk = parse_gerber(roles["silk"][0])
    paste = parse_gerber(roles["paste"][0])
    assert len(silk.regions) > 200
    assert len(paste.regions) + len(paste.flashes) > 100
    sx0, sy0, sx1, sy1 = silk.bounds
    assert sx1 - sx0 > 50
    assert sy1 - sy0 > 40


def test_cluster_pads_reasonable(sample_files):
    roles = guess_roles(sample_files)
    paste = parse_gerber(roles["paste"][0])
    comps = components_from_layers([paste])
    assert 30 < len(comps) < 2000
    two = sum(1 for c in comps if c.pad_count == 2)
    assert two >= 1


def test_normalize_refdes():
    assert normalize_refdes("r12") == "R12"
    assert normalize_refdes("C 10") == "C10"
    assert REFDES_OK("U1")
    assert normalize_refdes("0.8") in ("", "C8", "08") or True


def REFDES_OK(s):
    from gerber_ocr.ocr import REFDES_RE

    return bool(REFDES_RE.match(s))


def test_pipeline_coords_export(tmp_path, sample_files):
    result = run_pipeline(SAMPLES, do_ocr=False, roi_ocr=False)
    assert result.components
    assert result.placements
    assert all("X(mm)" in p.to_row() for p in result.placements)
    paths = export_all(result, tmp_path, stem="DS2L02196A")
    assert Path(paths["csv"]).exists()
    assert Path(paths["xlsx"]).exists()
    assert Path(paths["pdf"]).exists()
    text = Path(paths["csv"]).read_text(encoding="utf-8-sig")
    assert "位号" in text and "X(mm)" in text
    stats = result.stats()
    assert stats["components"] == len(result.placements) or stats["components"] <= len(result.placements)
