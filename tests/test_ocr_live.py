from pathlib import Path

from PIL import Image

from gerber_ocr.ocr import OcrHit, ocr_silk_layer
from gerber_ocr.pads import Component
from gerber_ocr.pipeline import PipelineResult, run_pipeline


ROOT = Path(__file__).resolve().parents[1]


def test_ocr_silk_layer_streams_tiles(monkeypatch):
    from gerber_ocr import ocr as ocr_mod

    detect_calls: list[int] = []

    def fake_tiles(h, w, size=1600, overlap=180):
        return [(0, 0, 50, 50), (50, 0, 100, 50)]

    def fake_raster(*_a, **_k):
        return Image.new("L", (100, 50), 255), (0.0, 0.0, 10.0, 5.0), 10.0

    def fake_detect(images):
        detect_calls.append(len(images))
        return [[] for _ in images]

    monkeypatch.setattr(ocr_mod, "_tiles", fake_tiles)
    monkeypatch.setattr(ocr_mod, "rasterize_layers", fake_raster)
    monkeypatch.setattr(ocr_mod, "content_bounds", lambda _layers: (0.0, 0.0, 10.0, 5.0))
    monkeypatch.setattr(ocr_mod, "_rapid_detect_many", fake_detect)

    silk = object()
    ocr_silk_layer(silk)
    assert len(detect_calls) == 1

    detect_calls.clear()
    ocr_silk_layer(silk, on_tile_hits=lambda _hits: None)
    assert len(detect_calls) == 1


def test_run_pipeline_on_ocr_streams_placements(monkeypatch):
    seen: list[tuple[str, list[str]]] = []

    def fake_silk(_sl, *, on_tile_hits=None, dpi=None, max_words=4000):
        hit = OcrHit(
            text="R12",
            x=1.0,
            y=1.0,
            width=1.0,
            height=0.5,
            score=0.9,
            rotation=0.0,
            source="silk-ocr",
        )
        if on_tile_hits is not None:
            on_tile_hits([hit])
        return [hit]

    monkeypatch.setattr("gerber_ocr.pipeline.ocr_silk_layer", fake_silk)
    monkeypatch.setattr("gerber_ocr.pipeline.ocr_component_rois", lambda *_a, **_k: [])
    monkeypatch.setattr("gerber_ocr.pipeline.has_stroke_silk", lambda _sl: True)

    class FakeSilk:
        flashes: list = []
        regions: list = []
        draws: list = []

    existing = PipelineResult(
        roles={},
        components=[
            Component(
                x=1.0,
                y=1.0,
                rotation=0.0,
                pad_count=2,
                width=1.0,
                height=0.5,
                pads=[(1.0, 1.0, 0.5, 0.5)],
            )
        ],
        placements=[],
        bounds=(0.0, 0.0, 10.0, 10.0),
        silk=[FakeSilk()],
        paste=[],
        pads=[],
    )

    def on_ocr(placements, label):
        seen.append((label, [p.refdes for p in placements]))

    result = run_pipeline(
        ["dummy.gbr"],
        do_ocr=True,
        roi_ocr=False,
        existing=existing,
        on_ocr=on_ocr,
    )
    assert seen
    assert seen[0][0] == "R12"
    assert "R12" in seen[0][1]
    assert result.placements[0].refdes == "R12"


def test_ocr_live_source_hooks() -> None:
    ocr = (ROOT / "gerber_ocr" / "ocr.py").read_text(encoding="utf-8")
    pipe = (ROOT / "gerber_ocr" / "pipeline.py").read_text(encoding="utf-8")
    preview = (ROOT / "gerber_ocr" / "winforms_preview.py").read_text(encoding="utf-8")
    main = (ROOT / "desktop_win" / "MainForm.cs").read_text(encoding="utf-8")
    export = (ROOT / "gerber_ocr" / "export.py").read_text(encoding="utf-8")
    assert "on_tile_hits" in ocr
    assert "on_comp_hits" in ocr
    assert "_flush_ocr" in pipe
    assert "on_ocr=None" in pipe
    assert "on_ocr=_on_ocr" in preview
    assert 'products=("plc", "meta")' in preview
    assert "_emit_stage(\"ocr\", label" in preview
    assert "void ApplyPlcLive" in main
    assert "void PatchCoordList" in main
    assert "void SyncCoordList" in main
    assert "void LayoutStatusBar" in main
    assert "void GrowPanesToContent" in main
    assert "CaptureListScroll" in main
    assert "RestoreListScroll" in main
    assert "Items.Clear()" not in main[main.find("void SyncCoordList") : main.find("void LoadGraphics")]
    assert "tmp.replace(path)" in export[export.find("def dump_plc") :]
