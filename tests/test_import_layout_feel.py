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

    main = (CS_DIR / "MainForm.cs").read_text(encoding="utf-8")
    open_g = main[main.find("void OpenGerber") : main.find("void MergeGerber")]
    assert "ExplorerOpen(" in open_g
    assert "Gv.FileImport" in open_g
    assert "Gv.Rs274" in open_g
    assert "dlg.FileNames" in open_g
    assert "ocr: true, after: AfterGerberImport" in open_g
    merge = main[main.find("void MergeGerber") : main.find("string? PrepDwg")]
    assert "ExplorerOpen(" in merge
    assert "true);" in open_g
    assert "true);" in merge
    assert "StartPreview(dlg.FileNames, ocr: true, after: AfterGerberImport)" in main

    assert "void ExtractOdbPads()" in main
    odb = main[main.find("void ExtractOdbPads") : main.find("void ApplyIpc2581Panel")]
    assert "ExplorerOpen(" in odb
    assert "FolderBrowserDialog" not in odb
    panel = main[main.find("void ApplyOdbPanel") : main.find("void ExportAoi")]
    assert "ExplorerOpen(" in panel
    assert "FolderBrowserDialog" not in panel

    fb = [line for line in others.splitlines() if "FolderBrowserDialog" in line]
    assert len(fb) == 3
    assert any("Gv.BackupDir" in line for line in fb)
    assert any("Gv.BackupDir" in line for line in (CS_DIR / "HomeForm.cs").read_text(encoding="utf-8").splitlines() if "FolderBrowserDialog" in line)

    home = (CS_DIR / "HomeForm.cs").read_text(encoding="utf-8")
    lib = (CS_DIR / "LibForm.cs").read_text(encoding="utf-8")
    assert "ExplorerDlg.Open" in home
    assert "ExplorerOpen(Gv.PickBom" in home
    assert "ExplorerDlg.Open(Gv.ImportLib" in lib

    assert "--ocr" in Path(ROOT / "gerber_ocr" / "__main__.py").read_text(encoding="utf-8")
    assert 'add_argument("--dpi"' in Path(ROOT / "gerber_ocr" / "__main__.py").read_text(encoding="utf-8")
