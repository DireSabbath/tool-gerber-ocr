from pathlib import Path

from gerber_ocr.cad_cam import (
    apply_cad_panel,
    parse_ipc2581_panel_text,
    parse_odb_stephdr_text,
)
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import dump_plc, load_plc_ex, write_aoi_csv
from gerber_ocr.match import Placement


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


IPC_PANEL = """<?xml version="1.0"?>
<IPC-2581>
  <CadHeader units="MILLIMETER"/>
  <CadData>
    <Step>
      <StepRepeat x="0" y="0" nx="2" ny="1" dx="10" dy="0"/>
      <Component refDes="R1" packageRef="RES0603" layerRef="TOP">
        <Xform x="1.0" y="2.0" rotation="90"/>
      </Component>
    </Step>
  </CadData>
</IPC-2581>
"""


def test_ipc2581_step_repeat_expands(tmp_path: Path):
    spec = parse_ipc2581_panel_text(IPC_PANEL)
    assert spec.get("nx") == 2
    assert abs(spec.get("dx") - 10) < 1e-9
    xml = tmp_path / "panel.xml"
    xml.write_text(IPC_PANEL, encoding="utf-8")
    imp = run_job(action="ipc2581-import", input=str(xml), out=str(tmp_path / "p.plc"))
    assert imp.get("copies") == 2
    rows = load_plc_ex(imp["out"])
    assert len(rows) == 2
    xs = sorted(p.x for p in rows)
    assert abs(xs[0] - 1.0) < 1e-9
    assert abs(xs[1] - 11.0) < 1e-9
    seed = dump_plc([_p("R1", 1, 2)], tmp_path / "one.plc")
    pan = run_job(action="ipc2581-panel", plc=str(seed), input=str(xml), out=str(tmp_path / "exp.plc"))
    assert pan["copies"] == 2
    assert len(load_plc_ex(pan["out"])) == 2


def test_odb_stephdr_repeats(tmp_path: Path):
    text = (
        "UNITS=MM\n"
        "REPEAT {\n X=0\n Y=0\n}\n"
        "REPEAT {\n X=50\n Y=0\n}\n"
    )
    spec = parse_odb_stephdr_text(
        "UNITS=MM\nREPEAT {\n X=0\n Y=0\n}\nREPEAT {\n X=50\n Y=0\n}\n"
    )
    assert len(spec.get("instances") or []) == 2
    job = tmp_path / "odb"
    (job / "steps" / "pcb" / "layers" / "comp_+_top").mkdir(parents=True)
    (job / "steps" / "pcb" / "layers" / "comp_+_top" / "components").write_text(
        "CMP 0 1.0 2.0 0 N N R1 ;0603\n", encoding="ascii"
    )
    (job / "steps" / "pcb" / "stephdr").write_text(
        "UNITS=MM\nREPEAT {\n X=0\n Y=0\n}\nREPEAT {\n X=50\n Y=0\n}\n",
        encoding="ascii",
    )
    odb = run_job(action="odb-import", input=str(job), out=str(tmp_path / "odb.plc"))
    assert odb.get("copies") == 2
    rows = load_plc_ex(odb["out"])
    assert len(rows) == 2
    xs = sorted(p.x for p in rows)
    assert abs(xs[0] - 1.0) < 1e-9
    assert abs(xs[1] - 51.0) < 1e-9


def test_aoi_export(tmp_path: Path):
    src = [_p("R1", 1.25, 2.5, rot=90, part="10k", extra={"side": "B"})]
    path = write_aoi_csv(src, tmp_path / "aoi.csv", side="T")
    text = path.read_text(encoding="utf-8")
    assert "#AOI" in text
    assert "Ref,X,Y,R,Side,Part" in text
    job = run_job(action="aoi-export", plc=str(dump_plc(src, tmp_path / "a.plc")), out=str(tmp_path / "a2.csv"))
    assert "R1" in Path(job["out"]).read_text(encoding="utf-8")
    back = run_job(action="pnp-import", input=str(path), out=str(tmp_path / "aoi.plc"))
    got = load_plc_ex(back["out"])[0]
    assert abs(got.x - 1.25) < 1e-9
    assert got.extra.get("side") == "B"
