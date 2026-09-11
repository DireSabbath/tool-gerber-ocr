"""Write a GerView-style board bitmap + json for the WinForms PictureBox/Panel."""

from __future__ import annotations

import json
from pathlib import Path


def write_preview(src: Path, out_png: Path) -> dict:
    from .load_job import assemble_loaded_job, parse_import_path
    from .pipeline import collect_gerbers
    from .view_layers import compose_view

    src = Path(src)
    files = collect_gerbers(src) if src.is_dir() else [str(src)]
    parsed: dict = {}
    for path in files:
        kind, value = parse_import_path(path)
        if kind == "gerber":
            parsed[path] = value
    result, layers, origin, ppm, _note = assemble_loaded_job(files, parsed, {}, do_ocr=False)
    img = compose_view(layers)
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png)
    name = src.name if src.is_dir() else src.stem
    meta = {
        "ppm": float(ppm),
        "origin": [float(x) for x in origin],
        "layer_name": name,
        "png": str(out_png),
        "placements": len(getattr(result, "placements", []) or []),
    }
    out_png.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    origin = meta["origin"]
    lines = [
        "ppm={0}".format(meta["ppm"]),
        "origin={0},{1},{2},{3}".format(*origin),
        "layer_name={0}".format(meta["layer_name"]),
    ]
    out_png.with_suffix(".meta").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return meta
