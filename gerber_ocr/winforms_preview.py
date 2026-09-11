"""Write a GerView-style board bitmap + sidecar for the WinForms pcbImagePanel."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def _files_for(src) -> tuple[list[str], str]:
    from .pipeline import collect_job_gerbers

    if isinstance(src, (list, tuple)):
        paths = [Path(p) for p in src]
        files: list[str] = []
        seen: set[str] = set()
        for path in paths:
            for item in collect_job_gerbers(path):
                key = str(Path(item).resolve()) if Path(item).exists() else str(item)
                if key in seen:
                    continue
                seen.add(key)
                files.append(item)
        name = paths[0].name if len(paths) == 1 else "merged"
        if paths and paths[0].is_dir():
            name = paths[0].name
        elif paths and not paths[0].is_dir():
            name = paths[0].stem if len(paths) == 1 else paths[0].stem
        return files, name
    src = Path(src)
    files = collect_job_gerbers(src)
    name = src.name if src.is_dir() else src.stem
    return files, name


def _progress(i: int, n: int, name: str) -> None:
    sys.stdout.write("progress={0}/{1}:{2}\n".format(i, n, name))
    sys.stdout.flush()


def write_preview(src, out_png: Path, *, do_ocr: bool = False) -> dict:
    from .load_job import assemble_loaded_job, parse_import_path
    from .view_layers import compose_view

    files, name = _files_for(src)
    parsed: dict = {}
    dxf_parsed: dict = {}
    n = max(len(files), 1)
    for i, path in enumerate(files, start=1):
        _progress(i, n, Path(path).name)
        kind, value = parse_import_path(path)
        if kind == "gerber":
            parsed[path] = value
        elif kind == "dxf":
            drawing, _note = value
            dxf_parsed[path] = drawing
    if do_ocr:
        _progress(n, n, "ocr")
    result, layers, origin, ppm, _note = assemble_loaded_job(
        files, parsed, dxf_parsed, do_ocr=do_ocr
    )
    img = compose_view(layers)
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png)
    placements = list(getattr(result, "placements", []) or [])
    layer_rows = []
    for layer in layers:
        layer_rows.append(
            {
                "name": layer.name,
                "count": int(getattr(layer, "count", 0) or 0),
                "kind": getattr(layer, "kind", ""),
                "visible": bool(getattr(layer, "visible", True)),
            }
        )
    meta = {
        "ppm": float(ppm),
        "origin": [float(x) for x in origin],
        "layer_name": name,
        "png": str(out_png),
        "placements": len(placements),
        "named": sum(1 for p in placements if getattr(p, "refdes", "")),
        "layers": layer_rows,
    }
    out_png.with_suffix(".json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    origin = meta["origin"]
    lines = [
        "ppm={0}".format(meta["ppm"]),
        "origin={0},{1},{2},{3}".format(*origin),
        "layer_name={0}".format(meta["layer_name"]),
        "placements={0}".format(meta["placements"]),
        "named={0}".format(meta["named"]),
    ]
    out_png.with_suffix(".meta").write_text("\n".join(lines) + "\n", encoding="utf-8")
    layer_txt = []
    for row in layer_rows:
        layer_txt.append(
            "{0}\t{1}\t{2}\t{3}".format(
                row["name"], row["count"], row["kind"], 1 if row["visible"] else 0
            )
        )
    out_png.with_suffix(".layers").write_text("\n".join(layer_txt) + "\n", encoding="utf-8")
    plc = ["refdes\tx\ty\trot\tw\th\tpads\tscore\tmatch\tocr\tpart\tlib\tmat"]
    for p in placements:
        plc.append(
            "\t".join(
                [
                    str(getattr(p, "refdes", "") or "").replace("\t", " "),
                    "{0:.4f}".format(float(p.x)),
                    "{0:.4f}".format(float(p.y)),
                    "{0:.2f}".format(float(p.rotation)),
                    "{0:.4f}".format(float(p.width)),
                    "{0:.4f}".format(float(p.height)),
                    str(int(p.pad_count)),
                    "{0:.3f}".format(float(p.score)),
                    str(getattr(p, "match", "") or ""),
                    str(getattr(p, "ocr_text", "") or "").replace("\t", " "),
                    str(getattr(p, "part", "") or "").replace("\t", " "),
                    str(getattr(p, "library", "") or "").replace("\t", " "),
                    str(getattr(p, "material", "") or "").replace("\t", " "),
                ]
            )
        )
    out_png.with_suffix(".plc").write_text("\n".join(plc) + "\n", encoding="utf-8")
    return meta


def write_aa_tile(
    src_png: Path,
    out_png: Path,
    src: tuple[float, float, float, float],
    dest_size: tuple[int, int],
) -> None:
    """LANCZOS the visible board crop to client pixels (zoom edge anti-alias)."""
    from PIL import Image

    im = Image.open(src_png).convert("RGB")
    sx, sy, sw, sh = src
    x0 = max(0, int(sx))
    y0 = max(0, int(sy))
    x1 = min(im.width, int(round(sx + max(sw, 1))))
    y1 = min(im.height, int(round(sy + max(sh, 1))))
    if x1 <= x0 or y1 <= y0:
        Image.new("RGB", (max(1, dest_size[0]), max(1, dest_size[1])), (0, 0, 0)).save(out_png)
        return
    crop = im.crop((x0, y0, x1, y1))
    dw = max(1, int(dest_size[0]))
    dh = max(1, int(dest_size[1]))
    tile = crop.resize((dw, dh), Image.LANCZOS)
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    tile.save(out_png)
