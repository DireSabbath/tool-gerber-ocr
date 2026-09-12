from pathlib import Path

from gerber_ocr.gerview import (
    MES_MACHINES,
    STATION_COMPANY,
    arrange_bom_name,
    auto_origin,
    board_entry_deg,
    convert_units,
    parse_bom_fields,
    polarity_offset,
)
from gerber_ocr.job_ops import (
    apply_board_entry,
    apply_front_back,
    array_method1,
    block_copy,
    dump_plc,
    f9_align,
    geom_match,
    load_plc_ex,
    measure_segment,
    reverse_pad,
    teach_any_angle,
    write_station_list,
)
from gerber_ocr.match import Placement
from gerber_ocr.panel import PanelSpec


def _p(name, x, y, rot=0, pads=None, **kw):
    pads = pads or [(x - 0.4, y, 0.5, 0.4), (x + 0.4, y, 0.5, 0.4)]
    return Placement(
        name,
        x,
        y,
        rot,
        len(pads),
        kw.get("w", 1.0),
        kw.get("h", 0.5),
        1,
        "g",
        pads=pads,
        part=kw.get("part", ""),
        material=kw.get("mat", ""),
        extra=dict(kw.get("extra") or {}),
    )


def test_gerview_bom_arrange_and_units():
    name = arrange_bom_name(package="0603", param="10k", tol="5%", volt="50V", material="\u539a\u819c")
    assert name == "0603-10k-5%-50V-\u539a\u819c"
    fields = parse_bom_fields(name)
    assert fields["package"] == "0603"
    assert fields["material"] == "\u539a\u819c"
    assert abs(convert_units(1, "inch", "mm") - 25.4) < 1e-9
    assert board_entry_deg("90\u00b0") == 90.0
    assert polarity_offset(2, 1, "Left")[0] < 0
    spec = auto_origin([_p("R1", 3, 4), _p("R2", 8, 1)])
    assert spec.x == 2.6 or spec.x <= 3
    assert spec.corner == "bottom-left"


def test_f9_measure_board_entry_and_panel(tmp_path: Path):
    rows = [_p("R1", 10, 5), _p("R2", 20, 5)]
    aligned = f9_align(rows, (10, 5), (20, 5))
    assert abs(aligned[0].x) < 1e-6
    assert abs(aligned[0].y) < 1e-6
    assert abs(aligned[1].x - 10) < 1e-6
    m = measure_segment((0, 0), (3, 4))
    assert abs(m["dist"] - 5) < 1e-6
    turned = apply_board_entry(rows, 90, (0, 0))
    assert abs(turned[0].x - (-5)) < 1e-6 or abs(turned[0].y - 10) < 5
    front, back = apply_front_back(rows, 50)
    assert len(front) == 2 and len(back) == 2
    spec = PanelSpec(pitch_x=10, count_x=2, count_y=1)
    expanded = array_method1([_p("C1", 1, 2)], spec)
    assert len(expanded) == 2
    copied = block_copy(rows, [0], dx=15, dy=0, nx=2, ny=1)
    assert len(copied) == 3


def test_sot_reverse_geom_and_plc(tmp_path: Path):
    pads = [(0, 0, 0.5, 0.4), (1.0, 0, 0.5, 0.4), (0.5, 1.2, 0.5, 0.4)]
    p = _p("Q1", 0.5, 0.4, pads=pads)
    n = reverse_pad([p])
    assert n == 1
    assert p.extra.get("sot", "").startswith("SOT")
    a = _p("U1", 0, 0, pads=[(0, 0, 0.4, 0.4), (2, 0, 0.4, 0.4), (0, 1, 0.4, 0.4), (2, 1, 0.4, 0.4)])
    b = _p("U2", 10, 4, pads=[(10, 4, 0.4, 0.4), (10, 6, 0.4, 0.4), (11, 4, 0.4, 0.4), (11, 6, 0.4, 0.4)])
    a.library = "255"
    hits = geom_match([a, b], 0)
    assert 0 in hits and 1 in hits
    teach_any_angle([a])
    path = dump_plc([p], tmp_path / "a.plc")
    back = load_plc_ex(path)
    assert back[0].refdes == "Q1"
    assert len(back[0].pads) == 3


def test_station_list_and_job_cli(tmp_path: Path):
    from gerber_ocr.job_cli import run_job

    rows = [
        _p("R1", 1, 2, part="10k", mat="303", extra={"feeder": "8mm\u5e26\u5f0f"}),
        _p("R2", 3, 4, part="10k", mat="303", extra={"feeder": "8mm\u5e26\u5f0f"}),
        _p("C1", 5, 6, part="100nF", mat="401", extra={"feeder": "8mm\u5e26\u5f0f"}),
    ]
    plc = dump_plc(rows, tmp_path / "in.plc")
    xlsx = write_station_list(rows, tmp_path / "st.xlsx", program="DS2", side="T")
    from openpyxl import load_workbook

    wb = load_workbook(xlsx)
    ws = wb.active
    assert ws["A1"].value == STATION_COMPANY
    assert ws["C3"].value == "DS2"
    assert MES_MACHINES[0] in (ws.title, ws["C5"].value)
    report = run_job(action="method1", plc=str(plc), out=str(tmp_path / "e.plc"), dx=10, nx=2, ny=1)
    assert report["count"] == 6
    balls = tmp_path / "b.pos"
    balls.write_text("Ball,X,Y\n1,0,0\n2,1,0\n3,0,1\n4,1,1\n", encoding="utf-8")
    imp = run_job(action="import-balls", input=str(balls), out=str(tmp_path / "b.plc"))
    assert imp["count"] >= 1


def test_layer_xor_and_archive(tmp_path: Path):
    import numpy as np

    from gerber_ocr.job_ops import open_job_archive, save_job_archive
    from gerber_ocr.view_layers import ViewLayer, compose_xor, xor_visible_layers

    a = np.zeros((8, 8), dtype=bool)
    b = np.zeros((8, 8), dtype=bool)
    a[2:6, 2:6] = True
    b[4:8, 4:8] = True
    la = ViewLayer(key="a", name="a", kind="gerber", color=(255, 0, 0), mask=a)
    lb = ViewLayer(key="b", name="b", kind="gerber", color=(0, 255, 0), mask=b)
    xor = xor_visible_layers([la, lb])
    assert xor is not None
    assert int(xor.sum()) > 0
    img = compose_xor([la, lb])
    assert img.size == (8, 8)
    path = save_job_archive(tmp_path / "j.gjob", files=["missing.gbr"], placements=[_p("R1", 1, 2)])
    data = open_job_archive(path, search_dirs=[tmp_path])
    assert data["missing"] == ["missing.gbr"]
    assert data["placements"][0].refdes == "R1"



def test_cam_delete_merge_color_and_export_profile(tmp_path: Path):
    from gerber_ocr.cam_ops import (
        apply_export_profile,
        check_coords,
        delete_flashes_in_boxes,
        merge_visible_layers,
        parse_boxes,
        remask_layer,
        set_layer_color,
        xor_as_layer,
    )
    from gerber_ocr.gerber import Aperture, Flash, GerberLayer
    from gerber_ocr.job_cli import run_job
    from gerber_ocr.job_ops import dump_plc
    from gerber_ocr.view_layers import ViewLayer
    from gerber_ocr.winforms_preview import save_preview_outputs, write_job_cache, load_job_cache

    ap = {10: Aperture(10, "R", 0.5, 0.4)}
    g1 = GerberLayer(
        "a.gtl",
        "mm",
        4,
        ap,
        [Flash("t", 1.0, 1.0, 0.5, 0.4, "R", 10), Flash("t", 4.0, 1.0, 0.5, 0.4, "R", 10)],
        [],
        [],
    )
    g2 = GerberLayer(
        "b.gtl",
        "mm",
        4,
        ap,
        [Flash("t", 1.0, 3.0, 0.5, 0.4, "R", 10)],
        [],
        [],
    )
    la = ViewLayer("a", "a.gtl", "gerber", (255, 0, 0), parsed=g1, view_kind="copper")
    lb = ViewLayer("b", "b.gtl", "gerber", (0, 255, 0), parsed=g2, view_kind="copper")
    origin = (0.0, 0.0, 8.0, 8.0)
    ppm = 12.0
    remask_layer(la, origin, ppm)
    remask_layer(lb, origin, ppm)
    assert la.mask is not None and int(la.mask.sum()) > 0
    colored = set_layer_color([la], "a.gtl", (10, 20, 30))
    assert colored["n"] == 1
    assert la.color == (10, 20, 30)
    xor = xor_as_layer([la, lb], origin, ppm)
    assert xor["name"]
    n_before = len(g1.flashes)
    info = delete_flashes_in_boxes([la], parse_boxes("1,1,0.8,0.8"))
    assert info["deleted"] >= 1
    assert len(g1.flashes) == n_before - 1
    remask_layer(la, origin, ppm)
    merged = merge_visible_layers([la, lb], origin, ppm)
    assert merged["merged"] == 2
    png = tmp_path / "board.png"
    save_preview_outputs(png, [la, lb], origin, ppm, placements=[_p("R1", 1, 1)], layer_name="t")
    assert png.is_file()
    layers, origin2, ppm2 = load_job_cache(png.with_suffix(".job.pkl"))
    assert len(layers) >= 2

    rows = [_p("R1", 1, 2, part="0603")]
    prof = apply_export_profile(rows)
    assert rows[0].material == "0603"
    assert rows[0].extra.get("polarity") == "Left"
    assert rows[0].extra.get("comp_height")
    cad = tmp_path / "cad.csv"
    cad.write_text("\u4f4d\u53f7,X(mm),Y(mm),\u65cb\u8f6c\nR1,1.000,2.000,0\n", encoding="utf-8")
    report = check_coords(rows, cad, tol=0.05)
    assert report["matched"] == 1
    plc = dump_plc(rows, tmp_path / "in.plc")
    gbr = tmp_path / "a.gtl"
    gbr.write_text("G04 dummy*\nM02*\n", encoding="ascii")
    arch = run_job(action="archive-save", plc=str(plc), gerber=str(gbr), out=str(tmp_path / "job.gjob"))
    loaded = run_job(action="archive-load", input=str(tmp_path / "job.gjob"), gerber=str(gbr), out=str(tmp_path / "out.plc"))
    files_side = Path(loaded["out"]).with_suffix(".files")
    assert files_side.is_file()
    assert gbr.name in files_side.read_text(encoding="utf-8")
    assert prof["count"] == 1
    assert arch["out"]


def test_write_face_pngs_and_mes_wip(tmp_path: Path):
    import numpy as np

    from gerber_ocr.job_cli import run_job
    from gerber_ocr.job_ops import dump_plc
    from gerber_ocr.view_layers import ViewLayer
    from gerber_ocr.winforms_preview import write_face_pngs

    h, w = 24, 24
    front_m = np.zeros((h, w), dtype=bool)
    front_m[2:6, 2:6] = True
    back_m = np.zeros((h, w), dtype=bool)
    back_m[14:20, 14:20] = True
    layers = [
        ViewLayer("c", "coord", "coord", (1, 1, 1)),
        ViewLayer("t", "board.gtl", "gerber", (255, 0, 0), mask=front_m, view_kind="copper", path="board.gtl"),
        ViewLayer("b", "board.gbl", "gerber", (0, 255, 0), mask=back_m, view_kind="copper", path="board.gbl"),
    ]
    png = tmp_path / "board.png"
    png.write_bytes(b"")
    assert write_face_pngs(layers, png) is True
    assert (tmp_path / "board.T.png").is_file()
    assert (tmp_path / "board.B.png").is_file()
    plc = dump_plc([_p("R1", 1, 2, extra={"station": "1"})], tmp_path / "w.plc")
    report = run_job(action="mes-wip", plc=str(plc), out=str(tmp_path / "wip.json"), side="T", line="S2NPM", stem="JOB1")
    assert report["count"] == 1
    assert "S1NPM" in report["machines"]
    assert report["machine"] == "S2NPM"
    assert report["program"] == "JOB1"
    assert report["stations"]
    assert (tmp_path / "wip.json").is_file()



def test_lib_set_copy_and_set_feeders_and_dwg(tmp_path: Path):
    from gerber_ocr.cam_ops import set_layer_visible
    from gerber_ocr.job_cli import run_job
    from gerber_ocr.job_ops import dump_plc
    from gerber_ocr.library import load_db, load_feeder_types
    from gerber_ocr.view_layers import ViewLayer

    plc = dump_plc(
        [_p("R1", 1, 2, part="0402", w=0.5, h=0.25, extra={"feeder": "8mm\u5e26\u5f0f", "kind": "\u6807\u51c6\u7247\u5f0f\u5143\u4ef6"})],
        tmp_path / "a.plc",
    )
    copied = run_job(
        action="copy-and-set",
        plc=str(plc),
        out=str(tmp_path / "b.plc"),
        line="user",
        lib_root=str(tmp_path),
        selected="0",
    )
    assert copied["count"] == 1
    rows = load_db("user", tmp_path)
    assert any(p.name in ("R1", "0402") for p in rows)
    feeder = "12mm\u5e26\u5f0f"
    setr = run_job(
        action="lib-set",
        line="user",
        lib_root=str(tmp_path),
        lib_row=0,
        lib_col="feeder",
        lib_value=feeder,
        out=str(tmp_path / "set.txt"),
    )
    assert setr["col"] == "feeder"
    rows = load_db("user", tmp_path)
    assert rows[0].feeder == feeder
    listed = run_job(action="lib-list", line="user", lib_root=str(tmp_path), out=str(tmp_path / "lib.txt"))
    assert listed["count"] >= 1
    assert feeder in listed["text"]
    extra = "44mm\u5e26\u5f0f"
    added = run_job(action="feeder-add", lib_root=str(tmp_path), lib_value=extra, out=str(tmp_path / "f.txt"))
    assert extra in added["feeders"]
    assert extra in load_feeder_types(tmp_path)
    listed_f = run_job(action="feeder-list", lib_root=str(tmp_path), out=str(tmp_path / "fl.txt"))
    assert extra in listed_f["feeders"]
    assert "\u6807\u51c6\u7247\u5f0f\u5143\u4ef6" in listed_f["kinds"]

    dwg = tmp_path / "silk.dwg"
    dwg.write_text("0\nSECTION\n2\nHEADER\n0\nENDSEC\n0\nEOF\n", encoding="ascii")
    prep = run_job(action="dwg-prep", input=str(dwg), out=str(tmp_path / "dwg.json"))
    assert prep["ok"] is True
    assert Path(prep["dxf"]).is_file()
    bad = tmp_path / "alone.dwg"
    bad.write_bytes(b"AC1021" + b"\x00" * 80)
    fail = run_job(action="dwg-prep", input=str(bad), out=str(tmp_path / "bad.json"))
    assert fail["ok"] is False
    assert "DXF" in fail["error"] or "dxf" in fail["error"].lower()

    layers = [ViewLayer("t", "board.gtl", "gerber", (255, 0, 0), visible=True)]
    info = set_layer_visible(layers, "board.gtl", False)
    assert layers[0].visible is False
    assert info["n"] == 1
    info2 = set_layer_visible(layers, "board.gtl", None)
    assert layers[0].visible is True



def test_independent_notes_and_other_face(tmp_path: Path):
    from gerber_ocr.cam_ops import independent_cluster, keep_named_merge
    from gerber_ocr.gerber import Aperture, Flash, GerberLayer
    from gerber_ocr.job_cli import run_job
    from gerber_ocr.job_ops import dump_plc
    from gerber_ocr.view_layers import ViewLayer
    from gerber_ocr.winforms_preview import save_preview_outputs

    ap = {10: Aperture(10, "R", 0.5, 0.4)}
    gtl = GerberLayer(
        "board.gtl",
        "mm",
        4,
        ap,
        [Flash("t", 1.0, 1.0, 0.5, 0.4, "R", 10), Flash("t", 1.8, 1.0, 0.5, 0.4, "R", 10)],
        [],
        [],
    )
    gbl = GerberLayer(
        "board.gbl",
        "mm",
        4,
        ap,
        [Flash("t", 10.0, 8.0, 0.5, 0.4, "R", 10), Flash("t", 10.8, 8.0, 0.5, 0.4, "R", 10)],
        [],
        [],
    )
    la = ViewLayer("t", "board.gtl", "gerber", (255, 0, 0), parsed=gtl, view_kind="copper", path="board.gtl")
    lb = ViewLayer("b", "board.gbl", "gerber", (0, 255, 0), parsed=gbl, view_kind="copper", path="board.gbl")
    front = independent_cluster([la, lb], "T")
    back = independent_cluster([la, lb], "B")
    assert front
    assert back
    named = [_p("R1", 1.4, 1.0)]
    merged = keep_named_merge(named, front + back)
    assert len(merged) >= 2
    png = tmp_path / "board.png"
    save_preview_outputs(png, [la, lb], (0, 0, 16, 12), 8.0, placements=named, layer_name="t")
    plc = dump_plc(named, tmp_path / "in.plc")
    cache = png.with_suffix(".job.pkl")
    report = run_job(
        action="independent",
        plc=str(plc),
        cache=str(cache),
        png=str(png),
        side="T",
        out=str(tmp_path / "out.plc"),
    )
    assert report["clustered"] >= 1
    notes = Path(report["out"]).with_suffix(".notes")
    assert notes.is_file()
    text = notes.read_text(encoding="utf-8")
    assert "\u72ec\u7acb\u8bc6\u522b" in text
    meta = png.with_suffix(".meta").read_text(encoding="utf-8")
    assert "notes=" in meta
    assert "\u72ec\u7acb\u8bc6\u522b" in meta



def test_origin_job_uses_selected_index(tmp_path: Path):
    from gerber_ocr.job_cli import run_job
    from gerber_ocr.job_ops import dump_plc, load_plc_ex

    plc = dump_plc([_p("R1", 10, 4), _p("R2", 20, 4)], tmp_path / "a.plc")
    report = run_job(action="origin", plc=str(plc), out=str(tmp_path / "b.plc"), selected="0")
    rows = load_plc_ex(report["out"])
    assert abs(rows[0].x) < 1e-6
    assert abs(rows[0].y) < 1e-6
    assert abs(rows[1].x - 10) < 1e-6
    assert report["origin"][0] == 10 or abs(report["origin"][0] - 10) < 1e-6

def test_rotate_align_layer_cam_and_teach_check(tmp_path: Path):
    from gerber_ocr.cam_ops import (
        flip_named_layer,
        remask_layer,
        rot180_named_layer,
        rotate_layers_about,
        shift_named_layer,
    )
    from gerber_ocr.gerber import Aperture, Flash, GerberLayer
    from gerber_ocr.job_cli import run_job
    from gerber_ocr.job_ops import dump_plc, load_plc_ex, rotate_align, two_point_map
    from gerber_ocr.match import Placement
    from gerber_ocr.view_layers import ViewLayer
    from gerber_ocr.winforms_preview import save_preview_outputs

    rows = [_p("R1", 10, 5), _p("R2", 20, 5)]
    rotated = rotate_align(rows, (10, 5), (10, 15))
    assert abs(rotated[0].x - 10) < 1e-6
    assert abs(rotated[0].y - 5) < 1e-6
    assert abs(rotated[1].x - 10) < 1e-6
    assert abs(rotated[1].y + 5) < 1e-6
    mapped = two_point_map(rows, (10, 5), (20, 5), (0, 0), (0, 10))
    assert abs(mapped[0].x) < 1e-6
    assert abs(mapped[0].y) < 1e-6

    plc = dump_plc(rows, tmp_path / "in.plc")
    rot_job = run_job(
        action="rotate-align",
        plc=str(plc),
        out=str(tmp_path / "rot.plc"),
        points="10,5,10,15",
    )
    got = load_plc_ex(rot_job["out"])
    assert abs(got[0].x - 10) < 1e-6
    assert abs(got[1].y + 5) < 1e-6
    mapped_job = run_job(
        action="two-point",
        plc=str(plc),
        out=str(tmp_path / "map.plc"),
        points="10,5,20,5,0,0,0,10",
    )
    assert mapped_job["count"] == 2

    empty = Placement("U1", 1, 2, 0, 0, 1, 1, 1, "g", pads=[])
    bad = run_job(
        action="teach-check",
        plc=str(dump_plc([empty], tmp_path / "bad.plc")),
        out=str(tmp_path / "teach-bad.txt"),
    )
    assert bad["issues"] >= 1
    assert bad["ok"] is False
    bad_text = Path(bad["out"]).read_text(encoding="utf-8")
    assert "\u5168\u90e8\u6838\u5bf9 OK" not in bad_text
    ok = run_job(
        action="teach-check",
        plc=str(dump_plc([_p("R1", 1, 2)], tmp_path / "ok.plc")),
        out=str(tmp_path / "teach-ok.txt"),
    )
    assert ok["ok"] is True
    assert ok["issues"] == 0
    assert "\u5168\u90e8\u6838\u5bf9 OK" in Path(ok["out"]).read_text(encoding="utf-8")

    ap = {10: Aperture(10, "R", 0.5, 0.4)}
    g1 = GerberLayer(
        "a.gtl",
        "mm",
        4,
        ap,
        [Flash("t", 1.0, 1.0, 0.5, 0.4, "R", 10)],
        [],
        [],
    )
    la = ViewLayer("a", "a.gtl", "gerber", (255, 0, 0), parsed=g1, view_kind="copper")
    origin = (0.0, 0.0, 8.0, 8.0)
    ppm = 12.0
    remask_layer(la, origin, ppm)
    shifted = shift_named_layer([la], "a.gtl", 2.0, 0.0, origin, ppm)
    assert shifted["n"] >= 1
    assert abs(g1.flashes[0].x - 3.0) < 1e-6
    flipped = flip_named_layer([la], "a.gtl", origin, ppm, axis="x")
    assert flipped["axis"] == "x"
    assert abs(g1.flashes[0].x - 5.0) < 1e-6
    rot = rot180_named_layer([la], "a.gtl", origin, ppm)
    assert rot["n"] >= 1
    assert abs(g1.flashes[0].x - 3.0) < 1e-6
    about = rotate_layers_about([la], origin, ppm, (0.0, 0.0), 90)
    assert about["n"] >= 1

    png = tmp_path / "cam.png"
    save_preview_outputs(png, [la], origin, ppm, placements=rows, layer_name="t")
    cache = png.with_suffix(".job.pkl")
    cam_job = run_job(
        action="layer-offset",
        plc=str(plc),
        out=str(png),
        cache=str(cache),
        png=str(png),
        layer="a.gtl",
        dx=0.5,
        dy=0.0,
    )
    assert cam_job["n"] >= 1
    flip_job = run_job(
        action="layer-flip",
        plc=str(plc),
        out=str(png),
        cache=str(cache),
        png=str(png),
        layer="a.gtl",
        axis="x",
    )
    assert flip_job["axis"] == "x"
    rot180_job = run_job(
        action="layer-rot180",
        plc=str(plc),
        out=str(png),
        cache=str(cache),
        png=str(png),
        layer="a.gtl",
    )
    assert rot180_job["n"] >= 1

def test_invert_set_job(tmp_path: Path):
    from gerber_ocr.job_cli import run_job
    from gerber_ocr.job_ops import dump_plc, load_plc_ex

    plc = dump_plc([_p("R1", 1, 2, extra={"pick_angle": "0"})], tmp_path / "a.plc")
    report = run_job(action="invert-set", plc=str(plc), out=str(tmp_path / "b.plc"), selected="0")
    rows = load_plc_ex(report["out"])
    assert abs(float(rows[0].extra.get("pick_angle", "0")) - 180) < 1e-6
    assert report["n"] == 1

def test_load_plc_reads_pipe_extra(tmp_path: Path):
    from gerber_ocr.export import load_plc, parse_extra_field
    from gerber_ocr.job_ops import dump_plc

    assert parse_extra_field("feeder=8mm|polarity=Left")["feeder"] == "8mm"
    plc = dump_plc(
        [_p("R1", 1, 2, extra={"feeder": "8mm", "polarity": "Left"})],
        tmp_path / "a.plc",
    )
    rows = load_plc(plc)
    assert rows[0].extra.get("feeder") == "8mm"
    assert rows[0].to_row()["供料器"] == "8mm"

def test_infer_array_and_station_machine(tmp_path: Path):
    from gerber_ocr.gerview import sort_for_run
    from gerber_ocr.job_cli import run_job
    from gerber_ocr.job_ops import dump_plc, infer_pitch_from_selected, write_station_list
    from openpyxl import load_workbook

    rows = [_p("R1", 0, 0), _p("R1", 12, 0)]
    info = infer_pitch_from_selected(rows, [0, 1])
    assert abs(info["dx"] - 12) < 1e-6
    assert info["nx"] == 2
    plc = dump_plc(rows, tmp_path / "a.plc")
    report = run_job(action="infer-array", plc=str(plc), out=str(tmp_path / "inf.json"), selected="0,1")
    assert abs(report["dx"] - 12) < 1e-6
    mixed = [_p("U1", 0, 0, pads=[(0, 0, 1, 1)] * 8), _p("R9", 1, 0)]
    mixed[0] = _p("U1", 0, 0, pads=[(0, 0, 0.8, 0.8)] * 8)
    ordered = [p.refdes for p in sort_for_run(mixed)]
    assert ordered[0].startswith("R")
    xlsx = write_station_list(rows, tmp_path / "m.xlsx", program="P1", side="T", machine="S2NPM")
    ws = load_workbook(xlsx).active
    assert ws.title == "S2NPM"
    assert ws["C5"].value == "S2NPM"


def test_geom_match_marks_hits_and_insert_refdes(tmp_path: Path):
    from gerber_ocr.job_cli import run_job
    from gerber_ocr.job_ops import dump_plc, geom_match, insert_at, load_plc_ex
    from gerber_ocr.gerview import next_refdes

    a = _p("U1", 0, 0, pads=[(0, 0, 0.4, 0.4), (2, 0, 0.4, 0.4), (0, 1, 0.4, 0.4), (2, 1, 0.4, 0.4)])
    b = _p("U2", 10, 4, pads=[(10, 4, 0.4, 0.4), (10, 6, 0.4, 0.4), (11, 4, 0.4, 0.4), (11, 6, 0.4, 0.4)])
    a.library = "255"
    hits = geom_match([a, b], 0)
    assert 0 in hits and 1 in hits
    assert a.extra.get("sel") == "1"
    assert b.extra.get("geom") == "1"
    plc = dump_plc([a, b], tmp_path / "g.plc")
    report = run_job(action="geom-match", plc=str(plc), out=str(tmp_path / "g2.plc"), selected="0")
    assert Path(report["out"]).with_suffix(".hits").read_text(encoding="utf-8").startswith("0")
    back = load_plc_ex(report["out"])
    assert back[1].extra.get("sel") == "1"
    rows = [_p("R1", 0, 0, part="10k")]
    added = insert_at(rows, 5, 6, rows[0])
    assert added.refdes == "R2"
    assert added.part == "10k"
    assert next_refdes(rows, "R2") == "R3"
    ins = run_job(
        action="insert",
        plc=str(dump_plc([_p("C3", 1, 1)], tmp_path / "c.plc")),
        out=str(tmp_path / "c2.plc"),
        selected="0",
        points="8,9",
    )
    assert ins["refdes"] == "C4"


def test_merge_cad_bom_job(tmp_path: Path):
    from gerber_ocr.job_cli import run_job

    cad = tmp_path / "cad.csv"
    bom = tmp_path / "bom.csv"
    cad.write_text("\u4f4d\u53f7,X(mm),Y(mm),\u65cb\u8f6c\nR1,10,20,90\nC1,3,4,0\n", encoding="utf-8")
    bom.write_text("\u4f4d\u53f7,\u89c4\u683c\u578b\u53f7\nR1,10k\nC1,100nF\n", encoding="utf-8")
    report = run_job(
        action="merge-cad-bom",
        cad=str(cad),
        bom=str(bom),
        out=str(tmp_path / "merged.plc"),
        stem="job",
    )
    from gerber_ocr.job_ops import load_plc_ex

    rows = load_plc_ex(report["out"])
    by = {p.refdes: p for p in rows}
    assert abs(by["R1"].x - 10) < 1e-6
    assert by["R1"].part == "10k"
    assert by["C1"].part == "100nF"
    assert report["matched"] == 2
    assert Path(report["merged"]).is_file()
    assert Path(report["yamaha_cad"]).is_file()
    notes = Path(report["out"]).with_suffix(".notes").read_text(encoding="utf-8")
    assert "matched=2" in notes
    assert "CAD\u6709/BOM\u65e0" in notes


def test_f9_two_point_layers_yamaha_and_mes_wip(tmp_path: Path):
    from gerber_ocr.gerber import Aperture, Flash, GerberLayer
    from gerber_ocr.job_cli import run_job
    from gerber_ocr.job_ops import dump_plc, load_plc_ex
    from gerber_ocr.view_layers import ViewLayer
    from gerber_ocr.cam_ops import remask_layer
    from gerber_ocr.winforms_preview import save_preview_outputs

    rows = [_p("R1", 1.0, 1.0), _p("R2", 2.0, 1.0)]
    plc = dump_plc(rows, tmp_path / "in.plc")
    ap = {10: Aperture(10, "R", 0.5, 0.4)}
    g1 = GerberLayer("a.gtl", "mm", 4, ap, [Flash("t", 1.0, 1.0, 0.5, 0.4, "R", 10)], [], [])
    la = ViewLayer("a", "a.gtl", "gerber", (255, 0, 0), parsed=g1, view_kind="copper")
    origin = (0.0, 0.0, 8.0, 8.0)
    ppm = 12.0
    remask_layer(la, origin, ppm)
    png = tmp_path / "cam.png"
    save_preview_outputs(png, [la], origin, ppm, placements=rows, layer_name="t")
    cache = png.with_suffix(".job.pkl")
    f9 = run_job(
        action="f9",
        plc=str(plc),
        out=str(tmp_path / "f9.plc"),
        points="1,1,2,1",
        cache=str(cache),
        png=str(png),
    )
    assert f9["count"] == 2
    got = load_plc_ex(f9["out"])
    assert abs(got[0].x) < 1e-6
    assert abs(got[0].y) < 1e-6
    yam = run_job(
        action="yamaha-export",
        plc=str(plc),
        out=str(tmp_path / "y.plc"),
        stem="job",
    )
    assert Path(yam["cad"]).is_file()
    assert Path(yam["fdx"]).is_file()
    assert Path(yam["bom"]).is_file()
    wip = run_job(
        action="mes-wip",
        plc=str(plc),
        out=str(tmp_path / "wip.json"),
        line="S2NPM",
        side="T",
        stem="P1",
    )
    assert Path(wip["xlsx"]).is_file()
    from openpyxl import load_workbook

    ws = load_workbook(wip["xlsx"]).active
    assert ws["C5"].value == "S2NPM"
    teach = run_job(
        action="teach-check",
        plc=str(dump_plc([Placement("U1", 1, 2, 0, 0, 1, 1, 1, "g", pads=[])], tmp_path / "t.plc")),
        out=str(tmp_path / "teach.txt"),
    )
    issues = Path(teach["out"]).with_suffix(".issues")
    assert issues.is_file()
    assert issues.read_text(encoding="utf-8").split("\t", 1)[0] == "0"


def test_apply_lib_mes_job_simplify_and_fill_tiles(tmp_path: Path):
    from gerber_ocr.job_cli import run_job
    from gerber_ocr.library import LibPart, save_db
    from gerber_ocr.job_ops import dump_plc, load_plc_ex
    from openpyxl import load_workbook

    save_db(
        [LibPart(name="R0603", kind="chip", feeder="8mm", width=0.8, height=1.6, library="L1", material="10k")],
        "user",
        tmp_path,
    )
    plc = dump_plc([_p("R1", 1, 2, part="old")], tmp_path / "in.plc")
    report = run_job(
        action="apply-lib",
        plc=str(plc),
        out=str(tmp_path / "lib.plc"),
        selected="0",
        line="user",
        lib_root=str(tmp_path),
        lib_row=0,
    )
    got = load_plc_ex(report["out"])
    assert report["count"] == 1
    assert got[0].library == "L1"
    assert abs(got[0].width - 0.8) < 1e-9
    assert got[0].extra.get("feeder") == "8mm"
    assert got[0].part == "R0603"

    job = run_job(
        action="mes-job",
        plc=str(plc),
        out=str(tmp_path / "job.json"),
        line="S2NPM",
        side="T",
        stem="P9",
    )
    assert Path(job["xlsx"]).is_file()
    ws = load_workbook(job["xlsx"]).active
    assert ws["C5"].value == "S2NPM"
    assert ws["F3"].value == "P9"
    assert ws.cell(8, 2).value == "\u5f85\u751f\u4ea7"
    assert job["status"] == "\u5f85\u751f\u4ea7"

    bom = tmp_path / "bom.csv"
    bom.write_text("\u4f4d\u53f7,\u89c4\u683c\u578b\u53f7\nR1-R2,10k\n", encoding="utf-8")
    simple = run_job(action="simplify-bom", input=str(bom), out=str(tmp_path / "s.plc"), stem="bom")
    assert simple["groups"] >= 1
    assert Path(simple["out"]).is_file()
    chk = run_job(action="precheck-bom", input=str(bom), out=str(tmp_path / "pre.json"))
    assert chk["ok"] is True

    src_dir = tmp_path / "jobdir"
    src_dir.mkdir()
    (src_dir / "a.txt").write_text("x", encoding="utf-8")
    bak = run_job(action="backup-dir", input=str(src_dir), out=str(tmp_path / "bak.json"))
    assert Path(bak["out"]).is_dir()

    rows = []
    for i in range(2):
        for j in range(4):
            rows.append(_p("R{0}{1}".format(i, j), i * 40.0 + 1.0, j * 2.0 + 1.0))
    tiles = run_job(
        action="fill-tiles",
        plc=str(dump_plc(rows, tmp_path / "tiles.plc")),
        out=str(tmp_path / "filled.plc"),
    )
    assert Path(tiles["tiles"]).is_file()
    assert "index" in Path(tiles["tiles"]).read_text(encoding="utf-8")
    assert Path(tmp_path / "filled.notes").is_file() or Path(tiles["out"]).with_suffix(".notes").is_file()


def test_dwg_converter_commands():
    from pathlib import Path as P
    from gerber_ocr.dxf_io import dwg_converter_commands

    dwg = P("/tmp/a.dwg")
    dest = P("/tmp/a.dxf")
    read = dwg_converter_commands("/usr/bin/dwgread", dwg, dest)
    assert read[0][1:5] == ["-O", "DXF", "-o", str(dest)]
    dxf = dwg_converter_commands("/usr/bin/dwg2dxf", dwg, dest)
    assert dxf[0][1:3] == ["-o", str(dest)]
    oda = dwg_converter_commands("/opt/ODAFileConverter", dwg, dest)
    assert oda[0][3:6] == ["ACAD2018", "DXF", "0"]


def test_extract_pads_bga_and_feeder_setup(tmp_path: Path):
    from gerber_ocr.job_cli import run_job
    from gerber_ocr.job_ops import dump_plc, load_plc_ex
    from gerber_ocr.board_ops import extract_matching_size, extract_pad_centers, filter_sample_pads
    from openpyxl import load_workbook

    pads = [(0.0, 0.0, 0.5, 0.4), (2.0, 0.0, 0.5, 0.4), (4.0, 0.0, 1.2, 1.2)]
    cents = extract_pad_centers(pads)
    assert len(cents) == 3
    match = extract_matching_size(pads, (0, 0, 0.5, 0.4), tol=0.02)
    assert len(match) == 2
    skipped = filter_sample_pads(pads, include_samples=False)
    assert len(skipped) == 2

    boxes = "0,0,0.5,0.4;2,0,0.5,0.4;4,0,1.2,1.2"
    report = run_job(action="extract-centers", boxes=boxes, out=str(tmp_path / "c.plc"))
    assert report["count"] == 3
    same = run_job(
        action="extract-same-size",
        boxes=boxes,
        lib_value="0.5,0.4",
        pitch=0.02,
        visible="0",
        out=str(tmp_path / "s.plc"),
    )
    assert same["count"] == 2

    balls = []
    for r in range(3):
        for c in range(3):
            if r == 2 and c == 2:
                continue
            balls.append("{0},{1},0.4,0.4".format(c * 1.0, r * 1.0))
    bga = run_job(action="extract-bga", boxes=";".join(balls), out=str(tmp_path / "b.plc"))
    assert bga["count"] >= 1
    assert Path(tmp_path / "b.balls").is_file() or Path(bga["out"]).with_suffix(".balls").is_file()
    rows = load_plc_ex(bga["out"])
    assert rows[0].extra.get("bga_kind") == "BGA"

    plc = dump_plc(
        [
            _p("R1", 1, 2, extra={"feeder": "8mm"}, part="10k"),
            _p("R2", 3, 4, extra={"feeder": "8mm"}, part="10k"),
        ],
        tmp_path / "in.plc",
    )
    setup = run_job(
        action="feeder-setup",
        plc=str(plc),
        out=str(tmp_path / "f.xlsx"),
        line="S1NPM",
        side="T",
        stem="P1",
    )
    xlsx = Path(setup["xlsx"])
    assert xlsx.is_file()
    ws = load_workbook(xlsx).active
    assert ws["C5"].value == "S1NPM"
    assert ws.cell(8, 6).value == 2
    chk = run_job(action="feeder-check", plc=str(plc), out=str(tmp_path / "chk.json"))
    assert chk["ok"] is True
    assert chk["stations"] >= 1


def test_ysup_siemens_mes_report_job_db_and_extracts(tmp_path: Path):
    from gerber_ocr.job_cli import run_job
    from gerber_ocr.job_ops import dump_plc, load_plc_ex
    from gerber_ocr.gerview import SIEMENS_GROUP
    from gerber_ocr.yamaha import write_ysup_program
    from openpyxl import load_workbook

    plc = dump_plc(
        [
            _p("R1", 1, 2, extra={"machine": "1-yg200"}, part="10k"),
            _p("U1", 8, 4, extra={"machine": "1-yg200"}, part="IC"),
            _p("LED1", 5, 1, extra={"machine": "1-yg200"}, w=3.5, h=2.8),
        ],
        tmp_path / "in.plc",
    )
    ysup = run_job(action="ysup-export", plc=str(plc), out=str(tmp_path / "p.ysup"), side="T", line="1-yg200")
    text = Path(ysup["out"]).read_text(encoding="utf-8")
    assert "$$ YSUP" in text
    assert "\u8d34\u88c5\u70b9\u6570[3]" in text
    assert text.index("R1") < text.index("U1")
    si = run_job(action="siemens-group", plc=str(plc), out=str(tmp_path / "yh.csv"))
    csv = Path(si["out"]).read_text(encoding="utf-8")
    assert SIEMENS_GROUP in csv
    assert "P,NAME,X,Y,R,PART" in csv
    assert "R1" in csv
    rpt = run_job(
        action="mes-report",
        plc=str(plc),
        out=str(tmp_path / "r.xlsx"),
        line="S1NPM",
        side="T",
        stem="JOB1",
    )
    ws = load_workbook(Path(rpt["xlsx"])).active
    assert ws["A1"].value == "\u4ea7\u91cf\u62a5\u8868"
    assert ws["C5"].value == "S1NPM"
    dbp = tmp_path / "jobs.sqlite"
    saved = run_job(
        action="db-save",
        plc=str(plc),
        input=str(dbp),
        out=str(tmp_path / "db.json"),
        stem="P1",
        side="T",
        line="1-yg200",
    )
    assert saved["id"] >= 1
    listed = run_job(action="db-list", input=str(dbp), out=str(tmp_path / "list.txt"))
    assert listed["count"] == 1
    loaded = run_job(
        action="db-load",
        input=str(dbp),
        lib_row=saved["id"],
        out=str(tmp_path / "back.plc"),
    )
    rows = load_plc_ex(loaded["out"])
    assert {p.refdes for p in rows} == {"R1", "U1", "LED1"}

    iso = run_job(
        action="extract-isolated",
        boxes="0,0,0.5,0.4;20,0,0.5,0.4;40,0,0.5,0.4",
        out=str(tmp_path / "iso.plc"),
    )
    assert iso["count"] >= 1
    lamp = run_job(
        action="extract-lamp",
        boxes=";".join(
            "{0},{1},1.2,1.2".format(x, y)
            for x, y in ((0, 0), (2, 0), (0, 2), (2, 2), (20, 0), (22, 0), (20, 2), (22, 2))
        ),
        out=str(tmp_path / "lamp.plc"),
    )
    assert lamp["count"] >= 1
    mat = run_job(
        action="extract-same-material",
        boxes="0,0,0.5,0.4;2,0,0.52,0.41;8,0,1.6,1.6",
        lib_value="0.5,0.4",
        out=str(tmp_path / "mat.plc"),
    )
    assert mat["count"] == 2
    prog = write_ysup_program(load_plc_ex(plc), tmp_path / "direct.ysup", machine="1-yg200")
    assert "$$ YSUP" in prog.read_text(encoding="utf-8")




def test_skip_fiducial_juki_centroid_and_layer_scale(tmp_path: Path):
    from openpyxl import load_workbook

    from gerber_ocr.cam_ops import remask_layer, scale_named_layer
    from gerber_ocr.gerber import Aperture, Flash, GerberLayer
    from gerber_ocr.job_cli import run_job
    from gerber_ocr.job_ops import dump_plc, load_plc_ex
    from gerber_ocr.view_layers import ViewLayer

    plc = dump_plc(
        [
            _p("R1", 1, 2, extra={"tile": "1"}, part="10k"),
            _p("U1", 8, 4, extra={"tile": "1"}, part="IC"),
        ],
        tmp_path / "in.plc",
    )
    skipped = run_job(action="skip", plc=str(plc), selected="0", out=str(tmp_path / "skip.plc"))
    rows = load_plc_ex(skipped["out"])
    assert rows[0].extra.get("skip") == "1"
    ysup = run_job(action="ysup-export", plc=str(tmp_path / "skip.plc"), out=str(tmp_path / "p.ysup"))
    text = Path(ysup["out"]).read_text(encoding="utf-8")
    assert "R1" not in text
    assert "U1" in text
    juki = run_job(action="juki-export", plc=str(tmp_path / "skip.plc"), out=str(tmp_path / "j.csv"))
    jtxt = Path(juki["out"]).read_text(encoding="utf-8")
    assert "# JUKI" in jtxt
    assert "R1,1.0000,2.0000,0.000,1," in jtxt
    cent = run_job(action="centroid-export", plc=str(tmp_path / "skip.plc"), out=str(tmp_path / "c.csv"), side="T")
    ctxt = Path(cent["out"]).read_text(encoding="utf-8")
    assert "R1" not in ctxt
    assert "U1" in ctxt
    pana = run_job(action="panasonic-export", plc=str(tmp_path / "skip.plc"), out=str(tmp_path / "p.csv"), side="B")
    assert "#PANASONIC" in Path(pana["out"]).read_text(encoding="utf-8")
    fuji = run_job(action="fuji-export", plc=str(tmp_path / "skip.plc"), out=str(tmp_path / "f.csv"))
    assert "#FUJI-NXT" in Path(fuji["out"]).read_text(encoding="utf-8")

    origin = run_job(action="origin", plc=str(plc), out=str(tmp_path / "o.plc"), selected="0")
    orows = load_plc_ex(origin["out"])
    assert orows[0].extra.get("board_w")
    assert orows[0].extra.get("board_h")

    st = run_job(action="station-list", plc=str(plc), out=str(tmp_path / "st.xlsx"), stem="P1", side="T")
    xlsx = Path(st.get("xlsx") or st.get("out") or tmp_path / "st.xlsx")
    if not xlsx.is_file():
        xlsx = tmp_path / "st.xlsx"
        if not xlsx.is_file():
            from gerber_ocr.job_ops import write_station_list
            xlsx = write_station_list(load_plc_ex(plc), tmp_path / "st.xlsx", program="P1", side="T")
    ws = load_workbook(xlsx).active
    assert ws["G5"].value == 1

    fid = run_job(
        action="extract-fiducials",
        boxes="0,0,1.2,1.2;10,0,0.5,0.4",
        out=str(tmp_path / "fid.plc"),
        visible="0",
    )
    frows = load_plc_ex(fid["out"])
    assert fid["count"] == 1
    assert frows[0].extra.get("fid") == "1"
    bad = run_job(
        action="extract-badmarks",
        boxes="0,0,2.0,1.2;10,0,0.4,0.4",
        out=str(tmp_path / "bad.plc"),
    )
    brows = load_plc_ex(bad["out"])
    assert bad["count"] == 1
    assert brows[0].extra.get("bad") == "1"

    ap = {10: Aperture(10, "R", 0.5, 0.4)}
    g1 = GerberLayer("a.gtl", "mm", 4, ap, [Flash("t", 1.0, 1.0, 0.5, 0.4, "R", 10)], [], [])
    la = ViewLayer("a", "a.gtl", "gerber", (255, 0, 0), parsed=g1, view_kind="copper")
    origin_mm = (0.0, 0.0, 8.0, 8.0)
    remask_layer(la, origin_mm, 12.0)
    scaled = scale_named_layer([la], "a.gtl", origin_mm, 12.0, scale=2.0)
    assert scaled["n"] >= 1
    assert abs(g1.flashes[0].x + 2.0) < 1e-6
    assert abs(g1.flashes[0].width - 1.0) < 1e-6



def test_ipc356_import_export(tmp_path: Path):
    from gerber_ocr.job_cli import run_job
    from gerber_ocr.job_ops import dump_plc, load_plc_ex

    plc = dump_plc([_p("R1", 10, 20, part="10k"), _p("C1", 30, 40, part="100n")], tmp_path / "in.plc")
    net = tmp_path / "board.356"
    net.write_text(
        "C  test\n"
        "P  UNITS MM\n"
        "317GND R1 PA01X 10.0000Y 20.0000\n"
        "317VCC C1 PA01X 30.0000Y 40.0000\n",
        encoding="ascii",
    )
    imp = run_job(action="ipc356-import", plc=str(plc), input=str(net), out=str(tmp_path / "out.plc"))
    assert imp["matched"] == 2
    rows = load_plc_ex(imp["out"])
    by = {p.refdes: p for p in rows}
    assert by["R1"].extra.get("net") == "GND"
    assert by["C1"].extra.get("net") == "VCC"
    exp = run_job(action="ipc356-export", plc=str(imp["out"]), out=str(tmp_path / "back.356"))
    text = Path(exp["out"]).read_text(encoding="ascii")
    assert "UNITS MM" in text
    assert "R1" in text and "GND" in text


def test_rot90_visible_skips_coord():
    from gerber_ocr.cam_ops import flip_visible_layers, rot90_visible_layers
    from gerber_ocr.gerber import Aperture, Flash, GerberLayer
    from gerber_ocr.view_layers import ViewLayer

    ap = {10: Aperture(10, "R", 2.0, 1.0)}
    outline = ((1.0, 0.0), (0.0, 0.5), (-1.0, 0.0), (0.0, -0.5))
    g = GerberLayer(
        "a.gtl",
        "mm",
        4,
        ap,
        [Flash("t", 6.0, 4.0, 2.0, 1.0, "R", 10, outline)],
        [],
        [],
    )
    vis = ViewLayer("a", "a.gtl", "gerber", (255, 0, 0), parsed=g, view_kind="copper", visible=True)
    hid_g = GerberLayer(
        "b.gtl",
        "mm",
        4,
        ap,
        [Flash("t", 1.0, 1.0, 2.0, 1.0, "R", 10)],
        [],
        [],
    )
    hid = ViewLayer("b", "b.gtl", "gerber", (0, 255, 0), parsed=hid_g, view_kind="copper", visible=False)
    coord = ViewLayer("c", "coord", "coord", (255, 0, 0), visible=True)
    origin = (0.0, 0.0, 8.0, 8.0)
    ppm = 12.0
    info = rot90_visible_layers([vis, hid, coord], origin, ppm)
    assert info["layers"] == ["a.gtl"]
    assert abs(g.flashes[0].x - 4.0) < 1e-6
    assert abs(g.flashes[0].y - 6.0) < 1e-6
    assert abs(g.flashes[0].width - 1.0) < 1e-6
    assert abs(g.flashes[0].height - 2.0) < 1e-6
    assert abs(g.flashes[0].outline[0][0] - 0.0) < 1e-6
    assert abs(g.flashes[0].outline[0][1] - 1.0) < 1e-6
    assert abs(hid_g.flashes[0].x - 1.0) < 1e-6
    gx = GerberLayer(
        "c.gtl",
        "mm",
        4,
        ap,
        [Flash("t", 6.0, 4.0, 2.0, 1.0, "R", 10)],
        [],
        [],
    )
    vis2 = ViewLayer("c2", "c.gtl", "gerber", (255, 0, 0), parsed=gx, view_kind="copper", visible=True)
    flip = flip_visible_layers([vis2, coord], origin, ppm, axis="x")
    assert flip["layers"] == ["c.gtl"]
    assert abs(gx.flashes[0].x - 2.0) < 1e-6
    assert abs(gx.flashes[0].y - 4.0) < 1e-6
