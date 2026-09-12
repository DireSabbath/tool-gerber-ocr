from pathlib import Path


def test_winforms_has_import_listing() -> None:
    src = Path("desktop_win/ImportListForm.cs").read_text(encoding="utf-8")
    assert "class ImportListForm" in src
    assert "[DIR] " in src
    assert "tkinter" not in src
    main = Path("desktop_win/MainForm.cs").read_text(encoding="utf-8")
    assert "new ImportListForm" in main
