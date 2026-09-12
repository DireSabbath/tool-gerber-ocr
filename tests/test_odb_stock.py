from pathlib import Path

from gerber_ocr.cad_cam import parse_ipc2581_layers_text
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import dump_plc, load_plc_ex
from gerber_ocr.match import Placement
from gerber_ocr.odb import (
    gerber_from_odb_features_text,
    looks_like_odb_features,
    parse_odb_matrix_text,
)
from gerber_ocr.view_layers import ViewLayer, view_kind_for


def _p(name, x, y, **kw):
    return Placement(
        name,
        x,
        y,
        kw.get("rot", 0),
        2,
        kw.get("w", 1.0),
        kw.get("h", 0.5),
        1,
        "g",
        pads=[(x - 0.4, y, 0.5, 0.4), (x + 0.4, y, 0.5, 0.4)],
        part=kw.get("part", ""),
        material=kw.get("mat", ""),
        extra=dict(kw.get("extra") or {}),
    )


ODB_FEAT = """# ODB features
$0 r0.5
$1 rect 0.8 0.4
P 1.0 2.0 0 P 0
P 10.0 20.0 0 P 1
L 0 0 5 0 P
"""

IPC_LAYERS = """<?xml version="1.0"?>
<IPC-2581>
  <CadData>
    <Layer name="TOP" layerFunction="SIGNAL" side="TOP" thickness="0.035" material="CU"/>
    <Layer name="PASTE_TOP" layerFunction="SOLDERPASTE" side="TOP"/>
    <Layer name="SILK_TOP" layerFunction="SILKSCREEN" side="TOP"/>
    <Layer name="MASK_TOP" layerFunction="SOLDERMASK" side="TOP"/>
    <Layer name="PROFILE" layerFunction="BOARD_OUTLINE"/>
  </CadData>
</IPC-2581>
"""


def test_odb_features_parse_and_pads_job(tmp_path: Path):
    assert looks_like_odb_features(ODB_FEAT)
    g = gerber_from_odb_features_text(ODB_FEAT, path=str(tmp_path / "top" / "features"))
    assert len(g.flashes) == 2
    assert abs(g.flashes[0].x - 1.0) < 1e-9
    assert abs(g.flashes[0].width - 0.5) < 1e-9
    assert abs(g.flashes[1].width - 0.8) < 1e-9
    assert g.file_function.lower().startswith("filefunction,copper") or "copper" in g.file_function.lower()
    assert len(g.draws) == 1

    inch = "UNITS=INCH\n$0 r0.1\nP 0.1000 0.2000 0 P 0\n"
    gi = gerber_from_odb_features_text(inch, path="features")
    assert abs(gi.flashes[0].x - 2.54) < 1e-6
    assert abs(gi.flashes[0].y - 5.08) < 1e-6

    feat = tmp_path / "features"
    feat.write_text(ODB_FEAT, encoding="ascii")
    pads = run_job(action="odb-pads", input=str(feat), out=str(tmp_path / "odb.plc"))
    assert pads["count"] >= 1
    rows = load_plc_ex(pads["out"])
    assert len(rows) >= 1

    job = tmp_path / "odbjob"
    (job / "steps" / "pcb" / "layers" / "top").mkdir(parents=True)
    (job / "steps" / "pcb" / "layers" / "solder_paste").mkdir(parents=True)
    (job / "steps" / "pcb" / "layers" / "top" / "features").write_text(ODB_FEAT, encoding="ascii")
    (job / "steps" / "pcb" / "layers" / "solder_paste" / "features").write_text(
        "$0 r0.6\nP 2.0 3.0 0 P 0\n", encoding="ascii"
    )
    (job / "matrix").mkdir()
    (job / "matrix" / "matrix").write_text(
        "LAYER {\n NAME=top\n TYPE=SIGNAL\n SIDE=TOP\n}\n"
        "LAYER {\n NAME=solder_paste\n TYPE=SOLDER_PASTE\n SIDE=TOP\n}\n",
        encoding="ascii",
    )
    from gerber_ocr.pipeline import collect_gerbers
    from gerber_ocr.odb import parse_odb_matrix, looks_like_odb_job

    assert looks_like_odb_job(job)
    found = collect_gerbers(job)
    assert len(found) == 2
    mat = parse_odb_matrix(job)
    names = {r["name"] for r in mat}
    assert "top" in names
    assert any(r.get("role") == "paste" for r in mat)

    job_pads = run_job(action="odb-pads", input=str(job), out=str(tmp_path / "job.plc"))
    assert job_pads["layers"] == 2

    from gerber_ocr.load_job import parse_import_path
    from gerber_ocr.gerber import parse_gerber, path_side

    kind, layer = parse_import_path(str(job / "steps" / "pcb" / "layers" / "top" / "features"))
    assert kind == "gerber"
    assert len(layer.flashes) == 2
    parsed = parse_gerber(job / "steps" / "pcb" / "layers" / "top" / "features")
    assert len(parsed.flashes) == 2
    assert path_side(str(job / "steps" / "pcb" / "layers" / "top" / "features")) == "front"
    assert view_kind_for(str(job / "steps" / "pcb" / "layers" / "solder_paste" / "features")) == "paste"


def test_inventory_kitting_shortage(tmp_path: Path):
    plc = dump_plc(
        [
            _p("R1", 1, 2, part="10k", mat="R0603", extra={"feeder": "8mm-1"}),
            _p("R2", 3, 4, part="10k", mat="R0603", extra={"feeder": "8mm-1"}),
            _p("C1", 5, 6, part="100n", mat="C0402", extra={"feeder": "8mm-2"}),
        ],
        tmp_path / "kit.plc",
    )
    inv = tmp_path / "stock.csv"
    inv.write_text(
        "\u7269\u6599\u7f16\u7801,\u6570\u91cf,\u6761\u7801,\u6279\u6b21,\u4ed3\u5e93,\u5e93\u5b58,\u4f9b\u6599\u5668\n"
        "R0603,1,BC-R,LOT-A,WH1,1,8mm-1\n"
        "C0402,10,BC-C,LOT-B,WH1,10,8mm-2\n",
        encoding="utf-8-sig",
    )
    stamped = run_job(
        action="stock-import",
        plc=str(plc),
        input=str(inv),
        out=str(tmp_path / "stamped.plc"),
    )
    assert stamped["matched"] == 3
    rows = {p.refdes: p for p in load_plc_ex(stamped["out"])}
    assert rows["R1"].extra.get("barcode") == "BC-R"
    assert rows["R1"].extra.get("lot") == "LOT-A"
    assert rows["C1"].extra.get("warehouse") == "WH1"

    chk = run_job(
        action="kitting-check",
        plc=str(stamped["out"]),
        input=str(inv),
        out=str(tmp_path / "chk.plc"),
    )
    assert chk["ok"] is False
    assert any(i.get("err") in {"shortage", "stock-missing"} for i in chk["issues"])
    short = [s for s in chk["shortages"] if s["material"] == "R0603"]
    assert short and short[0]["need"] == 2
    assert float(short[0]["have"]) == 1

    xls = run_job(
        action="shortage",
        plc=str(stamped["out"]),
        input=str(inv),
        out=str(tmp_path / "shortage.xlsx"),
    )
    from openpyxl import load_workbook

    ws = load_workbook(xls["xlsx"]).active
    mats = [ws.cell(6 + i, 1).value for i in range(1, 6) if ws.cell(6 + i, 1).value]
    assert "R0603" in mats


def test_ipc2581_layers_roles(tmp_path: Path):
    rows = parse_ipc2581_layers_text(IPC_LAYERS)
    by = {r["name"]: r for r in rows}
    assert by["TOP"]["role"] == "copper"
    assert by["TOP"]["thickness"] == "0.035"
    assert by["TOP"]["material"] == "CU"
    assert by["PASTE_TOP"]["role"] == "paste"
    assert by["SILK_TOP"]["role"] == "silk"
    assert by["MASK_TOP"]["role"] == "mask"
    assert by["PROFILE"]["role"] == "outline"
    xml = tmp_path / "layers.xml"
    xml.write_text(IPC_LAYERS, encoding="utf-8")
    info = run_job(action="ipc2581-layers", input=str(xml), out=str(tmp_path / "layers.json"))
    assert info["layers"] == 5

    from gerber_ocr.cam_ops import apply_layer_roles

    layers = [
        ViewLayer("t", "TOP", "gerber", (255, 0, 0), path="TOP", view_kind="unknown"),
        ViewLayer("p", "PASTE_TOP", "gerber", (0, 255, 0), path="PASTE_TOP", view_kind="unknown"),
        ViewLayer("m", "MASK_TOP", "gerber", (0, 0, 255), path="MASK_TOP", view_kind="unknown"),
    ]
    n = apply_layer_roles(layers, rows)
    assert n == 3
    kinds = {la.name: la.view_kind for la in layers}
    assert kinds["TOP"] == "copper"
    assert kinds["PASTE_TOP"] == "paste"
    assert kinds["MASK_TOP"] == "mask"

    mat = parse_odb_matrix_text("LAYER {\n NAME=bot\n TYPE=SIGNAL\n SIDE=BOTTOM\n}\n")
    assert mat[0]["side"] == "B"
    assert mat[0]["role"] == "copper"
