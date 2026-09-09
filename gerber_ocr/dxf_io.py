"""DXF 读取：把线条/圆/多段线/文字变成可栅格化的图纸，并抽出文字坐标。"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont


@dataclass
class DxfEntity:
    kind: str
    pts: list[tuple[float, float]] = field(default_factory=list)
    r: float = 0.0
    text: str = ""
    rot: float = 0.0
    h: float = 1.0
    layer: str = ""


@dataclass
class DxfDrawing:
    path: str
    entities: list[DxfEntity]
    texts: list[DxfEntity]

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        xs, ys = [], []
        for e in self.entities + self.texts:
            for x, y in e.pts:
                xs.append(x)
                ys.append(y)
            if e.kind == "CIRCLE" and e.pts:
                xs += [e.pts[0][0] - e.r, e.pts[0][0] + e.r]
                ys += [e.pts[0][1] - e.r, e.pts[0][1] + e.r]
        if not xs:
            return (0.0, 0.0, 1.0, 1.0)
        pad = 1.0
        return (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)


def is_dxf(path: str | Path) -> bool:
    suf = Path(path).suffix.lower()
    if suf == ".dxf":
        return True
    if suf == ".dwg":
        return True
    try:
        head = Path(path).read_bytes()[:32]
    except OSError:
        return False
    return head.startswith(b"  0") or b"SECTION" in head


def is_dwg(path: str | Path) -> bool:
    try:
        head = Path(path).read_bytes()[:6]
    except OSError:
        return False
    return head.startswith(b"AC10")


def convert_dwg(path: str | Path) -> Path:
    """二进制 DWG 尽量转成 DXF：同名 sidecar、系统转换器，否则保持原路径或报错。"""
    import shutil
    import subprocess
    import tempfile

    path = Path(path)
    if path.suffix.lower() != ".dwg":
        return path
    if not is_dwg(path):
        return path
    sibling = path.with_suffix(".dxf")
    if sibling.is_file():
        return sibling
    out_dir = Path(tempfile.mkdtemp(prefix="dwg2dxf-"))
    dest = out_dir / (path.stem + ".dxf")
    bins = []
    for name in ("dwg2dxf", "ODAFileConverter", "odafileconverter", "dwg2dxf.exe"):
        found = shutil.which(name)
        if found:
            bins.append(found)
    for exe in bins:
        try:
            if "oda" in Path(exe).name.lower():
                subprocess.run(
                    [exe, str(path.parent), str(out_dir), "ACAD2018", "DXF", "0", "1", path.name],
                    check=False,
                    capture_output=True,
                    timeout=60,
                )
            else:
                subprocess.run(
                    [exe, str(path), str(dest)],
                    check=False,
                    capture_output=True,
                    timeout=60,
                )
        except (OSError, subprocess.TimeoutExpired):
            continue
        found = dest if dest.is_file() else next(out_dir.glob("*.dxf"), None)
        if found and found.is_file() and found.stat().st_size > 32:
            return found
    raise ValueError("DWG 需先另存为 DXF 再导入")


def _read_pairs(path: Path):
    # ASCII DXF: group code then value, one per line.
    text = path.read_text(encoding="latin-1", errors="replace")
    lines = text.splitlines()
    i = 0
    n = len(lines)
    while i + 1 < n:
        code = lines[i].strip()
        val = lines[i + 1].rstrip("\n")
        i += 2
        try:
            c = int(code)
        except ValueError:
            continue
        yield c, val.strip()


def parse_dxf(path: str | Path) -> DxfDrawing:
    path = Path(path)
    if is_dwg(path):
        path = convert_dwg(path)
    ents: list[DxfEntity] = []
    texts: list[DxfEntity] = []
    in_entities = False
    cur: dict | None = None
    kind = ""

    def flush():
        nonlocal cur, kind
        if not cur or not kind:
            cur = None
            kind = ""
            return
        layer = str(cur.get(8, ""))
        def f(code, default=0.0):
            try:
                return float(cur.get(code, default))
            except (TypeError, ValueError):
                return default
        if kind == "LINE":
            ents.append(DxfEntity("LINE", [(f(10), f(20)), (f(11), f(21))], layer=layer))
        elif kind == "CIRCLE":
            ents.append(DxfEntity("CIRCLE", [(f(10), f(20))], r=f(40), layer=layer))
        elif kind == "ARC":
            ents.append(DxfEntity("ARC", [(f(10), f(20))], r=f(40), rot=f(50), h=f(51), layer=layer))
        elif kind in ("LWPOLYLINE", "POLYLINE"):
            pts = cur.get("_pts") or []
            if pts:
                ents.append(DxfEntity("POLY", list(pts), layer=layer))
        elif kind in ("TEXT", "MTEXT", "ATTRIB"):
            raw = str(cur.get(1, "") or cur.get(3, ""))
            txt = raw.replace(r"\P", " ").split(";")[-1]
            txt = txt.strip("{}")
            if txt:
                t = DxfEntity("TEXT", [(f(10), f(20))], text=txt, rot=f(50), h=f(40, 1.0), layer=layer)
                texts.append(t)
                ents.append(t)
        cur = None
        kind = ""

    lw_pts: list[tuple[float, float]] = []
    pending_x = None
    for code, val in _read_pairs(path):
        if code == 0:
            if cur is not None:
                if kind == "LWPOLYLINE":
                    cur["_pts"] = lw_pts
                flush()
            kind = val.upper()
            cur = {}
            lw_pts = []
            pending_x = None
            if kind == "SECTION":
                kind = ""
                cur = {"_sec": True}
            continue
        if cur is None:
            if code == 2 and val.upper() == "ENTITIES":
                in_entities = True
            if code == 2 and val.upper() == "ENDSEC":
                in_entities = False
            continue
        if cur.get("_sec"):
            if code == 2:
                in_entities = val.upper() == "ENTITIES"
            continue
        if not in_entities and kind not in ("TEXT", "MTEXT", "LINE", "CIRCLE", "LWPOLYLINE", "ARC"):
            # still capture if we already entered entities via 0 SECTION 2 ENTITIES
            pass
        cur[code] = val
        if kind == "LWPOLYLINE":
            if code == 10:
                pending_x = float(val)
            elif code == 20 and pending_x is not None:
                lw_pts.append((pending_x, float(val)))
                pending_x = None
        if kind == "POLYLINE" or kind == "VERTEX":
            if code == 10:
                pending_x = float(val)
            elif code == 20 and pending_x is not None:
                lw_pts.append((pending_x, float(val)))
                pending_x = None
                if kind == "VERTEX":
                    cur.setdefault("_pts", []).append(lw_pts[-1])
    if cur is not None:
        if kind == "LWPOLYLINE":
            cur["_pts"] = lw_pts
        flush()
    return DxfDrawing(str(path), ents, texts)


def rasterize_dxf(
    drawing: DxfDrawing,
    *,
    dpi: int = 180,
    bounds: tuple[float, float, float, float] | None = None,
    fg: tuple[int, int, int] = (80, 180, 255),
    bg: tuple[int, int, int] = (0, 0, 0),
) -> tuple[Image.Image, tuple[float, float, float, float], float]:
    b = bounds or drawing.bounds
    ppm = dpi / 25.4
    w = max(8, int(math.ceil((b[2] - b[0]) * ppm)))
    h = max(8, int(math.ceil((b[3] - b[1]) * ppm)))
    img = Image.new("RGB", (w, h), bg)
    dr = ImageDraw.Draw(img)

    def xy(x, y):
        px = (x - b[0]) * ppm
        py = (b[3] - y) * ppm
        return px, py

    color = fg
    for e in drawing.entities:
        if e.kind == "LINE" and len(e.pts) >= 2:
            dr.line([xy(*e.pts[0]), xy(*e.pts[1])], fill=color, width=1)
        elif e.kind == "POLY" and len(e.pts) >= 2:
            dr.line([xy(*p) for p in e.pts], fill=color, width=1)
        elif e.kind == "CIRCLE" and e.pts:
            cx, cy = xy(*e.pts[0])
            rr = e.r * ppm
            dr.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=color)
        elif e.kind == "ARC" and e.pts:
            cx, cy = xy(*e.pts[0])
            rr = e.r * ppm
            # PIL start/end are CCW from +x; DXF same.
            dr.arc([cx - rr, cy - rr, cx + rr, cy + rr], start=e.rot, end=e.h or (e.rot + 90), fill=color)
        elif e.kind == "TEXT" and e.pts and e.text:
            px, py = xy(*e.pts[0])
            size = max(8, int(e.h * ppm) if e.h else 12)
            try:
                font = ImageFont.load_default()
            except Exception:
                font = None
            dr.text((px, py - size), e.text, fill=color, font=font)
    mask = np.array(img.convert("L"))
    return img, b, ppm, mask


def collect_drawings(folder: str | Path) -> list[str]:
    folder = Path(folder)
    out = []
    if folder.is_file():
        return [str(folder)] if folder.suffix.lower() in {".dxf", ".dwg"} else []
    if not folder.is_dir():
        return []
    for q in sorted(folder.iterdir()):
        if q.is_file() and q.suffix.lower() in {".dxf", ".dwg"}:
            out.append(str(q))
    return out


def placements_from_dxf(drawing: DxfDrawing):
    from .match import Placement
    rows = []
    for t in drawing.texts:
        if not t.pts:
            continue
        x, y = t.pts[0]
        rows.append(
            Placement(
                refdes=t.text,
                x=x,
                y=y,
                rotation=t.rot,
                pad_count=0,
                width=t.h or 1.0,
                height=t.h or 1.0,
                score=0.6,
                match="dxf",
                ocr_text=t.text,
                source="dxf",
            )
        )
    return rows
