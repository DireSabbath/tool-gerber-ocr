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
from .fonts import truetype_candidates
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
    "规格型号",
    "库号",
    "物料编码",
    "供料器",
    "吸嘴",
    "工作台",
    "TYPE",
    "元件高度",
    "极性",
    "基板固定",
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
    font = ImageFont.load_default()
    for fp in truetype_candidates():
        try:
            font = ImageFont.truetype(fp, 14)
            break
        except OSError:
            continue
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
    from .gerview import PRINT_MAP_AUTO_CENTER

    iw, ih = img.size
    margin_x, margin_y = 24, 48
    max_w, max_h = pw - 2 * margin_x, ph - margin_y - 20
    scale = min(max_w / iw, max_h / ih)
    dw, dh = iw * scale, ih * scale
    x = (pw - dw) / 2
    y = (ph - dh) / 2 if PRINT_MAP_AUTO_CENTER else 16
    c.drawImage(ImageReader(img), x, y, dw, dh, preserveAspectRatio=True, mask="auto")
    c.save()
    return path


def parse_extra_field(raw: str) -> dict:
    """Parse plc extra: JSON object or GerView k=v|k=v from WinForms."""
    text = str(raw or "").strip()
    if not text:
        return {}
    import json as _json

    try:
        extra = _json.loads(text)
        if isinstance(extra, dict):
            return extra
    except Exception:
        pass
    extra = {}
    for part in text.split("|"):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        k, v = k.strip(), v.strip()
        if k:
            extra[k] = v
    return extra


def load_plc(path: str | Path) -> list[Placement]:
    """Read the WinForms sidecar .plc written next to the preview PNG."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []
    header = [h.strip() for h in lines[0].split("\t")]
    out: list[Placement] = []
    for line in lines[1:]:
        cols = line.split("\t")

        def g(name: str, default: str = "") -> str:
            try:
                i = header.index(name)
            except ValueError:
                return default
            return cols[i] if i < len(cols) else default

        def gf(name: str, default: float = 0.0) -> float:
            raw = g(name)
            if raw == "":
                return default
            try:
                return float(raw)
            except ValueError:
                return default

        def gi(name: str, default: int = 0) -> int:
            try:
                return int(float(g(name) or default))
            except ValueError:
                return default

        pads_xy = g("pads_xy")
        pads = []
        if pads_xy:
            for chunk in pads_xy.split(";"):
                bits = [b.strip() for b in chunk.split(",") if b.strip()]
                if len(bits) < 4:
                    continue
                try:
                    pads.append((float(bits[0]), float(bits[1]), float(bits[2]), float(bits[3])))
                except ValueError:
                    continue
        extra = parse_extra_field(g("extra"))
        out.append(
            Placement(
                refdes=g("refdes"),
                x=gf("x"),
                y=gf("y"),
                rotation=gf("rot"),
                pad_count=gi("pads") or len(pads),
                width=gf("w"),
                height=gf("h"),
                score=gf("score"),
                match=g("match"),
                ocr_text=g("ocr"),
                part=g("part"),
                library=g("lib"),
                material=g("mat"),
                pads=pads,
                extra=extra if isinstance(extra, dict) else {},
            )
        )
    return out


def _gerbers_for_pdf(cache, gerber, side: str):
    """Silk/paste Gerber layers for the chosen T/B face, from job.pkl or a re-parse."""
    layers = []
    if cache:
        cache_path = Path(cache)
        if cache_path.is_file():
            try:
                from .winforms_preview import load_job_cache

                layers, _, _ = load_job_cache(cache_path)
            except Exception:
                layers = []
    if not layers and gerber:
        gpath = Path(gerber)
        if gpath.exists():
            try:
                from .winforms_preview import _parse_job

                layers, _, _ = _parse_job(gpath)
            except Exception:
                layers = []
    want_back = str(side or "T").upper().startswith("B")
    silk: list = []
    paste: list = []
    from .view_layers import layer_side

    for vl in layers or []:
        parsed = getattr(vl, "parsed", None)
        if parsed is None:
            continue
        ls = layer_side(vl)
        if ls == "none":
            continue
        if want_back and ls == "front":
            continue
        if (not want_back) and ls == "back":
            continue
        vk = getattr(vl, "view_kind", "") or ""
        if vk == "silk":
            silk.append(parsed)
        elif vk in ("paste", "copper"):
            paste.append(parsed)
    if not silk and not paste:
        for vl in layers or []:
            parsed = getattr(vl, "parsed", None)
            if parsed is not None:
                paste.append(parsed)
    if not silk:
        silk = list(paste)
    if not paste:
        paste = list(silk)
    return silk, paste


def export_from_plc(
    plc_path: str | Path,
    out_dir: str | Path,
    *,
    stem: str,
    side: str = "T",
    cache=None,
    gerber=None,
    pdf_only: bool = False,
) -> dict[str, str]:
    """Write CSV / Excel / PDF from the current board placements, not a full re-run."""
    placements = load_plc(plc_path)
    from .cam_ops import apply_export_profile
    from .gerview import for_run
    from .job_ops import write_station_list
    from .yamaha import TableRow, write_yamaha_fdx

    apply_export_profile(placements)
    placements = for_run(placements)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written: dict[str, str] = {}
    if not pdf_only:
        written["csv"] = str(write_csv(placements, out / f"{stem}.csv"))
        try:
            written["xlsx"] = str(write_xlsx(placements, out / f"{stem}.xlsx"))
        except Exception as exc:
            written["xlsx_error"] = str(exc)
        try:
            written["station"] = str(
                write_station_list(placements, out / f"{stem}_station.xlsx", program=stem, side=side)
            )
        except Exception as exc:
            written["station_error"] = str(exc)
        try:
            rows = [
                TableRow(
                    refdes=p.refdes,
                    x=p.x,
                    y=p.y,
                    rotation=p.rotation,
                    part=p.part or p.material,
                    extra=dict(p.extra or {}, library=p.library, width=p.width, height=p.height),
                )
                for p in placements
            ]
            written["fdx"] = str(write_yamaha_fdx(rows, out / f"{stem}.fdx"))
        except Exception as exc:
            written["fdx_error"] = str(exc)
    silk, paste = _gerbers_for_pdf(cache, gerber, side)
    if silk or paste:
        written["pdf"] = str(write_pdf_map(silk, paste, placements, out / f"{stem}_位号图.pdf"))
    return written
