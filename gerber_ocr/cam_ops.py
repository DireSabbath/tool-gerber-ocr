"""CAM ops on parsed Gerber layers (GerView graphic / layer actions).

Delete punches D03 flashes then re-rasterizes (not overlay-only). Merge / XOR
become persistent ViewLayer rows. Color changes recompose the same origin/ppm.
"""

from __future__ import annotations

from pathlib import Path
import math

import numpy as np

from .gerber import Flash, GerberLayer
from .gerview import (
    PACKAGE_NAME_TO_MATERIAL,
    POLARITY_DEFAULT,
    YAMAHA_BOARD_FIX,
    is_chip_refdes,
    looks_like_led_package,
    material_from_package,
    polarity_offset,
)
from .match import Placement
from .view_layers import (
    ViewLayer,
    add_image_layer,
    layer_side,
    raster_kwargs_for,
    xor_visible_layers,
)
from .yamaha import parse_table, reconcile_placements


def parse_boxes(raw: str) -> list[tuple[float, float, float, float]]:
    """Parse `x,y,w,h;...` center-size boxes into (xmin, ymin, xmax, ymax)."""
    out: list[tuple[float, float, float, float]] = []
    for chunk in str(raw or "").replace("|", ";").split(";"):
        bits = [b.strip() for b in chunk.replace(" ", ",").split(",") if b.strip()]
        if len(bits) < 4:
            continue
        try:
            x, y, w, h = (float(bits[0]), float(bits[1]), float(bits[2]), float(bits[3]))
        except ValueError:
            continue
        hw, hh = abs(w) * 0.5, abs(h) * 0.5
        out.append((x - hw, y - hh, x + hw, y + hh))
    return out


def parse_rgb(raw: str) -> tuple[int, int, int]:
    bits = [b.strip() for b in str(raw or "").replace(";", ",").split(",") if b.strip()]
    if len(bits) < 3:
        raise ValueError("rgb needs r,g,b")
    rgb = []
    for tok in bits[:3]:
        try:
            rgb.append(max(0, min(255, int(float(tok)))))
        except ValueError:
            rgb.append(0)
    return int(rgb[0]), int(rgb[1]), int(rgb[2])


def _in_box(x: float, y: float, box, pad: float = 0.04) -> bool:
    x0, y0, x1, y1 = box
    return (x0 - pad) <= float(x) <= (x1 + pad) and (y0 - pad) <= float(y) <= (y1 + pad)


def origin_tuple(origin) -> tuple[float, float, float, float]:
    vals = [float(v) for v in (origin or (0, 0, 1, 1))]
    while len(vals) < 4:
        vals.append(vals[-1] if vals else 0.0)
    return (vals[0], vals[1], vals[2], vals[3])


def remask_layer(layer: ViewLayer, origin, ppm: float) -> None:
    parsed = getattr(layer, "parsed", None)
    if parsed is None:
        return
    from .render import rasterize_layers

    dpi = max(float(ppm) * 25.4, 24.0)
    img, _, _ = rasterize_layers(
        [parsed],
        dpi=dpi,
        pad_mm=0.0,
        bounds=origin_tuple(origin),
        bg=0,
        fg=255,
        **raster_kwargs_for(getattr(layer, "view_kind", "unknown")),
    )
    layer.mask = np.array(img) > 20
    layer._mask_cache = None
    layer._mask_cache_key = None
    layer.count = (
        len(parsed.flashes)
        + len(getattr(parsed, "draws", ()) or ())
        + len(parsed.regions)
    )


def ensure_masks(layers, origin, ppm: float) -> None:
    for layer in layers or []:
        if getattr(layer, "kind", "") != "gerber":
            continue
        if getattr(layer, "parsed", None) is not None and getattr(layer, "mask", None) is None:
            remask_layer(layer, origin, ppm)


def apply_side_visibility(layers, side: str) -> None:
    want = "back" if str(side or "T").upper().startswith("B") else "front"
    for layer in layers or []:
        if getattr(layer, "kind", "") == "coord":
            continue
        s = layer_side(layer)
        if s == "none":
            continue
        if s not in ("both", want):
            layer.visible = False
        else:
            if getattr(layer, "view_kind", "") != "mask":
                layer.visible = True


def delete_flashes_in_boxes(layers, boxes, *, layer_name: str = "") -> dict:
    """Punch D03 flashes (and small pad-like regions) whose centers fall in boxes."""
    boxes = list(boxes or [])
    deleted = 0
    touched: list[str] = []
    want = (layer_name or "").strip()
    for layer in layers or []:
        parsed = getattr(layer, "parsed", None)
        if parsed is None:
            continue
        if want and layer.name != want and Path(layer.name).name != want:
            continue
        keep_f = []
        n_f = len(parsed.flashes)
        n_r = len(parsed.regions)
        for flash in parsed.flashes:
            if any(_in_box(flash.x, flash.y, box) for box in boxes):
                deleted += 1
            else:
                keep_f.append(flash)
        parsed.flashes[:] = keep_f
        keep_r = []
        for region in parsed.regions:
            cx, cy = region.center
            small = region.width <= 8.0 and region.height <= 8.0
            if small and any(_in_box(cx, cy, box) for box in boxes):
                deleted += 1
            else:
                keep_r.append(region)
        parsed.regions[:] = keep_r
        if hasattr(parsed, "_geom_index"):
            parsed._geom_index = None
        if len(keep_f) != n_f or len(keep_r) != n_r:
            touched.append(layer.name)
    return {"deleted": deleted, "layers": touched}


def merge_visible_layers(layers, origin, ppm: float) -> dict:
    """Union visible gerber flashes into a new persistent layer; hide sources."""
    vis = [
        L
        for L in (layers or [])
        if getattr(L, "kind", "") == "gerber"
        and getattr(L, "visible", True)
        and getattr(L, "parsed", None) is not None
    ]
    if len(vis) < 2:
        return {"merged": 0, "name": ""}
    flashes: list[Flash] = []
    draws = []
    regions = []
    apertures: dict = {}
    names = []
    for layer in vis:
        g = layer.parsed
        flashes.extend(list(g.flashes or ()))
        draws.extend(list(getattr(g, "draws", ()) or ()))
        regions.extend(list(g.regions or ()))
        apertures.update(dict(g.apertures or {}))
        names.append(layer.name)
        layer.visible = False
    merged_g = GerberLayer(
        path="merged",
        unit=getattr(vis[0].parsed, "unit", "mm") or "mm",
        decimals=int(getattr(vis[0].parsed, "decimals", 5) or 5),
        apertures=apertures,
        flashes=flashes,
        regions=regions,
        draws=draws,
        layers=["merged"],
        source_names=list(names),
    )
    name = "\u5408\u5e76\u5c42"
    layer = ViewLayer(
        key="merged",
        name=name,
        kind="gerber",
        color=(248, 248, 210),
        visible=True,
        path="merged",
        parsed=merged_g,
        view_kind="copper",
        count=len(flashes) + len(draws) + len(regions),
        selectable=True,
    )
    remask_layer(layer, origin, ppm)
    layers.append(layer)
    return {"merged": len(vis), "name": name, "count": layer.count}


def xor_as_layer(layers, origin, ppm: float) -> dict:
    """Persist XOR of the first two visible gerber masks as a yellow overlay layer."""
    ensure_masks(layers, origin, ppm)
    xor = xor_visible_layers(layers)
    if xor is None:
        return {"xor": 0, "name": ""}
    name = "XOR\u5dee"
    existing = [L for L in layers if L.key == "xor-diff"]
    layer = ViewLayer(
        key="xor-diff",
        name=name,
        kind="gerber",
        color=(255, 220, 64),
        visible=True,
        path="xor",
        mask=xor,
        view_kind="silk",
        count=int(xor.sum()),
        selectable=False,
    )
    if existing:
        idx = layers.index(existing[0])
        layers[idx] = layer
    else:
        insert_at = 1 if layers and getattr(layers[0], "kind", "") == "coord" else 0
        layers.insert(insert_at, layer)
    return {"xor": int(xor.sum()), "name": name}


def set_layer_color(layers, name: str, rgb: tuple[int, int, int]) -> dict:
    want = (name or "").strip()
    n = 0
    if not want:
        for layer in layers or []:
            if getattr(layer, "kind", "") == "gerber" and getattr(layer, "visible", True):
                layer.color = rgb
                return {"n": 1, "rgb": list(rgb), "layer": layer.name}
        return {"n": 0, "rgb": list(rgb), "layer": ""}
    for layer in layers or []:
        hit = layer.name == want or Path(str(layer.name)).name == want
        if getattr(layer, "kind", "") == "coord" and want in (layer.name, "coord", "\u5750\u6807\u5c42"):
            hit = True
        if not hit:
            continue
        layer.color = rgb
        n += 1
    return {"n": n, "rgb": list(rgb), "layer": want}


def set_layer_visible(layers, name: str, visible: bool | None = None) -> dict:
    """Show/hide one GerView layer (None toggles)."""
    want = (name or "").strip()
    n = 0
    last = None
    for layer in layers or []:
        hit = layer.name == want or Path(str(getattr(layer, "name", ""))).name == want
        if getattr(layer, "kind", "") == "coord" and want in (
            layer.name,
            "coord",
            "\u5750\u6807\u5c42",
        ):
            hit = True
        if not hit:
            continue
        if visible is None:
            layer.visible = not bool(getattr(layer, "visible", True))
        else:
            layer.visible = bool(visible)
        n += 1
        last = bool(layer.visible)
    return {"n": n, "layer": want, "visible": last}


def _layer_named(layers, name: str):
    want = (name or "").strip()
    for layer in layers or []:
        hit = layer.name == want or Path(str(getattr(layer, "name", ""))).name == want
        if getattr(layer, "kind", "") == "coord" and want in (
            layer.name,
            "coord",
            "\u5750\u6807\u5c42",
        ):
            hit = True
        if hit:
            return layer
    if not want:
        for layer in layers or []:
            if getattr(layer, "kind", "") == "gerber" and getattr(layer, "visible", True):
                return layer
    return None


def _map_parsed_xy(parsed, fn, *, swap_wh=False) -> int:
    n = 0
    if parsed is None:
        return 0
    for flash in getattr(parsed, "flashes", []) or []:
        ox, oy = float(flash.x), float(flash.y)
        nx, ny = fn(ox, oy)
        outline = getattr(flash, "outline", ()) or ()
        if outline:
            pts = []
            for dx, dy in outline:
                wx, wy = fn(ox + float(dx), oy + float(dy))
                pts.append((wx - nx, wy - ny))
            flash.outline = tuple(pts)
        flash.x, flash.y = nx, ny
        if swap_wh:
            flash.width, flash.height = float(flash.height), float(flash.width)
        n += 1
    for draw in getattr(parsed, "draws", []) or []:
        draw.x0, draw.y0 = fn(float(draw.x0), float(draw.y0))
        draw.x1, draw.y1 = fn(float(draw.x1), float(draw.y1))
        n += 1
    for region in getattr(parsed, "regions", []) or []:
        region.points = [fn(float(x), float(y)) for x, y in (region.points or [])]
        n += 1
    return n


def _visible_gerber_layers(layers):
    for layer in layers or []:
        if getattr(layer, "kind", "") == "coord":
            continue
        if str(getattr(layer, "view_kind", "") or "") == "coord":
            continue
        if not getattr(layer, "visible", True):
            continue
        if getattr(layer, "parsed", None) is None:
            continue
        yield layer


def shift_named_layer(layers, name: str, dx: float, dy: float, origin, ppm: float) -> dict:
    """Move one Gerber layer in mm and remask (GerView layer offset)."""
    layer = _layer_named(layers, name)
    if layer is None:
        return {"n": 0, "layer": name or "", "dx": dx, "dy": dy}
    n = _map_parsed_xy(getattr(layer, "parsed", None), lambda x, y: (x + dx, y + dy))
    remask_layer(layer, origin, ppm)
    return {"n": n, "layer": layer.name, "dx": dx, "dy": dy}


def flip_named_layer(layers, name: str, origin, ppm: float, *, axis: str = "x") -> dict:
    """Mirror one layer about the board mid-line and remask."""
    layer = _layer_named(layers, name)
    if layer is None:
        return {"n": 0, "layer": name or "", "axis": axis}
    xmin, ymin, xmax, ymax = origin_tuple(origin)
    mx = (xmin + xmax) * 0.5
    my = (ymin + ymax) * 0.5
    if str(axis).lower().startswith("y"):
        fn = lambda x, y: (x, 2 * my - y)
        flag = "y"
    else:
        fn = lambda x, y: (2 * mx - x, y)
        flag = "x"
    n = _map_parsed_xy(getattr(layer, "parsed", None), fn)
    remask_layer(layer, origin, ppm)
    return {"n": n, "layer": layer.name, "axis": flag}


def rot180_named_layer(layers, name: str, origin, ppm: float) -> dict:
    """Rotate one layer 180 degrees about the board center and remask."""
    layer = _layer_named(layers, name)
    if layer is None:
        return {"n": 0, "layer": name or ""}
    xmin, ymin, xmax, ymax = origin_tuple(origin)
    mx = (xmin + xmax) * 0.5
    my = (ymin + ymax) * 0.5
    n = _map_parsed_xy(getattr(layer, "parsed", None), lambda x, y: (2 * mx - x, 2 * my - y))
    remask_layer(layer, origin, ppm)
    return {"n": n, "layer": layer.name}


def rot90_visible_layers(layers, origin, ppm: float) -> dict:
    """SMT-MES: rotate all visible Gerber layers +90; coord layer stays put."""
    xmin, ymin, xmax, ymax = origin_tuple(origin)
    mx = (xmin + xmax) * 0.5
    my = (ymin + ymax) * 0.5

    def fn(x, y):
        return (mx - (y - my), my + (x - mx))

    n = 0
    names = []
    for layer in _visible_gerber_layers(layers):
        k = _map_parsed_xy(getattr(layer, "parsed", None), fn, swap_wh=True)
        remask_layer(layer, origin, ppm)
        n += k
        names.append(layer.name)
    return {"n": n, "layers": names, "deg": 90}


def flip_visible_layers(layers, origin, ppm: float, *, axis: str = "x") -> dict:
    """SMT-MES: mirror all visible Gerber layers; coord layer stays put."""
    xmin, ymin, xmax, ymax = origin_tuple(origin)
    mx = (xmin + xmax) * 0.5
    my = (ymin + ymax) * 0.5
    if str(axis).lower().startswith("y"):
        fn = lambda x, y: (x, 2 * my - y)
        flag = "y"
    else:
        fn = lambda x, y: (2 * mx - x, y)
        flag = "x"
    n = 0
    names = []
    for layer in _visible_gerber_layers(layers):
        k = _map_parsed_xy(getattr(layer, "parsed", None), fn)
        remask_layer(layer, origin, ppm)
        n += k
        names.append(layer.name)
    return {"n": n, "layers": names, "axis": flag}


def scale_named_layer(layers, name: str, origin, ppm: float, *, scale: float = 1.0) -> dict:
    """Scale one Gerber layer about the board center and remask."""
    layer = _layer_named(layers, name)
    s = float(scale or 1.0)
    if layer is None:
        return {"n": 0, "layer": name or "", "scale": s}
    xmin, ymin, xmax, ymax = origin_tuple(origin)
    mx = (xmin + xmax) * 0.5
    my = (ymin + ymax) * 0.5

    def fn(x, y):
        return (mx + (x - mx) * s, my + (y - my) * s)

    parsed = getattr(layer, "parsed", None)
    n = _map_parsed_xy(parsed, fn)
    if parsed is not None and abs(abs(s) - 1.0) > 1e-12:
        for flash in getattr(parsed, "flashes", []) or []:
            flash.width = float(flash.width) * abs(s)
            flash.height = float(flash.height) * abs(s)
        for draw in getattr(parsed, "draws", []) or []:
            draw.width = float(draw.width) * abs(s)
    remask_layer(layer, origin, ppm)
    return {"n": n, "layer": layer.name, "scale": s}


def rotate_layers_about(layers, origin, ppm: float, p1, angle_deg: float) -> dict:
    """Rotate every Gerber layer about p1 (mm) and remask (drawing rotate-align)."""
    rad = math.radians(float(angle_deg))
    c, s = math.cos(rad), math.sin(rad)
    ox, oy = float(p1[0]), float(p1[1])

    def fn(x, y):
        dx, dy = x - ox, y - oy
        return (ox + dx * c - dy * s, oy + dx * s + dy * c)

    n = 0
    names = []
    for layer in layers or []:
        if getattr(layer, "kind", "") != "gerber":
            continue
        k = _map_parsed_xy(getattr(layer, "parsed", None), fn)
        if not k:
            continue
        remask_layer(layer, origin, ppm)
        n += k
        names.append(layer.name)
    return {"n": n, "layers": names, "angle": float(angle_deg)}


def parsed_bounds(layers, pad: float = 2.0):
    xs: list[float] = []
    ys: list[float] = []
    for layer in layers or []:
        parsed = getattr(layer, "parsed", None)
        if parsed is None:
            continue
        for flash in getattr(parsed, "flashes", []) or []:
            xs.append(float(flash.x))
            ys.append(float(flash.y))
        for draw in getattr(parsed, "draws", []) or []:
            xs.extend((float(draw.x0), float(draw.x1)))
            ys.extend((float(draw.y0), float(draw.y1)))
        for region in getattr(parsed, "regions", []) or []:
            for x, y in region.points or []:
                xs.append(float(x))
                ys.append(float(y))
    if not xs:
        return None
    return (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)


def remask_all(layers, origin, ppm: float) -> int:
    n = 0
    for layer in layers or []:
        if getattr(layer, "kind", "") != "gerber":
            continue
        remask_layer(layer, origin, ppm)
        n += 1
    return n


def f9_layers(layers, origin, ppm: float, p1, p2) -> tuple[dict, tuple]:
    """F9: rotate p1->p2 onto +X, then shift so p1 is the drawing origin."""
    ang = -math.degrees(math.atan2(float(p2[1]) - float(p1[1]), float(p2[0]) - float(p1[0])))
    info = rotate_layers_about(layers, origin, ppm, p1, ang)
    dx, dy = -float(p1[0]), -float(p1[1])
    n = 0
    for layer in layers or []:
        if getattr(layer, "kind", "") != "gerber":
            continue
        n += _map_parsed_xy(getattr(layer, "parsed", None), lambda x, y: (x + dx, y + dy))
    new_origin = parsed_bounds(layers) or origin_tuple(origin)
    remask_all(layers, new_origin, ppm)
    info["n"] = n
    info["shift"] = [dx, dy]
    info["origin"] = [float(v) for v in new_origin]
    return info, new_origin


def map_layers(layers, origin, ppm: float, src1, src2, dst1, dst2) -> tuple[dict, tuple]:
    """Similarity map of every Gerber layer (GerView two-point)."""
    ang_s = math.atan2(float(src2[1]) - float(src1[1]), float(src2[0]) - float(src1[0]))
    ang_d = math.atan2(float(dst2[1]) - float(dst1[1]), float(dst2[0]) - float(dst1[0]))
    rad = ang_d - ang_s
    c, s = math.cos(rad), math.sin(rad)
    sx, sy = float(src1[0]), float(src1[1])
    dx, dy = float(dst1[0]), float(dst1[1])

    def fn(x, y):
        x, y = x - sx, y - sy
        return (x * c - y * s + dx, x * s + y * c + dy)

    n = 0
    names = []
    for layer in layers or []:
        if getattr(layer, "kind", "") != "gerber":
            continue
        k = _map_parsed_xy(getattr(layer, "parsed", None), fn)
        if not k:
            continue
        n += k
        names.append(layer.name)
    new_origin = parsed_bounds(layers) or origin_tuple(origin)
    remask_all(layers, new_origin, ppm)
    return {"n": n, "layers": names, "origin": [float(v) for v in new_origin]}, new_origin


def independent_cluster(layers, side: str) -> list[Placement]:
    """Per-face pad clustering (GerView \u72ec\u7acb\u8bc6\u522b) using the paste/copper pipeline."""
    from .match import match_hits_to_components
    from .pads import components_from_layers

    want = "back" if str(side or "T").upper().startswith("B") else "front"
    coord = []
    for layer in layers or []:
        parsed = getattr(layer, "parsed", None)
        if parsed is None:
            continue
        if getattr(layer, "kind", "") != "gerber":
            continue
        s = layer_side(layer)
        if s not in (want, "both"):
            continue
        if getattr(layer, "view_kind", "") not in ("paste", "copper"):
            continue
        coord.append(parsed)
    if not coord:
        return []
    comps = components_from_layers(coord, source="paste")
    rows = match_hits_to_components(comps, [])
    tag = "T" if want == "front" else "B"
    for p in rows:
        extra = dict(p.extra or {})
        extra["independent"] = "1"
        extra["side"] = want
        p.extra = extra
        if p.refdes and not p.refdes.upper().startswith(("T", "B")):
            p.refdes = tag + p.refdes
        p.match = p.match or "\u72ec\u7acb\u8bc6\u522b"
    return rows


def keep_named_merge(named: list[Placement], clustered: list[Placement], *, tol: float = 0.45) -> list[Placement]:
    """Keep OCR names; fill holes from independent pad clusters."""
    if not named:
        return list(clustered)
    used = [False] * len(named)
    out = list(named)
    for c in clustered:
        hit = None
        for i, p in enumerate(named):
            if used[i]:
                continue
            if abs(float(p.x) - float(c.x)) <= tol and abs(float(p.y) - float(c.y)) <= tol:
                hit = i
                break
        if hit is not None:
            used[hit] = True
            extra = dict(out[hit].extra or {})
            extra.update(c.extra or {})
            out[hit].extra = extra
            continue
        out.append(c)
    return out


def default_comp_height(p: Placement) -> float:
    extra = dict(p.extra or {})
    raw = extra.get("comp_height") or extra.get("height_mm") or extra.get("\u5143\u4ef6\u9ad8\u5ea6")
    if raw not in (None, ""):
        try:
            return float(raw)
        except (TypeError, ValueError):
            pass
    n = int(p.pad_count or len(p.pads or ()) or 0)
    if looks_like_led_package(pad_count=max(n, 2), width=p.width, height=p.height):
        return 0.80
    if is_chip_refdes(p.refdes) or n <= 2:
        return 0.45
    if n == 3:
        return 1.10
    if n <= 8:
        return 1.00
    return 1.50


def apply_export_profile(placements: list[Placement]) -> dict:
    """GerViewConfig on export: polarity Left, \u5916\u5f62\u57fa\u51c6, package->material, body height."""
    n_mat = 0
    n_h = 0
    for p in placements:
        extra = dict(p.extra or {})
        extra["board_fix"] = extra.get("board_fix") or YAMAHA_BOARD_FIX
        extra["polarity"] = extra.get("polarity") or POLARITY_DEFAULT
        ox, oy = polarity_offset(p.width, p.height, extra["polarity"])
        extra["polarity_x"] = round(ox, 4)
        extra["polarity_y"] = round(oy, 4)
        if PACKAGE_NAME_TO_MATERIAL:
            pkg = p.part or extra.get("package") or ""
            if pkg and not p.material:
                p.material = material_from_package(pkg, p.material)
                n_mat += 1
        h = default_comp_height(p)
        extra["comp_height"] = extra.get("comp_height") or h
        p.extra = extra
        n_h += 1
    return {"count": len(placements), "material": n_mat, "height": n_h, "board_fix": YAMAHA_BOARD_FIX, "polarity": POLARITY_DEFAULT}


def apply_layer_roles(layers, specs) -> int:
    """IPC-2581 / ODB matrix layer function -> ViewLayer.view_kind."""
    n = 0
    by = {}
    for spec in specs or []:
        name = str(spec.get("name") or "").strip().lower()
        if name:
            by[name] = spec
    kind_map = {
        "paste": "paste",
        "silk": "silk",
        "pads": "copper",
        "copper": "copper",
        "outline": "outline",
        "mask": "mask",
        "soldermask": "mask",
        "legend": "silk",
        "signal": "copper",
        "profile": "outline",
    }
    for la in layers or []:
        key = Path(str(getattr(la, "name", "") or "")).name.lower()
        parent = Path(str(getattr(la, "path", "") or getattr(la, "name", "") or "")).parent.name.lower()
        spec = by.get(key) or by.get(parent)
        if spec is None:
            for name, cand in by.items():
                if name and (name in key or name in parent):
                    spec = cand
                    break
        if spec is None:
            continue
        role = str(spec.get("role") or spec.get("view_kind") or "").strip().lower()
        fn = str(spec.get("function") or spec.get("type") or "").lower()
        if not role:
            blob = fn + " " + str(spec.get("name") or "").lower()
            for token, kind in kind_map.items():
                if token in blob:
                    role = kind
                    break
        kind = kind_map.get(role, role if role in {"paste", "silk", "copper", "outline", "mask"} else "")
        if kind:
            la.view_kind = kind
            n += 1
        side = str(spec.get("side") or "")
        if side:
            extra = dict(getattr(la, "extra", None) or {})
            extra["side"] = side
            la.extra = extra
    return n


def check_coords(placements: list[Placement], table_path: str | Path, *, tol: float = 0.05) -> dict:
    rows = parse_table(table_path)
    report = reconcile_placements(placements, rows, tol=tol)
    report["ok"] = bool(report.get("ok"))
    return report


def rewrite_preview(layers, origin, ppm: float, png: str | Path, *, placements=None, layer_name: str = "") -> dict:
    from .winforms_preview import save_preview_outputs

    ensure_masks(layers, origin, ppm)
    return save_preview_outputs(
        png,
        layers,
        origin,
        ppm,
        placements=placements,
        layer_name=layer_name,
    )


def import_pdf_overlay(layers, path: str | Path, origin, ppm: float) -> dict:
    ensure_masks(layers, origin, ppm)
    layer = add_image_layer(layers, path)
    from .view_layers import pdf_info

    info = pdf_info(path)
    return {"name": layer.name, "pages": info.get("pages"), "title": info.get("title")}

def append_parsed_layer(layers, origin, ppm, parsed, *, key="idf-outline", name="IDF", view_kind="outline", color=(186, 176, 230)):
    """Add a parsed GerberLayer as a preview overlay (IDF outline / CAM import)."""
    layer = ViewLayer(
        key=key,
        name=name,
        kind="gerber",
        color=color,
        visible=True,
        path=str(getattr(parsed, "path", key) or key),
        parsed=parsed,
        view_kind=view_kind,
        count=0,
        selectable=True,
    )
    remask_layer(layer, origin, ppm)
    keep = [L for L in layers if getattr(L, "key", "") != key]
    layers[:] = keep
    layers.append(layer)
    return {
        "name": name,
        "count": layer.count,
        "draws": len(getattr(parsed, "draws", ()) or ()),
        "flashes": len(getattr(parsed, "flashes", ()) or ()),
    }
