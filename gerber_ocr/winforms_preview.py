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


def write_preview(src, out_png: Path, *, do_ocr: bool = False, side: str | None = None, dpi: int | None = None) -> dict:
    from concurrent.futures import ThreadPoolExecutor, as_completed

    from .load_job import assemble_loaded_job, parse_import_path

    files, name = _files_for(src)
    parsed: dict = {}
    dxf_parsed: dict = {}
    n = max(len(files), 1)
    workers = min(8, max(1, len(files)))
    if len(files) <= 1:
        jobs = [(1, files[0], parse_import_path(files[0]))] if files else []
    else:
        jobs = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(parse_import_path, path): (i, path) for i, path in enumerate(files, start=1)}
            for fut in as_completed(futs):
                i, path = futs[fut]
                jobs.append((i, path, fut.result()))
        jobs.sort(key=lambda row: row[0])
    for i, path, (kind, value) in jobs:
        _progress(i, n, Path(path).name)
        if kind == "gerber":
            parsed[path] = value
        elif kind == "dxf":
            drawing, _note = value
            dxf_parsed[path] = drawing
    try:
        from .cad_cam import apply_gbrjob_file_functions, find_gbrjob, parse_gbrjob

        job = None
        for path in files:
            if Path(path).suffix.lower() == ".gbrjob":
                job = Path(path)
                break
        if job is None and files:
            job = find_gbrjob(Path(files[0]).parent)
        if job is not None:
            apply_gbrjob_file_functions(parsed, parse_gbrjob(job))
    except Exception:
        pass
    if do_ocr:
        _progress(n, n, "ocr")
    result, layers, origin, ppm, _note = assemble_loaded_job(
        files, parsed, dxf_parsed, do_ocr=do_ocr, side=side, dpi=dpi
    )
    if side:
        from .view_layers import layer_side

        want = "back" if str(side).upper().startswith("B") else "front"
        for layer in layers:
            s = layer_side(layer)
            if s not in ("both", "none", want) and getattr(layer, "kind", "") != "coord":
                layer.visible = False
    placements = list(getattr(result, "placements", []) or [])
    notes = list(getattr(result, "notes", []) or [])
    return save_preview_outputs(
        out_png,
        layers,
        origin,
        ppm,
        placements=placements,
        layer_name=name,
        notes=notes,
    )


def save_preview_outputs(
    out_png,
    layers,
    origin,
    ppm,
    *,
    placements=None,
    layer_name: str = "",
    notes=None,
) -> dict:
    from .job_ops import dump_plc
    from .pad_geom import pad_overlay_prims
    from .view_layers import compose_view, layer_display_name

    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img = compose_view(layers)
    img.save(out_png)
    placements = list(placements or [])
    origin_l = [float(x) for x in origin]
    layer_rows = []
    for layer in layers:
        layer_rows.append(
            {
                "name": layer.name,
                "count": int(getattr(layer, "count", 0) or 0),
                "kind": getattr(layer, "kind", ""),
                "visible": bool(getattr(layer, "visible", True)),
                "label": layer_display_name(
                    layer.name, getattr(layer, "view_kind", "") or "", kind=getattr(layer, "kind", "")
                ),
            }
        )
    meta = {
        "ppm": float(ppm),
        "origin": origin_l,
        "layer_name": layer_name or "",
        "png": str(out_png),
        "placements": len(placements),
        "named": sum(1 for p in placements if getattr(p, "refdes", "")),
        "layers": layer_rows,
        "notes": list(notes or []),
    }
    out_png.with_suffix(".json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    lines = [
        "ppm={0}".format(meta["ppm"]),
        "origin={0},{1},{2},{3}".format(*origin_l),
        "layer_name={0}".format(meta["layer_name"]),
        "placements={0}".format(meta["placements"]),
        "named={0}".format(meta["named"]),
    ]
    if notes:
        lines.append("notes={0}".format(" | ".join(str(n) for n in notes)))
    out_png.with_suffix(".meta").write_text("\n".join(lines) + "\n", encoding="utf-8")
    layer_txt = []
    for row in layer_rows:
        layer_txt.append(
            "{0}\t{1}\t{2}\t{3}\t{4}".format(
                row["name"], row["count"], row["kind"], 1 if row["visible"] else 0, row.get("label") or ""
            )
        )
    out_png.with_suffix(".layers").write_text("\n".join(layer_txt) + "\n", encoding="utf-8")
    dump_plc(placements, out_png.with_suffix(".plc"))
    pad_lines = ["x\ty\tw\th\tlayer\tpts"]
    n_pads = 0
    for layer in layers:
        parsed_layer = getattr(layer, "parsed", None)
        if parsed_layer is None or not getattr(layer, "visible", True):
            continue
        role = str(getattr(layer, "view_kind", "") or getattr(layer, "kind", "") or "").lower()
        if role in ("outline", "coord") or getattr(layer, "kind", "") == "coord":
            continue
        for prim in pad_overlay_prims(parsed_layer):
            pts = ";".join("{0:.4f},{1:.4f}".format(x, y) for x, y in prim.poly[:32])
            pad_lines.append(
                "{0:.4f}\t{1:.4f}\t{2:.4f}\t{3:.4f}\t{4}\t{5}".format(
                    prim.x, prim.y, prim.w, prim.h, layer.name, pts
                )
            )
            n_pads += 1
            if n_pads >= 20000:
                break
        if n_pads >= 20000:
            break
    out_png.with_suffix(".pads").write_text("\n".join(pad_lines) + "\n", encoding="utf-8")
    try:
        write_job_cache(out_png.with_suffix(".job.pkl"), layers, origin_l, ppm)
    except Exception as exc:
        sys.stderr.write("job-cache: {0}\n".format(exc))
    meta["dual"] = write_face_pngs(layers, out_png)
    return meta


def write_face_pngs(layers, out_png) -> bool:
    """GerView 主视图/子视图: write .T.png and .B.png when both faces exist."""
    from .view_layers import compose_side, layer_side

    sides = set()
    for layer in layers or []:
        if getattr(layer, "kind", "") != "gerber":
            continue
        sides.add(layer_side(layer))
    if "front" not in sides or "back" not in sides:
        return False
    out_png = Path(out_png)
    compose_side(layers, "front").save(out_png.with_name(out_png.stem + ".T.png"))
    compose_side(layers, "back").save(out_png.with_name(out_png.stem + ".B.png"))
    return True


def write_job_cache(path, layers, origin, ppm) -> None:
    import pickle
    from dataclasses import replace

    slim = [replace(layer, mask=None) for layer in layers]
    Path(path).write_bytes(
        pickle.dumps(
            {"origin": [float(x) for x in origin], "ppm": float(ppm), "layers": slim},
            protocol=4,
        )
    )


def load_job_cache(path):
    import pickle

    data = pickle.loads(Path(path).read_bytes())
    return data["layers"], data["origin"], float(data["ppm"])


def _parse_job(gerber):
    from .load_job import assemble_loaded_job, parse_import_path

    files, _ = _files_for(gerber)
    parsed: dict = {}
    dxf_parsed: dict = {}
    for path in files:
        kind, value = parse_import_path(path)
        if kind == "gerber":
            parsed[path] = value
        elif kind == "dxf":
            drawing, _note = value
            dxf_parsed[path] = drawing
    _result, layers, origin, ppm, _note = assemble_loaded_job(
        files, parsed, dxf_parsed, do_ocr=False
    )
    return layers, origin, float(ppm)


def _tile_lit(im) -> bool:
    ext = im.getextrema()
    if not ext:
        return False
    if isinstance(ext[0], tuple):
        return any(band[1] > 16 for band in ext)
    return ext[1] > 16


def write_aa_tile(
    src_png: Path,
    out_png: Path,
    src: tuple[float, float, float, float],
    dest_size: tuple[int, int],
    *,
    gerber=None,
    origin=None,
    ppm: float | None = None,
    cache=None,
) -> None:
    """Visible window at client pixels. Prefer vector compose_window (2x + LANCZOS)."""
    import math

    from PIL import Image

    from .view_layers import compose_window, layer_vector_window

    dw = max(1, int(dest_size[0]))
    dh = max(1, int(dest_size[1]))
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    im = Image.open(src_png).convert("RGB")
    sx, sy, sw, sh = src
    ix0 = int(math.floor(sx))
    iy0 = int(math.floor(sy))
    ix1 = int(math.ceil(sx + max(sw, 1.0)))
    iy1 = int(math.ceil(sy + max(sh, 1.0)))

    def png_fallback() -> None:
        x0 = max(0, ix0)
        y0 = max(0, iy0)
        x1 = min(im.width, max(ix1, x0 + 1))
        y1 = min(im.height, max(iy1, y0 + 1))
        if x1 <= x0 or y1 <= y0:
            Image.new("RGB", (dw, dh), (0, 0, 0)).save(out_png)
            return
        im.crop((x0, y0, x1, y1)).resize((dw, dh), Image.LANCZOS).save(out_png)

    layers = None
    if cache:
        try:
            layers, origin_c, ppm_c = load_job_cache(cache)
            if origin is None:
                origin = origin_c
            if ppm is None:
                ppm = ppm_c
        except Exception as exc:
            sys.stderr.write("aa-cache: {0}\n".format(exc))
            layers = None
    if layers is None and gerber:
        try:
            layers, origin0, ppm0 = _parse_job(gerber)
            if origin is None:
                origin = origin0
            if ppm is None:
                ppm = ppm0
        except Exception as exc:
            sys.stderr.write("aa-gerber: {0}\n".format(exc))
            layers = None
    if layers and origin is not None and ppm and any(layer_vector_window(L) for L in layers):
        try:
            ppm = float(ppm)
            # Match desktop._raster_viewport: origin ymin + bitmap Y-down.
            xmin = float(origin[0]) + float(ix0) / ppm
            ymin = float(origin[1]) + (im.height - 1 - iy1) / ppm
            xmax = float(origin[0]) + float(ix1) / ppm
            ymax = float(origin[1]) + (im.height - 1 - iy0) / ppm
            bounds = (xmin, ymin, xmax, ymax)
            span_x = max(xmax - xmin, 1e-9)
            dpi = float(dw) / span_x * 25.4
            hi = compose_window(
                layers,
                bounds,
                dpi * 2.0,
                src_px=(ix0, iy0, ix1, iy1),
                size=(dw * 2, dh * 2),
            )
            if hi.size == (8, 8) and (dw > 8 or dh > 8):
                raise RuntimeError("aa-vector-empty")
            if hi.size[0] >= 8 and hi.size[1] >= 8:
                tile = hi.resize((dw, dh), Image.LANCZOS)
                if _tile_lit(tile):
                    tile.save(out_png)
                    return
        except Exception as exc:
            sys.stderr.write("aa-vector: {0}\n".format(exc))
    png_fallback()
