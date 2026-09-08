"""丝印位号 OCR：字符切分、模板匹配、Tesseract / RapidOCR 投票。"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .gerber import GerberLayer, Region
from .render import rasterize_layers

REFDES_RE = re.compile(
    r"^(?:R|C|U|L|D|Q|J|F|Y|T|P|X|K|S|M|TP|LED|FB|SW|CN|IC)\d{1,5}[A-Z]?$"
)
PREFIXES = (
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
    "FB",
    "LED",
    "TP",
    "SW",
    "CN",
    "IC",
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


def normalize_refdes(raw: str) -> str:
    s = (raw or "").upper()
    s = s.replace(" ", "").replace("\n", "")
    s = re.sub(r"[^A-Z0-9]", "", s)
    if not s:
        return ""
    # 常见 OCR 混淆
    trans = str.maketrans(
        {
            "O": "0",
            "Q": "0",
            "I": "1",
            "L": "1",
            "|": "1",
            "Z": "2",
            "S": "5",
            "B": "8",
            "G": "6",
        }
    )
    # 前缀必须是字母：先还原首位
    first = s[0]
    rest = s[1:]
    if first.isdigit():
        back = {"0": "C", "1": "T", "2": "Z", "5": "S", "8": "B", "6": "G", "4": "A"}
        if first in back:
            s = back[first] + rest
        else:
            return ""
    # 数字段把字母按混淆表换成数字
    m = re.match(r"^([A-Z]{1,3})([0-9A-Z]*)$", s)
    if not m:
        return s
    prefix, tail = m.group(1), m.group(2)
    if prefix not in PREFIXES and len(prefix) == 1:
        # 允许任意单字母前缀
        pass
    digits = []
    suffix = ""
    for i, ch in enumerate(tail):
        if ch.isdigit():
            digits.append(ch)
        elif ch in "OQ":
            digits.append("0")
        elif ch in "IL":
            digits.append("1")
        elif ch == "Z":
            digits.append("2")
        elif ch == "S":
            digits.append("5")
        elif ch == "B":
            digits.append("8")
        elif ch == "G":
            digits.append("6")
        elif ch.isalpha() and i == len(tail) - 1 and digits:
            suffix = ch
        else:
            digits.append(ch.translate(trans) if ch.isalpha() else ch)
    out = prefix + "".join(digits) + suffix
    if REFDES_RE.match(out):
        return out
    if re.match(r"^[A-Z]{1,3}\d+$", out):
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
            # 细高字符偏 1/I；宽字偏 C/U/O
            if ch in "1I" and rot_aspect < 0.45:
                s += 0.08
            if ch in "CUOD0" and 0.55 <= rot_aspect <= 1.3:
                s += 0.05
            if ch == "R" and 0.55 <= rot_aspect <= 1.1:
                s += 0.08
            if s > best_s:
                best_s, best_ch = s, ch
    return best_ch, best_s


def _tesseract_line(img: np.ndarray) -> str:
    try:
        import pytesseract
    except ImportError:
        return ""
    if img.ndim == 3:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    else:
        gray = img
    cfg = "--psm 7 --oem 3 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    try:
        return pytesseract.image_to_string(gray, config=cfg).strip().replace(" ", "")
    except Exception:
        return ""


def _tesseract_char(img: np.ndarray) -> str:
    try:
        import pytesseract
    except ImportError:
        return ""
    cfg = "--psm 10 --oem 3 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    try:
        return pytesseract.image_to_string(img, config=cfg).strip().replace(" ", "")[:2]
    except Exception:
        return ""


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


def _rapid_line(img: np.ndarray) -> tuple[str, float]:
    ocr = _rapidocr()
    if ocr is None:
        return "", 0.0
    if img.ndim == 2:
        rgb = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    else:
        rgb = img
    try:
        rec, _ = ocr(rgb, use_det=False, use_cls=True, use_rec=True)
    except Exception:
        return "", 0.0
    if not rec:
        return "", 0.0
    item = rec[0]
    if isinstance(item[0], str):
        return item[0], float(item[1])
    if len(item) >= 3:
        return str(item[1]), float(item[2])
    return "", 0.0


def _is_char_region(r: Region) -> bool:
    if r.polarity != "D":
        return False
    mx, mn = max(r.width, r.height), min(r.width, r.height)
    n = len(r.points)
    if mx < 0.45 or mx > 2.2:
        return False
    if mn < 0.08:
        return False
    if n <= 6 and mn > 0.45:
        return False
    if mx > 1.8 and mn > 1.2 and n < 12:
        return False
    return True


def extract_char_boxes(silk: GerberLayer) -> list[tuple[float, float, float, float]]:
    boxes = []
    for r in silk.regions:
        if not _is_char_region(r):
            continue
        x0, y0, x1, y1 = r.bbox
        boxes.append((x0, y0, x1, y1))
    return boxes


def _group_boxes(
    boxes: list[tuple[float, float, float, float]], gap: float = 0.85
) -> list[tuple[float, float, float, float, int]]:
    """按水平/垂直对齐把字符框拼成词。"""
    n = len(boxes)
    used = [False] * n
    words = []

    def aligned(a, b, axis: int) -> bool:
        ax0, ay0, ax1, ay1 = a
        bx0, by0, bx1, by1 = b
        acx, acy = (ax0 + ax1) / 2, (ay0 + ay1) / 2
        bcx, bcy = (bx0 + bx1) / 2, (by0 + by1) / 2
        ah, bh = ay1 - ay0, by1 - by0
        aw, bw = ax1 - ax0, bx1 - bx0
        if axis == 0:
            if abs(acy - bcy) > 0.32:
                return False
            if abs(ah - bh) > 0.45:
                return False
            g = max(0.0, max(ax0, bx0) - min(ax1, bx1))
            return g <= gap
        if abs(acx - bcx) > 0.32:
            return False
        if abs(aw - bw) > 0.45:
            return False
        g = max(0.0, max(ay0, by0) - min(ay1, by1))
        return g <= gap

    for axis in (0, 1):
        for i in range(n):
            if used[i]:
                continue
            cluster = [i]
            changed = True
            while changed:
                changed = False
                for j in range(n):
                    if j in cluster or used[j]:
                        continue
                    if any(aligned(boxes[a], boxes[j], axis) for a in cluster):
                        cluster.append(j)
                        changed = True
            if len(cluster) >= 2:
                for j in cluster:
                    used[j] = True
                x0 = min(boxes[j][0] for j in cluster)
                y0 = min(boxes[j][1] for j in cluster)
                x1 = max(boxes[j][2] for j in cluster)
                y1 = max(boxes[j][3] for j in cluster)
                words.append((x0, y0, x1, y1, len(cluster)))
    for i, b in enumerate(boxes):
        if used[i]:
            continue
        x0, y0, x1, y1 = b
        if min(x1 - x0, y1 - y0) >= 0.35:
            words.append((x0, y0, x1, y1, 1))
    return words


def _crop_mm(
    silk_img: np.ndarray,
    origin: tuple[float, float, float, float],
    ppm: float,
    box: tuple[float, float, float, float],
    pad_mm: float = 0.25,
) -> np.ndarray:
    xmin, ymin, _, _ = origin
    h, w = silk_img.shape[:2]
    x0, y0, x1, y1 = box
    x0 -= pad_mm
    y0 -= pad_mm
    x1 += pad_mm
    y1 += pad_mm
    px0 = int((x0 - xmin) * ppm)
    px1 = int((x1 - xmin) * ppm)
    py1 = int(h - 1 - (y0 - ymin) * ppm)
    py0 = int(h - 1 - (y1 - ymin) * ppm)
    px0, px1 = max(0, min(px0, px1)), min(w, max(px0, px1))
    py0, py1 = max(0, min(py0, py1)), min(h, max(py0, py1))
    if px1 - px0 < 2 or py1 - py0 < 2:
        return np.zeros((8, 8), np.uint8)
    return silk_img[py0:py1, px0:px1]


def _prep_for_ocr(crop: np.ndarray, invert: bool = True) -> np.ndarray:
    if crop.ndim == 3:
        crop = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
    crop = cv2.dilate(crop, k, iterations=1)
    if invert:
        crop = 255 - crop
    h, w = crop.shape
    scale = max(48 / max(h, 1), 48 / max(w, 1), 1.6)
    crop = cv2.resize(
        crop,
        (max(8, int(w * scale)), max(8, int(h * scale))),
        interpolation=cv2.INTER_NEAREST,
    )
    crop = cv2.copyMakeBorder(crop, 10, 10, 10, 10, cv2.BORDER_CONSTANT, value=255)
    return crop


def _best_text_from_crop(crop: np.ndarray) -> tuple[str, float, float]:
    """返回 (text, score, rotation_deg)。"""
    if crop.max() == 0:
        return "", 0.0, 0.0
    best = ("", 0.0, 0.0)
    prepared = _prep_for_ocr(crop)
    for k, rot in enumerate((0, 90, 180, 270)):
        im = np.ascontiguousarray(np.rot90(prepared, k))
        tess = _tesseract_line(im)
        tmpl = _template_word(np.ascontiguousarray(np.rot90(crop, k)))
        rapid, rsc = "", 0.0
        if not REFDES_RE.match(normalize_refdes(tess) or "") and not REFDES_RE.match(
            normalize_refdes(tmpl) or ""
        ):
            rapid, rsc = _rapid_line(im)
        candidates = []
        for txt, sc in ((tess, 0.55), (rapid, rsc), (tmpl, 0.58)):
            if not txt:
                continue
            norm = normalize_refdes(txt)
            if norm:
                bonus = 0.25 if REFDES_RE.match(norm) else 0.0
                candidates.append((norm, sc + bonus, float(rot)))
            else:
                cleaned = re.sub(r"[^A-Z0-9]", "", txt.upper())
                if cleaned:
                    candidates.append((cleaned, sc * 0.45, float(rot)))
        if candidates:
            cand = max(
                candidates,
                key=lambda c: (1 if REFDES_RE.match(c[0]) else 0, c[1], len(c[0])),
            )
            if cand[1] > best[1] or (
                REFDES_RE.match(cand[0]) and not REFDES_RE.match(best[0])
            ):
                best = cand
            if REFDES_RE.match(best[0]) and best[1] >= 0.7:
                break
    return best


def _template_word(crop_white_on_black: np.ndarray) -> str:
    if crop_white_on_black.max() == 0:
        return ""
    bw = (crop_white_on_black > 40).astype(np.uint8) * 255
    nlab, labels, stats, _ = cv2.connectedComponentsWithStats(bw, 8)
    chars = []
    h, w = bw.shape
    for i in range(1, nlab):
        x, y, cw, ch, area = stats[i]
        if area < 8 or cw < 2 or ch < 2:
            continue
        if cw > w * 0.95 and ch > h * 0.95:
            continue
        piece = bw[y : y + ch, x : x + cw]
        chs, sc = match_char(piece)
        if chs and sc > 0.35:
            chars.append((x, y, chs, sc))
    if not chars:
        return ""
    # 水平还是垂直
    xs = [c[0] for c in chars]
    ys = [c[1] for c in chars]
    if (max(xs) - min(xs)) >= (max(ys) - min(ys)):
        chars.sort(key=lambda c: c[0])
    else:
        chars.sort(key=lambda c: -c[1])
    return "".join(c[2] for c in chars)


def ocr_silk_layer(
    silk: GerberLayer,
    *,
    dpi: int = 500,
    max_words: int = 90,
) -> list[OcrHit]:
    img, origin, ppm = rasterize_layers(
        [silk], dpi=dpi, skip_large_outlines=True, bg=0, fg=255
    )
    arr = np.array(img)
    boxes = extract_char_boxes(silk)
    words = _group_boxes(boxes)
    def _word_key(b):
        w, h = b[2] - b[0], b[3] - b[1]
        typical = 1.0 if 1.1 <= max(w, h) <= 5.5 and 0.6 <= min(w, h) <= 2.2 else 0.0
        return (-typical, -(b[4]), -(w * h))
    words = sorted(words, key=_word_key)[:max_words]
    hits: list[OcrHit] = []
    seen = set()
    for box in words:
        x0, y0, x1, y1, n = box
        w, h = x1 - x0, y1 - y0
        if w > 12 or h > 8:
            continue
        if max(w, h) < 0.6:
            continue
        crop = _crop_mm(arr, origin, ppm, (x0, y0, x1, y1))
        text, score, rot = _best_text_from_crop(crop)
        text = normalize_refdes(text)
        key = (round((x0 + x1) / 2, 2), round((y0 + y1) / 2, 2), text)
        if not text or key in seen:
            continue
        seen.add(key)
        hits.append(
            OcrHit(
                text=text,
                x=(x0 + x1) / 2,
                y=(y0 + y1) / 2,
                width=w,
                height=h,
                score=score,
                rotation=rot,
                source="silk-ocr",
            )
        )
    return hits


def ocr_component_rois(
    silk: GerberLayer,
    components,
    *,
    dpi: int = 450,
    radius_mm: float = 3.8,
) -> list[OcrHit]:
    """围绕每个元件中心裁剪丝印做 OCR（贴近演示软件的抓坐标再识别）。"""
    img, origin, ppm = rasterize_layers(
        [silk], dpi=dpi, skip_large_outlines=True, bg=0, fg=255
    )
    arr = np.array(img)
    hits: list[OcrHit] = []
    for comp in components:
        box = (
            comp.x - radius_mm,
            comp.y - radius_mm,
            comp.x + radius_mm,
            comp.y + radius_mm,
        )
        crop = _crop_mm(arr, origin, ppm, box, pad_mm=0.1)
        text, score, rot = _best_text_from_crop(crop)
        text = normalize_refdes(text)
        if not text:
            continue
        hits.append(
            OcrHit(
                text=text,
                x=comp.x,
                y=comp.y,
                width=radius_mm * 2,
                height=radius_mm * 2,
                score=score,
                rotation=rot,
                source="roi-ocr",
            )
        )
    return hits
