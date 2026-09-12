"""SMT production program parsers from Release ``smt-mes.zip``.

Panasonic NPM/DGS ``.crb``, Yamaha ``.ygx`` XML, and Samsung/Hanwha ``.opt``
follow the SMT-MES pipelines (LotNames / Mount / CPlaceCad).
"""

from __future__ import annotations

import re
import struct
import zipfile
from pathlib import Path

from .match import Placement

_PART_RE = re.compile(r'<Part\s+No="\s*(\d+)"\s*>(.*?)</Part>', re.I | re.S)
_MOUNT_RE = re.compile(r"<Mount\b([^>]*?)/>", re.I)
_ATTR_RE = re.compile(r'([A-Za-z_]\w*)\s*=\s*"([^"]*)"')
_SECT_RE = re.compile(r"^\[([^\]]+)\]\s*$")
_POS_RE = re.compile(r"^PositionData<(\d+)>$", re.I)
_PAT_RE = re.compile(r"^PatternData<(\d+)>$", re.I)
_PATTR_RE = re.compile(r"^PatternAttribute<(\d+)>$", re.I)
_BOARD_RE = re.compile(r"<Board_000\b([^>]*)>", re.I)
_BOARD_ANY_RE = re.compile(r"<Board_\d+\b([^>]*)>", re.I)
_BODY_TAGS = ("Part_013", "Part_016", "Part_012", "Part_014")
_REF_RE = re.compile(r"^[A-Za-z]{1,8}\d{1,5}[A-Za-z]?$")
_PN10_RE = re.compile(r"(?<!\d)(\d{10})(?!\d)")


def _attr_map(blob: str) -> dict[str, str]:
    return {m.group(1): m.group(2) for m in _ATTR_RE.finditer(blob or "")}


def _num(v, default: float = 0.0) -> float:
    try:
        return float(str(v or "").strip() or default)
    except ValueError:
        return default


def _split_row(line: str) -> list[str]:
    if "\t" in line:
        return [c.strip() for c in line.split("\t")]
    if "," in line and line.count(",") >= 2:
        return [c.strip() for c in line.split(",")]
    return [tok for tok in line.split() if tok]


def _header_map(bits: list[str]) -> dict[str, int]:
    return {re.sub(r"[^A-Za-z0-9]+", "", b).upper(): i for i, b in enumerate(bits)}


def _cell(bits: list[str], idx: dict[str, int], *keys: str) -> str:
    for k in keys:
        i = idx.get(k)
        if i is not None and i < len(bits):
            return bits[i]
    return ""


def parse_crb_text(text: str, *, path: str = "") -> list[Placement]:
    """Panasonic NPM/DGS CRB: PositionData X/Y/A plus PartsData names.

    PatternAttribute IDNUM->PNUM: overlay/BOM uses panel 1 only (SMT-MES).
    """
    skip: set[str] = set()
    parts_name: dict[str, str] = {}
    parts_spec: dict[str, str] = {}
    pnum_of: dict[str, int] = {}
    panel_xy: dict[str, tuple[float, float, float]] = {}
    section = ""
    header: dict[str, int] | None = None
    rows: list[Placement] = []
    pos_id = "1"
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _SECT_RE.match(line)
        if m:
            section = m.group(1).strip()
            header = None
            pm = _POS_RE.match(section)
            if pm:
                pos_id = pm.group(1)
            continue
        if section.upper().startswith("PARTSDATA"):
            bits = _split_row(line)
            if header is None:
                header = _header_map(bits)
                continue
            pid = _cell(bits, header, "IDNUM", "ID", "PARTS")
            name = _cell(bits, header, "NAME", "C")
            spec = _cell(bits, header, "C", "SPEC")
            if pid:
                parts_name[pid] = name or spec
                if spec and spec != name:
                    parts_spec[pid] = spec
            continue
        if _PAT_RE.match(section):
            bits = _split_row(line)
            if header is None:
                header = _header_map(bits)
                continue
            flag = _cell(bits, header, "F")
            ref = _cell(bits, header, "C", "REF", "REFDES")
            try:
                if float(flag or 0) != 0 and ref:
                    skip.add(ref.upper())
            except ValueError:
                pass
            continue
        if _PATTR_RE.match(section):
            bits = _split_row(line)
            if header is None:
                header = _header_map(bits)
                continue
            idnum = _cell(bits, header, "IDNUM", "ID")
            pnum_s = _cell(bits, header, "PNUM", "P")
            if not idnum:
                continue
            try:
                pnum_of[idnum] = int(float(pnum_s or "1"))
            except ValueError:
                pnum_of[idnum] = 1
            panel_xy[idnum] = (
                _num(_cell(bits, header, "OX")),
                _num(_cell(bits, header, "OY")),
                _num(_cell(bits, header, "ROT", "A")),
            )
            continue
        if _POS_RE.match(section) or section.upper().startswith("POSITIONDATA"):
            bits = _split_row(line)
            if header is None:
                header = _header_map(bits)
                continue
            x = _num(_cell(bits, header, "X"))
            y = _num(_cell(bits, header, "Y"))
            rot = _num(_cell(bits, header, "A", "R", "ROT", "ANGLE"))
            ref = _cell(bits, header, "C", "REF", "REFDES", "COMMENT", "PU")
            pid = _cell(bits, header, "PARTS", "PART")
            panel_id = _cell(bits, header, "B")
            if not pid and not pnum_of:
                pid = panel_id
            if pnum_of and panel_id:
                pnum = pnum_of.get(panel_id, 1)
                if pnum != 1:
                    continue
            side = _cell(bits, header, "SIDE") or ("T" if pos_id == "1" else "B")
            side = "B" if str(side).upper()[:1] in {"B", "2", "S"} else "T"
            if not ref or not re.match(r"^[A-Za-z]", ref):
                continue
            pkg = parts_name.get(pid) or parts_spec.get(pid) or ""
            extra = {"cad": "CRB", "side": side, "program": "panasonic"}
            if pid:
                extra["parts_id"] = pid
            if panel_id:
                extra["panel_id"] = panel_id
                extra["pnum"] = str(pnum_of.get(panel_id, 1))
                ox, oy, prot = panel_xy.get(panel_id, (0.0, 0.0, 0.0))
                extra["panel_ox"] = str(ox)
                extra["panel_oy"] = str(oy)
                extra["panel_rot"] = str(prot)
            if ref.upper() in skip:
                extra["skip"] = "1"
            rows.append(
                Placement(
                    ref,
                    x,
                    y,
                    rot,
                    0,
                    0.0,
                    0.0,
                    0.9,
                    "CRB",
                    part=str(pkg or ""),
                    extra=extra,
                )
            )
    return rows


def _ygx_body(blob: str) -> tuple[float, float, float]:
    bx = by = bz = 0.0
    for tag in _BODY_TAGS:
        m = re.search(r"<{0}\b([^>]*)>".format(tag), blob or "", re.I)
        if m is None:
            continue
        attrs = _attr_map(m.group(1))
        if attrs.get("BodyX"):
            bx = _num(attrs.get("BodyX"))
        if attrs.get("BodyY"):
            by = _num(attrs.get("BodyY"))
        if attrs.get("BodyZ"):
            bz = _num(attrs.get("BodyZ"))
    return bx, by, bz


def _ygx_board(text: str) -> dict[str, str]:
    m = _BOARD_RE.search(text or "") or _BOARD_ANY_RE.search(text or "")
    if m is None:
        return {}
    a = _attr_map(m.group(1))
    out: dict[str, str] = {}
    sx = a.get("SizeX") or a.get("BoardSizeX") or a.get("Length")
    sy = a.get("SizeY") or a.get("BoardSizeY") or a.get("Width")
    sz = a.get("SizeZ") or a.get("Thickness") or a.get("BoardHeight") or a.get("BoardThickness") or a.get("Height")
    ox = a.get("OriginX") or a.get("OffsetX")
    oy = a.get("OriginY") or a.get("OffsetY")
    if sx:
        out["board_x"] = str(_num(sx))
    if sy:
        out["board_y"] = str(_num(sy))
    if sz:
        out["board_z"] = str(_num(sz))
    if ox:
        out["origin_x"] = str(_num(ox))
    if oy:
        out["origin_y"] = str(_num(oy))
    return out


def parse_ygx_text(text: str, *, path: str = "") -> list[Placement]:
    """Yamaha YGX XML: Mount X/Y/R Comment=refdes, BodyX/Y, Board_000 size."""
    parts: dict[str, dict] = {}
    for m in _PART_RE.finditer(text or ""):
        body = m.group(2)
        name_m = re.search(r'PartsName="([^"]*)"', body, re.I)
        cmt_m = re.search(r'Comment="([^"]*)"', body, re.I)
        bx, by, bz = _ygx_body(body)
        parts[m.group(1)] = {
            "name": name_m.group(1) if name_m else "",
            "comment": cmt_m.group(1) if cmt_m else "",
            "w": bx,
            "h": by,
            "z": bz,
        }
    board = _ygx_board(text or "")
    side = "B" if re.search(r"(?:^|[\\/_-])(?:d2|bot|bottom|b)(?:[._-]|\.|$)", str(path or ""), re.I) else "T"
    rows: list[Placement] = []
    for m in _MOUNT_RE.finditer(text or ""):
        attrs = _attr_map(m.group(1))
        ref = attrs.get("Comment") or attrs.get("Ref") or attrs.get("Name") or ""
        if not ref:
            continue
        x = _num(attrs.get("X"))
        y = _num(attrs.get("Y"))
        rot = _num(attrs.get("R") or attrs.get("A") or attrs.get("Rotation"))
        comp = attrs.get("Comp") or attrs.get("Part") or ""
        rec = parts.get(comp) or {}
        pkg = str(rec.get("name") or "")
        cmt = str(rec.get("comment") or "")
        extra = {"cad": "YGX", "side": side, "program": "yamaha"}
        extra.update(board)
        if cmt:
            extra["comment"] = cmt
        if rec.get("z"):
            extra["thick"] = str(rec["z"])
        rows.append(
            Placement(
                ref,
                x,
                y,
                rot,
                0,
                float(rec.get("w") or 0.0),
                float(rec.get("h") or 0.0),
                0.9,
                "YGX",
                part=str(pkg or cmt or ""),
                extra=extra,
            )
        )
    return rows


def _opt_strings(data: bytes) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    pat = re.compile(rb"(?:[\x20-\x7e]|[\xa1-\xfe][\xa1-\xfe]){3,}")
    for m in pat.finditer(data):
        raw = m.group(0)
        try:
            text = raw.decode("gbk")
        except UnicodeDecodeError:
            text = raw.decode("latin-1", errors="ignore")
        out.append((m.start(), text))
    return out


def _find_opt_coords(data: bytes) -> list[tuple[float, float, float]]:
    """CPlaceCad then 82-byte records, X at +4 and Y at +8 (um)."""
    mark = data.find(b"CPlaceCad")
    if mark < 0:
        return []
    coords: list[tuple[float, float, float]] = []
    begin = mark + len(b"CPlaceCad")
    for start in range(begin, min(len(data) - 12, mark + 160)):
        hits: list[tuple[float, float, float]] = []
        pos = start
        while pos + 12 <= len(data):
            x_um, y_um = struct.unpack_from("<ii", data, pos + 4)
            if abs(x_um) > 2_000_000 or abs(y_um) > 2_000_000:
                break
            if abs(x_um) < 100 or abs(y_um) < 100:
                break
            rot = 0.0
            if pos + 16 <= len(data):
                (raw_rot,) = struct.unpack_from("<i", data, pos + 12)
                if abs(raw_rot) <= 360_000:
                    rot = raw_rot / 1000.0
            hits.append((x_um / 1000.0, y_um / 1000.0, rot))
            pos += 82
        if len(hits) > len(coords):
            coords = hits
    return coords


def parse_samsung_opt_bytes(data: bytes, *, path: str = "") -> list[Placement]:
    """Samsung/Hanwha SM .OPT: CPlaceCad int32 um coords + ASCII refdes."""
    strings = _opt_strings(data)
    refs = [t for _, t in strings if _REF_RE.match(t)]
    pns = [t for _, t in strings if _PN10_RE.fullmatch(t)]
    coords = _find_opt_coords(data)
    n = min(len(coords), len(refs)) if refs else len(coords)
    rows: list[Placement] = []
    for i, (x, y, rot) in enumerate(coords[: max(n, len(coords))]):
        ref = refs[i] if i < len(refs) else "P{0}".format(i + 1)
        pn = pns[i] if i < len(pns) else ""
        extra = {"cad": "OPT", "side": "T", "program": "samsung"}
        if pn:
            extra["partno"] = pn
        rows.append(Placement(ref, x, y, rot, 0, 0.0, 0.0, 0.9, "OPT", part=str(pn or ""), extra=extra))
    return rows


def parse_crb(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_crb_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_ygx(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_ygx_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_samsung_opt(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_samsung_opt_bytes(path.read_bytes(), path=str(path))


def parse_smt_program(path: str | Path) -> list[Placement]:
    """Load CRB / YGX / OPT or a zip that contains them (SMT-MES batch import)."""
    path = Path(path)
    if path.is_dir():
        rows: list[Placement] = []
        for child in sorted(path.rglob("*")):
            if child.is_file() and child.suffix.lower() in {".crb", ".ygx", ".opt"}:
                rows.extend(parse_smt_program(child))
        return rows
    suf = path.suffix.lower()
    if suf == ".zip":
        rows = []
        with zipfile.ZipFile(path) as zf:
            for name in zf.namelist():
                low = name.lower()
                if not low.endswith((".crb", ".ygx", ".opt")):
                    continue
                data = zf.read(name)
                if low.endswith(".opt"):
                    rows.extend(parse_samsung_opt_bytes(data, path=name))
                elif low.endswith(".ygx"):
                    rows.extend(parse_ygx_text(data.decode("utf-8", errors="replace"), path=name))
                else:
                    rows.extend(parse_crb_text(data.decode("utf-8", errors="replace"), path=name))
        return rows
    if suf == ".opt":
        return parse_samsung_opt(path)
    if suf == ".ygx":
        return parse_ygx(path)
    return parse_crb(path)
