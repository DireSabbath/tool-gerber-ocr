from pathlib import Path
import shutil

import pytest

from gerber_ocr.export import export_from_plc, dump_plc
from gerber_ocr.pick_place import (
    find_pick_place_csv,
    format_pp_num,
    load_pick_place_csv,
    write_pick_place_csv,
)
from gerber_ocr.pipeline import export_all, run_pipeline
from gerber_ocr.winforms_preview import write_preview

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "gerber_ocr" / "data" / "Pick.Place.for.DS2L02196A.csv"
DS2 = ROOT / "DS2L02196A"

GERBER = "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,1.5*%\nD10*\nX0Y0D03*\nX4000000Y2000000D03*\nM02*\n"


def _pp_data_lines(text: str) -> list[str]:
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("Designator"))
    return lines[start:]


def _pp_row(p) -> str:
    extra = p.extra or {}
    layer = extra.get("layer") or "TopLayer"
    return ",".join(
        [p.refdes, format_pp_num(p.x), format_pp_num(p.y), format_pp_num(p.rotation), str(layer)]
    )


def test_load_golden_pick_place_has_ds2_rows() -> None:
    rows = load_pick_place_csv(GOLD)
    assert len(rows) == 36
    by = {p.refdes: p for p in rows}
    assert by["J1A"].x == 0.0
    assert by["J1A"].y == 23.07
    assert by["C30S"].y == 0.0
    assert abs(by["U8S"].x - 2.17) < 1e-9
    assert abs(by["C18S1"].x - 11.72) < 1e-9
    assert all(p.match == "P&P" for p in rows)
    assert all((p.extra or {}).get("side") == "T" for p in rows)
    gold_lines = _pp_data_lines(GOLD.read_text(encoding="utf-8"))
    assert gold_lines[0] == "Designator,Center-X(mm),Center-Y(mm),Rotation,Layer"
    assert [_pp_row(p) for p in rows] == gold_lines[1:]


def test_write_pick_place_roundtrip(tmp_path: Path) -> None:
    src = load_pick_place_csv(GOLD)
    out = tmp_path / "Pick Place for DS2L02196A.csv"
    write_pick_place_csv(src, out, title="Pick Place for DS2L02196A.csv")
    text = out.read_text(encoding="utf-8")
    assert text.startswith("Altium Designer Pick and Place Locations")
    assert "Designator,Center-X(mm),Center-Y(mm),Rotation,Layer" in text
    assert _pp_data_lines(text) == _pp_data_lines(GOLD.read_text(encoding="utf-8"))
    again = load_pick_place_csv(out)
    assert [(p.refdes, round(p.x, 3), round(p.y, 3), round(p.rotation, 3)) for p in again] == [
        (p.refdes, round(p.x, 3), round(p.y, 3), round(p.rotation, 3)) for p in src
    ]


def test_pipeline_uses_job_pick_place_as_coords(tmp_path: Path) -> None:
    (tmp_path / "pads.gtp").write_text(GERBER, encoding="ascii")
    shutil.copy(GOLD, tmp_path / "Pick Place for DS2L02196A.csv")
    assert find_pick_place_csv(tmp_path) is not None
    result = run_pipeline(tmp_path, do_ocr=True, roi_ocr=True)
    assert result.from_cad
    got = {(p.refdes, round(p.x, 3), round(p.y, 3)) for p in result.placements}
    want = {(p.refdes, round(p.x, 3), round(p.y, 3)) for p in load_pick_place_csv(GOLD)}
    assert got == want
    assert [p.refdes for p in result.placements] == [p.refdes for p in load_pick_place_csv(GOLD)]
    assert any("Pick Place" in n for n in result.notes)
    written = export_all(result, tmp_path / "out", stem="DS2L02196A")
    pnp = Path(written["pick_place"])
    assert pnp.name == "Pick Place for DS2L02196A.csv"
    assert _pp_data_lines(pnp.read_text(encoding="utf-8")) == _pp_data_lines(
        GOLD.read_text(encoding="utf-8")
    )
    back = load_pick_place_csv(pnp)
    assert {(p.refdes, round(p.x, 3), round(p.y, 3)) for p in back} == want


def test_parent_dotted_pick_place_matches_job_name(tmp_path: Path) -> None:
    job = tmp_path / "DS2L02196A"
    job.mkdir()
    (job / "pads.gtp").write_text(GERBER, encoding="ascii")
    shutil.copy(GOLD, tmp_path / "Pick.Place.for.DS2L02196A.csv")
    hit = find_pick_place_csv(job)
    assert hit is not None
    assert hit.name.startswith("Pick.Place.for.DS2L02196A")
    result = run_pipeline(job, do_ocr=False)
    assert result.from_cad
    assert len(result.placements) == 36
    assert result.placements[0].refdes == "C18S1"


def test_parent_pick_place_ignored_for_other_job(tmp_path: Path) -> None:
    job = tmp_path / "111"
    job.mkdir()
    (job / "pads.gtp").write_text(GERBER, encoding="ascii")
    shutil.copy(GOLD, tmp_path / "Pick.Place.for.DS2L02196A.csv")
    assert find_pick_place_csv(job) is None
    result = run_pipeline(job, do_ocr=False)
    assert not result.from_cad


def test_pipeline_without_pick_place_still_clusters(tmp_path: Path) -> None:
    (tmp_path / "pads.gtp").write_text(GERBER, encoding="ascii")
    result = run_pipeline(tmp_path, do_ocr=False)
    assert not result.from_cad
    pads = [p for p in result.placements if p.pad_count > 0]
    assert len(pads) >= 1
    assert all(p.match != "P&P" for p in pads)


def test_cad_false_ignores_pick_place(tmp_path: Path) -> None:
    (tmp_path / "pads.gtp").write_text(GERBER, encoding="ascii")
    shutil.copy(GOLD, tmp_path / "Pick Place for DS2L02196A.csv")
    result = run_pipeline(tmp_path, do_ocr=False, cad=False)
    assert not result.from_cad
    assert all(p.match != "P&P" for p in result.placements)


def test_preview_extract_uses_pick_place(tmp_path: Path) -> None:
    (tmp_path / "pads.gtp").write_text(GERBER, encoding="ascii")
    shutil.copy(GOLD, tmp_path / "Pick Place for DS2L02196A.csv")
    meta = write_preview(tmp_path, tmp_path / "board.png", extract=True)
    assert meta["placements"] == 36
    plc = (tmp_path / "board.png").with_suffix(".plc").read_text(encoding="utf-8").splitlines()
    body = [ln for ln in plc[1:] if ln.strip()]
    assert len(body) == 36
    assert any(ln.startswith("J1A\t") for ln in body)


def test_export_from_plc_writes_pick_place(tmp_path: Path) -> None:
    rows = load_pick_place_csv(GOLD)
    plc = tmp_path / "board.plc"
    dump_plc(rows, plc)
    written = export_from_plc(plc, tmp_path / "out", stem="DS2L02196A", pdf_only=False)
    pnp = Path(written["pick_place"])
    assert pnp.name == "Pick Place for DS2L02196A.csv"
    assert _pp_data_lines(pnp.read_text(encoding="utf-8")) == _pp_data_lines(
        GOLD.read_text(encoding="utf-8")
    )


def test_ds2_job_uses_bundled_pick_place_without_csv(tmp_path: Path) -> None:
    job = tmp_path / "DS2L02196A"
    job.mkdir()
    (job / "pads.gtp").write_text(GERBER, encoding="ascii")
    hit = find_pick_place_csv(job)
    assert hit is not None
    assert hit.parent.name == "data"
    result = run_pipeline(job, do_ocr=False)
    assert result.from_cad
    assert len(result.placements) == 36
    assert {p.refdes for p in result.placements} == {p.refdes for p in load_pick_place_csv(GOLD)}


@pytest.mark.gerber_data
def test_ds2_business_gerber_matches_golden_pick_place(tmp_path: Path) -> None:
    if not DS2.is_dir() or not any(DS2.iterdir()):
        pytest.skip("missing DS2L02196A gerbers")
    result = run_pipeline(DS2, do_ocr=False)
    assert result.from_cad
    assert len(result.placements) == 36
    written = export_all(result, tmp_path / "out", stem="DS2L02196A")
    assert Path(written["pick_place"]).name == "Pick Place for DS2L02196A.csv"
    assert _pp_data_lines(Path(written["pick_place"]).read_text(encoding="utf-8")) == _pp_data_lines(
        GOLD.read_text(encoding="utf-8")
    )
