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


def _emit_stage(kind: str, name: str = "", hook=None) -> None:
    line = "stage={0}".format(kind) if not name else "stage={0}:{1}".format(kind, name)
    sys.stdout.write(line + "\n")
    sys.stdout.flush()
    if callable(hook):
        hook(kind, name)


def _atomic_text(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _atomic_png(img, path: Path) -> None:
    tmp = path.with_name(path.name + ".tmp")
    img.save(tmp, format="PNG")
    tmp.replace(path)


def _clear_preview_sidecars(out_png: Path) -> None:
    out_png = Path(out_png)
    for suf in (".png", ".json", ".meta", ".layers", ".plc", ".pads", ".job.pkl", ".geom"):
        path = out_png.with_suffix(suf) if suf != ".png" else out_png
        try:
            path.unlink()
        except OSError:
            pass
    for extra in (".T.png", ".B.png"):
        path = out_png.with_name(out_png.stem + extra)
        try:
            path.unlink()
        except OSError:
            pass


def _apply_side(layers, side) -> None:
    if not side:
        return
    from .view_layers import layer_side

    want = "back" if str(side).upper().startswith("B") else "front"
    for layer in layers:
        s = layer_side(layer)
        if s not in ("both", "none", want) and getattr(layer, "kind", "") != "coord":
            layer.visible = False


def _preview_canvas(gerbers, dxf_parsed, nfiles: int, dpi):
    from .gerber import content_bounds, union_bounds
    from .load_job import preview_dpi

    use_dpi = float(int(dpi) if dpi and int(dpi) > 0 else preview_dpi(max(nfiles, 1)))
    layers_g = [g for _path, g in gerbers]
    if layers_g:
        try:
            bounds = content_bounds(layers_g)
        except Exception:
            bounds = union_bounds(layers_g)
    else:
        boxes = []
        for drawing in dxf_parsed.values():
            b = getattr(drawing, "bounds", None)
            if b:
                boxes.append(b)
        if boxes:
            bounds = (
                min(b[0] for b in boxes),
                min(b[1] for b in boxes),
                max(b[2] for b in boxes),
                max(b[3] for b in boxes),
            )
        else:
            bounds = (0.0, 0.0, 1.0, 1.0)
    span = max(bounds[2] - bounds[0], bounds[3] - bounds[1], 1e-6)
    ppm = use_dpi / 25.4
    max_edge = 2048.0
    if span * ppm > max_edge:
        use_dpi = max(24.0, max_edge / span * 25.4)
        ppm = use_dpi / 25.4
    return bounds, use_dpi, ppm


def _raster_gerber_layer(path, g, bounds, dpi, index):
    import numpy as np

    from .render import rasterize_layers
    from .view_layers import (
        ViewLayer,
        color_for_filename,
        raster_kwargs_for,
        view_kind_for,
        view_kind_from_function,
        GERVIEW_ALPHA,
    )

    kind = view_kind_from_function(getattr(g, "file_function", ""), view_kind_for(path))
    img, origin, ppm = rasterize_layers(
        [g],
        dpi=dpi,
        bounds=bounds,
        bg=0,
        fg=255,
        **raster_kwargs_for(kind),
    )
    layer = ViewLayer(
        key=path,
        name=Path(path).name,
        kind="gerber",
        color=color_for_filename(path, index),
        visible=kind != "mask",
        path=path,
        mask=np.array(img) > 20,
        parsed=g,
        view_kind=kind,
        count=len(g.flashes) + len(getattr(g, "draws", ()) or ()) + len(g.regions),
        alpha=GERVIEW_ALPHA,
    )
    return layer, origin, ppm


def _raster_dxf_layer(path, drawing, bounds, dpi, index):
    from .dxf_io import rasterize_dxf
    from .view_layers import GERVIEW_ALPHA, ViewLayer, color_for_filename

    img, origin, ppm, mask = rasterize_dxf(drawing, dpi=dpi, bounds=bounds)
    vis = mask > 20 if getattr(mask, "ndim", 0) == 2 else mask.max(axis=2) > 20
    layer = ViewLayer(
        key=path,
        name=Path(path).name,
        kind="gerber",
        color=color_for_filename(path, index),
        visible=True,
        path=path,
        mask=vis,
        view_kind="silk",
        count=len(drawing.entities) + len(drawing.texts),
        alpha=GERVIEW_ALPHA,
    )
    return layer, origin, ppm


def _coord_layer():
    from .view_layers import COORD_COLOR, COORD_KEY, COORD_NAME, ViewLayer

    return ViewLayer(COORD_KEY, COORD_NAME, "coord", COORD_COLOR, visible=False)


def _rebuild_view_layers(gerbers, dxf_parsed, bounds, dpi):
    from .view_layers import COORD_COLOR, COORD_KEY, COORD_NAME, ViewLayer

    out = [ViewLayer(COORD_KEY, COORD_NAME, "coord", COORD_COLOR, visible=False)]
    origin = bounds
    ppm = float(dpi) / 25.4
    for i, (path, g) in enumerate(gerbers):
        layer, origin, ppm = _raster_gerber_layer(path, g, bounds, dpi, i)
        out.append(layer)
    for i, (path, drawing) in enumerate(dxf_parsed.items()):
        layer, origin, ppm = _raster_dxf_layer(path, drawing, origin, dpi, i + len(gerbers))
        out.append(layer)
    return out, origin, ppm


def write_preview(
    src,
    out_png: Path,
    *,
    do_ocr: bool = False,
    extract: bool = False,
    side: str | None = None,
    dpi: int | None = None,
    stage=None,
) -> dict:
    from concurrent.futures import ThreadPoolExecutor

    from .load_job import parse_import_path
    from .pipeline import PipelineResult, run_pipeline

    files, name = _files_for(src)
    out_png = Path(out_png)
    _clear_preview_sidecars(out_png)
    parsed: dict = {}
    dxf_parsed: dict = {}
    gerbers: list = []
    n = max(len(files), 1)
    layers = [_coord_layer()]
    origin = (0.0, 0.0, 1.0, 1.0)
    ppm = 180.0 / 25.4
    canvas_key = None
    workers = min(8, max(1, len(files)))
    if files:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(parse_import_path, path) for path in files]
            for i, (path, fut) in enumerate(zip(files, futs), start=1):
                kind, value = fut.result()
                _progress(i, n, Path(path).name)
                if kind == "gerber":
                    parsed[path] = value
                    gerbers.append((path, value))
                elif kind == "dxf":
                    drawing, _note = value
                    dxf_parsed[path] = drawing
                else:
                    continue
                bounds, use_dpi, ppm = _preview_canvas(gerbers, dxf_parsed, len(files), dpi)
                key = (tuple(round(float(x), 4) for x in bounds), round(float(use_dpi), 3))
                if canvas_key != key:
                    layers, origin, ppm = _rebuild_view_layers(gerbers, dxf_parsed, bounds, use_dpi)
                    canvas_key = key
                elif kind == "gerber":
                    layer, origin, ppm = _raster_gerber_layer(path, value, bounds, use_dpi, len(gerbers) - 1)
                    layers.append(layer)
                else:
                    layer, origin, ppm = _raster_dxf_layer(path, dxf_parsed[path], origin, use_dpi, len(gerbers) + len(dxf_parsed) - 1)
                    layers.append(layer)
                _apply_side(layers, side)
                save_preview_outputs(
                    out_png,
                    layers,
                    origin,
                    ppm,
                    placements=[],
                    layer_name=name,
                    products=("png", "meta", "layers", "pads"),
                )
                _emit_stage("layer", Path(path).name, stage)
    try:
        from .cad_cam import apply_gbrjob_file_functions, find_gbrjob, parse_gbrjob

        job = None
        for path in files:
            if Path(path).suffix.lower() == ".gbrjob":
                job = Path(path)
                break
        if job is None and files:
            job = find_gbrjob(Path(files[0]).parent)
        if job is not None and parsed:
            apply_gbrjob_file_functions(parsed, parse_gbrjob(job))
            bounds, use_dpi, ppm = _preview_canvas(gerbers, dxf_parsed, len(files), dpi)
            layers, origin, ppm = _rebuild_view_layers(gerbers, dxf_parsed, bounds, use_dpi)
            _apply_side(layers, side)
            save_preview_outputs(
                out_png,
                layers,
                origin,
                ppm,
                placements=[],
                layer_name=name,
                products=("png", "meta", "layers", "pads"),
            )
            _emit_stage("layers", "", stage)
    except Exception:
        pass
    try:
        write_job_cache(out_png.with_suffix(".job.pkl"), layers, origin, ppm)
    except Exception as exc:
        sys.stderr.write("job-cache: {0}\n".format(exc))
    gerber_files = [path for path, _g in gerbers]
    # 导入后自动提坐标；--ocr 时继续跑丝印位号识别。
    do_extract = bool(extract or do_ocr)
    if do_extract and gerber_files:
        result = run_pipeline(
            gerber_files, do_ocr=False, roi_ocr=False, parsed=parsed, side=side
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
            notes=["DXF"] if dxf_parsed else [],
        )
    from .dxf_io import placements_from_dxf

    for path, drawing in dxf_parsed.items():
        extra = placements_from_dxf(drawing)
        result.placements.extend(extra)
        result.notes.append("DXF {0} {1} {2}".format(Path(path).name, "\u6587\u5b57", len(extra)))
    placements = list(getattr(result, "placements", []) or [])
    notes = list(getattr(result, "notes", []) or [])
    save_preview_outputs(
        out_png,
        layers,
        origin,
        ppm,
        placements=placements,
        layer_name=name,
        notes=notes,
        products=("png", "meta", "layers", "plc", "pads"),
    )
    _emit_stage("parts", "", stage)
    if do_ocr and gerber_files:
        _progress(n, n, "ocr")
        result = run_pipeline(
            gerber_files, do_ocr=True, roi_ocr=True, existing=result, parsed=parsed, side=side
        )
        for path, drawing in dxf_parsed.items():
            extra = placements_from_dxf(drawing)
            result.placements.extend(extra)
        placements = list(getattr(result, "placements", []) or [])
        notes = list(getattr(result, "notes", []) or [])
        save_preview_outputs(
            out_png,
            layers,
            origin,
            ppm,
            placements=placements,
            layer_name=name,
            notes=notes,
            products=("png", "meta", "layers", "plc", "pads"),
        )
        _emit_stage("ocr", "", stage)
    meta = save_preview_outputs(
        out_png,
        layers,
        origin,
        ppm,
        placements=placements,
        layer_name=name,
        notes=notes,
    )
    _emit_stage("done", "", stage)
    return meta


def save_preview_outputs(
    out_png,
    layers,
    origin,
    ppm,
    *,
    placements=None,
    layer_name: str = "",
    notes=None,
    products=None,
) -> dict:
    from .job_ops import dump_plc
    from .pad_geom import PAD_OVERLAY_OUTLINE_MAX, overlay_draw_kind, pad_overlay_prims
    from .view_layers import COORD_NAME, compose_view, gerview_geom_text, layer_display_name

    wanted = set(products) if products else {"png", "meta", "layers", "plc", "pads", "cache", "faces"}
    if "layers" in wanted:
        wanted.add("geom")
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    placements = list(placements or [])
    origin_l = [float(x) for x in origin]
    layer_rows = []
    n_parts = len(placements)
    for layer in layers:
        kind = getattr(layer, "kind", "")
        is_coord = kind == "coord" or getattr(layer, "name", "") == COORD_NAME
        count = n_parts if is_coord else int(getattr(layer, "count", 0) or 0)
        visible = bool(getattr(layer, "visible", True))
        if is_coord:
            visible = bool(getattr(layer, "visible", False))
        layer_rows.append(
            {
                "name": layer.name,
                "count": count,
                "kind": kind,
                "visible": visible,
                "label": layer_display_name(
                    layer.name, getattr(layer, "view_kind", "") or "", kind=kind
                ),
                "view_kind": "" if is_coord else str(getattr(layer, "view_kind", "") or ""),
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
    if "png" in wanted:
        _atomic_png(compose_view(layers), out_png)
    if "meta" in wanted:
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
        _atomic_text(out_png.with_suffix(".meta"), "\n".join(lines) + "\n")
    if "layers" in wanted:
        layer_txt = []
        for row in layer_rows:
            layer_txt.append(
                "{0}\t{1}\t{2}\t{3}\t{4}\t{5}".format(
                    row["name"],
                    row["count"],
                    row["kind"],
                    1 if row["visible"] else 0,
                    row.get("label") or "",
                    row.get("view_kind") or "",
                )
            )
        _atomic_text(out_png.with_suffix(".layers"), "\n".join(layer_txt) + "\n")
    if "geom" in wanted:
        _atomic_text(out_png.with_suffix(".geom"), gerview_geom_text(layers))
    if "plc" in wanted:
        dump_plc(placements, out_png.with_suffix(".plc"))
    if "pads" in wanted:
        pad_lines = ["x\ty\tw\th\tlayer\tpts\tkind"]
        n_pads = 0
        for layer in layers:
            parsed_layer = getattr(layer, "parsed", None)
            if parsed_layer is None or not getattr(layer, "visible", True):
                continue
            role = str(getattr(layer, "view_kind", "") or getattr(layer, "kind", "") or "").lower()
            if role in ("outline", "coord", "silk", "mask") or getattr(layer, "kind", "") == "coord":
                continue
            for prim in pad_overlay_prims(parsed_layer):
                ring = prim.poly[:PAD_OVERLAY_OUTLINE_MAX]
                pts = ";".join("{0:.4f},{1:.4f}".format(x, y) for x, y in ring)
                pad_lines.append(
                    "{0:.4f}\t{1:.4f}\t{2:.4f}\t{3:.4f}\t{4}\t{5}\t{6}".format(
                        prim.x,
                        prim.y,
                        prim.w,
                        prim.h,
                        layer.name,
                        pts,
                        overlay_draw_kind(prim),
                    )
                )
                n_pads += 1
                if n_pads >= 20000:
                    break
            if n_pads >= 20000:
                break
        _atomic_text(out_png.with_suffix(".pads"), "\n".join(pad_lines) + "\n")
    if "cache" in wanted:
        try:
            write_job_cache(out_png.with_suffix(".job.pkl"), layers, origin_l, ppm)
        except Exception as exc:
            sys.stderr.write("job-cache: {0}\n".format(exc))
    meta["dual"] = False
    if "faces" in wanted:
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


_JOB_MEM: dict = {}


def load_job_cache(path):
    import pickle

    data = pickle.loads(Path(path).read_bytes())
    return data["layers"], data["origin"], float(data["ppm"])


def _load_job_cache_mem(path):
    """Keep parsed job layers in-process so idle tiles are not pickle-bound."""
    p = Path(path)
    key = str(p)
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return load_job_cache(path)
    hit = _JOB_MEM.get(key)
    if hit is not None and hit[0] == mtime:
        return hit[1], hit[2], hit[3]
    layers, origin, ppm = load_job_cache(path)
    _JOB_MEM[key] = (mtime, layers, origin, ppm)
    return layers, origin, ppm


def _parse_job(gerber):
    """Parse Gerber/DXF for a 1:1 idle tile. Skip OCR and the import pipeline."""
    from .load_job import parse_import_path, preview_dpi
    from .view_layers import build_view_layers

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
    layers, origin, ppm = build_view_layers(
        files,
        dpi=preview_dpi(max(len(files), 1)),
        parsed=parsed,
        drawings=dxf_parsed,
        full_masks=False,
    )
    return layers, origin, float(ppm)


def _emit_aa_stage(kind: str, out_png: Path | None = None) -> None:
    line = "stage=aa-{0}".format(kind)
    sys.stdout.write(line + "\n")
    sys.stdout.flush()
    if out_png is None:
        return
    try:
        _atomic_text(Path(out_png).with_suffix(".stage"), line + "\n")
    except OSError:
        pass


def _tile_lit(im) -> bool:
    ext = im.getextrema()
    if not ext:
        return False
    if isinstance(ext[0], tuple):
        return any(band[1] > 16 for band in ext)
    return ext[1] > 16


def _resize_aa(im, size: tuple[int, int]):
    """Coverage downsample (BOX) or bilinear upsample. Lanczos rings CAD edges into ghost geometry."""
    from PIL import Image

    dw, dh = max(1, int(size[0])), max(1, int(size[1]))
    sw, sh = im.size
    if dw == sw and dh == sh:
        return im
    if dw <= sw and dh <= sh:
        return im.resize((dw, dh), Image.Resampling.BOX)
    return im.resize((dw, dh), Image.Resampling.BILINEAR)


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
    fast: bool = False,
    bounds_mm: tuple[float, float, float, float] | None = None,
) -> str:
    """smt-mes redraw: Image.new(client W×H) then _pil_flash at current scale.

    fast=True is _request_fast_redraw (16ms LOD). Full idle is 120ms.
    Never upsample the preview PNG as the zoomed image.

    Returns 'vector', 'vector-error', or 'png'. Cache origin/ppm always win over CLI
    (WinForms always passes --origin/--ppm, which may be the BoardPanel default).
    """
    import math

    from PIL import Image

    from .view_layers import compose_window, layer_vector_window

    dw = max(1, int(dest_size[0]))
    dh = max(1, int(dest_size[1]))
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    im = Image.open(src_png).convert("RGB")
    sx, sy, sw, sh = (float(v) for v in src)

    def crop_px():
        ix0 = int(math.floor(sx))
        iy0 = int(math.floor(sy))
        ix1 = int(math.ceil(sx + max(sw, 1.0)))
        iy1 = int(math.ceil(sy + max(sh, 1.0)))
        return ix0, iy0, ix1, iy1

    def png_fallback() -> str:
        # Only for jobs with no parsed gerber (overlay/DXF). Parsed copper
        # must never nearest-neighbor upsample the preview PNG.
        ix0, iy0, ix1, iy1 = crop_px()
        x0 = max(0, ix0)
        y0 = max(0, iy0)
        x1 = min(im.width, max(ix1, x0 + 1))
        y1 = min(im.height, max(iy1, y0 + 1))
        if x1 <= x0 or y1 <= y0:
            Image.new("RGB", (dw, dh), (0, 0, 0)).save(out_png)
        else:
            _resize_aa(im.crop((x0, y0, x1, y1)), (dw, dh)).save(out_png)
        _emit_aa_stage("png-fallback", out_png)
        return "png"

    cli_origin, cli_ppm = origin, ppm
    layers = None
    if cache:
        try:
            layers, origin, ppm = _load_job_cache_mem(cache)
        except Exception as exc:
            sys.stderr.write("aa-cache: {0}\n".format(exc))
            layers = None
    if layers is None and gerber:
        try:
            layers, origin0, ppm0 = _parse_job(gerber)
            # PNG pixels live in the sidecar frame. CLI origin/ppm come from .meta.
            origin = cli_origin if cli_origin is not None else origin0
            ppm = cli_ppm if cli_ppm is not None else ppm0
        except Exception as exc:
            sys.stderr.write("aa-gerber: {0}\n".format(exc))
            layers = None
    if bounds_mm is not None and origin is not None and ppm:
        ppm_f = float(ppm)
        ox0, _oy0, _ox1, oy1 = (float(v) for v in origin[:4])
        xmin_b, ymin_b, xmax_b, ymax_b = (float(v) for v in bounds_mm[:4])
        if ymin_b > ymax_b:
            ymin_b, ymax_b = ymax_b, ymin_b
        # Inverse of BoardPanel.MmAtClient / s2w → PNG pixels, for mask LOD + png_fallback.
        sx = (xmin_b - ox0) * ppm_f
        sy = (oy1 - ymax_b) * ppm_f
        sw = (xmax_b - xmin_b) * ppm_f
        sh = (ymax_b - ymin_b) * ppm_f
    if layers and origin is not None and ppm and any(layer_vector_window(L) for L in layers):
        try:
            ppm = float(ppm)
            if bounds_mm is not None:
                xmin, ymin, xmax, ymax = (float(v) for v in bounds_mm[:4])
                if ymin > ymax:
                    ymin, ymax = ymax, ymin
            else:
                ox0, _oy0, _ox1, oy1 = (float(v) for v in origin[:4])
                # Match BoardPanel.MmAtClient when src is PNG pixels.
                xmin = ox0 + sx / ppm
                xmax = ox0 + (sx + max(sw, 1e-9)) / ppm
                ymax = oy1 - sy / ppm
                ymin = oy1 - (sy + max(sh, 1e-9)) / ppm
                if ymin > ymax:
                    ymin, ymax = ymax, ymin
            bounds = (xmin, ymin, xmax, ymax)
            ix0, iy0, ix1, iy1 = crop_px()
            span_x = max(xmax - xmin, 1e-9)
            dpi = float(dw) / span_x * 25.4
            # smt-mes _pil_flash: Image.new(W,H) then ellipse/rectangle/rounded_rectangle.
            tile = compose_window(
                layers,
                bounds,
                dpi,
                src_px=(ix0, iy0, ix1, iy1),
                size=(dw, dh),
                fast=bool(fast),
            )
            if tile.size == (8, 8) and (dw > 8 or dh > 8):
                raise RuntimeError("aa-vector-empty")
            tile.save(out_png)
            _emit_aa_stage("vector", out_png)
            return "vector"
        except Exception as exc:
            sys.stderr.write("aa-vector: {0}\n".format(exc))
            _emit_aa_stage("vector-error", out_png)
            return "vector-error"
    return png_fallback()


def _parse_tile_line(raw: str):
    import argparse
    import os
    import shlex

    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--image", default="")
    p.add_argument("-o", "--out", default="")
    p.add_argument("--src", default="")
    p.add_argument("--bounds", default="")
    p.add_argument("--size", default="")
    p.add_argument("--gerber", action="append", default=[])
    p.add_argument("--origin", default="")
    p.add_argument("--ppm", default="")
    p.add_argument("--cache", default="")
    p.add_argument("--fast", action="store_true")
    posix = os.name != "nt"
    return p.parse_args(shlex.split(raw, posix=posix))


def serve_aa_tiles(stdin=None) -> int:
    """Keep one interpreter + job.pkl in memory (smt-mes idle redraw)."""
    inf = stdin if stdin is not None else sys.stdin
    for raw in inf:
        line = (raw or "").strip()
        if not line:
            continue
        low = line.lower()
        if low in ("quit", "exit"):
            return 0
        try:
            args = _parse_tile_line(line)
            src = [0.0, 0.0, 1.0, 1.0]
            if args.src:
                src = [float(x) for x in args.src.split(",")]
            size = [int(x) for x in args.size.split(",")]
            origin = None
            if args.origin:
                origin = [float(x) for x in args.origin.split(",")]
            ppm = float(args.ppm) if args.ppm else None
            gerber = [g for g in (args.gerber or []) if g] or None
            bounds = None
            if getattr(args, "bounds", ""):
                bounds = tuple(float(x) for x in args.bounds.split(","))
            write_aa_tile(
                Path(args.image),
                Path(args.out),
                (src[0], src[1], src[2], src[3]),
                (size[0], size[1]),
                gerber=gerber,
                origin=origin,
                ppm=ppm,
                cache=args.cache or None,
                fast=bool(getattr(args, "fast", False)),
                bounds_mm=bounds,
            )
        except Exception as exc:
            sys.stderr.write("aa-serve: {0}\n".format(exc))
            sys.stderr.flush()
            _emit_aa_stage("vector-error")
    return 0
