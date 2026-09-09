"""图层运算：XOR 合并差、镜像与旋转坐标。"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np

from .match import Placement


def xor_masks(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """XOR two boolean masks; crop to the overlapping window."""
    if a.shape != b.shape:
        h = min(a.shape[0], b.shape[0])
        w = min(a.shape[1], b.shape[1])
        a = a[:h, :w]
        b = b[:h, :w]
    return np.logical_xor(np.asarray(a, dtype=bool), np.asarray(b, dtype=bool))


def _rot_pt(x: float, y: float, deg: float, ox: float, oy: float) -> tuple[float, float]:
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    dx, dy = x - ox, y - oy
    return ox + dx * c - dy * s, oy + dx * s + dy * c


def transform_placement(
    p: Placement,
    *,
    mirror_x: bool = False,
    mirror_y: bool = False,
    angle: float = 0.0,
    origin: tuple[float, float] = (0.0, 0.0),
) -> Placement:
    ox, oy = origin
    x, y = p.x, p.y
    if mirror_x:
        x = 2 * ox - x
    if mirror_y:
        y = 2 * oy - y
    if angle:
        x, y = _rot_pt(x, y, angle, ox, oy)
    pads = []
    for px, py, w, h in p.pads or ():
        qx, qy = px, py
        if mirror_x:
            qx = 2 * ox - qx
        if mirror_y:
            qy = 2 * oy - qy
        if angle:
            qx, qy = _rot_pt(qx, qy, angle, ox, oy)
        pads.append((qx, qy, w, h))
    rot = p.rotation
    if mirror_x:
        rot = (180 - rot) % 360
    if mirror_y:
        rot = (-rot) % 360
    rot = (rot + angle) % 360
    return replace(p, x=x, y=y, rotation=rot, pads=pads)


def transform_many(
    placements: list[Placement],
    *,
    mirror_x: bool = False,
    mirror_y: bool = False,
    angle: float = 0.0,
    origin: tuple[float, float] = (0.0, 0.0),
    indices: list[int] | None = None,
) -> list[Placement]:
    out = list(placements)
    want = set(indices) if indices is not None else set(range(len(out)))
    for i in list(want):
        if 0 <= i < len(out):
            out[i] = transform_placement(
                out[i], mirror_x=mirror_x, mirror_y=mirror_y, angle=angle, origin=origin
            )
    return out
