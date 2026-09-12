"""Yamaha / CAD / BOM 表格：模板转换、位号展开、合并、目录备份。"""

from __future__ import annotations

import csv
import re
import shutil
import struct
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

REF_RANGE = re.compile(
    r"^([A-Za-z]+[A-Za-z]*)(\d+)\s*[-~到至]\s*([A-Za-z]*?)(\d+)$"
)
REF_TOKEN = re.compile(r"[A-Za-z]+\d+[A-Za-z0-9]*")


@dataclass
class TableRow:
    refdes: str
    x: float = 0.0
    y: float = 0.0
    rotation: float = 0.0
    part: str = ""
    extra: dict = field(default_factory=dict)

    def as_cad(self) -> dict:
        return {
            "位号": self.refdes,
            "X(mm)": round(self.x, 4),
            "Y(mm)": round(self.y, 4),
            "旋转": round(self.rotation, 3),
            "规格型号": self.part,
        }



_GLUED_REF = re.compile(r"[A-Za-z]+\d+")


def _glued_refdes(text: str) -> list[str] | None:
    """M7M8M9 / Q27Q41Q43: BOM 贴片位置 often concatenates designators."""
    s = (text or "").strip()
    if not s:
        return None
    parts = _GLUED_REF.findall(s)
    if len(parts) < 2:
        return None
    if "".join(parts) != s:
        return None
    return parts


def expand_refdes(text: str, sep: str = ",", dash: str = "-") -> list[str]:
    """C1,C2 或 C1-C5 / R10~R12 展开成独立位号。"""
    raw = (text or "").strip()
    if not raw:
        return []
    parts = [p.strip() for p in re.split(rf"[{re.escape(sep)}\s/;]+", raw) if p.strip()]
    out: list[str] = []
    dash_chars = dash + "-~～到至"
    for part in parts:
        m = re.match(
            rf"^([A-Za-z]+)(\d+)\s*[{re.escape(dash_chars)}]\s*([A-Za-z]*)(\d+)$",
            part,
        )
        if m:
            pre, a, pre2, b = m.group(1), int(m.group(2)), m.group(3), int(m.group(4))
            if pre2 and pre2.upper() != pre.upper():
                out.append(part)
                continue
            lo, hi = (a, b) if a <= b else (b, a)
            width = max(len(m.group(2)), len(m.group(4)))
            for i in range(lo, hi + 1):
                out.append(f"{pre}{i:0{width}d}" if m.group(2).startswith("0") else f"{pre}{i}")
            continue
        glued = _glued_refdes(part)
        if glued:
            out.extend(glued)
            continue
        out.append(part)
    # 去重保序
    seen = set()
    uniq = []
    for r in out:
        k = r.upper()
        if k in seen:
            continue
        seen.add(k)
        uniq.append(r)
    return uniq


def _num(v, default=0.0) -> float:
    if v is None or v == "":
        return float(default)
    s = str(v).strip().replace(",", "")
    s = re.sub(r"[^0-9.+-]", "", s)
    try:
        return float(s) if s else float(default)
    except ValueError:
        return float(default)


_HEADER_MAP = {
    "位号": "refdes",
    "元件位号": "refdes",
    "ref": "refdes",
    "refdes": "refdes",
    "designator": "refdes",
    "p": "refdes",
    "name": "refdes",
    "x": "x",
    "x(mm)": "x",
    "坐标x": "x",
    "y": "y",
    "y(mm)": "y",
    "坐标y": "y",
    "r": "rotation",
    "旋转": "rotation",
    "角度": "rotation",
    "角度r": "rotation",
    "rotation": "rotation",
    "规格": "part",
    "规格型号": "part",
    "型号": "part",
    "part": "part",
    "comment": "part",
    "封装": "footprint",
    "footprint": "footprint",
    "贴片位置": "refdes",
    "元件位置": "refdes",
    "位号位置": "refdes",
    "物料编码": "material",
    "料号": "material",
    "mpn": "material",
    "material": "material",
    "物料描述": "desc",
    "组成用量": "qty",
    "用量": "qty",
    "数量": "qty",
    "qty": "qty",
    "quantity": "qty",
    "midx": "x",
    "midy": "y",
    "centerx": "x",
    "centery": "y",
    "center-x": "x",
    "center-y": "y",
    "center-x(mm)": "x",
    "center-y(mm)": "y",
    "center-x(mil)": "x",
    "center-y(mil)": "y",
    "center-x(in)": "x",
    "center-y(in)": "y",
    "comp_x": "x",
    "comp_y": "y",
    "comp_rotation": "rotation",
    "comp_package": "footprint",
    "placement_layer": "side",
    "subst": "subst",
    "substitute": "subst",
    "alt": "subst",
    "altpn": "subst",
    "替代": "subst",
    "替代料": "subst",
    "pnr": "part",
    "package": "footprint",
    "pkg": "footprint",
    "val": "part",
    "phi": "rotation",
    "midx(mm)": "x",
    "midy(mm)": "y",
    "cx": "x",
    "cy": "y",
    "posx": "x",
    "posy": "y",
    "locx": "x",
    "locy": "y",
    "rot": "rotation",
    "angle": "rotation",
    "orient": "rotation",
    "side": "side",
    "layer": "side",
    "skip": "skip",
    "partno": "part",
    "pn": "part",
    "value": "part",
    "barcode": "barcode",
    "lot": "lot",
    "reel": "lot",
    "stock": "stock",
    "warehouse": "warehouse",
    "wh": "warehouse",
    "feeder": "feeder",
    "slot": "feeder",
    "供料器": "feeder",
    "条码": "barcode",
    "批次": "lot",
    "库存": "stock",
    "仓库": "warehouse",
}


def _norm_header(h: str) -> str:
    s = re.sub(r"\s+", "", (h or "").strip().lower())
    s = s.replace("（", "(").replace("）", ")")
    return _HEADER_MAP.get(s, s)


_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_XLSX_SUFFIX = {".xlsx", ".xlsm", ".xltx", ".xltm"}
_XLS_SUFFIX = {".xls", ".xlt"}


def _cell_str(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if v != v:
            return ""
        iv = int(v)
        if v == iv and abs(v) < 1e15:
            return str(iv)
        return str(v)
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    return str(v).strip()


def _is_yamaha_p_data(cells: list[str]) -> bool:
    if len(cells) < 4:
        return False
    if (cells[0] or "").strip().upper() not in ("P", "C"):
        return False
    second = (cells[1] or "").strip()
    return bool(REF_TOKEN.fullmatch(second) or _glued_refdes(second))


def _looks_like_header(cells: list[str]) -> bool:
    if not cells or _is_yamaha_p_data(cells):
        return False
    mapped = [_norm_header(c) for c in cells]
    if "refdes" in mapped:
        idx = mapped.index("refdes")
        raw = cells[idx] if idx < len(cells) else ""
        if REF_TOKEN.fullmatch(raw) or _glued_refdes(raw):
            return False
        return True
    if "material" in mapped and any(k in mapped for k in ("qty", "stock", "barcode", "warehouse", "lot", "feeder")):
        return True
    return "x" in mapped and "y" in mapped


def _sheet_score(rows: list[list[str]]) -> int:
    best = 0
    for cells in rows[:80]:
        if not _looks_like_header(cells):
            continue
        mapped = [_norm_header(c) for c in cells]
        s = 0
        if "refdes" in mapped:
            s += 4
        if "x" in mapped:
            s += 2
        if "y" in mapped:
            s += 2
        if "part" in mapped:
            s += 1
        if "qty" in mapped:
            s += 1
        if "material" in mapped:
            s += 1
        if "barcode" in mapped:
            s += 1
        if "stock" in mapped:
            s += 1
        best = max(best, s)
    return best


def _pick_sheet_rows(sheets: list[list[list[str]]]) -> list[list[str]]:
    if not sheets:
        return []
    ranked = sorted(
        sheets,
        key=lambda rows: (_sheet_score(rows), sum(1 for r in rows if any(r))),
        reverse=True,
    )
    return ranked[0]


def _read_csv_rows(data: bytes) -> list[list[str]]:
    text = data.decode("utf-8-sig", errors="replace")
    if not text.strip():
        text = data.decode("gbk", errors="replace")
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t ")
    except csv.Error:
        dialect = csv.excel
    out: list[list[str]] = []
    for raw in csv.reader(text.splitlines(), dialect):
        if not raw or all(not str(c).strip() for c in raw):
            continue
        out.append([_cell_str(c) for c in raw])
    return out


def _read_xlsx_rows(path: Path) -> list[list[str]]:
    from openpyxl import load_workbook

    wb = load_workbook(filename=str(path), read_only=True, data_only=True)
    try:
        sheets: list[list[list[str]]] = []
        for ws in wb.worksheets:
            rows: list[list[str]] = []
            for row in ws.iter_rows(values_only=True):
                cells = [_cell_str(c) for c in (row or ())]
                if cells and any(cells):
                    while cells and not cells[-1]:
                        cells.pop()
                    rows.append(cells)
            sheets.append(rows)
        return _pick_sheet_rows(sheets)
    finally:
        wb.close()


def _read_xls_rows(data: bytes) -> list[list[str]]:
    import xlrd

    book = xlrd.open_workbook(file_contents=data, formatting_info=False)
    sheets: list[list[list[str]]] = []
    for i in range(book.nsheets):
        sh = book.sheet_by_index(i)
        rows: list[list[str]] = []
        for r in range(sh.nrows):
            cells = [_cell_str(sh.cell_value(r, c)) for c in range(sh.ncols)]
            if cells and any(cells):
                while cells and not cells[-1]:
                    cells.pop()
                rows.append(cells)
        sheets.append(rows)
    return _pick_sheet_rows(sheets)


def _row_from_header(cells: list[str], header: list[str]) -> TableRow | None:
    data = {}
    for k, v in zip(header, cells):
        data[k] = v
    ref = (
        data.get("refdes")
        or data.get("p")
        or data.get("material")
        or data.get("barcode")
        or data.get("part")
        or ""
    )
    if not ref or ref.startswith("#") or ref.startswith("$$"):
        return None
    return TableRow(
        refdes=ref,
        x=_num(data.get("x")),
        y=_num(data.get("y")),
        rotation=_num(data.get("rotation") or data.get("a")),
        part=data.get("part") or data.get("footprint") or data.get("material") or data.get("pnr") or "",
        extra=data,
    )


def _row_from_loose(cells: list[str]) -> TableRow | None:
    if cells[0].upper() in ("P", "C") and len(cells) >= 4:
        return TableRow(
            refdes=cells[1],
            x=_num(cells[2]),
            y=_num(cells[3]),
            rotation=_num(cells[4] if len(cells) > 4 else 0),
            part=cells[5] if len(cells) > 5 else "",
        )
    if REF_TOKEN.fullmatch(cells[0]) and len(cells) >= 3:
        return TableRow(
            refdes=cells[0],
            x=_num(cells[1]),
            y=_num(cells[2]),
            rotation=_num(cells[3] if len(cells) > 3 else 0),
            part=cells[4] if len(cells) > 4 else "",
        )
    return None


def _parse_cell_rows(raw_rows: list[list[str]]) -> list[TableRow]:
    cleaned: list[list[str]] = []
    for raw in raw_rows:
        cells = [_cell_str(c) for c in raw]
        if not cells or all(not c for c in cells):
            continue
        while cells and not cells[-1]:
            cells.pop()
        cleaned.append(cells)
    header = None
    start = 0
    for i, cells in enumerate(cleaned[:80]):
        if _looks_like_header(cells):
            header = [_norm_header(c) for c in cells]
            start = i + 1
            break
    rows: list[TableRow] = []
    if header is None:
        for cells in cleaned:
            row = _row_from_loose(cells)
            if row is not None:
                rows.append(row)
        return rows
    for cells in cleaned[start:]:
        row = _row_from_header(cells, header)
        if row is not None:
            rows.append(row)
    return rows


def _is_xlsx_bytes(data: bytes, suffix: str) -> bool:
    if suffix in _XLSX_SUFFIX:
        return True
    head = data[:8192]
    return data.startswith(b"PK") and (b"xl/" in head or b"[Content_Types].xml" in head)


def parse_table(path: str | Path) -> list[TableRow]:
    path = Path(path)
    data = path.read_bytes()
    suffix = path.suffix.lower()
    if _is_xlsx_bytes(data, suffix):
        try:
            return _parse_cell_rows(_read_xlsx_rows(path))
        except Exception:
            if data.startswith(b"PK"):
                raise
    if data.startswith(_OLE_MAGIC) or suffix in _XLS_SUFFIX:
        try:
            return _parse_cell_rows(_read_xls_rows(data))
        except Exception:
            if data.startswith(_OLE_MAGIC):
                raise
    return _parse_cell_rows(_read_csv_rows(data))


def simplify_bom(rows: list[TableRow], sep: str = ",", dash: str = "-") -> list[TableRow]:
    """按规格合并，位号展开后写入 extra['位号表']。"""
    groups: dict[str, list[TableRow]] = {}
    order: list[str] = []
    for row in rows:
        names = expand_refdes(row.refdes, sep=sep, dash=dash) or [row.refdes]
        key = (row.part or "").strip() or row.refdes
        if key not in groups:
            groups[key] = []
            order.append(key)
        for name in names:
            groups[key].append(TableRow(refdes=name, x=row.x, y=row.y, rotation=row.rotation, part=row.part))
    out = []
    for key in order:
        items = groups[key]
        refs = [i.refdes for i in items]
        head = TableRow(refdes=sep.join(refs), part=key, extra={"count": len(refs), "位号表": refs})
        out.append(head)
    return out


def merge_cad_bom(cad: list[TableRow], bom: list[TableRow], sep: str = ",", dash: str = "-") -> list[TableRow]:
    bom_map: dict[str, TableRow] = {}
    for row in bom:
        for name in expand_refdes(row.refdes, sep=sep, dash=dash) or [row.refdes]:
            bom_map[name.upper()] = row
    out = []
    for row in cad:
        hit = bom_map.get(row.refdes.upper())
        part = hit.part if hit else row.part
        out.append(TableRow(refdes=row.refdes, x=row.x, y=row.y, rotation=row.rotation, part=part))
    return out


def write_yamaha_cad(rows: list[TableRow], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["$$ YAMAHA CAD", "P,NAME,X,Y,R,PART"]
    for row in rows:
        lines.append(
            f"P,{row.refdes},{row.x:.4f},{row.y:.4f},{row.rotation:.3f},{row.part}"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_yamaha_bom(rows: list[TableRow], path: str | Path, sep: str = ",") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["位号", "数量", "规格型号"])
        for row in simplify_bom(rows, sep=sep):
            n = row.extra.get("count", 1)
            w.writerow([row.refdes, n, row.part])
    return path


def precheck_bom(rows: list[TableRow], sep: str = ",", dash: str = "-") -> dict:
    """操作前预检：展开位号、重复、数量不一致。"""
    expanded: list[str] = []
    dup = []
    mismatch = []
    seen: dict[str, int] = {}
    for i, row in enumerate(rows):
        names = expand_refdes(row.refdes, sep=sep, dash=dash)
        qty = row.extra.get("count") or row.extra.get("数量") or row.extra.get("qty")
        n = len(names)
        if qty not in (None, ""):
            try:
                q = int(float(str(qty).strip()))
            except ValueError:
                q = n
            if q != n:
                mismatch.append({"row": i, "refdes": row.refdes, "expanded": n, "qty": q})
        if not names:
            mismatch.append({"row": i, "refdes": row.refdes, "expanded": 0, "qty": 1})
        for name in names:
            key = name.upper()
            if key in seen:
                dup.append(name)
            seen[key] = i
            expanded.append(name)
    return {
        "rows": len(rows),
        "unique": len(seen),
        "expanded": len(expanded),
        "duplicates": dup,
        "mismatch": mismatch,
        "ok": not dup and not mismatch,
    }


def _ysfd_field(text, n: int) -> bytes:
    raw = str(text or "").encode("utf-8")[:n]
    return raw + b"\x00" * (n - len(raw))


def _ysfd_unpad(blob: bytes) -> str:
    return blob.split(b"\x00", 1)[0].decode("utf-8", errors="replace")


YSFD_MAGIC = b"YSFD"
YSFD_REC = 160


def _ysfd_pack_row(row: TableRow) -> bytes:
    extra = row.extra or {}
    lib = extra.get("library") or extra.get("\u5e93\u53f7") or ""
    feeder = extra.get("feeder") or extra.get("\u4f9b\u6599\u5668") or ""
    kind = extra.get("kind") or extra.get("\u79cd\u7c7b") or ""
    w = float(extra.get("width") or 0)
    h = float(extra.get("height") or 0)
    blob = (
        _ysfd_field(row.refdes, 20)
        + _ysfd_field(row.part, 32)
        + _ysfd_field(lib, 20)
        + _ysfd_field(feeder, 24)
        + _ysfd_field(kind, 24)
        + struct.pack("<5d", float(row.x or 0), float(row.y or 0), float(row.rotation or 0), w, h)
    )
    return blob.ljust(YSFD_REC, b"\x00")[:YSFD_REC]


def _ysfd_unpack_row(blob: bytes) -> TableRow:
    chunk = blob[:YSFD_REC].ljust(YSFD_REC, b"\x00")
    ref = _ysfd_unpad(chunk[0:20])
    part = _ysfd_unpad(chunk[20:52])
    lib = _ysfd_unpad(chunk[52:72])
    feeder = _ysfd_unpad(chunk[72:96])
    kind = _ysfd_unpad(chunk[96:120])
    x, y, rot, w, h = struct.unpack("<5d", chunk[120:160])
    extra = {"library": lib, "\u5e93\u53f7": lib}
    if feeder:
        extra["feeder"] = feeder
    if kind:
        extra["kind"] = kind
    if w:
        extra["width"] = w
    if h:
        extra["height"] = h
    return TableRow(refdes=ref, x=x, y=y, rotation=rot, part=part, extra=extra)


def _parse_ysfd_grid(raw: bytes) -> list[TableRow]:
    """YSFD \u5b9a\u957f\u8bb0\u5f55\u7f51\u683c\uff1a\u9b54\u6570 + \u6761\u6570 + \u6bcf\u6761 160 \u5b57\u8282\u3002"""
    if not raw.startswith(YSFD_MAGIC) or len(raw) < 12:
        return []
    _ver, recsz, n = struct.unpack_from("<HHI", raw, 4)
    if recsz != YSFD_REC or n > 200000:
        return []
    off = 12
    if len(raw) >= 14 and raw[12:14] == b"\x1a\xff":
        off = 14
    end = off + n * recsz
    if end > len(raw):
        return []
    rows: list[TableRow] = []
    for i in range(n):
        row = _ysfd_unpack_row(raw[off + i * recsz : off + (i + 1) * recsz])
        if row.refdes:
            rows.append(row)
    return rows


def write_yamaha_fdx(rows: list[TableRow], path: str | Path) -> Path:
    """Yamaha \u8bbe\u5907\u5e93 .fdx\uff1aYSFD \u5b9a\u957f\u4e8c\u8fdb\u5236\u7f51\u683c + UTF-8 P \u8bb0\u5f55\u5c9b\u3002"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["$$YAMAHA_FDX", "# COMMON\u6570\u636e\u5e93", "P,NAME,X,Y,R,PART,LIBRARY"]
    for row in rows:
        extra = row.extra or {}
        lib = extra.get("library") or extra.get("\u5e93\u53f7") or ""
        line = f"P,{row.refdes},{row.x:.4f},{row.y:.4f},{row.rotation:.3f},{row.part},{lib}"
        feeder = extra.get("feeder") or extra.get("\u4f9b\u6599\u5668") or ""
        kind = extra.get("kind") or extra.get("\u79cd\u7c7b") or ""
        w = extra.get("width")
        h = extra.get("height")
        if feeder or kind or w not in (None, "", 0, 0.0) or h not in (None, "", 0, 0.0):
            line += f",{feeder},{kind},{float(w or 0):.3f},{float(h or 0):.3f}"
        lines.append(line)
    payload = ("\n".join(lines) + "\n").encode("utf-8")
    recs = b"".join(_ysfd_pack_row(row) for row in rows)
    header = YSFD_MAGIC + struct.pack("<HHI", 1, YSFD_REC, len(rows)) + b"\x1a\xff"
    path.write_bytes(header + recs + b"\xff\xfe" + payload + b"\x00")
    return path


def _is_fdx_float(tok: str) -> bool:
    try:
        float(tok)
        return True
    except (TypeError, ValueError):
        return False


def _parse_device_lib_line(s: str) -> TableRow | None:
    """COMMON 设备库行：L,库号,名称,供料器,种类,W,H 或 序号 库号 名称 W H [T]。"""
    raw = (s or "").strip()
    if not raw or raw.startswith("#") or raw.startswith("$$"):
        return None
    up = raw.upper()
    if up.startswith("P,") or up.startswith("P\t") or up.startswith("P "):
        return None
    if up.startswith("P,NAME") or up.startswith("L,NAME"):
        return None
    if up.startswith("L,") or up.startswith("L\t") or up.startswith("L "):
        parts = [p.strip() for p in re.split(r"[,;\t]+", raw) if p.strip()]
        if parts and parts[0].upper() == "L":
            parts = parts[1:]
        if len(parts) < 2:
            return None
        lib, name = parts[0], parts[1]
        rest, nums = [], []
        for tok in parts[2:]:
            if _is_fdx_float(tok) and abs(float(tok)) <= 80:
                nums.append(float(tok))
            elif tok:
                rest.append(tok)
        feeder = rest[0] if rest else ""
        kind = rest[1] if len(rest) > 1 else ""
        w = nums[0] if nums else 0.0
        h = nums[1] if len(nums) > 1 else 0.0
        t = nums[2] if len(nums) > 2 else 0.0
        ref = name if re.match(r"^[A-Za-z]", name) else (
            lib if re.match(r"^[A-Za-z]", lib) else f"L{lib}"
        )
        return TableRow(
            refdes=ref,
            part=name,
            extra={
                "library": lib,
                "库号": lib,
                "name": name,
                "feeder": feeder,
                "kind": kind,
                "width": w,
                "height": h,
                "thickness": t,
            },
        )
    parts = (
        [p.strip() for p in re.split(r"[,;\t]+", raw) if p.strip()]
        if ("," in raw or "\t" in raw or ";" in raw)
        else raw.split()
    )
    if len(parts) < 3 or not re.fullmatch(r"\d+", parts[0]):
        return None
    idx = int(parts[0])
    tail = parts[1:]
    n_end = len(tail)
    nums: list[float] = []
    while n_end > 0 and _is_fdx_float(tail[n_end - 1]):
        nums.insert(0, float(tail[n_end - 1]))
        n_end -= 1
    head = tail[:n_end]
    if not head or len(nums) < 2 or len(nums) > 4:
        return None
    if any(abs(v) < 0.04 or abs(v) > 80 for v in nums[: min(3, len(nums))]):
        return None
    if len(head) >= 2 and re.fullmatch(r"\d{3,}", head[0]):
        lib = head[0]
        name = " ".join(head[1:])
    elif len(head) == 1:
        lib = name = head[0]
    else:
        name = head[0]
        lib = head[1]
    w, h = nums[0], nums[1]
    t = nums[2] if len(nums) > 2 else 0.0
    ref = name if re.match(r"^[A-Za-z]", name) else f"L{idx}"
    return TableRow(
        refdes=ref,
        part=name,
        extra={
            "library": lib,
            "库号": lib,
            "name": name,
            "width": w,
            "height": h,
            "thickness": t,
            "index": idx,
        },
    )


def _fdx_num(tok, default: float = 0.0) -> float:
    try:
        return float(tok)
    except (TypeError, ValueError):
        return float(default)


def _parse_p_record(parts: list[str]) -> TableRow | None:
    """P,NAME,X,Y,R,PART,LIBRARY[,FEEDER,KIND,W,H] — 库号保持原文字符串。"""
    if not parts:
        return None
    name = parts[0]
    if name.upper() in {"NAME", "REF", "REFDES", "位号", "P", "L"}:
        return None
    if not re.match(r"^[A-Za-z][A-Za-z0-9_\-]*$", name):
        return None
    x = _fdx_num(parts[1] if len(parts) > 1 else 0)
    y = _fdx_num(parts[2] if len(parts) > 2 else 0)
    rot = _fdx_num(parts[3] if len(parts) > 3 else 0)
    part = parts[4] if len(parts) > 4 else ""
    lib = parts[5] if len(parts) > 5 else ""
    extra = {"library": lib, "库号": lib}
    if len(parts) >= 8:
        extra["feeder"] = parts[6]
        extra["kind"] = parts[7]
        if len(parts) > 8:
            extra["width"] = _fdx_num(parts[8])
        if len(parts) > 9:
            extra["height"] = _fdx_num(parts[9])
    elif len(parts) == 7:
        tok = parts[6]
        if _is_fdx_float(tok) and abs(float(tok)) <= 80:
            extra["width"] = float(tok)
        elif tok:
            extra["feeder"] = tok
    return TableRow(refdes=name, x=x, y=y, rotation=rot, part=part, extra=extra)


def _parse_fdx_text(text: str) -> list[TableRow]:
    rows: list[TableRow] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("$$"):
            continue
        if s.upper().startswith("P,NAME") or s.upper().startswith("P\tNAME"):
            continue
        lib_row = _parse_device_lib_line(s)
        if lib_row is not None:
            rows.append(lib_row)
            continue
        is_p = s.startswith("P,") or s.startswith("P\t") or s.startswith("P ")
        if is_p:
            parts = [p.strip() for p in re.split(r"[,;\t]+", s)]
            if parts and parts[0].upper() == "P":
                parts = parts[1:]
            row = _parse_p_record(parts)
            if row is not None:
                rows.append(row)
            continue
        elif "," in s or "\t" in s or ";" in s:
            parts = [p.strip() for p in re.split(r"[,;\t]+", s)]
        else:
            parts = s.split()
        if not parts:
            continue
        name = parts[0]
        if name.upper() in {"NAME", "REF", "REFDES", "位号", "P", "L"}:
            continue
        if not re.match(r"^[A-Za-z][A-Za-z0-9_\-]*$", name):
            continue
        if not re.search(r"\d", name):
            continue
        nums = []
        rest = []
        for tok in parts[1:]:
            try:
                nums.append(float(tok))
            except ValueError:
                if tok:
                    rest.append(tok)
        x = nums[0] if nums else 0.0
        y = nums[1] if len(nums) > 1 else 0.0
        rot = nums[2] if len(nums) > 2 else 0.0
        part = rest[0] if rest else ""
        lib = rest[1] if len(rest) > 1 else ""
        extra = {"library": lib, "库号": lib}
        if len(rest) > 2:
            extra["feeder"] = rest[2]
        if len(rest) > 3:
            extra["kind"] = rest[3]
        if len(nums) > 3:
            extra["width"] = nums[3]
        if len(nums) > 4:
            extra["height"] = nums[4]
        rows.append(
            TableRow(
                refdes=name,
                x=x,
                y=y,
                rotation=rot,
                part=part,
                extra=extra,
            )
        )

    seen: dict[str, TableRow] = {}
    for row in rows:
        seen[(row.refdes or "").upper()] = row
    return list(seen.values())


def parse_yamaha_fdx(path: str | Path) -> list[TableRow]:
    """读回文本/二进制 FDX 中的设备记录，便于 COMMON 数据库重新链接。"""
    raw = Path(path).read_bytes()
    grid = _parse_ysfd_grid(raw)
    texts: list[str] = []
    mark = raw.find(b"$$YAMAHA_FDX")
    if mark >= 0:
        chunk = raw[mark:].rstrip(b"\x00")
        try:
            texts.append(chunk.decode("utf-8"))
        except UnicodeDecodeError:
            texts.append(chunk.decode("utf-8", errors="replace"))
    for enc in ("utf-8-sig", "utf-8", "gbk", "utf-16", "latin-1"):
        try:
            texts.append(raw.decode(enc))
        except Exception:
            continue
    buf: list[str] = []
    islands: list[str] = []
    for b in raw:
        if 32 <= b < 127:
            buf.append(chr(b))
        else:
            if len(buf) >= 3:
                islands.append("".join(buf))
            buf = []
    if len(buf) >= 3:
        islands.append("".join(buf))
    if islands:
        texts.append("\n".join(islands))
    best: list[TableRow] = []
    best_score = -1
    for blob in texts:
        rows = _parse_fdx_text(blob)
        score = sum(1 for r in rows if any(ch.isdigit() for ch in (r.refdes or "")))
        if score > best_score or (score == best_score and len(rows) > len(best)):
            best, best_score = rows, score
    if grid:
        return grid
    return best



def write_merged_csv(rows: list[TableRow], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["位号", "X(mm)", "Y(mm)", "旋转", "规格型号"])
        w.writeheader()
        for row in rows:
            w.writerow(row.as_cad())
    return path



def reconcile_placements(placements, rows, *, tol: float = 0.05) -> dict:
    """把导出的 CAD/坐标表导回来核对：按位号对齐，记录 XY 偏差。"""
    by = {r.refdes.upper(): r for r in rows if r.refdes}
    matched = 0
    missing = 0
    missing_names = []
    delta = []
    for p in placements:
        key = (p.refdes or "").upper()
        hit = by.get(key)
        if hit is None:
            missing += 1
            missing_names.append(p.refdes or "")
            continue
        matched += 1
        dx = abs(float(p.x) - float(hit.x))
        dy = abs(float(p.y) - float(hit.y))
        if dx > tol or dy > tol:
            delta.append({"refdes": p.refdes, "dx": dx, "dy": dy, "from": (p.x, p.y), "to": (hit.x, hit.y)})
        p.x = float(hit.x)
        p.y = float(hit.y)
        p.rotation = float(hit.rotation)
        if hit.part and hasattr(p, "part"):
            p.part = hit.part
    return {"matched": matched, "missing": missing, "missing_names": missing_names, "delta": delta, "ok": not delta and missing == 0}


def backup_directory(src: str | Path, dest_root: str | Path | None = None) -> Path:
    src = Path(src)
    if not src.is_dir():
        raise NotADirectoryError(str(src))
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest_root = Path(dest_root) if dest_root else src.parent
    dest = dest_root / f"{src.name}_备份_{stamp}"
    shutil.copytree(src, dest, dirs_exist_ok=False)
    return dest


def merge_done_text(report: dict) -> str:
    """演示里 CAD/BOM 合并结果行：BOM组n|CADn行 匹配n|合并完成。"""
    bom_n = int(report.get("bom") or 0)
    cad_n = int(report.get("cad") or 0)
    matched = int(report.get("matched") or 0)
    bom_only = len(report.get("bom_only") or [])
    cad_only = len(report.get("cad_only") or [])
    line1 = (
        f"BOM组{bom_n}|CAD{cad_n}行 匹配{matched}|BOM独有{bom_only} CAD独有{cad_only}"
    )
    line2 = f"合并完成：匹配{matched}|BOM独有{bom_only}CAD独有{cad_only}"
    return line1 + chr(10) + line2


def merge_result_line(index: int, row, status: str) -> str:
    """Video 16 row: n refdes x y r CAD有/BOM无 or OK."""
    name = str(getattr(row, "refdes", "") or "")
    x = float(getattr(row, "x", 0) or 0)
    y = float(getattr(row, "y", 0) or 0)
    rot = float(getattr(row, "rotation", 0) or 0)
    part = str(getattr(row, "part", "") or getattr(row, "material", "") or "")
    mid = f"{name} {part}".strip() if part and status == "OK" else name
    return f"{int(index)} {mid} {x:.2f} {y:.2f} {rot:.0f} {status}"


def merge_result_lines(cad_rows, report, *, limit: int = 200) -> list[str]:
    cad_only = {str(n).upper() for n in (report.get("cad_only") or [])}
    bom_map = report.get("map") or {}
    lines: list[str] = []
    n = 1
    for row in cad_rows or []:
        ref = str(getattr(row, "refdes", "") or "").strip()
        if not ref:
            continue
        st = "CAD有/BOM无" if ref.upper() in cad_only else "OK"
        hit = bom_map.get(ref.upper())
        part = str(getattr(row, "part", "") or "")
        if not part and hit is not None:
            part = str(getattr(hit, "part", "") or "")
        shown = TableRow(
            refdes=ref,
            x=float(getattr(row, "x", 0) or 0),
            y=float(getattr(row, "y", 0) or 0),
            rotation=float(getattr(row, "rotation", 0) or 0),
            part=part,
            extra=dict(getattr(row, "extra", None) or {}),
        )
        lines.append(merge_result_line(n, shown, st))
        n += 1
        if len(lines) >= limit:
            return lines
    for name in report.get("bom_only") or []:
        if len(lines) >= limit:
            break
        hit = bom_map.get(str(name).upper())
        dummy = TableRow(
            refdes=str(name),
            x=float(getattr(hit, "x", 0) or 0) if hit is not None else 0.0,
            y=float(getattr(hit, "y", 0) or 0) if hit is not None else 0.0,
            rotation=float(getattr(hit, "rotation", 0) or 0) if hit is not None else 0.0,
            part=str(getattr(hit, "part", "") or "") if hit is not None else "",
            extra=dict(getattr(hit, "extra", None) or {}) if hit is not None else {},
        )
        lines.append(merge_result_line(n, dummy, "BOM有/CAD无"))
        n += 1
    return lines


def show_merge_result(parent, report, cad_rows, extra: str = ""):
    """Return formatted merge text (WinForms shows it). Tk UI removed."""
    lines = merge_result_lines(cad_rows, report)
    done = merge_done_text(report)
    body = [done]
    if extra:
        body.append(str(extra))
    if not lines:
        body.append("全部匹配 OK")
    else:
        body.extend(lines)
    return "\n".join(body)


def yamaha_cad_lines(rows: list[TableRow]) -> list[str]:
    lines = []
    for i, row in enumerate(rows, 1):
        lines.append(
            f"{i} P,{row.refdes},{row.x:.4f},{row.y:.4f},{row.rotation:.3f},{row.part}"
        )
    return lines


def yamaha_bom_lines(rows: list[TableRow], sep: str = ",") -> list[str]:
    simple = simplify_bom(rows, sep=sep)
    lines = []
    for i, row in enumerate(simple, 1):
        n = row.extra.get("count", 1)
        lines.append(f"{i} {row.refdes} {n} {row.part}")
    return lines


def show_export_list(parent, header: str, lines: list[str], extra: str = ""):
    """Return formatted export text (WinForms shows it). Tk UI removed."""
    body = [str(header or "")]
    if extra:
        body.append(str(extra))
    if not lines:
        body.append("OK")
    else:
        body.extend(str(x) for x in lines)
    return "\n".join(body)


def bom_cad_report(placements, bom_rows, *, sep: str = ",", dash: str = "-") -> dict:
    """CAD 位号与 BOM 展开位号对照：匹配 / CAD独有 / BOM独有。"""
    bom_map: dict[str, TableRow] = {}
    for row in bom_rows:
        for name in expand_refdes(row.refdes, sep=sep, dash=dash) or [row.refdes]:
            if name:
                bom_map[name.upper()] = row
    cad = [(p.refdes or "").upper() for p in placements if (p.refdes or "").strip()]
    cad_set = set(cad)
    bom_set = set(bom_map)
    matched = cad_set & bom_set
    return {
        "cad": len(cad_set),
        "bom": len(bom_set),
        "matched": len(matched),
        "cad_only": sorted(cad_set - bom_set),
        "bom_only": sorted(bom_set - cad_set),
        "map": bom_map,
    }


def apply_bom_to_placements(placements, bom_rows, *, sep: str = ",", dash: str = "-") -> dict:
    report = bom_cad_report(placements, bom_rows, sep=sep, dash=dash)
    bom_map = report["map"]
    for p in placements:
        hit = bom_map.get((p.refdes or "").upper())
        if hit is None:
            continue
        if hit.part and hasattr(p, "part"):
            p.part = hit.part
        extra = hit.extra or {}
        lib = extra.get("library") or extra.get("库号") or ""
        mat = extra.get("material") or extra.get("物料编码") or extra.get("料号") or ""
        if lib and hasattr(p, "library"):
            p.library = str(lib)
        if mat and hasattr(p, "material"):
            p.material = str(mat)
        elif hit.part and hasattr(p, "material") and not getattr(p, "material", ""):
            p.material = hit.part
    return report


CAD_BOM_PROBLEM = "检测到问题！请先到BOM/CAD页手动处理（高亮行已标出）"
CAD_BOM_TITLE = "CAD/BOM"
CAD_BOM_WARN = CAD_BOM_PROBLEM
CAD_BOM_CONTINUE = "仍然继续"
CAD_BOM_CANCEL = "取消（先处理）"


def ask_cad_bom_continue(parent, detail: str = "") -> bool:
    """Return True to continue after BOM/CAD issues. WinForms shows MessageBox."""
    _ = parent
    text = CAD_BOM_PROBLEM + "\n\n" + (detail or "")
    return bool(text) and False


def cad_bom_continue_prompt(detail: str = "") -> str:
    return CAD_BOM_PROBLEM + "\n\n" + (detail or "") + "\n" + CAD_BOM_CONTINUE + " / " + CAD_BOM_CANCEL

DEFAULT_YSUP_LINE_ROOT = r"C:\YSUPLine3-555"


def ysup_line_name(line: str = "") -> str:
    """生产线3-3-C:\\YSUPLine3-555 -> 生产线3。"""
    text = str(line or "").strip()
    m = re.search(r"生产线\s*(\d+)", text)
    if m:
        return f"生产线{int(m.group(1))}"
    if "yg200" in text.lower() or text.startswith("1-yg"):
        return "生产线3"
    m = re.search(r"(\d+)", text)
    n = int(m.group(1)) if m else 3
    return f"生产线{n}"


def ysup_line_path(line: str = "", *, slot: int | None = None, root: str = "") -> str:
    """Yamaha 生产线路径：生产线3-3-C:\\YSUPLine3-555。"""
    text = str(line or "").strip()
    if re.search(r"[A-Za-z]:[\\/]", text) and "YSUPLine" in text:
        return text
    name = ysup_line_name(text)
    m = re.search(r"(\d+)", name)
    n = int(m.group(1)) if m else 3
    slot_n = int(slot) if slot is not None else n
    path = root or DEFAULT_YSUP_LINE_ROOT
    return f"{name}-{slot_n}-{path}"


WORK_TABLES = ("A工作台", "B工作台", "C工作台", "D工作台")
NOZZLE_TYPES = ("TYPE-201", "TYPE-202", "TYPE-203", "TYPE-204")


def ysup_work_table(p, *, back: bool = False) -> str:
    extra = dict(getattr(p, "extra", None) or {})
    raw = str(extra.get("work_table") or extra.get("工作台") or "").strip()
    if raw and "工作台" not in raw:
        letter = raw[0].upper() if raw else "A"
        raw = f"{letter}工作台" if letter in "ABCD" else "A工作台"
    if back:
        if raw in ("B工作台", "C工作台", "D工作台"):
            return raw
        return "B工作台"
    return raw or "A工作台"


def ysup_nozzle_type(p) -> str:
    extra = dict(getattr(p, "extra", None) or {})
    raw = str(extra.get("nozzle_type") or extra.get("TYPE") or extra.get("type") or "TYPE-201").strip()
    up = raw.upper().replace(" ", "")
    m = re.search(r"TYPE-?(\d+)", up)
    if m:
        return f"TYPE-{m.group(1)}"
    if raw.isdigit():
        return f"TYPE-{raw}"
    return "TYPE-201"


def stamp_work_table(items, table: str) -> None:
    """Write 工作台 onto each row using a fresh extra dict (avoid shared refs)."""
    name = str(table or "A工作台")
    for p in items or ():
        extra = dict(getattr(p, "extra", None) or {})
        extra["work_table"] = name
        extra.setdefault("nozzle_type", "TYPE-201")
        p.extra = extra


def ysup_placement_line(index: int, p, *, current: bool = False, back: bool = False) -> str:
    """YSUP-style CAD row: n *n X Y R 1-yg200 library 工作台 TYPE."""
    n = int(index) + 1
    star = "*" if current else ""
    extra = dict(getattr(p, "extra", None) or {})
    machine = str(extra.get("machine") or extra.get("line") or "1-yg200")
    if machine.startswith("生产线"):
        machine = "1-yg200"
    lib = str(
        getattr(p, "library", "")
        or extra.get("库号")
        or extra.get("library")
        or getattr(p, "material", "")
        or "0"
    )
    mat = str(getattr(p, "material", "") or extra.get("material") or "")
    tail = f" {lib}"
    if mat and mat != lib:
        tail += f" {mat}"
    table = ysup_work_table(p, back=back)
    ntype = ysup_nozzle_type(p)
    ref = str(getattr(p, "refdes", "") or "")
    line = (
        f"{n} {star}{n} {float(p.x):.3f} {float(p.y):.3f} "
        f"{float(getattr(p, 'rotation', 0) or 0):.3f} {machine}{tail} {table} {ntype}"
    )
    if ref:
        line += f" {ref}"
    head = str(extra.get("head") or "").strip()
    if head:
        line += f" {head}"
    return line


def ysup_count_line(items, *, machine: str = "", placed: int | None = None) -> str:
    rows = list(items or ())
    n = len(rows)
    p = n if placed is None else int(placed)
    mach = str(machine or "").strip()
    if not mach:
        extra = dict(getattr(rows[0], "extra", None) or {}) if rows else {}
        mach = str(extra.get("machine") or extra.get("line") or "1-yg200")
    if mach.startswith("生产线"):
        mach = "1-yg200"
    if not mach:
        mach = "1-yg200"
    return f"机器{mach}贴装点数[{p}]合计点数[{n}]"


def write_ysup_program(placements, path, *, machine: str = "", back: bool = False, current: int = -1) -> Path:
    """Yamaha YSUP machine program: count line + placement rows (sort chips first)."""
    from .gerview import for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = for_run(placements)
    lines = ["$$ YSUP"]
    lines.append(ysup_count_line(rows, machine=machine))
    for i, p in enumerate(rows):
        lines.append(ysup_placement_line(i, p, current=(i == int(current)), back=back))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_siemens_group(placements, path, *, group: str = "") -> Path:
    """Siemens SIPLACE group file (GerView SIEMENS_GROUP = YH_System)."""
    from .gerview import SIEMENS_GROUP, for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    name = str(group or SIEMENS_GROUP).strip() or SIEMENS_GROUP
    lines = ["$$ " + name, "P,NAME,X,Y,R,PART"]
    for p in for_run(placements):
        lines.append(
            "P,{0},{1:.4f},{2:.4f},{3:.3f},{4}".format(
                getattr(p, "refdes", "") or "",
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                float(getattr(p, "rotation", 0) or 0),
                getattr(p, "part", "") or getattr(p, "material", "") or "",
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path

