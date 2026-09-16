from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CS_DIR = ROOT / "desktop_win"


def _cs_except_helper() -> str:
    parts = []
    for p in CS_DIR.glob("*.cs"):
        if p.name == "FileDlg.cs":
            continue
        parts.append(p.read_text(encoding="utf-8"))
    return "\n".join(parts)


def test_winforms_import_uses_explorer_dialog() -> None:
    helper = (CS_DIR / "FileDlg.cs").read_text(encoding="utf-8")
    assert "static class ExplorerDlg" in helper
    assert "AutoUpgradeEnabled = true" in helper
    assert "CheckFileExists = true" in helper
    assert "RestoreDirectory = true" in helper
    assert "Multiselect = multi" in helper
    assert "InitialDirectory" in helper
    assert helper.count("new OpenFileDialog") == 1

    others = _cs_except_helper()
    assert "new OpenFileDialog" not in others
    assert "class ImportListForm" not in others
    assert "new ImportListForm" not in others
    assert not (CS_DIR / "ImportListForm.cs").exists()
    assert not (CS_DIR / "HomeForm.cs").exists()
    assert not (CS_DIR / "LibForm.cs").exists()

    main = (CS_DIR / "MainForm.cs").read_text(encoding="utf-8")
    open_g = main[main.find("void OpenGerber") : main.find("void ClearBoard")]
    assert "ExplorerOpen(" in open_g
    assert "Gv.FileImport" in open_g
    assert "Gv.Rs274" in open_g
    assert "dlg.FileNames" in open_g
    assert "ocr: false, after: AfterGerberImport" in open_g
    assert "extract: false" in open_g
    assert "true);" in open_g
    assert "StartPreview(dlg.FileNames, ocr: false, after: AfterGerberImport" in main
    assert "void MergeGerber" not in main
    assert "void ExtractOdbPads()" not in main
    assert "void ApplyOdbPanel" not in main

    fb = [line for line in others.splitlines() if "FolderBrowserDialog" in line]
    assert all("Gv.BackupDir" not in line for line in fb)

    main_py = Path(ROOT / "gerber_ocr" / "__main__.py").read_text(encoding="utf-8")
    assert "--ocr" in main_py
    assert "--extract" in main_py
    assert 'add_argument("--dpi"' in main_py
