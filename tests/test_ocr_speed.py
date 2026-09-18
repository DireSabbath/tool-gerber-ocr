from pathlib import Path

from gerber_ocr.gerber import GerberLayer
from gerber_ocr.match import Placement
from gerber_ocr.ocr import (
    SILK_OCR_ANGLES,
    OcrHit,
    _ocr_workers,
    _roi_wanted_prefixes,
    _token_matches_wanted,
    ocr_focus_bounds,
)
from gerber_ocr.pads import Component
from gerber_ocr.pipeline import components_needing_roi, ocr_existing_placements

ROOT = Path(__file__).resolve().parents[1]
OCR_PY = (ROOT / "gerber_ocr" / "ocr.py").read_text(encoding="utf-8")
PIPE_PY = (ROOT / "gerber_ocr" / "pipeline.py").read_text(encoding="utf-8")


def test_ocr_workers_use_all_cpus():
    assert 1 <= _ocr_workers() <= 32
    assert "_OCR_WORKERS = max(1, min(32, os.cpu_count() or 2))" in OCR_PY
    assert "min(12, os.cpu_count()" not in OCR_PY
    assert "SILK_OCR_ANGLES = (0.0, 15.0, 90.0, 180.0, 270.0)" in OCR_PY
    assert 15.0 in SILK_OCR_ANGLES
    assert "def silk_preferred_angles" in OCR_PY
    assert "def _prep_ocr_gray" in OCR_PY
    assert "createCLAHE" in OCR_PY
    assert "use_cls=False" in OCR_PY
    assert "OMP_NUM_THREADS" in OCR_PY
    silk_fn = OCR_PY[OCR_PY.find("def ocr_silk_layer") : OCR_PY.find("def _roi_token_keep")]
    assert "if on_tile_hits is None:" not in silk_fn
    roi_fn = OCR_PY[OCR_PY.find("def ocr_component_rois") : OCR_PY.find("def extract_char_boxes")]
    assert "if on_comp_hits is None:" not in roi_fn or roi_fn.count("_rapid_detect_many(images)") == 1


def test_roi_wanted_prefixes_by_footprint():
    q = Component(x=0, y=0, rotation=0, pad_count=3, width=1.2, height=1.2, pads=[])
    assert _roi_wanted_prefixes(q) == ("Q",)
    u = Component(x=0, y=0, rotation=0, pad_count=24, width=8, height=8, pads=[])
    assert _roi_wanted_prefixes(u) == ("U",)
    j = Component(x=0, y=0, rotation=0, pad_count=4, width=6.0, height=1.2, pads=[])
    assert _roi_wanted_prefixes(j) == ("J",)
    assert _token_matches_wanted("Q1", ("Q",))
    assert not _token_matches_wanted("R20S", ("Q",))


def test_ocr_focus_bounds_covers_parts():
    rows = [
        Placement(refdes="R1", x=10.0, y=20.0, rotation=0, pad_count=2, width=2.0, height=1.0, score=0.0, match=""),
        Placement(refdes="C1", x=30.0, y=20.0, rotation=0, pad_count=2, width=2.0, height=1.0, score=0.0, match=""),
    ]
    box = ocr_focus_bounds(rows, margin_mm=20.0)
    assert box is not None
    assert box[0] <= 10.0 - 1.0 - 20.0 + 1e-9
    assert box[2] >= 30.0 + 1.0 + 20.0 - 1e-9
    assert box[1] <= 20.0 - 0.5 - 20.0 + 1e-9
    assert box[3] >= 20.0 + 0.5 + 20.0 - 1e-9


def test_components_needing_roi_skips_named_two_pad():
    comps = [
        Component(x=0, y=0, rotation=0, pad_count=2, width=1, height=0.5, pads=[]),
        Component(x=10, y=0, rotation=0, pad_count=2, width=1, height=0.5, pads=[]),
        Component(x=20, y=0, rotation=0, pad_count=8, width=5, height=5, pads=[]),
    ]
    prelim = [
        Placement(refdes="R1", x=0, y=0, rotation=0, pad_count=2, width=1, height=0.5, score=0.9, match="silk-ocr"),
        Placement(refdes="", x=10, y=0, rotation=0, pad_count=2, width=1, height=0.5, score=0.0, match=""),
        Placement(refdes="U2", x=20, y=0, rotation=0, pad_count=8, width=5, height=5, score=0.9, match="silk-ocr"),
    ]
    need = components_needing_roi(comps, prelim)
    assert [c.x for c in need] == [10]


def test_ocr_existing_crops_and_skips_named_roi(monkeypatch):
    silk = GerberLayer("silk.gto", "mm", 4, {}, [], [], [])
    rows = [
        Placement(
            refdes="",
            x=10.0,
            y=20.0,
            rotation=90,
            pad_count=2,
            width=1.6,
            height=0.8,
            score=0.0,
            match="extract",
        ),
        Placement(
            refdes="U1",
            x=40.0,
            y=50.0,
            rotation=0,
            pad_count=8,
            width=5.0,
            height=5.0,
            score=0.9,
            match="CRB",
        ),
        Placement(
            refdes="",
            x=80.0,
            y=10.0,
            rotation=0,
            pad_count=2,
            width=1.0,
            height=0.5,
            score=0.0,
            match="extract",
        ),
    ]
    seen: dict = {}

    def fake_silk(_layer, **kw):
        seen["silk_bounds"] = kw.get("bounds")
        return [
            OcrHit(
                text="R12",
                x=10.05,
                y=20.02,
                width=1.0,
                height=0.8,
                score=0.98,
                rotation=0.0,
                source="silk-ocr",
            )
        ]

    def fake_roi(_silk, comps, **kw):
        seen["roi"] = list(comps)
        seen["roi_bounds"] = kw.get("bounds")
        return []

    monkeypatch.setattr("gerber_ocr.pipeline.has_stroke_silk", lambda _sl: True)
    monkeypatch.setattr("gerber_ocr.pipeline.ocr_silk_layer", fake_silk)
    monkeypatch.setattr("gerber_ocr.pipeline.ocr_component_rois", fake_roi)
    out, notes = ocr_existing_placements(rows, [silk])
    assert seen["silk_bounds"] is not None
    assert seen["silk_bounds"][0] <= 10.0
    assert seen["silk_bounds"][2] >= 80.0
    assert seen["roi"] is not None
    assert len(seen["roi"]) == 1
    assert seen["roi"][0].x == 80.0
    assert seen["roi_bounds"] is not None
    assert out[0].x == 10.0 and out[0].y == 20.0
    assert out[0].refdes == "R12"
    assert out[1].refdes == "U1"
    assert out[1].match == "CRB"
    assert any("丝印识别" in n for n in notes)
    assert "ocr_silk_layer(sl, bounds=ocr_focus_bounds(comps))" in PIPE_PY
    assert "_append_roi_ocr(" in PIPE_PY
    assert "def placement_selected" in PIPE_PY
    assert "on_progress" in PIPE_PY
    assert "_ocr_placements_pass" in PIPE_PY


def test_ocr_existing_selected_first(monkeypatch):
    silk = GerberLayer("silk.gto", "mm", 4, {}, [], [], [])
    rows = [
        Placement(
            refdes="",
            x=10.0,
            y=20.0,
            rotation=0,
            pad_count=2,
            width=1.6,
            height=0.8,
            score=0.0,
            match="extract",
            extra={"sel": "1"},
        ),
        Placement(
            refdes="",
            x=80.0,
            y=10.0,
            rotation=0,
            pad_count=2,
            width=1.0,
            height=0.5,
            score=0.0,
            match="extract",
        ),
    ]
    order: list = []
    phases: list[str] = []

    def fake_silk(_layer, **kw):
        order.append(("silk", kw.get("bounds")))
        bounds = kw.get("bounds") or (0, 0, 0, 0)
        if bounds[2] < 50:
            return [
                OcrHit(
                    text="R12",
                    x=10.05,
                    y=20.02,
                    width=1.0,
                    height=0.8,
                    score=0.98,
                    rotation=0.0,
                    source="silk-ocr",
                )
            ]
        return [
            OcrHit(
                text="C3",
                x=80.02,
                y=10.01,
                width=1.0,
                height=0.8,
                score=0.97,
                rotation=0.0,
                source="silk-ocr",
            )
        ]

    def fake_roi(_silk, comps, **kw):
        order.append(("roi", [c.x for c in comps]))
        return []

    def on_progress(out, _notes, phase):
        phases.append(phase)
        named = [p.refdes for p in out]
        if phase == "selected":
            assert named[0] == "R12"
            assert named[1] == ""

    monkeypatch.setattr("gerber_ocr.pipeline.has_stroke_silk", lambda _sl: True)
    monkeypatch.setattr("gerber_ocr.pipeline.ocr_silk_layer", fake_silk)
    monkeypatch.setattr("gerber_ocr.pipeline.ocr_component_rois", fake_roi)
    out, notes = ocr_existing_placements(rows, [silk], on_progress=on_progress)
    silk_bounds = [b for kind, b in order if kind == "silk"]
    assert len(silk_bounds) >= 2
    assert silk_bounds[0] is not None
    assert silk_bounds[0][0] <= 10.0
    assert silk_bounds[0][2] >= 10.0
    assert silk_bounds[0][2] < 80.0 - 5.0
    assert silk_bounds[1][0] <= 80.0
    assert silk_bounds[1][2] >= 80.0
    assert phases == ["selected", "rest"]
    assert out[0].refdes == "R12"
    assert out[1].refdes == "C3"
    assert any("丝印识别" in n for n in notes)


def test_ocr_silk_layer_clips_requested_bounds(monkeypatch):
    from PIL import Image

    from gerber_ocr import ocr as ocr_mod

    seen: dict = {}
    monkeypatch.setattr(ocr_mod, "content_bounds", lambda _layers: (0.0, 0.0, 100.0, 80.0))

    def fake_raster(*_a, **kw):
        seen["bounds"] = kw.get("bounds")
        return Image.new("L", (20, 20), 0), (0.0, 0.0, 2.0, 2.0), 10.0

    monkeypatch.setattr(ocr_mod, "rasterize_layers", fake_raster)
    monkeypatch.setattr(ocr_mod, "_tiles", lambda *_a, **_k: [])
    ocr_mod.ocr_silk_layer(object(), bounds=(-10.0, -10.0, 12.0, 15.0))
    assert seen["bounds"] == (0.0, 0.0, 12.0, 15.0)
