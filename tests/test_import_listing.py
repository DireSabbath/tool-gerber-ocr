import os
import time
from pathlib import Path

import pytest

from gerber_ocr.pipeline import (
    collect_gerbers,
    is_gerber_suffix,
    list_import_entries,
    looks_like_extensionless_gerber_name,
)


GERBER_HEAD = b"%FSLAX24Y24*%\n%ADD10C,0.2*%\nM02*\n"


def test_is_gerber_suffix_covers_missing_and_inner_layers():
    for suf in (".gbo", ".gbp", ".art", ".gm1", ".gd1", ".g1", ".g12", ".GBR", ".gtl"):
        assert is_gerber_suffix(suf), suf
    assert not is_gerber_suffix(".drl")
    assert not is_gerber_suffix(".xln")
    assert not is_gerber_suffix(".pyc")
    assert not is_gerber_suffix(".txt")


def test_looks_like_extensionless_gerber_name():
    assert looks_like_extensionless_gerber_name("to")
    assert looks_like_extensionless_gerber_name("ts")
    assert looks_like_extensionless_gerber_name("b_cu")
    assert looks_like_extensionless_gerber_name("f_silkscreen")
    assert not looks_like_extensionless_gerber_name("features")
    assert not looks_like_extensionless_gerber_name("features2")
    assert not looks_like_extensionless_gerber_name("payload")
    assert not looks_like_extensionless_gerber_name("keep.gtl")


def test_list_import_entries_skips_noise_keeps_gerber(tmp_path):
    (tmp_path / "keep.gtl").write_text("%FSLAX24Y24*%\nM02*\n", encoding="ascii")
    (tmp_path / "silk.gbo").write_bytes(GERBER_HEAD)
    (tmp_path / "board.art").write_bytes(GERBER_HEAD)
    (tmp_path / "outline.gm1").write_bytes(GERBER_HEAD)
    (tmp_path / "inner.g1").write_bytes(GERBER_HEAD)
    (tmp_path / "holes.drl").write_text("M48\nMETRIC,TZ\nT01C0.8\n%\nT01\nX1.0Y2.0\nM30\n", encoding="ascii")
    (tmp_path / "notes.txt").write_text("nope\n", encoding="ascii")
    (tmp_path / "to").write_bytes(GERBER_HEAD)
    (tmp_path / "b_cu").write_bytes(GERBER_HEAD)
    (tmp_path / "junk").write_bytes(b"x" * 5000)
    (tmp_path / "sub").mkdir()
    (tmp_path / ".git").mkdir()
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / ".gitignore").write_text("*\n", encoding="ascii")
    (tmp_path / ".gitattributes").write_text("*\n", encoding="ascii")
    for i in range(2500):
        (tmp_path / ("n%04d.pyc" % i)).write_bytes(b"\x00\x01")

    t0 = time.perf_counter()
    dirs, files = list_import_entries(tmp_path)
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.25, elapsed
    assert dirs == ["sub"]
    for name in ("keep.gtl", "silk.gbo", "board.art", "outline.gm1", "inner.g1", "to", "b_cu"):
        assert name in files, name
    assert "holes.drl" not in files
    assert "notes.txt" not in files
    assert "junk" not in files
    assert not any(n.endswith(".pyc") for n in files)
    assert ".git" not in dirs
    assert ".gitignore" not in files
    assert ".gitattributes" not in files


def test_workspace_import_list_shows_jobs_not_git():
    root = Path(__file__).resolve().parents[1]
    dirs, files = list_import_entries(str(root))
    assert ".git" not in dirs
    assert ".gitignore" not in files
    if (root / "111").is_dir():
        assert "111" in dirs
    if (root / "DS2L02196A").is_dir():
        assert "DS2L02196A" in dirs
    if (root / "睯板.gbx").is_file():
        assert any(n.endswith(".gbx") for n in files)


def test_list_import_entries_large_dir_is_complete(tmp_path):
    wanted = []
    for i in range(80):
        name = "layer%02d.gbo" % i
        (tmp_path / name).write_bytes(GERBER_HEAD)
        wanted.append(name)
    (tmp_path / "noise.bin").write_bytes(b"\x00" * 100)
    dirs, files = list_import_entries(tmp_path)
    assert dirs == []
    assert files == sorted(wanted)


def test_collect_gerbers_sniffs_header_not_whole_blob(tmp_path):
    gbr = tmp_path / "a.gbr"
    gbr.write_bytes(GERBER_HEAD)
    named = tmp_path / "b_cu"
    named.write_bytes(GERBER_HEAD)
    odd = tmp_path / "data"
    odd.write_bytes(GERBER_HEAD)
    blob = tmp_path / "payload"
    blob.write_bytes(b"Z" * (2 * 1024 * 1024))
    reads = {}
    real_open = Path.open

    def wrap(self, *a, **k):
        fh = real_open(self, *a, **k)
        if self.name == "payload":
            orig = fh.read

            def limited(n=-1):
                data = orig(n)
                reads["payload"] = reads.get("payload", 0) + len(data)
                return data

            fh.read = limited  # type: ignore[method-assign]
        return fh

    Path.open = wrap  # type: ignore[method-assign]
    try:
        files = collect_gerbers(tmp_path)
    finally:
        Path.open = real_open  # type: ignore[method-assign]
    names = {Path(f).name for f in files}
    assert "a.gbr" in names
    assert "b_cu" in names
    assert "data" in names
    assert "payload" not in names
    assert reads.get("payload", 0) <= 400


@pytest.mark.gerber_data
def test_collect_gerbers_samples_still_found():
    ds2 = collect_gerbers("/workspace/DS2L02196A")
    lv = collect_gerbers("/workspace/111")
    root = collect_gerbers("/workspace")
    assert len(ds2) >= 3
    assert len(lv) >= 3
    assert any(Path(f).name.endswith(".gbx") for f in root)


def test_import_dialog_refresh_lists_gbo_and_scrollbar(tmp_path):
    from gerber_ocr.pipeline import format_import_list, list_import_entries

    (tmp_path / "bot.gbo").write_bytes(GERBER_HEAD)
    (tmp_path / "top.gtl").write_bytes(GERBER_HEAD)
    (tmp_path / "inner.g2").write_bytes(GERBER_HEAD)
    (tmp_path / "noise.bin").write_bytes(b"\x00" * 100)
    nested = tmp_path / "job"
    nested.mkdir()
    (nested / "paste.gbp").write_bytes(GERBER_HEAD)
    dirs, files = list_import_entries(tmp_path)
    names = format_import_list(dirs, files)
    assert ".." in names
    assert "bot.gbo" in names
    assert "top.gtl" in names
    assert "inner.g2" in names
    assert "[DIR] job" in names
    assert "noise.bin" not in names
    nested_dirs, nested_files = list_import_entries(nested)
    nested_names = format_import_list(nested_dirs, nested_files)
    assert "paste.gbp" in nested_names
    assert "bot.gbo" not in nested_names
    main = Path("desktop_win/MainForm.cs").read_text(encoding="utf-8")
    open_g = main[main.find("void OpenGerber") : main.find("void ClearBoard")]
    assert "ExplorerOpen(" in open_g
    assert "true);" in open_g
    assert "void MergeGerber" not in main
    assert not Path("desktop_win/ImportListForm.cs").exists()
