import os
from pathlib import Path

import numpy as np
import pytest

from gerber_ocr.view_layers import COORD_NAME

pytestmark = pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")

SAMPLES = Path("/workspace")


def test_cadapp_layer_panel_lists_coord_and_files():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    names = [L.name for L in app.view_layers]
    assert names[0] == COORD_NAME
    assert len(app.view_layers) >= 4
    assert app.layer_panel is not None
    assert app.layer_panel.frame.winfo_ismapped()
    before = np.array(app.board_image)
    gerber = next(L for L in app.view_layers if L.kind == "gerber")
    gerber.visible = False
    app._on_view_layers_changed()
    after = np.array(app.board_image)
    assert not np.array_equal(before, after)
    app._toggle_markers()
    assert app.view_layers[0].visible is True
    assert app.show_markers is True
    app.root.destroy()


def test_cadapp_lv46260_panel_rows_and_gko_toggle():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app._load_dir(SAMPLES / "111")
    app.root.update()
    names = [L.name for L in app.view_layers]
    assert names[0] == COORD_NAME
    assert names[1:] == ["LV46260.gko.gbx", "LV46260.gtl.gbx", "LV46260.gts.gbx"]
    gko = next(L for L in app.view_layers if "gko" in L.name)
    before = np.array(app.board_image)
    gko.visible = False
    app._on_view_layers_changed()
    after = np.array(app.board_image)
    assert not np.array_equal(before, after)
    app.root.destroy()
