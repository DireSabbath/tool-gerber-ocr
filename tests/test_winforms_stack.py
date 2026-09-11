from pathlib import Path

from gerber_ocr import desktop, winforms_host, winforms_preview
from gerber_ocr.view_layers import COORD_NAME


ROOT = Path(__file__).resolve().parents[1]
CS = list((ROOT / "desktop_win").glob("*.cs"))


def _cs() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in CS)


def test_winforms_project_is_gerview_stack():
    csproj = (ROOT / "desktop_win" / "GerberOcr.Desktop.csproj").read_text(encoding="utf-8")
    assert "net472" in csproj
    assert "UseWindowsForms" in csproj
    src = _cs()
    assert "DrawMouseCross" in src
    assert "DrawReversibleLine" in src
    assert "Graphics.Clear" in src or "g.Clear" in src
    assert "OnMono" in src
    assert "DrawReversibleFrame" in src
    assert "pcbImagePanel" in src
    assert "PcbImagePanel_MouseMove" in src
    assert "PcbImagePanel_MouseWheel" in src
    assert "PcbImagePanel_Scroll" in src
    assert "ScaleFactorX" in src
    assert "AutoScroll" in src
    assert "BackgroundWorker" in src
    assert "scaleToolStripStatusLabel" in src
    assert "LayerNameToolStripStatusLabel" in src
    assert "数据准备中" in src
    assert "Gerber 位号识别" in src
    assert "相对坐标" in src
    assert "移动量" in src
    assert "进板方式" in src
    assert "cad与bom" not in src
    assert "by_QQ" not in src
    assert "tkinter" not in src.lower()
    assert "tk.Canvas" not in src
    assert "place(height" not in src


def test_winforms_host_title_and_launch_hook():
    assert winforms_host.APP_TITLE == "Gerber 位号识别"
    assert winforms_host.EXE_NAME == "GerberOcr.Desktop.exe"
    host = Path(winforms_host.__file__).read_text(encoding="utf-8")
    desk = Path(desktop.__file__).read_text(encoding="utf-8")
    assert "cad与bom" not in host
    assert "by_QQ" not in host
    assert "launch_winforms" in desk
    assert "CadApp(" in desk[desk.find("def launch") :]
    assert "--root" in host
    assert "net472" in host
    assert "缺少 GerberOcr.Desktop.exe" in desk


def test_winforms_preview_writes_bitmap(tmp_path):
    gbx = tmp_path / "mini.gbx"
    gbx.write_text(
        "%FSLAX25Y25*%\n%MOMM*%\n%ADD10C,1.0*%\nD10*\nX0Y0D03*\nX10000Y10000D03*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    meta = winforms_preview.write_preview(gbx, png)
    assert png.is_file() and png.stat().st_size > 100
    assert png.with_suffix(".meta").is_file()
    assert png.with_suffix(".layers").is_file()
    assert png.with_suffix(".plc").is_file()
    assert meta["layer_name"] == "mini"
    assert "ppm" in meta
    names = [row["name"] for row in meta["layers"]]
    assert COORD_NAME == "坐标层"
    assert COORD_NAME in names
    layers_txt = png.with_suffix(".layers").read_text(encoding="utf-8")
    assert COORD_NAME in layers_txt
    plc = png.with_suffix(".plc").read_text(encoding="utf-8")
    assert plc.splitlines()[0].startswith("refdes")
    assert meta["placements"] >= 1


def test_winforms_preview_111_and_lamp(tmp_path):
    lv = ROOT / "111"
    lamp = ROOT / "灯板.gbx"
    if not lv.is_dir():
        return
    png = tmp_path / "111.png"
    meta = winforms_preview.write_preview(lv, png)
    assert png.is_file() and png.stat().st_size > 1000
    assert meta["layer_name"] == "111"
    names = [row["name"] for row in meta["layers"]]
    assert COORD_NAME in names
    assert any("gtl" in n.lower() for n in names)
    assert meta["placements"] >= 300
    plc = png.with_suffix(".plc").read_text(encoding="utf-8")
    assert len(plc.splitlines()) >= 300
    if lamp.is_file():
        png2 = tmp_path / "lamp.png"
        meta2 = winforms_preview.write_preview(lamp, png2)
        assert png2.is_file() and png2.stat().st_size > 1000
        assert meta2["placements"] >= 100
