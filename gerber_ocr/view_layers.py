"""按文件拆开的预览层：坐标层 + 每个 Gerber，可单独上色、开关、叠画。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from .gerber import GerberLayer, _suffix, content_bounds, parse_gerber, path_side, union_bounds
from .render import _is_large_outline, rasterize_layers, _join_draw
from .pad_geom import collect_layer_prims, flash_poly, obround_poly, polygon_poly
from .dxf_io import parse_dxf, rasterize_dxf

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".pdf"}

COORD_KEY = "coord"
COORD_NAME = "坐标层"
COORD_COLOR = (255, 0, 0)
BG = (0, 0, 0)

# GerberVS / gerbv pcbImagePanel: Color.FromArgb(alpha, r, g, b) then RenderLayer
# SourceCopy into a temp bitmap and SourceOver onto the canvas (LibGer.dll).
GERVIEW_ALPHA = 177
GERVIEW_OUTLINE = (115, 115, 222)
GERVIEW_COPPER = (255, 127, 115)
GERVIEW_PASTE = (193, 0, 224)
GERVIEW_SILK = (255, 127, 115)
GERVIEW_MASK = (193, 0, 224)

_PALETTE = [
    GERVIEW_OUTLINE,
    GERVIEW_COPPER,
    GERVIEW_PASTE,
    (248, 248, 255),
    (210, 32, 120),
    (64, 192, 232),
    (232, 196, 74),
    (80, 180, 90),
]

_COMPOSE_ORDER = {
    "outline": 0,
    "copper": 1,
    "unknown": 2,
    "mask": 3,
    "paste": 4,
    "silk": 5,
}


def _role_token(name: str) -> str:
    stem = Path(name).stem
    if "-" in stem:
        return stem.rsplit("-", 1)[-1].strip().lower()
    return ""


def gerview_over_black(rgb: tuple[int, int, int], alpha: int = GERVIEW_ALPHA) -> tuple[int, int, int]:
    """Straight-alpha SourceOver onto black (GerView RenderLayer DrawImage)."""
    a = max(0, min(255, int(alpha)))
    return tuple(int(round(c * a / 255.0)) for c in rgb)


def _src_over(rgb: np.ndarray, mask: np.ndarray, color: tuple[int, int, int], alpha: int) -> None:
    if mask is None or not np.any(mask):
        return
    a = int(alpha)
    if a >= 255:
        rgb[mask] = color
        return
    if a <= 0:
        return
    src = np.array(color, dtype=np.float32)
    dst = rgb[mask].astype(np.float32)
    out = src * (a / 255.0) + dst * (1.0 - a / 255.0)
    rgb[mask] = np.clip(np.round(out), 0, 255).astype(np.uint8)


def color_for_filename(name: str, index: int) -> tuple[int, int, int]:
    kind = view_kind_for(name)
    if kind == "outline":
        return GERVIEW_OUTLINE
    if kind == "copper":
        return GERVIEW_COPPER
    if kind == "silk":
        return GERVIEW_SILK
    if kind == "paste":
        return GERVIEW_PASTE
    if kind == "mask":
        return GERVIEW_MASK
    return _PALETTE[index % len(_PALETTE)]


def view_kind_for(path: str) -> str:
    """GerView layer role. Job prefix 钢网- does not make SY/copper into paste."""
    name = Path(path).name
    low = name.lower()
    parent = Path(path).parent.name.lower()
    blob = low + " " + parent
    ext = _suffix(name)
    token = _role_token(name)
    if ext in ("gko", "gm1") or "profile" in blob or "outline" in blob:
        return "outline"
    if (
        ext in ("gto", "gbo")
        or ext == "sy"
        or token == "sy"
        or "silk" in blob
        or "legend" in blob
        or "丝印" in name
        or low.endswith("sy.gbr")
        or low.endswith("sy.gbx")
        or "-sy." in low
        or "-sy" == token
    ):
        return "silk"
    if (
        ext in ("gtp", "gbp", "gpt", "gpb")
        or token == "tp"
        or "paste" in blob
        or "stencil" in blob
        or "steel" in blob
        or ("tp" in low and "sy" not in low)
    ):
        return "paste"
    if ext in ("gtl", "gbl") or "copper" in blob or "signal" in blob or parent in {"top", "bot", "bottom"}:
        return "copper"
    if ext in ("gts", "gbs") or "mask" in blob or "resist" in blob:
        return "mask"
    if "钢网" in name:
        return "copper"
    if "sy" in low:
        return "silk"
    return "unknown"


def view_kind_from_function(ff: str, fallback: str = "unknown") -> str:
    low = str(ff or "").lower()
    if "paste" in low:
        return "paste"
    if "legend" in low or "silk" in low:
        return "silk"
    if "mask" in low or "resist" in low:
        return "mask"
    if "profile" in low or "outline" in low:
        return "outline"
    if "copper" in low or "signal" in low:
        return "copper"
    return fallback


def layer_display_name(name: str, view_kind: str = "", *, kind: str = "") -> str:
    """SMT-MES _layer_display_name: gtl/gto/gtp role labels."""
    if str(kind or "") == "coord" or str(name or "") == COORD_NAME:
        return COORD_NAME
    ext = _suffix(name)
    by_ext = {
        'gtl': "\u9876\u5c42\u7ebf\u8def",
        'gbl': "\u5e95\u5c42\u7ebf\u8def",
        'gts': "\u9876\u5c42\u963b\u710a",
        'gbs': "\u5e95\u5c42\u963b\u710a",
        'gto': "\u9876\u5c42\u4e1d\u5370",
        'gbo': "\u5e95\u5c42\u4e1d\u5370",
        'gtp': "\u9876\u5c42\u9521\u818f",
        'gbp': "\u5e95\u5c42\u9521\u818f",
        'gpt': "\u9876\u5c42\u9521\u818f(\u8f85)",
        'gpb': "\u5e95\u5c42\u9521\u818f(\u8f85)",
        'gko': "\u677f\u8fb9/\u7981\u5e03",
        'gm1': "\u673a\u68b0\u5c421",
        'gm2': "\u673a\u68b0\u5c422",
        'gm3': "\u673a\u68b0\u5c423",
        'gm4': "\u673a\u68b0\u5c424",
        'gm5': "\u673a\u68b0\u5c425",
        'gm6': "\u673a\u68b0\u5c426",
        'gm7': "\u673a\u68b0\u5c427",
        'gm8': "\u673a\u68b0\u5c428",
        'gm9': "\u673a\u68b0\u5c429",
        'gm10': "\u673a\u68b0\u5c4210",
        'gm11': "\u673a\u68b0\u5c4211",
        'gm12': "\u673a\u68b0\u5c4212",
        'gm13': "\u673a\u68b0\u5c4213",
        'gm14': "\u673a\u68b0\u5c4214",
        'drl': "\u94bb\u5b54",
        'xln': "\u94bb\u5b54",
        'exc': "\u94bb\u5b54",
    }
    if ext in by_ext:
        return by_ext[ext]
    vk = str(view_kind or "").lower()
    by_kind = {
        'paste': "\u710a\u76d8",
        'silk': "\u4e1d\u5370",
        'copper': "\u7ebf\u8def",
        'mask': "\u963b\u710a",
        'outline': "\u677f\u8fb9/\u7981\u5e03",
        "coord": COORD_NAME,
    }
    return by_kind.get(vk, "")


def prefer_pad_layer_name(names: list[str]) -> str:
    """YuHua grab layer: paste/TP 焊盘, else copper. Never silk, mask, outline, coord."""
    paste = ""
    copper = ""
    other = ""
    for raw in names or []:
        name = str(raw or "")
        if not name or name == COORD_NAME:
            continue
        kind = view_kind_for(name)
        if kind in ("silk", "outline", "mask", "coord"):
            continue
        if kind == "paste":
            if not paste:
                paste = name
            continue
        if kind == "copper":
            if not copper:
                copper = name
            continue
        if not other:
            other = name
    return paste or copper or other


def layer_side(layer: ViewLayer) -> str:
    """front / back / both / none from filename (gtl vs gbl, 表面 vs 里面)."""
    if getattr(layer, "kind", "") == "coord":
        return "none"
    if getattr(layer, "view_kind", "") == "outline":
        return "both"
    extra = getattr(layer, "extra", None) or {}
    side = str(extra.get("side") or "")
    if side.upper()[:1] in {"B", "D"}:
        return "back"
    if side.upper()[:1] == "T":
        return "front"
    return path_side(getattr(layer, "path", None) or getattr(layer, "name", "") or "")


def compose_side(layers: list[ViewLayer], side: str, *, negative: bool = False) -> Image.Image:
    picked = []
    for layer in layers or []:
        s = layer_side(layer)
        if s == "none":
            continue
        if s == "both" or s == side:
            picked.append(layer)
    return compose_view(picked, negative=negative)


def raster_kwargs_for(_kind: str) -> dict:
    # GerView draws flashes, regions, and traces on every copper/paste/silk layer.
    return {"skip_large_outlines": False, "draw_strokes": True, "max_stroke_mm": 1e9}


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
    parsed: GerberLayer | None = None
    view_kind: str = "unknown"
    flip_y: bool = False
    count: int = 0
    selectable: bool = True
    positive: bool = True
    offset_x: float = 0.0
    offset_y: float = 0.0
    angle: float = 0.0
    alpha: int = 255

    @property
    def hex_color(self) -> str:
        return _hex(self.color)

    def display_mask(self) -> np.ndarray | None:
        m = self.mask
        if m is None:
            return None
        key = (
            id(m),
            bool(self.flip_x),
            bool(getattr(self, "flip_y", False)),
            bool(self.rot180),
            bool(getattr(self, "positive", True)),
            int(round(float(getattr(self, "offset_x", 0.0) or 0.0))),
            int(round(float(getattr(self, "offset_y", 0.0) or 0.0))),
            round(float(getattr(self, "angle", 0.0) or 0.0), 4),
        )
        cached = getattr(self, "_mask_cache", None)
        if cached is not None and getattr(self, "_mask_cache_key", None) == key:
            return cached
        if self.flip_x:
            m = np.fliplr(m)
        if getattr(self, "flip_y", False):
            m = np.flipud(m)
        if self.rot180:
            m = np.rot90(m, 2)
        m = np.asarray(m, dtype=bool)
        if not getattr(self, "positive", True):
            m = np.logical_not(m)
        ox = int(round(float(getattr(self, "offset_x", 0.0) or 0.0)))
        oy = int(round(float(getattr(self, "offset_y", 0.0) or 0.0)))
        if ox or oy:
            m = np.roll(m, (oy, ox), axis=(0, 1))
        ang = float(getattr(self, "angle", 0.0) or 0.0)
        if abs(ang) > 1e-6:
            img = Image.fromarray((m.astype(np.uint8) * 255))
            img = img.rotate(ang, resample=Image.NEAREST, fillcolor=0)
            m = np.asarray(img) > 127
        self._mask_cache_key = key
        self._mask_cache = m
        return m



def pdf_info(path: str | Path) -> dict:
    """读取页数与 MediaBox，对应演示里的 pdfinfo / 位号图导入。"""
    import re
    import shutil
    import subprocess

    path = Path(path)
    info = {"path": str(path), "pages": 1, "width_pt": 0.0, "height_pt": 0.0, "title": path.name, "error": "无"}
    data = b""
    try:
        data = path.read_bytes()[: 2_000_000]
    except OSError:
        return info
    pages = len(re.findall(rb"/Type\s*/Page(?![sS])", data))
    if pages:
        info["pages"] = pages
    box = re.search(
        rb"/MediaBox\s*\[\s*([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s*\]",
        data,
    )
    if box:
        x0, y0, x1, y1 = (float(x) for x in box.groups())
        info["width_pt"] = abs(x1 - x0)
        info["height_pt"] = abs(y1 - y0)
    bin_name = shutil.which("pdfinfo")
    if bin_name:
        try:
            proc = subprocess.run(
                [bin_name, str(path)], capture_output=True, text=True, timeout=8, check=False
            )
            text = proc.stdout or ""
            for line in text.splitlines():
                low = line.lower()
                if low.startswith("pages:"):
                    try:
                        info["pages"] = int(line.split(":", 1)[1].strip())
                    except ValueError:
                        pass
                elif low.startswith("page size:"):
                    nums = re.findall(r"[0-9.]+", line)
                    if len(nums) >= 2:
                        info["width_pt"] = float(nums[0])
                        info["height_pt"] = float(nums[1])
                elif low.startswith("title:"):
                    info["title"] = line.split(":", 1)[1].strip() or info["title"]
        except (OSError, subprocess.TimeoutExpired):
            pass
    return info


def _pdf_first_page(path: Path, page: int = 1) -> Image.Image:
    try:
        return Image.open(path)
    except Exception:
        pass
    import shutil
    import subprocess
    import tempfile

    tmp = Path(tempfile.mkdtemp())
    stem = tmp / "page"
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        subprocess.run(
            [pdftoppm, "-png", "-f", str(page), "-l", str(page), str(path), str(stem)],
            check=False,
            capture_output=True,
        )
        found = list(tmp.glob("*.png"))
        if found:
            return Image.open(found[0])
    gs = shutil.which("gs") or shutil.which("gswin64c")
    if gs:
        out = tmp / "page.png"
        subprocess.run(
            [gs, "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=png16m", "-r150",
             f"-sOutputFile={out}", f"-dFirstPage={page}", f"-dLastPage={page}", str(path)],
            check=False,
            capture_output=True,
        )
        if out.is_file():
            return Image.open(out)
    raise ValueError("PDF 请先导出为 PNG / JPG")


def mask_from_image(path: str | Path, shape: tuple[int, int] | None = None, page: int = 1) -> np.ndarray:
    path = Path(path)
    if path.suffix.lower() == ".pdf":
        img = _pdf_first_page(path, page=page)
    else:
        img = Image.open(path)
    img = img.convert("L")
    if shape is not None:
        img = img.resize((int(shape[1]), int(shape[0])), Image.NEAREST)
    arr = np.array(img)
    if arr.mean() > 127:
        return arr < 200
    return arr > 40


def add_image_layer(layers: list[ViewLayer], path: str | Path, color=(248, 248, 255), page: int = 1) -> ViewLayer:
    path = Path(path)
    shape = None
    for layer in layers:
        if layer.mask is not None:
            shape = layer.mask.shape
            break
    mask = mask_from_image(path, shape, page=page)
    layer = ViewLayer(
        key=str(path),
        name=path.name,
        kind="gerber",
        color=color,
        visible=True,
        path=str(path),
        mask=mask,
        view_kind="silk",
        count=int(mask.sum()),
        selectable=False,
    )
    layers.append(layer)
    return layer

def build_view_layers(
    files: list[str],
    *,
    dpi: int = 180,
    parsed: dict[str, GerberLayer] | None = None,
    drawings: dict | None = None,
    progress=None,
    pick_dxf=None,
    full_masks: bool = True,
) -> tuple[list[ViewLayer], tuple[float, float, float, float], float]:
    files = [str(f) for f in files]
    parsed = dict(parsed or {})
    drawings = dict(drawings or {})
    gerbers: list[tuple[str, GerberLayer]] = []
    dxfs: list[str] = []
    n = max(len(files), 1)
    for i, path in enumerate(files, start=1):
        if callable(progress):
            progress(i, n, Path(path).name)
        suf = Path(path).suffix.lower()
        if suf in {".dxf", ".dwg"}:
            dxfs.append(path)
            continue
        if suf in IMAGE_SUFFIXES:
            continue
        g = parsed.get(path)
        if g is None:
            g = parse_gerber(path)
            parsed[path] = g
        gerbers.append((path, g))
    layers_g = [g for _, g in gerbers]
    ppm = dpi / 25.4
    if not layers_g and not dxfs:
        coord = ViewLayer(COORD_KEY, COORD_NAME, "coord", COORD_COLOR, visible=False)
        return [coord], (0.0, 0.0, 0.0, 0.0), ppm
    if layers_g:
        try:
            bounds = content_bounds(layers_g)
        except Exception:
            bounds = union_bounds(layers_g)
        origin = bounds
    else:
        bounds = origin = (0.0, 0.0, 1.0, 1.0)
    span = max(bounds[2] - bounds[0], bounds[3] - bounds[1], 1e-6)
    max_edge = 2048.0
    if full_masks and span * (dpi / 25.4) > max_edge:
        dpi = max(24.0, max_edge / span * 25.4)
        ppm = dpi / 25.4
    out: list[ViewLayer] = [
        ViewLayer(COORD_KEY, COORD_NAME, "coord", COORD_COLOR, visible=False),
    ]
    for i, (path, g) in enumerate(gerbers):
        kind = view_kind_from_function(getattr(g, "file_function", ""), view_kind_for(path))
        mask = None
        if full_masks:
            img, origin, ppm = rasterize_layers(
                [g],
                dpi=dpi,
                bounds=bounds,
                bg=0,
                fg=255,
                **raster_kwargs_for(kind),
            )
            mask = np.array(img) > 20
        out.append(
            ViewLayer(
                key=path,
                name=Path(path).name,
                kind="gerber",
                color=color_for_filename(path, i),
                visible=kind != "mask",
                path=path,
                mask=mask,
                parsed=g,
                view_kind=kind,
                count=len(g.flashes) + len(getattr(g, "draws", ()) or ()) + len(g.regions),
                alpha=GERVIEW_ALPHA,
            )
        )
    if dxfs:
        loaded = []
        for path in dxfs:
            try:
                d = drawings.get(path)
                if d is None:
                    d = parse_dxf(path, pick_dxf=pick_dxf)
                    drawings[path] = d
                loaded.append((path, d))
            except Exception:
                continue
        drawings_list = loaded
        if drawings_list and not layers_g:
            bounds = drawings_list[0][1].bounds
            for _p, d in drawings_list[1:]:
                b = d.bounds
                bounds = (min(bounds[0], b[0]), min(bounds[1], b[1]), max(bounds[2], b[2]), max(bounds[3], b[3]))
            origin = bounds
        for i, (path, drawing) in enumerate(drawings_list):
            img, origin, ppm, mask = rasterize_dxf(drawing, dpi=dpi, bounds=origin)
            out.append(
                ViewLayer(
                    key=path,
                    name=Path(path).name,
                    kind="gerber",
                    color=color_for_filename(path, i + len(gerbers)),
                    visible=True,
                    path=path,
                    mask=mask > 20 if mask.ndim == 2 else mask.max(axis=2) > 20,
                    view_kind="silk",
                    count=len(drawing.entities) + len(drawing.texts),
                    alpha=GERVIEW_ALPHA,
                )
            )
    return out, origin, ppm



def stub_board_image(origin, ppm: float, *, max_edge: int = 2048):
    """Coordinate-system bitmap only. Viewport redraws from parsed gerbers."""
    from PIL import Image
    xmin, ymin, xmax, ymax = origin
    span_x = max(float(xmax) - float(xmin), 1e-6)
    span_y = max(float(ymax) - float(ymin), 1e-6)
    w = max(8, int(span_x * float(ppm)) + 1)
    h = max(8, int(span_y * float(ppm)) + 1)
    edge = max(w, h)
    if edge > max_edge:
        scale = max_edge / float(edge)
        ppm = float(ppm) * scale
        w = max(8, int(span_x * ppm) + 1)
        h = max(8, int(span_y * ppm) + 1)
    return Image.new("RGB", (w, h), BG), float(ppm)


def xor_visible_layers(layers: list[ViewLayer]) -> np.ndarray | None:
    """GerView XOR merge of the first two visible gerber masks."""
    from .layer_ops import xor_masks

    masks = []
    for layer in layers or []:
        if layer.kind != "gerber" or not layer.visible:
            continue
        m = layer.display_mask()
        if m is not None:
            masks.append(m)
        if len(masks) >= 2:
            break
    if len(masks) < 2:
        return None
    return xor_masks(masks[0], masks[1])


def compose_xor(layers: list[ViewLayer], *, color=(255, 220, 64)) -> Image.Image:
    masks = [L.display_mask() for L in layers if L.kind == "gerber" and L.visible and L.mask is not None]
    if not masks:
        return Image.new("RGB", (8, 8), BG)
    xor = xor_visible_layers(layers)
    h, w = masks[0].shape
    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    if xor is not None:
        hh = min(h, xor.shape[0])
        ww = min(w, xor.shape[1])
        rgb[:hh, :ww][xor[:hh, :ww]] = color
    return Image.fromarray(rgb, "RGB")


def _paint_layers(layers: list[ViewLayer]) -> list[ViewLayer]:
    gerbers = [L for L in layers if L.kind == "gerber"]
    return sorted(gerbers, key=lambda L: _COMPOSE_ORDER.get(str(L.view_kind or "unknown"), 2))


def compose_view(layers: list[ViewLayer], *, negative: bool = False) -> Image.Image:
    masks = [L.display_mask() for L in layers if L.kind == "gerber" and L.mask is not None]
    if not masks:
        return Image.new("RGB", (8, 8), BG)
    h, w = masks[0].shape
    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    for layer in _paint_layers(layers):
        if not layer.visible:
            continue
        m = layer.display_mask()
        if m is None or m.shape != (h, w):
            continue
        _src_over(rgb, m, layer.color, int(getattr(layer, "alpha", 255)))
    if negative:
        rgb = 255 - rgb
    return Image.fromarray(rgb, "RGB")


def layer_vector_window(layer: ViewLayer) -> bool:
    """True when this gerber can be re-rasterized in a zoom window (no flip/rot/angle)."""
    if layer.kind != "gerber" or not layer.visible:
        return False
    if layer.parsed is None:
        return False
    if layer.flip_x or getattr(layer, "flip_y", False) or layer.rot180:
        return False
    ang = float(getattr(layer, "angle", 0.0) or 0.0)
    return abs(ang) < 1e-6


def _preview_ppm(
    bounds_mm: tuple[float, float, float, float],
    src_px: tuple[int, int, int, int] | None,
    dpi: float,
) -> float:
    if src_px is not None:
        ix0, _iy0, ix1, _iy1 = (int(v) for v in src_px)
        span_x = max(float(bounds_mm[2]) - float(bounds_mm[0]), 1e-9)
        return float(max(ix1 - ix0, 1)) / span_x
    return float(dpi) / 25.4


def _vector_bounds(
    layer: ViewLayer,
    bounds_mm: tuple[float, float, float, float],
    ppm_preview: float,
) -> tuple[float, float, float, float]:
    """offset_x/y are preview-bitmap pixels (display_mask np.roll). Shift the mm window."""
    ox = float(getattr(layer, "offset_x", 0.0) or 0.0)
    oy = float(getattr(layer, "offset_y", 0.0) or 0.0)
    if abs(ox) < 1e-9 and abs(oy) < 1e-9:
        return bounds_mm
    ppm = max(float(ppm_preview), 1e-9)
    ox_mm = ox / ppm
    oy_mm = oy / ppm
    xmin, ymin, xmax, ymax = bounds_mm
    return (xmin - ox_mm, ymin + oy_mm, xmax - ox_mm, ymax + oy_mm)


def _mask_window(
    mask: np.ndarray,
    src_px: tuple[int, int, int, int],
    w: int,
    h: int,
) -> np.ndarray:
    ix0, iy0, ix1, iy1 = (int(v) for v in src_px)
    mh, mw = mask.shape[:2]
    src_w = max(1, ix1 - ix0)
    src_h = max(1, iy1 - iy0)
    tile = np.zeros((src_h, src_w), dtype=bool)
    x0 = max(ix0, 0)
    y0 = max(iy0, 0)
    x1 = min(ix1, mw)
    y1 = min(iy1, mh)
    if x1 > x0 and y1 > y0:
        tile[y0 - iy0 : y1 - iy0, x0 - ix0 : x1 - ix0] = mask[y0:y1, x0:x1]
    if tile.shape == (h, w):
        return tile
    img = Image.fromarray(tile.astype(np.uint8) * 255)
    img = img.resize((w, h), Image.NEAREST)
    return np.asarray(img) > 127


def compose_window(
    layers: list[ViewLayer],
    bounds_mm: tuple[float, float, float, float],
    dpi: float,
    *,
    negative: bool = False,
    src_px: tuple[int, int, int, int] | None = None,
    size: tuple[int, int] | None = None,
    fast: bool = False,
) -> Image.Image:
    """smt-mes redraw: Image.new(W,H) then primitives at current px/mm.

    fast=True is the 16ms wheel/drag LOD (skip tiny flashes/strokes).
    """
    visible = [L for L in layers if L.kind == "gerber" and L.visible]
    if not visible:
        if size is not None:
            return Image.new("RGB", (max(1, int(size[0])), max(1, int(size[1]))), BG)
        return Image.new("RGB", (8, 8), BG)
    if not any(L.parsed is not None or L.mask is not None for L in visible):
        if size is not None:
            return Image.new("RGB", (max(1, int(size[0])), max(1, int(size[1]))), BG)
        return Image.new("RGB", (8, 8), BG)
    ppm = float(dpi) / 25.4
    xmin, ymin, xmax, ymax = bounds_mm
    ppm_preview = _preview_ppm(bounds_mm, src_px, dpi)
    if size is not None:
        w = max(1, int(size[0]))
        h = max(1, int(size[1]))
    else:
        w = max(8, int(round((xmax - xmin) * ppm)))
        h = max(8, int(round((ymax - ymin) * ppm)))
    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    for layer in _paint_layers(layers):
        if not layer.visible:
            continue
        if layer_vector_window(layer):
            kw = dict(raster_kwargs_for(layer.view_kind))
            kw["skip_large_outlines"] = False
            kw["draw_strokes"] = True
            kw["max_stroke_mm"] = 1e9
            kw["fast"] = bool(fast)
            img, _, _ = rasterize_layers(
                [layer.parsed],
                dpi=float(dpi),
                pad_mm=0.0,
                bounds=_vector_bounds(layer, bounds_mm, ppm_preview),
                bg=0,
                fg=255,
                size=(w, h),
                **kw,
            )
            gray = np.array(img)
            if gray.shape != (h, w):
                # smt-mes Image.new(W,H) is exact. Never NN-upsample a vector raster.
                canvas = Image.new("L", (w, h), 0)
                canvas.paste(img, (0, 0))
                gray = np.array(canvas)
            m = gray > 20
            if not getattr(layer, "positive", True):
                m = np.logical_not(m)
        else:
            mask = layer.display_mask()
            if mask is None:
                continue
            crop_px = src_px
            if crop_px is None:
                crop_px = (0, 0, int(mask.shape[1]), int(mask.shape[0]))
            m = _mask_window(mask, crop_px, w, h)
        if m.shape != (h, w):
            continue
        _src_over(rgb, m, layer.color, int(getattr(layer, "alpha", 255)))
    if negative:
        rgb = 255 - rgb
    return Image.fromarray(rgb, "RGB")


def gerview_geom_text(layers: list[ViewLayer]) -> str:
    """Sidecar for pcbImagePanel GerberDraw: flashes/regions/strokes, GerberVS colors."""
    lines: list[str] = []
    for layer in _paint_layers(layers):
        parsed = getattr(layer, "parsed", None)
        if parsed is None:
            continue
        prims = _geom_prim_lines(parsed)
        r, g, b = layer.color
        alpha = int(getattr(layer, "alpha", GERVIEW_ALPHA) or GERVIEW_ALPHA)
        vis = 1 if layer.visible else 0
        name = str(layer.name or "").replace("\t", " ").replace("\n", " ")
        lines.append(
            "L\t{0}\t{1}\t{2}\t{3}\t{4}\t{5}\t{6}".format(name, r, g, b, alpha, vis, len(prims))
        )
        lines.extend(prims)
    return "\n".join(lines) + ("\n" if lines else "")


def _geom_prim_lines(layer: GerberLayer) -> list[str]:
    """C/R ellipse+rect, P polygons (O/macro/region), S round-cap strokes. ~ = clear."""
    lines: list[str] = []
    dark_regions = []
    clear_regions = []
    for region in getattr(layer, "regions", ()) or ():
        pts = getattr(region, "points", None) or ()
        if len(pts) < 3:
            continue
        if str(getattr(region, "polarity", "D") or "D") == "C":
            clear_regions.append(region)
        else:
            dark_regions.append(region)
    for region in dark_regions + clear_regions:
        pts = region.points
        clear = "1" if str(region.polarity) == "C" else "0"
        coords = "\t".join("{0:.5f}\t{1:.5f}".format(float(p[0]), float(p[1])) for p in pts)
        lines.append("P\t{0}\t{1}\t{2}".format(clear, len(pts), coords))
    for flash in getattr(layer, "flashes", ()) or ():
        lines.append(_geom_flash_line(flash))
    draws = list(getattr(layer, "draws", ()) or ())
    i = 0
    n = len(draws)
    while i < n:
        s0 = draws[i]
        chain = [s0]
        j = i + 1
        while j < n and _join_draw(chain[-1], draws[j]):
            chain.append(draws[j])
            j += 1
        i = j
        clear = "1" if str(getattr(s0, "polarity", "D") or "D") == "C" else "0"
        width = abs(float(s0.width))
        pts = [(float(s0.x0), float(s0.y0))]
        pts.extend((float(s.x1), float(s.y1)) for s in chain)
        coords = "\t".join("{0:.5f}\t{1:.5f}".format(x, y) for x, y in pts)
        lines.append("S\t{0}\t{1}\t{2:.5f}\t{3}".format(clear, len(pts), width, coords))
    return lines


def _geom_flash_line(flash) -> str:
    outline = getattr(flash, "outline", ()) or ()
    x = float(flash.x)
    y = float(flash.y)
    if len(outline) >= 3:
        pts = [(x + float(dx), y + float(dy)) for dx, dy in outline]
        coords = "\t".join("{0:.5f}\t{1:.5f}".format(px, py) for px, py in pts)
        return "P\t0\t{0}\t{1}".format(len(pts), coords)
    kind = str(getattr(flash, "kind", "C") or "C").upper()
    w = float(getattr(flash, "width", 0.0) or 0.0)
    h = float(getattr(flash, "height", 0.0) or w)
    if kind == "C":
        rad = max(w, h, 0.0) * 0.5
        return "C\t0\t{0:.5f}\t{1:.5f}\t{2:.5f}".format(x, y, rad)
    if kind == "R":
        return "R\t0\t{0:.5f}\t{1:.5f}\t{2:.5f}\t{3:.5f}".format(x, y, w, h)
    if kind == "O":
        pts = obround_poly(x, y, w, h)
        coords = "\t".join("{0:.5f}\t{1:.5f}".format(px, py) for px, py in pts)
        return "P\t0\t{0}\t{1}".format(len(pts), coords)
    if kind == "P":
        n = 6
        hv = abs(h)
        if 3 <= hv <= 24 and abs(hv - round(hv)) < 1e-6:
            n = int(round(hv))
        pts = polygon_poly(x, y, max(abs(w), 0.05), n)
        coords = "\t".join("{0:.5f}\t{1:.5f}".format(px, py) for px, py in pts)
        return "P\t0\t{0}\t{1}".format(len(pts), coords)
    return "R\t0\t{0:.5f}\t{1:.5f}\t{2:.5f}\t{3:.5f}".format(x, y, w, h)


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


def _dedupe_ring(pts: list[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    return tuple(pts)


def _shapes_from_gerber(layer: GerberLayer) -> list[tuple[float, float, tuple[tuple[float, float], ...]]]:
    out: list[tuple[float, float, tuple[tuple[float, float], ...]]] = []
    for prim in collect_layer_prims(layer):
        if prim.kind in ("flash", "poly") and len(prim.poly) >= 3:
            out.append((prim.x, prim.y, prim.poly))
    return out


def collect_pad_shapes(layers: list[ViewLayer]) -> list[tuple[float, float, tuple[tuple[float, float], ...]]]:
    """焊盘真实轮廓（旋转矩形/开坣），供白框贴边。优先铜皮/锡膝，其次阻焊。"""
    for want in (("paste", "copper"), ("mask",)):
        acc: list[tuple[float, float, tuple[tuple[float, float], ...]]] = []
        for layer in layers:
            if layer.kind != "gerber" or layer.parsed is None:
                continue
            if layer.view_kind not in want:
                continue
            acc.extend(_shapes_from_gerber(layer.parsed))
        if acc:
            return acc
    return []
