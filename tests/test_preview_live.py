from pathlib import Path

from gerber_ocr.winforms_preview import write_preview

GERBER = "%FSLAX25Y25*%\n%MOMM*%\n%ADD10C,1.0*%\nD10*\nX0Y0D03*\nX10000Y10000D03*\nM02*\n"


def _gerber_lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    rows = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        rows.append(raw.split("\t")[0])
    return rows


def test_write_preview_flushes_each_layer_before_parts(tmp_path: Path) -> None:
    a = tmp_path / "top.gtl"
    b = tmp_path / "bot.gbl"
    a.write_text(GERBER, encoding="ascii")
    b.write_text(GERBER, encoding="ascii")
    out = tmp_path / "preview.png"
    seen: list[str] = []
    layer_names: list[list[str]] = []
    png_sizes: list[int] = []

    def on_stage(kind: str, name: str) -> None:
        seen.append(kind)
        if kind == "layer":
            assert out.is_file()
            png_sizes.append(out.stat().st_size)
            layer_names.append(_gerber_lines(out.with_suffix(".layers")))
            assert name in {"top.gtl", "bot.gbl"}

    meta = write_preview([str(a), str(b)], out, do_ocr=False, dpi=60, stage=on_stage)
    assert seen[0] == "layer"
    assert seen.count("layer") >= 2
    assert seen.index("layer") < seen.index("parts")
    assert seen.index("parts") < seen.index("done")
    assert len(layer_names[0]) < len(layer_names[-1])
    assert "top.gtl" in layer_names[0] or "bot.gbl" in layer_names[0]
    assert "top.gtl" in layer_names[-1] and "bot.gbl" in layer_names[-1]
    assert png_sizes[0] > 0
    assert out.is_file()
    assert meta["png"] == str(out)
    assert out.with_suffix(".pads").is_file()
    assert out.with_suffix(".plc").is_file()
    assert out.with_suffix(".geom").is_file()
    geom = out.with_suffix(".geom").read_text(encoding="utf-8")
    assert geom.startswith("L\t")
    assert "C\t0\t" in geom


def test_preview_geom_sidecar_is_cleared(tmp_path: Path) -> None:
    from gerber_ocr.winforms_preview import _clear_preview_sidecars

    png = tmp_path / "preview.png"
    geom = png.with_suffix(".geom")
    geom.write_text("L\tx\t1\t2\t3\t177\t1\t0\n", encoding="utf-8")
    _clear_preview_sidecars(png)
    assert not geom.exists()


def test_winforms_reloads_each_preview_stage() -> None:
    root = Path(__file__).resolve().parents[1]
    main = (root / "desktop_win" / "MainForm.cs").read_text(encoding="utf-8")
    preview = (root / "gerber_ocr" / "winforms_preview.py").read_text(encoding="utf-8")
    assert "def _emit_stage" in preview
    assert 'sys.stdout.write(line + "\\n")' in preview or "stage={0}" in preview
    assert "stage=layer" in preview or '_emit_stage("layer"' in preview
    assert '_emit_stage("parts"' in preview
    assert '_emit_stage("ocr"' in preview
    assert "void ApplyPreviewStage" in main
    assert "ApplyPreviewStage(png, files[0], msg)" in main
    assert "StartsWith(\"stage=\"" in main
    assert "LoadBitmap(png, keepMarks: _previewLive)" in main
    assert "reloadParts: parts" in main or "reloadParts: reloadParts" in main
    assert "reloadParts:" in main
    assert "Gv.FileLoading" in main[main.find("void ApplyPreviewStage") : main.find("void StartPython")]
    assert "void ApplyPlcLive" in main
    assert "void PatchCoordList" in main
    assert "void PresentCoordOcrLive" in main
    assert "on_ocr=" in preview
    assert 'products=("plc", "meta")' in preview
    assert "on_tile_hits" in (root / "gerber_ocr" / "ocr.py").read_text(encoding="utf-8")
    assert "on_ocr=None" in (root / "gerber_ocr" / "pipeline.py").read_text(encoding="utf-8")


def test_layers_sidecar_view_kind_and_pads_skip_silk(tmp_path: Path) -> None:
    gtl = tmp_path / "top.gtl"
    gto = tmp_path / "silk.gto"
    gtp = tmp_path / "paste.gtp"
    gts = tmp_path / "mask.gts"
    body = "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,0.5*%\nD10*\nX0Y0D03*\nX2000000Y0D03*%\n"
    for p in (gtl, gto, gtp, gts):
        p.write_text(body, encoding="ascii")
    out = tmp_path / "preview.png"
    write_preview([str(gtl), str(gto), str(gtp), str(gts)], out, dpi=40)
    rows = {}
    for raw in out.with_suffix(".layers").read_text(encoding="utf-8").splitlines():
        cols = raw.split("\t")
        rows[cols[0]] = cols
    assert rows["paste.gtp"][5] == "paste"
    assert rows["top.gtl"][5] == "copper"
    assert rows["silk.gto"][5] == "silk"
    assert rows["mask.gts"][5] == "mask"
    assert rows["paste.gtp"][6] == "#c100e0"
    assert rows["silk.gto"][6] == "#ff7f73"
    assert rows["top.gtl"][6] == "#ff7f73"
    assert rows["mask.gts"][6] == "#c100e0"
    assert rows["paste.gtp"][4] == "\u9876\u5c42\u9521\u818f"
    assert rows["top.gtl"][4] == "\u9876\u5c42\u7ebf\u8def"
    assert rows["silk.gto"][4] == "\u9876\u5c42\u4e1d\u5370"
    assert rows["mask.gts"][4] == "\u9876\u5c42\u963b\u710a"
    for name in ("paste.gtp", "top.gtl", "silk.gto", "mask.gts"):
        assert rows[name][3] == "1"
        assert rows[name][0] == name
    blob = out.with_suffix(".layers").read_text(encoding="utf-8")
    assert "\u9876\u5c42\u9521\u818f" in blob
    assert "\u9876\u5c42\u7ebf\u8def" in blob
    assert "\u9876\u5c42\u963b\u710a" in blob
    pad_layers = {
        ln.split("\t")[4]
        for ln in out.with_suffix(".pads").read_text(encoding="utf-8").splitlines()[1:]
        if ln.strip()
    }
    assert "paste.gtp" in pad_layers
    assert "top.gtl" in pad_layers
    assert "silk.gto" not in pad_layers
    assert "mask.gts" not in pad_layers


def test_import_preview_puts_paste_on_top_of_silk(tmp_path: Path) -> None:
    import numpy as np
    from PIL import Image

    body = "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,2.0*%\nD10*\nX0Y0D03*\nM02*\n"
    gto = tmp_path / "silk.gto"
    gtp = tmp_path / "paste.gtp"
    gto.write_text(body, encoding="ascii")
    gtp.write_text(body, encoding="ascii")
    out = tmp_path / "preview.png"
    write_preview([str(gto), str(gtp)], out, dpi=80)
    rows = {}
    for raw in out.with_suffix(".layers").read_text(encoding="utf-8").splitlines():
        cols = raw.split("\t")
        rows[cols[0]] = cols
    assert rows["paste.gtp"][6] == "#c100e0"
    assert rows["silk.gto"][6] == "#ff7f73"
    geom = out.with_suffix(".geom").read_text(encoding="utf-8")
    headers = [ln for ln in geom.splitlines() if ln.startswith("L\t")]
    assert headers[-1].split("\t")[1] == "paste.gtp"
    arr = np.array(Image.open(out).convert("RGB"))
    lit = arr.reshape(-1, 3)
    colors = {tuple(int(x) for x in c) for c in np.unique(lit, axis=0)}
    # paste α177 over silk, not silk-last peach (218, 88, 127)
    assert (188, 27, 180) in colors
    assert (218, 88, 127) not in colors

