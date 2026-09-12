"""GerView job pipelines: panel, F9, array, balls, BOM, station list.

Implementation follows 羽华 GerView / SMT 生产管理系统 when a pipeline exists
(GerViewConfig, BomArrange, MaterialList, Yamaha CAD/BOM/FDX). Remaining
steps use IPC-7351 pad geometry, JEDEC BGA names, and Yamaha YSUP line paths.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import replace
from pathlib import Path

from .archive import dump_archive, load_archive, relink_archive_files
from .gerview import (
    ARRAY_ANGLE_ERROR_DEG,
    AUTO_BOARD_SIZE_AFTER_ORIGIN,
    KEEP_SIZE_ON_BOM_REMATCH,
    MES_MACHINES,
    MES_SIDES,
    OUTPUT_PANEL_COUNT,
    STATION_COLUMNS,
    STATION_COMPANY,
    STATION_HEADER,
    YAMAHA_RETRY_MODE,
    YAMAHA_BOARD_FIX,
    POLARITY_DEFAULT,
    arrange_bom_name,
    auto_origin,
    board_entry_deg,
    extra_get,
    for_run,
    is_skipped,
    looks_like_led_package,
    next_refdes,
    panel_count,
    parse_bom_fields,
    placement_run_key,
    polarity_offset,
    snap_angle,
)
from .layer_ops import transform_many, transform_placement, xor_masks
from .match import Placement
from .packages import (
    apply_taught_angle,
    bga_from_pads,
    detect_tiles,
    parse_pos_balls,
    similar_indices,
    sot23_from_pads,
    write_pos_balls,
)
from .pad_geom import pads_obb
from .panel import PanelSpec, extend_array, front_back_pair, marks_from_tiles
from .yamaha import apply_bom_to_placements, parse_table, ysup_line_path

PLC_HEADER = "refdes\tx\ty\trot\tw\th\tpads\tscore\tmatch\tocr\tpart\tlib\tmat\tpads_xy\textra"


def _pads_xy(p: Placement) -> str:
    bits = []
    for pad in p.pads or ():
        if len(pad) < 4:
            continue
        bits.append("{0:.4f},{1:.4f},{2:.4f},{3:.4f}".format(*[float(x) for x in pad[:4]]))
    return ";".join(bits)


def _parse_pads_xy(text: str) -> list[tuple[float, float, float, float]]:
    out = []
    for chunk in str(text or "").split(";"):
        bits = [b.strip() for b in chunk.split(",") if b.strip()]
        if len(bits) < 4:
            continue
        try:
            out.append((float(bits[0]), float(bits[1]), float(bits[2]), float(bits[3])))
        except ValueError:
            continue
    return out


def dump_plc(placements: list[Placement], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [PLC_HEADER]
    for p in placements:
        extra = dict(getattr(p, "extra", None) or {})
        extra_s = "|".join("{0}={1}".format(k, str(v).replace("|", "/").replace("\t", " ")) for k, v in extra.items() if v not in (None, ""))
        rows.append(
            "\t".join(
                [
                    str(p.refdes or "").replace("\t", " ").replace("\n", " "),
                    "{0:.4f}".format(float(p.x)),
                    "{0:.4f}".format(float(p.y)),
                    "{0:.2f}".format(float(p.rotation)),
                    "{0:.4f}".format(float(p.width)),
                    "{0:.4f}".format(float(p.height)),
                    str(int(p.pad_count or len(p.pads or ()))),
                    "{0:.3f}".format(float(p.score)),
                    str(p.match or "").replace("\t", " "),
                    str(getattr(p, "ocr_text", "") or "").replace("\t", " "),
                    str(p.part or "").replace("\t", " "),
                    str(p.library or "").replace("\t", " "),
                    str(p.material or "").replace("\t", " "),
                    _pads_xy(p),
                    extra_s.replace("\t", " "),
                ]
            )
        )
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path


def load_plc_ex(path: str | Path) -> list[Placement]:
    from .export import load_plc

    rows = load_plc(path)
    text = Path(path).read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return rows
    header = [h.strip() for h in lines[0].split("\t")]
    by_ref = {(i, rows[i].refdes): rows[i] for i in range(len(rows))}
    body = lines[1:]
    for i, line in enumerate(body):
        if i >= len(rows):
            break
        cols = line.split("\t")

        def g(name: str) -> str:
            try:
                idx = header.index(name)
            except ValueError:
                return ""
            return cols[idx] if idx < len(cols) else ""

        pads = _parse_pads_xy(g("pads_xy"))
        if pads and not rows[i].pads:
            rows[i].pads = pads
            rows[i].pad_count = rows[i].pad_count or len(pads)
        raw = g("extra")
        if raw:
            try:
                extra = json.loads(raw)
            except json.JSONDecodeError:
                extra = {}
                for part in raw.split("|"):
                    if "=" in part:
                        k, v = part.split("=", 1)
                        extra[k.strip()] = v.strip()
            if isinstance(extra, dict):
                cur = dict(rows[i].extra or {})
                cur.update(extra)
                rows[i].extra = cur
        _ = by_ref
    return rows


def measure_segment(p1: tuple[float, float], p2: tuple[float, float]) -> dict:
    dx = float(p2[0]) - float(p1[0])
    dy = float(p2[1]) - float(p1[1])
    dist = math.hypot(dx, dy)
    ang = math.degrees(math.atan2(dy, dx)) % 360.0
    return {
        "dx": round(dx, 4),
        "dy": round(dy, 4),
        "dist": round(dist, 4),
        "angle": round(ang, 3),
        "text": "dx={0:.3f} dy={1:.3f} L={2:.3f}mm R={3:.2f}".format(dx, dy, dist, ang),
    }


def f9_align(placements: list[Placement], p1: tuple[float, float], p2: tuple[float, float]) -> list[Placement]:
    """F9 two-point align: p1 becomes origin, p1->p2 becomes +X (GerView F9)."""
    x1, y1 = float(p1[0]), float(p1[1])
    x2, y2 = float(p2[0]), float(p2[1])
    ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
    shifted = []
    for p in placements:
        pads = [(px - x1, py - y1, w, h) for px, py, w, h in (p.pads or ())]
        shifted.append(replace(p, x=p.x - x1, y=p.y - y1, pads=pads))
    return transform_many(shifted, angle=-ang, origin=(0.0, 0.0))


def rotate_align(placements: list[Placement], p1: tuple[float, float], p2: tuple[float, float]) -> list[Placement]:
    """Rotate about p1 so p1->p2 becomes +X, without moving the origin (图纸旋转对齐)."""
    x1, y1 = float(p1[0]), float(p1[1])
    x2, y2 = float(p2[0]), float(p2[1])
    ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
    return transform_many(placements, angle=-ang, origin=(x1, y1))


def two_point_map(
    placements: list[Placement],
    src1: tuple[float, float],
    src2: tuple[float, float],
    dst1: tuple[float, float],
    dst2: tuple[float, float],
) -> list[Placement]:
    """Similarity: src1->dst1 translation, src2-src1 onto dst2-dst1 rotation."""
    ang_s = math.atan2(src2[1] - src1[1], src2[0] - src1[0])
    ang_d = math.atan2(dst2[1] - dst1[1], dst2[0] - dst1[0])
    deg = math.degrees(ang_d - ang_s)
    moved = []
    sx, sy = float(src1[0]), float(src1[1])
    dx, dy = float(dst1[0]), float(dst1[1])
    for p in placements:
        pads = [(px - sx, py - sy, w, h) for px, py, w, h in (p.pads or ())]
        q = replace(p, x=p.x - sx, y=p.y - sy, pads=pads)
        q = transform_placement(q, angle=deg, origin=(0.0, 0.0))
        q = replace(
            q,
            x=q.x + dx,
            y=q.y + dy,
            pads=[(px + dx, py + dy, w, h) for px, py, w, h in (q.pads or ())],
        )
        moved.append(q)
    return moved


def apply_board_entry(placements: list[Placement], deg, origin=(0.0, 0.0)) -> list[Placement]:
    d = board_entry_deg(deg)
    if abs(d) < 1e-9:
        return list(placements)
    return transform_many(placements, angle=d, origin=origin)


def infer_panel_spec(placements: list[Placement], *, count_x: int = 0, count_y: int = 0) -> PanelSpec:
    xs = sorted({round(float(p.x), 3) for p in placements})
    ys = sorted({round(float(p.y), 3) for p in placements})
    gx = [xs[i + 1] - xs[i] for i in range(len(xs) - 1) if xs[i + 1] - xs[i] > 2.0]
    gy = [ys[i + 1] - ys[i] for i in range(len(ys) - 1) if ys[i + 1] - ys[i] > 2.0]
    pitch_x = gx[len(gx) // 2] if gx else 0.0
    pitch_y = gy[len(gy) // 2] if gy else 0.0
    nx = count_x or (len(xs) if pitch_x else 1)
    ny = count_y or (len(ys) if pitch_y else 1)
    if pitch_y == 0 and gy:
        pitch_y = gy[0]
    return PanelSpec(pitch_x=pitch_x, pitch_y=pitch_y, count_x=max(1, nx), count_y=max(1, ny))


def infer_pitch_from_selected(placements: list[Placement], selected=None) -> dict:
    """GerView method1: pitch from two corresponding parts on adjacent boards."""
    idxs = [int(i) for i in (selected or [])]
    pts = [placements[i] for i in idxs if 0 <= i < len(placements)]
    if len(pts) < 2:
        spec = infer_panel_spec(placements)
        return {
            "dx": float(spec.pitch_x),
            "dy": float(spec.pitch_y),
            "nx": int(spec.count_x),
            "ny": int(spec.count_y),
        }
    dx = float(pts[1].x) - float(pts[0].x)
    dy = float(pts[1].y) - float(pts[0].y)
    adx, ady = abs(dx), abs(dy)
    nx, ny = 2, 1
    if adx < 0.05 and ady < 0.05:
        nx, ny = 1, 1
    elif ady >= adx * 0.2 and adx >= ady * 0.2:
        nx, ny = 2, 2
    elif ady > adx:
        nx, ny = 1, 2
        if adx < ady * 0.2:
            dx = 0.0
    elif ady < adx * 0.2:
        dy = 0.0
    return {"dx": dx, "dy": dy, "nx": nx, "ny": ny}


def array_method1(placements: list[Placement], spec: PanelSpec | None = None) -> list[Placement]:
    """方法1 确认扩展: GerView extend by pitch/count (panel.array)."""
    spec = spec or infer_panel_spec(placements)
    if spec.count_x * spec.count_y <= 1 and spec.pitch_x == 0 and spec.pitch_y == 0:
        return list(placements)
    # unique cell: drop already-suffixed copies then expand
    cell = [p for p in placements if "_" not in (p.refdes or "")]
    if not cell:
        cell = list(placements)
    return extend_array(cell, spec)


def block_copy(
    placements: list[Placement],
    selected: list[int] | None,
    *,
    dx: float,
    dy: float,
    nx: int = 1,
    ny: int = 1,
) -> list[Placement]:
    """方法2 块复制: copy the selected block by pitch (GerView block copy)."""
    idxs = list(selected) if selected is not None else list(range(len(placements)))
    block = [placements[i] for i in idxs if 0 <= i < len(placements)]
    if not block:
        return list(placements)
    spec = PanelSpec(pitch_x=float(dx), pitch_y=float(dy), count_x=max(1, int(nx)), count_y=max(1, int(ny)))
    copies = extend_array(block, spec)
    # first cell is the original block; keep others as new
    skip = len(block)
    return list(placements) + copies[skip:]


def apply_front_back(placements: list[Placement], pitch_x: float | None = None) -> tuple[list[Placement], list[Placement]]:
    if pitch_x is None:
        xs = [float(p.x) for p in placements] or [0.0]
        pitch_x = (max(xs) - min(xs)) + 10.0
    return front_back_pair(placements, float(pitch_x))


def fill_from_tiles(placements: list[Placement]) -> dict:
    tiles = detect_tiles([(float(p.x), float(p.y)) for p in placements])
    marks = marks_from_tiles(tiles) if tiles else []
    if marks:
        for p in placements:
            extra = dict(p.extra or {})
            extra["tile_marks"] = marks
            p.extra = extra
            break
    rows = []
    for i, t in enumerate(tiles):
        rows.append(
            {
                "index": int(getattr(t, "index", i)),
                "x": float(t.x),
                "y": float(t.y),
                "count": int(t.count),
                "pitch_x": float(t.pitch_x),
                "pitch_y": float(t.pitch_y),
                "mark": marks[i]["name"] if i < len(marks) else "",
            }
        )
    return {"tiles": tiles, "marks": marks, "count": len(tiles), "rows": rows}


def geom_match(placements: list[Placement], seed: int) -> list[int]:
    hits = similar_indices(placements, seed)
    if not hits:
        hits = [seed] if 0 <= seed < len(placements) else []
    src = placements[seed] if 0 <= seed < len(placements) else None
    hitset = set(hits)
    for i in hits:
        if src is None or i == seed:
            continue
        apply_taught_angle(src, placements[i])
        if src.library and not placements[i].library:
            placements[i].library = src.library
        if src.part and not placements[i].part:
            placements[i].part = src.part
        if src.material and not placements[i].material:
            placements[i].material = src.material
    for i, p in enumerate(placements):
        extra = dict(p.extra or {})
        if i in hitset:
            extra["sel"] = "1"
            extra["geom"] = "1"
        else:
            extra.pop("sel", None)
            extra.pop("geom", None)
        p.extra = extra
    return hits


def insert_at(placements: list[Placement], x: float, y: float, seed=None) -> Placement:
    """F4 insert at crosshair: auto refdes, copy body/lib from the selected seed."""
    src = seed
    name = next_refdes(placements, getattr(src, "refdes", "") if src is not None else "")
    extra = dict(getattr(src, "extra", None) or {}) if src is not None else {}
    extra["sel"] = "1"
    new = Placement(
        refdes=name,
        x=float(x),
        y=float(y),
        rotation=float(getattr(src, "rotation", 0) or 0) if src is not None else 0.0,
        pad_count=int(getattr(src, "pad_count", 0) or 0) if src is not None else 0,
        width=float(getattr(src, "width", 1.0) or 1.0) if src is not None else 1.0,
        height=float(getattr(src, "height", 0.5) or 0.5) if src is not None else 0.5,
        score=1.0,
        match="insert",
        part=str(getattr(src, "part", "") or "") if src is not None else "",
        library=str(getattr(src, "library", "") or "") if src is not None else "",
        material=str(getattr(src, "material", "") or "") if src is not None else "",
        extra=extra,
        pads=list(getattr(src, "pads", None) or ()) if src is not None else [],
    )
    for p in placements:
        cur = dict(p.extra or {})
        if cur.get("sel"):
            cur.pop("sel", None)
            p.extra = extra_clean(cur)
    placements.append(new)
    return new


def extra_clean(extra: dict) -> dict:
    return {k: v for k, v in extra.items() if v not in (None, "")}


def placements_from_table(rows) -> list[Placement]:
    out: list[Placement] = []
    for r in rows or []:
        extra = dict(getattr(r, "extra", None) or {})
        lib = str(extra.get("library") or extra.get("库号") or "")
        mat = str(extra.get("material") or extra.get("物料编码") or extra.get("料号") or "")
        out.append(
            Placement(
                refdes=str(getattr(r, "refdes", "") or ""),
                x=float(getattr(r, "x", 0) or 0),
                y=float(getattr(r, "y", 0) or 0),
                rotation=float(getattr(r, "rotation", 0) or 0),
                pad_count=0,
                width=0.0,
                height=0.0,
                score=1.0,
                match="CAD",
                part=str(getattr(r, "part", "") or ""),
                library=lib,
                material=mat,
                extra=extra,
            )
        )
    return out


def table_from_placements(placements: list[Placement]):
    from .yamaha import TableRow

    return [
        TableRow(
            refdes=p.refdes or "",
            x=float(p.x),
            y=float(p.y),
            rotation=float(p.rotation),
            part=p.part or "",
            extra=dict(p.extra or {}),
        )
        for p in placements
    ]


def merge_cad_bom_files(
    placements: list[Placement],
    *,
    cad: str | Path = "",
    bom: str | Path = "",
    dest: str | Path | None = None,
    stem: str = "out",
) -> tuple[list[Placement], dict]:
    """GerView 合并CAD与BOM: CAD coords + BOM part/lib/mat, Yamaha CAD/BOM sidecars."""
    from .yamaha import parse_table, write_merged_csv, write_yamaha_bom, write_yamaha_cad

    rows = list(placements)
    cad_path = str(cad or "").strip()
    bom_path = str(bom or "").strip()
    if cad_path:
        cad_rows = parse_table(cad_path)
        if not rows:
            rows = placements_from_table(cad_rows)
        else:
            by = {(r.refdes or "").upper(): r for r in cad_rows if r.refdes}
            for p in rows:
                hit = by.get((p.refdes or "").upper())
                if hit is None:
                    continue
                p.x = float(hit.x)
                p.y = float(hit.y)
                p.rotation = float(hit.rotation)
                if hit.part and not p.part:
                    p.part = hit.part
    report: dict = {"matched": 0, "cad_only": [], "bom_only": [], "arranged": 0}
    if bom_path:
        report = apply_bom(rows, bom_path)
    table = table_from_placements(rows)
    folder = None
    if dest:
        dest_p = Path(dest)
        folder = dest_p if dest_p.suffix == "" else dest_p.parent
    elif cad_path:
        folder = Path(cad_path).parent
    if folder is not None:
        folder.mkdir(parents=True, exist_ok=True)
        name = stem or "out"
        report["merged"] = str(write_merged_csv(table, folder / "{0}_merged.csv".format(name)))
        report["yamaha_cad"] = str(write_yamaha_cad(table, folder / "{0}_yamahaCAD.csv".format(name)))
        report["yamaha_bom"] = str(write_yamaha_bom(table, folder / "{0}_yamahaBOM.csv".format(name)))
    report["count"] = len(rows)
    return rows, report


def reverse_pad(placements: list[Placement], indices=None) -> int:
    """焊盘反识别: 3-pad SOT pose -> center/angle (packages.sot23_from_pads)."""
    n = 0
    want = set(indices) if indices is not None else set(range(len(placements)))
    for i, p in enumerate(placements):
        if i not in want:
            continue
        pose = sot23_from_pads(list(p.pads or ()))
        if pose is None:
            continue
        p.x = pose.x
        p.y = pose.y
        p.rotation = snap_angle(pose.rotation)
        p.part = p.part or pose.kind
        extra = dict(p.extra or {})
        extra["sot"] = pose.kind
        extra["pitch"] = pose.pitch
        p.extra = extra
        p.match = "\u710a\u76d8\u53cd\u8bc6\u522b"
        n += 1
    return n


def align_to_pads(placements: list[Placement], indices=None) -> int:
    """元件中心对齐焊盘: OBB of pads (IPC body center)."""
    n = 0
    want = set(indices) if indices is not None else set(range(len(placements)))
    for i, p in enumerate(placements):
        if i not in want or not p.pads:
            continue
        cx, cy, w, h, rot = pads_obb(p.pads)
        p.x, p.y = cx, cy
        p.width, p.height = w, h
        p.rotation = rot
        n += 1
    return n


def align_cad_to_pads(placements: list[Placement], pads, indices=None) -> int:
    """SMT-MES align_comp_to_pads: shift the whole CAD overlay onto pad AABB center."""
    if not placements or not pads:
        return 0
    cx, cy, _w, _h, _rot = pads_obb(pads)
    target = None
    if indices:
        for i in indices:
            if 0 <= i < len(placements):
                target = placements[i]
                break
    if target is None:
        target = placements[0]
    dx = cx - float(target.x)
    dy = cy - float(target.y)
    if abs(dx) < 1e-12 and abs(dy) < 1e-12:
        return 0
    for p in placements:
        p.x = float(p.x) + dx
        p.y = float(p.y) + dy
        if p.pads:
            p.pads = [(px + dx, py + dy, w, h) for px, py, w, h in p.pads]
    return len(placements)


def cad_world_pos(x, y, *, scale=1, mx=1, my=1, rot=0, offx=0, offy=0):
    """SMT-MES overlay: scale, then mx/my, then rotate about 0, then offx/offy."""
    wx = float(x) * float(scale if scale not in (None, "") else 1)
    wy = float(y) * float(scale if scale not in (None, "") else 1)
    wx *= float(mx if mx not in (None, "") else 1)
    wy *= float(my if my not in (None, "") else 1)
    ang = math.radians(float(rot or 0))
    if abs(ang) > 1e-15:
        c, s = math.cos(ang), math.sin(ang)
        wx, wy = wx * c - wy * s, wx * s + wy * c
    return wx + float(offx or 0), wy + float(offy or 0)


def cad_display_pos(x, y, *, origin=(0.0, 0.0), **kw):
    """Table X/Y = world - CAD origin (canvas stays put)."""
    wx, wy = cad_world_pos(x, y, **kw)
    ox, oy = (origin or (0.0, 0.0))[0], (origin or (0.0, 0.0))[1]
    return wx - float(ox), wy - float(oy)


def apply_cad_xform(placements: list[Placement], *, deg=0, mx=1, my=1, origin=(0.0, 0.0), scale=1) -> int:
    """Bake SMT-MES CAD overlay: unit scale, then mx/my, then rotate about origin."""
    try:
        angle = float(deg or 0)
    except (TypeError, ValueError):
        angle = 0.0
    try:
        mx_v = float(1 if mx is None or mx == "" else mx)
    except (TypeError, ValueError):
        mx_v = 1.0
    try:
        my_v = float(my if my not in (None, "") else 1)
    except (TypeError, ValueError):
        my_v = 1.0
    try:
        sc = float(1 if scale in (None, "") else scale)
    except (TypeError, ValueError):
        sc = 1.0
    if abs(sc) < 1e-15:
        sc = 1.0
    mx_on = mx_v < 0
    my_on = my_v < 0
    if not placements:
        return 0
    if not mx_on and not my_on and abs(angle) < 1e-12 and abs(sc - 1.0) < 1e-12:
        return 0
    swap_wh = abs((abs(angle) % 180.0) - 90.0) < 0.5
    ox, oy = origin if origin is not None else (0.0, 0.0)
    for i, p in enumerate(placements):
        q = p
        if abs(sc - 1.0) > 1e-12:
            pads = [
                (float(px) * sc, float(py) * sc, float(w) * abs(sc), float(h) * abs(sc))
                for px, py, w, h in (p.pads or ())
            ]
            q = replace(
                p,
                x=float(p.x) * sc,
                y=float(p.y) * sc,
                width=float(p.width) * abs(sc),
                height=float(p.height) * abs(sc),
                pads=pads,
            )
        if mx_on or my_on or abs(angle) >= 1e-12:
            q = transform_placement(
                q, mirror_x=mx_on, mirror_y=my_on, angle=angle, origin=(float(ox), float(oy))
            )
            if swap_wh:
                q = replace(q, width=q.height, height=q.width)
        placements[i] = q
    return len(placements)


def teach_any_angle(placements: list[Placement], indices=None) -> int:
    """任意角度示教: principal pad axis, snap by GerView 0.02 deg."""
    n = 0
    want = set(indices) if indices is not None else set(range(len(placements)))
    for i, p in enumerate(placements):
        if i not in want:
            continue
        pads = list(p.pads or ())
        if len(pads) < 2:
            continue
        cx = sum(a[0] for a in pads) / len(pads)
        cy = sum(p_[1] for p_ in pads) / len(pads)
        fx, fy = max(pads, key=lambda a: (a[0] - cx) ** 2 + (a[1] - cy) ** 2)[:2]
        ang = math.degrees(math.atan2(fy - cy, fx - cx))
        p.rotation = snap_angle(ang, ARRAY_ANGLE_ERROR_DEG if abs(ang) < 1 else 0.02)
        extra = dict(p.extra or {})
        extra["taught"] = "any"
        extra["pick_angle"] = "{0:.3f}".format(float(p.rotation or 0))
        extra["place_angle"] = "{0:.3f}".format(float(p.rotation or 0))
        p.extra = extra
        n += 1
    return n


def select_same_extra(items, seed: int, *keys: str) -> set[int]:
    if not (0 <= seed < len(items)):
        return set()
    val = extra_get(items[seed], *keys).upper()
    if not val:
        return {seed}
    return {i for i, it in enumerate(items) if extra_get(it, *keys).upper() == val}


def select_same_size(items, seed: int) -> set[int]:
    if not (0 <= seed < len(items)):
        return set()
    w = round(float(items[seed].width), 2)
    h = round(float(items[seed].height), 2)
    return {
        i
        for i, it in enumerate(items)
        if {round(float(it.width), 2), round(float(it.height), 2)} == {w, h}
    }


def hide_array_mask(placements: list[Placement]) -> list[bool]:
    """True = visible. Array copies with _ij suffix hide when 隐藏阵列."""
    vis = []
    for p in placements:
        name = str(p.refdes or "")
        vis.append("_" not in name[-3:] if len(name) > 2 else True)
        if name.rsplit("_", 1)[-1].isdigit() and "_" in name:
            vis[-1] = False
    return vis


def stamp_line(placements: list[Placement], line: str) -> None:
    path = ysup_line_path(line)
    for p in placements:
        extra = dict(p.extra or {})
        extra["line"] = line
        extra["line_path"] = path
        p.extra = extra


def import_balls(path: str | Path, *, prefix: str = "BALL") -> list[Placement]:
    pads = parse_pos_balls(path)
    grid = bga_from_pads(pads) if pads else None
    if grid is None:
        from .board_ops import placements_from_pad_groups

        return placements_from_pad_groups([list(range(len(pads)))], pads, prefix=prefix) if pads else []
    p = Placement(
        refdes=prefix + "1",
        x=grid.x,
        y=grid.y,
        rotation=0,
        pad_count=len(grid.balls),
        width=max(grid.pitch_x * max(grid.cols - 1, 0), 0.5),
        height=max(grid.pitch_y * max(grid.rows - 1, 0), 0.5),
        score=0.7,
        match="BGA",
        pads=[(x, y, 0.45, 0.45) for x, y in grid.balls],
        extra={"bga_kind": "BGA", "rows": grid.rows, "cols": grid.cols, "missing": list(grid.missing)},
    )
    return [p]


def export_balls(placements: list[Placement], path: str | Path) -> Path:
    pads = []
    for p in placements:
        pads.extend(list(p.pads or ()))
    write_pos_balls(pads, path)
    return Path(path)


def apply_bom(placements: list[Placement], bom_path: str | Path) -> dict:
    rows = parse_table(bom_path)
    kept = {}
    if KEEP_SIZE_ON_BOM_REMATCH:
        kept = {id(p): (p.width, p.height) for p in placements}
    report = apply_bom_to_placements(placements, rows)
    if KEEP_SIZE_ON_BOM_REMATCH:
        for p in placements:
            wh = kept.get(id(p))
            if wh:
                p.width, p.height = wh
    report["arranged"] = 0
    for p in placements:
        if p.part and "-" in p.part:
            fields = parse_bom_fields(p.part)
            arranged = arrange_bom_name(**{k: fields.get(k, "") for k in ("package", "param", "tol", "volt", "material")})
            if arranged:
                p.part = arranged
                report["arranged"] += 1
    report.pop("map", None)
    return report


def write_station_list(
    placements: list[Placement],
    path: str | Path,
    *,
    program: str = "",
    side: str = "T",
    machine: str = "",
) -> Path:
    """SMT MES 站位表 Excel (MaterialListConfig_Config.xml)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    side_u = (side or "T").upper()
    if side_u not in MES_SIDES:
        side_u = "T"
    groups: dict[tuple[str, str], list[Placement]] = {}
    order = []
    for p in placements:
        if is_skipped(p):
            continue
        feeder = extra_get(p, "feeder", "\u4f9b\u6599\u5668") or "8mm\u5e26\u5f0f"
        mat = p.material or p.part or p.refdes
        key = (feeder, mat)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(p)
    order.sort(key=lambda key: min(placement_run_key(p) for p in groups[key]))
    machine = str(machine or "").strip()
    if machine not in MES_MACHINES:
        machine = MES_MACHINES[0]
    wb = Workbook()
    ws = wb.active
    ws.title = machine[:31]
    ws["A1"] = STATION_COMPANY
    ws["A1"].font = Font(bold=True, size=14)
    ws["C3"] = program or "Gerber"
    ws["E3"] = "ST-001"
    ws["C4"] = ""
    ws["C5"] = machine
    ws["F4"] = ""
    mounted = for_run(placements)
    ws["F5"] = len(mounted)
    if OUTPUT_PANEL_COUNT:
        ws["G5"] = panel_count(placements)
    start = int(STATION_HEADER["start_row"])
    headers = ["\u7ad9\u4f4d", "\u98de\u8fbe", "\u7269\u6599\u7f16\u53f7", "\u7269\u6599\u63cf\u8ff0", "\u4f4d\u7f6e", "\u7528\u91cf", "\u5907\u6ce8"]
    fill = PatternFill("solid", fgColor="1F4E79")
    for i, h in enumerate(headers, 1):
        cell = ws.cell(start, i, h)
        cell.fill = fill
        cell.font = Font(color="FFFFFF", bold=True)
    r = start + 1
    for n, key in enumerate(order, start=1):
        feeder, mat = key
        items = groups[key]
        refs = []
        for p in items:
            name = p.refdes
            if side_u in ("T", "B"):
                name = f"{side_u}{name}" if name and not name.upper().startswith(("T", "B")) else name
            refs.append(name)
        stations = [extra_get(p, "station") for p in items]
        stations = [s for s in stations if s]
        if len(set(stations)) == 1:
            st_val = stations[0]
            try:
                st_val = int(st_val)
            except ValueError:
                pass
        else:
            st_val = n
        ws.cell(r, STATION_COLUMNS["station"], st_val)
        ws.cell(r, STATION_COLUMNS["feeder"], feeder)
        ws.cell(r, STATION_COLUMNS["material"], mat)
        ws.cell(r, STATION_COLUMNS["desc"], items[0].part or mat)
        ws.cell(r, STATION_COLUMNS["refdes"], ",".join(refs))
        ws.cell(r, STATION_COLUMNS["qty"], len(items))
        ws.cell(r, STATION_COLUMNS["note"], "")
        r += 1
    for col in ws.columns:
        letter = col[0].column_letter
        ws.column_dimensions[letter].width = 16
    wb.save(path)
    return path


def write_mes_wip(
    placements: list[Placement],
    path: str | Path,
    *,
    machine: str = "",
    side: str = "T",
    program: str = "",
) -> Path:
    """SMT MES 在制品 Excel (machine / side / station groups)."""
    from datetime import datetime

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    machine = str(machine or "").strip()
    if machine not in MES_MACHINES:
        machine = MES_MACHINES[0]
    side_u = (side or "T").upper()
    if side_u not in MES_SIDES:
        side_u = "T"
    groups: dict[str, list[Placement]] = {}
    order = []
    for p in placements:
        if is_skipped(p):
            continue
        key = extra_get(p, "station", "feeder") or p.material or p.part or p.refdes or "-"
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(p)
    wb = Workbook()
    ws = wb.active
    ws.title = machine[:31]
    ws["A1"] = "\u5728\u5236\u54c1"
    ws["A1"].font = Font(bold=True, size=14)
    ws["C3"] = program or ""
    ws["C5"] = machine
    ws["E3"] = side_u
    ws["F4"] = datetime.now().strftime("%Y-%m-%d")
    ws["F5"] = len(for_run(placements))
    headers = ["\u7ad9\u4f4d", "\u4f9b\u6599\u5668", "\u7528\u91cf", "\u673a\u53f0", "\u9762\u522b", "\u56fe\u6837\u540d"]
    fill = PatternFill("solid", fgColor="1F4E79")
    for i, h in enumerate(headers, 1):
        cell = ws.cell(7, i, h)
        cell.fill = fill
        cell.font = Font(color="FFFFFF", bold=True)
    for n, key in enumerate(order, start=1):
        ws.cell(7 + n, 1, n)
        ws.cell(7 + n, 2, key)
        ws.cell(7 + n, 3, len(groups[key]))
        ws.cell(7 + n, 4, machine)
        ws.cell(7 + n, 5, side_u)
        ws.cell(7 + n, 6, program or "")
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = 16
    wb.save(path)
    return path


def write_mes_job(
    placements,
    path: str | Path,
    *,
    machine: str = "",
    side: str = "T",
    program: str = "",
    job_no: str = "",
    status: str = "",
) -> Path:
    """SMT MES production job sheet (work order + station materials)."""
    from datetime import datetime

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    from .gerview import MES_JOB_STATUS

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    machine = str(machine or "").strip()
    if machine not in MES_MACHINES:
        machine = MES_MACHINES[0]
    side_u = (side or "T").upper()
    if side_u not in MES_SIDES:
        side_u = "T"
    status = str(status or MES_JOB_STATUS).strip() or MES_JOB_STATUS
    job_no = str(job_no or program or "JOB1").strip() or "JOB1"
    groups: dict[str, list[Placement]] = {}
    order = []
    for p in placements:
        if is_skipped(p):
            continue
        key = extra_get(p, "station", "feeder") or p.material or p.part or p.refdes or "-"
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(p)
    wb = Workbook()
    ws = wb.active
    ws.title = (job_no or machine)[:31]
    ws["A1"] = "\u5de5\u5355"
    ws["A1"].font = Font(bold=True, size=14)
    ws["C3"] = program or job_no
    ws["C5"] = machine
    ws["E3"] = side_u
    ws["F3"] = job_no
    ws["F4"] = datetime.now().strftime("%Y-%m-%d")
    ws["F5"] = status
    headers = [
        "\u5de5\u5355\u53f7",
        "\u72b6\u6001",
        "\u673a\u53f0",
        "\u9762\u522b",
        "\u7a0b\u5f0f",
        "\u7ad9\u4f4d",
        "\u4f9b\u6599\u5668",
        "\u7269\u6599",
        "\u4f4d\u53f7",
        "\u7528\u91cf",
    ]
    fill = PatternFill("solid", fgColor="1F4E79")
    for i, h in enumerate(headers, 1):
        cell = ws.cell(7, i, h)
        cell.fill = fill
        cell.font = Font(color="FFFFFF", bold=True)
    for n, key in enumerate(order, start=1):
        refs = ",".join(p.refdes or "" for p in groups[key])
        mat = extra_get(groups[key][0], "material") or groups[key][0].material or groups[key][0].part
        ws.cell(7 + n, 1, job_no)
        ws.cell(7 + n, 2, status)
        ws.cell(7 + n, 3, machine)
        ws.cell(7 + n, 4, side_u)
        ws.cell(7 + n, 5, program or "")
        ws.cell(7 + n, 6, n)
        ws.cell(7 + n, 7, key)
        ws.cell(7 + n, 8, mat)
        ws.cell(7 + n, 9, refs)
        ws.cell(7 + n, 10, len(groups[key]))
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = 16
    wb.save(path)
    return path


def write_feeder_setup(
    placements,
    path: str | Path,
    *,
    machine: str = "",
    side: str = "T",
    program: str = "",
) -> Path:
    """SMT feeder setup sheet (\u4e0a\u6599\u8868): slot / feeder / material / qty / nozzle."""
    from datetime import datetime

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    machine = str(machine or "").strip()
    if machine not in MES_MACHINES:
        machine = MES_MACHINES[0]
    side_u = (side or "T").upper()
    if side_u not in MES_SIDES:
        side_u = "T"
    groups: dict[tuple[str, str], list[Placement]] = {}
    order = []
    for p in placements:
        if is_skipped(p):
            continue
        feeder = extra_get(p, "feeder", "\u4f9b\u6599\u5668") or "8mm\u5e26\u5f0f"
        mat = p.material or p.part or p.refdes or "-"
        key = (feeder, mat)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(p)
    order.sort(key=lambda key: min(placement_run_key(p) for p in groups[key]))
    wb = Workbook()
    ws = wb.active
    ws.title = "\u4e0a\u6599\u8868"[:31]
    ws["A1"] = "\u4e0a\u6599\u8868"
    ws["A1"].font = Font(bold=True, size=14)
    ws["C3"] = program or ""
    ws["C5"] = machine
    ws["E3"] = side_u
    ws["F4"] = datetime.now().strftime("%Y-%m-%d")
    ws["F5"] = len(order)
    headers = [
        "\u7ad9\u4f4d",
        "\u69fd\u4f4d",
        "\u4f9b\u6599\u5668",
        "\u7269\u6599\u7f16\u7801",
        "\u89c4\u683c\u578b\u53f7",
        "\u7528\u91cf",
        "\u5438\u5634",
        "\u9762\u522b",
        "\u673a\u53f0",
        "\u7a0b\u5f0f",
        "\u4f4d\u53f7",
    ]
    fill = PatternFill("solid", fgColor="1F4E79")
    for i, h in enumerate(headers, 1):
        cell = ws.cell(7, i, h)
        cell.fill = fill
        cell.font = Font(color="FFFFFF", bold=True)
    for n, key in enumerate(order, start=1):
        feeder, mat = key
        rows = groups[key]
        nozzle = extra_get(rows[0], "nozzle", "\u5438\u5634")
        refs = ",".join(p.refdes or "" for p in rows)
        def agreed(*keys, fallback):
            vals = [extra_get(p, *keys) for p in rows]
            vals = [v for v in vals if v]
            if len(set(vals)) == 1:
                v = vals[0]
                try:
                    return int(v)
                except ValueError:
                    return v
            return fallback
        ws.cell(7 + n, 1, agreed("station", fallback=n))
        ws.cell(7 + n, 2, agreed("slot", "\u69fd\u4f4d", fallback=n))
        ws.cell(7 + n, 3, feeder)
        ws.cell(7 + n, 4, mat)
        ws.cell(7 + n, 5, rows[0].part or mat)
        ws.cell(7 + n, 6, len(rows))
        ws.cell(7 + n, 7, nozzle)
        ws.cell(7 + n, 8, side_u)
        ws.cell(7 + n, 9, machine)
        ws.cell(7 + n, 10, program or "")
        ws.cell(7 + n, 11, refs)
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = 16
    wb.save(path)
    return path


def check_feeder_setup(placements) -> dict:
    """\u4e0a\u6599\u6838\u5bf9: each station needs feeder + material + qty."""
    issues = []
    seen = {}
    for i, p in enumerate(placements or []):
        feeder = extra_get(p, "feeder", "\u4f9b\u6599\u5668")
        mat = p.material or p.part or ""
        if not feeder:
            issues.append({"i": i, "refdes": p.refdes, "err": "feeder"})
        if not mat:
            issues.append({"i": i, "refdes": p.refdes, "err": "material"})
        key = (feeder or "-", mat or "-")
        seen[key] = seen.get(key, 0) + 1
    return {
        "ok": not issues,
        "stations": len(seen),
        "count": len(placements or []),
        "issues": issues,
    }


def _eia_chip_size(text: str) -> str:
    u = str(text or "").upper().replace("-", "").replace("_", "")
    for token in ("01005", "2512", "2010", "1210", "1206", "0805", "0603", "0402", "0201"):
        if token in u:
            return token
    metric = {"1005": "0402", "1608": "0603", "2012": "0805", "3216": "1206", "3225": "1210"}
    for token, eia in metric.items():
        if token in u:
            return eia
    return ""


def infer_nozzle(p) -> tuple[str, str]:
    """Yamaha CN nozzle + TYPE from IPC-7351 body / EIA name / LED / IC."""
    extra = dict(getattr(p, "extra", None) or {})
    part = " ".join(
        [
            str(getattr(p, "part", "") or ""),
            str(getattr(p, "material", "") or ""),
            str(extra.get("footprint") or extra.get("pkg") or extra.get("package") or ""),
            str(getattr(p, "refdes", "") or ""),
        ]
    )
    n = int(getattr(p, "pad_count", 0) or len(getattr(p, "pads", ()) or ()) or 0)
    w = float(getattr(p, "width", 0) or 0)
    h = float(getattr(p, "height", 0) or 0)
    span = max(w, h)
    kind = str(extra.get("kind") or extra.get("bga_kind") or "").lower()
    u = part.upper()
    if extra.get("bga") or "BGA" in u or "LGA" in u or n >= 16 or kind in {"bga", "lga"}:
        return "CN220", "TYPE-204"
    if (
        looks_like_led_package(pad_count=max(n, 2) if n else 2, width=w, height=h)
        or "LED" in u
        or any(tok in u for tok in ("2835", "3528", "5050", "3014", "5730"))
        or str(getattr(p, "refdes", "") or "").upper().startswith("LED")
    ):
        return "CN140", "TYPE-203"
    if "SOT" in u and n <= 6:
        return "CN140", "TYPE-201"
    if n >= 8 or kind in {"ic", "qfp", "qfn", "sop"} or any(
        tok in u for tok in ("QFP", "QFN", "SOP", "SOIC", "SSOP", "TSSOP", "LQFP", "TQFP", "PLCC")
    ):
        return "CN220", "TYPE-202"
    eia = _eia_chip_size(part)
    eia_map = {
        "01005": ("CN040", "TYPE-201"),
        "0201": ("CN040", "TYPE-201"),
        "0402": ("CN065", "TYPE-201"),
        "0603": ("CN100", "TYPE-201"),
        "0805": ("CN140", "TYPE-201"),
        "1206": ("CN220", "TYPE-201"),
        "1210": ("CN220", "TYPE-201"),
        "2010": ("CN220", "TYPE-201"),
        "2512": ("CN220", "TYPE-201"),
    }
    if eia in eia_map:
        return eia_map[eia]
    if span <= 0.01:
        return "CN100", "TYPE-201"
    if span <= 0.7:
        return "CN040", "TYPE-201"
    if span <= 1.2:
        return "CN065", "TYPE-201"
    if span <= 1.8:
        return "CN100", "TYPE-201"
    if span <= 2.4:
        return "CN140", "TYPE-201"
    return "CN220", "TYPE-201"


def assign_nozzles(placements, *, overwrite: bool = False) -> int:
    """Stamp extra nozzle / nozzle_type. Keep a user value unless overwrite."""
    n = 0
    for p in placements or []:
        extra = dict(getattr(p, "extra", None) or {})
        if not overwrite and (extra.get("nozzle") or extra.get("nozzle_type") or extra.get("TYPE")):
            continue
        nozzle, ntype = infer_nozzle(p)
        extra["nozzle"] = nozzle
        extra["nozzle_type"] = ntype
        p.extra = extra
        n += 1
    return n


def assign_heads(placements, *, overwrite: bool = False) -> int:
    """Yamaha dual-lane head from work table A/B/C/D -> 1..4."""
    n = 0
    for p in placements or []:
        extra = dict(getattr(p, "extra", None) or {})
        if not overwrite and extra.get("head"):
            continue
        raw = str(extra.get("work_table") or extra.get("head") or "")
        letter = ""
        for ch in raw.upper():
            if ch in "ABCD":
                letter = ch
                break
        extra["head"] = {"A": "1", "B": "2", "C": "3", "D": "4"}.get(letter, "1")
        p.extra = extra
        n += 1
    return n


def infer_feeder(p) -> str:
    """GerView feeder magazine from EIA / IPC-7351 body (8/12/16/24/32mm / tray)."""
    from .library import FEEDER_TYPES

    extra = dict(getattr(p, "extra", None) or {})
    part = " ".join(
        [
            str(getattr(p, "part", "") or ""),
            str(getattr(p, "material", "") or ""),
            str(extra.get("footprint") or extra.get("pkg") or extra.get("package") or ""),
            str(getattr(p, "refdes", "") or ""),
        ]
    )
    n = int(getattr(p, "pad_count", 0) or len(getattr(p, "pads", ()) or ()) or 0)
    w = float(getattr(p, "width", 0) or 0)
    h = float(getattr(p, "height", 0) or 0)
    u = part.upper()
    if extra.get("bga") or "BGA" in u or "LGA" in u or n >= 16:
        return FEEDER_TYPES[-1]
    eia = _eia_chip_size(part)
    if eia in {"01005", "0201", "0402", "0603"}:
        return FEEDER_TYPES[0]
    if eia in {"0805", "1206"}:
        return FEEDER_TYPES[1]
    if eia in {"1210", "2010"}:
        return FEEDER_TYPES[2]
    if eia == "2512":
        return FEEDER_TYPES[3]
    span = max(w, h)
    if span <= 2.0:
        return FEEDER_TYPES[0]
    if span <= 3.5:
        return FEEDER_TYPES[1]
    if span <= 5.0:
        return FEEDER_TYPES[2]
    if span <= 8.0:
        return FEEDER_TYPES[3]
    return FEEDER_TYPES[4]


def assign_feeders(placements, *, overwrite: bool = False) -> int:
    n = 0
    for p in placements or []:
        extra = dict(getattr(p, "extra", None) or {})
        if not overwrite and extra_get(p, "feeder"):
            continue
        extra["feeder"] = infer_feeder(p)
        p.extra = extra
        n += 1
    return n


def assign_stations(placements, *, overwrite: bool = False) -> int:
    """Unique (feeder, material) -> extra station 1..n (MaterialList grouping)."""
    seen: dict[tuple[str, str], str] = {}
    used: set[int] = set()
    nxt = 1
    if not overwrite:
        for p in placements or []:
            s = extra_get(p, "station")
            if not s:
                continue
            try:
                used.add(int(s))
            except ValueError:
                pass
    n = 0
    for p in placements or []:
        if is_skipped(p) or is_fiducial(p) or is_badmark(p):
            continue
        extra = dict(getattr(p, "extra", None) or {})
        if extra.get("station") and not overwrite:
            continue
        feeder = extra_get(p, "feeder", "\u4f9b\u6599\u5668") or "8mm\u5e26\u5f0f"
        mat = p.material or p.part or p.refdes or ""
        key = (feeder, mat)
        if key not in seen:
            while nxt in used:
                nxt += 1
            seen[key] = str(nxt)
            used.add(nxt)
            nxt += 1
        extra["station"] = seen[key]
        p.extra = extra
        n += 1
    return n

def assign_slots(placements, *, overwrite: bool = False) -> int:
    """Unique (feeder, material) -> extra slot 1..n (SMT feeder deck)."""
    seen: dict[tuple[str, str], str] = {}
    used: set[int] = set()
    nxt = 1
    if not overwrite:
        for p in placements or []:
            s = extra_get(p, "slot", "\u69fd\u4f4d")
            if not s:
                continue
            try:
                used.add(int(s))
            except ValueError:
                pass
    n = 0
    for p in placements or []:
        if is_skipped(p) or is_fiducial(p) or is_badmark(p):
            continue
        extra = dict(getattr(p, "extra", None) or {})
        if extra.get("slot") and not overwrite:
            continue
        feeder = extra_get(p, "feeder", "\u4f9b\u6599\u5668") or "8mm\u5e26\u5f0f"
        mat = p.material or p.part or p.refdes or ""
        key = (feeder, mat)
        if key not in seen:
            while nxt in used:
                nxt += 1
            seen[key] = str(nxt)
            used.add(nxt)
            nxt += 1
        extra["slot"] = seen[key]
        p.extra = extra
        n += 1
    return n


def write_changeover(
    placements,
    path: str | Path,
    *,
    machine: str = "",
    side: str = "T",
    program: str = "",
) -> Path:
    """SMT changeover sheet: feeder + nozzle + head + body height."""
    from datetime import datetime

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    assign_nozzles(placements)
    assign_heads(placements)
    assign_feeders(placements)
    from .cam_ops import apply_export_profile

    apply_export_profile(placements)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    machine = str(machine or "").strip()
    if machine not in MES_MACHINES:
        machine = MES_MACHINES[0]
    side_u = (side or "T").upper()
    if side_u not in MES_SIDES:
        side_u = "T"
    groups: dict[tuple[str, str, str, str], list] = {}
    order = []
    for p in placements:
        if is_skipped(p):
            continue
        feeder = extra_get(p, "feeder") or infer_feeder(p)
        nozzle = extra_get(p, "nozzle") or infer_nozzle(p)[0]
        head = extra_get(p, "head") or "1"
        mat = p.material or p.part or p.refdes or "-"
        key = (feeder, nozzle, head, mat)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(p)
    wb = Workbook()
    ws = wb.active
    ws.title = "\u6362\u7ebf\u8868"[:31]
    ws["A1"] = "\u6362\u7ebf\u8868"
    ws["A1"].font = Font(bold=True, size=14)
    ws["C3"] = program or ""
    ws["C5"] = machine
    ws["E3"] = side_u
    ws["F4"] = datetime.now().strftime("%Y-%m-%d")
    ws["F5"] = len(order)
    headers = [
        "\u7ad9\u4f4d",
        "\u4f9b\u6599\u5668",
        "\u5438\u5634",
        "\u8d34\u88c5\u5934",
        "\u7269\u6599\u7f16\u7801",
        "\u89c4\u683c\u578b\u53f7",
        "\u7528\u91cf",
        "\u5143\u4ef6\u9ad8\u5ea6",
        "\u4f4d\u53f7",
        "\u9762\u522b",
        "\u673a\u53f0",
        "\u7a0b\u5f0f",
    ]
    fill = PatternFill("solid", fgColor="1F4E79")
    for i, h in enumerate(headers, 1):
        cell = ws.cell(7, i, h)
        cell.fill = fill
        cell.font = Font(color="FFFFFF", bold=True)
    for n, key in enumerate(order, start=1):
        feeder, nozzle, head, mat = key
        rows = groups[key]
        h0 = extra_get(rows[0], "comp_height") or ""
        refs = ",".join(p.refdes or "" for p in rows)
        ws.cell(7 + n, 1, n)
        ws.cell(7 + n, 2, feeder)
        ws.cell(7 + n, 3, nozzle)
        ws.cell(7 + n, 4, head)
        ws.cell(7 + n, 5, mat)
        ws.cell(7 + n, 6, rows[0].part or mat)
        ws.cell(7 + n, 7, len(rows))
        ws.cell(7 + n, 8, h0)
        ws.cell(7 + n, 9, refs)
        ws.cell(7 + n, 10, side_u)
        ws.cell(7 + n, 11, machine)
        ws.cell(7 + n, 12, program or "")
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = 16
    wb.save(path)
    return path


def write_nozzle_setup(
    placements,
    path: str | Path,
    *,
    machine: str = "",
    side: str = "T",
    program: str = "",
) -> Path:
    """Yamaha / GerView nozzle magazine sheet (\u5438\u5634\u8868)."""
    from datetime import datetime

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    assign_nozzles(placements)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    machine = str(machine or "").strip()
    if machine not in MES_MACHINES:
        machine = MES_MACHINES[0]
    side_u = (side or "T").upper()
    if side_u not in MES_SIDES:
        side_u = "T"
    groups: dict[tuple[str, str], list] = {}
    order = []
    for p in placements:
        if is_skipped(p):
            continue
        ntype = extra_get(p, "nozzle_type", "TYPE") or "TYPE-201"
        nozzle = extra_get(p, "nozzle") or infer_nozzle(p)[0]
        key = (ntype, nozzle)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(p)
    wb = Workbook()
    ws = wb.active
    ws.title = "\u5438\u5634\u8868"[:31]
    ws["A1"] = "\u5438\u5634\u8868"
    ws["A1"].font = Font(bold=True, size=14)
    ws["C3"] = program or ""
    ws["C5"] = machine
    ws["E3"] = side_u
    ws["F4"] = datetime.now().strftime("%Y-%m-%d")
    ws["F5"] = len(order)
    headers = [
        "\u5438\u5634\u7c7b\u578b",
        "\u5438\u5634",
        "\u7269\u6599\u7f16\u7801",
        "\u89c4\u683c\u578b\u53f7",
        "\u7528\u91cf",
        "\u4f4d\u53f7",
        "\u9762\u522b",
        "\u673a\u53f0",
        "\u7a0b\u5f0f",
    ]
    fill = PatternFill("solid", fgColor="1F4E79")
    for i, h in enumerate(headers, 1):
        cell = ws.cell(7, i, h)
        cell.fill = fill
        cell.font = Font(color="FFFFFF", bold=True)
    for n, key in enumerate(order, start=1):
        ntype, nozzle = key
        rows = groups[key]
        mats = ",".join(sorted({(p.material or p.part or p.refdes or "-") for p in rows}))
        refs = ",".join(p.refdes or "" for p in rows)
        ws.cell(7 + n, 1, ntype)
        ws.cell(7 + n, 2, nozzle)
        ws.cell(7 + n, 3, mats)
        ws.cell(7 + n, 4, rows[0].part or mats)
        ws.cell(7 + n, 5, len(rows))
        ws.cell(7 + n, 6, refs)
        ws.cell(7 + n, 7, side_u)
        ws.cell(7 + n, 8, machine)
        ws.cell(7 + n, 9, program or "")
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = 16
    wb.save(path)
    return path


def write_mes_report(
    placements,
    path: str | Path,
    *,
    machine: str = "",
    side: str = "T",
    program: str = "",
    placed: int | None = None,
) -> Path:
    """SMT MES production count sheet (\u4ea7\u91cf\u62a5\u8868)."""
    from datetime import datetime

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from .yamaha import ysup_count_line

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    machine = str(machine or "").strip()
    if machine not in MES_MACHINES:
        machine = MES_MACHINES[0]
    side_u = (side or "T").upper()
    if side_u not in MES_SIDES:
        side_u = "T"
    plan = len(for_run(placements))
    done = plan if placed is None else int(placed)
    rate = (100.0 * done / plan) if plan else 0.0
    wb = Workbook()
    ws = wb.active
    ws.title = "\u4ea7\u91cf"[:31]
    ws["A1"] = "\u4ea7\u91cf\u62a5\u8868"
    ws["A1"].font = Font(bold=True, size=14)
    ws["C3"] = program or ""
    ws["C5"] = machine
    ws["E3"] = side_u
    ws["F4"] = datetime.now().strftime("%Y-%m-%d")
    headers = [
        "\u7a0b\u5f0f",
        "\u673a\u53f0",
        "\u9762\u522b",
        "\u8ba1\u5212\u70b9\u6570",
        "\u5df2\u8d34",
        "\u5b8c\u6210\u7387",
        "\u65e5\u671f",
        "YSUP",
    ]
    fill = PatternFill("solid", fgColor="1F4E79")
    for i, h in enumerate(headers, 1):
        cell = ws.cell(7, i, h)
        cell.fill = fill
        cell.font = Font(color="FFFFFF", bold=True)
    ws.cell(8, 1, program or "")
    ws.cell(8, 2, machine)
    ws.cell(8, 3, side_u)
    ws.cell(8, 4, plan)
    ws.cell(8, 5, done)
    ws.cell(8, 6, "{0:.1f}%".format(rate))
    ws.cell(8, 7, datetime.now().strftime("%Y-%m-%d"))
    ws.cell(8, 8, ysup_count_line(placements, machine=machine, placed=done))
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = 18
    wb.save(path)
    return path


def yamaha_export_files(placements, folder, *, stem: str = "out", which: str = "yamaha-export") -> dict:
    from .yamaha import write_yamaha_bom, write_yamaha_cad, write_yamaha_fdx

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for p in for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        if not extra.get("retry") and not extra.get("\u91cd\u8bd5"):
            extra["retry"] = YAMAHA_RETRY_MODE
        if not extra.get("board_fix") and not extra.get("\u57fa\u677f\u56fa\u5b9a"):
            extra["board_fix"] = YAMAHA_BOARD_FIX
        if not extra.get("polarity") and not extra.get("\u6781\u6027"):
            extra["polarity"] = POLARITY_DEFAULT
            ox, oy = polarity_offset(p.width, p.height, extra["polarity"])
            extra["polarity_x"] = round(ox, 4)
            extra["polarity_y"] = round(oy, 4)
        p.extra = extra
    table = table_from_placements(for_run(placements))
    out = {}
    want = str(which or "yamaha-export")
    if want in ("yamaha-cad", "yamaha-export"):
        out["cad"] = str(write_yamaha_cad(table, folder / "{0}_yamahaCAD.csv".format(stem)))
        out["fdx"] = str(write_yamaha_fdx(table, folder / "{0}_yamaha.fdx".format(stem)))
    if want in ("yamaha-bom", "yamaha-export"):
        out["bom"] = str(write_yamaha_bom(table, folder / "{0}_yamahaBOM.csv".format(stem)))
    return out


def xor_two_masks(a, b):
    return xor_masks(a, b)


def save_job_archive(path, *, files, placements, origin_mm=(0.0, 0.0), marks=None, panel=None, library=None, layers=None):
    return dump_archive(
        path,
        files=files,
        placements=placements,
        origin_mm=origin_mm,
        marks=marks,
        panel=panel,
        library=library,
        layers=layers,
    )


def open_job_archive(path, search_dirs=None) -> dict:
    data = load_archive(path)
    missing = relink_archive_files(data, search_dirs or [])
    data["missing"] = missing
    return data


def origin_shift(placements: list[Placement], origin: tuple[float, float]) -> list[Placement]:
    ox, oy = origin
    out = []
    for p in placements:
        pads = [(px - ox, py - oy, w, h) for px, py, w, h in (p.pads or ())]
        out.append(replace(p, x=p.x - ox, y=p.y - oy, pads=pads))
    return out


def set_auto_origin(placements: list[Placement], *, selected=None, bounds=None) -> tuple[list[Placement], tuple[float, float]]:
    spec = auto_origin(placements, selected=selected, bounds=bounds)
    rows = origin_shift(placements, (spec.x, spec.y))
    if AUTO_BOARD_SIZE_AFTER_ORIGIN and rows:
        xs = [float(p.x) for p in rows]
        ys = [float(p.y) for p in rows]
        bw = round(max(xs) - min(xs), 4) if xs else 0.0
        bh = round(max(ys) - min(ys), 4) if ys else 0.0
        for p in rows:
            extra = dict(getattr(p, "extra", None) or {})
            extra["board_w"] = str(bw)
            extra["board_h"] = str(bh)
            p.extra = extra
    return rows, (spec.x, spec.y)


def origin_from_fiducials(placements: list[Placement]) -> tuple[list[Placement], tuple[float, float]]:
    """First fiducial as origin; two or more rotate so FID1->FID2 lies on +X."""
    fids = [p for p in (placements or []) if is_fiducial(p) and not is_skipped(p)]
    if not fids:
        return list(placements or []), (0.0, 0.0)
    fids = sorted(fids, key=lambda p: str(getattr(p, "refdes", "") or ""))
    fx, fy = float(fids[0].x), float(fids[0].y)
    rows = origin_shift(placements, (fx, fy))
    if len(fids) >= 2:
        sx = float(fids[1].x) - fx
        sy = float(fids[1].y) - fy
        if abs(sx) > 1e-9 or abs(sy) > 1e-9:
            rows = rotate_align(rows, (0.0, 0.0), (sx, sy))
    for p in rows:
        extra = dict(getattr(p, "extra", None) or {})
        extra["origin"] = "fiducial"
        p.extra = extra
    return rows, (fx, fy)


def stamp_skip(placements, indices=None, *, skip: bool = True) -> int:
    want = set(indices) if indices is not None else None
    n = 0
    for i, p in enumerate(placements or []):
        if want is not None and i not in want:
            continue
        extra = dict(getattr(p, "extra", None) or {})
        if skip:
            extra["skip"] = "1"
            p.match = "已跳过"
        else:
            extra.pop("skip", None)
            extra.pop("跳过", None)
            if str(getattr(p, "match", "") or "") == "已跳过":
                p.match = ""
        p.extra = extra
        n += 1
    return n


def load_skip_list(path: str | Path) -> list[str]:
    """AOI / MES skip list: RefDes column, optional Skip flag, or one name per line."""
    from .yamaha import parse_table

    path = Path(path)
    refs: list[str] = []
    seen: set[str] = set()
    rows = []
    try:
        rows = parse_table(path)
    except Exception:
        rows = []
    has_skip = any(str((getattr(r, "extra", None) or {}).get("skip") or "") for r in rows)
    for r in rows:
        rd = str(getattr(r, "refdes", "") or "").strip()
        if not rd:
            continue
        extra = dict(getattr(r, "extra", None) or {})
        flag = str(extra.get("skip") or "").strip().lower()
        if has_skip and flag not in {"1", "true", "y", "yes", "skip"}:
            continue
        key = rd.upper()
        if key in seen:
            continue
        seen.add(key)
        refs.append(rd)
    if refs:
        return refs
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip().strip('"')
        if not s or s.startswith("#"):
            continue
        tok = s.split(",")[0].strip().strip('"')
        if tok.lower() in {"ref", "refdes", "designator", "skip"}:
            continue
        if not re.match(r"^[A-Za-z]", tok):
            continue
        key = tok.upper()
        if key in seen:
            continue
        seen.add(key)
        refs.append(tok)
    return refs


def apply_skip_list(placements, refs) -> int:
    want = {str(r).upper() for r in (refs or []) if r}
    idxs = [i for i, p in enumerate(placements or []) if str(getattr(p, "refdes", "") or "").upper() in want]
    if not idxs:
        return 0
    return stamp_skip(placements, idxs, skip=True)


def write_juki_csv(placements, path: str | Path) -> Path:
    """Juki pick-and-place CSV (industrial SMT when the line is not Yamaha)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# JUKI", "Ref,X,Y,R,Skip,Part"]
    for p in sort_for_run(placements):
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                1 if is_skipped(p) else 0,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_centroid_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """IPC-style centroid / pick-and-place: RefDes, MidX, MidY, Rotation, Side, Part."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    side_u = (side or "T").upper()[:1] or "T"
    lines = ["# CENTROID", "RefDes,MidX,MidY,Rotation,Side,Part"]
    for p in for_run(placements):
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                side_u,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_panasonic_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """Panasonic AM / PanaCIM pick-and-place CSV (industrial SMT)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    side_u = (side or "T").upper()[:1] or "T"
    lines = ["#PANASONIC", "Ref,X,Y,R,Side,Skip,Part"]
    for p in sort_for_run(placements):
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5},{6}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                side_u,
                1 if is_skipped(p) else 0,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_fuji_csv(placements, path: str | Path) -> Path:
    """Fuji NXT pick-and-place CSV (industrial SMT)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#FUJI-NXT", "Ref,X,Y,R,Skip,Part"]
    for p in sort_for_run(placements):
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                1 if is_skipped(p) else 0,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_mycronic_csv(placements, path: str | Path) -> Path:
    """Mycronic TPSys pick-and-place CSV (industrial SMT)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#MYCRONIC", "Ref,X,Y,A,Pnr,Skip"]
    for p in sort_for_run(placements):
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                getattr(p, "part", "") or getattr(p, "material", "") or "",
                1 if is_skipped(p) else 0,
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_samsung_csv(placements, path: str | Path) -> Path:
    """Hanwha / Samsung SM pick-and-place CSV (industrial SMT)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#SAMSUNG-SM", "Ref,X,Y,R,Skip,Part"]
    for p in sort_for_run(placements):
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                1 if is_skipped(p) else 0,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_siplace_csv(placements, path: str | Path) -> Path:
    """ASM SIPLACE pick-and-place CSV (industrial SMT)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#SIPLACE", "Ref,X,Y,Phi,Part,Skip"]
    for p in sort_for_run(placements):
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                getattr(p, "part", "") or getattr(p, "material", "") or "",
                1 if is_skipped(p) else 0,
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_assembleon_csv(placements, path: str | Path) -> Path:
    """Assembleon / Philips AX pick-and-place CSV (industrial SMT)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#ASSEMBLEON", "Ref,X,Y,R,Part,Skip"]
    for p in sort_for_run(placements):
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                getattr(p, "part", "") or getattr(p, "material", "") or "",
                1 if is_skipped(p) else 0,
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_universal_csv(placements, path: str | Path) -> Path:
    """Universal Instruments GSM/Fuzion pick-and-place CSV (industrial SMT)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#UNIVERSAL", "Ref,X,Y,R,Part,Skip"]
    for p in sort_for_run(placements):
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                getattr(p, "part", "") or getattr(p, "material", "") or "",
                1 if is_skipped(p) else 0,
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_aoi_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """SPI / AOI inspection centroid CSV (industrial when GerView has no AOI exporter)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#AOI", "Ref,X,Y,R,Side,Part"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                sd,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_europlacer_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """Europlacer pick-and-place CSV (industrial when GerView has no Europlacer exporter)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#EUROPLACER", "Ref,X,Y,R,Side,Part,Head,Nozzle,Feeder"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5},{6},{7},{8}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                sd,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
                extra.get("head") or "",
                extra.get("nozzle") or "",
                extra.get("feeder") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_ipulse_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """I-Pulse pick-and-place CSV (industrial when GerView has no I-Pulse exporter)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#IPULSE", "Ref,X,Y,R,Skip,Part"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                1 if is_skipped(p) else 0,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_essemtec_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """Essemtec Fox / Puma centroid CSV."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#ESSEMTEC", "Ref,X,Y,R,Side,Part"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                sd,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_neoden_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """Neoden / DDM Novastar pick-and-place CSV."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#NEODEN", "Designator,Footprint,Mid X,Mid Y,Layer,Rotation,Comment"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0},{1},{2:.4f},{3:.4f},{4},{5:.3f},{6}".format(
                getattr(p, "refdes", "") or "",
                extra.get("footprint") or getattr(p, "part", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                "Top" if sd != "B" else "Bottom",
                float(getattr(p, "rotation", 0) or 0),
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_autotronik_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """Autotronik / AIT pick-and-place CSV (industrial SMT)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#AUTOTRONIK", "Ref;X;Y;Phi;Side;Part"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0};{1:.4f};{2:.4f};{3:.3f};{4};{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                sd,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_quad_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """Quad / Tyco Quad pick-and-place CSV (industrial SMT)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#QUAD", "Ref,X,Y,R,Side,Part"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                sd,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path

def write_charmhigh_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """Charmhigh CHM-T pick-and-place CSV (industrial desktop SMT)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#CHARMHIGH", "Designator,Comment,Footprint,Mid X,Mid Y,Rotation,Layer"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0},{1},{2},{3:.4f},{4:.4f},{5:.3f},{6}".format(
                getattr(p, "refdes", "") or "",
                getattr(p, "part", "") or getattr(p, "material", "") or "",
                extra.get("footprint") or getattr(p, "part", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                "Top" if sd != "B" else "Bottom",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_mirae_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """Mirae / Mirae Mx pick-and-place CSV (industrial SMT)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#MIRAE", "Ref,X,Y,R,Side,Part"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                sd,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_lpkf_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """LPKF CircuitCAM / ProtoPlace centroid CSV (industrial CAM)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#LPKF", "Ref,X,Y,R,Side,Part"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                sd,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_openpnp_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """OpenPnP board CSV (industrial open-source SMT)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#OpenPnP", "Name,X,Y,Rotation,Side,Part"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                "Top" if sd != "B" else "Bottom",
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_novastar_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """DDM Novastar pick-and-place CSV (industrial desktop SMT)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#NOVASTAR", "Ref,PosX,PosY,Angle,Side,Part"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                sd,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_liteplacer_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """LitePlacer / OpenPNP-class desktop SMT CSV."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#LitePlacer", "Designator,X,Y,Rotation,Part"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_manncorp_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """Manncorp / desktop SMT pick-and-place CSV."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#MANNCORP", "Ref,X,Y,A,Side,Part"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                sd,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_eton_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """ETON LED mounter pick-and-place CSV (lamp-board SMT)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#ETON", "Designator,X,Y,Angle,Side,Part"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                sd,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_qihe_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """Qihe TVM802 / desktop SMT pick-and-place CSV."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#QIHE", "Designator,X,Y,Rotation,Layer,Value"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                "Top" if sd != "B" else "Bottom",
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_honde_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """HONDE LED mounter pick-and-place CSV (lamp-board SMT)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#HONDE", "Designator,X,Y,Angle,Side,Part"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                sd,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_tm220_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """Neoden TM220 / China desktop SMT pick-and-place CSV."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#TM220", "Designator,X,Y,Rotation,Layer,Comment"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                "Top" if sd != "B" else "Bottom",
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_aperture_csv(parsed_layers, path: str | Path) -> Path:
    """Ucamco / CAM350-class D-code aperture report."""
    from collections import Counter

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    specs = {}
    counts: Counter = Counter()
    for g in parsed_layers or []:
        for d, ap in (getattr(g, "apertures", None) or {}).items():
            try:
                specs[int(d)] = ap
            except (TypeError, ValueError):
                continue
        for f in getattr(g, "flashes", ()) or ():
            try:
                counts[int(getattr(f, "dcode", 0) or 0)] += 1
            except (TypeError, ValueError):
                continue
    lines = ["#DCODE", "D,Kind,W,H,Count"]
    for d in sorted(set(specs) | {k for k in counts if k > 0}):
        ap = specs.get(d)
        kind = getattr(ap, "kind", "C") if ap is not None else "C"
        w = float(getattr(ap, "width_mm", 0) or 0) if ap is not None else 0.0
        h = float(getattr(ap, "height_mm", 0) or 0) if ap is not None else 0.0
        lines.append("{0},{1},{2:.4f},{3:.4f},{4}".format(d, kind, w, h, int(counts.get(d, 0))))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_spi_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """Solder-paste inspection centroid CSV (Koh Young / TRI class)."""
    from .gerview import sort_for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#SPI", "Ref,X,Y,R,Side,Part,W,H"]
    for p in sort_for_run(placements):
        extra = dict(getattr(p, "extra", None) or {})
        sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
        lines.append(
            "{0},{1:.4f},{2:.4f},{3:.3f},{4},{5},{6:.4f},{7:.4f}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                sd,
                getattr(p, "part", "") or getattr(p, "material", "") or "",
                float(getattr(p, "width", 0) or 0),
                float(getattr(p, "height", 0) or 0),
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _mark_side(p, side: str) -> str:
    extra = dict(getattr(p, "extra", None) or {})
    sd = str(extra.get("side") or side or "T")[:1].upper() or "T"
    return sd


def is_fiducial(p) -> bool:
    extra = dict(getattr(p, "extra", None) or {})
    if extra.get("fid") or extra.get("fiducial"):
        return True
    ref = str(getattr(p, "refdes", "") or "").upper()
    match = str(getattr(p, "match", "") or "")
    return ref.startswith(("FID", "MARK")) or "fid" in match.lower()


def is_badmark(p) -> bool:
    extra = dict(getattr(p, "extra", None) or {})
    if extra.get("bad") or extra.get("badmark"):
        return True
    ref = str(getattr(p, "refdes", "") or "").upper()
    return ref.startswith("BAD")


def stamp_polar_from_pads(placements, *, overwrite: bool = False) -> int:
    """Pin-1 / first-pad offset from body center -> extra polar_x / polar_y (mm)."""
    n = 0
    for p in placements or []:
        extra = dict(getattr(p, "extra", None) or {})
        if extra.get("polar_x") not in (None, "") and not overwrite:
            continue
        px = py = None
        pins = extra.get("pins")
        if isinstance(pins, list) and pins:
            first = pins[0]
            if isinstance(first, dict):
                try:
                    px = float(first.get("x"))
                    py = float(first.get("y"))
                except (TypeError, ValueError):
                    px = py = None
        if px is None:
            pads = getattr(p, "pads", None) or ()
            if pads and len(pads[0]) >= 2:
                px, py = float(pads[0][0]), float(pads[0][1])
        if px is None:
            continue
        extra["polar_x"] = str(round(px - float(p.x), 4))
        extra["polar_y"] = str(round(py - float(p.y), 4))
        p.extra = extra
        n += 1
    return n

def apply_polarity(placements, *, where: str = "", overwrite: bool = False) -> int:
    """GerView polarity mark: extra polarity + polar_x/polar_y from body (IPC Left default)."""
    n = 0
    loc0 = str(where or POLARITY_DEFAULT or "Left")
    for p in placements or []:
        extra = dict(getattr(p, "extra", None) or {})
        loc = str(where or extra.get("polarity") or loc0)
        extra["polarity"] = loc
        if extra.get("polar_x") not in (None, "") and not overwrite:
            p.extra = extra
            continue
        dx, dy = polarity_offset(
            float(getattr(p, "width", 0) or 0),
            float(getattr(p, "height", 0) or 0),
            loc,
        )
        extra["polar_x"] = str(round(dx, 4))
        extra["polar_y"] = str(round(dy, 4))
        p.extra = extra
        n += 1
    return n


def write_fiducial_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """Optical fiducial CSV for SMT / AOI (GerView \u90e8\u57fa\u51c6)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#FIDUCIAL", "Name,X,Y,Side"]
    for p in placements or []:
        if not is_fiducial(p):
            continue
        lines.append(
            "{0},{1:.4f},{2:.4f},{3}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                _mark_side(p, side),
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_badmark_csv(placements, path: str | Path, *, side: str = "T") -> Path:
    """Bad-board mark CSV for SMT skip-board sensors."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#BADMARK", "Name,X,Y,Side"]
    for p in placements or []:
        if not is_badmark(p):
            continue
        lines.append(
            "{0},{1:.4f},{2:.4f},{3}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                _mark_side(p, side),
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def assign_barcodes(placements, *, program: str = "") -> int:
    """SMT kitting barcode: material (or program-material) when missing."""
    n = 0
    stem = str(program or "").strip()
    for p in placements or []:
        extra = dict(getattr(p, "extra", None) or {})
        if extra.get("barcode") or extra.get("\u6761\u7801"):
            continue
        mat = p.material or p.part or p.refdes or ""
        if not mat:
            continue
        extra["barcode"] = "{0}-{1}".format(stem, mat) if stem else str(mat)
        p.extra = extra
        n += 1
    return n


def write_kitting_list(
    placements,
    path: str | Path,
    *,
    machine: str = "",
    side: str = "T",
    program: str = "",
) -> Path:
    """SMT MES \u9f50\u5957\u8868: material / qty / barcode / feeder / kit flag."""
    from datetime import datetime

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    assign_barcodes(placements, program=program)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    machine = str(machine or "").strip()
    if machine not in MES_MACHINES:
        machine = MES_MACHINES[0]
    side_u = (side or "T").upper()
    if side_u not in MES_SIDES:
        side_u = "T"
    groups = {}
    order = []
    for p in placements or []:
        if is_skipped(p):
            continue
        mat = p.material or p.part or p.refdes or "-"
        if mat not in groups:
            groups[mat] = []
            order.append(mat)
        groups[mat].append(p)
    wb = Workbook()
    ws = wb.active
    ws.title = "\u9f50\u5957\u8868"[:31]
    ws["A1"] = "\u9f50\u5957\u8868"
    ws["A1"].font = Font(bold=True, size=14)
    ws["C3"] = program or ""
    ws["C5"] = machine
    ws["E3"] = side_u
    ws["F4"] = datetime.now().strftime("%Y-%m-%d")
    ws["F5"] = len(order)
    headers = [
        "\u7269\u6599\u7f16\u7801",
        "\u89c4\u683c\u578b\u53f7",
        "\u9700\u6c42",
        "\u6761\u7801",
        "\u4f9b\u6599\u5668",
        "\u7ad9\u4f4d",
        "\u9f50\u5957",
        "\u4f4d\u53f7",
        "\u6279\u6b21",
        "\u4ed3\u5e93",
        "\u5e93\u5b58",
        "\u7f3a\u6599",
    ]
    fill = PatternFill("solid", fgColor="1F4E79")
    for i, h in enumerate(headers, 1):
        cell = ws.cell(7, i, h)
        cell.fill = fill
        cell.font = Font(color="FFFFFF", bold=True)
    for n, mat in enumerate(order, start=1):
        rows = groups[mat]
        feeder = extra_get(rows[0], "feeder", "\u4f9b\u6599\u5668")
        code = extra_get(rows[0], "barcode", "\u6761\u7801")
        kit = "1" if code and feeder else "0"
        refs = ",".join(p.refdes or "" for p in rows)
        stock = extra_get(rows[0], "stock", "\u5e93\u5b58")
        try:
            have = float(stock) if stock else 0.0
        except ValueError:
            have = 0.0
        short = max(len(rows) - have, 0) if stock else ""
        ws.cell(7 + n, 1, mat)
        ws.cell(7 + n, 2, rows[0].part or mat)
        ws.cell(7 + n, 3, len(rows))
        ws.cell(7 + n, 4, code)
        ws.cell(7 + n, 5, feeder)
        ws.cell(7 + n, 6, extra_get(rows[0], "station") or "")
        ws.cell(7 + n, 7, kit)
        ws.cell(7 + n, 8, refs)
        ws.cell(7 + n, 9, extra_get(rows[0], "lot", "\u6279\u6b21"))
        ws.cell(7 + n, 10, extra_get(rows[0], "warehouse", "\u4ed3\u5e93"))
        ws.cell(7 + n, 11, stock)
        ws.cell(7 + n, 12, short)
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = 16
    wb.save(path)
    return path


def import_pnp_table(existing, path: str | Path) -> tuple[list, dict]:
    """Import centroid / Juki / Panasonic / Fuji / Yamaha PNP CSV onto the job."""
    from .cad_cam import apply_cad_placements
    from .gerview import convert_units
    from .yamaha import parse_table

    path = Path(path)
    units = _pnp_file_units(path)
    rows = parse_table(path)
    imported = placements_from_table(rows)
    for p in imported:
        if units != "mm":
            p.x = convert_units(p.x, units, "mm")
            p.y = convert_units(p.y, units, "mm")
        extra = dict(getattr(p, "extra", None) or {})
        skip = str(extra.get("skip") or "").strip().lower()
        if skip in {"1", "true", "y", "yes", "skip"}:
            extra["skip"] = "1"
        side = str(extra.get("side") or "").strip()
        if side:
            extra["side"] = "B" if side.upper()[:1] in {"B", "D"} or "BOT" in side.upper() else "T"
        extra["units"] = units
        extra["cad"] = extra.get("cad") or "PNP"
        p.extra = extra
        p.match = "PNP"
    return apply_cad_placements(existing, imported)


def _pnp_file_units(path: Path) -> str:
    head = path.read_bytes()[:4096].decode("utf-8", "replace").upper()
    if re.search(r"UNITS?\s*[:=]\s*MILS?\b", head):
        return "mil"
    if re.search(r"UNITS?\s*[:=]\s*INCH", head):
        return "inch"
    if "MILLI" in head or re.search(r"\bMM\b", head):
        return "mm"
    if re.search(r"\bMIL\b", head) or "THOU" in head:
        return "mil"
    if "INCH" in head or "(IN)" in head:
        return "inch"
    return "mm"


def load_mes_ticket(path: str | Path) -> dict:
    """File-based SMT MES ticket (JSON work order; no live SQL)."""
    path = Path(path)
    if path.is_dir():
        cands = sorted(path.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not cands:
            return {}
        path = cands[0]
    data = json.loads(path.read_text(encoding="utf-8", errors="replace") or "{}")
    if not isinstance(data, dict):
        return {}
    return {
        "machine": str(data.get("machine") or data.get("line") or ""),
        "program": str(data.get("program") or data.get("stem") or ""),
        "job_no": str(data.get("job_no") or data.get("job") or ""),
        "status": str(data.get("status") or ""),
        "side": str(data.get("side") or ""),
        "path": str(path),
    }


def apply_mes_ticket(placements, ticket: dict | None) -> int:
    if not ticket:
        return 0
    n = 0
    for p in placements or []:
        extra = dict(getattr(p, "extra", None) or {})
        for key in ("machine", "program", "job_no", "status", "side"):
            val = ticket.get(key)
            if val:
                extra[key] = val
        p.extra = extra
        n += 1
    return n


def load_inventory(path: str | Path) -> dict[str, dict]:
    """SMT warehouse stock: material / qty / barcode / lot / warehouse / feeder."""
    from .yamaha import parse_table

    out: dict[str, dict] = {}
    for r in parse_table(path):
        extra = dict(getattr(r, "extra", None) or {})
        mat = (
            extra.get("material")
            or extra.get("barcode")
            or getattr(r, "part", "")
            or getattr(r, "refdes", "")
            or ""
        )
        if not str(mat).strip():
            continue
        qty = extra.get("stock") or extra.get("qty") or extra.get("quantity") or 0
        try:
            qty_n = float(qty or 0)
        except (TypeError, ValueError):
            qty_n = 0.0
        rec = {
            "material": str(mat),
            "qty": qty_n,
            "barcode": str(extra.get("barcode") or ""),
            "lot": str(extra.get("lot") or ""),
            "warehouse": str(extra.get("warehouse") or extra.get("wh") or ""),
            "feeder": str(extra.get("feeder") or extra.get("\u4f9b\u6599\u5668") or ""),
        }
        subst = str(extra.get("subst") or extra.get("alt") or extra.get("substitute") or "")
        rec["subst"] = subst
        out[str(mat).strip().upper()] = rec
        code = rec["barcode"].upper()
        if code:
            out.setdefault(code, rec)
        if subst.strip():
            out.setdefault(subst.strip().upper(), rec)
    return out


def apply_inventory(placements, inventory: dict | None) -> int:
    if not inventory:
        return 0
    n = 0
    for p in placements or []:
        if is_skipped(p):
            continue
        keys = [
            str(p.material or "").upper(),
            str(p.part or "").upper(),
            str(p.refdes or "").upper(),
            str(extra_get(p, "barcode", "\u6761\u7801") or "").upper(),
        ]
        hit = None
        for k in keys:
            if k and k in inventory:
                hit = inventory[k]
                break
        if hit is None:
            continue
        extra = dict(getattr(p, "extra", None) or {})
        if hit.get("barcode") and not extra.get("barcode"):
            extra["barcode"] = hit["barcode"]
        if hit.get("lot"):
            extra["lot"] = hit["lot"]
        if hit.get("warehouse"):
            extra["warehouse"] = hit["warehouse"]
        if hit.get("feeder") and not extra_get(p, "feeder", "\u4f9b\u6599\u5668"):
            extra["feeder"] = hit["feeder"]
        extra["stock"] = str(hit.get("qty") or 0)
        if hit.get("subst"):
            extra["subst"] = hit["subst"]
        p.extra = extra
        n += 1
    return n


def check_kitting(placements, inventory=None) -> dict:
    """SMT \u9f50\u5957: barcode + feeder, then warehouse qty vs demand."""
    issues = []
    groups = {}
    for i, p in enumerate(placements or []):
        if is_skipped(p):
            continue
        mat = p.material or p.part or p.refdes or "-"
        feeder = extra_get(p, "feeder", "\u4f9b\u6599\u5668")
        code = extra_get(p, "barcode", "\u6761\u7801")
        groups.setdefault(mat, []).append(p)
        if not code:
            issues.append({"i": i, "refdes": p.refdes, "err": "barcode"})
        if not feeder:
            issues.append({"i": i, "refdes": p.refdes, "err": "feeder"})
    kit = 0
    shortages = []
    for mat, rows in groups.items():
        if extra_get(rows[0], "barcode", "\u6761\u7801") and extra_get(rows[0], "feeder", "\u4f9b\u6599\u5668"):
            kit += 1
        demand = len(rows)
        have = None
        if inventory:
            rec = inventory.get(str(mat).upper())
            if rec is None:
                alt = extra_get(rows[0], "subst", "alt", "substitute", "\u66ff\u4ee3", "\u66ff\u4ee3\u6599")
                if alt:
                    rec = inventory.get(str(alt).upper())
            if rec is None:
                issues.append({"refdes": mat, "err": "stock-missing", "need": demand, "have": 0})
                shortages.append({"material": mat, "need": demand, "have": 0})
                continue
            have = float(rec.get("qty") or 0)
        else:
            raw = extra_get(rows[0], "stock", "\u5e93\u5b58")
            if raw:
                try:
                    have = float(raw)
                except ValueError:
                    have = None
        if have is not None and have + 1e-9 < demand:
            issues.append({"refdes": mat, "err": "shortage", "need": demand, "have": have})
            shortages.append({"material": mat, "need": demand, "have": have})
    return {
        "ok": not issues,
        "groups": len(groups),
        "kitted": kit,
        "count": sum(len(v) for v in groups.values()),
        "issues": issues,
        "shortages": shortages,
    }


def write_shortage_list(placements, path: str | Path, *, inventory=None, program: str = "") -> Path:
    from datetime import datetime

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    report = check_kitting(placements, inventory)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "\u7f3a\u6599\u8868"[:31]
    ws["A1"] = "\u7f3a\u6599\u8868"
    ws["A1"].font = Font(bold=True, size=14)
    ws["C3"] = program or ""
    ws["F4"] = datetime.now().strftime("%Y-%m-%d")
    headers = ["\u7269\u6599\u7f16\u7801", "\u9700\u6c42", "\u5e93\u5b58", "\u7f3a\u6599"]
    fill = PatternFill("solid", fgColor="7F1D1D")
    for i, h in enumerate(headers, 1):
        cell = ws.cell(6, i, h)
        cell.fill = fill
        cell.font = Font(color="FFFFFF", bold=True)
    for n, row in enumerate(report.get("shortages") or [], start=1):
        need = float(row.get("need") or 0)
        have = float(row.get("have") or 0)
        ws.cell(6 + n, 1, row.get("material") or "")
        ws.cell(6 + n, 2, need)
        ws.cell(6 + n, 3, have)
        ws.cell(6 + n, 4, max(need - have, 0))
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = 16
    wb.save(path)
    return path
