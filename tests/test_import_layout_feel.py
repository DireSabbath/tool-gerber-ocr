from pathlib import Path


def test_winforms_import_uses_explorer_dialog() -> None:
    main = Path("desktop_win/MainForm.cs").read_text(encoding="utf-8")
    assert "class ImportListForm" not in main
    assert "new ImportListForm" not in main
    open_g = main[main.find("void OpenGerber") : main.find("void MergeGerber")]
    assert "new OpenFileDialog" in open_g
    assert "AutoUpgradeEnabled = true" in open_g
    assert "Multiselect = true" in open_g
    assert "CheckFileExists = true" in open_g
    assert "RestoreDirectory = true" in open_g
    assert "InitialDirectory" in open_g
    assert "Gv.FileImport" in open_g
    assert "Gv.Rs274" in open_g
    assert "dlg.FileNames" in open_g
    assert "ocr: true, after: AfterGerberImport" in open_g
    assert "StartPreview(dlg.FileNames, ocr: true, after: AfterGerberImport)" in main
    assert "--ocr" in Path("gerber_ocr/__main__.py").read_text(encoding="utf-8")
    assert 'add_argument("--dpi"' in Path("gerber_ocr/__main__.py").read_text(encoding="utf-8")
    assert not Path("desktop_win/ImportListForm.cs").exists()
