"""Tk-free GerView board operations (select / extract / lamp) for WinForms."""
from __future__ import annotations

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


def placements_from_pad_groups(pad_groups, pads, *, prefix: str = "P") -> list[Placement]:
    out: list[Placement] = []
    for i, idxs in enumerate(pad_groups, start=1):
        group = [pads[j] for j in idxs]
        if not group:
            continue
        cx, cy, w, h, rot = pads_obb(group)
        out.append(
            Placement(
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
        )
    return out


def extract_lamp(pads) -> list[Placement]:
    groups = cluster_lamp_quads(pads)
    return placements_from_pad_groups(groups, pads, prefix="LED")


def extract_isolated(pads) -> list[Placement]:
    idxs = isolated_pad_indices(pads)
    groups = [[i] for i in idxs]
    return placements_from_pad_groups(groups, pads, prefix="TP")


def extract_same_size(pads, n: int) -> list[Placement]:
    groups = group_same_size(pads, n)
    return placements_from_pad_groups(groups, pads, prefix="P")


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
