"""阵列 / 拼板：按间距与数量复制坐标，正反面镜像。"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from .match import Placement


@dataclass
class PanelSpec:
    offset_x: float = 0.0
    offset_y: float = 0.0
    angle: float = 0.0
    pitch_x: float = 0.0
    pitch_y: float = 0.0
    count_x: int = 1
    count_y: int = 1
    mirror_x: bool = False


def _rot(x: float, y: float, deg: float) -> tuple[float, float]:
    if not deg:
        return x, y
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return x * c - y * s, x * s + y * c


def extend_array(placements: list[Placement], spec: PanelSpec) -> list[Placement]:
    nx = max(1, int(spec.count_x))
    ny = max(1, int(spec.count_y))
    out: list[Placement] = []
    for j in range(ny):
        for i in range(nx):
            dx = spec.offset_x + i * spec.pitch_x
            dy = spec.offset_y + j * spec.pitch_y
            suffix = "" if (i, j) == (0, 0) and nx * ny == 1 else f"_{i}{j}"
            for p in placements:
                x, y = p.x, p.y
                if spec.mirror_x:
                    x = -x
                x, y = _rot(x + dx, y + dy, spec.angle)
                name = p.refdes
                if suffix and name:
                    name = f"{name}{suffix}"
                pads = []
                for px, py, w, h in p.pads or ():
                    qx, qy = px, py
                    if spec.mirror_x:
                        qx = -qx
                    qx, qy = _rot(qx + dx, qy + dy, spec.angle)
                    pads.append((qx, qy, w, h))
                rot = (p.rotation + spec.angle + (180 if spec.mirror_x else 0)) % 360
                out.append(
                    replace(p, refdes=name, x=x, y=y, rotation=rot, pads=pads)
                )
    return out


@dataclass
class Fiducial:
    name: str
    x: float = 0.0
    y: float = 0.0
    r: float = 0.0


def default_marks() -> list[Fiducial]:
    return [Fiducial("Mark1"), Fiducial("Mark2"), Fiducial("拼板1")]


def marks_from_tiles(tiles, names=("Mark1", "Mark2", "拼板1")) -> list[dict]:
    """把识别到的拼块原点填进 Mark / 拼板表。"""
    out = [{"name": n, "x": 0.0, "y": 0.0, "r": 0.0} for n in names]
    for i, tile in enumerate(tiles[: len(out)]):
        out[i] = {
            "name": names[i] if i < 2 else (names[i] if i < len(names) else f"拼板{i-1}"),
            "x": float(tile.x),
            "y": float(tile.y),
            "r": 0.0,
        }
    if len(tiles) >= 1 and len(out) >= 3:
        out[2]["name"] = "拼板1"
        out[2]["x"] = float(tiles[0].x)
        out[2]["y"] = float(tiles[0].y)
    return out


def front_back_pair(placements: list[Placement], pitch_x: float) -> tuple[list[Placement], list[Placement]]:
    """正反拼板：正面原样，反面绕 X 镜像并平移一块板宽。"""
    front = extend_array(placements, PanelSpec())
    back = extend_array(placements, PanelSpec(offset_x=pitch_x, mirror_x=True))
    return front, back
