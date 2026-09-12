from pathlib import Path

import pytest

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
    raw = fdx.read_bytes()
    assert raw.startswith(b"YSFD")
    assert b"$$YAMAHA_FDX" in raw
    assert b"P,R1" in raw or b"P,C1" in raw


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

def test_marks_from_tiles_fill_mark_table():
    from gerber_ocr.packages import TileInfo
    from gerber_ocr.panel import marks_from_tiles
    tiles = [
        TileInfo(0, 1.5, 2.5, 10, 40.0, 0.0),
        TileInfo(1, 41.5, 2.5, 10, 40.0, 0.0),
    ]
    marks = marks_from_tiles(tiles)
    assert marks[0]["x"] == 1.5
    assert marks[1]["x"] == 41.5
    assert marks[2]["name"] == "拼板1"
    assert marks[2]["x"] == 1.5


def test_similar_indices_match_rotated_footprint():
    from gerber_ocr.packages import estimate_rotation, similar_indices
    src = [(0.0, 0.0, 0.8, 0.6), (1.9, 0.0, 0.8, 0.6), (0.95, 1.6, 0.8, 0.6)]
    cx = sum(p[0] for p in src) / 3.0
    cy = sum(p[1] for p in src) / 3.0
    rot = []
    for x, y, w, h in src:
        dx, dy = x - cx, y - cy
        rot.append((cx - dy, cy + dx, h, w))
    other = [(10.0, 10.0, 0.8, 0.6), (12.0, 10.0, 0.8, 0.6)]
    a = _p("U1", 0.9, 0.5, src)
    b = _p("U2", 20.0, 0.5, rot)
    c = _p("R1", 10.0, 10.0, other)
    hits = similar_indices([a, b, c], 0)
    assert 0 in hits and 1 in hits
    assert 2 not in hits
    ang = estimate_rotation(src, rot)
    assert 0 <= ang < 360


def test_image_overlay_mask(tmp_path: Path):
    from PIL import Image
    from gerber_ocr.view_layers import ViewLayer, add_image_layer, compose_view
    import numpy as np
    img = Image.new("L", (32, 24), 255)
    for x in range(8, 20):
        img.putpixel((x, 10), 0)
    path = tmp_path / "silk.png"
    img.save(path)
    layers = [ViewLayer("coord", "coord", "coord", (1, 1, 1), mask=np.zeros((24, 32), dtype=bool))]
    overlay = add_image_layer(layers, path)
    assert overlay.mask.any()
    assert overlay.selectable is False
    rgb = compose_view(layers)
    assert rgb.size == (32, 24)


def test_pos_balls_roundtrip(tmp_path: Path):
    from gerber_ocr.packages import parse_pos_balls, write_pos_balls
    pads = [(0.0, 0.0, 0.45, 0.45), (1.0, 0.5, 0.45, 0.45), (2.0, 1.0, 0.45, 0.45)]
    path = tmp_path / "BGA_88.pos"
    write_pos_balls(pads, path)
    got = parse_pos_balls(path)
    assert len(got) == 3
    assert abs(got[1][0] - 1.0) < 1e-6
    assert abs(got[2][1] - 1.0) < 1e-6


def test_block_copy_extends_only_selection():
    from gerber_ocr.panel import PanelSpec, extend_array
    seed = [_p("R1", 1.0, 2.0, [(1.0, 2.0, 0.4, 0.4)]), _p("C1", 3.0, 2.0, [(3.0, 2.0, 0.5, 0.5)])]
    extra = extend_array(seed, PanelSpec(pitch_x=10, count_x=2, count_y=1))
    assert len(extra) == 4
    copies = extra[2:]
    assert {p.refdes for p in copies} == {"R1_10", "C1_10"} or all("_" in p.refdes for p in copies)


def test_bom_cad_report_and_apply():
    from gerber_ocr.yamaha import TableRow, apply_bom_to_placements, bom_cad_report
    p1 = _p("R1", 1, 2, [(1, 2, 0.4, 0.4)])
    p2 = _p("C9", 3, 4, [(3, 4, 0.5, 0.5)])
    bom = [
        TableRow(refdes="R1", part="10k", extra={"library": "R0603", "物料编码": "304000001"}),
        TableRow(refdes="R2", part="10k"),
    ]
    report = bom_cad_report([p1, p2], bom)
    assert report["matched"] == 1
    assert "C9" in report["cad_only"]
    assert "R2" in report["bom_only"]
    apply_bom_to_placements([p1, p2], bom)
    assert p1.part == "10k"
    assert p1.library == "R0603"
    assert p1.material == "304000001"


def test_pdf_info_reads_pages(tmp_path: Path):
    from gerber_ocr.view_layers import pdf_info
    pdf = tmp_path / "map.pdf"
    pdf.write_bytes(
        b"%PDF-1.1\n"
        b"1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n"
        b"2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj\n"
        b"3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] >>endobj\n"
        b"trailer<< /Root 1 0 R >>\n%%EOF\n"
    )
    info = pdf_info(pdf)
    assert info["pages"] >= 1
    assert info["width_pt"] == 200
    assert info["height_pt"] == 100
    assert info.get("error") == "\u65e0"
    assert info.get("title")


def test_ascii_dwg_named_dxf_parses(tmp_path: Path):
    from gerber_ocr.dxf_io import convert_dwg, parse_dxf, placements_from_dxf
    dxf = tmp_path / "silk.dwg"
    dxf.write_text(
        "0\nSECTION\n2\nENTITIES\n0\nTEXT\n8\n0\n10\n1.5\n20\n2.5\n1\nR12\n0\nENDSEC\n0\nEOF\n",
        encoding="ascii",
    )
    assert convert_dwg(dxf) == dxf
    drawing = parse_dxf(dxf)
    rows = placements_from_dxf(drawing)
    assert any(p.refdes == "R12" for p in rows)


def test_layer_positive_inverts_mask():
    import numpy as np
    from gerber_ocr.view_layers import ViewLayer
    mask = np.zeros((4, 4), dtype=bool)
    mask[1:3, 1:3] = True
    layer = ViewLayer("k", "n", "gerber", (1, 1, 1), mask=mask, positive=True)
    assert int(layer.display_mask().sum()) == 4
    layer.positive = False
    assert int(layer.display_mask().sum()) == 12


def test_user_and_common_library_roundtrip(tmp_path: Path):
    from gerber_ocr.library import LibPart, apply_part, load_db, upsert_part
    from gerber_ocr.match import Placement
    part = LibPart(name="R0603", kind="标准片式元件", feeder="8mm带式", width=0.8, height=1.6, library="R0603", material="304")
    upsert_part(part, "user", tmp_path)
    upsert_part(part, "common", tmp_path)
    user = load_db("user", tmp_path)
    common = load_db("common", tmp_path)
    assert user[0].name == "R0603"
    assert common[0].kind == "标准片式元件"
    p = Placement("R1", 0, 0, 0, 2, 0, 0, 1, "geom")
    apply_part(p, user[0])
    assert p.library == "R0603"
    assert p.width == 0.8


def test_parse_yamaha_fdx_roundtrip(tmp_path: Path):
    from gerber_ocr.yamaha import TableRow, parse_yamaha_fdx, write_yamaha_fdx
    src = [TableRow(refdes="C1", x=1.2, y=3.4, rotation=90, part="100nF", extra={"library": "C0603"})]
    path = write_yamaha_fdx(src, tmp_path / "lib.fdx")
    raw = path.read_bytes()
    assert raw.startswith(b"YSFD")
    assert "COMMON数据库".encode("utf-8") in raw
    rows = parse_yamaha_fdx(path)
    assert rows[0].refdes == "C1"
    assert abs(rows[0].x - 1.2) < 1e-6
    assert rows[0].extra.get("library") == "C0603"


def test_archive_relink_by_filename(tmp_path: Path):
    from gerber_ocr.archive import relink_archive_files
    real = tmp_path / "board" / "a.gtp"
    real.parent.mkdir()
    real.write_text("%FSLAX25Y25*%\nM02*\n", encoding="ascii")
    data = {"files": [str(tmp_path / "missing" / "a.gtp")]}
    missing = relink_archive_files(data, [tmp_path])
    assert missing == []
    assert Path(data["files"][0]).is_file()


@pytest.mark.gerber_data
def test_parse_gerber_cache_returns_same_object():
    from gerber_ocr.gerber import clear_parse_cache, parse_gerber
    from pathlib import Path
    files = sorted(Path("/workspace/111").glob("*.gbx"))
    assert files
    clear_parse_cache()
    a = parse_gerber(files[0])
    b = parse_gerber(files[0])
    assert a is b


def test_detect_tiles_repeating_grid_without_gutter():
    from gerber_ocr.packages import detect_tiles
    pts = []
    for i in range(2):
        for j in range(2):
            for k in range(8):
                pts.append((i * 40.0 + k * 1.0, j * 40.0 + 1.0))
    tiles = detect_tiles(pts, min_count=4)
    assert len(tiles) >= 2


def test_fdx_import_writes_common_db(tmp_path: Path):
    from gerber_ocr.library import load_db
    from gerber_ocr.yamaha import TableRow, parse_yamaha_fdx, write_yamaha_fdx
    src = [TableRow(refdes="R9", x=0, y=0, part="10k", extra={"library": "R0603"})]
    path = write_yamaha_fdx(src, tmp_path / "lib.fdx")
    rows = parse_yamaha_fdx(path)
    assert rows[0].refdes == "R9"
    from gerber_ocr.library import LibPart, upsert_part
    upsert_part(LibPart(name=rows[0].refdes, library="R0603", material=rows[0].part), "common", tmp_path)
    got = load_db("common", tmp_path)
    assert got[0].name == "R9"


def test_shift_rotate_and_next_bga_ball():
    from gerber_ocr.packages import MOVE_STEPS, next_bga_ball, rotate_item, shift_item
    p = _p("R1", 1.0, 2.0, [(1.0, 2.0, 0.4, 0.6)])
    shift_item(p, 0.01, -0.10)
    assert abs(p.x - 1.01) < 1e-9
    assert abs(p.y - 1.90) < 1e-9
    assert abs(p.pads[0][0] - 1.01) < 1e-9
    rotate_item(p, 90)
    assert abs((p.rotation % 360) - 90) < 1e-6
    assert abs(p.pads[0][2] - 0.6) < 1e-9
    ball = next_bga_ball([(0.0, 0.0, 0.45, 0.45)], pitch_x=1.0)
    assert abs(ball[0] - 1.0) < 1e-9
    assert MOVE_STEPS == (0.01, 0.10, 1.00)


def test_front_back_pair_keeps_counts():
    from gerber_ocr.panel import front_back_pair
    rows = [_p("R1", 1.0, 2.0, [(1.0, 2.0, 0.4, 0.4)]), _p("C1", 3.0, 2.0, [(3.0, 2.0, 0.5, 0.5)])]
    front, back = front_back_pair(rows, pitch_x=20.0)
    assert len(front) == 2 and len(back) == 2
    assert back[0].x != front[0].x


def test_viewlayer_offset_and_angle_transform_mask():
    import numpy as np
    from gerber_ocr.view_layers import ViewLayer
    mask = np.zeros((8, 8), dtype=bool)
    mask[2:4, 2:4] = True
    layer = ViewLayer("k", "n", "gerber", (1, 1, 1), mask=mask, offset_x=2)
    shown = layer.display_mask()
    assert bool(shown[2:4, 4:6].all())
    layer.offset_x = 0
    layer.angle = 90
    rotated = layer.display_mask()
    assert int(rotated.sum()) == 4


def test_parse_yamaha_fdx_binary_islands(tmp_path: Path):
    from gerber_ocr.yamaha import parse_yamaha_fdx
    path = tmp_path / "lib.fdx"
    path.write_bytes(b"\x00\xffP,C9,2.5,3.5,0,10k,R0603\x00\x01")
    rows = parse_yamaha_fdx(path)
    assert any(r.refdes == "C9" for r in rows)
    hit = next(r for r in rows if r.refdes == "C9")
    assert abs(hit.x - 2.5) < 1e-9
    assert hit.part == "10k"
    assert hit.extra.get("library") == "R0603"


def test_add_image_layer_accepts_page(tmp_path: Path):
    from PIL import Image
    from gerber_ocr.view_layers import ViewLayer, add_image_layer
    import numpy as np
    img = Image.new("L", (16, 12), 255)
    img.putpixel((4, 4), 0)
    path = tmp_path / "silk.png"
    img.save(path)
    layers = [ViewLayer("coord", "coord", "coord", (1, 1, 1), mask=np.zeros((12, 16), dtype=bool))]
    overlay = add_image_layer(layers, path, page=1)
    assert overlay.selectable is False
    assert overlay.mask is not None

def test_set_machine_fields_and_archive_extra(tmp_path: Path):
    from gerber_ocr.packages import set_machine_fields
    p = _p("U1", 1.0, 2.0, [(1.0, 2.0, 0.4, 0.4)])
    set_machine_fields(p, feeder="8mm", nozzle="CN065", pick_angle="90", speed="80", kind="BGA", line="L3")
    assert p.extra["feeder"] == "8mm"
    assert p.extra["nozzle"] == "CN065"
    assert p.extra["pick_angle"] == "90"
    assert p.extra["speed"] == "80"
    assert p.extra["line"] == "L3"
    assert p.extra["bga_kind"] == "BGA"
    path = dump_archive(tmp_path / "job.kcjson", files=["/tmp/a.gtp"], placements=[p])
    data = load_archive(path)
    got = data["placements"][0]
    assert got.extra["feeder"] == "8mm"
    assert got.extra["nozzle"] == "CN065"




def test_teach_inspect_row_aligns_columns():
    from gerber_ocr.teach import _disp_w, teach_inspect_header, teach_inspect_row, collect_teach_issues
    header = teach_inspect_header()
    row = teach_inspect_row(1, 16, "153QB16", "XY", "1-yg200", "贴装")
    assert header.find("机器") >= 0
    assert _disp_w(header[:header.find("机器")]) == _disp_w(row[:row.find("1-yg200")])
    assert _disp_w(header[:header.find("图样名")]) == _disp_w(row[:row.find("153QB16")])
    p = _p("QB16", 0, 0, [])
    p.library = "153"
    p.extra = {"machine": "1-yg200", "run_mode": "贴装/正式点胶"}
    issues = collect_teach_issues([p])
    assert issues[0][1] == "153QB16"
    assert issues[0][3] == "1-yg200"
    assert issues[0][4] == "贴装"
    assert "因无法继续而未执行" in issues[0][2]


def test_machine_control_defaults_and_archive(tmp_path: Path):
    from gerber_ocr.packages import apply_machine_control, machine_control_values
    p = _p("U1", 1.0, 2.0, [(1.0, 2.0, 0.4, 0.4)])
    vals = machine_control_values()
    assert vals["vacuum_confirm"] == "执行"
    assert vals["pre_pick"] == "不执行"
    assert vals["run_mode"] == "贴装/正式点胶"
    apply_machine_control(p, {"vacuum_confirm": "不执行", "conveyor_y_speed": "标准"})
    assert p.extra["vacuum_confirm"] == "不执行"
    assert p.extra["conveyor_y_speed"] == "标准"
    assert p.extra["pre_pick"] == "不执行"
    path = dump_archive(tmp_path / "job.kcjson", files=["/tmp/a.gtp"], placements=[p])
    data = load_archive(path)
    got = data["placements"][0]
    assert got.extra["vacuum_confirm"] == "不执行"
    assert got.extra["run_mode"] == "贴装/正式点胶"


def test_build_view_layers_progress_sixty_files(tmp_path: Path):
    from gerber_ocr.gerber import clear_parse_cache
    from gerber_ocr.view_layers import build_view_layers
    mini = "%FSLAX25Y25*%\n%MOMM*%\n%ADD10C,1.0*%\nD10*\nX0Y0D03*\nX10000Y10000D03*\nM02*\n"
    files = []
    for i in range(60):
        path = tmp_path / ("L%02d.gbr" % i)
        path.write_text(mini, encoding="ascii")
        files.append(str(path))
    seen = []
    clear_parse_cache()
    import time
    t0 = time.perf_counter()
    layers, origin, ppm = build_view_layers(
        files, dpi=30, progress=lambda i, n, name: seen.append((i, n, name))
    )
    elapsed = time.perf_counter() - t0
    assert elapsed < 2.0, elapsed
    assert len(seen) == 60
    assert seen[0] == (1, 60, "L00.gbr")
    assert seen[-1][0] == 60 and seen[-1][1] == 60
    assert len([L for L in layers if L.kind == "gerber"]) == 60
    assert ppm > 0


def test_layer_snapshot_roundtrip(tmp_path: Path):
    from gerber_ocr.archive import apply_layer_snapshot, layer_snapshot
    from gerber_ocr.view_layers import ViewLayer
    import numpy as np
    layer = ViewLayer("k", "silk.png", "gerber", (1, 1, 1), mask=np.zeros((4, 4), dtype=bool))
    layer.selectable = False
    layer.offset_x = 3.5
    layer.offset_y = -2.0
    layer.angle = 15.0
    snap = layer_snapshot([layer])
    other = ViewLayer("k", "silk.png", "gerber", (1, 1, 1), mask=np.zeros((4, 4), dtype=bool))
    apply_layer_snapshot([other], snap)
    assert other.selectable is False
    assert abs(other.offset_x - 3.5) < 1e-9
    assert abs(other.offset_y + 2.0) < 1e-9
    assert abs(other.angle - 15.0) < 1e-9
    path = dump_archive(
        tmp_path / "job.kcjson",
        files=["/tmp/a.gtp"],
        placements=[_p("R1", 0, 0, [(0, 0, 0.4, 0.4)])],
        layers=snap,
    )
    data = load_archive(path)
    assert data["layers"][0]["offset_x"] == 3.5
    assert data["layers"][0]["selectable"] is False


def test_display_mask_cache_until_offset_changes():
    import numpy as np
    from gerber_ocr.view_layers import ViewLayer
    mask = np.zeros((8, 8), dtype=bool)
    mask[2:4, 2:4] = True
    layer = ViewLayer("k", "n", "gerber", (1, 1, 1), mask=mask, offset_x=1)
    a = layer.display_mask()
    b = layer.display_mask()
    assert a is b
    layer.offset_x = 2
    c = layer.display_mask()
    assert c is not a
    assert bool(c[2:4, 4:6].all())


def test_csv_includes_feeder_nozzle(tmp_path: Path):
    from gerber_ocr.export import CSV_FIELDS, write_csv
    from gerber_ocr.packages import set_machine_fields
    p = _p("U1", 1.0, 2.0, [(1.0, 2.0, 0.4, 0.4)])
    set_machine_fields(p, feeder="8mm", nozzle="CN065")
    extra = dict(getattr(p, "extra", None) or {})
    extra["work_table"] = "A工作台"
    extra["nozzle_type"] = "TYPE-201"
    p.extra = extra
    path = write_csv([p], tmp_path / "out.csv")
    text = path.read_text(encoding="utf-8-sig")
    assert "供料器" in CSV_FIELDS and "吸嘴" in CSV_FIELDS
    assert "工作台" in CSV_FIELDS and "TYPE" in CSV_FIELDS
    assert "8mm" in text and "CN065" in text
    assert "A工作台" in text and "TYPE-201" in text


@pytest.mark.gerber_data
def test_detect_tiles_ds2_single_board_empty():
    from pathlib import Path
    from gerber_ocr.packages import detect_tiles
    from gerber_ocr.pipeline import run_pipeline
    ds2 = run_pipeline(Path("/workspace/DS2L02196A"), do_ocr=False)
    tiles = detect_tiles([(p.x, p.y) for p in ds2.placements])
    assert tiles == []


def test_binary_dwg_uses_sidecar_dxf(tmp_path: Path):
    from gerber_ocr.dxf_io import convert_dwg, find_dwg_sidecar
    dwg = tmp_path / "board.dwg"
    dwg.write_bytes(b"AC1021" + b"\x00" * 80)
    sidecar = tmp_path / "board.dxf"
    sidecar.write_text("0\nSECTION\n2\nENTITIES\n0\nENDSEC\n0\nEOF\n", encoding="ascii")
    assert find_dwg_sidecar(dwg) == sidecar
    assert convert_dwg(dwg) == sidecar


def test_binary_dwg_uses_name_dwg_dxf(tmp_path: Path):
    from gerber_ocr.dxf_io import convert_dwg, find_dwg_sidecar
    dwg = tmp_path / "panel.dwg"
    dwg.write_bytes(b"AC1021" + b"\x00" * 80)
    sidecar = tmp_path / "panel.dwg.dxf"
    sidecar.write_text("0\nSECTION\n2\nENTITIES\n0\nENDSEC\n0\nEOF\n", encoding="ascii")
    assert find_dwg_sidecar(dwg) == sidecar
    assert convert_dwg(dwg) == sidecar


def test_binary_dwg_without_sidecar_raises(tmp_path: Path, monkeypatch):
    import shutil
    from gerber_ocr.dxf_io import convert_dwg, find_dwg_sidecar
    dwg = tmp_path / "alone.dwg"
    dwg.write_bytes(b"AC1021" + b"\x00" * 80)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert find_dwg_sidecar(dwg) is None
    try:
        convert_dwg(dwg)
    except ValueError as exc:
        msg = str(exc)
        assert "DXF" in msg
        assert "\u53e6\u5b58\u4e3a" in msg
    else:
        raise AssertionError("expected ValueError")


def test_reconcile_placements_lists_missing_names():
    from gerber_ocr.yamaha import TableRow, reconcile_placements
    from gerber_ocr.match import Placement
    keep = Placement("R1", 1.0, 2.0, 0, 2, 1, 1, 1, "geom")
    gone = Placement("C9", 3.0, 4.0, 0, 2, 1, 1, 1, "geom")
    rows = [TableRow(refdes="R1", x=1.0, y=2.0, rotation=0, part="10k")]
    report = reconcile_placements([keep, gone], rows, tol=0.05)
    assert report["matched"] == 1
    assert report["missing"] == 1
    assert "C9" in report["missing_names"]
    assert report["ok"] is False


def test_resolve_dwg_uses_picked_dxf(tmp_path: Path, monkeypatch):
    import shutil
    from gerber_ocr.dxf_io import parse_dxf, placements_from_dxf, resolve_dwg
    dwg = tmp_path / "board.dwg"
    dwg.write_bytes(b"AC1021" + b"\x00" * 80)
    dxf = tmp_path / "saved.dxf"
    dxf.write_text(
        "0\nSECTION\n2\nENTITIES\n0\nTEXT\n8\n0\n10\n1.5\n20\n2.5\n1\nR12\n0\nENDSEC\n0\nEOF\n",
        encoding="ascii",
    )
    monkeypatch.setattr(shutil, "which", lambda name: None)
    got = resolve_dwg(dwg, pick_dxf=lambda path, msg: str(dxf))
    assert got == dxf
    drawing = parse_dxf(dwg, pick_dxf=lambda path, msg: str(dxf))
    rows = placements_from_dxf(drawing)
    assert any(p.refdes == "R12" for p in rows)


def test_resolve_dwg_cancel_picker_raises(tmp_path: Path, monkeypatch):
    import shutil
    from gerber_ocr.dxf_io import resolve_dwg
    dwg = tmp_path / "alone.dwg"
    dwg.write_bytes(b"AC1021" + b"\x00" * 80)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    try:
        resolve_dwg(dwg, pick_dxf=lambda path, msg: "")
    except ValueError as exc:
        assert "DXF" in str(exc)
    else:
        raise AssertionError("expected ValueError")

def _flash_gerber(path: Path, pts: list[tuple[float, float]]) -> None:
    lines = ["%FSLAX25Y25*%", "%MOMM*%", "%ADD10C,0.80*%", "D10*"]
    for x, y in pts:
        lines.append(f"X{int(round(x * 1e5))}Y{int(round(y * 1e5))}D03*")
    lines.append("M02*")
    path.write_text("\n".join(lines) + "\n", encoding="ascii")


def test_path_side_and_files_for_side():
    from gerber_ocr.gerber import path_side
    from gerber_ocr.pipeline import files_for_side
    assert path_side("job.gbl") == "back"
    assert path_side("job.gtl") == "front"
    assert path_side("job.gko") == "both"
    assert path_side("bot.dxf") == "back"
    names = ["job.gtl", "job.gbl", "job.gko"]
    assert [Path(f).name for f in files_for_side(names, "front")] == ["job.gtl", "job.gko"]
    assert [Path(f).name for f in files_for_side(names, "back")] == ["job.gbl", "job.gko"]


def test_pipeline_splits_gbl_off_front(tmp_path: Path):
    from gerber_ocr.pipeline import run_pipeline
    gtl = tmp_path / "job.gtl"
    gbl = tmp_path / "job.gbl"
    _flash_gerber(gtl, [(1.0, 1.0), (2.2, 1.0)])
    _flash_gerber(gbl, [(1.0, 8.0), (2.2, 8.0), (20.0, 8.0), (21.2, 8.0)])
    front = run_pipeline([str(gtl), str(gbl)], do_ocr=False)
    assert front.side == "front"
    assert len(front.placements) == 1
    assert front.placements[0].pad_count == 2
    assert any(Path(f).name == "job.gbl" for f in front.all_files)
    assert any("独立识别" in n for n in front.notes)
    back = run_pipeline([str(gtl), str(gbl)], do_ocr=False, side="back")
    assert back.side == "back"
    assert len(back.placements) == 2
    assert {p.pad_count for p in back.placements} == {2}


def test_bga_ball_name_jedec():
    from gerber_ocr.packages import bga_ball_label, bga_ball_name, bga_from_pads
    assert bga_ball_name(0, 0) == "A1"
    assert bga_ball_name(1, 2) == "B3"
    pads = [(i * 1.0, j * 1.0, 0.4, 0.4) for j in range(2) for i in range(3)]
    grid = bga_from_pads(pads, min_balls=4)
    assert grid is not None
    assert bga_ball_label(0.0, 0.0, grid) == "A1"
    assert bga_ball_label(2.0, 1.0, grid) == "B3"

def test_ysup_placement_line_matches_demo():
    from gerber_ocr.yamaha import ysup_placement_line
    p = _p("QB16", 5.86, 156.56, [(5.86, 156.56, 0.5, 0.5)])
    p.rotation = 33.0
    p.library = "153"
    p.material = "311_000006"
    p.extra = {"machine": "1-yg200"}
    line = ysup_placement_line(16, p, current=True)
    assert line.startswith("17 *17 ")
    assert "5.860" in line and "156.560" in line
    assert "33.000" in line
    assert "1-yg200" in line
    assert "153" in line
    assert "311_000006" in line
    assert "A\u5de5\u4f5c\u53f0" in line
    assert "TYPE-201" in line
    plain = ysup_placement_line(13, p, current=False)
    assert plain.startswith("14 14 ")
    assert "*" not in plain.split()[1]
    p.extra["work_table"] = "B\u5de5\u4f5c\u53f0"
    p.extra["nozzle_type"] = "TYPE-204"
    other = ysup_placement_line(16, p, current=True)
    assert "B\u5de5\u4f5c\u53f0" in other
    assert "TYPE-204" in other
    assert "A\u5de5\u4f5c\u53f0" not in other
    p.extra["work_table"] = "A\u5de5\u4f5c\u53f0"
    assert "B\u5de5\u4f5c\u53f0" in ysup_placement_line(0, p, back=True)
    assert "A\u5de5\u4f5c\u53f0" in ysup_placement_line(0, p, back=False)


def test_lib_row_text_has_feeder_and_kind():
    from gerber_ocr.library import LibPart, lib_row_text
    part = LibPart(
        name="1nF",
        kind="\u6807\u51c6\u7247\u5f0f\u5143\u4ef6",
        feeder="8mm\u5e26\u5f0f",
        width=0.75,
        height=1.5,
        library="1001",
    )
    text = lib_row_text(part)
    assert text.startswith("1001 ")
    assert "1nF" in text
    assert "0.750" in text and "1.500" in text


def test_ysup_line_path_matches_demo():
    from gerber_ocr.yamaha import ysup_line_name, ysup_line_path
    caption = ysup_line_path("\u751f\u4ea7\u7ebf3")
    assert caption == "\u751f\u4ea7\u7ebf3-3-C:\\YSUPLine3-555"
    assert caption.startswith("\u751f\u4ea7\u7ebf3-3-")
    assert "YSUPLine3-555" in caption
    assert ysup_line_name(caption) == "\u751f\u4ea7\u7ebf3"
    assert ysup_line_path(caption) == caption


def test_parse_yamaha_fdx_device_library_rows(tmp_path: Path):
    from gerber_ocr.library import part_from_fdx_row
    from gerber_ocr.yamaha import parse_yamaha_fdx
    path = tmp_path / "common.fdx"
    path.write_text(
        "\n".join(
            [
                "$$YAMAHA_FDX",
                "# COMMON\u6570\u636e\u5e93",
                "19 C1812 4.600 3.000 0.600",
                "22 305000040 1nF10%50V0603 1.500 0.750 0.800",
                "L,255,BGA,\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668,\u5012\u88c5\u82af\u7247,3.500,3.500",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    rows = parse_yamaha_fdx(path)
    by_part = {r.part: r for r in rows}
    assert "C1812" in by_part
    assert abs(by_part["C1812"].extra["width"] - 4.6) < 1e-9
    hit = next(r for r in rows if "1nF" in (r.part or ""))
    assert hit.extra.get("library") == "305000040"
    assert abs(float(hit.extra["height"]) - 0.75) < 1e-9
    bga = next(r for r in rows if r.part == "BGA")
    assert bga.extra.get("feeder") == "\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668"
    part = part_from_fdx_row(hit)
    assert part.library == "305000040"
    assert part.width == 1.5


def test_write_yamaha_fdx_keeps_feeder_size(tmp_path: Path):
    from gerber_ocr.yamaha import TableRow, parse_yamaha_fdx, write_yamaha_fdx
    src = [
        TableRow(
            refdes="C1",
            x=1.2,
            y=3.4,
            rotation=90,
            part="100nF",
            extra={
                "library": "305000040",
                "feeder": "8mm\u5e26\u5f0f",
                "kind": "\u6807\u51c6\u7247\u5f0f\u5143\u4ef6",
                "width": 0.75,
                "height": 1.5,
            },
        )
    ]
    path = write_yamaha_fdx(src, tmp_path / "lib.fdx")
    raw = path.read_bytes()
    assert raw.startswith(b"YSFD")
    assert b"$$YAMAHA_FDX" in raw
    assert "8mm\u5e26\u5f0f".encode("utf-8") in raw
    rows = parse_yamaha_fdx(path)
    assert rows[0].refdes == "C1"
    assert rows[0].extra.get("feeder") == "8mm\u5e26\u5f0f"
    assert rows[0].extra.get("library") == "305000040"
    assert abs(float(rows[0].extra["width"]) - 0.75) < 1e-9
    assert abs(float(rows[0].extra["height"]) - 1.5) < 1e-9


def test_invert_pick_angle_flips_180():
    from gerber_ocr.packages import invert_machine_settings, invert_pick_angle
    assert invert_pick_angle(0) == 180.0
    assert invert_pick_angle(33) == 213.0
    assert invert_pick_angle("180") == 0.0
    p = _p("U1", 1.0, 2.0, [(1.0, 2.0, 0.4, 0.4)])
    p.extra = {"pick_angle": "90.000"}
    invert_machine_settings(p)
    assert p.extra["pick_angle"] == "270.000"
    assert p.extra["reverse"] == "1"


def test_common_db_defaults_when_missing(tmp_path: Path):
    from gerber_ocr.library import load_db
    parts = load_db("common", tmp_path, fill_defaults=True)
    names = [p.name for p in parts]
    assert any("1nF" in n for n in names)
    assert any(p.library == "305000040" for p in parts)
    assert any(p.kind == "\u5012\u88c5\u82af\u7247" for p in parts)


def test_run_pipeline_uses_preparsed_layers(tmp_path: Path):
    from gerber_ocr.gerber import parse_gerber
    from gerber_ocr import pipeline as pl

    mini = "%FSLAX25Y25*%\n%MOMM*%\n%ADD10C,1.0*%\nD10*\nX0Y0D03*\nX10000Y10000D03*\nM02*\n"
    path = tmp_path / "silk.gto"
    path.write_text(mini, encoding="ascii")
    parsed = parse_gerber(path)
    calls = []
    real = pl.parse_gerber

    def boom(p):
        calls.append(str(p))
        raise AssertionError("should reuse parsed layer")

    pl.parse_gerber = boom
    try:
        result = pl.run_pipeline([str(path)], do_ocr=False, parsed={str(path): parsed})
        assert result.silk
        assert result.silk[0] is parsed
        assert calls == []
    finally:
        pl.parse_gerber = real


def test_merge_done_text_matches_demo():
    from gerber_ocr.yamaha import merge_done_text
    text = merge_done_text(
        {"bom": 163, "cad": 824, "matched": 785, "bom_only": ["R2"], "cad_only": ["C%d" % i for i in range(39)]}
    )
    assert "BOM\u7ec4163|CAD824\u884c \u5339\u914d785|BOM\u72ec\u67091 CAD\u72ec\u670939" in text
    assert "\u5408\u5e76\u5b8c\u6210\uff1a\u5339\u914d785|BOM\u72ec\u67091CAD\u72ec\u670939" in text



def test_write_yamaha_fdx_binary_container_roundtrip(tmp_path: Path):
    from gerber_ocr.yamaha import TableRow, parse_yamaha_fdx, write_yamaha_fdx
    src = [TableRow(refdes="R2", x=4.0, y=5.0, rotation=180, part="10k", extra={"library": "R0603"})]
    path = write_yamaha_fdx(src, tmp_path / "bin.fdx")
    raw = path.read_bytes()
    assert raw.startswith(b"YSFD")
    assert b"\x00" in raw[:24]
    assert b"\xff" in raw[:40]
    try:
        raw.decode("utf-8")
        raise AssertionError("binary fdx should not be plain utf-8 text")
    except UnicodeDecodeError:
        pass
    rows = parse_yamaha_fdx(path)
    assert rows[0].refdes == "R2"
    assert abs(rows[0].x - 4.0) < 1e-9
    assert rows[0].extra.get("library") == "R0603"


def test_copy_and_set_writes_library_then_applies(tmp_path: Path):
    from gerber_ocr.library import LibPart, copy_and_set, load_db
    from gerber_ocr.match import Placement

    seed = LibPart(
        name="BGA",
        kind="\u5012\u88c5\u82af\u7247",
        feeder="\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668",
        width=3.5,
        height=3.5,
        library="255",
        material="BGA",
    )
    p = Placement("U1", 0, 0, 0, 8, 4.25, 4.25, 1, "geom")
    p.pads = [(0.0, 0.0, 0.4, 0.4), (1.0, 0.0, 0.4, 0.4)]
    out = copy_and_set(p, seed, "common", tmp_path, kind="BGA", feeder="\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668", pads=p.pads)
    rows = load_db("common", tmp_path)
    hit = next(r for r in rows if r.name == "BGA")
    assert abs(hit.width - 4.25) < 1e-6
    assert abs(hit.height - 4.25) < 1e-6
    assert hit.library == "255"
    assert abs(p.width - 4.25) < 1e-6
    assert p.library == "255"
    assert out.extra.get("pads")


def test_apply_taught_angle_turns_pads_to_seed():
    from gerber_ocr.packages import apply_taught_angle, estimate_rotation
    src_pads = [(0.0, 0.0, 0.5, 0.4), (3.0, 0.0, 0.5, 0.4), (0.0, 1.2, 0.5, 0.4), (4.5, 0.4, 0.5, 0.4)]
    cx = sum(p[0] for p in src_pads) / 4.0
    cy = sum(p[1] for p in src_pads) / 4.0
    ox, oy = 12.0, 4.0
    dst_pads = []
    for x, y, w, h in src_pads:
        dx, dy = x - cx, y - cy
        dst_pads.append((ox - dy, oy + dx, h, w))
    seed = _p("U1", cx, cy, list(src_pads))
    seed.rotation = 33.0
    other = _p("U2", ox, oy, dst_pads)
    before = list(other.pads)
    apply_taught_angle(seed, other)
    assert abs(other.rotation - 33.0) < 1e-6
    assert other.pads != before
    rel = estimate_rotation(seed.pads, other.pads)
    folded = min(rel % 360.0, 360.0 - (rel % 360.0))
    assert folded < 8.0
    seed_vec = sorted((round(p[0] - seed.x, 3), round(p[1] - seed.y, 3)) for p in seed.pads)
    other_vec = sorted((round(p[0] - other.x, 3), round(p[1] - other.y, 3)) for p in other.pads)
    assert seed_vec == other_vec


def test_ysup_count_line_matches_demo():
    from gerber_ocr.yamaha import ysup_count_line
    rows = [_p("R1", 1.0, 2.0, [(1.0, 2.0, 0.4, 0.4)]) for _ in range(3)]
    rows[0].extra = {"machine": "1-yg200"}
    text = ysup_count_line(rows)
    assert text == "\u673a\u5668" + "1-yg200" + "\u8d34\u88c5\u70b9\u6570[3]\u5408\u8ba1\u70b9\u6570[3]"
    fewer = ysup_count_line(rows, placed=1)
    assert "\u8d34\u88c5\u70b9\u6570[1]" in fewer
    assert "\u5408\u8ba1\u70b9\u6570[3]" in fewer


def test_merge_result_lines_have_xy_and_status():
    from gerber_ocr.yamaha import TableRow, bom_cad_report, merge_result_lines
    cad = [TableRow(refdes="R1", x=97.75, y=125.17, rotation=180, part="10k")]
    bom = [TableRow(refdes="R2", part="1k")]
    report = bom_cad_report(cad, bom)
    lines = merge_result_lines(cad, report)
    assert any("R1" in s and "97.75" in s and "125.17" in s and "180" in s and "CAD\u6709/BOM\u65e0" in s for s in lines)
    assert any("R2" in s and "BOM\u6709/CAD\u65e0" in s for s in lines)

def test_ysfd_grid_roundtrip_without_text_island(tmp_path: Path):
    from gerber_ocr.yamaha import TableRow, YSFD_MAGIC, YSFD_REC, parse_yamaha_fdx, write_yamaha_fdx, _parse_ysfd_grid
    src = [
        TableRow(
            refdes="C1",
            x=1.25,
            y=3.5,
            rotation=90,
            part="100nF",
            extra={"library": "305000040", "feeder": "8mm", "kind": "chip", "width": 0.75, "height": 1.5},
        )
    ]
    path = write_yamaha_fdx(src, tmp_path / "grid.fdx")
    raw = path.read_bytes()
    assert raw.startswith(YSFD_MAGIC)
    assert raw[12:14] == b"\x1a\xff"
    grid_only = tmp_path / "grid_only.fdx"
    recs = _parse_ysfd_grid(raw)
    assert recs and recs[0].refdes == "C1"
    header_len = 14
    blob = raw[: header_len + YSFD_REC]
    grid_only.write_bytes(blob)
    rows = parse_yamaha_fdx(grid_only)
    assert rows[0].refdes == "C1"
    assert abs(rows[0].x - 1.25) < 1e-9
    assert rows[0].extra.get("library") == "305000040"
    assert rows[0].extra.get("feeder") == "8mm"
    assert abs(float(rows[0].extra["width"]) - 0.75) < 1e-9


def test_yamaha_cad_lines_have_p_records():
    from gerber_ocr.yamaha import TableRow, yamaha_cad_lines, yamaha_bom_lines
    rows = [TableRow(refdes="R1", x=97.75, y=125.17, rotation=180, part="10k")]
    lines = yamaha_cad_lines(rows)
    assert lines[0].startswith("1 P,R1,97.7500,125.1700,180.000,10k")
    bom = yamaha_bom_lines(rows)
    assert "R1" in bom[0] and "10k" in bom[0]


def test_bench_expand_and_time_sixty(tmp_path: Path):
    from gerber_ocr.bench import expand_to_n, iter_gerbers, time_parse

    seed = tmp_path / "seed.gbx"
    seed.write_text("%FSLAX25Y25*%\n%MOMM*%\nM02*%\n", encoding="ascii")
    files = expand_to_n([seed], 60, tmp_path / "work")
    assert len(files) == 60
    assert len({p.resolve() for p in files}) == 60
    report = time_parse(files)
    assert report["n"] == 60
    assert report["elapsed"] >= 0
    assert len(report["per_file"]) == 60
    ds2 = Path("/workspace/DS2L02196A")
    lv = Path("/workspace/111")
    if not ds2.is_dir() or not lv.is_dir():
        return
    boards = iter_gerbers(ds2) + iter_gerbers(lv)
    names = {p.name for p in boards}
    assert any("GBR" in n or "gbx" in n.lower() for n in names)


def test_lib_table_values_and_default_chip_feeders():
    from gerber_ocr.library import (
        FEEDER_TYPES,
        LIB_TABLE_COLUMNS,
        default_common_parts,
        lib_table_values,
    )
    assert "8mm\u5e26\u5f0f" in FEEDER_TYPES
    assert "\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668" in FEEDER_TYPES
    assert "\u5e8f\u53f7" in LIB_TABLE_COLUMNS
    assert "\u5e93\u53f7\u7801" in LIB_TABLE_COLUMNS
    assert "\u4f9b\u6599\u5668" in LIB_TABLE_COLUMNS
    assert "\u5143\u4ef6\u7c7b\u522b" in LIB_TABLE_COLUMNS
    parts = default_common_parts()
    by_lib = {p.library: p for p in parts}
    assert by_lib["502"].name == "R0805"
    assert by_lib["503"].name == "R1206"
    assert by_lib["504"].name == "R1210"
    assert by_lib["505"].name == "R1806"
    bga = next(p for p in parts if p.name == "BGA")
    vals = lib_table_values(bga, 9)
    assert vals[0] == "10"
    assert vals[1] == "255"
    assert vals[3] == "\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668"
    assert vals[4] == "\u5012\u88c5\u82af\u7247"
    assert vals[5] == "3.500"
    assert vals[6] == "3.500"


def test_set_lib_cell_changes_feeder_and_kind():
    from gerber_ocr.library import default_common_parts, lib_table_values, set_lib_cell
    parts = default_common_parts()
    p = parts[0]
    set_lib_cell(p, "feeder", "\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668")
    set_lib_cell(p, "kind", "\u5012\u88c5\u82af\u7247")
    set_lib_cell(p, "library", "999")
    set_lib_cell(p, "w", "1.25")
    assert p.feeder == "\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668"
    assert p.kind == "\u5012\u88c5\u82af\u7247"
    assert p.library == "999"
    assert abs(p.width - 1.25) < 1e-6
    vals = lib_table_values(p, 0)
    assert "\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668" in vals
    assert "\u5012\u88c5\u82af\u7247" in vals


def test_feeder_catalog_persists_custom_names(tmp_path: Path):
    from gerber_ocr.library import (
        FEEDER_TYPES,
        add_feeder_type,
        catalog_path,
        load_feeder_types,
        load_part_kinds,
        remove_feeder_type,
        save_part_kinds,
    )

    assert load_feeder_types(tmp_path) == tuple(FEEDER_TYPES)
    extra = "44mm" + "\u5e26\u5f0f"
    names = add_feeder_type(extra, tmp_path)
    assert extra in names
    for d in FEEDER_TYPES:
        assert d in names
    assert catalog_path(tmp_path).is_file()
    assert extra in load_feeder_types(tmp_path)
    leftover = remove_feeder_type(FEEDER_TYPES[0], tmp_path)
    assert FEEDER_TYPES[0] not in leftover
    assert extra in leftover
    again = load_feeder_types(tmp_path)
    assert FEEDER_TYPES[0] not in again
    assert extra in again
    kinds = save_part_kinds(list(load_part_kinds(tmp_path)) + ["QFN"], tmp_path)
    assert catalog_path(tmp_path).is_file()
    from gerber_ocr.library import load_part_kinds as _load_k
    assert "QFN" in _load_k(tmp_path)
    assert extra in load_feeder_types(tmp_path)

def test_full_ysup_lib_editor_stays_out_of_scope():
    from gerber_ocr.library import FULL_YSUP_LIB_EDITOR
    assert FULL_YSUP_LIB_EDITOR is False
    from pathlib import Path
    from gerber_ocr import library
    phrase = "\u4e0d\u9700\u8981\u5b8c\u6574 YSUP \u5143\u4ef6\u5e93\u7f16\u8f91\u5668"
    assert phrase in Path(library.__file__).read_text(encoding="utf-8")
    cs = "".join(q.read_text(encoding="utf-8") for q in (Path(__file__).resolve().parents[1] / "desktop_win").glob("*.cs"))
    assert "tkinter" not in cs.lower()
    readme = Path(__file__).resolve().parents[1] / "README.md"
    assert phrase in readme.read_text(encoding="utf-8")
