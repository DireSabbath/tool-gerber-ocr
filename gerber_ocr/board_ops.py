"""Tk-free GerView board operations (select / extract / lamp) for WinForms."""
from __future__ import annotations

import math
from collections import defaultdict

from .gerview import same_material_pad_key
from .match import Placement, group_key
from .pad_geom import cluster_lamp_quads, group_same_size, isolated_pad_indices, pads_obb

DUP_MARK = "重复位号"
EXTRACT_MARK = "提取焊盘"


def invert_selected(items, selected: set[int]) -> set[int]:
    n = len(items)
    return {i for i in range(n) if i not in selected}


def select_same_kind(items, seed: int) -> set[int]:
    if not (0 <= seed < len(items)):
        return set()
    key = group_key(items[seed])
    return {i for i, it in enumerate(items) if group_key(it) == key}


def select_same_field(items, seed: int, field: str) -> set[int]:
    if not (0 <= seed < len(items)):
        return set()
    val = str(getattr(items[seed], field, "") or "").upper()
    if not val:
        return {seed}
    return {i for i, it in enumerate(items) if str(getattr(it, field, "") or "").upper() == val}


def delete_empty_refdes(items) -> list:
    return [it for it in items if str(getattr(it, "refdes", "") or "").strip()]


def duplicate_refdes_set(items) -> set[str]:
    counts: dict[str, int] = defaultdict(int)
    for it in items:
        name = str(getattr(it, "refdes", "") or "").upper()
        if name:
            counts[name] += 1
    return {k for k, n in counts.items() if n > 1}


def mark_duplicate_refdes(items) -> int:
    dups = duplicate_refdes_set(items)
    n = 0
    for it in items:
        name = str(getattr(it, "refdes", "") or "").upper()
        if name in dups:
            it.match = DUP_MARK
            n += 1
    return n


def _stamp_polar_offset(row: Placement, w: float, h: float, rot: float) -> None:
    """SMT-MES polar mark sits on the light-side lower-left corner of the OBB."""
    rad = math.radians(float(rot))
    c, s = math.cos(rad), math.sin(rad)
    lx, ly = -abs(float(w)) / 2.0, -abs(float(h)) / 2.0
    extra = dict(row.extra or {})
    extra["polar_x"] = str(round(lx * c - ly * s, 4))
    extra["polar_y"] = str(round(lx * s + ly * c, 4))
    row.extra = extra


def placements_from_pad_groups(pad_groups, pads, *, prefix: str = "P", outlines=None) -> list[Placement]:
    out: list[Placement] = []
    for i, idxs in enumerate(pad_groups, start=1):
        group = [pads[j] for j in idxs]
        if not group:
            continue
        group_out = None
        if outlines is not None:
            group_out = [outlines[j] for j in idxs]
        cx, cy, w, h, rot = pads_obb(group, outlines=group_out)
        row = Placement(
            refdes=f"{prefix}{i}",
            x=cx,
            y=cy,
            rotation=rot,
            pad_count=len(group),
            width=w,
            height=h,
            score=0.4,
            match=EXTRACT_MARK,
            pads=list(group),
        )
        _stamp_polar_offset(row, w, h, rot)
        out.append(row)
    return out


def extract_lamp(pads, outlines=None) -> list[Placement]:
    groups = cluster_lamp_quads(pads)
    out: list[Placement] = []
    for i, idxs in enumerate(groups, start=1):
        group = [pads[j] for j in idxs]
        if not group:
            continue
        group_out = [outlines[j] for j in idxs] if outlines is not None else None
        cx, cy, w, h, rot = pads_obb(group, outlines=group_out)
        row = Placement(
            refdes="LED{0}".format(i),
            x=cx,
            y=cy,
            rotation=rot,
            pad_count=len(group),
            width=w,
            height=h,
            score=0.4,
            match=EXTRACT_MARK,
            pads=list(group),
        )
        _stamp_polar_offset(row, w, h, rot)
        out.append(row)
    return out


def extract_isolated(pads, outlines=None) -> list[Placement]:
    idxs = isolated_pad_indices(pads)
    groups = [[i] for i in idxs]
    return placements_from_pad_groups(groups, pads, prefix="TP", outlines=outlines)


def extract_pad_recog(pads, seed=None, n: int = 0, *, tol: float = 0.001, outlines=None, template=None) -> list[Placement]:
    """SMT-MES Gerber recognize: same-size groups if seeded, else lamp quads + isolated."""
    n = int(n or 0)
    if seed is not None and n <= 0:
        n = 1
    if seed is not None:
        if n > 1:
            return extract_same_size(pads, n, seed=seed, tol=tol, outlines=outlines, template=template)
        return extract_matching_size(pads, seed, tol=tol, outlines=outlines)
    lamps = extract_lamp(pads, outlines=outlines)
    if lamps:
        return lamps + extract_isolated(pads, outlines=outlines)
    return []


def extract_same_size(pads, n: int, seed=None, *, tol: float = 0.001, outlines=None, template=None) -> list[Placement]:
    groups = group_same_size(pads, n, seed=seed, tol=tol, template=template)
    return placements_from_pad_groups(groups, pads, prefix="P", outlines=outlines)


def pads_from_box_text(raw: str) -> list[tuple[float, float, float, float]]:
    """Parse `x,y,w,h;...` graphic pad boxes (center + size)."""
    out: list[tuple[float, float, float, float]] = []
    for chunk in str(raw or "").replace("|", ";").split(";"):
        bits = [b.strip() for b in chunk.replace(" ", ",").split(",") if b.strip()]
        if len(bits) < 4:
            continue
        try:
            out.append((float(bits[0]), float(bits[1]), float(bits[2]), float(bits[3])))
        except ValueError:
            continue
    return out


def looks_like_sample_pad(pad) -> bool:
    """Fiducial / coupon: round pad about 1mm+ (GerView \u542b\u6837\u54c1)."""
    if len(pad) < 4:
        return False
    w, h = abs(float(pad[2])), abs(float(pad[3]))
    return abs(w - h) <= 0.15 and max(w, h) >= 1.0


def filter_sample_pads(pads, *, include_samples: bool = True):
    if include_samples:
        return list(pads)
    return [p for p in pads if not looks_like_sample_pad(p)]


def extract_pad_centers(pads, *, prefix: str = "PAD") -> list[Placement]:
    """GerView \u63d0\u53d6\u9009\u4e2d\u710a\u76d8\u4e2d\u5fc3: one placement per pad."""
    groups = [[i] for i in range(len(pads))]
    return placements_from_pad_groups(groups, pads, prefix=prefix)


def extract_same_material(pads, seed=None, *, prefix: str = "P", outlines=None) -> list[Placement]:
    """GerView SAME_MATERIAL_PAD_ALGO: pads whose quantized W/H match the seed."""
    if not pads:
        return []
    if seed is None:
        seed = pads[0]
    key = same_material_pad_key(seed[2], seed[3])
    hits = [i for i, pad in enumerate(pads) if same_material_pad_key(pad[2], pad[3]) == key]
    return placements_from_pad_groups([[i] for i in hits], pads, prefix=prefix, outlines=outlines)


def extract_fiducials(pads, *, prefix: str = "FID") -> list[Placement]:
    """GerView 部基准: round sample pads become fiducials."""
    hits = [i for i, pad in enumerate(pads or []) if looks_like_sample_pad(pad)]
    rows = placements_from_pad_groups([[i] for i in hits], pads, prefix=prefix)
    for p in rows:
        extra = dict(p.extra or {})
        extra["fid"] = "1"
        p.extra = extra
        p.match = "部基准"
    return rows


def looks_like_badmark_pad(pad) -> bool:
    if len(pad) < 4 or looks_like_sample_pad(pad):
        return False
    w, h = abs(float(pad[2])), abs(float(pad[3]))
    return 1.0 <= max(w, h) <= 4.5 and min(w, h) >= 0.6


def extract_badmarks(pads, *, prefix: str = "BAD") -> list[Placement]:
    """GerView 坏板标记: isolated rectangular coupons."""
    hits = [i for i, pad in enumerate(pads or []) if looks_like_badmark_pad(pad)]
    rows = placements_from_pad_groups([[i] for i in hits], pads, prefix=prefix)
    for p in rows:
        extra = dict(p.extra or {})
        extra["bad"] = "1"
        p.extra = extra
        p.match = "坏板标记"
    return rows


def extract_matching_size(pads, seed=None, *, tol: float | None = None, prefix: str = "P", outlines=None) -> list[Placement]:
    """GerView \u63d0\u53d6\u76f8\u540c\u5c3a\u5bf8\u710a\u76d8: pads whose W/H match the seed within prim tol."""
    from .gerview import PRIM_TOL_MM

    if not pads:
        return []
    tol = PRIM_TOL_MM if tol is None else float(tol)
    if seed is None:
        seed = pads[0]
    sw, sh = abs(float(seed[2])), abs(float(seed[3]))
    hits = []
    for i, pad in enumerate(pads):
        w, h = abs(float(pad[2])), abs(float(pad[3]))
        if (abs(w - sw) <= tol and abs(h - sh) <= tol) or (abs(w - sh) <= tol and abs(h - sw) <= tol):
            hits.append(i)
    return placements_from_pad_groups([[i] for i in hits], pads, prefix=prefix, outlines=outlines)


def extract_bga_from_pads(pads, *, min_balls: int = 8, prefix: str = "U") -> list[Placement]:
    """GerView \u968f\u673a\u7403\u6805: JEDEC grid + missing balls from selected flashes."""
    from .packages import bga_ball_label, bga_from_pads

    if not pads:
        return []
    grid = bga_from_pads(list(pads), min_balls=min_balls)
    if grid is None:
        return extract_pad_centers(pads, prefix="BALL")
    labels = [bga_ball_label(x, y, grid, fallback="BALL{0}".format(i + 1)) for i, (x, y) in enumerate(grid.balls)]
    missing = ["{0},{1}".format(r, c) for r, c in (grid.missing or [])]
    extra = {
        "bga_kind": "BGA",
        "rows": str(grid.rows),
        "cols": str(grid.cols),
        "pitch_x": str(grid.pitch_x),
        "pitch_y": str(grid.pitch_y),
        "missing": ";".join(missing),
        "balls": ";".join(labels),
    }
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
        extra=extra,
    )
    balls = []
    for i, ((x, y), name) in enumerate(zip(grid.balls, labels), start=1):
        balls.append(
            Placement(
                refdes=name,
                x=float(x),
                y=float(y),
                rotation=0,
                pad_count=1,
                width=0.45,
                height=0.45,
                score=0.7,
                match="BGA",
                pads=[(float(x), float(y), 0.45, 0.45)],
                extra={"bga_kind": "ball", "parent": p.refdes},
            )
        )
    return [p] + balls


def same_material_buckets(pads) -> dict[tuple, list[int]]:
    buckets: dict[tuple, list[int]] = defaultdict(list)
    for i, pad in enumerate(pads):
        buckets[same_material_pad_key(pad[2], pad[3])].append(i)
    return dict(buckets)


def extra_field(item, *keys: str) -> str:
    extra = dict(getattr(item, "extra", None) or {})
    for key in keys:
        val = extra.get(key)
        if val not in (None, ""):
            return str(val)
        if hasattr(item, key):
            hit = getattr(item, key)
            if hit not in (None, ""):
                return str(hit)
    return ""


def select_same_station(items, seed: int) -> set[int]:
    return select_same_extra(items, seed, "station", "slot", "\u7ad9\u4f4d")


def select_same_fid(items, seed: int) -> set[int]:
    return select_same_extra(items, seed, "fid", "fiducial", "\u90e8\u57fa\u51c6")


def select_same_bad(items, seed: int) -> set[int]:
    return select_same_extra(items, seed, "bad", "badmark", "\u574f\u677f\u6807\u8bb0")


def select_same_extra(items, seed: int, *keys: str) -> set[int]:
    if not (0 <= seed < len(items)):
        return set()
    val = extra_field(items[seed], *keys).upper()
    if not val:
        return {seed}
    return {i for i, it in enumerate(items) if extra_field(it, *keys).upper() == val}


def select_same_wh(items, seed: int) -> set[int]:
    if not (0 <= seed < len(items)):
        return set()
    w = round(float(getattr(items[seed], "width", 0) or 0), 2)
    h = round(float(getattr(items[seed], "height", 0) or 0), 2)
    return {
        i
        for i, it in enumerate(items)
        if {round(float(getattr(it, "width", 0) or 0), 2), round(float(getattr(it, "height", 0) or 0), 2)}
        == {w, h}
    }


def set_mark_from_pads(placements, pads, n: int = 1) -> list:
    """SMT-MES MARK{n} from selected pad centroids."""
    n = int(n or 1)
    if n < 1:
        n = 1
    if n > 4:
        n = 4
    pads = list(pads or [])
    if not pads:
        return list(placements or [])
    cx = sum(float(p[0]) for p in pads) / len(pads)
    cy = sum(float(p[1]) for p in pads) / len(pads)
    ref = "MARK{0}".format(n)
    mark = Placement(
        ref,
        cx,
        cy,
        0.0,
        len(pads),
        1.0,
        1.0,
        1.0,
        "MARK",
        extra={"fid": "1", "cad": "MARK", "side": "T"},
    )
    out = [p for p in (placements or []) if str(getattr(p, "refdes", "") or "").upper() != ref]
    out.append(mark)
    return out
