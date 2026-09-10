import os
from pathlib import Path
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")

SAMPLES = Path("/workspace")


def test_cadapp_starts_both_boards_and_exports(tmp_path):
    from gerber_ocr import desktop
    from gerber_ocr.desktop import APP_TITLE, CadApp

    class FakeExport:
        def __init__(self, app):
            self.side = "T"

    with (
        patch.object(desktop, "ExportDialog", FakeExport),
        patch.object(desktop.filedialog, "askdirectory", return_value=str(tmp_path)),
        patch.object(desktop.messagebox, "showinfo", lambda *a, **k: None),
        patch.object(desktop.messagebox, "showwarning", lambda *a, **k: None),
        patch.object(desktop.messagebox, "showerror", lambda *a, **k: None),
        patch.object(desktop.colorchooser, "askcolor", return_value=((210, 32, 120), "#d22078")),
    ):
        app = CadApp(SAMPLES)
        app.root.update_idletasks()
        app.root.update()
        assert app.root.title() == APP_TITLE
        assert "cad与bom" not in app.root.title()
        assert "by_QQ" not in app.root.title()
        assert app.board_image is not None
        assert app.layer_name == "DS2L02196A"
        assert len(app.placements()) >= 50
        named = sum(1 for p in app.placements() if p.refdes)
        assert named == len(app.placements())

        app.grab_coords()
        app.root.update()
        app._set_polarity(True)
        app.root.update()
        assert app.negative is True
        app._set_polarity(False)
        app.root.update()

        app._pick_color("pad")
        app.root.update()

        app.export_dialog()
        csvs = list(tmp_path.glob("*.csv"))
        xlsx = list(tmp_path.glob("*.xlsx"))
        pdfs = list(tmp_path.glob("*.pdf"))
        assert csvs, tmp_path.iterdir()
        assert xlsx
        assert pdfs
        text = csvs[0].read_text(encoding="utf-8-sig")
        assert "位号" in text
        assert "X(mm)" in text

        app._load_dir(SAMPLES / "111")
        app.root.update()
        assert app.layer_name == "111"
        assert app.board_image is not None
        assert len(app.placements()) >= 40

        app.root.destroy()


def test_cadapp_loads_standalone_lamp():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.pipeline import list_sample_jobs

    jobs = list_sample_jobs(SAMPLES)
    lamp = next((files for name, files in jobs if name == "灯板"), None)
    assert lamp, jobs
    app = CadApp(SAMPLES)
    app.root.update_idletasks()
    app._load_files(lamp, "灯板")
    app.root.update()
    assert app.layer_name == "灯板"
    assert app.board_image is not None
    assert len(app.placements()) >= 200
    assert all(p.refdes for p in app.placements())
    app.root.destroy()
