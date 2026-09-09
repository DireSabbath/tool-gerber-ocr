from pathlib import Path

def test_home_and_new_modules_keep_product_title():
    from gerber_ocr import home, yamaha, dxf_io, panel, desktop
    assert home.APP_TITLE == "Gerber 位号识别"
    assert desktop.APP_TITLE == "Gerber 位号识别"
    for mod in (home, yamaha, dxf_io, panel, desktop):
        src = Path(mod.__file__).read_text(encoding="utf-8")
        assert "cad与bom" not in src
        assert "by_QQ" not in src
    src = Path(home.__file__).read_text(encoding="utf-8")
    for s in ("选择BOM文件", "转化yamahaCAD模板", "转化yamahaBOM模板", "处理Gerber或Dxf", "合并CAD与BOM", "目录备份", "查看PDF与坐标"):
        assert s in src
