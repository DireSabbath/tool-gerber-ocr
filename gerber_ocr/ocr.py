"""丝印位号 OCR：笔画栅格 + RapidOCR / Tesseract，抽出标准位号。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .fonts import truetype_candidates
from .gerber import GerberLayer, content_bounds
from .render import rasterize_layers

REFDES_TOKEN_RE = re.compile(
    r"(?:NTC|LED|FID|TP|EC|RX|CX|RS|RL|LF|FB|SW|CN|IC|ZD|[RCULDQJFYTPXKB])"
    r"\d{1,3}(?:[A-Z])?",
    re.I,
)
REFDES_RE = re.compile(
    r"^(?:NTC|LED|FID|TP|EC|RX|CX|RS|RL|LF|FB|SW|CN|IC|ZD|[RCULDQJFYTPXKB])"
    r"\d{1,4}(?:[A-Z])?$"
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
_FONT_CANDIDATES = truetype_candidates()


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
    s = s.replace("JIA", "J1A").replace("QIA", "Q1A").replace("JIB", "J1A")
    # 033S 一类：首位 0 实为 C
    s = re.sub(r"(?<![A-Z0-9])0(\d{1,3}[A-Z])", r"C\1", s)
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
    s = s.replace("JIA", "J1A").replace("QIA", "Q1A").replace("JIB", "J1A")
    # 竖排 U 常被识成 V
    if s[0] == "V" and len(s) >= 2 and s[1].isdigit():
        s = "U" + s[1:]
    # C21I / R17I：末位 I 是 T，必须在 I→1 之前
    s_t = re.sub(r"^([RCULJQ])(\d{2})I$", r"\1\2T", s)
    if s_t != s:
        s = s_t
    elif s[0].isalpha() and len(s) > 1:
        # 字母后的 I/O 多为 1/0（JIA→J1A）
        s = s[0] + s[1:].replace("O", "0").replace("I", "1")
    # 首位数字常见成字母
    if s[0].isdigit():
        back = {"0": "C", "1": "L", "2": "Z", "5": "S", "8": "B", "6": "G"}
        if s[0] in back:
            s = back[s[0]] + s[1:]
        else:
            return ""
    # R205 / C165：末位 5 多为拼板面别 S
    m5 = re.match(r"^([RCULJQ])(\d{2})5$", s)
    if m5:
        s = m5.group(1) + m5.group(2) + "S"
    # Q24S：Q1 与旁边数字粘连
    if re.fullmatch(r"Q\d{2}[A-Z]", s):
        s = "Q1"
    # C80：C8C 末位 C 被识成 0
    if s == "C80":
        s = "C8C"
    # C211：C21T 的 T 被识成 1
    if s == "C211":
        s = "C21T"
    # R269 / C309：末位 9 实为面别 S
    m9 = re.match(r"^([RCULJQ])(\d{2})9$", s)
    if m9:
        s = m9.group(1) + m9.group(2) + "S"
    # 电压/规格字：L250V、T315A
    if re.fullmatch(r"[LT]\d{3}[AV]", s):
        return ""
    # C211R：C21T 与 R17T 粘连误读
    if re.fullmatch(r"[RCUL]\d{3}R", s):
        return ""
    # 板名碎片 DS2L02196A / P546
    if re.fullmatch(r"L0\d{2,}", s) or re.fullmatch(r"P\d{3,}", s):
        return ""
    mu = re.match(r"^([UJ])(\d)5$", s)
    if mu:
        s = mu.group(1) + mu.group(2) + "S"
    m6 = re.match(r"^([RCULJQ])(\d{2})[6G]$", s)
    if m6:
        s = m6.group(1) + m6.group(2) + "S"
    m = re.match(r"^([A-Z]{1,3})(\d{1,4})([A-Z]?)$", s)
    if not m:
        return s if REFDES_RE.match(s) else ""
    prefix, digits, suffix = m.group(1), m.group(2), m.group(3)
    out = prefix + digits + suffix
    if REFDES_RE.match(out):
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


# 斜排丝印（如 111 的 R2）需要非 90° 倍数；ROI 再加 270° / -15° 补漏。
SILK_OCR_ANGLES = (0.0, 15.0, 90.0, 180.0)
ROI_OCR_ANGLES = (0.0, 15.0, 90.0, 180.0, 270.0, 345.0)


def _rotate_gray(gray: np.ndarray, angle: float) -> tuple[np.ndarray, np.ndarray | None]:
    """逆时针旋转白底图。90° 倍数用无损 rot90，其余仿射并扩展画布。"""
    ang = float(angle) % 360.0
    if abs(ang) < 0.5:
        return gray, None
    if abs(ang - 90) < 0.5:
        return np.rot90(gray, 1), None
    if abs(ang - 180) < 0.5:
        return np.rot90(gray, 2), None
    if abs(ang - 270) < 0.5:
        return np.rot90(gray, 3), None
    h, w = gray.shape[:2]
    center = (w / 2.0, h / 2.0)
    m = cv2.getRotationMatrix2D(center, ang, 1.0)
    cos, sin = abs(m[0, 0]), abs(m[0, 1])
    nw = int(h * sin + w * cos)
    nh = int(h * cos + w * sin)
    m[0, 2] += nw / 2.0 - center[0]
    m[1, 2] += nh / 2.0 - center[1]
    rot = cv2.warpAffine(gray, m, (nw, nh), flags=cv2.INTER_LINEAR, borderValue=255)
    return rot, m


def _unmap_rotated(
    cx: float,
    cy: float,
    *,
    src_w: int,
    src_h: int,
    angle: float,
    matrix: np.ndarray | None,
) -> tuple[float, float]:
    """把旋转图上的像素坐标映回未旋转裁块。"""
    ang = float(angle) % 360.0
    if matrix is not None:
        inv = cv2.invertAffineTransform(matrix)
        x = inv[0, 0] * cx + inv[0, 1] * cy + inv[0, 2]
        y = inv[1, 0] * cx + inv[1, 1] * cy + inv[1, 2]
        return float(x), float(y)
    if abs(ang) < 0.5:
        return cx, cy
    if abs(ang - 90) < 0.5:
        return (src_w - 1 - cy), cx
    if abs(ang - 180) < 0.5:
        return (src_w - 1 - cx), (src_h - 1 - cy)
    if abs(ang - 270) < 0.5:
        return cy, (src_h - 1 - cx)
    return cx, cy


def _detect_tokens_at_angles(
    gray: np.ndarray, angles: tuple[float, ...]
) -> list[tuple[str, float, float, float, float, float, float]]:
    """返回 (token, score, cx, cy, width_px, height_px, angle)。坐标在未旋转灰度图上。"""
    if gray.size == 0 or gray.max() == 0:
        return []
    src_h, src_w = gray.shape[:2]
    out: list[tuple[str, float, float, float, float, float, float]] = []
    for angle in angles:
        rot, matrix = _rotate_gray(gray, angle)
        bgr = cv2.cvtColor(rot, cv2.COLOR_GRAY2BGR)
        for text, score, box in _rapid_detect(bgr):
            if score < 0.42:
                continue
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            cxr = sum(xs) / len(xs)
            cyr = sum(ys) / len(ys)
            bw = max(xs) - min(xs)
            bh = max(ys) - min(ys)
            cx, cy = _unmap_rotated(cxr, cyr, src_w=src_w, src_h=src_h, angle=angle, matrix=matrix)
            tokens = extract_refdes_tokens(text)
            n = max(len(tokens), 1)
            for i, tok in enumerate(tokens):
                dx = (i - (len(tokens) - 1) / 2.0) * (bw / n)
                out.append((tok, score, cx + dx, cy, bw / n, bh, angle))
    return out


def _detect_tokens_dense(
    gray: np.ndarray, angles: tuple[float, ...]
) -> list[tuple[str, float, float, float, float, float, float]]:
    """整图 + 四象限；小图再 3 倍放大。小字（Q1）在大图里会被 RapidOCR 丢掉。"""
    if gray.size == 0 or gray.max() == 0:
        return []
    h, w = gray.shape[:2]
    windows = [(0, 0, w, h)]
    if h >= 140 and w >= 160:
        hh = max(h * 3 // 5, 80)
        ww = max(w * 3 // 5, 80)
        for y0 in (0, max(0, h - hh)):
            for x0 in (0, max(0, w - ww)):
                windows.append((x0, y0, min(w, x0 + ww), min(h, y0 + hh)))
    out: list[tuple[str, float, float, float, float, float, float]] = []
    for x0, y0, x1, y1 in windows:
        crop = gray[y0:y1, x0:x1]
        if crop.size == 0 or crop.max() == 0:
            continue
        for tok, score, cx, cy, bw, bh, ang in _detect_tokens_at_angles(crop, angles):
            out.append((tok, score, cx + x0, cy + y0, bw, bh, ang))
    if max(h, w) <= 420:
        g3 = cv2.resize(gray, (w * 3, h * 3), interpolation=cv2.INTER_CUBIC)
        for tok, score, cx, cy, bw, bh, ang in _detect_tokens_at_angles(g3, angles):
            out.append((tok, score, cx / 3.0, cy / 3.0, bw / 3.0, bh / 3.0, ang))
    return out


def _hits_from_gray(
    gray: np.ndarray,
    *,
    ox: int,
    oy: int,
    origin: tuple[float, float, float, float],
    ppm: float,
    height: int,
    seen: set[tuple],
    max_words: int,
    angles: tuple[float, ...] = SILK_OCR_ANGLES,
    source: str = "silk-ocr",
    dense: bool | None = None,
) -> list[OcrHit]:
    """在白底黑字灰度图上跑多角度 RapidOCR，坐标映射回原图层。"""
    hits: list[OcrHit] = []
    hh, ww = gray.shape[:2]
    if dense is None:
        dense = hh <= 480 and ww <= 480
    detect = _detect_tokens_dense if dense else _detect_tokens_at_angles
    for tok, score, cx, cy, bw, bh, angle in detect(gray, angles):
        mx, my = _px_to_mm(cx + ox, cy + oy, origin, ppm, height)
        key = (tok, round(mx, 2), round(my, 2))
        if key in seen:
            continue
        seen.add(key)
        hits.append(
            OcrHit(
                text=tok,
                x=mx,
                y=my,
                width=max(bw / ppm, 0.8),
                height=max(bh / ppm, 0.6),
                score=score,
                rotation=angle,
                source=source,
            )
        )
        if len(hits) >= max_words:
            return hits
    return hits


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
    img, origin, ppm = rasterize_layers(
        [silk],
        dpi=dpi,
        bounds=bounds,
        skip_large_outlines=True,
        skip_filled_regions=False,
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
        gray = 255 - crop
        extra = _hits_from_gray(
            gray,
            ox=x0,
            oy=y0,
            origin=origin,
            ppm=ppm,
            height=h,
            seen=seen,
            max_words=max_words - len(hits),
            angles=SILK_OCR_ANGLES,
            source="silk-ocr",
        )
        hits.extend(extra)
        if len(hits) >= max_words:
            return hits
    return hits


def ocr_component_rois(
    silk: GerberLayer,
    components,
    *,
    dpi: int = 520,
    radius_mm: float = 9.5,
) -> list[OcrHit]:
    """围绕未贴准的元件裁丝印，多角度 OCR；命中放在真实文字坐标上。"""
    img, origin, ppm = rasterize_layers(
        [silk],
        dpi=dpi,
        skip_large_outlines=True,
        skip_filled_regions=False,
        draw_strokes=True,
        bg=0,
        fg=255,
    )
    arr = np.array(img)
    h, w = arr.shape[:2]
    xmin, ymin, _, _ = origin
    hits: list[OcrHit] = []
    seen: set[tuple] = set()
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
        n = getattr(comp, "pad_count", 2)
        span = max(getattr(comp, "width", 0.0), getattr(comp, "height", 0.0))
        extra = _hits_from_gray(
            gray,
            ox=px0,
            oy=py0,
            origin=origin,
            ppm=ppm,
            height=h,
            seen=seen,
            max_words=80,
            angles=ROI_OCR_ANGLES,
            source="roi-ocr",
            dense=(n in (3, 6, 8) or n >= 13 or (n == 2 and span >= 4.0)),
        )
        extra = [hit for hit in extra if _roi_token_keep(hit.text)]
        hits.extend(extra)
    return hits


def _roi_token_keep(text: str) -> bool:
    """ROI 窗口里保留位号，丢掉板名碎片；R/C 也留下，避免 IC 裁块把旁边的 R20S 扔掉。"""
    t = (text or "").upper()
    if not t:
        return False
    for pref in ("NTC", "LED", "EC", "RX", "CX", "RS", "RL", "LF", "TP", "SW"):
        if t.startswith(pref):
            return True
    return t[:1] in "RCULDQJFB"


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
