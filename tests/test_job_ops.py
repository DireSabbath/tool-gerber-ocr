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
