"""丝印位号 OCR：笔画栅格 + RapidOCR / Tesseract，抽出标准位号。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .gerber import GerberLayer, content_bounds
from .render import rasterize_layers

REFDES_TOKEN_RE = re.compile(
    r"(?:NTC|LED|FID|TP|EC|RX|CX|RS|RL|LF|FB|SW|CN|IC|ZD|[RCULDQJFYTPXKSMB])"
    r"\d{1,4}(?:[A-Z]\d?)?",
    re.I,
)
REFDES_RE = re.compile(
    r"^(?:NTC|LED|FID|TP|EC|RX|CX|RS|RL|LF|FB|SW|CN|IC|ZD|[RCULDQJFYTPXKSMB])"
    r"\d{1,5}(?:[A-Z]\d?)?$"
)
PREFIXES = (
    "NTC",
    "LED",
    "FID",
    "TP",
    "EC",
    "RX",
    "CX",
    "RS",
    "RL",
    "LF",
    "FB",
    "SW",
    "CN",
    "IC",
    "ZD",
    "R",
    "C",
    "U",
    "L",
    "D",
    "Q",
    "J",
    "F",
    "Y",
    "T",
    "P",
    "X",
    "K",
    "S",
    "M",
    "B",
)

_JUNK_RE = re.compile(
    r"(?:\d{6,}|94V|V-\d|GND|MAIN|HYPHEN|VERSION|REV)",
    re.I,
)

_TEMPLATE_CACHE: dict[str, np.ndarray] | None = None
_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
]


@dataclass
class OcrHit:
    text: str
    x: float
    y: float
    width: float
    height: float
    score: float
    rotation: float
    source: str


def extract_refdes_tokens(raw: str) -> list[str]:
    """从 OCR 原文里拆出全部位号，兼容粘连（R33CC29C → R33C, C29C）。"""
    s = (raw or "").upper()
    s = s.replace(" ", "").replace("\n", "")
    s = re.sub(r"[^A-Z0-9]", "", s)
    if not s or _JUNK_RE.search(s) and not REFDES_TOKEN_RE.search(s):
        pass
    found: list[str] = []
    i = 0
    while i < len(s):
        m = REFDES_TOKEN_RE.match(s, i)
        if m:
            tok = m.group(0)
            nrm = normalize_refdes(tok)
            if nrm and REFDES_RE.match(nrm):
                found.append(nrm)
            i = m.end()
            continue
        i += 1
    return found


def normalize_refdes(raw: str) -> str:
    s = (raw or "").upper()
    s = s.replace(" ", "").replace("\n", "")
    s = re.sub(r"[^A-Z0-9]", "", s)
    if not s:
        return ""
    # 首位数字常见成字母
    if s[0].isdigit():
        back = {"0": "C", "1": "L", "2": "Z", "5": "S", "8": "B", "6": "G"}
        if s[0] in back:
            s = back[s[0]] + s[1:]
        else:
            return ""
    m = re.match(r"^([A-Z]{1,3})(\d{1,5})([A-Z]?\d?)$", s)
    if not m:
        # 数字段里的 O/I 再试一次
        s2 = s[0] + s[1:].replace("O", "0").replace("I", "1").replace("Q", "0")
        m = re.match(r"^([A-Z]{1,3})(\d{1,5})([A-Z]?\d?)$", s2)
        if not m:
            return s if REFDES_RE.match(s) else ""
    prefix, digits, suffix = m.group(1), m.group(2), m.group(3)
    # 只在数字段替换混淆，后缀字母（S/T/C/L 表示拼板面别）原样保留
    out = prefix + digits + suffix
    if REFDES_RE.match(out):
        return out
    if re.match(r"^[A-Z]{1,3}\d+(?:[A-Z]\d?)?$", out):
        return out
    return out if len(out) >= 2 else ""


def _load_fonts() -> list[ImageFont.FreeTypeFont]:
    fonts = []
    for p in _FONT_CANDIDATES:
        if Path(p).is_file():
            try:
                fonts.append(ImageFont.truetype(p, 64))
            except OSError:
                continue
    return fonts


def _pad_square(bin_img: np.ndarray, size: int = 64) -> np.ndarray:
    h, w = bin_img.shape[:2]
    if h == 0 or w == 0:
        return np.zeros((size, size), np.uint8)
    scale = (size - 8) / max(h, w)
    nh, nw = max(1, int(h * scale)), max(1, int(w * scale))
    resized = cv2.resize(bin_img, (nw, nh), interpolation=cv2.INTER_NEAREST)
    canvas = np.zeros((size, size), np.uint8)
    y0 = (size - nh) // 2
    x0 = (size - nw) // 2
    canvas[y0 : y0 + nh, x0 : x0 + nw] = resized
    return canvas


def _build_templates() -> dict[str, np.ndarray]:
    global _TEMPLATE_CACHE
    if _TEMPLATE_CACHE is not None:
        return _TEMPLATE_CACHE
    fonts = _load_fonts()
    charset = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789"
    templates: dict[str, np.ndarray] = {}
    for ch in charset:
        acc = []
        for font in fonts or [ImageFont.load_default()]:
            img = Image.new("L", (80, 80), 0)
            dr = ImageDraw.Draw(img)
            dr.text((8, 4), ch, fill=255, font=font)
            arr = np.array(img)
            if arr.max() == 0:
                continue
            ys, xs = np.where(arr > 0)
            crop = arr[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
            k = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
            crop = cv2.dilate(crop, k, iterations=1)
            acc.append(_pad_square(crop))
        if acc:
            templates[ch] = (np.mean(acc, axis=0) > 40).astype(np.uint8) * 255
    _TEMPLATE_CACHE = templates
    return templates


def match_char(bin_img: np.ndarray) -> tuple[str, float]:
    templates = _build_templates()
    if bin_img.max() == 0:
        return "", 0.0
    h, w = bin_img.shape[:2]
    aspect = w / max(h, 1)
    target = _pad_square(bin_img)
    best_ch, best_s = "", -1.0
    for rot in (0, 1, 2, 3):
        img = np.rot90(target, rot)
        rot_aspect = aspect if rot % 2 == 0 else 1 / max(aspect, 1e-6)
        for ch, tmpl in templates.items():
            res = cv2.matchTemplate(img, tmpl, cv2.TM_CCOEFF_NORMED)
            s = float(res.max())
            if ch in "1I" and rot_aspect < 0.45:
                s += 0.08
            if ch in "CUOD0" and 0.55 <= rot_aspect <= 1.3:
                s += 0.05
            if ch == "R" and 0.55 <= rot_aspect <= 1.1:
                s += 0.08
            if s > best_s:
                best_s, best_ch = s, ch
    return best_ch, best_s


_RAPID = None


def _rapidocr():
    global _RAPID
    if _RAPID is False:
        return None
    if _RAPID is None:
        try:
            from rapidocr_onnxruntime import RapidOCR

            _RAPID = RapidOCR()
        except Exception:
            _RAPID = False
            return None
    return _RAPID


def _px_to_mm(
    px: float,
    py: float,
    origin: tuple[float, float, float, float],
    ppm: float,
    height: int,
) -> tuple[float, float]:
    xmin, ymin, _, _ = origin
    x = xmin + px / ppm
    y = ymin + (height - 1 - py) / ppm
    return x, y


def _tiles(h: int, w: int, size: int = 1600, overlap: int = 180) -> list[tuple[int, int, int, int]]:
    if h <= size + 80 and w <= size + 80:
        return [(0, 0, w, h)]
    out = []
    y = 0
    while y < h:
        x = 0
        y1 = min(h, y + size)
        while x < w:
            x1 = min(w, x + size)
            out.append((x, y, x1, y1))
            if x1 >= w:
                break
            x += size - overlap
        if y1 >= h:
            break
        y += size - overlap
    return out


def _rapid_detect(img_bgr: np.ndarray) -> list[tuple[str, float, list]]:
    ocr = _rapidocr()
    if ocr is None:
        return []
    try:
        rec, _ = ocr(img_bgr, use_det=True, use_cls=True, use_rec=True)
    except Exception:
        return []
    if not rec:
        return []
    out = []
    for item in rec:
        if not item:
            continue
        box, text, score = item[0], item[1], float(item[2])
        if not text:
            continue
        out.append((str(text), score, box))
    return out


def _choose_dpi(bounds: tuple[float, float, float, float], target_px: int = 3400) -> int:
    w = max(bounds[2] - bounds[0], 1.0)
    h = max(bounds[3] - bounds[1], 1.0)
    mm = max(w, h)
    dpi = int(target_px * 25.4 / mm)
    return max(240, min(480, dpi))


def ocr_silk_layer(
    silk: GerberLayer,
    *,
    dpi: int | None = None,
    max_words: int = 4000,
) -> list[OcrHit]:
    bounds = content_bounds([silk])
    if dpi is None:
        dpi = _choose_dpi(bounds)
    skip_fill = len(getattr(silk, "draws", []) or []) > 800
    img, origin, ppm = rasterize_layers(
        [silk],
        dpi=dpi,
        bounds=bounds,
        skip_large_outlines=True,
        skip_filled_regions=skip_fill,
        draw_strokes=True,
        bg=0,
        fg=255,
    )
    arr = np.array(img)
    h, w = arr.shape[:2]
    hits: list[OcrHit] = []
    seen: set[tuple] = set()
    for x0, y0, x1, y1 in _tiles(h, w):
        crop = arr[y0:y1, x0:x1]
        if crop.max() == 0:
            continue
        # RapidOCR 在白底黑字上更稳
        gray = 255 - crop
        bgr = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        for text, score, box in _rapid_detect(bgr):
            xs = [p[0] + x0 for p in box]
            ys = [p[1] + y0 for p in box]
            cx_px = sum(xs) / len(xs)
            cy_px = sum(ys) / len(ys)
            bw = max(xs) - min(xs)
            bh = max(ys) - min(ys)
            mx, my = _px_to_mm(cx_px, cy_px, origin, ppm, h)
            tokens = extract_refdes_tokens(text)
            if not tokens:
                continue
            n = len(tokens)
            for i, tok in enumerate(tokens):
                dx = (i - (n - 1) / 2.0) * (bw / max(n, 1)) / ppm
                key = (tok, round(mx + dx, 2), round(my, 2))
                if key in seen:
                    continue
                seen.add(key)
                hits.append(
                    OcrHit(
                        text=tok,
                        x=mx + dx,
                        y=my,
                        width=max(bw / ppm / n, 0.8),
                        height=max(bh / ppm, 0.6),
                        score=score,
                        rotation=0.0,
                        source="silk-ocr",
                    )
                )
                if len(hits) >= max_words:
                    return hits
    return hits


def ocr_component_rois(
    silk: GerberLayer,
    components,
    *,
    dpi: int = 400,
    radius_mm: float = 4.2,
) -> list[OcrHit]:
    """围绕元件中心裁剪丝印（含笔画）做 OCR。"""
    img, origin, ppm = rasterize_layers(
        [silk],
        dpi=dpi,
        skip_large_outlines=True,
        draw_strokes=True,
        bg=0,
        fg=255,
    )
    arr = np.array(img)
    h, w = arr.shape[:2]
    xmin, ymin, _, _ = origin
    hits: list[OcrHit] = []
    for comp in components:
        px0 = int((comp.x - radius_mm - xmin) * ppm)
        px1 = int((comp.x + radius_mm - xmin) * ppm)
        py1 = int(h - 1 - (comp.y - radius_mm - ymin) * ppm)
        py0 = int(h - 1 - (comp.y + radius_mm - ymin) * ppm)
        px0, px1 = max(0, min(px0, px1)), min(w, max(px0, px1))
        py0, py1 = max(0, min(py0, py1)), min(h, max(py0, py1))
        if px1 - px0 < 8 or py1 - py0 < 8:
            continue
        crop = arr[py0:py1, px0:px1]
        if crop.max() == 0:
            continue
        gray = 255 - crop
        bgr = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        best = None
        for text, score, box in _rapid_detect(bgr):
            tokens = extract_refdes_tokens(text)
            for tok in tokens:
                if best is None or score > best[1]:
                    best = (tok, score)
        if not best:
            continue
        hits.append(
            OcrHit(
                text=best[0],
                x=comp.x,
                y=comp.y,
                width=radius_mm * 2,
                height=radius_mm * 2,
                score=best[1],
                rotation=0.0,
                source="roi-ocr",
            )
        )
    return hits


def extract_char_boxes(silk: GerberLayer) -> list[tuple[float, float, float, float]]:
    boxes = []
    for r in silk.regions:
        if r.polarity != "D":
            continue
        mx, mn = max(r.width, r.height), min(r.width, r.height)
        if 0.45 <= mx <= 2.2 and mn >= 0.08:
            x0, y0, x1, y1 = r.bbox
            boxes.append((x0, y0, x1, y1))
    return boxes
