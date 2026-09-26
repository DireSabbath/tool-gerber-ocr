import base64
import zipfile
from pathlib import Path

from pack.export_yuhua_ui import (
    UI_ENTRIES,
    build_ui_zip,
    control_names,
    manifest_has_existing_assets,
    patch_release_body,
    patch_ui_manifest,
    visual_text,
)

ROOT = Path(__file__).resolve().parents[1]

_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _installer(path: Path, *, ini: bytes = b"password=secret\n") -> None:
    with zipfile.ZipFile(path, "w") as zf:
        for name in UI_ENTRIES:
            blob = b"MZ-ui"
            if name == "config/GerViewConfig_Config.xml":
                blob = (
                    "<?xml version='1.0'?><DeviceSetting>"
                    "<坐标字体>微软雅黑</坐标字体>"
                    "<MyColorSerialized>FFFF0000</MyColorSerialized>"
                    "<坐标层默认颜色透明度>50</坐标层默认颜色透明度>"
                    "</DeviceSetting>"
                ).encode("utf-8")
            elif name == "GerView.dll":
                blob = (
                    b"MZ\0pcbImagePanel\0"
                    + "选择相同焊盘ToolStripMenuItem".encode("utf-8")
                    + b"\0SmtOcrForm\0"
                    + _PNG
                )
            elif name.endswith(".dll"):
                blob = b"MZ" + name.encode("utf-8")
            zf.writestr(name.replace("/", "\\"), blob)
        zf.writestr("config\\YHBomCad.ini", ini)
        zf.writestr("BomMerger.dll", b"MZ-machine")
        zf.writestr("unins000.exe", b"MZ-uninst")
        zf.writestr("bomdb.mdb", b"db")


def test_ui_zip_keeps_viewer_and_drops_secrets(tmp_path: Path) -> None:
    src = tmp_path / "yuhua-smt-install.zip"
    dest = tmp_path / "yuhua-ui.zip"
    _installer(src, ini=b"The_server=192.168.109.127\npassword=qpxolfdktdrtvqqcoymixdowoxhbyvjhohkkxpqr\n")
    build_ui_zip(src, dest)
    with zipfile.ZipFile(dest) as zf:
        names = set(zf.namelist())
        blob = b"".join(zf.read(n) for n in zf.namelist())
    assert "ui/GerView.dll" in names
    assert "ui/羽华SMT快速编程系统.exe" in names
    assert "ui/config/GerViewConfig_Config.xml" in names
    assert "style/layout.txt" in names
    assert "style/visual.txt" in names
    assert "style/icons/favicon.ico" in names
    assert any(n.startswith("style/icons/GerView-") and n.endswith(".png") for n in names)
    assert not any("YHBomCad.ini" in n or n.endswith(".mdb") or "BomMerger" in n or "unins000" in n for n in names)
    assert b"qpxolfdktdrtvqqcoymixdowoxhbyvjhohkkxpqr" not in blob
    visual = zipfile.ZipFile(dest).read("style/visual.txt").decode("utf-8")
    assert "微软雅黑" in visual
    assert "FFFF0000" in visual
    controls = zipfile.ZipFile(dest).read("style/controls.txt").decode("utf-8")
    assert "pcbImagePanel" in controls
    assert "选择相同焊盘ToolStripMenuItem" in controls
    assert "SmtOcrForm" in controls


def test_secret_ini_cannot_ride_along_inside_a_ui_dll(tmp_path: Path) -> None:
    src = tmp_path / "bad.zip"
    _installer(src)
    with zipfile.ZipFile(src, "a") as zf:
        zf.writestr("GerView.dll", b"password=t-admin123!")
    try:
        build_ui_zip(src, tmp_path / "out.zip")
    except RuntimeError as exc:
        assert "secret" in str(exc)
    else:
        raise AssertionError("secret marker was packed")


def test_control_names_and_visual_tags() -> None:
    names = control_names(b"\0horizonalRuler\0noise bar\0GerberForm\0")
    assert names == ["horizonalRuler", "GerberForm"]
    text = visual_text("<坐标字体>微软雅黑</坐标字体>".encode("utf-8"))
    assert "坐标字体: 微软雅黑" in text
    assert "坐标层默认颜色透明度: （安装包里没有这项）" in text


def test_release_notes_and_manifest_gain_ui_asset() -> None:
    body = patch_release_body(
        "前言\n| `yuhua-smt-install.zip` | 原包 | 说明 |\n| `smt-mes.zip` | x | y |\n"
    )
    assert body.count("`yuhua-ui.zip`") == 1
    assert "不含 SQL ini" in body
    again = patch_release_body(body)
    assert again.count("`yuhua-ui.zip`") == 1
    man = patch_ui_manifest(
        "Release assets:\n  smt-mes.zip\t10\tsha256:abc\nOriginal paths:\n  smt-mes.zip\t10\tsha256:abc\t-> smt-mes.zip\n",
        size=20,
        digest="deadbeef",
    )
    assert "yuhua-ui.zip\t20\tsha256:deadbeef" in man
    assert "smt-mes.zip" in man
    assert "UI slice" in man
    replaced = patch_ui_manifest(man, size=21, digest="cafebabe")
    assert "deadbeef" not in replaced
    assert "cafebabe" in replaced
    full = (
        "Release assets:\n"
        "  yuhua-smt-install.zip\t1\tsha256:a\n"
        "  smt-mes.zip\t1\tsha256:b\n"
        "  business-gerber-data.zip\t1\tsha256:c\n"
        "  Pick.Place.for.DS2L02196A.csv\t1\tsha256:d\n"
    )
    assert manifest_has_existing_assets(full)
    assert not manifest_has_existing_assets("Release assets:\n  yuhua-ui.zip\t1\tsha256:e\n")


def test_readme_points_at_ui_release_and_window_uses_yahei() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "yuhua-ui.zip" in readme
    assert "不含 SQL ini" in readme
    chrome = (ROOT / "desktop_win" / "UiChrome.cs").read_text(encoding="utf-8")
    main = (ROOT / "desktop_win" / "MainForm.cs").read_text(encoding="utf-8")
    ocr = (ROOT / "desktop_win" / "OcrForm.cs").read_text(encoding="utf-8")
    assert 'new Font("微软雅黑", 9f' in chrome
    assert "UiChrome.ApplyFont(this)" in main
    assert "UiChrome.ApplyFont(this)" in ocr
    assert main.count("UiChrome.ApplyFont(this)") >= 3
