"""按文件拆开的预览层：坐标层 + 每个 Gerber，可单独上色、开关、叠画。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from .gerber import GerberLayer, _suffix, content_bounds, parse_gerber, union_bounds
from .render import rasterize_layers

COORD_KEY = "coord"
COORD_NAME = "坐标层"
COORD_COLOR = (122, 72, 42)
BG = (0, 0, 0)

_PALETTE = [
    (186, 176, 230),
    (224, 128, 112),
    (168, 72, 186),
    (248, 248, 255),
    (210, 32, 120),
    (64, 192, 232),
    (232, 196, 74),
    (80, 180, 90),
]


def color_for_filename(name: str, index: int) -> tuple[int, int, int]:
    low = Path(name).name.lower()
    ext = _suffix(name)
    if ext in ("gko", "gm1"):
        return _PALETTE[0]
    if ext in ("gtl", "gbl"):
        return _PALETTE[1]
    if ext in ("gts", "gbs"):
        return _PALETTE[2]
    if ext in ("gto", "gbo") or "sy" in low or "silk" in low:
        return _PALETTE[3]
    if ext in ("gtp", "gbp") or ("tp" in low and "sy" not in low) or "paste" in low:
        return _PALETTE[4]
    return _PALETTE[index % len(_PALETTE)]


def _hex(color: tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % color


@dataclass
class ViewLayer:
    key: str
    name: str
    kind: str
    color: tuple[int, int, int]
    visible: bool = True
    path: str | None = None
    mask: np.ndarray | None = None
    flip_x: bool = False
    rot180: bool = False

    @property
    def hex_color(self) -> str:
        return _hex(self.color)

    def display_mask(self) -> np.ndarray | None:
        m = self.mask
        if m is None:
            return None
        if self.flip_x:
            m = np.fliplr(m)
        if self.rot180:
            m = np.rot90(m, 2)
        return m


def build_view_layers(
    files: list[str],
    *,
    dpi: int = 180,
    parsed: dict[str, GerberLayer] | None = None,
) -> tuple[list[ViewLayer], tuple[float, float, float, float], float]:
    files = [str(f) for f in files]
    parsed = dict(parsed or {})
    gerbers: list[tuple[str, GerberLayer]] = []
    for path in files:
        g = parsed.get(path)
        if g is None:
            g = parse_gerber(path)
            parsed[path] = g
        gerbers.append((path, g))
    layers_g = [g for _, g in gerbers]
    ppm = dpi / 25.4
    if not layers_g:
        coord = ViewLayer(COORD_KEY, COORD_NAME, "coord", COORD_COLOR, visible=False)
        return [coord], (0.0, 0.0, 0.0, 0.0), ppm
    try:
        bounds = content_bounds(layers_g)
    except Exception:
        bounds = union_bounds(layers_g)
    origin = bounds
    out: list[ViewLayer] = [
        ViewLayer(COORD_KEY, COORD_NAME, "coord", COORD_COLOR, visible=False),
    ]
    for i, (path, g) in enumerate(gerbers):
        img, origin, ppm = rasterize_layers(
            [g],
            dpi=dpi,
            bounds=bounds,
            bg=0,
            fg=255,
            skip_large_outlines=False,
            draw_strokes=True,
            max_stroke_mm=1e9,
        )
        out.append(
            ViewLayer(
                key=path,
                name=Path(path).name,
                kind="gerber",
                color=color_for_filename(path, i),
                visible=True,
                path=path,
                mask=np.array(img) > 20,
            )
        )
    return out, origin, ppm


def compose_view(layers: list[ViewLayer], *, negative: bool = False) -> Image.Image:
    masks = [L.display_mask() for L in layers if L.kind == "gerber" and L.mask is not None]
    if not masks:
        return Image.new("RGB", (8, 8), BG)
    h, w = masks[0].shape
    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    for layer in reversed(layers):
        if layer.kind != "gerber" or not layer.visible:
            continue
        m = layer.display_mask()
        if m is None or m.shape != (h, w):
            continue
        rgb[m] = layer.color
    if negative:
        rgb = 255 - rgb
    return Image.fromarray(rgb, "RGB")


def gerber_union_mask(layers: list[ViewLayer]) -> np.ndarray:
    masks = [L.display_mask() for L in layers if L.kind == "gerber" and L.visible]
    masks = [m for m in masks if m is not None]
    if not masks:
        return np.zeros((8, 8), dtype=bool)
    acc = np.zeros(masks[0].shape, dtype=bool)
    for m in masks:
        if m.shape == acc.shape:
            acc |= m
    return acc
