from pathlib import Path


def test_winforms_has_import_listing() -> None:
    src = Path("desktop_win/ImportListForm.cs").read_text(encoding="utf-8")
    assert "class ImportListForm" in src
    assert "[DIR] " in src
    assert "tkinter" not in src
    assert "Width = 760" in src
    assert "Height = 480" in src
    assert "SelectionMode.MultiExtended" in src
    assert "FolderBrowserDialog" in src
    assert "SelectedPaths" in src
    assert "Gv.LookIn" in src
    assert "Gv.Browse" in src
    assert "Gv.ProcessOpts" in src
    assert "Gv.ImportGerber" in src
    assert "Gv.FontSize" in src
    assert "Gv.RefSize" in src
    assert "Gv.PreviewDpi" in src
    assert "Gv.FileNameN" in src
    assert "Gv.OpenO" in src
    assert "Gv.Rs274" in src
    main = Path("desktop_win/MainForm.cs").read_text(encoding="utf-8")
    assert "new ImportListForm" in main
    assert "dlg.SelectedPaths" in main
    assert "ocr: true, after: AfterGerberImport" in main
    assert "--dpi=" in main
    assert "--ocr" in Path("gerber_ocr/__main__.py").read_text(encoding="utf-8")
    assert 'add_argument("--dpi"' in Path("gerber_ocr/__main__.py").read_text(encoding="utf-8")
    strings = Path("desktop_win/Strings.cs").read_text(encoding="utf-8")
    assert "LookIn" in strings
    assert "OpenO" in strings
    assert "DlgCancel" in strings
