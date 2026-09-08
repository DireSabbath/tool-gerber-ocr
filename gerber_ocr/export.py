"""导出 CSV / Excel / 位号图 PDF。"""

from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as pdf_canvas

from .gerber import GerberLayer, union_bounds
from .match import Placement
from .render import mm_to_px, rasterize_layers


CSV_FIELDS = [
    "位号",
    "X(mm)",
    "Y(mm)",
    "旋转",
    "焊盘数",
    "宽度(mm)",
    "高度(mm)",
    "置信度",
    "匹配",
    "OCR原文",
]


def write_csv(placements: list[Placement], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        w.writeheader()
        for p in placements:
            w.writerow(p.to_row())
    return path


def write_xlsx(placements: list[Placement], path: str | Path) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "坐标"
    ws.append(CSV_FIELDS)
    header_fill = PatternFill("solid", fgColor="1F4E79")
    header_font = Font(color="FFFFFF", bold=True)
    for col, _ in enumerate(CSV_FIELDS, 1):
        cell = ws.cell(1, col)
        cell.fill = header_fill
        cell.font = header_font
    for p in placements:
        row = p.to_row()
        ws.append([row[k] for k in CSV_FIELDS])
    for col in ws.columns:
        maxlen = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(22, max(10, maxlen + 2))
    wb.save(path)
    return path


def render_designator_map(
    silk: list[GerberLayer],
    paste: list[GerberLayer],
    placements: list[Placement],
    *,
    dpi: int = 220,
) -> Image.Image:
    layers = list(paste) + list(silk)
    bounds = union_bounds(layers)
    silk_img, origin, ppm = rasterize_layers(
        silk, dpi=dpi, bounds=bounds, bg=0, fg=255
    )
    paste_img, _, _ = rasterize_layers(
        paste or silk, dpi=dpi, bounds=bounds, bg=0, fg=255
    )
    s = np.array(silk_img)
    p = np.array(paste_img)
    rgb = np.full((s.shape[0], s.shape[1], 3), 255, dtype=np.uint8)
    paste_m = p > 20
    silk_m = s > 20
    rgb[paste_m] = (176, 32, 48)
    rgb[silk_m] = (70, 150, 210)
    rgb[paste_m & silk_m] = (120, 80, 160)
    out = Image.fromarray(rgb, "RGB")
    w, h = out.size
    draw = ImageDraw.Draw(out)
    try:
        font = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 14
        )
    except OSError:
        font = ImageFont.load_default()
    for item in placements:
        cx, cy = mm_to_px(item.x, item.y, origin, ppm, h)
        r = 4
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(220, 140, 0), width=2)
        label = item.refdes or "?"
        draw.text((cx + 5, cy - 8), label, fill=(20, 20, 20), font=font)
    return out


def write_pdf_map(
    silk: list[GerberLayer],
    paste: list[GerberLayer],
    placements: list[Placement],
    path: str | Path,
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    img = render_designator_map(silk, paste, placements)
    page = landscape(A4)
    c = pdf_canvas.Canvas(str(path), pagesize=page)
    pw, ph = page
    c.setFont("Helvetica-Bold", 12)
    c.drawString(24, ph - 22, "Gerber silkscreen designator map")
    c.setFont("Helvetica", 9)
    c.drawString(24, ph - 36, f"components: {len(placements)}")
    iw, ih = img.size
    margin_x, margin_y = 24, 48
    max_w, max_h = pw - 2 * margin_x, ph - margin_y - 20
    scale = min(max_w / iw, max_h / ih)
    dw, dh = iw * scale, ih * scale
    x = (pw - dw) / 2
    y = 16
    c.drawImage(ImageReader(img), x, y, dw, dh, preserveAspectRatio=True, mask="auto")
    c.save()
    return path
