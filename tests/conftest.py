"""Business Gerber samples live on Release tag refs-media, not in git.

Download when you need full-board tests:

    gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
    unzip -o business-gerber-data.zip
"""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKIP_GERBER = (
    "缺少业务 Gerber 数据（111/、DS2L02196A/、灯板.gbx）。"
    "下载并解压到仓库根目录: "
    "gh release download refs-media --pattern 'business-gerber-data.zip' --dir . "
    "&& unzip -o business-gerber-data.zip"
)

# Whole modules that autoload or parse those boards.
GERBER_DATA_FILES = {
    "test_desktop_app.py",
    "test_desktop_feel.py",
    "test_viewport_pads.py",
    "test_zoom_crisp.py",
    "test_layer_panel.py",
    "test_layer_pad_select.py",
    "test_view_layers.py",
}


def has_business_gerber() -> bool:
    ds2 = ROOT / "DS2L02196A"
    d111 = ROOT / "111"
    lamp = ROOT / "灯板.gbx"
    return (
        ds2.is_dir()
        and any(ds2.iterdir())
        and d111.is_dir()
        and any(d111.iterdir())
        and lamp.is_file()
    )


def pytest_collection_modifyitems(config, items):
    if has_business_gerber():
        return
    skip = pytest.mark.skip(reason=SKIP_GERBER)
    for item in items:
        name = Path(str(item.fspath)).name
        if name in GERBER_DATA_FILES or "gerber_data" in item.keywords:
            item.add_marker(skip)
