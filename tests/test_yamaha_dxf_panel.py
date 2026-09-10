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


def test_parse_dxf_insert_block(tmp_path: Path):
    from gerber_ocr.dxf_io import clear_dxf_cache, parse_dxf, placements_from_dxf
    dxf = tmp_path / "block.dxf"
    dxf.write_text(
        "\n".join(
            [
                "0", "SECTION", "2", "BLOCKS",
                "0", "BLOCK", "2", "REF", "10", "0", "20", "0",
                "0", "TEXT", "8", "0", "10", "0", "20", "0", "40", "1", "1", "R99",
                "0", "ENDBLK",
                "0", "ENDSEC",
                "0", "SECTION", "2", "ENTITIES",
                "0", "INSERT", "2", "REF", "10", "10", "20", "20", "50", "0",
                "0", "ENDSEC", "0", "EOF", "",
            ]
        ),
        encoding="ascii",
    )
    clear_dxf_cache()
    d = parse_dxf(dxf)
    rows = placements_from_dxf(d)
    assert any(p.refdes == "R99" for p in rows)
    hit = next(p for p in rows if p.refdes == "R99")
    assert abs(hit.x - 10.0) < 1e-6
    assert abs(hit.y - 20.0) < 1e-6
    again = parse_dxf(dxf)
    assert again is d


def test_parse_dxf_cache_same_object(tmp_path: Path):
    from gerber_ocr.dxf_io import clear_dxf_cache, parse_dxf
    dxf = tmp_path / "tiny.dxf"
    dxf.write_text(
        "0\nSECTION\n2\nENTITIES\n0\nTEXT\n8\n0\n10\n1\n20\n2\n1\nC1\n0\nENDSEC\n0\nEOF\n",
        encoding="ascii",
    )
    clear_dxf_cache()
    a = parse_dxf(dxf)
    b = parse_dxf(dxf)
    assert a is b


def test_parse_dxf_nested_insert_ellipse_dimension_hatch(tmp_path: Path):
    from gerber_ocr.dxf_io import clear_dxf_cache, parse_dxf, placements_from_dxf, rasterize_dxf

    nested = tmp_path / "nested.dxf"
    nested.write_text(
        "\n".join(
            [
                "0", "SECTION", "2", "BLOCKS",
                "0", "BLOCK", "2", "INNER", "10", "0", "20", "0",
                "0", "TEXT", "8", "0", "10", "0", "20", "0", "40", "1", "1", "U7",
                "0", "ENDBLK",
                "0", "BLOCK", "2", "OUTER", "10", "0", "20", "0",
                "0", "INSERT", "2", "INNER", "10", "5", "20", "6",
                "0", "ENDBLK",
                "0", "ENDSEC",
                "0", "SECTION", "2", "ENTITIES",
                "0", "INSERT", "2", "OUTER", "10", "10", "20", "20",
                "0", "ENDSEC", "0", "EOF", "",
            ]
        ),
        encoding="ascii",
    )
    clear_dxf_cache()
    d = parse_dxf(nested)
    rows = placements_from_dxf(d)
    hit = next(p for p in rows if p.refdes == "U7")
    assert abs(hit.x - 15.0) < 1e-6
    assert abs(hit.y - 26.0) < 1e-6

    rich = tmp_path / "rich.dxf"
    rich.write_text(
        "\n".join(
            [
                "0", "SECTION", "2", "ENTITIES",
                "0", "ELLIPSE", "10", "0", "20", "0", "11", "8", "21", "0", "40", "0.5", "41", "0", "42", "6.283185307179586",
                "0", "DIMENSION", "13", "0", "23", "0", "14", "10", "24", "0", "11", "5", "21", "2", "1", "<>",
                "0", "HATCH", "10", "0", "20", "0", "10", "4", "20", "0", "10", "4", "20", "3", "10", "0", "20", "3",
                "0", "POLYLINE",
                "0", "VERTEX", "10", "0", "20", "0",
                "0", "VERTEX", "10", "8", "20", "0",
                "0", "SEQEND",
                "0", "MTEXT", "8", "0", "10", "1", "20", "2", "3", "R", "1", "88",
                "0", "ENDSEC", "0", "EOF", "",
            ]
        ),
        encoding="ascii",
    )
    clear_dxf_cache()
    d = parse_dxf(rich)
    kinds = {e.kind for e in d.entities}
    assert "ELLIPSE" in kinds
    assert any(e.kind == "POLY" for e in d.entities)
    assert any(t.text == "10.000" for t in d.texts)
    assert any(t.text == "R88" for t in d.texts)
    img, bounds, ppm, mask = rasterize_dxf(d, dpi=120)
    assert img.size[0] > 8 and img.size[1] > 8
    assert mask.max() > 0


def test_parse_binary_dxf_line_and_text(tmp_path: Path):
    from gerber_ocr.dxf_io import (
        BINARY_DXF_MAGIC,
        clear_dxf_cache,
        is_binary_dxf,
        parse_dxf,
        placements_from_dxf,
        write_binary_dxf,
    )

    path = tmp_path / "silk.bin.dxf"
    write_binary_dxf(
        path,
        [
            (0, "SECTION"),
            (2, "ENTITIES"),
            (0, "LINE"),
            (8, "0"),
            (10, "0"),
            (20, "0"),
            (11, "10"),
            (21, "0"),
            (0, "TEXT"),
            (8, "0"),
            (10, "1.5"),
            (20, "2.5"),
            (40, "1.2"),
            (1, "R12"),
            (0, "ENDSEC"),
            (0, "EOF"),
        ],
    )
    assert path.read_bytes().startswith(BINARY_DXF_MAGIC)
    assert is_binary_dxf(path)
    clear_dxf_cache()
    d = parse_dxf(path)
    assert any(e.kind == "LINE" for e in d.entities)
    rows = placements_from_dxf(d)
    hit = next(p for p in rows if p.refdes == "R12")
    assert abs(hit.x - 1.5) < 1e-6
    assert abs(hit.y - 2.5) < 1e-6


def test_expand_glued_refdes_from_placement_column():
    assert expand_refdes("M7M8M9M10") == ["M7", "M8", "M9", "M10"]
    assert expand_refdes("Q27Q41Q43") == ["Q27", "Q41", "Q43"]
    assert expand_refdes("R65R125") == ["R65", "R125"]
    assert expand_refdes("LED12") == ["LED12"]
    assert expand_refdes("U12A") == ["U12A"]


def test_parse_table_skips_title_and_yamaha_dollar_header(tmp_path: Path):
    cad = tmp_path / "yamahaCAD.csv"
    cad.write_text(
        "$$ YAMAHA CAD\nP,NAME,X,Y,R,PART\nP,C1,1.5,2.5,90,100nF\n",
        encoding="utf-8",
    )
    rows = parse_table(cad)
    assert rows[0].refdes == "C1"
    assert abs(rows[0].x - 1.5) < 1e-9
    assert rows[0].part == "100nF"
    bom = tmp_path / "bom.csv"
    bom.write_text(
        "BOM title\n\n"
        + "\u4f4d\u53f7,\u89c4\u683c\u578b\u53f7\nC1-C3,100nF\n",
        encoding="utf-8",
    )
    rows = parse_table(bom)
    assert rows[0].refdes == "C1-C3"
    assert rows[0].part == "100nF"


def test_parse_xlsx_cad_and_bom_title_rows(tmp_path: Path):
    from openpyxl import Workbook
    from gerber_ocr.yamaha import expand_refdes, merge_cad_bom

    cad = tmp_path / "cad.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "cover"
    ws.append(["cover"])
    data = wb.create_sheet("coords")
    data.append(["\u4f4d\u53f7", "X(mm)", "Y(mm)", "\u65cb\u8f6c", "\u89c4\u683c\u578b\u53f7"])
    data.append(["M7", 1.1, 2.2, 0, ""])
    data.append(["M8", 3.3, 4.4, 90, ""])
    data.append(["M9", 5.5, 6.6, 180, ""])
    wb.save(cad)
    rows = parse_table(cad)
    assert [r.refdes for r in rows] == ["M7", "M8", "M9"]
    assert abs(rows[0].x - 1.1) < 1e-9

    bom = tmp_path / "bom.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["B01 BOM"])
    ws.append([])
    ws.append(
        [
            "\u7269\u6599\u7f16\u7801",
            "\u89c4\u683c\u578b\u53f7",
            "\u7ec4\u6210\u7528\u91cf",
            "\u8d34\u7247\u4f4d\u7f6e",
        ]
    )
    ws.append(["303000407", "10k", 3, "M7M8M9"])
    wb.save(bom)
    brows = parse_table(bom)
    assert len(brows) == 1
    assert brows[0].part == "10k"
    assert brows[0].extra.get("material") == "303000407"
    assert brows[0].extra.get("qty") == "3"
    assert expand_refdes(brows[0].refdes) == ["M7", "M8", "M9"]
    merged = merge_cad_bom(rows, brows)
    assert [m.part for m in merged] == ["10k", "10k", "10k"]


def test_parse_xls_glued_placement_column():
    from gerber_ocr.yamaha import expand_refdes

    src = Path(__file__).parent / "fixtures" / "video05_bom.xls"
    rows = parse_table(src)
    assert len(rows) == 2
    assert rows[0].part == "10k"
    assert rows[0].extra.get("material") == "303000407"
    assert expand_refdes(rows[0].refdes) == ["M7", "M8", "M9"]
    assert expand_refdes(rows[1].refdes) == ["Q27", "Q41", "Q43"]


def test_parse_table_csv_named_xls(tmp_path: Path):
    src = tmp_path / "coord.xls"
    src.write_text("\u4f4d\u53f7,X(mm),Y(mm)\nR2,3,4\n", encoding="utf-8")
    rows = parse_table(src)
    assert rows[0].refdes == "R2"
    assert abs(rows[0].x - 3) < 1e-9


def test_merge_result_lines_expand_glued_bom():
    from gerber_ocr.yamaha import TableRow, bom_cad_report, merge_result_lines

    cad = [
        TableRow(refdes="M7", x=97.75, y=125.17, rotation=180),
        TableRow(refdes="R1", x=1.0, y=2.0, rotation=0),
    ]
    bom = [
        TableRow(refdes="M7M8M9", part="10k"),
        TableRow(refdes="Q27Q41", part="4.7K"),
    ]
    report = bom_cad_report(cad, bom)
    lines = merge_result_lines(cad, report)
    assert any("M7 10k" in s and "OK" in s for s in lines)
    assert any("R1" in s and "CAD\u6709/BOM\u65e0" in s for s in lines)
    names = [s.split()[1] for s in lines if "BOM\u6709/CAD\u65e0" in s]
    assert names == ["M8", "M9", "Q27", "Q41"]
