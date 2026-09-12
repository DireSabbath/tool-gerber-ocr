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



def ellipse_points(e: DxfEntity, n: int = 48) -> list[tuple[float, float]]:
    """Sample an ELLIPSE entity (center, major vector, ratio, start/end params)."""
    if not e.pts:
        return []
    cx, cy = e.pts[0]
    if len(e.pts) >= 2:
        mx, my = e.pts[1]
    else:
        mx, my = (abs(e.r) or 0.2), 0.0
    a = math.hypot(mx, my) or 0.2
    ratio = abs(e.r) if e.r else 1.0
    b = a * ratio
    ang = math.atan2(my, mx)
    ca, sa = math.cos(ang), math.sin(ang)
    t0 = float(e.rot or 0.0)
    t1 = float(e.h if e.h else (t0 + 2 * math.pi))
    if abs(t1 - t0) < 1e-9:
        t1 = t0 + 2 * math.pi
    if t1 < t0:
        t1 += 2 * math.pi
    pts: list[tuple[float, float]] = []
    steps = max(8, n)
    for i in range(steps + 1):
        t = t0 + (t1 - t0) * i / steps
        x, y = a * math.cos(t), b * math.sin(t)
        pts.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    return pts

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
            if e.kind == "ELLIPSE":
                for x, y in ellipse_points(e):
                    xs.append(x)
                    ys.append(y)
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


def find_dwg_sidecar(path: str | Path) -> Path | None:
    """Look next to a binary DWG for AutoCAD DXF saved beside it."""
    path = Path(path)
    names = {
        path.with_suffix(".dxf"),
        path.with_suffix(".DXF"),
        path.parent / (path.name + ".dxf"),
        path.parent / (path.stem + ".dxf"),
    }
    try:
        stem = path.stem.lower()
        name = path.name.lower()
        for child in path.parent.iterdir():
            if child.suffix.lower() != ".dxf":
                continue
            low = child.name.lower()
            if child.stem.lower() == stem or low == name + ".dxf":
                names.add(child)
    except OSError:
        pass
    for cand in names:
        try:
            if cand.is_file() and cand.stat().st_size > 32:
                return cand
        except OSError:
            continue
    return None


def dwg_converter_commands(exe: str, dwg: Path, dest: Path) -> list[list[str]]:
    """LibreDWG dwgread/dwg2dxf and ODA/Teigha folder converter flags."""
    name = Path(exe).name.lower()
    dwg_s, dest_s = str(dwg), str(dest)
    if "oda" in name or "teigha" in name:
        return [[exe, str(dwg.parent), str(dest.parent), "ACAD2018", "DXF", "0", "1", dwg.name]]
    if "dwgread" in name:
        return [
            [exe, "-O", "DXF", "-o", dest_s, dwg_s],
            [exe, "-O", "dxf", "-o", dest_s, dwg_s],
        ]
    if "dwg2dxf" in name:
        return [
            [exe, "-o", dest_s, dwg_s],
            [exe, "-y", "-o", dest_s, dwg_s],
        ]
    return [
        [exe, "-o", dest_s, dwg_s],
        [exe, dwg_s, dest_s],
    ]


def _try_python_dwg(path: Path, dest: Path) -> Path | None:
    try:
        from ezdxf.addons import odafc  # type: ignore
    except Exception:
        return None
    try:
        odafc.convert(str(path), str(dest))
    except Exception:
        return None
    if dest.is_file() and dest.stat().st_size > 32:
        return dest
    return None


def convert_dwg(path: str | Path) -> Path:
    """Binary DWG -> DXF via sidecar, LibreDWG/ODA, or ezdxf odafc."""
    import shutil
    import subprocess
    import tempfile

    path = Path(path)
    if path.suffix.lower() != ".dwg":
        return path
    if not is_dwg(path):
        return path
    sidecar = find_dwg_sidecar(path)
    if sidecar is not None:
        return sidecar
    out_dir = Path(tempfile.mkdtemp(prefix="dwg2dxf-"))
    dest = out_dir / (path.stem + ".dxf")
    hit = _try_python_dwg(path, dest)
    if hit is not None:
        return hit
    bins = []
    for name in (
        "dwg2dxf",
        "dwgread",
        "ODAFileConverter",
        "odafileconverter",
        "dwg2dxf.exe",
        "TeighaFileConverter",
        "teighafileconverter",
    ):
        found = shutil.which(name)
        if found:
            bins.append(found)
    for exe in bins:
        for cmd in dwg_converter_commands(exe, path, dest):
            try:
                subprocess.run(cmd, check=False, capture_output=True, timeout=60)
            except (OSError, subprocess.TimeoutExpired):
                continue
            found = dest if dest.is_file() else next(out_dir.glob("*.dxf"), None)
            if found and found.is_file() and found.stat().st_size > 32:
                return found
    raise ValueError("DWG 需先另存为 DXF 再导入（可把同名 .dxf 放在旁边）")


def resolve_dwg(path: str | Path, pick_dxf=None) -> Path:
    """Binary DWG -> sidecar/converter, or a DXF the caller picked."""
    path = Path(path)
    try:
        return convert_dwg(path)
    except ValueError as exc:
        if callable(pick_dxf):
            chosen = pick_dxf(path, str(exc))
            if chosen:
                cand = Path(chosen)
                try:
                    if cand.is_file() and cand.stat().st_size > 32:
                        return cand
                except OSError:
                    pass
        raise


def dxf_group_kind(code: int) -> str:
    if 0 <= code <= 9 or 100 <= code <= 109 or 300 <= code <= 369 or 390 <= code <= 399:
        return "str"
    if 410 <= code <= 419 or 430 <= code <= 439 or 470 <= code <= 479 or 480 <= code <= 481:
        return "str"
    if 999 <= code <= 1009:
        return "str"
    if 10 <= code <= 59 or 110 <= code <= 149 or 210 <= code <= 239:
        return "f64"
    if 460 <= code <= 469 or 1010 <= code <= 1059:
        return "f64"
    if 60 <= code <= 79 or 170 <= code <= 179 or 270 <= code <= 289:
        return "i16"
    if 370 <= code <= 389 or 400 <= code <= 409 or 1060 <= code <= 1070:
        return "i16"
    if 90 <= code <= 99 or 420 <= code <= 429 or 440 <= code <= 449 or 450 <= code <= 459 or code == 1071:
        return "i32"
    if 160 <= code <= 169:
        return "i64"
    if 290 <= code <= 299:
        return "bool"
    return "str"


BINARY_DXF_MAGIC = b"AutoCAD Binary DXF"


def is_binary_dxf(path: str | Path) -> bool:
    try:
        return Path(path).read_bytes()[:22].startswith(BINARY_DXF_MAGIC)
    except OSError:
        return False


def _read_pairs_binary(data: bytes):
    import struct

    i = 0
    if data.startswith(BINARY_DXF_MAGIC):
        rest = data[len(BINARY_DXF_MAGIC) :]
        if rest.startswith(b"\r\n\x1a\x00"):
            i = len(BINARY_DXF_MAGIC) + 4
        elif rest.startswith(b"\n\x1a\x00"):
            i = len(BINARY_DXF_MAGIC) + 3
        else:
            j = data.find(b"\x1a\x00", len(BINARY_DXF_MAGIC))
            i = j + 2 if j >= 0 else len(BINARY_DXF_MAGIC)
    n = len(data)

    def cstr(j: int) -> tuple[str, int]:
        k = data.find(b"\x00", j)
        if k < 0:
            return data[j:].decode("latin-1", errors="replace"), n
        return data[j:k].decode("latin-1", errors="replace"), k + 1

    while i + 2 <= n:
        code = int(struct.unpack_from("<h", data, i)[0])
        i += 2
        kind = dxf_group_kind(code)
        if kind == "str":
            val, i = cstr(i)
        elif kind == "f64":
            if i + 8 > n:
                break
            val = format(struct.unpack_from("<d", data, i)[0], ".16g")
            i += 8
        elif kind == "i16":
            if i + 2 > n:
                break
            val = str(int(struct.unpack_from("<h", data, i)[0]))
            i += 2
        elif kind == "i32":
            if i + 4 > n:
                break
            val = str(int(struct.unpack_from("<i", data, i)[0]))
            i += 4
        elif kind == "i64":
            if i + 8 > n:
                break
            val = str(int(struct.unpack_from("<q", data, i)[0]))
            i += 8
        elif kind == "bool":
            if i >= n:
                break
            val = "1" if data[i] else "0"
            i += 1
        else:
            val, i = cstr(i)
        yield code, val.strip() if isinstance(val, str) else val


def write_binary_dxf(path: str | Path, pairs) -> Path:
    import struct

    path = Path(path)
    buf = bytearray(BINARY_DXF_MAGIC + b"\r\n\x1a\x00")
    for code, val in pairs:
        c = int(code)
        buf += struct.pack("<h", c)
        kind = dxf_group_kind(c)
        if kind == "str":
            buf += str(val).encode("latin-1", errors="replace") + b"\x00"
        elif kind == "f64":
            buf += struct.pack("<d", float(val or 0))
        elif kind == "i16":
            buf += struct.pack("<h", int(float(val or 0)))
        elif kind == "i32":
            buf += struct.pack("<i", int(float(val or 0)))
        elif kind == "i64":
            buf += struct.pack("<q", int(float(val or 0)))
        elif kind == "bool":
            buf += b"\x01" if str(val) not in ("0", "", "false", "False") else b"\x00"
        else:
            buf += str(val).encode("latin-1", errors="replace") + b"\x00"
    path.write_bytes(bytes(buf))
    return path


def _read_pairs(path: Path):
    raw = Path(path).read_bytes()
    if raw.startswith(BINARY_DXF_MAGIC):
        yield from _read_pairs_binary(raw)
        return
    text = raw.decode("latin-1", errors="replace")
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


_DXF_CACHE: dict[tuple[str, int, int], DxfDrawing] = {}


def clear_dxf_cache() -> None:
    _DXF_CACHE.clear()


def parse_dxf(path: str | Path, *, pick_dxf=None) -> DxfDrawing:
    path = Path(path)
    if is_dwg(path):
        path = resolve_dwg(path, pick_dxf)
    try:
        st = path.stat()
        key = (str(path.resolve()), int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        key = (str(path), 0, 0)
    hit = _DXF_CACHE.get(key)
    if hit is not None:
        return hit

    ents: list[DxfEntity] = []
    texts: list[DxfEntity] = []
    blocks: dict[str, list[DxfEntity]] = {}
    section = ""
    block_name = ""
    cur: dict | None = None
    kind = ""
    dest: list[DxfEntity] = ents
    lw_pts: list[tuple[float, float]] = []
    pending_x = None
    poly_pts: list[tuple[float, float]] = []
    open_poly: dict | None = None

    def emit(kind_s: str, rec: dict, target: list[DxfEntity]) -> None:
        if not rec or not kind_s:
            return
        layer = str(rec.get(8, ""))

        def f(code, default=0.0):
            try:
                return float(rec.get(code, default))
            except (TypeError, ValueError):
                return default

        if kind_s == "LINE":
            target.append(DxfEntity("LINE", [(f(10), f(20)), (f(11), f(21))], layer=layer))
        elif kind_s == "CIRCLE":
            target.append(DxfEntity("CIRCLE", [(f(10), f(20))], r=f(40), layer=layer))
        elif kind_s == "POINT":
            target.append(DxfEntity("CIRCLE", [(f(10), f(20))], r=max(f(40), 0.15), layer=layer))
        elif kind_s == "ARC":
            target.append(DxfEntity("ARC", [(f(10), f(20))], r=f(40), rot=f(50), h=f(51), layer=layer))
        elif kind_s == "ELLIPSE":
            ratio = abs(f(40, 1.0)) or 1.0
            target.append(
                DxfEntity(
                    "ELLIPSE",
                    [(f(10), f(20)), (f(11), f(21))],
                    r=ratio,
                    rot=f(41),
                    h=f(42, 6.283185307179586),
                    layer=layer,
                )
            )
        elif kind_s in ("LWPOLYLINE", "POLYLINE", "SPLINE", "HATCH"):
            pts = list(rec.get("_pts") or [])
            if pts:
                if kind_s == "HATCH" and len(pts) >= 3 and pts[0] != pts[-1]:
                    pts.append(pts[0])
                target.append(DxfEntity("POLY", pts, layer=layer))
        elif kind_s in ("SOLID", "TRACE", "3DFACE"):
            a, b, c, d = (f(10), f(20)), (f(11), f(21)), (f(12), f(22)), (f(13), f(23))
            target.append(DxfEntity("POLY", [a, b, d, c, a], layer=layer))
        elif kind_s in ("TEXT", "MTEXT", "ATTRIB", "ATTDEF"):
            raw = str(rec.get("_text") or rec.get(1, "") or rec.get(3, "") or "")
            txt = raw.replace(r"\P", " ").replace(r"\~", " ")
            if ";" in txt and "{" in txt:
                txt = txt.split(";")[-1]
            txt = txt.strip("{}")
            if txt:
                tx, ty = f(10), f(20)
                t = DxfEntity("TEXT", [(tx, ty)], text=txt, rot=f(50), h=f(40, 1.0), layer=layer)
                target.append(t)
                if target is ents:
                    texts.append(t)
        elif kind_s == "DIMENSION":
            txt = str(rec.get("_text") or rec.get(1, "") or "").strip()
            x1, y1, x2, y2 = f(13), f(23), f(14), f(24)
            if txt in ("", "<>"):
                dist = math.hypot(x2 - x1, y2 - y1)
                txt = f"{dist:.3f}" if dist else ""
            if x1 or y1 or x2 or y2:
                target.append(DxfEntity("LINE", [(x1, y1), (x2, y2)], layer=layer))
            tx, ty = f(11), f(21)
            if tx == 0.0 and ty == 0.0:
                tx, ty = f(10), f(20)
            if txt:
                t = DxfEntity("TEXT", [(tx, ty)], text=txt, h=f(40, 1.0) or 1.0, rot=f(50), layer=layer)
                target.append(t)
                if target is ents:
                    texts.append(t)
        elif kind_s == "INSERT":
            target.append(
                DxfEntity(
                    "INSERT",
                    [(f(10), f(20))],
                    text=str(rec.get(2, "")),
                    rot=f(50),
                    r=f(41, 1.0) or 1.0,
                    h=f(42, 1.0) or 1.0,
                    layer=layer,
                )
            )

    for code, val in _read_pairs(path):
        if code == 0:
            nxt = val.upper()
            if cur is not None:
                if kind == "LWPOLYLINE":
                    cur["_pts"] = list(lw_pts)
                elif kind in ("HATCH", "SPLINE"):
                    cur["_pts"] = list(lw_pts)
                if kind == "BLOCK":
                    block_name = str(cur.get(2, "") or block_name)
                    dest = []
                    blocks[block_name] = dest
                if kind == "ENDBLK":
                    if block_name:
                        blocks[block_name] = dest
                    dest = ents
                    block_name = ""
                if kind == "VERTEX":
                    kind = nxt
                    cur = {}
                    lw_pts = []
                    pending_x = None
                    continue
                if kind == "POLYLINE":
                    open_poly = cur
                    poly_pts = []
                    kind = nxt
                    cur = {}
                    lw_pts = []
                    pending_x = None
                    continue
                if kind == "SEQEND":
                    if open_poly is not None:
                        open_poly["_pts"] = list(poly_pts)
                        emit("POLYLINE", open_poly, dest)
                        open_poly = None
                        poly_pts = []
                    kind = nxt
                    cur = {}
                    lw_pts = []
                    pending_x = None
                    if kind == "SECTION":
                        kind = ""
                        cur = {"_sec": True}
                    continue
                emit(kind, cur, dest)
            kind = nxt
            cur = {}
            lw_pts = []
            pending_x = None
            if kind == "SECTION":
                kind = ""
                cur = {"_sec": True}
            continue
        if cur is None:
            if code == 2 and val.upper() == "ENTITIES":
                section = "ENTITIES"
                dest = ents
            if code == 2 and val.upper() == "BLOCKS":
                section = "BLOCKS"
            if code == 2 and val.upper() == "ENDSEC":
                section = ""
            continue
        if cur.get("_sec"):
            if code == 2:
                section = val.upper()
                dest = ents if section == "ENTITIES" else dest
            continue
        if kind in ("MTEXT", "TEXT", "ATTRIB", "ATTDEF", "DIMENSION") and code in (1, 3):
            cur["_text"] = str(cur.get("_text") or "") + val
        cur[code] = val
        if kind == "BLOCK" and code == 2:
            block_name = val
            dest = blocks.setdefault(block_name, [])
        if kind == "VERTEX":
            if code == 10:
                try:
                    pending_x = float(val)
                except ValueError:
                    pending_x = None
            elif code == 20 and pending_x is not None:
                try:
                    poly_pts.append((pending_x, float(val)))
                except ValueError:
                    pass
                pending_x = None
        if kind in ("LWPOLYLINE", "HATCH", "SPLINE"):
            if code == 10:
                try:
                    pending_x = float(val)
                except ValueError:
                    pending_x = None
            elif code == 20 and pending_x is not None:
                try:
                    lw_pts.append((pending_x, float(val)))
                except ValueError:
                    pass
                pending_x = None
    if cur is not None:
        if kind == "LWPOLYLINE":
            cur["_pts"] = list(lw_pts)
        elif kind in ("HATCH", "SPLINE"):
            cur["_pts"] = list(lw_pts)
        if kind == "SEQEND" and open_poly is not None:
            open_poly["_pts"] = list(poly_pts)
            emit("POLYLINE", open_poly, dest)
        elif kind not in ("VERTEX", "POLYLINE", "SEQEND"):
            emit(kind, cur, dest)
        elif kind == "POLYLINE" and open_poly is None:
            cur["_pts"] = list(poly_pts or lw_pts)
            emit("POLYLINE", cur, dest)

    def xform(x: float, y: float, ins: dict) -> tuple[float, float]:
        sx = float(ins["sx"] or 1.0)
        sy = float(ins["sy"] or 1.0)
        a = math.radians(float(ins["rot"] or 0.0))
        c, s = math.cos(a), math.sin(a)
        x, y = x * sx, y * sy
        return float(ins["x"]) + x * c - y * s, float(ins["y"]) + x * s + y * c

    def expand_insert(ins: dict, target: list[DxfEntity], depth: int = 0) -> None:
        if depth > 16:
            return
        body = list(blocks.get(ins["name"]) or [])
        for e in body:
            if e.kind == "INSERT":
                px, py = e.pts[0] if e.pts else (0.0, 0.0)
                nx, ny = xform(px, py, ins)
                child = {
                    "name": e.text,
                    "x": nx,
                    "y": ny,
                    "rot": (e.rot + float(ins["rot"] or 0.0)) % 360.0,
                    "sx": (e.r or 1.0) * float(ins["sx"] or 1.0),
                    "sy": (e.h or 1.0) * float(ins["sy"] or 1.0),
                }
                expand_insert(child, target, depth + 1)
                continue
            pts = [xform(px, py, ins) for px, py in e.pts]
            ne = DxfEntity(
                e.kind,
                pts,
                r=e.r * abs(float(ins["sx"] or 1.0)),
                text=e.text,
                rot=(e.rot + float(ins["rot"] or 0.0)) % 360.0,
                h=e.h * abs(float(ins["sx"] or 1.0)),
                layer=e.layer,
            )
            target.append(ne)
            if ne.kind == "TEXT" and ne.text:
                texts.append(ne)

    pending = [e for e in ents if e.kind == "INSERT"]
    if pending:
        ents[:] = [e for e in ents if e.kind != "INSERT"]
        for e in pending:
            px, py = e.pts[0] if e.pts else (0.0, 0.0)
            expand_insert(
                {
                    "name": e.text,
                    "x": px,
                    "y": py,
                    "rot": e.rot,
                    "sx": e.r or 1.0,
                    "sy": e.h or 1.0,
                },
                ents,
            )

    drawing = DxfDrawing(str(path), ents, texts)
    _DXF_CACHE[key] = drawing
    if len(_DXF_CACHE) > 80:
        _DXF_CACHE.pop(next(iter(_DXF_CACHE)))
    return drawing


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
        elif e.kind == "ELLIPSE" and e.pts:
            epts = [xy(*p) for p in ellipse_points(e)]
            if len(epts) >= 2:
                dr.line(epts, fill=color, width=1)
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
