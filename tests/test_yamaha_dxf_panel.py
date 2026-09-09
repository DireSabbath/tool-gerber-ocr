from pathlib import Path

from gerber_ocr.dxf_io import parse_dxf, rasterize_dxf
from gerber_ocr.match import Placement
from gerber_ocr.panel import PanelSpec, extend_array, front_back_pair
from gerber_ocr.yamaha import (
    expand_refdes,
    merge_cad_bom,
    parse_table,
    simplify_bom,
    write_yamaha_bom,
    write_yamaha_cad,
)


def test_expand_refdes_range_and_list():
    assert expand_refdes("C1-C3") == ["C1", "C2", "C3"]
    assert expand_refdes("R10~R12") == ["R10", "R11", "R12"]
    assert expand_refdes("C1,C2,C5", sep=",") == ["C1", "C2", "C5"]


def test_yamaha_cad_bom_roundtrip(tmp_path: Path):
    src = tmp_path / "cad.csv"
    src.write_text("位号,X(mm),Y(mm),旋转,规格型号\nC1,1.5,2.5,90,100nF\nC2-C3,3,4,0,100nF\n", encoding="utf-8")
    rows = parse_table(src)
    assert rows[0].refdes == "C1"
    assert abs(rows[0].x - 1.5) < 1e-6
    simple = simplify_bom(rows)
    assert simple[0].extra["count"] >= 1
    cad = write_yamaha_cad(rows, tmp_path / "yamahaCAD.csv")
    text = cad.read_text(encoding="utf-8")
    assert "P,C1,1.5000,2.5000,90.000,100nF" in text
    bom = write_yamaha_bom(rows, tmp_path / "yamahaBOM.csv")
    assert "规格型号" in bom.read_text(encoding="utf-8-sig")


def test_merge_cad_bom_by_refdes(tmp_path: Path):
    cad = tmp_path / "cad.csv"
    cad.write_text("位号,X(mm),Y(mm),旋转\nR1,10,20,0\n", encoding="utf-8")
    bom = tmp_path / "bom.csv"
    bom.write_text("位号,规格型号\nR1,10k\n", encoding="utf-8")
    merged = merge_cad_bom(parse_table(cad), parse_table(bom))
    assert merged[0].part == "10k"


def test_parse_dxf_lines_and_text(tmp_path: Path):
    dxf = tmp_path / "tiny.dxf"
    dxf.write_text(
        "\n".join(
            [
                "0", "SECTION", "2", "ENTITIES",
                "0", "LINE", "8", "0", "10", "0", "20", "0", "11", "10", "21", "0",
                "0", "CIRCLE", "8", "0", "10", "5", "20", "5", "40", "1",
                "0", "TEXT", "8", "0", "10", "1", "20", "2", "40", "1.2", "1", "R12",
                "0", "ENDSEC", "0", "EOF", "",
            ]
        ),
        encoding="ascii",
    )
    d = parse_dxf(dxf)
    assert any(e.kind == "LINE" for e in d.entities)
    assert any(e.kind == "CIRCLE" for e in d.entities)
    assert any(t.text == "R12" for t in d.texts)
    img, bounds, ppm, mask = rasterize_dxf(d, dpi=120)
    assert img.size[0] > 8 and img.size[1] > 8
    assert mask.max() > 0


def test_panel_array_and_front_back():
    p = Placement("R1", 1.0, 2.0, 0, 2, 1, 0.5, 1, "geom", pads=[(1, 2, 0.4, 0.4)])
    spec = PanelSpec(pitch_x=10, pitch_y=5, count_x=2, count_y=2)
    out = extend_array([p], spec)
    assert len(out) == 4
    xs = sorted({round(q.x, 3) for q in out})
    assert xs == [1.0, 11.0]
    front, back = front_back_pair([p], pitch_x=50)
    assert len(front) == 1 and len(back) == 1
    assert back[0].x == -1.0 + 50 or abs(back[0].x - 49.0) < 1e-6
