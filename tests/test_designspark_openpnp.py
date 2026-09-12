from pathlib import Path

from gerber_ocr.cad_cam import parse_designspark_pnp_text, parse_geda_pcb_text
from gerber_ocr.excellon import looks_like_excellon, parse_excellon_text
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import dump_plc, load_plc_ex, write_openpnp_csv
from gerber_ocr.match import Placement
from gerber_ocr.odb import gerber_from_odb_features_text, looks_like_odb_features

DSP = """# DesignSpark PCB Pick and Place
Designator,Layer,Mid X,Mid Y,Rotation,Comment,Footprint
R1,Top,10.000,20.000,90,10k,R0603
C1,Bottom,15.000,25.000,0,100n,C0402
"""

GEDA = """# gEDA PCB
Element["" "R0603" "R1" "10k" 10000 20000 0 0 0 100 ""]
Element["" "C0402" "C1" "100n" 15000 25000 0 0 0 100 ""]
"""


def _p(name, x, y, **kw):
    return Placement(
        name,
        x,
        y,
        kw.get("rot", 0),
        2,
        1.0,
        0.5,
        1,
        "g",
        part=kw.get("part", ""),
        extra=dict(kw.get("extra") or {}),
    )


def test_designspark_and_geda_import(tmp_path: Path):
    rows = {p.refdes: p for p in parse_designspark_pnp_text(DSP)}
    assert abs(rows["R1"].x - 10) < 1e-9
    assert abs(rows["R1"].rotation - 90) < 1e-9
    assert rows["C1"].extra.get("side") == "B"
    dsp = tmp_path / "board.csv"
    dsp.write_text(DSP, encoding="utf-8")
    imp = run_job(action="designspark-import", input=str(dsp), out=str(tmp_path / "d.plc"))
    assert imp["added"] == 2
    geda = parse_geda_pcb_text(GEDA)
    by = {p.refdes: p for p in geda}
    assert abs(by["R1"].x - 2.54) < 1e-6
    assert abs(by["R1"].y - 5.08) < 1e-6
    assert by["R1"].part == "10k"
    pcb = tmp_path / "board.pcb"
    pcb.write_text(GEDA, encoding="utf-8")
    gimp = run_job(action="geda-import", input=str(pcb), out=str(tmp_path / "g.plc"))
    assert gimp["added"] == 2


def test_openpnp_odb_fid_excellon_route(tmp_path: Path):
    src = [_p("R1", 1.25, 2.5, rot=90, part="10k", extra={"side": "T"})]
    text = write_openpnp_csv(src, tmp_path / "o.csv").read_text(encoding="utf-8")
    assert text.startswith("#OpenPnP")
    assert "R1,1.2500,2.5000,90.000,Top,10k" in text
    job = run_job(action="openpnp-export", plc=str(dump_plc(src, tmp_path / "p.plc")), out=str(tmp_path / "o2.csv"))
    assert Path(job["out"]).read_text(encoding="utf-8").startswith("#OpenPnP")
    feat = "$0 r1.0\nFID 1.0 2.0 0 P\nC 3.0 4.0 0 P 0\n"
    assert looks_like_odb_features(feat)
    g = gerber_from_odb_features_text(feat, path="top/features")
    assert any(getattr(f, "function", "") == "Fiducial" for f in g.flashes)
    assert any(abs(f.x - 3.0) < 1e-9 for f in g.flashes)
    ica = "ICA\nM71\nT01C0.800\n%\nT01\nG00X1.0Y2.0\nG01X3.0Y2.0\nX5.0Y2.0\nM30\n"
    assert looks_like_excellon(ica, path="slot.ncd")
    drill = parse_excellon_text(ica, path="slot.ncd")
    assert not any(abs(f.x - 1.0) < 1e-9 and abs(f.y - 2.0) < 1e-9 for f in drill.flashes)
    assert len(drill.draws) == 2
    assert abs(drill.draws[0].x0 - 1.0) < 1e-9
    assert abs(drill.draws[0].x1 - 3.0) < 1e-9
    assert abs(drill.draws[1].x1 - 5.0) < 1e-9
    g85 = parse_excellon_text(
        "M48\nMETRIC,TZ\nT01C0.800\n%\nT01\nX1.0Y2.0G85X3.0Y2.0\nM30\n",
        path="slot.drl",
    )
    assert len(g85.flashes) == 2
    assert len(g85.draws) == 1
