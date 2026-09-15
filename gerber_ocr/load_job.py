"""Parse Gerber and build preview layers off the UI thread."""

from __future__ import annotations

from pathlib import Path

from .gerber import parse_gerber
from .pipeline import PipelineResult, run_pipeline
from .view_layers import IMAGE_SUFFIXES, build_view_layers

SKIP_PARSE = set(IMAGE_SUFFIXES)


def preview_dpi(nfiles: int) -> int:
    if nfiles >= 48:
        return 90
    if nfiles >= 24:
        return 120
    return 180


def parse_import_path(path: str):
    """Return (kind, value). kind is gerber, skip, or error."""
    suf = Path(path).suffix.lower()
    if suf in IMAGE_SUFFIXES or suf in {".csv", ".xlsx", ".xls", ".xlsm", ".txt", ".pdf", ".plc"}:
        return "skip", None
    try:
        return "gerber", parse_gerber(path)
    except Exception:
        return "skip", None


def assemble_loaded_job(
    files: list[str],
    parsed: dict,
    *,
    do_ocr: bool,
    side: str | None = None,
    dpi: int | None = None,
) -> tuple[PipelineResult, list, tuple, float, str]:
    gerber_files = [f for f in files if Path(f).suffix.lower() not in SKIP_PARSE]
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
            notes=[],
        )
    use_dpi = int(dpi) if dpi and int(dpi) > 0 else preview_dpi(max(len(files), 1))
    layers, origin, ppm = build_view_layers(
        files,
        dpi=use_dpi,
        parsed=parsed,
        full_masks=True,
    )
    return result, layers, origin, ppm, ""
