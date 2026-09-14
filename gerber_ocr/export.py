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

MES_PLACE_FIELDS = ("位号", "X坐标", "Y坐标", "旋转", "面", "元件名", "元件描述")
MES_BOARD_FIELDS = (
    "PCB长",
    "PCB宽",
    "PCB厚",
    "拼板NX",
    "拼板NY",
    "拼板间距X",
    "拼板间距Y",
    "180度原点",
    "MARK1X",
    "MARK1Y",
    "MARK2X",
    "MARK2Y",
    "坏板标记",
)
MES_PART_FIELDS = ("料号", "规格", "位置", "用量")
MES_XLSX_SHEETS = ("贴片坐标", "基板数据", "元件数据", "站位数据")
MES_STATION_HINT = "请在 SMT 防错扫码系统导出，或使用本程序追加导出的站位表。"


def write_csv(placements: list[Placement], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        w.writeheader()
        for p in placements:
            if int(getattr(p, "pad_count", 0) or 0) <= 0:
                continue
            w.writerow(p.to_row())
    return path


def _xlsx_header(ws, fields) -> None:
    from openpyxl.styles import Font, PatternFill

    ws.append(list(fields))
    fill = PatternFill("solid", fgColor="1F4E79")
    font = Font(color="FFFFFF", bold=True)
    for col, _ in enumerate(fields, 1):
        cell = ws.cell(1, col)
        cell.fill = fill
        cell.font = font


def _xlsx_widths(ws, cap: int = 28) -> None:
    for col in ws.columns:
        maxlen = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(cap, max(10, maxlen + 2))


def _placement_side(p: Placement, default: str = "T") -> str:
    extra = getattr(p, "extra", None) or {}
    raw = str(extra.get("side") or extra.get("面") or extra.get("layer") or "").strip()
    up = raw.upper()
    if up.startswith("B") or raw.lower() in ("bot", "bottom", "back"):
        return "B"
    if up.startswith("T") or raw.lower() in ("top", "front"):
        return "T"
    return default or "T"


def _extra_val(placements: list[Placement], *keys: str, default=""):
    for p in placements or []:
        extra = getattr(p, "extra", None) or {}
        for key in keys:
            val = extra.get(key)
            if val not in (None, ""):
                return val
    return default


def _board_row(placements: list[Placement]) -> list:
    from .gerview import extra_get, panel_count

    w = _extra_val(placements, "board_w", "pcb_len", "pcb_wid")
    h = _extra_val(placements, "board_h", "pcb_wid")
    if w in ("", None) or h in ("", None):
        xs = [float(p.x) for p in placements] or [0.0]
        ys = [float(p.y) for p in placements] or [0.0]
        if w in ("", None):
            w = round(max(xs) - min(xs) + 4.0, 3)
        if h in ("", None):
            h = round(max(ys) - min(ys) + 4.0, 3)
    nx = _extra_val(placements, "nx", "panel_nx") or 1
    ny = _extra_val(placements, "ny", "panel_ny") or panel_count(placements)
    skip = []
    for p in placements or []:
        mark = extra_get(p, "bad", "skip")
        if mark:
            skip.append(p.refdes or mark)
    return [
        w,
        h,
        _extra_val(placements, "board_t", "pcb_thk", "thickness"),
        nx,
        ny,
        _extra_val(placements, "dx", "panel_dx") or 0,
        _extra_val(placements, "dy", "panel_dy") or 0,
        _extra_val(placements, "origin_180") or "否",
        _extra_val(placements, "mark1_x", "fid1_x") or "",
        _extra_val(placements, "mark1_y", "fid1_y") or "",
        _extra_val(placements, "mark2_x", "fid2_x") or "",
        _extra_val(placements, "mark2_y", "fid2_y") or "",
        ",".join(skip),
    ]


def write_xlsx(placements: list[Placement], path: str | Path, *, side: str = "T") -> Path:
    """SMT-MES export_filtered workbook: 贴片坐标 / 基板数据 / 元件数据 / 站位数据."""
    from collections import defaultdict

    from openpyxl import Workbook

    from .gerview import extra_get, is_skipped

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = MES_XLSX_SHEETS[0]
    _xlsx_header(ws, MES_PLACE_FIELDS)
    face = (side or "T").upper()[:1] or "T"
    for p in placements:
        if is_skipped(p):
            continue
        if int(getattr(p, "pad_count", 0) or 0) <= 0:
            continue
        ws.append(
            [
                p.refdes,
                round(float(p.x), 4),
                round(float(p.y), 4),
                int(round(float(p.rotation))),
                _placement_side(p, face),
                p.part or p.library or "",
                p.material or "",
            ]
        )
    _xlsx_widths(ws)

    board = wb.create_sheet(MES_XLSX_SHEETS[1])
    _xlsx_header(board, MES_BOARD_FIELDS)
    board.append(_board_row(placements))
    _xlsx_widths(board)

    parts = wb.create_sheet(MES_XLSX_SHEETS[2])
    _xlsx_header(parts, MES_PART_FIELDS)
    groups: dict[tuple[str, str], list[Placement]] = {}
    order: list[tuple[str, str]] = []
    for p in placements:
        if is_skipped(p):
            continue
        if int(getattr(p, "pad_count", 0) or 0) <= 0:
            continue
        code = p.material or p.library or p.part or p.refdes
        spec = p.part or p.library or ""
        key = (str(code), str(spec))
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(p)
    for key in order:
        items = groups[key]
        code, spec = key
        refs = ",".join(p.refdes for p in items if p.refdes)
        parts.append([code, spec, refs, len(items)])
    _xlsx_widths(parts, cap=40)

    st = wb.create_sheet(MES_XLSX_SHEETS[3])
    station_rows: dict[str, list[Placement]] = defaultdict(list)
    for p in placements:
        if is_skipped(p):
            continue
        sid = extra_get(p, "station")
        if sid:
            station_rows[sid].append(p)
    if station_rows:
        _xlsx_header(st, ("站位", "位号", "料号", "用量"))
        for sid, items in station_rows.items():
            refs = ",".join(p.refdes for p in items if p.refdes)
            mat = items[0].material or items[0].part or ""
            st.append([sid, refs, mat, len(items)])
    else:
        st.append(["说明"])
        st.append([MES_STATION_HINT])
    _xlsx_widths(st, cap=48)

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
            written["xlsx"] = str(write_xlsx(placements, out / f"{stem}.xlsx", side=side))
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
