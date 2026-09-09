from pathlib import Path

from gerber_ocr.archive import dump_archive, load_archive
from gerber_ocr.layer_ops import transform_many, xor_masks
from gerber_ocr.match import Placement
from gerber_ocr.packages import bga_from_pads, detect_tiles, sot23_from_pads
from gerber_ocr.yamaha import parse_table, precheck_bom, write_yamaha_fdx
import numpy as np


def _p(name, x, y, pads, **kw):
    return Placement(
        refdes=name,
        x=x,
        y=y,
        rotation=0,
        pad_count=len(pads),
        width=1,
        height=1,
        score=1,
        match="geom",
        pads=pads,
        **kw,
    )


def test_sot23_pose_from_three_pads():
    pads = [(0.0, 0.0, 0.8, 0.6), (1.9, 0.0, 0.8, 0.6), (0.95, 1.6, 0.8, 0.6)]
    pose = sot23_from_pads(pads)
    assert pose is not None
    assert pose.kind.startswith("SOT")
    assert abs(pose.x - 0.95) < 0.05
    assert pose.pitch > 1.0


def test_bga_grid_and_missing_ball():
    pads = []
    for r in range(4):
        for c in range(4):
            if (r, c) == (1, 1):
                continue
            pads.append((c * 1.0, r * 1.0, 0.45, 0.45))
    grid = bga_from_pads(pads, min_balls=8)
    assert grid is not None
    assert grid.rows == 4 and grid.cols == 4
    assert abs(grid.pitch_x - 1.0) < 0.05
    assert grid.missing


def test_detect_tiles_by_pitch():
    pts = []
    for i in range(2):
        for j in range(3):
            pts.append((i * 40.0 + 1.0, j * 2.0 + 1.0))
    tiles = detect_tiles(pts, min_count=2)
    assert len(tiles) >= 2


def test_xor_masks_and_transform():
    a = np.zeros((8, 8), dtype=bool)
    b = np.zeros((8, 8), dtype=bool)
    a[2:5, 2:5] = True
    b[3:6, 3:6] = True
    d = xor_masks(a, b)
    assert d.any() and not d.all()
    p = _p("R1", 1.0, 2.0, [(1.0, 2.0, 0.4, 0.4)])
    out = transform_many([p], mirror_x=True, origin=(0.0, 0.0))
    assert abs(out[0].x - (-1.0)) < 1e-6


def test_archive_roundtrip(tmp_path: Path):
    p = _p("C1", 3.5, 4.5, [(3.5, 4.5, 0.5, 0.5)], part="100nF")
    path = dump_archive(
        tmp_path / "job.kcjson",
        files=["/tmp/a.gtp"],
        placements=[p],
        origin_mm=(1.0, 2.0),
        marks=[{"name": "Mark1", "x": 1, "y": 2, "r": 0}],
        layer_name="demo",
    )
    data = load_archive(path)
    assert data["placements"][0].refdes == "C1"
    assert data["placements"][0].part == "100nF"
    assert data["origin_mm"] == (1.0, 2.0)
    assert data["layer_name"] == "demo"


def test_yamaha_precheck_and_fdx(tmp_path: Path):
    src = tmp_path / "bom.csv"
    src.write_text("位号,规格型号,数量\nC1-C3,100nF,2\nR1,10k,1\n", encoding="utf-8")
    rows = parse_table(src)
    check = precheck_bom(rows)
    assert check["unique"] >= 1
    assert check["mismatch"]
    fdx = write_yamaha_fdx(rows, tmp_path / "lib.fdx")
    text = fdx.read_text(encoding="utf-8")
    assert "$$YAMAHA_FDX" in text
    assert "P,R1" in text or "P,C1" in text


def test_reconcile_exported_coords():
    from gerber_ocr.yamaha import TableRow, reconcile_placements
    from gerber_ocr.match import Placement
    p = Placement("R1", 1.0, 2.0, 0, 2, 1, 1, 1, "geom", pads=[(1, 2, 0.4, 0.4)])
    rows = [TableRow(refdes="R1", x=1.4, y=2.1, rotation=90, part="10k")]
    report = reconcile_placements([p], rows, tol=0.05)
    assert report["matched"] == 1
    assert report["delta"]
    assert abs(p.x - 1.4) < 1e-9
    assert p.part == "10k"
