import struct
from pathlib import Path
from zipfile import ZipFile

from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import dump_plc, load_plc_ex
from gerber_ocr.smt_prog import (
    parse_crb_text,
    parse_panels_blob,
    parse_samsung_opt_bytes,
    parse_smt_program,
    parse_ygx_text,
    panel_copy_xy,
    write_program_sidecars,
)

CRB = """[LotNames]
LotNum	Lot	Lane
1	LOT1	0
[PartsData]
IDNUM	NAME	C	FA	FE
1	R0603	10k	FA0010	8
[PatternData<1>]
C	F
R2	1
[PositionData<1>]
X	Y	A	C	PARTS	SIDE
10.0	20.0	90	R1	1	T
11.0	21.0	0	R2	1	T
"""

YGX = """<Machine>
  <Board_000 SizeX="100" SizeY="50" SizeZ="1.6" OriginX="0" OriginY="0"/>
  <Parts>
    <Part No="1">
      <Part_001 PartsName="R0603" Comment="10k"/>
      <Part_013 BodyX="1.6" BodyY="0.8" BodyZ="0.45"/>
    </Part>
  </Parts>
  <Mount X="10" Y="20" R="90" Comment="R1" Comp="1"/>
</Machine>
"""


def test_crb_and_ygx_and_opt(tmp_path: Path):
    crb = parse_crb_text(CRB)
    by = {p.refdes: p for p in crb}
    assert abs(by["R1"].x - 10) < 1e-9
    assert abs(by["R1"].y - 20) < 1e-9
    assert abs(by["R1"].rotation - 90) < 1e-9
    assert by["R1"].part == "R0603"
    assert by["R2"].extra.get("skip") == "1"
    src = tmp_path / "a.crb"
    src.write_text(CRB, encoding="utf-8")
    job = run_job(action="crb-import", input=str(src), out=str(tmp_path / "c.plc"))
    assert job["added"] == 2
    back = {p.refdes: p for p in load_plc_ex(job["out"])}
    assert abs(back["R1"].x - 10) < 1e-9

    ygx = parse_ygx_text(YGX, path="top.ygx")
    assert ygx[0].refdes == "R1"
    assert abs(ygx[0].x - 10) < 1e-9
    assert ygx[0].part == "R0603"
    assert abs(ygx[0].width - 1.6) < 1e-9
    assert abs(ygx[0].height - 0.8) < 1e-9
    assert abs(float(ygx[0].extra.get("board_x") or 0) - 100) < 1e-9
    assert abs(float(ygx[0].extra.get("board_y") or 0) - 50) < 1e-9
    assert abs(float(ygx[0].extra.get("thick") or 0) - 0.45) < 1e-9
    ysrc = tmp_path / "t.ygx"
    ysrc.write_text(YGX, encoding="utf-8")
    yjob = run_job(action="ygx-import", input=str(ysrc), out=str(tmp_path / "y.plc"))
    assert yjob["added"] == 1

    blob = b"CPlaceCad" + (b"\x00" * 80)
    rec = bytearray(82)
    struct.pack_into("<ii", rec, 4, 10000, 20000)
    struct.pack_into("<i", rec, 12, 90000)
    blob = blob + bytes(rec) + b"R10\x00" + b"1234567890"
    opt = parse_samsung_opt_bytes(blob)
    assert len(opt) >= 1
    assert abs(opt[0].x - 10) < 1e-6
    assert abs(opt[0].y - 20) < 1e-6
    op = tmp_path / "s.opt"
    op.write_bytes(blob)
    ojob = run_job(action="opt-import", input=str(op), out=str(tmp_path / "o.plc"))
    assert ojob["added"] >= 1

    zpath = tmp_path / "prog.zip"
    with ZipFile(zpath, "w") as zf:
        zf.writestr("board.crb", CRB)
    zjob = run_job(action="smt-import", input=str(zpath), out=str(tmp_path / "z.plc"))
    assert zjob["added"] == 2
    assert parse_smt_program(src)[0].refdes == "R1"


def test_extract_pad_recog_lamp_and_seed(tmp_path: Path):
    from gerber_ocr.board_ops import extract_pad_recog
    from gerber_ocr.job_cli import run_job

    lamp = [
        (0.0, 0.0, 0.8, 0.8),
        (1.4, 0.0, 0.8, 0.8),
        (0.0, 1.4, 0.8, 0.8),
        (1.4, 1.4, 0.8, 0.8),
        (20.0, 20.0, 0.8, 0.8),
    ]
    rows = extract_pad_recog(lamp)
    assert any(r.refdes.startswith("LED") for r in rows)
    assert any(r.refdes.startswith("TP") for r in rows)
    led = next(r for r in rows if r.refdes.startswith("LED"))
    assert "polar_x" in (led.extra or {})
    assert "polar_y" in (led.extra or {})

    mixed = [(0.0, 0.0, 0.5, 0.4), (2.0, 0.0, 0.5, 0.4), (8.0, 0.0, 1.2, 1.2)]
    assert extract_pad_recog(mixed) == []
    same = extract_pad_recog(mixed, seed=(0.0, 0.0, 0.5, 0.4), n=2)
    assert len(same) == 1

    boxes = "0,0,0.8,0.8;1.4,0,0.8,0.8;0,1.4,0.8,0.8;1.4,1.4,0.8,0.8;20,20,0.8,0.8"
    job = run_job(action="extract-pad-recog", boxes=boxes, out=str(tmp_path / "r.plc"))
    assert job["count"] >= 2


def test_align_cad_to_pads_shifts_overlay(tmp_path: Path):
    from gerber_ocr.job_ops import align_cad_to_pads, dump_plc, load_plc_ex
    from gerber_ocr.match import Placement

    rows = [
        Placement("R1", 10.0, 20.0, 0, 0, 0.0, 0.0, 0.9, "CRB", extra={"cad": "1"}),
        Placement("R2", 11.0, 21.0, 0, 0, 0.0, 0.0, 0.9, "CRB", extra={"cad": "1"}),
    ]
    src = tmp_path / "cad.plc"
    dump_plc(rows, src)
    n = align_cad_to_pads(rows, [(0.0, 0.0, 1.0, 1.0), (1.4, 0.0, 1.0, 1.0)], indices=[0])
    assert n == 2
    assert abs(rows[0].x - 0.7) < 0.05
    assert abs(rows[0].y - 0.0) < 0.05
    assert abs(rows[1].x - rows[0].x - 1.0) < 1e-9
    job = run_job(
        action="align-cad-pads",
        plc=str(src),
        out=str(tmp_path / "aligned.plc"),
        boxes="0,0,1,1;1.4,0,1,1",
        selected="0",
    )
    assert job["n"] == 2
    back = {p.refdes: p for p in load_plc_ex(job["out"])}
    assert abs(back["R1"].x - 0.7) < 0.05
    assert abs(back["R2"].x - 1.7) < 0.05


def test_cad_xform_rotate_mirror_and_job(tmp_path: Path):
    from gerber_ocr.job_ops import apply_cad_xform, dump_plc, load_plc_ex
    from gerber_ocr.match import Placement

    rows = [
        Placement("R1", 10.0, 4.0, 0, 0, 2.0, 1.0, 0.9, "CRB", extra={"cad": "1"}),
        Placement("R2", 11.0, 4.0, 90, 0, 2.0, 1.0, 0.9, "CRB", extra={"cad": "1"}),
    ]
    n = apply_cad_xform(rows, deg=90)
    assert n == 2
    assert abs(rows[0].x - (-4.0)) < 1e-9
    assert abs(rows[0].y - 10.0) < 1e-9
    assert abs(rows[0].rotation - 90) < 1e-9
    assert abs(rows[0].width - 1.0) < 1e-9
    assert abs(rows[0].height - 2.0) < 1e-9
    assert abs(rows[1].x - (-4.0)) < 1e-9
    assert abs(rows[1].y - 11.0) < 1e-9
    assert abs(rows[1].rotation - 180) < 1e-9

    mirrored = [
        Placement("R1", 10.0, 4.0, 30, 0, 2.0, 1.0, 0.9, "CRB", extra={"cad": "1"}),
    ]
    apply_cad_xform(mirrored, mx=-1)
    assert abs(mirrored[0].x - (-10.0)) < 1e-9
    assert abs(mirrored[0].y - 4.0) < 1e-9
    assert abs(mirrored[0].rotation - 150.0) < 1e-9

    src = tmp_path / "cad.plc"
    dump_plc(
        [Placement("R1", 3.0, 1.0, 0, 0, 1.0, 0.5, 0.9, "CRB", extra={"cad": "1"})],
        src,
    )
    job = run_job(action="cad-xform", plc=str(src), out=str(tmp_path / "rot.plc"), deg=90)
    assert job["n"] == 1
    back = load_plc_ex(job["out"])
    assert abs(back[0].x - (-1.0)) < 1e-9
    assert abs(back[0].y - 3.0) < 1e-9
    myjob = run_job(action="cad-xform", plc=str(src), out=str(tmp_path / "my.plc"), my=-1)
    back_y = load_plc_ex(myjob["out"])
    assert abs(back_y[0].x - 3.0) < 1e-9
    assert abs(back_y[0].y - (-1.0)) < 1e-9

    mil = [Placement("R1", 1000.0, 2000.0, 0, 0, 1.0, 0.5, 0.9, "PNP", extra={"cad": "PNP"})]
    apply_cad_xform(mil, scale=0.0254)
    assert abs(mil[0].x - 25.4) < 1e-9
    assert abs(mil[0].y - 50.8) < 1e-9
    scaled = run_job(action="cad-xform", plc=str(src), out=str(tmp_path / "mil.plc"), factor=0.0254)
    back_m = load_plc_ex(scaled["out"])
    assert abs(back_m[0].x - 0.0762) < 1e-9
    assert abs(back_m[0].y - 0.0254) < 1e-9


def test_pnp_import_marks_cad_overlay(tmp_path: Path):
    src = tmp_path / "cad.csv"
    src.write_text("Refdes,X,Y,Rotation,Side,Part\nR1,10,20,90,T,R0603\n", encoding="utf-8")
    job = run_job(action="pnp-import", input=str(src), out=str(tmp_path / "pnp.plc"))
    assert job["added"] >= 1
    rows = load_plc_ex(job["out"])
    assert rows[0].match == "PNP"
    assert (rows[0].extra or {}).get("cad") == "PNP"
    assert abs(rows[0].x - 10) < 1e-9
    assert abs(rows[0].y - 20) < 1e-9


def test_extract_pad_recog_cache_skips_plc_pads(tmp_path: Path):
    from gerber_ocr.gerber import Flash, GerberLayer
    from gerber_ocr.match import Placement
    from gerber_ocr.view_layers import ViewLayer
    from gerber_ocr.winforms_preview import save_preview_outputs

    flashes = [Flash("s", 1.0, 1.0, 0.5, 0.5, "C", 10)]
    g = GerberLayer("silk.gto", "mm", 4, {}, flashes, [], [])
    silk = ViewLayer("s", "silk.gto", "gerber", (0, 255, 0), parsed=g, view_kind="silk", visible=True)
    png = tmp_path / "p.png"
    grab = Placement(
        "R1",
        1.0,
        1.0,
        0,
        4,
        1.0,
        1.0,
        1.0,
        "auto",
        pads=[(0, 0, 0.8, 0.8), (1.4, 0, 0.8, 0.8), (0, 1.4, 0.8, 0.8), (1.4, 1.4, 0.8, 0.8)],
    )
    save_preview_outputs(png, [silk], (0.0, 0.0, 8.0, 8.0), 12.0, placements=[grab])
    plc = dump_plc([grab], tmp_path / "grab.plc")
    job = run_job(
        action="extract-pad-recog",
        plc=str(plc),
        out=str(tmp_path / "r.plc"),
        cache=str(png.with_suffix(".job.pkl")),
    )
    assert job["count"] == 0
    assert load_plc_ex(job["out"]) == []


def test_cad_world_pos_is_display():
    from gerber_ocr.job_ops import cad_display_pos, cad_world_pos

    x, y = cad_world_pos(10.0, 4.0, scale=1, mx=1, my=1, rot=90, offx=1.0, offy=2.0)
    assert abs(x - (-4.0 + 1.0)) < 1e-9
    assert abs(y - (10.0 + 2.0)) < 1e-9
    dx, dy = cad_display_pos(10.0, 4.0, scale=1, mx=1, my=1, rot=0, offx=0, offy=0, origin=(3.0, 1.0))
    assert abs(dx - 7.0) < 1e-9
    assert abs(dy - 3.0) < 1e-9
    milx, mily = cad_world_pos(1000.0, 2000.0, scale=0.0254)
    assert abs(milx - 25.4) < 1e-9
    assert abs(mily - 50.8) < 1e-9


def test_extract_same_size_seed_boxes_skips_mirror(tmp_path: Path):
    a = "0,0,0.4,0.4;2,0,0.4,0.4;0,1.2,0.4,0.4;2.4,0.5,0.4,0.4"
    rot = "12,3,0.4,0.4;12,5,0.4,0.4;10.8,3,0.4,0.4;11.5,5.4,0.4,0.4"
    # rot90 of A: (-y+12, x+3) -> (12,3), (12,5), (10.8,3), (11.5,5.4)
    mirror = "20,0,0.4,0.4;18,0,0.4,0.4;20,1.2,0.4,0.4;17.6,0.5,0.4,0.4"
    job = run_job(
        action="extract-same-size",
        boxes=a + ";" + rot + ";" + mirror,
        seed_boxes=a,
        count=4,
        lib_value="0.4,0.4",
        out=str(tmp_path / "same.plc"),
    )
    assert job["count"] == 2


CRB_PANEL = """[LotNames]
LotNum	Lot	Lane
1	LOT1	0
[PartsData]
IDNUM	NAME	C	FA	FE
1	R0603	10k	FA0010	8
[BoardData<1>]
X=120
Y=80
Z=1.6
[PatternAttribute<1>]
IDNUM	PNUM	OX	OY	ROT
1	1	0	0	0
2	2	100	0	180
[PositionData<1>]
X	Y	A	C	PARTS	SIDE	B
10.0	20.0	90	R1	1	T	1
110.0	20.0	90	R1	1	T	2
11.0	21.0	0	C1	1	T	1
111.0	21.0	0	C1	1	T	2
"""


def test_crb_pattern_attribute_keeps_first_panel():
    rows = parse_crb_text(CRB_PANEL)
    refs = sorted(p.refdes for p in rows)
    assert refs == ["C1", "R1"]
    by = {p.refdes: p for p in rows}
    assert abs(by["R1"].x - 10) < 1e-9
    assert by["R1"].extra.get("pnum") == "1"
    assert abs(float(by["R1"].extra.get("panel_ox") or 0)) < 1e-9
    assert abs(float(by["R1"].extra.get("board_x") or 0) - 120) < 1e-9
    assert abs(float(by["R1"].extra.get("board_y") or 0) - 80) < 1e-9
    blob = by["R1"].extra.get("panels") or ""
    panels = parse_panels_blob(blob)
    assert [(n, ox, oy, rot) for n, ox, oy, rot in panels] == [
        (1, 0.0, 0.0, 0.0),
        (2, 100.0, 0.0, 180.0),
    ]


def test_program_sidecars_and_panel_copy(tmp_path: Path):
    gx, gy = panel_copy_xy(10.0, 20.0, 100.0, 0.0, 180.0, 0.0, 0.0)
    assert abs(gx - 90.0) < 1e-9
    assert abs(gy - (-20.0)) < 1e-9
    tx, ty = panel_copy_xy(10.0, 20.0, 100.0, 0.0, 0.0)
    assert abs(tx - 110.0) < 1e-9
    assert abs(ty - 20.0) < 1e-9

    src = tmp_path / "p.crb"
    src.write_text(CRB_PANEL, encoding="utf-8")
    job = run_job(action="crb-import", input=str(src), out=str(tmp_path / "c.plc"))
    notes = Path(job["out"]).with_suffix(".notes").read_text(encoding="utf-8")
    assert "board=120" in notes.replace(".0", "")
    assert "panels=2" in notes
    board = Path(job["out"]).with_suffix(".board").read_text(encoding="utf-8")
    assert "120" in board and "80" in board
    tiles = Path(job["out"]).with_suffix(".tiles").read_text(encoding="utf-8")
    lines = [ln for ln in tiles.splitlines() if ln and not ln.startswith("index")]
    assert len(lines) == 2
    assert lines[0].split("\t")[7].startswith("0")
    assert "180" in lines[1].split("\t")[7]
    ysrc = tmp_path / "t.ygx"
    ysrc.write_text(YGX, encoding="utf-8")
    yjob = run_job(action="ygx-import", input=str(ysrc), out=str(tmp_path / "y.plc"))
    assert Path(yjob["out"]).with_suffix(".board").is_file()
    info = write_program_sidecars(parse_crb_text(CRB_PANEL), tmp_path / "direct.plc")
    assert info.get("panels") == 2
    assert abs(float(info.get("size_x") or 0) - 120) < 1e-9


def test_set_mark_from_selected_pads(tmp_path: Path):
    from gerber_ocr.job_ops import load_plc_ex

    job = run_job(
        action="set-mark",
        boxes="1,2,0.8,0.8;3,2,0.8,0.8",
        count=1,
        out=str(tmp_path / "m.plc"),
    )
    rows = load_plc_ex(job["out"])
    assert len(rows) == 1
    assert rows[0].refdes == "MARK1"
    assert abs(rows[0].x - 2.0) < 1e-9
    assert abs(rows[0].y - 2.0) < 1e-9
    assert rows[0].extra.get("fid") == "1"
    job2 = run_job(
        action="set-mark",
        plc=str(job["out"]),
        boxes="8,9,1,1",
        count=2,
        out=str(tmp_path / "m2.plc"),
    )
    back = {p.refdes: p for p in load_plc_ex(job2["out"])}
    assert "MARK1" in back and "MARK2" in back
    assert abs(back["MARK2"].x - 8.0) < 1e-9


def test_extract_lamp_prefers_cache_over_boxes(tmp_path: Path):
    from gerber_ocr.gerber import Flash, GerberLayer
    from gerber_ocr.view_layers import ViewLayer
    from gerber_ocr.winforms_preview import save_preview_outputs

    flashes = [
        Flash("p", 0.0, 0.0, 0.8, 0.8, "R", 10),
        Flash("p", 1.4, 0.0, 0.8, 0.8, "R", 10),
        Flash("p", 0.0, 1.4, 0.8, 0.8, "R", 10),
        Flash("p", 1.4, 1.4, 0.8, 0.8, "R", 10),
    ]
    g = GerberLayer("paste.gtp", "mm", 4, {}, flashes, [], [])
    paste = ViewLayer("p", "paste.gtp", "gerber", (255, 0, 0), parsed=g, view_kind="paste", visible=True)
    png = tmp_path / "p.png"
    save_preview_outputs(png, [paste], (-2.0, -2.0, 6.0, 6.0), 12.0, placements=[])
    job = run_job(
        action="extract-lamp",
        boxes="99,99,0.2,0.2",
        cache=str(png.with_suffix(".job.pkl")),
        out=str(tmp_path / "lamp.plc"),
    )
    assert job["count"] >= 1
    rows = load_plc_ex(job["out"])
    assert any((r.refdes or "").startswith("LED") or (r.refdes or "").startswith("P") for r in rows)



def test_extract_lamp_uses_obb_center_and_corner_polar():
    from gerber_ocr.board_ops import extract_lamp

    pads = [
        (0.0, 0.0, 2.0, 2.0),
        (2.0, 0.0, 0.4, 0.4),
        (0.0, 2.0, 0.4, 0.4),
        (2.0, 2.0, 0.4, 0.4),
    ]
    rows = extract_lamp(pads)
    assert len(rows) == 1
    led = rows[0]
    assert abs(led.x - 0.6) < 0.05
    assert abs(led.y - 0.6) < 0.05
    meanx = sum(p[0] for p in pads) / 4.0
    assert abs(led.x - meanx) > 0.2
    px = float((led.extra or {}).get("polar_x") or 0)
    py = float((led.extra or {}).get("polar_y") or 0)
    assert abs((px ** 2 + py ** 2) ** 0.5 - (led.width ** 2 + led.height ** 2) ** 0.5 / 2.0) < 0.05
