"""Parse Gerber/DXF and build preview layers off the Tk thread."""

from __future__ import annotations

from pathlib import Path

from .dxf_io import parse_dxf, placements_from_dxf
from .gerber import parse_gerber
from .pipeline import PipelineResult, run_pipeline
from .view_layers import IMAGE_SUFFIXES, build_view_layers

SKIP_PARSE = {".dxf", ".dwg"} | IMAGE_SUFFIXES
DXF_SUF = {".dxf", ".dwg"}
IMPORTED_DXF = "\u5df2\u5bfc\u5165 DXF"
NEED_DXF = "DWG \u9700\u5148\u53e6\u5b58\u4e3a DXF \u518d\u5bfc\u5165"


def preview_dpi(nfiles: int) -> int:
    if nfiles >= 48:
        return 90
    if nfiles >= 24:
        return 120
    return 180


def parse_import_path(path: str, *, pick_dxf=None):
    """Return (kind, value). kind is gerber, dxf, skip, or error."""
    suf = Path(path).suffix.lower()
    if suf in IMAGE_SUFFIXES:
        return "skip", None
    if suf in DXF_SUF:
        try:
            drawing = parse_dxf(path, pick_dxf=pick_dxf)
        except ValueError as exc:
            return "error", str(exc) or NEED_DXF
        except Exception as exc:
            return "error", str(exc) or NEED_DXF
        note = IMPORTED_DXF if suf == ".dwg" else ""
        return "dxf", (drawing, note)
    try:
        raw = Path(path).read_bytes()[:8000].decode("latin-1", errors="replace")
    except OSError:
        raw = ""
    if raw:
        from .odb import looks_like_odb_features, gerber_from_odb_features

        if looks_like_odb_features(raw) or Path(path).name.lower() in {"features", "features2"}:
            try:
                return "gerber", gerber_from_odb_features(path)
            except Exception:
                pass
    try:
        return "gerber", parse_gerber(path)
    except Exception:
        return "skip", None


def assemble_loaded_job(
    files: list[str],
    parsed: dict,
    dxf_parsed: dict,
    *,
    do_ocr: bool,
    side: str | None = None,
    dpi: int | None = None,
) -> tuple[PipelineResult, list, tuple, float, str]:
    gerber_files = [f for f in files if Path(f).suffix.lower() not in SKIP_PARSE]
    dxf_files = [f for f in files if Path(f).suffix.lower() in DXF_SUF]
    note = ""
    if gerber_files:
        result = run_pipeline(
            gerber_files, do_ocr=do_ocr, roi_ocr=do_ocr, parsed=parsed, side=side
        )
    else:
        result = PipelineResult(
            roles={},
            components=[],
            placements=[],
            bounds=(0, 0, 1, 1),
            silk=[],
            paste=[],
            pads=[],
            notes=["DXF"],
        )
    for path in dxf_files:
        drawing = dxf_parsed.get(path)
        if drawing is None:
            continue
        extra = placements_from_dxf(drawing)
        result.placements.extend(extra)
        result.notes.append(f"DXF {Path(path).name} \u6587\u5b57 {len(extra)}")
    use_dpi = int(dpi) if dpi and int(dpi) > 0 else preview_dpi(max(len(files), 1))
    layers, origin, ppm = build_view_layers(
        files,
        dpi=use_dpi,
        parsed=parsed,
        drawings=dxf_parsed,
        full_masks=True,
    )
    return result, layers, origin, ppm, note
