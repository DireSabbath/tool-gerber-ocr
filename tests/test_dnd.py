import os
import sys
from pathlib import Path

import pytest

from gerber_ocr.dnd import split_drop_data, uris_to_paths


def test_split_drop_data_braces_and_file_uri():
    assert split_drop_data("{/tmp/a x.csv} /tmp/b.xlsx") == ["/tmp/a x.csv", "/tmp/b.xlsx"]
    assert split_drop_data("file:///tmp/foo.xls") == ["/tmp/foo.xls"]
    assert split_drop_data("") == []


def test_split_drop_data_newlines():
    assert split_drop_data("/tmp/a.csv\n/tmp/b.xls") == ["/tmp/a.csv", "/tmp/b.xls"]


def test_uris_to_paths_crlf_list():
    assert uris_to_paths("file:///tmp/a.csv\r\nfile:///tmp/b.xls\r\n") == ["/tmp/a.csv", "/tmp/b.xls"]


@pytest.mark.skipif(
    not os.environ.get("DISPLAY") or not sys.platform.startswith("linux"),
    reason="needs X11 DISPLAY",
)
def test_x11_xdnd_aware_and_drop(tmp_path):
    import subprocess
    import tkinter as tk

    from gerber_ocr.dnd import bind_file_drop, drain_xdnd_queue, send_xdnd_drop

    got: list[str] = []
    root = tk.Tk()
    root.geometry("240x160+80+80")
    root.update()
    bound = bind_file_drop(root, got.extend)
    assert bound
    xid = int(root.winfo_id())
    info = subprocess.check_output(["xprop", "-id", hex(xid), "XdndAware"], text=True)
    assert "XdndAware" in info
    csv = tmp_path / "cad.csv"
    csv.write_text("R1,1,2\n", encoding="utf-8")
    assert send_xdnd_drop(xid, [str(csv)], pump=root.update, timeout=4)
    for _ in range(10):
        drain_xdnd_queue()
        root.update()
    root.destroy()
    assert got == [str(csv)]


@pytest.mark.skipif(
    not os.environ.get("DISPLAY") or not sys.platform.startswith("linux"),
    reason="needs X11 DISPLAY",
)
@pytest.mark.gerber_data
def test_x11_xdnd_drops_111_folder_onto_cadapp():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.dnd import drain_xdnd_queue, send_xdnd_drop

    samples = Path("/workspace")
    app = CadApp(samples)
    app.root.update()
    assert app.layer_name == "DS2L02196A"
    xid = int(app.canvas.winfo_id())
    assert send_xdnd_drop(xid, [str(samples / "111")], pump=app.root.update, timeout=8)
    for _ in range(15):
        drain_xdnd_queue()
        app.root.update()
    assert app.layer_name == "111"
    assert len(app.files) == 3
    hud = getattr(app, "_load_hud", None)
    assert hud is not None
    assert "\u5df2\u62d6\u5165" in hud.cget("text")
    assert "3" in hud.cget("text")
    app.root.destroy()

