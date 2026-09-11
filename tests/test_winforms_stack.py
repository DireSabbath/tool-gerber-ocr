from pathlib import Path

from gerber_ocr import desktop, winforms_host, winforms_preview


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
    assert "pcbImagePanel" in src
    assert "PcbImagePanel_MouseMove" in src
    assert "Gerber 位号识别" in src
    assert "相对坐标" in src
    assert "移动量" in src
    assert "进板方式" in src
    assert "cad与bom" not in src
    assert "by_QQ" not in src
    assert "tkinter" not in src.lower()


def test_winforms_host_title_and_launch_hook():
    assert winforms_host.APP_TITLE == "Gerber 位号识别"
    assert winforms_host.EXE_NAME == "GerberOcr.Desktop.exe"
    host = Path(winforms_host.__file__).read_text(encoding="utf-8")
    desk = Path(desktop.__file__).read_text(encoding="utf-8")
    assert "cad与bom" not in host
    assert "by_QQ" not in host
    assert "launch_winforms" in desk
    assert "CadApp(" in desk[desk.find("def launch") :]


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
    assert meta["layer_name"] == "mini"
    assert "ppm" in meta
