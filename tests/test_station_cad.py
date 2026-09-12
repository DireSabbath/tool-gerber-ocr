from pathlib import Path

from gerber_ocr.cad_cam import (
    parse_hyperlynx_text,
    parse_ipc2581_pads_text,
    parse_pulsonix_text,
    parse_target3001_text,
)
from gerber_ocr.gerview import STATION_HEADER
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import (
    assign_stations,
    dump_plc,
    load_plc_ex,
    origin_from_fiducials,
    stamp_polar_from_pads,
    write_autotronik_csv,
    write_quad_csv,
    write_station_list,
)
from gerber_ocr.match import Placement
from gerber_ocr.odb import gerber_from_odb_features_text, looks_like_odb_features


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


def test_assign_stations_and_excel(tmp_path: Path):
    rows = [
        _p("R1", 1, 2, part="10k", mat="303", extra={"feeder": "8mm"}),
        _p("R2", 3, 4, part="10k", mat="303", extra={"feeder": "8mm"}),
        _p("C1", 5, 6, part="100nF", mat="401", extra={"feeder": "8mm"}),
        _p("FID1", 0, 0, extra={"fid": "1"}),
    ]
    n = assign_stations(rows)
    assert n == 3
    assert rows[0].extra["station"] == rows[1].extra["station"] == "1"
    assert rows[2].extra["station"] == "2"
    assert "station" not in (rows[3].extra or {})
    xlsx = write_station_list(rows, tmp_path / "st.xlsx", program="P1", side="T")
    from openpyxl import load_workbook

    ws = load_workbook(xlsx).active
    r0 = int(STATION_HEADER["start_row"]) + 1
    by_mat = {}
    for i in range(2):
        by_mat[str(ws.cell(r0 + i, 3).value)] = ws.cell(r0 + i, 1).value
    assert by_mat["303"] == 1
    assert by_mat["401"] == 2
    plc = dump_plc(rows, tmp_path / "in.plc")
    info = run_job(action="assign-station", plc=str(plc), out=str(tmp_path / "out.plc"))
    assert info["assigned"] == 0
    back = load_plc_ex(tmp_path / "out.plc")
    assert {p.refdes: p.extra.get("station") for p in back if p.refdes != "FID1"} == {
        "R1": "1",
        "R2": "1",
        "C1": "2",
    }


def test_fiducial_origin_and_polar(tmp_path: Path):
    rows = [
        _p("FID1", 10, 20, extra={"fid": "1"}),
        _p("FID2", 10, 30, extra={"fid": "1"}),
        _p("R1", 15, 25, part="0603"),
    ]
    moved, origin = origin_from_fiducials(rows)
    assert origin == (10.0, 20.0)
    by = {p.refdes: p for p in moved}
    assert abs(by["FID1"].x) < 1e-6 and abs(by["FID1"].y) < 1e-6
    assert abs(by["FID2"].x - 10) < 1e-6 and abs(by["FID2"].y) < 1e-6
    assert abs(by["R1"].x - 5) < 1e-6 and abs(by["R1"].y + 5) < 1e-6
    assert by["R1"].extra.get("origin") == "fiducial"
    polar_src = [_p("R1", 15, 25, part="0603")]
    n = stamp_polar_from_pads(polar_src)
    assert n == 1
    assert abs(float(polar_src[0].extra["polar_x"]) + 0.4) < 1e-6
    assert abs(float(polar_src[0].extra["polar_y"])) < 1e-6
    plc = dump_plc(rows, tmp_path / "fid.plc")
    info = run_job(action="fiducial-origin", plc=str(plc), out=str(tmp_path / "orig.plc"))
    assert info["origin"] == (10.0, 20.0)
    polar = run_job(action="polar-from-pads", plc=str(tmp_path / "orig.plc"), out=str(tmp_path / "polar.plc"))
    assert polar["assigned"] >= 1


def test_target_pulsonix_hyperlynx(tmp_path: Path):
    tgt = parse_target3001_text(
        "# TARGET 3001!\nUNITS: mm\nRefDes;X;Y;Rotation;Layer;Value;Package\nR1;10.0;20.0;90;TOP;10k;0603\n"
    )
    assert tgt[0].refdes == "R1"
    assert abs(tgt[0].x - 10) < 1e-9
    assert abs(tgt[0].rotation - 90) < 1e-9
    assert tgt[0].extra.get("cad") == "TARGET3001"
    pul = parse_pulsonix_text(
        '# Pulsonix Pick Place\n"Component ID","X Coordinate","Y Coordinate","Rotation","Side","Part Name"\n'
        '"C1","1.5","2.5","0","Bottom","0402"\n'
    )
    assert pul[0].refdes == "C1"
    assert abs(pul[0].x - 1.5) < 1e-9
    assert pul[0].extra.get("side") == "B"
    hyp = parse_hyperlynx_text(
        "VERSION HYPERLYNX 2.0\n{COMPONENT U1\nX=1000\nY=2000\nROTATION=90\nLAYER=TOP\nPACKAGE=SOIC8\n}\n"
    )
    assert hyp[0].refdes == "U1"
    assert abs(hyp[0].x - 25.4) < 1e-6
    assert abs(hyp[0].y - 50.8) < 1e-6
    assert abs(hyp[0].rotation - 90) < 1e-9
    src = tmp_path / "t.csv"
    src.write_text("RefDes;X;Y;Rotation;Layer;Value\nR9;3;4;0;TOP;1k\n", encoding="utf-8")
    info = run_job(action="target-import", input=str(src), out=str(tmp_path / "t.plc"))
    assert info["added"] == 1
    psrc = tmp_path / "p.csv"
    psrc.write_text(
        '"Component ID","X","Y","Rotation","Side","Part Name"\n"R2","8","9","0","Top","0603"\n',
        encoding="utf-8",
    )
    pinfo = run_job(action="pulsonix-import", input=str(psrc), out=str(tmp_path / "p.plc"))
    assert pinfo["added"] == 1
    hsrc = tmp_path / "b.hyp"
    hsrc.write_text("{COMPONENT R3\nX=10mm\nY=20mm\nROTATION=0\nLAYER=TOP\n}\n", encoding="utf-8")
    hinfo = run_job(action="hyperlynx-import", input=str(hsrc), out=str(tmp_path / "h.plc"))
    assert hinfo["added"] == 1
    back = load_plc_ex(tmp_path / "h.plc")
    assert abs(back[0].x - 10) < 1e-6


def test_odb_text_ipc_text_and_machine_csv(tmp_path: Path):
    text = "$0 r0.2\nT 1.5 2.5 0 P HELLO\n"
    assert looks_like_odb_features(text)
    g = gerber_from_odb_features_text(text, path="top/features")
    assert any(getattr(f, "function", "") == "Text" for f in g.flashes)
    assert abs(g.flashes[0].x - 1.5) < 1e-9
    xml = """<?xml version="1.0"?>
<IPC-2581>
  <CadHeader units="MILLIMETER"/>
  <CadData>
    <PadStack name="SMD"><Circle diameter="0.5"/></PadStack>
    <Pad padStack="SMD"><Location x="1.0" y="2.0"/></Pad>
    <Text x="5.0" y="6.0"/>
  </CadData>
</IPC-2581>
"""
    ipc = parse_ipc2581_pads_text(xml)
    fns = [getattr(f, "function", "") for f in ipc.flashes]
    assert "Text" in fns
    src = [_p("R1", 1, 2, part="0603", extra={"side": "T"})]
    assert write_autotronik_csv(src, tmp_path / "a.csv").read_text(encoding="utf-8").startswith("#AUTOTRONIK")
    assert write_quad_csv(src, tmp_path / "q.csv").read_text(encoding="utf-8").startswith("#QUAD")
    plc = dump_plc(src, tmp_path / "m.plc")
    a = run_job(action="autotronik-export", plc=str(plc), out=str(tmp_path / "ae.csv"))
    q = run_job(action="quad-export", plc=str(plc), out=str(tmp_path / "q.csv"))
    assert Path(a["out"]).read_text(encoding="utf-8").startswith("#AUTOTRONIK")
    assert Path(q["out"]).read_text(encoding="utf-8").startswith("#QUAD")
