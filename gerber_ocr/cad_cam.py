"""IPC-2581 and ODB++ component / net import.

GerView has no IPC-2581 / ODB++ pipeline in the install zip. This follows the
published IPC-2581 CadData Component/Xform + LogicalNet subset and Valor ODB++
CMP / $NETS records used by industrial CAM and SMT CAD.
"""

from __future__ import annotations

import math
import re
import shlex
from pathlib import Path
from xml.etree import ElementTree as ET

from .match import Placement

CMP_RE = re.compile(
    r"^CMP\s+\S+\s+([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s+\S+\s+\S+\s+(\S+)",
    re.I,
)
COMP_RE = re.compile(
    r"^(?:COMP|COMPONENT)\s+(\S+)\s+([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)",
    re.I,
)
ODB_PIN_RE = re.compile(
    r"^([A-Za-z]{1,8}\d{1,5}[A-Za-z]?)\s*[-._]\s*(\S+)$"
)
ODB_PIN_WS_RE = re.compile(
    r"^([A-Za-z]{1,8}\d{1,5}[A-Za-z]?)\s+(\S+)$"
)


def _local(tag: str) -> str:
    return str(tag or "").split("}")[-1]


def _attr(el, *names: str) -> str:
    for name in names:
        for key, val in (el.attrib or {}).items():
            if _local(key).lower() == name.lower() and val not in (None, ""):
                return str(val)
    return ""


def _float(text, default: float = 0.0) -> float:
    try:
        return float(str(text or "").strip() or default)
    except ValueError:
        return default


def _xml_field(el, *names: str) -> str:
    v = _attr(el, *names)
    if v:
        return v
    want = {n.lower() for n in names}
    for ch in list(el):
        if _local(ch.tag).lower() in want:
            t = (ch.text or "").strip()
            if t:
                return t
    return ""


def _place_local(lx: float, ly: float, ex: float, ey: float, ang: float, *, mirror: bool = False) -> tuple[float, float]:
    if mirror:
        lx = -float(lx)
    else:
        lx = float(lx)
    rad = math.radians(float(ang) or 0.0)
    c, s = math.cos(rad), math.sin(rad)
    return ex + lx * c - ly * s, ey + lx * s + ly * c


def _ipc2581_scale(root) -> float:
    for el in root.iter():
        name = _local(el.tag)
        if name not in {"CadHeader", "Header", "CadData"}:
            continue
        units = _attr(el, "units", "unit")
        if not units:
            for ch in el:
                if _local(ch.tag).lower() in {"units", "unit"} and (ch.text or "").strip():
                    units = (ch.text or "").strip()
                    break
        up = (units or "").upper()
        if "INCH" in up or up in {"IN", "IMPERIAL"}:
            return 25.4
        if units:
            return 1.0
    return 1.0


def parse_ipc2581_text(text: str) -> list[Placement]:
    root = ET.fromstring(text)
    scale = _ipc2581_scale(root)
    bom: dict[str, str] = {}
    pkgs: dict[str, float] = {}
    for el in root.iter():
        name = _local(el.tag)
        if name == "Package":
            n = _attr(el, "name", "nameRef")
            h = _attr(el, "height", "heightMm", "bodyHeight")
            if not h:
                for ch in el:
                    if _local(ch.tag).lower() in {"height", "thickness", "bodyheight"}:
                        h = (ch.text or "").strip() or _attr(ch, "value")
                        break
            if n and h:
                pkgs[str(n).lower()] = _float(h) * scale
            continue
        if name in {"BomItem", "BomItemRef"}:
            ref = _attr(el, "refDes", "OEMDesignNumberRef", "refdes")
            part = _attr(el, "internalPartNumber", "packageRef", "value")
            for ch in el.iter():
                if _local(ch.tag) == "Text" and (
                    _attr(ch, "name").upper() in {"VALUE", "PART", "PN"} or not part
                ):
                    if (ch.text or "").strip():
                        part = (ch.text or "").strip()
            if ref:
                bom[ref.upper()] = part or bom.get(ref.upper(), "")
    rows: list[Placement] = []
    for el in root.iter():
        name = _local(el.tag)
        if name != "Component":
            continue
        ref = _attr(el, "refDes", "refdes")
        if not ref:
            continue
        pkg = _attr(el, "packageRef", "package", "footprint")
        layer = _attr(el, "layerRef", "layer", "side")
        x = y = rot = 0.0
        for ch in el:
            if _local(ch.tag) in {"Xform", "Location", "Transform"}:
                x = _float(_attr(ch, "x", "X")) * scale
                y = _float(_attr(ch, "y", "Y")) * scale
                rot = _float(_attr(ch, "rotation", "rot", "angle"))
        part = bom.get(ref.upper(), "") or pkg
        extra = {"cad": "IPC-2581"}
        zh = pkgs.get(str(pkg or "").lower())
        if zh:
            extra["comp_height"] = str(round(zh, 4))
        if layer:
            extra["side"] = (
                "B"
                if str(layer).upper()[:1] in {"B", "D"} or "BOTTOM" in layer.upper()
                else "T"
            )
        pins = []
        for ch in el.iter():
            if _local(ch.tag) != "Pin":
                continue
            pn = _attr(ch, "number", "name", "pinNumber") or str(len(pins) + 1)
            px = _attr(ch, "x", "X")
            py = _attr(ch, "y", "Y")
            if px == "" or py == "":
                for loc in ch:
                    if _local(loc.tag) in {"Xform", "Location", "Transform"}:
                        px = _attr(loc, "x", "X")
                        py = _attr(loc, "y", "Y")
                        break
            if px == "" or py == "":
                continue
            pins.append({"pin": pn, "x": _float(px) * scale, "y": _float(py) * scale})
        if pins:
            extra["pins"] = pins
            extra["pin"] = str(pins[0].get("pin") or "1")
            extra["polar_x"] = str(round(pins[0]["x"] - x, 4))
            extra["polar_y"] = str(round(pins[0]["y"] - y, 4))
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
                "IPC-2581",
                part=part,
                extra=extra,
            )
        )
    return rows

def parse_ipc2581(path: str | Path) -> list[Placement]:
    return parse_ipc2581_text(Path(path).read_text(encoding="utf-8", errors="replace"))


def parse_ipc2581_nets_text(text: str) -> list[dict]:
    root = ET.fromstring(text)
    rows: list[dict] = []
    for el in root.iter():
        if _local(el.tag) != "LogicalNet":
            continue
        net = _attr(el, "name", "Name") or (el.text or "").strip()
        if not net:
            continue
        for ch in el.iter():
            if _local(ch.tag) != "PinRef":
                continue
            ref = _attr(ch, "componentRef", "refDes", "refdes")
            pin = _attr(ch, "pin", "pinNumber", "name")
            if ref:
                rows.append({"refdes": ref, "pin": pin, "net": net})
    return rows


def parse_ipc2581_nets(path: str | Path) -> list[dict]:
    return parse_ipc2581_nets_text(Path(path).read_text(encoding="utf-8", errors="replace"))


def parse_ipc2581_outline_text(text: str) -> tuple[float, float, float, float] | None:
    root = ET.fromstring(text)
    scale = _ipc2581_scale(root)
    xs: list[float] = []
    ys: list[float] = []
    for el in root.iter():
        if _local(el.tag) not in {"Profile", "Outline", "BoardOutline", "Contour"}:
            continue
        for ch in el.iter():
            if _local(ch.tag) not in {"PolyStep", "Vertex", "Point"}:
                continue
            x, y = _attr(ch, "x", "X"), _attr(ch, "y", "Y")
            if x == "" or y == "":
                continue
            xs.append(_float(x) * scale)
            ys.append(_float(y) * scale)
    if len(xs) < 2:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def parse_ipc2581_outline(path: str | Path):
    return parse_ipc2581_outline_text(Path(path).read_text(encoding="utf-8", errors="replace"))


_LAYER_ROLE = {
    "paste": "paste",
    "solderpaste": "paste",
    "silk": "silk",
    "legend": "silk",
    "silkscreen": "silk",
    "soldermask": "mask",
    "mask": "mask",
    "copper": "copper",
    "signal": "copper",
    "conductor": "copper",
    "drill": "copper",
    "outline": "outline",
    "profile": "outline",
    "document": "outline",
    "component": "outline",
}


def parse_ipc2581_layers_text(text: str) -> list[dict]:
    root = ET.fromstring(text)
    rows: list[dict] = []
    for el in root.iter():
        if _local(el.tag) != "Layer":
            continue
        name = _attr(el, "name", "nameRef")
        if not name:
            continue
        fn = (
            _attr(el, "layerFunction", "function", "type")
            or _attr(el, "span")
        )
        side = _attr(el, "side")
        role = ""
        low = (fn + " " + name).lower()
        for key, role_n in _LAYER_ROLE.items():
            if key in low:
                role = role_n
                break
        extra = {
            "name": name,
            "function": fn,
            "side": (
                "B"
                if side.upper()[:1] in {"B", "D"} or "BOT" in side.upper()
                else "T"
            )
            if side
            else "",
            "role": role,
            "thickness": _attr(el, "thickness", "thick"),
            "material": _attr(el, "material", "materialRef"),
        }
        if not extra["thickness"]:
            for ch in el:
                if _local(ch.tag).lower() in {"thickness", "thick"}:
                    extra["thickness"] = (ch.text or "").strip() or _attr(ch, "value")
                    break
        rows.append(extra)
    return rows


def parse_ipc2581_layers(path: str | Path) -> list[dict]:
    return parse_ipc2581_layers_text(Path(path).read_text(encoding="utf-8", errors="replace"))


def stamp_board_box(placements, box) -> None:
    if not box:
        return
    bw = round(float(box[2]) - float(box[0]), 4)
    bh = round(float(box[3]) - float(box[1]), 4)
    for p in placements or []:
        extra = dict(getattr(p, "extra", None) or {})
        extra["board_w"] = str(bw)
        extra["board_h"] = str(bh)
        p.extra = extra


def stamp_board_thickness(placements, thick) -> None:
    if thick in (None, ""):
        return
    try:
        t = str(round(float(thick), 4))
    except (TypeError, ValueError):
        return
    for p in placements or []:
        extra = dict(getattr(p, "extra", None) or {})
        extra["board_t"] = t
        p.extra = extra

def parse_odb_components_text(text: str, *, packages=None, nets=None) -> list[Placement]:
    """Valor ODB++ <layer>/components CMP + PRP + TOP (spec + extra-N dumps)."""
    rows: list[Placement] = []
    pkg = ""
    last = None
    attr_names: dict[int, str] = {}
    scale = 1.0
    packages = list(packages or [])
    nets = list(nets or [])
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        up = line.upper()
        if up.startswith("UNITS"):
            if "INCH" in up:
                scale = 25.4
            elif re.search(r"MILS?\b", up):
                scale = 0.0254
            else:
                scale = 1.0
            continue
        if line.startswith("#"):
            continue
        if line.startswith("@") and len(line) > 2:
            bits = line.split()
            try:
                attr_names[int(bits[0][1:])] = bits[1].lstrip(".") if len(bits) > 1 else ""
            except ValueError:
                pass
            continue
        if line.upper().startswith("PRP"):
            m = re.match(r"PRP\s+(\S+)\s+'([^']*)'", line, re.I)
            name, val = "", ""
            if m:
                name, val = m.group(1).upper(), m.group(2).strip()
            elif "PACKAGE" in up:
                m2 = re.search(r"['\"]([^'\"]+)['\"]", line)
                pkg = (m2.group(1) if m2 else line.split()[-1]).strip()
                if last is not None and pkg and not last.part:
                    last.part = pkg
                continue
            else:
                continue
            if last is None:
                if name == "PACKAGE":
                    pkg = val
                continue
            extra = dict(last.extra or {})
            if name in {"VALUE", "PART_NUMBER", "IPN"} and val:
                if not last.part or last.part in {"???", "-"}:
                    last.part = val
                extra[name.lower()] = val
            elif name == "PACKAGE" and val:
                pkg = val
                extra["footprint"] = val
                if not last.part:
                    last.part = val
            elif name in {"HEIGHT", "COMP_HEIGHT"} and val:
                try:
                    extra["comp_height"] = str(round(float(val) * (scale if scale != 1.0 else 1.0), 4))
                except ValueError:
                    extra["comp_height"] = val
            last.extra = extra
            continue
        parsed = _parse_odb_cmp_line(line)
        if parsed:
            ref = parsed["ref"]
            part = parsed["part"] or pkg
            pkg_ref = parsed["pkg_ref"]
            try:
                idx = int(pkg_ref)
                if 0 <= idx < len(packages) and packages[idx]:
                    extra_fp = packages[idx]
                    if not part or part in {"???", "-"}:
                        part = extra_fp
                else:
                    extra_fp = ""
            except ValueError:
                extra_fp = str(pkg_ref or "")
            extra = {"cad": "ODB++"}
            if parsed["mirror"] == "M":
                extra["side"] = "B"
            if extra_fp:
                extra["footprint"] = extra_fp
            if parsed["attr"] and "=" not in parsed["attr"]:
                part = parsed["attr"].split()[0] or part
            elif parsed["attr"]:
                for chunk in parsed["attr"].split(","):
                    chunk = chunk.strip()
                    if "=" not in chunk:
                        continue
                    k, _, v = chunk.partition("=")
                    try:
                        an = attr_names.get(int(k.strip()), "")
                    except ValueError:
                        continue
                    if an.replace("_", "") in {"compheight", "height"}:
                        try:
                            extra["comp_height"] = str(round(float(v) * (1.0 if scale == 1.0 else scale), 4))
                        except ValueError:
                            extra["comp_height"] = v
            p = Placement(
                ref,
                parsed["x"] * scale,
                parsed["y"] * scale,
                parsed["rot"],
                0,
                0.0,
                0.0,
                0.9,
                "ODB++",
                part=part or pkg,
                extra=extra,
            )
            rows.append(p)
            last = p
            continue
        m = COMP_RE.match(line)
        if m:
            p = Placement(
                m.group(1),
                float(m.group(2)) * scale,
                float(m.group(3)) * scale,
                float(m.group(4)),
                0,
                0.0,
                0.0,
                0.9,
                "ODB++",
                part=pkg,
                extra={"cad": "ODB++"},
            )
            rows.append(p)
            last = p
            continue
        if last is not None and up.startswith("TOP "):
            bits = line.split()
            if len(bits) >= 8:
                pin = bits[-1]
                try:
                    net_i = int(bits[6])
                except (ValueError, IndexError):
                    net_i = -1
                extra = dict(last.extra or {})
                pins = list(extra.get("pins") or []) if isinstance(extra.get("pins"), list) else []
                rec = {"pin": pin}
                if 0 <= net_i < len(nets):
                    rec["net"] = nets[net_i]
                    extra["net"] = extra.get("net") or nets[net_i]
                pins.append(rec)
                extra["pins"] = pins
                last.extra = extra
    return rows


def _parse_odb_cmp_line(line: str) -> dict | None:
    body, _, attr = line.partition(";")
    bits = body.split()
    if len(bits) < 6 or bits[0].upper() != "CMP":
        return None
    try:
        x, y, rot = float(bits[2]), float(bits[3]), float(bits[4])
    except (ValueError, IndexError):
        return None
    rest = bits[5:]
    mirror = "N"
    if rest and rest[0].upper() in {"N", "M"}:
        mirror = rest[0].upper()
        rest = rest[1:]
    if (
        rest
        and rest[0].upper() in {"N", "M", "TOP", "BOT", "BOTTOM", "T", "B"}
        and len(rest) >= 2
        and re.match(r"^[A-Za-z]", rest[1])
    ):
        rest = rest[1:]
    if not rest:
        return None
    ref = rest[0]
    part = rest[1] if len(rest) > 1 and rest[1] not in {"???", "-", "."} else ("" if len(rest) <= 1 else "")
    if len(rest) > 1 and rest[1] not in {"???", "-", "."}:
        part = rest[1]
    return {
        "pkg_ref": bits[1],
        "x": x,
        "y": y,
        "rot": rot,
        "mirror": mirror,
        "ref": ref,
        "part": part,
        "attr": attr.strip(),
    }


def find_odb_eda(path: str | Path) -> Path | None:
    path = Path(path)
    if path.is_file() and path.name.lower() == "data" and path.parent.name.lower() == "eda":
        return path
    start = path if path.is_dir() else path.parent
    cur = start
    for _ in range(8):
        for cand in (
            cur / "eda" / "data",
            cur / "pcb" / "eda" / "data",
            cur / "steps" / "pcb" / "eda" / "data",
        ):
            if cand.is_file():
                return cand
        nxt = cur.parent
        if nxt == cur:
            break
        cur = nxt
    if start.is_dir():
        for child in start.rglob("data"):
            if child.is_file() and child.parent.name.lower() == "eda":
                return child
    return None


def parse_odb_eda_text(text: str) -> dict:
    packages: list[str] = []
    nets: list[str] = []
    scale = 1.0
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        up = line.upper()
        if up.startswith("UNITS"):
            if "INCH" in up:
                scale = 25.4
            elif re.search(r"MILS?\b", up):
                scale = 0.0254
            else:
                scale = 1.0
            continue
        if up.startswith("PKG "):
            bits = line.split()
            if len(bits) >= 2:
                packages.append(bits[1])
            continue
        if up.startswith("NET "):
            name = line.split(None, 1)[-1].split(";", 1)[0].strip()
            if name:
                nets.append(name)
    return {"packages": packages, "nets": nets, "scale": scale}


def parse_odb_eda(path: str | Path) -> dict:
    hit = find_odb_eda(path)
    if hit is None or not hit.is_file():
        return {"packages": [], "nets": [], "scale": 1.0}
    return parse_odb_eda_text(hit.read_text(encoding="latin-1", errors="replace"))


def parse_odb_job(path: str | Path) -> list[Placement]:
    """Read an ODB++ job folder or a single components file."""
    path = Path(path)
    eda = parse_odb_eda(path)
    pkgs, nets = list(eda.get("packages") or []), list(eda.get("nets") or [])
    if path.is_file():
        return parse_odb_components_text(
            path.read_text(encoding="latin-1", errors="replace"),
            packages=pkgs,
            nets=nets,
        )
    rows: list[Placement] = []
    names = ("components", "comp_+_top", "comp_+_bot", "comp_-_top", "comp_-_bot")
    for child in path.rglob("*"):
        if not child.is_file():
            continue
        low = child.name.lower()
        if low == "data" and child.parent.name.lower() == "eda":
            continue
        if low in names or low.startswith("comp_+") or low.startswith("comp_-"):
            rows.extend(
                parse_odb_components_text(
                    child.read_text(encoding="latin-1", errors="replace"),
                    packages=pkgs,
                    nets=nets,
                )
            )
    seen = set()
    out = []
    for p in rows:
        key = (p.refdes.upper(), round(p.x, 4), round(p.y, 4))
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out

def _odb_pin(line: str) -> tuple[str, str]:
    body = line.split(";", 1)[0].strip()
    m = ODB_PIN_RE.match(body) or ODB_PIN_WS_RE.match(body)
    if m:
        return m.group(1), m.group(2)
    return "", ""


def parse_odb_nets_text(text: str) -> list[dict]:
    rows: list[dict] = []
    net = ""
    in_nets = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        up = line.upper()
        if up.startswith("$NETS"):
            in_nets = True
            net = ""
            continue
        if up.startswith("$") and not up.startswith("$NETS"):
            in_nets = False
            net = ""
            continue
        if line == "$":
            net = ""
            continue
        if up.startswith("NET "):
            net = line.split(None, 1)[-1].split(";", 1)[0].strip()
            in_nets = True
            continue
        if not in_nets:
            continue
        if not net:
            net = line.split(";", 1)[0].strip()
            continue
        ref, pin = _odb_pin(line)
        if ref:
            rows.append({"refdes": ref, "pin": pin, "net": net})
    return rows


def parse_odb_nets(path: str | Path) -> list[dict]:
    path = Path(path)
    files: list[Path] = []
    if path.is_file():
        files.append(path)
        if path.parent.is_dir():
            files.extend(p for p in path.parent.rglob("*") if p.is_file())
    elif path.is_dir():
        files.extend(p for p in path.rglob("*") if p.is_file())
    rows: list[dict] = []
    seen_files = set()
    for child in files:
        key = str(child.resolve()) if child.exists() else str(child)
        if key in seen_files:
            continue
        seen_files.add(key)
        low = child.name.lower()
        if not (
            "netlist" in low
            or low in {"net", "cadnet", "nets"}
            or low.endswith(".net")
        ):
            continue
        try:
            text = child.read_text(encoding="latin-1", errors="replace")
        except OSError:
            continue
        rows.extend(parse_odb_nets_text(text))
    return rows


def apply_cad_placements(existing, imported) -> tuple[list[Placement], dict]:
    """Overlay CAD coords/part onto grab results, or take CAD as the job."""
    imported = list(imported or [])
    existing = list(existing or [])
    if not existing:
        return imported, {"matched": 0, "added": len(imported), "count": len(imported)}
    by = {(p.refdes or "").upper(): p for p in imported if p.refdes}
    existing_refs = {(p.refdes or "").upper() for p in existing if p.refdes}
    matched = 0
    for p in existing:
        hit = by.get((p.refdes or "").upper())
        if hit is None:
            continue
        p.x = float(hit.x)
        p.y = float(hit.y)
        p.rotation = float(hit.rotation)
        if hit.part:
            p.part = hit.part
        extra = dict(getattr(p, "extra", None) or {})
        extra.update(dict(getattr(hit, "extra", None) or {}))
        extra["cad"] = hit.match or extra.get("cad") or "CAD"
        p.extra = extra
        if hit.match:
            p.match = hit.match
        matched += 1
    added = [p for p in imported if (p.refdes or "").upper() not in existing_refs]
    out = existing + added
    return out, {"matched": matched, "added": len(added), "count": len(out)}


def apply_cad_nets(placements, records) -> dict:
    by_ref: dict[str, list[dict]] = {}
    for rec in records or []:
        rd = str(rec.get("refdes") or "").upper()
        if rd:
            by_ref.setdefault(rd, []).append(rec)
    n = 0
    for p in placements or []:
        hits = by_ref.get(str(getattr(p, "refdes", "") or "").upper()) or []
        if not hits:
            continue
        extra = dict(getattr(p, "extra", None) or {})
        extra["net"] = str(hits[0].get("net") or "")
        if hits[0].get("pin"):
            extra["pin"] = str(hits[0].get("pin") or "")
        p.extra = extra
        n += 1
    return {"matched": n, "records": len(records or [])}


GENCAD_PLACE_RE = re.compile(
    r"PLACE\s+([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)",
    re.I,
)
GENCAD_ONE_RE = re.compile(
    r"^(\S+)\s+(\S+)\s+([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)"
    r"\s+([+-]?\d+(?:\.\d+)?)(?:\s+(\S+))?",
    re.I,
)


def _gencad_flush(cur: dict | None, rows: list[Placement]) -> None:
    if not cur or not cur.get("refdes"):
        return
    extra = {"cad": "GenCAD"}
    if cur.get("side"):
        extra["side"] = cur["side"]
    rows.append(
        Placement(
            cur["refdes"],
            float(cur.get("x") or 0),
            float(cur.get("y") or 0),
            float(cur.get("rot") or 0),
            0,
            0.0,
            0.0,
            0.9,
            "GenCAD",
            part=str(cur.get("part") or ""),
            extra=extra,
        )
    )


def parse_gencad_text(text: str) -> list[Placement]:
    """GenCAD $COMPONENTS (PADS / CAM350 / SMT CAD interchange)."""
    rows: list[Placement] = []
    in_comp = False
    cur = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        up = line.upper()
        if up in {"$", "$$"}:
            _gencad_flush(cur, rows)
            cur = None
            continue
        if up.startswith("$COMPONENTS"):
            in_comp = True
            cur = None
            continue
        if up.startswith("$"):
            _gencad_flush(cur, rows)
            cur = None
            in_comp = False
            continue
        if not in_comp:
            continue
        if up.startswith("PLACE"):
            m = GENCAD_PLACE_RE.search(line)
            if m and cur is not None:
                cur["x"] = float(m.group(1))
                cur["y"] = float(m.group(2))
            continue
        if up.startswith("ROTATION") or up.startswith("ROT "):
            if cur is not None:
                cur["rot"] = _float(line.split()[-1])
            continue
        if up.startswith("PACK") or up.startswith("DEVICE") or up.startswith("SHAPE"):
            if cur is not None:
                cur["part"] = line.split(None, 1)[-1].strip().strip("'\"")
            continue
        if up.startswith("LAYER") or up.startswith("INSERT"):
            if cur is not None:
                tok = line.split()[-1].upper()
                cur["side"] = "B" if tok[:1] in {"B", "D"} or "BOT" in tok else "T"
            continue
        m = GENCAD_ONE_RE.match(line)
        if m and not line.upper().startswith(("PLACE", "ROT", "PACK", "LAYER", "INSERT", "DEVICE", "SHAPE")):
            _gencad_flush(cur, rows)
            cur = {
                "refdes": m.group(1),
                "part": m.group(2),
                "x": float(m.group(3)),
                "y": float(m.group(4)),
                "rot": float(m.group(5)),
                "side": "B" if (m.group(6) or "").upper()[:1] in {"B", "D"} else ("T" if m.group(6) else ""),
            }
            continue
        if not any(up.startswith(k) for k in ("PLACE", "ROT", "PACK", "LAYER", "INSERT", "DEVICE", "SHAPE")):
            _gencad_flush(cur, rows)
            cur = {"refdes": line.split()[0], "x": 0.0, "y": 0.0, "rot": 0.0, "part": "", "side": ""}
    _gencad_flush(cur, rows)
    return rows


def parse_gencad(path: str | Path) -> list[Placement]:
    return parse_gencad_text(Path(path).read_text(encoding="utf-8", errors="replace"))


def _gencad_unit_scale(text: str) -> float:
    m = re.search(r"(?im)^\s*UNITS?\s+(\S+)", text or "")
    if not m:
        return 1.0
    u = m.group(1).upper()
    if "MIL" in u:
        return 0.0254
    if "INCH" in u or u in {"IN", "IMP", "IMPERIAL"}:
        return 25.4
    return 1.0


def _gencad_geom(bits: list[str]):
    joined = " ".join(bits).upper()
    nums = []
    for tok in bits:
        try:
            nums.append(float(tok))
        except ValueError:
            continue
    if "CIRCLE" in joined or "ROUND" in joined or "ANNULAR" in joined:
        d = abs(nums[-1]) if nums else 0.5
        if d <= 0:
            d = 0.5
        return "C", d, d
    if "SQUARE" in joined:
        d = abs(nums[-1]) if nums else 0.5
        if d <= 0:
            d = 0.5
        return "R", d, d
    if "OBLONG" in joined or "OVAL" in joined:
        w = abs(nums[-2]) if len(nums) >= 2 else (abs(nums[-1]) if nums else 0.5)
        h = abs(nums[-1]) if nums else w
        if w <= 0:
            w = h or 0.5
        if h <= 0:
            h = w
        return "O", w, h
    if "RECT" in joined or "FINGER" in joined:
        w = abs(nums[-2]) if len(nums) >= 2 else (abs(nums[-1]) if nums else 0.5)
        h = abs(nums[-1]) if nums else w
        if w <= 0:
            w = h or 0.5
        if h <= 0:
            h = w
        return "R", w, h
    return None


def _gencad_pin(line: str):
    bits = line.split()
    if len(bits) < 4 or bits[0].upper() != "PIN":
        return None
    pin = bits[1]
    padstack = ""
    nums = []
    for tok in bits[2:]:
        try:
            nums.append(float(tok))
        except ValueError:
            if tok.upper() not in {"TOP", "BOTTOM", "BOT", "FRONT", "BACK", "ALL", "S", "P"}:
                padstack = tok
    if len(nums) < 2:
        return None
    if len(nums) >= 4 and abs(nums[0] - int(nums[0])) < 1e-9 and int(nums[0]) in {0, 1, 2}:
        x, y = nums[1], nums[2]
        rot = nums[3]
    else:
        x, y = nums[0], nums[1]
        rot = nums[2] if len(nums) > 2 else 0.0
    return pin, x, y, rot, padstack


def parse_gencad_pads_text(text: str, *, path: str = "gencad") -> "GerberLayer":
    """GenCAD $PADSTACKS / $SHAPES instantiated at $COMPONENTS (mm)."""
    from .gerber import Aperture, Flash, GerberLayer

    flashes: list[Flash] = []
    apertures: dict[int, Aperture] = {}
    next_d = 10
    d_of: dict[tuple, int] = {}
    layer_name = Path(path).stem or "gencad"
    scale = _gencad_unit_scale(text)

    def dcode(kind: str, w: float, h: float) -> int:
        nonlocal next_d
        key = (kind, round(w, 4), round(h, 4))
        if key not in d_of:
            apertures[next_d] = Aperture(next_d, kind, w, h)
            d_of[key] = next_d
            next_d += 1
        return d_of[key]

    padstacks: dict[str, tuple] = {}
    shapes: dict[str, list] = {}
    section = ""
    cur = ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        up = line.upper()
        if up.startswith("$PADSTACK"):
            section = "PAD"
            cur = ""
            continue
        if up.startswith("$SHAPE"):
            section = "SHAPE"
            cur = ""
            continue
        if up.startswith("$"):
            section = ""
            cur = ""
            continue
        bits = line.split()
        if section == "PAD":
            if bits[0].upper() == "PADSTACK" and len(bits) > 1:
                cur = bits[1]
                continue
            geom = _gencad_geom(bits)
            if geom is not None and cur:
                padstacks[cur] = geom
                continue
            if geom is None:
                cur = bits[0]
                continue
        if section == "SHAPE":
            if bits[0].upper() == "SHAPE" and len(bits) > 1:
                cur = bits[1]
                shapes.setdefault(cur, [])
                continue
            pin = _gencad_pin(line)
            if pin is not None:
                if not cur:
                    continue
                pname, lx, ly, prot, ps = pin
                geom = padstacks.get(ps) or ("R", 0.5, 0.5)
                shapes.setdefault(cur, []).append((lx * scale, ly * scale, geom[1] * scale if geom[0] else 0.5, geom[2] * scale, geom[0], pname))
                continue
            if bits[0].upper() == "INSERT":
                continue
            if not any(bits[0].upper().startswith(k) for k in ("PIN", "INSERT", "LINE", "ARC", "CIRCLE", "RECT")):
                cur = bits[0]
                shapes.setdefault(cur, [])
    for p in parse_gencad_text(text):
        name = str(getattr(p, "part", "") or "")
        extra = dict(getattr(p, "extra", None) or {})
        key = extra.get("footprint") or name
        pads = shapes.get(key) or shapes.get(name) or []
        if not pads:
            continue
        ex = float(getattr(p, "x", 0) or 0) * scale
        ey = float(getattr(p, "y", 0) or 0) * scale
        ang = float(getattr(p, "rotation", 0) or 0)
        mirror = str(extra.get("side") or "T")[:1].upper() == "B"
        for lx, ly, w, h, kind, pin in pads:
            bx, by = _place_local(lx, ly, ex, ey, ang, mirror=mirror)
            d = dcode(kind, w, h)
            flashes.append(Flash(layer_name, bx, by, w, h, kind, d, (), "", getattr(p, "refdes", "") or "", "", pin))
    return GerberLayer(
        path=str(path),
        unit="MM",
        decimals=4,
        apertures=apertures,
        flashes=flashes,
        regions=[],
        draws=[],
        layers=[layer_name],
        source_names=[layer_name, "gencad"],
    )


def parse_gencad_pads(path: str | Path):
    path = Path(path)
    return parse_gencad_pads_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_gencad_nets_text(text: str) -> list[dict]:
    rows: list[dict] = []
    in_sig = False
    net = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        up = line.upper()
        if up.startswith("$SIGNALS") or up.startswith("$NETS"):
            in_sig = True
            net = ""
            continue
        if up in {"$", "$$"}:
            net = ""
            continue
        if up.startswith("$"):
            in_sig = False
            net = ""
            continue
        if not in_sig:
            continue
        if not net:
            net = line.split()[0]
            continue
        parts = line.split()
        if len(parts) >= 2:
            rows.append({"refdes": parts[0], "pin": parts[1], "net": net})
        else:
            ref, pin = _odb_pin(line)
            if ref:
                rows.append({"refdes": ref, "pin": pin, "net": net})
    return rows


def parse_gencad_nets(path: str | Path) -> list[dict]:
    return parse_gencad_nets_text(Path(path).read_text(encoding="utf-8", errors="replace"))


def parse_idf_text(text: str) -> list[Placement]:
    """IDF 2.0 / 3.0 .ELECTRICAL / .PLACEMENT (MCAD-ECAD, industrial SMT)."""
    scale = 1.0
    section = ""
    rows: list[Placement] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        up = line.upper()
        if up.startswith(".HEADER"):
            section = "header"
            continue
        if up.startswith(".ELECTRICAL") or up.startswith(".PLACEMENT"):
            section = "place"
            continue
        if up.startswith(".END"):
            section = ""
            continue
        if section == "header":
            token = line.split()[0].upper() if line.split() else ""
            if token in {"MM", "MILLIMETER", "MILLIMETRE"}:
                scale = 1.0
            elif token in {"THOU", "MIL"}:
                scale = 0.0254
            elif token in {"INCH", "IN"}:
                scale = 25.4
            continue
        if section != "place":
            continue
        try:
            toks = shlex.split(line)
        except ValueError:
            toks = line.split()
        if len(toks) < 5:
            continue
        ref, pack, xs, ys, rs = toks[0], toks[1], toks[2], toks[3], toks[4]
        try:
            x, y, rot = float(xs) * scale, float(ys) * scale, float(rs)
        except ValueError:
            continue
        side = toks[5] if len(toks) > 5 else "TOP"
        extra = {"cad": "IDF"}
        if side:
            extra["side"] = (
                "B" if side.upper()[:1] in {"B", "D"} or "BOT" in side.upper() else "T"
            )
        if len(toks) > 6 and toks[6].upper() == "UNPLACED":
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
                "IDF",
                part=pack,
                extra=extra,
            )
        )
    return rows


def parse_idf(path: str | Path) -> list[Placement]:
    return parse_idf_text(Path(path).read_text(encoding="utf-8", errors="replace"))


def parse_idf_pads_text(text: str, *, path: str = "idf") -> "GerberLayer":
    """IDF .ELECTRICAL pins instantiated at .PLACEMENT (mm)."""
    from .gerber import Aperture, Flash, GerberLayer

    flashes: list[Flash] = []
    apertures: dict[int, Aperture] = {}
    next_d = 10
    d_of: dict[tuple, int] = {}
    layer_name = Path(path).stem or "idf"
    scale = 1.0
    section = ""
    packages: dict[str, list] = {}
    cur = ""
    places: list[tuple] = []

    def dcode(kind: str, w: float, h: float) -> int:
        nonlocal next_d
        key = (kind, round(w, 4), round(h, 4))
        if key not in d_of:
            apertures[next_d] = Aperture(next_d, kind, w, h)
            d_of[key] = next_d
            next_d += 1
        return d_of[key]

    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        up = line.upper()
        if up.startswith(".HEADER"):
            section = "header"
            continue
        if up.startswith(".ELECTRICAL"):
            section = "elec"
            cur = ""
            continue
        if up.startswith(".PLACEMENT"):
            section = "place"
            continue
        if up.startswith(".END"):
            section = ""
            cur = ""
            continue
        try:
            toks = shlex.split(line)
        except ValueError:
            toks = line.split()
        if not toks:
            continue
        if section == "header":
            token = toks[0].upper()
            if token in {"MM", "MILLIMETER", "MILLIMETRE"}:
                scale = 1.0
            elif token in {"THOU", "MIL"}:
                scale = 0.0254
            elif token in {"INCH", "IN"}:
                scale = 25.4
            continue
        if section == "elec":
            if re.match(r"^[+-]?\d", toks[0].strip('"')):
                nums = []
                shape = "R"
                for tok in toks:
                    try:
                        nums.append(float(tok))
                    except ValueError:
                        if tok.upper() in {"ROUND", "CIRCLE", "ROUNDNESS"}:
                            shape = "C"
                if len(nums) < 2 or not cur:
                    continue
                lx, ly = nums[0], nums[1]
                if len(nums) >= 5:
                    w, h = abs(nums[3]), abs(nums[4])
                elif len(nums) >= 3:
                    w = h = abs(nums[-1])
                    shape = "C"
                else:
                    w = h = 0.5
                if w <= 0:
                    w = h or 0.5
                if h <= 0:
                    h = w
                kind = "C" if shape == "C" or abs(w - h) < 1e-9 else "R"
                if kind == "C":
                    h = w
                packages.setdefault(cur, []).append((lx * scale, ly * scale, w * scale, h * scale, kind))
                continue
            cur = toks[0].strip('"')
            packages.setdefault(cur, [])
            continue
        if section == "place":
            if len(toks) < 5 or not re.match(r"^[A-Za-z]+", toks[0]):
                continue
            try:
                x, y, rot = float(toks[2]) * scale, float(toks[3]) * scale, float(toks[4])
            except ValueError:
                continue
            side = toks[5] if len(toks) > 5 else "TOP"
            places.append((toks[0], toks[1].strip('"'), x, y, rot, side))
    for ref, pkg, ex, ey, ang, side in places:
        pads = packages.get(pkg) or []
        if not pads:
            continue
        mirror = str(side or "T").upper()[:1] in {"B", "D"} or "BOT" in str(side or "").upper()
        for lx, ly, w, h, kind in pads:
            bx, by = _place_local(lx, ly, ex, ey, ang, mirror=mirror)
            d = dcode(kind, w, h)
            flashes.append(Flash(layer_name, bx, by, w, h, kind, d, (), "", ref, "", ""))
    return GerberLayer(
        path=str(path),
        unit="MM",
        decimals=4,
        apertures=apertures,
        flashes=flashes,
        regions=[],
        draws=[],
        layers=[layer_name],
        source_names=[layer_name, "idf"],
    )


def parse_idf_pads(path: str | Path):
    path = Path(path)
    return parse_idf_pads_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


SPEC_RES_RE = re.compile(r"\(resolution\s+(\w+)\s+([0-9.]+)", re.I)
SPEC_PLACE_A = re.compile(
    r"\(place\s+(\S+)\s+([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s+"
    r"([+-]?\d+(?:\.\d+)?)\s+(front|back|top|bottom)",
    re.I,
)
SPEC_PLACE_B = re.compile(
    r"\(place\s+(\S+)\s+([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s+"
    r"(front|back|top|bottom)(?:\s+([+-]?\d+(?:\.\d+)?))?",
    re.I,
)
SPEC_COMP_RE = re.compile(r"\(component\s+(\S+)", re.I)


def parse_specctra_text(text: str) -> list[Placement]:
    """Specctra / DSN placement (Allegro, KiCad export, industrial autorouter)."""
    unit, div = "um", 1.0
    m = SPEC_RES_RE.search(text or "")
    if m:
        unit = m.group(1).lower()
        try:
            div = float(m.group(2) or 1) or 1.0
        except ValueError:
            div = 1.0
    umap = {"um": 0.001, "micron": 0.001, "mm": 1.0, "mil": 0.0254, "inch": 25.4, "in": 25.4}
    scale = umap.get(unit, 0.001) / div
    pkg = ""
    seen = set()
    rows: list[Placement] = []

    def add(ref, x, y, rot, side, part):
        key = ref.upper()
        if not ref or key in seen:
            return
        seen.add(key)
        extra = {"cad": "DSN"}
        if side:
            extra["side"] = "B" if str(side).upper()[:1] in {"B", "D"} or "BACK" in str(side).upper() else "T"
        rows.append(
            Placement(
                ref,
                float(x) * scale,
                float(y) * scale,
                float(rot or 0),
                0,
                0.0,
                0.0,
                0.9,
                "DSN",
                part=part or pkg,
                extra=extra,
            )
        )

    pos = 0
    body = text or ""
    while pos < len(body):
        cm = SPEC_COMP_RE.search(body, pos)
        am = SPEC_PLACE_A.search(body, pos)
        bm = SPEC_PLACE_B.search(body, pos)
        nxt = [(m.start(), "c", m) for m in (cm,) if m] + [(m.start(), "a", m) for m in (am,) if m] + [
            (m.start(), "b", m) for m in (bm,) if m
        ]
        if not nxt:
            break
        nxt.sort()
        _, kind, hit = nxt[0]
        if kind == "c":
            pkg = hit.group(1).strip().strip('"')
            pos = hit.end()
            continue
        if kind == "a":
            add(hit.group(1), hit.group(2), hit.group(3), hit.group(4), hit.group(5), pkg)
            pos = hit.end()
            continue
        add(hit.group(1), hit.group(2), hit.group(3), hit.group(5) or 0, hit.group(4), pkg)
        pos = hit.end()
    return rows


def parse_specctra(path: str | Path) -> list[Placement]:
    return parse_specctra_text(Path(path).read_text(encoding="utf-8", errors="replace"))


def _paren_from(text: str, start: int) -> str:
    depth = 0
    for i in range(start, len(text)):
        ch = text[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return ""


def parse_specctra_pads_text(text: str, *, path: str = "dsn") -> "GerberLayer":
    """Specctra DSN padstack/image pins instantiated at placement (mm)."""
    from .gerber import Aperture, Flash, GerberLayer

    flashes: list[Flash] = []
    apertures: dict[int, Aperture] = {}
    next_d = 10
    d_of: dict[tuple, int] = {}
    layer_name = Path(path).stem or "dsn"
    unit, div = "um", 1.0
    m = SPEC_RES_RE.search(text or "")
    if m:
        unit = m.group(1).lower()
        try:
            div = float(m.group(2) or 1) or 1.0
        except ValueError:
            div = 1.0
    umap = {"um": 0.001, "micron": 0.001, "mm": 1.0, "mil": 0.0254, "inch": 25.4, "in": 25.4}
    scale = umap.get(unit, 0.001) / div

    def dcode(kind: str, w: float, h: float) -> int:
        nonlocal next_d
        key = (kind, round(w, 4), round(h, 4))
        if key not in d_of:
            apertures[next_d] = Aperture(next_d, kind, w, h)
            d_of[key] = next_d
            next_d += 1
        return d_of[key]

    def geom_of(block: str):
        cm = re.search(r"\(\s*circle\b([^)]*)\)", block, re.I)
        if cm:
            nums = [float(x) for x in re.findall(r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", cm.group(1))]
            d = abs(nums[-1]) * scale if nums else 0.5 * scale
            if d <= 0:
                d = 0.5 * scale
            return "C", d, d
        rm = re.search(r"\(\s*rect\b([^)]*)\)", block, re.I)
        if not rm:
            return "R", 0.5 * scale, 0.5 * scale
        nums = [float(x) for x in re.findall(r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", rm.group(1))]
        if len(nums) >= 5 and abs(nums[0]) < 1e-12:
            nums = nums[1:]
        if len(nums) >= 4:
            x1, y1, x2, y2 = nums[0], nums[1], nums[2], nums[3]
            w = abs(x2 - x1) * scale
            h = abs(y2 - y1) * scale
            if w <= 0:
                w = 0.5 * scale
            if h <= 0:
                h = w
            return "R", w, h
        return "R", 0.5 * scale, 0.5 * scale

    padstacks: dict[str, tuple] = {}
    images: dict[str, list] = {}
    body = text or ""
    low = body.lower()
    pos = 0
    while True:
        j = low.find("(padstack", pos)
        if j < 0:
            break
        block = _paren_from(body, j)
        nm = re.match(r'\(\s*padstack\s+"?([^"\s)]+)"?', block, re.I)
        if nm:
            padstacks[nm.group(1)] = geom_of(block)
        pos = j + 1
    pos = 0
    while True:
        j = low.find("(image", pos)
        if j < 0:
            break
        block = _paren_from(body, j)
        nm = re.match(r'\(\s*image\s+"?([^"\s)]+)"?', block, re.I)
        name = nm.group(1) if nm else ""
        pads = []
        for pm in re.finditer(
            r'\(\s*pin\s+"?([^"\s)]+)"?\s+"?([^"\s)]+)"?\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)(?:\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?))?',
            block,
            re.I,
        ):
            ps, pin, lx, ly = pm.group(1), pm.group(2), float(pm.group(3)), float(pm.group(4))
            kind, w, h = padstacks.get(ps) or ("R", 0.5 * scale, 0.5 * scale)
            pads.append((lx * scale, ly * scale, w, h, kind, pin))
        if name:
            images[name] = pads
        pos = j + 1
    for p in parse_specctra_text(text):
        pkg = str(getattr(p, "part", "") or "")
        pads = images.get(pkg) or []
        if not pads:
            continue
        ex = float(getattr(p, "x", 0) or 0)
        ey = float(getattr(p, "y", 0) or 0)
        ang = float(getattr(p, "rotation", 0) or 0)
        extra = dict(getattr(p, "extra", None) or {})
        mirror = str(extra.get("side") or "T")[:1].upper() == "B"
        for lx, ly, w, h, kind, pin in pads:
            bx, by = _place_local(lx, ly, ex, ey, ang, mirror=mirror)
            d = dcode(kind, w, h)
            flashes.append(Flash(layer_name, bx, by, w, h, kind, d, (), "", getattr(p, "refdes", "") or "", "", pin))
    return GerberLayer(
        path=str(path),
        unit="MM",
        decimals=4,
        apertures=apertures,
        flashes=flashes,
        regions=[],
        draws=[],
        layers=[layer_name],
        source_names=[layer_name, "dsn"],
    )


def parse_specctra_pads(path: str | Path):
    path = Path(path)
    return parse_specctra_pads_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


# PADS ASCII, Gerber Job, IPC-2581 pads (industrial CAM / SMT CAD).

PADS_HEAD_RE = re.compile(r"!PADS-POWERPCB-V[\d.]+-([A-Z]+)!", re.I)
PADS_PIN_RE = re.compile(r"^([A-Za-z]{1,8}\d{1,5}[A-Za-z]?)[.\-](\S+)$")


def _pads_unit_scale(text: str) -> float:
    m = PADS_HEAD_RE.search(text or "")
    if m:
        u = m.group(1).upper()
        if u in {"MILS", "MIL"}:
            return 0.0254
        if u in {"INCH", "INCHES", "IN"}:
            return 25.4
        return 1.0
    if re.search(r"(?im)^\s*UNITS?\s+MILS?\b", text or ""):
        return 0.0254
    if re.search(r"(?im)^\s*UNITS?\s+INCH", text or ""):
        return 25.4
    return 1.0


def _pads_side(token: str) -> str:
    u = str(token or "").upper()
    if u[:1] in {"B", "D"} or "BOT" in u or "BACK" in u:
        return "B"
    return "T"


def parse_pads_ascii_text(text: str) -> list[Placement]:
    """Mentor PADS Layout ASCII *PART* (GerView-class SMT CAD import)."""
    scale = _pads_unit_scale(text)
    rows: list[Placement] = []
    section = ""
    pending: dict | None = None

    def add(ref, pkg, x, y, rot, side):
        if not ref:
            return
        extra = {"cad": "PADS"}
        if side:
            extra["side"] = _pads_side(side)
        rows.append(
            Placement(
                ref,
                float(x) * scale,
                float(y) * scale,
                float(rot or 0),
                0,
                0.0,
                0.0,
                0.9,
                "PADS",
                part=str(pkg or ""),
                extra=extra,
            )
        )

    def side_of(bits):
        for tok in bits:
            if tok.upper() in {"TOP", "BOTTOM", "BOT", "FRONT", "BACK"}:
                return tok
        return "TOP"

    for raw in (text or "").splitlines():
        line = raw.strip()
        if line.startswith("*"):
            inner = line[1:]
            if inner.upper().startswith("SIGNAL") or line.endswith("*"):
                section = inner.split("*", 1)[0].upper() if inner.upper().startswith("SIGNAL") else line.strip("*").upper()
                pending = None
                continue
        if not line or line.startswith("#") or line.startswith("!"):
            continue
        if section not in {"PART", "PARTS", "COMPONENT", "COMPONENTS"}:
            continue
        bits = line.split()
        is_ref = bool(bits and re.match(r"^[A-Za-z]+", bits[0]))
        if is_ref and len(bits) >= 4:
            try:
                x, y = float(bits[2]), float(bits[3])
            except ValueError:
                x = None
            else:
                try:
                    rot = float(bits[4]) if len(bits) > 4 else 0.0
                except ValueError:
                    rot = 0.0
                add(bits[0], bits[1], x, y, rot, side_of(bits))
                pending = None
                continue
        if pending is not None and len(bits) >= 2:
            try:
                x, y = float(bits[0]), float(bits[1])
            except ValueError:
                x = None
            else:
                try:
                    rot = float(bits[2]) if len(bits) > 2 else 0.0
                except ValueError:
                    rot = 0.0
                add(pending.get("ref"), pending.get("pkg"), x, y, rot, side_of(bits))
                pending = None
                continue
        if is_ref:
            pending = {"ref": bits[0], "pkg": bits[1] if len(bits) > 1 else ""}
    return rows


def parse_pads_ascii(path: str | Path) -> list[Placement]:
    return parse_pads_ascii_text(Path(path).read_text(encoding="utf-8", errors="replace"))


def parse_pads_ascii_pads_text(text: str, *, path: str = "pads") -> "GerberLayer":
    """Mentor PADS ASCII *PARTDECAL* PAD instantiated at *PART* (mm)."""
    from .gerber import Aperture, Flash, GerberLayer

    flashes: list[Flash] = []
    apertures: dict[int, Aperture] = {}
    next_d = 10
    d_of: dict[tuple, int] = {}
    layer_name = Path(path).stem or "pads"
    scale = _pads_unit_scale(text)

    def dcode(kind: str, w: float, h: float) -> int:
        nonlocal next_d
        key = (kind, round(w, 4), round(h, 4))
        if key not in d_of:
            apertures[next_d] = Aperture(next_d, kind, w, h)
            d_of[key] = next_d
            next_d += 1
        return d_of[key]

    decals: dict[str, list] = {}
    section = ""
    cur = ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("!") or line.startswith("#"):
            continue
        if line.startswith("*"):
            inner = line.strip("*").strip().upper()
            section = inner.split()[0] if inner else ""
            cur = ""
            continue
        if section != "PARTDECAL":
            continue
        bits = line.split()
        if not bits:
            continue
        if bits[0].upper() == "PAD":
            nums = []
            pin = ""
            for tok in bits[1:]:
                try:
                    nums.append(float(tok))
                except ValueError:
                    if not pin:
                        pin = tok
            if len(nums) >= 5 and abs(nums[0] - int(nums[0])) < 1e-9 and 0 <= abs(nums[0]) < 10000:
                pin = pin or str(int(nums[0]))
                lx, ly = nums[1], nums[2]
                w, h = abs(nums[3]), abs(nums[4])
                kind = "C" if abs(w - h) < 1e-9 else "R"
            elif len(nums) >= 4:
                lx, ly = nums[0], nums[1]
                w, h = abs(nums[2]), abs(nums[3])
                kind = "C" if abs(w - h) < 1e-9 else "R"
            elif len(nums) >= 3:
                lx, ly = nums[0], nums[1]
                w = h = abs(nums[2])
                kind = "C"
            else:
                continue
            if w <= 0:
                w = h or 0.5
            if h <= 0:
                h = w
            if kind == "C":
                h = w
            if cur:
                decals.setdefault(cur, []).append((lx * scale, ly * scale, w * scale, h * scale, kind, pin))
            continue
        if re.match(r"^[A-Za-z][A-Za-z0-9_.-]*$", bits[0]) and bits[0].upper() not in {"T", "OPEN", "CLOSED", "COPPER"}:
            cur = bits[0]
            decals.setdefault(cur, [])
    for p in parse_pads_ascii_text(text):
        pkg = str(getattr(p, "part", "") or "")
        extra = dict(getattr(p, "extra", None) or {})
        pads = decals.get(pkg) or decals.get(extra.get("footprint") or "") or []
        if not pads:
            continue
        ex = float(getattr(p, "x", 0) or 0)
        ey = float(getattr(p, "y", 0) or 0)
        ang = float(getattr(p, "rotation", 0) or 0)
        mirror = str(extra.get("side") or "T")[:1].upper() == "B"
        for lx, ly, w, h, kind, pin in pads:
            bx, by = _place_local(lx, ly, ex, ey, ang, mirror=mirror)
            d = dcode(kind, w, h)
            flashes.append(Flash(layer_name, bx, by, w, h, kind, d, (), "", getattr(p, "refdes", "") or "", "", pin))
    return GerberLayer(
        path=str(path),
        unit="MM",
        decimals=4,
        apertures=apertures,
        flashes=flashes,
        regions=[],
        draws=[],
        layers=[layer_name],
        source_names=[layer_name, "pads"],
    )


def parse_pads_ascii_pads(path: str | Path):
    path = Path(path)
    return parse_pads_ascii_pads_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_pads_ascii_nets_text(text: str) -> list[dict]:
    rows: list[dict] = []
    section = ""
    net = ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("*"):
            inner = line[1:]
            if inner.upper().startswith("SIGNAL"):
                section = "SIGNAL"
                net = inner[6:].lstrip("*").strip()
                continue
            if line.endswith("*"):
                section = line.strip("*").upper()
                net = ""
                continue
        if section != "SIGNAL":
            continue
        if not net:
            net = line.split()[0] if line else ""
            continue
        for tok in line.replace(",", " ").split():
            m = PADS_PIN_RE.match(tok)
            if m:
                rows.append({"refdes": m.group(1), "pin": m.group(2), "net": net})
    return rows


def parse_pads_ascii_nets(path: str | Path) -> list[dict]:
    return parse_pads_ascii_nets_text(Path(path).read_text(encoding="utf-8", errors="replace"))


def parse_gbrjob_text(text: str) -> list[dict]:
    """Ucamco Gerber Job File FilesAttributes -> layer role/side/function."""
    import json

    data = json.loads(text)
    items = data.get("FilesAttributes") or data.get("filesAttributes") or []
    rows: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        path = str(item.get("Path") or item.get("path") or "")
        ff = item.get(".FileFunction") or item.get("FileFunction") or item.get("file_function") or []
        bits = [str(x) for x in ([ff] if isinstance(ff, str) else ff) if str(x).strip()]
        blob = " ".join(bits).lower()
        role = ""
        for key, role_n in _LAYER_ROLE.items():
            if key in blob:
                role = role_n
                break
        side = ""
        joined = [b.lower() for b in bits]
        if any(t in {"bottom", "bot", "back"} for t in joined) or "bottom" in blob:
            side = "B"
        elif any(t in {"top", "front"} for t in joined) or "top" in blob:
            side = "T"
        rows.append(
            {
                "path": path,
                "name": Path(path).name,
                "function": ("FileFunction," + ",".join(bits)) if bits else "",
                "role": role,
                "side": side,
            }
        )
    return rows


def parse_gbrjob(path: str | Path) -> list[dict]:
    return parse_gbrjob_text(Path(path).read_text(encoding="utf-8", errors="replace"))


def find_gbrjob(folder: str | Path) -> Path | None:
    folder = Path(folder)
    if folder.is_file():
        if folder.suffix.lower() == ".gbrjob":
            return folder
        folder = folder.parent
    try:
        for child in folder.iterdir():
            if child.is_file() and child.suffix.lower() == ".gbrjob":
                return child
    except OSError:
        return None
    return None


def files_from_gbrjob(path: str | Path) -> list[str]:
    path = Path(path)
    out: list[str] = []
    seen: set[str] = set()
    for spec in parse_gbrjob(path):
        raw = spec.get("path") or ""
        if not raw:
            continue
        cand = Path(raw)
        if not cand.is_file():
            cand = path.parent / Path(raw).name
        if not cand.is_file():
            cand = path.parent / raw
        if not cand.is_file() or cand.suffix.lower() == ".gbrjob":
            continue
        key = str(cand)
        if key in seen:
            continue
        seen.add(key)
        out.append(key)
    return out


def apply_gbrjob_file_functions(parsed: dict, specs) -> int:
    n = 0
    by = {}
    for spec in specs or []:
        name = Path(str(spec.get("path") or spec.get("name") or "")).name.lower()
        if name:
            by[name] = spec
    for path, layer in dict(parsed or {}).items():
        spec = by.get(Path(str(path)).name.lower())
        if spec is None:
            continue
        ff = spec.get("function") or ""
        if ff:
            try:
                layer.file_function = ff
            except Exception:
                pass
            n += 1
    return n


def parse_ipc2581_pads_text(text: str, *, path: str = "ipc2581") -> "GerberLayer":
    """IPC-2581 Pad/Location (+ PadStack) as flashes for the same grab path as ODB features."""
    from .gerber import Aperture, Draw, Flash, GerberLayer, Region

    root = ET.fromstring(text)
    scale = _ipc2581_scale(root)
    stacks: dict[str, tuple[str, float, float]] = {}
    for el in root.iter():
        if _local(el.tag) not in {"PadStack", "Padstack", "PadstackDef"}:
            continue
        name = _attr(el, "name", "nameRef")
        kind, w, h = "C", 0.5, 0.5
        for ch in el.iter():
            ln = _local(ch.tag)
            if ln == "Circle":
                d = _float(_attr(ch, "diameter", "Diameter"))
                if d > 0:
                    kind, w, h = "C", d, d
            elif ln in {"Rect", "Rectangle"}:
                w = _float(_attr(ch, "width", "Width"))
                h = _float(_attr(ch, "height", "Height")) or w
                if w > 0:
                    kind = "R"
        if name:
            stacks[name.lower()] = (kind, w, h)
    flashes: list[Flash] = []
    draws: list[Draw] = []
    regions: list[Region] = []
    apertures: dict[int, Aperture] = {}
    next_d = 10
    d_of: dict[tuple, int] = {}

    def dcode(kind: str, w: float, h: float) -> int:
        nonlocal next_d
        key = (kind, round(w, 4), round(h, 4))
        if key not in d_of:
            apertures[next_d] = Aperture(next_d, kind, w, h)
            d_of[key] = next_d
            next_d += 1
        return d_of[key]

    def xy_of(el):
        x = _attr(el, "x", "X")
        y = _attr(el, "y", "Y")
        if x != "" and y != "":
            return x, y
        for ch in el:
            if _local(ch.tag) in {"Location", "Xform", "Transform"}:
                x = _attr(ch, "x", "X")
                y = _attr(ch, "y", "Y")
                if x != "" and y != "":
                    return x, y
        return "", ""

    for el in root.iter():
        fn = ""
        tag = _local(el.tag)
        if tag == "Pad":
            x, y = xy_of(el)
            if x == "" or y == "":
                continue
            stack = _attr(el, "stack", "padStack", "padStackRef", "padstack").lower()
            kind, w, h = stacks.get(stack, ("C", 0.5, 0.5))
        elif tag in {"Fiducial", "Fid"}:
            x, y = xy_of(el)
            if x == "" or y == "":
                continue
            kind, w, h = "C", 1.0, 1.0
        elif tag == "Hole":
            x, y = xy_of(el)
            if x == "" or y == "":
                continue
            dia = _float(_attr(el, "diameter", "Diameter"))
            if dia <= 0:
                dia = 0.3
            kind, w, h = "C", dia, dia
        elif tag in {"Text", "Textual"}:
            x, y = xy_of(el)
            if x == "" or y == "":
                continue
            kind, w, h = "C", 0.2, 0.2
            fn = "Text"
        elif tag in {"Butterfly", "UserSpecial"}:
            x, y = xy_of(el)
            if x == "" or y == "":
                continue
            ww0 = _float(_attr(el, "width", "Width")) or 0.5
            hh0 = _float(_attr(el, "height", "Height")) or ww0
            kind, w, h = "O", ww0 or 0.5, hh0 or 0.5
            fn = tag
        else:
            continue
        ww, hh = w * scale, h * scale
        d = dcode(kind, ww, hh)
        flashes.append(Flash("ipc2581", _float(x) * scale, _float(y) * scale, ww, hh, kind, d, function=fn))
    for el in root.iter():
        if _local(el.tag) != "Line":
            continue
        x0 = _attr(el, "startX", "x1", "xStart")
        y0 = _attr(el, "startY", "y1", "yStart")
        x1 = _attr(el, "endX", "x2", "xEnd")
        y1 = _attr(el, "endY", "y2", "yEnd")
        wline = _float(_attr(el, "lineWidth", "width", "LineWidth")) or 0.15
        if x0 == "" or y0 == "" or x1 == "" or y1 == "":
            continue
        draws.append(
            Draw(
                "ipc2581",
                _float(x0) * scale,
                _float(y0) * scale,
                _float(x1) * scale,
                _float(y1) * scale,
                wline * scale,
                "D",
            )
        )
    for el in root.iter():
        if _local(el.tag) != "Arc":
            continue
        x0 = _attr(el, "startX", "x1", "xStart")
        y0 = _attr(el, "startY", "y1", "yStart")
        x1 = _attr(el, "endX", "x2", "xEnd")
        y1 = _attr(el, "endY", "y2", "yEnd")
        cx = _attr(el, "centerX", "cx", "xCenter")
        cy = _attr(el, "centerY", "cy", "yCenter")
        if "" in {x0, y0, x1, y1, cx, cy}:
            continue
        fx0, fy0 = _float(x0) * scale, _float(y0) * scale
        fx1, fy1 = _float(x1) * scale, _float(y1) * scale
        fcx, fcy = _float(cx) * scale, _float(cy) * scale
        cw = _attr(el, "clockwise", "cw").lower() in {"true", "1", "cw"}
        a0 = math.atan2(fy0 - fcy, fx0 - fcx)
        a1 = math.atan2(fy1 - fcy, fx1 - fcx)
        if cw:
            if a1 >= a0:
                a1 -= 2 * math.pi
        else:
            if a1 <= a0:
                a1 += 2 * math.pi
        rad = math.hypot(fx0 - fcx, fy0 - fcy) or 0.15
        wline = (_float(_attr(el, "lineWidth", "width", "LineWidth")) or 0.15) * scale
        steps = 16
        prev = (fcx + rad * math.cos(a0), fcy + rad * math.sin(a0))
        for i in range(1, steps + 1):
            t = a0 + (a1 - a0) * i / steps
            cur = (fcx + rad * math.cos(t), fcy + rad * math.sin(t))
            draws.append(Draw("ipc2581", prev[0], prev[1], cur[0], cur[1], wline, "D"))
            prev = cur
    for feat in root.iter():
        if _local(feat.tag) != "LayerFeature":
            continue
        for el in feat.iter():
            if _local(el.tag) not in {"Polygon", "Outline", "Contour", "Cutout"}:
                continue
            pts = []
            for ch in el.iter():
                if _local(ch.tag) not in {"PolyBegin", "PolyStep", "Vertex", "Point"}:
                    continue
                xx, yy = _attr(ch, "x", "X"), _attr(ch, "y", "Y")
                if xx != "" and yy != "":
                    pts.append((_float(xx) * scale, _float(yy) * scale))
            if len(pts) >= 3:
                regions.append(Region("ipc2581", "D", pts))
    ff = "FileFunction,Copper"
    return GerberLayer(
        path=path,
        unit="mm",
        decimals=4,
        apertures=apertures,
        flashes=flashes,
        regions=regions,
        draws=draws,
        layers=["ipc2581"],
        source_names=[Path(path).name],
        file_function=ff,
    )


def parse_ipc2581_pads(path: str | Path):
    path = Path(path)
    return parse_ipc2581_pads_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))



def _cad_unit_scale(text: str, default: float = 1.0) -> float:
    head = (text or "")[:4096]
    if re.search(r"(?im)\bUNITS?\s*[:=]?\s*INCH", head) or re.search(r"(?im)\bUNIT\s*=\s*inch", head):
        return 25.4
    if re.search(r"(?im)\bUNITS?\s*[:=]?\s*MILS?\b", head) or re.search(r"(?im)\bGRID\s+MILS?\b", head):
        return 0.0254
    if re.search(r"(?im)\bUNITS?\s*[:=]?\s*MM\b", head) or re.search(r"(?im)\bUNIT\s*=\s*mm", head):
        return 1.0
    return default


def parse_eagle_mnt_text(text: str, *, path: str = "") -> list[Placement]:
    """CadSoft / Autodesk Eagle mount file (.mnt top, .drd bottom)."""
    scale = _cad_unit_scale(text, 1.0)
    side0 = "B" if re.search(r"(bot|bottom|drd)", Path(path).name.lower()) else "T"
    rows: list[Placement] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line[0] in {";", "#", "%"}:
            continue
        if line.startswith("*") or line.upper().startswith("GRID"):
            continue
        bits = [tok for tok in line.replace(",", " ").split() if tok]
        if len(bits) < 4 or not re.match(r"^[A-Za-z]+", bits[0]):
            continue
        try:
            x, y, rot = float(bits[1]), float(bits[2]), float(bits[3])
        except ValueError:
            continue
        part = bits[4] if len(bits) > 4 else ""
        pkg = bits[5] if len(bits) > 5 else ""
        side = side0
        for tok in bits[4:]:
            if tok.upper() in {"TOP", "BOTTOM", "BOT", "FRONT", "BACK"}:
                side = _pads_side(tok)
        extra = {"cad": "EAGLE", "side": side}
        if pkg:
            extra["footprint"] = pkg
        rows.append(
            Placement(
                bits[0],
                x * scale,
                y * scale,
                rot,
                0,
                0.0,
                0.0,
                0.9,
                "EAGLE",
                part=str(part or pkg or ""),
                extra=extra,
            )
        )
    return rows


def parse_eagle_mnt(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_eagle_mnt_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_eagle_brd_text(text: str, *, path: str = "") -> list[Placement]:
    """Autodesk Eagle board XML <element> (mm)."""
    xml = re.sub(r"<!DOCTYPE[^>]*>", "", text or "", count=1, flags=re.I)
    xml = xml.lstrip("\ufeff")
    rows: list[Placement] = []
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return rows
    for el in root.iter():
        if _local(el.tag).lower() != "element":
            continue
        name = _attr(el, "name")
        if not re.match(r"^[A-Za-z]+", name or ""):
            continue
        x = _float(_attr(el, "x"))
        y = _float(_attr(el, "y"))
        rot = _attr(el, "rot") or "R0"
        ru = rot.upper()
        side = "B" if "M" in ru else "T"
        ang = 0.0
        rm = re.search(r"(-?\d+(?:\.\d*)?)", ru)
        if rm:
            ang = float(rm.group(1))
        pkg = _attr(el, "package")
        val = _attr(el, "value") or pkg
        extra = {"cad": "EAGLE", "side": side}
        if pkg:
            extra["footprint"] = pkg
        rows.append(
            Placement(
                name,
                x,
                y,
                ang,
                0,
                0.0,
                0.0,
                0.9,
                "EAGLE",
                part=str(val or ""),
                extra=extra,
            )
        )
    return rows


def parse_eagle_brd(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_eagle_brd_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_eagle_pads_text(text: str, *, path: str = "eagle") -> "GerberLayer":
    """Autodesk Eagle .brd package SMD/pad instantiated at each element (mm)."""
    from .gerber import Aperture, Flash, GerberLayer

    flashes: list[Flash] = []
    apertures: dict[int, Aperture] = {}
    next_d = 10
    d_of: dict[tuple, int] = {}
    layer_name = Path(path).stem or "eagle"
    xml = re.sub(r"<!DOCTYPE[^>]*>", "", text or "", count=1, flags=re.I)
    xml = xml.lstrip("\ufeff")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        root = None

    def dcode(kind: str, w: float, h: float) -> int:
        nonlocal next_d
        key = (kind, round(w, 4), round(h, 4))
        if key not in d_of:
            apertures[next_d] = Aperture(next_d, kind, w, h)
            d_of[key] = next_d
            next_d += 1
        return d_of[key]

    packages: dict[str, list[tuple]] = {}
    if root is not None:
        for pkg_el in root.iter():
            if _local(pkg_el.tag).lower() != "package":
                continue
            name = _attr(pkg_el, "name")
            if not name:
                continue
            pads = []
            for ch in pkg_el:
                tag = _local(ch.tag).lower()
                pin = _attr(ch, "name")
                if tag == "smd":
                    lx = _float(_attr(ch, "x"))
                    ly = _float(_attr(ch, "y"))
                    w = abs(_float(_attr(ch, "dx")))
                    h = abs(_float(_attr(ch, "dy")))
                    if w <= 0 and h <= 0:
                        continue
                    if w <= 0:
                        w = h
                    if h <= 0:
                        h = w
                    rnd = _float(_attr(ch, "roundness"))
                    kind = "C" if (abs(w - h) < 1e-9 and rnd >= 99) or (_attr(ch, "roundness") == "100" and abs(w - h) < 1e-6) else ("O" if rnd > 0 else "R")
                    if kind == "C":
                        h = w
                    pads.append((lx, ly, w, h, kind, pin))
                elif tag == "pad":
                    lx = _float(_attr(ch, "x"))
                    ly = _float(_attr(ch, "y"))
                    drill = _float(_attr(ch, "drill"))
                    dia = _float(_attr(ch, "diameter"))
                    if dia <= 0:
                        dia = drill * 1.6 if drill > 0 else 0.8
                    shape = (_attr(ch, "shape") or "round").lower()
                    kind = "R" if shape in {"square", "offset", "long"} else "C"
                    w = h = abs(dia)
                    if kind == "R" and shape == "long":
                        w = abs(dia) * 2.0
                    pads.append((lx, ly, w, h, kind, pin))
            packages[name] = pads
        for el in root.iter():
            if _local(el.tag).lower() != "element":
                continue
            pkg = _attr(el, "package")
            pads = packages.get(pkg) or []
            if not pads:
                continue
            ex = _float(_attr(el, "x"))
            ey = _float(_attr(el, "y"))
            ru = (_attr(el, "rot") or "R0").upper()
            mirror = "M" in ru
            ang = 0.0
            rm = re.search(r"(-?\d+(?:\.\d*)?)", ru.replace("M", ""))
            if rm:
                ang = float(rm.group(1))
            for lx, ly, w, h, kind, pin in pads:
                bx, by = _place_local(lx, ly, ex, ey, ang, mirror=mirror)
                d = dcode(kind, w, h)
                flashes.append(Flash(layer_name, bx, by, w, h, kind, d, (), "", "", "", pin))
    return GerberLayer(
        path=str(path),
        unit="MM",
        decimals=4,
        apertures=apertures,
        flashes=flashes,
        regions=[],
        draws=[],
        layers=[layer_name],
        source_names=[layer_name, "eagle"],
    )


def parse_eagle_pads(path: str | Path):
    path = Path(path)
    return parse_eagle_pads_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def looks_like_eagle_brd(text: str) -> bool:
    blob = (text or "")[:262144].lower()
    return "<eagle" in blob and "<element" in blob


def parse_orcad_max_text(text: str) -> list[Placement]:
    """OrCAD Layout MAX ASCII .PARTS (industrial SMT CAD when GerView has no MAX importer)."""
    scale = _cad_unit_scale(text, 0.0254)
    rows: list[Placement] = []
    section = ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("."):
            section = line.split()[0].lstrip(".").upper()
            continue
        if section and section not in {"PARTS", "PART", "COMPONENTS", "COMPONENT"}:
            continue
        bits = [tok for tok in line.replace(",", " ").split() if tok]
        if len(bits) < 4 or not re.match(r"^[A-Za-z]+", bits[0]):
            continue
        pkg = bits[1] if len(bits) > 1 else ""
        try:
            x, y = float(bits[2]), float(bits[3])
        except (ValueError, IndexError):
            continue
        try:
            rot = float(bits[4]) if len(bits) > 4 else 0.0
        except ValueError:
            rot = 0.0
        side = "T"
        for tok in bits[4:]:
            if tok.upper() in {"TOP", "BOTTOM", "BOT", "FRONT", "BACK"}:
                side = _pads_side(tok)
        extra = {"cad": "ORCAD", "side": side}
        rows.append(
            Placement(
                bits[0],
                x * scale,
                y * scale,
                rot,
                0,
                0.0,
                0.0,
                0.9,
                "ORCAD",
                part=str(pkg or ""),
                extra=extra,
            )
        )
    return rows


def parse_orcad_max(path: str | Path) -> list[Placement]:
    return parse_orcad_max_text(Path(path).read_text(encoding="utf-8", errors="replace"))



def parse_cadence_text(text: str, *, path: str = "") -> list[Placement]:
    """Cadence Allegro / OrCAD PCB component report (mils unless UNITS say otherwise)."""
    scale = _cad_unit_scale(text, 0.0254)
    side0 = "B" if re.search(r"(bot|bottom)", Path(path).name.lower()) else "T"
    rows: list[Placement] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line[0] in {";", "#", "%", "!"}:
            continue
        bits = [tok for tok in line.replace(",", " ").replace("\t", " ").split() if tok]
        if len(bits) < 4:
            continue
        if bits[0].upper() in {"REFDES", "REF", "DESIGNATOR", "COMPONENT"}:
            continue
        if not re.match(r"^[A-Za-z]+", bits[0]):
            continue
        # REF pkg x y rot [side]  OR  REF x y rot [side]
        idx = 1
        pkg = ""
        try:
            float(bits[1])
        except ValueError:
            pkg = bits[1]
            idx = 2
        if len(bits) < idx + 3:
            continue
        try:
            x, y, rot = float(bits[idx]), float(bits[idx + 1]), float(bits[idx + 2])
        except (ValueError, IndexError):
            continue
        side = side0
        for tok in bits[idx + 3:]:
            if tok.upper() in {"TOP", "BOTTOM", "BOT", "FRONT", "BACK"}:
                side = _pads_side(tok)
        extra = {"cad": "ALLEGRO", "side": side}
        if pkg:
            extra["footprint"] = pkg
        rows.append(
            Placement(
                bits[0],
                x * scale,
                y * scale,
                rot,
                0,
                0.0,
                0.0,
                0.9,
                "ALLEGRO",
                part=str(pkg or ""),
                extra=extra,
            )
        )
    return rows


def parse_cadence(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_cadence_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))



def parse_ipc2581_panel_text(text: str) -> dict:
    """IPC-2581 StepRepeat -> GerView panel pitch/count (or instance list)."""
    root = ET.fromstring(text)
    scale = _ipc2581_scale(root)
    insts: list[dict] = []
    grid = None
    for el in root.iter():
        if _local(el.tag) != "StepRepeat":
            continue
        x = _float(_attr(el, "x", "xOffset")) * scale
        y = _float(_attr(el, "y", "yOffset")) * scale
        nx = int(_float(_attr(el, "nx", "column", "columns")) or 0)
        ny = int(_float(_attr(el, "ny", "row", "rows")) or 0)
        dx = _float(_attr(el, "dx", "incrementX", "pitchX")) * scale
        dy = _float(_attr(el, "dy", "incrementY", "pitchY")) * scale
        rot = _float(_attr(el, "rotation", "rot", "angle"))
        if nx > 1 or ny > 1 or abs(dx) > 1e-9 or abs(dy) > 1e-9:
            grid = {
                "nx": max(1, nx or 1),
                "ny": max(1, ny or 1),
                "dx": dx,
                "dy": dy,
                "ox": x,
                "oy": y,
                "rot": rot,
            }
        else:
            insts.append({"x": x, "y": y, "rot": rot, "mirror": False})
    if grid:
        return grid
    if len(insts) > 1:
        return {"instances": insts}
    return {}


def parse_ipc2581_panel(path: str | Path) -> dict:
    return parse_ipc2581_panel_text(Path(path).read_text(encoding="utf-8", errors="replace"))


def parse_odb_stephdr_text(text: str) -> dict:
    """ODB++ stephdr REPEAT / NX,NY,DX,DY (Valor panel)."""
    scale = 1.0
    if re.search(r"(?im)^UNITS\s*=\s*INCH", text or ""):
        scale = 25.4
    insts: list[dict] = []
    nx = ny = 1
    dx = dy = 0.0
    in_repeat = False
    cur: dict = {}
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        up = line.upper()
        if up.startswith("REPEAT") and "{" in line:
            in_repeat = True
            cur = {"x": 0.0, "y": 0.0, "rot": 0.0, "mirror": False}
            continue
        if in_repeat and line.startswith("}"):
            insts.append(cur)
            in_repeat = False
            cur = {}
            continue
        m = re.match(r"^(\w+)\s*=\s*(.*)$", line)
        if not m:
            continue
        key, val = m.group(1).upper(), m.group(2).strip()
        if in_repeat:
            if key == "X":
                cur["x"] = _float(val) * scale
            elif key == "Y":
                cur["y"] = _float(val) * scale
            elif key in {"ANGLE", "ROT", "ROTATION"}:
                cur["rot"] = _float(val)
            elif key == "MIRROR":
                cur["mirror"] = val.upper()[:1] in {"Y", "1", "T"}
            continue
        if key == "NX":
            nx = int(_float(val) or 1)
        elif key == "NY":
            ny = int(_float(val) or 1)
        elif key == "DX":
            dx = _float(val) * scale
        elif key == "DY":
            dy = _float(val) * scale
    if len(insts) > 1:
        return {"instances": insts}
    if nx * ny > 1:
        return {"nx": nx, "ny": ny, "dx": dx, "dy": dy}
    return {}


def parse_odb_stephdr(path: str | Path) -> dict:
    return parse_odb_stephdr_text(Path(path).read_text(encoding="utf-8", errors="replace"))


def find_odb_stephdr(path: str | Path) -> Path | None:
    path = Path(path)
    if path.is_file():
        if path.name.lower() == "stephdr":
            return path
        path = path.parent
    try:
        for child in path.rglob("*"):
            if child.is_file() and child.name.lower() == "stephdr":
                return child
    except OSError:
        return None
    return None


def apply_cad_panel(placements, spec: dict | None):
    """Expand a single-cell placement list by CAD panel / StepRepeat."""
    from .panel import PanelSpec, extend_array

    spec = spec or {}
    insts = spec.get("instances") or []
    if insts:
        useful = [
            inst
            for inst in insts
            if abs(float(inst.get("x") or 0)) > 1e-9
            or abs(float(inst.get("y") or 0)) > 1e-9
            or abs(float(inst.get("rot") or 0)) > 1e-9
            or inst.get("mirror")
        ]
        if not useful and len(insts) <= 1:
            return list(placements or []), {"copies": 1}
        out = []
        for i, inst in enumerate(insts):
            cell = PanelSpec(
                offset_x=float(inst.get("x") or 0),
                offset_y=float(inst.get("y") or 0),
                angle=float(inst.get("rot") or 0),
                count_x=1,
                count_y=1,
                mirror_x=bool(inst.get("mirror")),
            )
            copies = extend_array(list(placements or []), cell)
            if i:
                for p in copies:
                    extra = dict(getattr(p, "extra", None) or {})
                    extra["panel"] = str(i)
                    p.extra = extra
                    if p.refdes:
                        p.refdes = "{0}_{1}".format(p.refdes, i)
            out.extend(copies)
        return out, {"copies": len(insts)}
    nx = max(1, int(spec.get("nx") or 1))
    ny = max(1, int(spec.get("ny") or 1))
    if nx * ny <= 1:
        return list(placements or []), {"copies": 1}
    ps = PanelSpec(
        offset_x=float(spec.get("ox") or 0),
        offset_y=float(spec.get("oy") or 0),
        pitch_x=float(spec.get("dx") or 0),
        pitch_y=float(spec.get("dy") or 0),
        count_x=nx,
        count_y=ny,
    )
    rows = extend_array(list(placements or []), ps)
    return rows, {"copies": nx * ny, "nx": nx, "ny": ny}


def parse_kicad_pos_text(text: str, *, path: str = "") -> list[Placement]:
    """KiCad footprint position file (.pos): Ref,Val,Package,PosX,PosY,Rot,Side."""
    import csv
    from io import StringIO

    scale = _cad_unit_scale(text, 1.0)
    side0 = "B" if re.search(r"(bot|bottom)", Path(path).name.lower()) else "T"
    buf = []
    for raw in (text or "").splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        buf.append(raw)
    rows: list[Placement] = []
    if not buf:
        return rows
    reader = csv.reader(StringIO("\n".join(buf)))
    header = None

    def _num(rec, by, *keys, index=None):
        for key in keys:
            val = by.get(key)
            if val not in (None, ""):
                try:
                    return float(val)
                except ValueError:
                    continue
        if index is not None and index < len(rec):
            try:
                return float(rec[index])
            except (ValueError, TypeError):
                return 0.0
        return 0.0

    for rec in reader:
        rec = [str(c or "").strip().strip('"') for c in rec]
        if not rec or not rec[0]:
            continue
        low = [re.sub(r"\s+", "", c.lower()) for c in rec]
        if header is None and any(h in {"ref", "refdes", "designator", "reference"} for h in low):
            header = low
            continue
        if not re.match(r"^[A-Za-z]+", rec[0]):
            continue
        if header:
            by = {header[i]: (rec[i] if i < len(rec) else "") for i in range(len(header))}
            ref = by.get("ref") or by.get("refdes") or by.get("designator") or by.get("reference") or rec[0]
            val = by.get("val") or by.get("value") or by.get("comment") or ""
            pkg = by.get("package") or by.get("footprint") or by.get("pkg") or ""
            x = _num(rec, by, "posx", "midx", "x", "centerx", index=3)
            y = _num(rec, by, "posy", "midy", "y", "centery", index=4)
            rot = _num(rec, by, "rot", "rotation", "angle", index=5)
            side = _pads_side(by.get("side") or by.get("layer") or side0)
        else:
            if len(rec) < 6:
                continue
            ref, val, pkg = rec[0], rec[1], rec[2]
            try:
                x, y, rot = float(rec[3]), float(rec[4]), float(rec[5])
            except (ValueError, IndexError):
                continue
            side = _pads_side(rec[6]) if len(rec) > 6 else side0
        extra = {"cad": "KICAD", "side": side}
        if pkg:
            extra["footprint"] = pkg
        rows.append(
            Placement(
                ref,
                x * scale,
                y * scale,
                rot,
                0,
                0.0,
                0.0,
                0.9,
                "KICAD",
                part=str(val or pkg or ""),
                extra=extra,
            )
        )
    return rows


def parse_kicad_pos(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_kicad_pos_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def _paren_blocks(text: str, names: tuple[str, ...]) -> list[str]:
    out: list[str] = []
    i = 0
    n = len(text or "")
    low = (text or "").lower()
    while i < n:
        hit = -1
        for name in names:
            tok = "(" + name
            j = low.find(tok, i)
            if j < 0:
                continue
            end = j + len(tok)
            if end < n and low[end] not in " \t\n\r\")":
                continue
            if hit < 0 or j < hit:
                hit = j
        if hit < 0:
            break
        depth = 0
        k = hit
        while k < n:
            ch = text[k]
            if ch == '"':
                k += 1
                while k < n and text[k] != '"':
                    k += 2 if text[k] == "\\" else 1
                k += 1
                continue
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    out.append(text[hit : k + 1])
                    i = k + 1
                    break
            k += 1
        else:
            break
    return out


def parse_kicad_pcb_text(text: str, *, path: str = "") -> list[Placement]:
    """KiCad board file (.kicad_pcb) footprint / module (mm)."""
    rows: list[Placement] = []
    for block in _paren_blocks(text or "", ("footprint", "module")):
        if "exclude_from_pos_files" in block:
            continue
        atm = re.search(
            r"\(at\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)(?:\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?))?",
            block,
        )
        if not atm:
            continue
        x, y = float(atm.group(1)), float(atm.group(2))
        rot = float(atm.group(3) or 0)
        refm = re.search(r'\(property\s+"Reference"\s+"([^"]+)"', block)
        if not refm:
            refm = re.search(r'\(fp_text\s+reference\s+"?([^)\s"]+)"?', block, re.I)
        valm = re.search(r'\(property\s+"Value"\s+"([^"]+)"', block)
        if not valm:
            valm = re.search(r'\(fp_text\s+value\s+"?([^)\s"]+)"?', block, re.I)
        pkgm = re.match(r'\((?:footprint|module)\s+"([^"]+)"', block, re.I)
        if not pkgm:
            pkgm = re.match(r"\((?:footprint|module)\s+(\S+)", block, re.I)
        layer = ""
        lm = re.search(r'\(layer\s+"?([^)\s"]+)"?', block, re.I)
        if lm:
            layer = lm.group(1)
        lu = layer.upper()
        side = "B" if lu.startswith("B") or "BACK" in lu or "BOTTOM" in lu else "T"
        ref = (refm.group(1) if refm else "") or ""
        if not ref or not re.match(r"^[A-Za-z]+", ref):
            continue
        pkg = pkgm.group(1) if pkgm else ""
        val = valm.group(1) if valm else pkg
        extra = {"cad": "KICAD", "side": side}
        if pkg:
            extra["footprint"] = pkg
        pad = re.search(
            r'\(pad\s+"?1"?[\s\S]{0,240}?\(at\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)',
            block,
        )
        if not pad:
            pad = re.search(
                r'\(pad\s+"A1"[\s\S]{0,240}?\(at\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)',
                block,
                re.I,
            )
        if pad:
            dx, dy = float(pad.group(1)), float(pad.group(2))
            rad = math.radians(rot)
            extra["polar_x"] = str(round(dx * math.cos(rad) - dy * math.sin(rad), 4))
            extra["polar_y"] = str(round(dx * math.sin(rad) + dy * math.cos(rad), 4))
            extra["pin"] = "1"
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
                "KICAD",
                part=str(val or ""),
                extra=extra,
            )
        )
    return rows


def parse_kicad_pcb(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_kicad_pcb_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def looks_like_kicad_pcb(text: str) -> bool:
    head = (text or "")[:8192].lower()
    if "(kicad_pcb" in head:
        return True
    return ("(footprint" in head or "(module" in head) and "(at" in head


def parse_zuken_fte_text(text: str, *, path: str = "") -> list[Placement]:
    """Zuken CR-5000 / CR-8000 FTE component list (REF PKG X Y ROT SIDE)."""
    scale = _cad_unit_scale(text, 1.0)
    side0 = "B" if re.search(r"(bot|bottom)", Path(path).name.lower()) else "T"
    rows: list[Placement] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line[0] in {";", "#"}:
            continue
        if line.startswith("."):
            continue
        if line.upper().split()[0] in {"REFDES", "REF", "UNITS", "UNIT"}:
            continue
        bits = [tok for tok in line.replace(",", " ").replace("\t", " ").split() if tok]
        if len(bits) < 4 or not re.match(r"^[A-Za-z]+", bits[0]):
            continue
        pkg = ""
        rest: list[str] = []
        try:
            x, y, rot = float(bits[1]), float(bits[2]), float(bits[3])
            rest = bits[4:]
            pkg = rest[0] if rest else ""
        except ValueError:
            pkg = bits[1]
            if len(bits) < 4:
                continue
            try:
                x, y = float(bits[2]), float(bits[3])
            except (ValueError, IndexError):
                continue
            rot = 0.0
            rest = bits[4:]
            if rest:
                try:
                    rot = float(rest[0])
                    rest = rest[1:]
                except ValueError:
                    pass
        side = side0
        cleaned_pkg = pkg
        for tok in rest:
            if tok.upper() in {"TOP", "BOTTOM", "BOT", "FRONT", "BACK"}:
                side = _pads_side(tok)
                if tok == cleaned_pkg:
                    cleaned_pkg = ""
        if cleaned_pkg.upper() in {"TOP", "BOTTOM", "BOT", "FRONT", "BACK"}:
            cleaned_pkg = ""
        extra = {"cad": "ZUKEN", "side": side}
        if cleaned_pkg:
            extra["footprint"] = cleaned_pkg
        rows.append(
            Placement(
                bits[0],
                x * scale,
                y * scale,
                rot,
                0,
                0.0,
                0.0,
                0.9,
                "ZUKEN",
                part=str(cleaned_pkg or ""),
                extra=extra,
            )
        )
    return rows


def parse_zuken_fte(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_zuken_fte_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_kicad_nets_text(text: str) -> list[dict]:
    """KiCad sexp netlist (export/net/node) used with .pos files."""
    rows: list[dict] = []
    net = ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        nm = re.search(r'\(net\b[^()\n]*\(name\s+"?([^)\s"]+)"?', line, re.I)
        if not nm:
            nm = re.search(r'\(name\s+"?([^)\s"]+)"?', line, re.I) if "(net" in line.lower() else None
        if nm:
            net = nm.group(1)
        for nd in re.finditer(r'\(node\s+\(ref\s+"?([^)\s"]+)"?\)\s+\(pin\s+"?([^)\s"]+)"?\)', line, re.I):
            if not net:
                continue
            rows.append({"refdes": nd.group(1), "pin": nd.group(2), "net": net})
    return rows


def parse_kicad_nets(path: str | Path) -> list[dict]:
    return parse_kicad_nets_text(Path(path).read_text(encoding="utf-8", errors="replace"))


def parse_ipc2581_stackup_text(text: str) -> float | None:
    """IPC-2581 Stackup overallThickness -> board thickness in mm."""
    root = ET.fromstring(text)
    scale = _ipc2581_scale(root)
    for el in root.iter():
        if _local(el.tag) != "Stackup":
            continue
        t = _attr(el, "overallThickness", "thickness", "overall_thickness")
        if not t:
            for ch in el:
                if _local(ch.tag).lower() in {"overallthickness", "thickness"}:
                    t = (ch.text or "").strip() or _attr(ch, "value")
                    break
        if t:
            v = _float(t) * scale
            if v > 0:
                return round(v, 4)
    return None


def parse_ipc2581_stackup(path: str | Path) -> float | None:
    return parse_ipc2581_stackup_text(Path(path).read_text(encoding="utf-8", errors="replace"))


def parse_altium_pnp_text(text: str, *, path: str = "") -> list[Placement]:
    """Altium Designer / EasyEDA Pick and Place (Designator + Center-X units)."""
    import csv
    from io import StringIO

    scale = 1.0
    blob = text or ""
    lowhead = blob[:4096].lower()
    cad = "EASYEDA" if "easyeda" in lowhead else "ALTIUM"
    if re.search(r"(?im)units?\s*[:=]\s*mils?\b", blob) or "center-x(mil)" in lowhead:
        scale = 0.0254
    elif re.search(r"(?im)units?\s*[:=]\s*inch", blob) or "center-x(in)" in lowhead:
        scale = 25.4
    buf = []
    for raw in blob.splitlines():
        s = raw.strip()
        if not s:
            continue
        if s.startswith("#") and "designator" not in s.lower() and "mid x" not in s.lower():
            continue
        buf.append(raw)
    rows: list[Placement] = []
    if not buf:
        return rows
    reader = csv.reader(StringIO("\n".join(buf)))
    header = None

    def _num(by, *keys):
        for k in keys:
            v = by.get(k)
            if v in (None, ""):
                continue
            raw = str(v).strip()
            low = raw.lower().replace(" ", "")
            try:
                val = float(re.sub(r"[^0-9.+-]", "", raw) or 0)
            except ValueError:
                continue
            if low.endswith("mil") or "(mil)" in k:
                return val * 0.0254
            if low.endswith("inch") or low.endswith("in") or "(in)" in k:
                return val * 25.4
            if low.endswith("mm") or "(mm)" in k:
                return val
            return val * scale
        return 0.0

    for rec in reader:
        rec = [str(c or "").strip().strip('"') for c in rec]
        if not rec or not rec[0]:
            continue
        low = [re.sub(r"\s+", "", c.lower()) for c in rec]
        if header is None and any(h in {"designator", "refdes", "ref"} for h in low):
            header = low
            continue
        if header is None or not re.match(r"^[A-Za-z]+", rec[0]):
            continue
        by = {header[i]: (rec[i] if i < len(rec) else "") for i in range(len(header))}
        ref = by.get("designator") or by.get("refdes") or by.get("ref") or rec[0]
        if ref.lower() in {"designator", "refdes", "ref"}:
            continue
        x = _num(by, "center-x(mm)", "center-x(mil)", "center-x(in)", "centerx", "midx", "midx(mil)", "midx(mm)", "x")
        y = _num(by, "center-y(mm)", "center-y(mil)", "center-y(in)", "centery", "midy", "midy(mil)", "midy(mm)", "y")
        rot = 0.0
        for rk in ("rotation", "rot", "angle"):
            rv = by.get(rk)
            if rv in (None, ""):
                continue
            try:
                rot = float(re.sub(r"[^0-9.+-]", "", str(rv)) or 0)
                break
            except ValueError:
                continue
        side = _pads_side(by.get("layer") or by.get("side") or "T")
        pkg = by.get("footprint") or by.get("package") or ""
        val = by.get("comment") or by.get("description") or by.get("value") or pkg
        extra = {"cad": cad, "side": side}
        if pkg:
            extra["footprint"] = pkg
        rows.append(
            Placement(ref, x, y, rot, 0, 0.0, 0.0, 0.9, cad, part=str(val or ""), extra=extra)
        )
    return rows


def parse_altium_pnp(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_altium_pnp_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_easyeda_pnp(path: str | Path) -> list[Placement]:
    rows = parse_altium_pnp(path)
    for p in rows:
        extra = dict(p.extra or {})
        extra["cad"] = "EASYEDA"
        p.extra = extra
        p.match = "EASYEDA"
    return rows


def parse_expedition_text(text: str, *, path: str = "") -> list[Placement]:
    """Mentor Expedition / Board Station component report (mils unless UNITS say otherwise)."""
    scale = _cad_unit_scale(text, 0.0254)
    rows: list[Placement] = []
    header = None
    keymap = {
        "refdes": "refdes",
        "ref": "refdes",
        "designator": "refdes",
        "comp_x": "x",
        "compx": "x",
        "x": "x",
        "loc_x": "x",
        "sym_x": "x",
        "comp_y": "y",
        "compy": "y",
        "y": "y",
        "loc_y": "y",
        "comp_rotation": "rot",
        "rotation": "rot",
        "rot": "rot",
        "comp_package": "pkg",
        "package": "pkg",
        "comp_device_type": "pkg",
        "placement_layer": "side",
        "layer": "side",
        "placement_status": "status",
    }
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line[0] in {";", "#", "!"}:
            continue
        bits = [tok for tok in line.replace(",", " ").replace("\t", " ").split() if tok]
        if len(bits) < 4:
            continue
        low = [re.sub(r"[^a-z0-9_]+", "", b.lower()) for b in bits]
        if header is None and any(h in {"refdes", "ref", "designator"} for h in low):
            header = [keymap.get(h, h) for h in low]
            continue
        pkg = ""
        side = "T"
        rot = 0.0
        if header:
            by = {header[i]: (bits[i] if i < len(bits) else "") for i in range(len(header))}
            ref = by.get("refdes") or bits[0]
            if str(by.get("status") or by.get("side") or "").upper().startswith("UNPLACE"):
                continue
            if not re.match(r"^[A-Za-z]+", ref):
                continue
            try:
                x = float(by.get("x") or 0)
                y = float(by.get("y") or 0)
                rot = float(by.get("rot") or 0)
            except ValueError:
                continue
            pkg = by.get("pkg") or ""
            side = _pads_side(by.get("side") or "T")
        else:
            if bits[0].upper() in {"REFDES", "REF"} or not re.match(r"^[A-Za-z]+", bits[0]):
                continue
            ref = bits[0]
            eia = {"01005", "0201", "0402", "0603", "0805", "1206", "1210", "2010", "2512"}
            tok1 = bits[1]
            as_pkg = bool(re.search(r"[A-Za-z]", tok1)) or tok1.upper().replace("-", "") in eia
            if as_pkg:
                pkg = tok1
                try:
                    x, y = float(bits[2]), float(bits[3])
                except (ValueError, IndexError):
                    continue
                rest = bits[4:]
                if rest:
                    try:
                        rot = float(rest[0])
                        rest = rest[1:]
                    except ValueError:
                        pass
            else:
                try:
                    x, y, rot = float(bits[1]), float(bits[2]), float(bits[3])
                    rest = bits[4:]
                except ValueError:
                    continue
            skip = False
            for tok in rest:
                up = tok.upper()
                if up.startswith("UNPLACE"):
                    skip = True
                    break
                if up in {"TOP", "BOTTOM", "BOT", "FRONT", "BACK"}:
                    side = _pads_side(tok)
                elif not pkg and re.match(r"^[A-Za-z]", tok) and up not in {"TOP", "BOTTOM"}:
                    pkg = tok
            if skip:
                continue
        extra = {"cad": "EXPEDITION", "side": side}
        if pkg:
            extra["footprint"] = pkg
        rows.append(
            Placement(ref, x * scale, y * scale, rot, 0, 0.0, 0.0, 0.9, "EXPEDITION", part=str(pkg or ""), extra=extra)
        )
    return rows


def parse_expedition(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_expedition_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_proteus_pnp_text(text: str, *, path: str = "") -> list[Placement]:
    """Labcenter Proteus ARES pick-and-place (default thou/mil)."""
    scale = _cad_unit_scale(text, 0.0254)
    if re.search(r"(?im)\b(thou|mil)\b", text or "") and scale == 1.0:
        scale = 0.0254
    rows: list[Placement] = []
    header = None
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line[0] in {";", "#"}:
            continue
        bits = [tok for tok in line.replace("\t", ",").split(",") if tok != ""]
        if len(bits) == 1:
            bits = [tok for tok in line.split() if tok]
        if len(bits) < 4:
            continue
        low = [re.sub(r"[^a-z0-9_]+", "", b.lower()) for b in bits]
        if header is None and any(h in {"refdes", "ref", "designator"} for h in low):
            header = low
            continue
        if bits[0].upper() in {"REFDES", "REF", "UNITS"}:
            continue
        if not re.match(r"^[A-Za-z]+", bits[0]):
            continue
        if header:
            by = {header[i]: (bits[i] if i < len(bits) else "") for i in range(len(header))}
            ref = by.get("refdes") or bits[0]
            try:
                x = float(by.get("x") or by.get("midx") or bits[2] if False else (by.get("x") or 0))
            except ValueError:
                continue
            def gf(*keys):
                for k in keys:
                    v = by.get(k)
                    if v not in (None, ""):
                        try:
                            return float(v)
                        except ValueError:
                            continue
                return None
            xv = gf("x", "midx", "locx")
            yv = gf("y", "midy", "locy")
            if xv is None or yv is None:
                try:
                    xv, yv = float(bits[2]), float(bits[3]) if len(bits) > 3 and not re.match(r"^[A-Za-z]", bits[1]) else (float(bits[1]), float(bits[2]))
                except (ValueError, IndexError):
                    continue
            rot = gf("rot", "rotation", "angle") or 0.0
            pkg = by.get("package") or by.get("footprint") or by.get("pkg") or ""
            side = _pads_side(by.get("side") or by.get("layer") or "T")
        else:
            ref = bits[0]
            try:
                float(bits[1])
                x, y = float(bits[1]), float(bits[2])
                rot = float(bits[3]) if len(bits) > 3 else 0.0
                pkg = bits[4] if len(bits) > 4 else ""
                rest = bits[4:]
            except ValueError:
                pkg = bits[1]
                try:
                    x, y = float(bits[2]), float(bits[3])
                except (ValueError, IndexError):
                    continue
                rot = 0.0
                rest = bits[4:]
                if rest:
                    try:
                        rot = float(rest[0])
                        rest = rest[1:]
                    except ValueError:
                        pass
            else:
                rest = bits[5:] if len(bits) > 5 else []
            side = "T"
            for tok in rest:
                if tok.upper() in {"TOP", "BOTTOM", "BOT", "FRONT", "BACK"}:
                    side = _pads_side(tok)
            xv, yv = x, y
        extra = {"cad": "PROTEUS", "side": side}
        if pkg:
            extra["footprint"] = pkg
        rows.append(
            Placement(ref, xv * scale, yv * scale, rot, 0, 0.0, 0.0, 0.9, "PROTEUS", part=str(pkg or ""), extra=extra)
        )
    return rows


def parse_proteus_pnp(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_proteus_pnp_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))



def looks_like_diptrace_xml(text: str) -> bool:
    head = (text or "").lstrip("\ufeff")[:8192]
    if re.search(r"<DipTrace\b", head, re.I):
        return True
    low = head.lower()
    if "cadheader" in low or "ipc-2581" in low or "<eagle" in low:
        return False
    return bool(re.search(r"<(?:Component|Item)\b[^>]*RefDes", head, re.I))


def _diptrace_units_scale(root) -> float:
    for el in root.iter():
        if _local(el.tag).lower() not in {"units", "unit"}:
            continue
        u = ((el.text or "") + " " + _attr(el, "value", "units", "unit")).upper()
        if "MIL" in u:
            return 0.0254
        if "INCH" in u or re.search(r"\bIN\b", u):
            return 25.4
        if "MM" in u:
            return 1.0
    return 1.0


def _diptrace_comp_ref(el) -> str:
    tag = _local(el.tag).lower()
    if tag not in {"item", "component"}:
        return ""
    ref = _xml_field(el, "RefDes", "Designator")
    if not ref and tag == "component":
        ref = _xml_field(el, "Name")
    if not re.match(r"^[A-Za-z]+", ref or ""):
        return ""
    if _xml_field(el, "Width") and _xml_field(el, "Height") and not _xml_field(el, "RefDes", "Designator", "Pattern", "Value"):
        return ""
    return ref


def parse_diptrace_xml_text(text: str, *, path: str = "") -> list[Placement]:
    """DipTrace native XML board components (mm unless Units=mil/inch)."""
    xml = (text or "").lstrip("\ufeff")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return []
    scale = _diptrace_units_scale(root)
    rows: list[Placement] = []
    seen: set[str] = set()
    for el in root.iter():
        ref = _diptrace_comp_ref(el)
        if not ref or ref in seen:
            continue
        seen.add(ref)
        x = _float(_xml_field(el, "X", "MidX", "PosX")) * scale
        y = _float(_xml_field(el, "Y", "MidY", "PosY")) * scale
        rot = _float(_xml_field(el, "Angle", "Rotation", "Rot", "Rotate"))
        side = _pads_side(_xml_field(el, "Side", "Layer") or "T")
        pkg = _xml_field(el, "Pattern", "Footprint", "Package")
        val = _xml_field(el, "Value", "Comment") or pkg
        extra = {"cad": "DIPTRACE", "side": side}
        if pkg:
            extra["footprint"] = pkg
        rows.append(Placement(ref, x, y, rot, 0, 0.0, 0.0, 0.9, "DIPTRACE", part=str(val or ""), extra=extra))
    return rows


def _diptrace_pad_children(comp):
    out = []
    for ch in list(comp):
        tag = _local(ch.tag).lower()
        if tag == "pads":
            out.extend(list(ch))
        elif tag == "pad":
            out.append(ch)
    return out


def parse_diptrace_pads_text(text: str, *, path: str = "diptrace") -> "GerberLayer":
    """DipTrace XML component pads as millimetre flashes (grab path)."""
    from .gerber import Aperture, Flash, GerberLayer

    flashes: list[Flash] = []
    apertures: dict[int, Aperture] = {}
    next_d = 10
    d_of: dict[tuple, int] = {}
    layer_name = Path(path).stem or "diptrace"
    xml = (text or "").lstrip("\ufeff")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        root = None

    def dcode(kind: str, w: float, h: float) -> int:
        nonlocal next_d
        key = (kind, round(w, 4), round(h, 4))
        if key not in d_of:
            apertures[next_d] = Aperture(next_d, kind, w, h)
            d_of[key] = next_d
            next_d += 1
        return d_of[key]

    if root is not None:
        scale = _diptrace_units_scale(root)
        seen: set[str] = set()
        for el in root.iter():
            ref = _diptrace_comp_ref(el)
            if not ref or ref in seen:
                continue
            seen.add(ref)
            pads = _diptrace_pad_children(el)
            if not pads:
                continue
            ex = _float(_xml_field(el, "X", "MidX", "PosX")) * scale
            ey = _float(_xml_field(el, "Y", "MidY", "PosY")) * scale
            ang = _float(_xml_field(el, "Angle", "Rotation", "Rot", "Rotate"))
            side = _pads_side(_xml_field(el, "Side", "Layer") or "T")
            mirror = side == "B"
            for pad in pads:
                lx = _float(_xml_field(pad, "X", "MidX")) * scale
                ly = _float(_xml_field(pad, "Y", "MidY")) * scale
                w = abs(_float(_xml_field(pad, "Width", "DX", "W")))
                h = abs(_float(_xml_field(pad, "Height", "DY", "H")))
                if w <= 0 and h <= 0:
                    hole = abs(_float(_xml_field(pad, "Hole", "Drill")))
                    if hole <= 0:
                        continue
                    w = h = hole * 1.6
                if w <= 0:
                    w = h
                if h <= 0:
                    h = w
                sh = (_xml_field(pad, "Shape") or "").lower()
                kind = "C" if sh in {"circle", "round"} or (sh in {"oval", "oblong"} and abs(w - h) < 1e-6) else ("O" if sh in {"oval", "oblong"} else "R")
                if kind == "C":
                    h = w
                bx, by = _place_local(lx, ly, ex, ey, ang, mirror=mirror)
                d = dcode(kind, w, h)
                pin = _xml_field(pad, "Name", "Pin", "Number")
                flashes.append(Flash(layer_name, bx, by, w, h, kind, d, (), "", ref, "", pin))
    return GerberLayer(
        path=str(path),
        unit="MM",
        decimals=4,
        apertures=apertures,
        flashes=flashes,
        regions=[],
        draws=[],
        layers=[layer_name],
        source_names=[layer_name, "diptrace"],
    )


def parse_diptrace_pads(path: str | Path):
    path = Path(path)
    return parse_diptrace_pads_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_diptrace_pnp_text(text: str, *, path: str = "") -> list[Placement]:
    """DipTrace pick-and-place CSV or native XML (RefDes, Name, X, Y, Side, Rotate)."""
    import csv
    from io import StringIO

    if looks_like_diptrace_xml(text or ""):
        return parse_diptrace_xml_text(text, path=path)
    scale = _cad_unit_scale(text, 1.0)
    rows: list[Placement] = []
    header = None
    buf = [ln for ln in (text or "").splitlines() if ln.strip() and not (ln.strip().startswith(";") or ln.strip().startswith("#"))]
    if not buf:
        return rows
    for rec in csv.reader(StringIO("\n".join(buf))):
        rec = [str(c or "").strip().strip('"') for c in rec]
        if not rec or not rec[0]:
            continue
        low = [re.sub(r"\s+", "", c.lower()) for c in rec]
        if header is None and any(h in {"refdes", "ref", "designator"} for h in low):
            header = low
            continue
        if header is None or not re.match(r"^[A-Za-z]+", rec[0]):
            continue
        by = {header[i]: (rec[i] if i < len(rec) else "") for i in range(len(header))}
        ref = by.get("refdes") or by.get("ref") or by.get("designator") or rec[0]
        def gf(*keys):
            for k in keys:
                v = by.get(k)
                if v in (None, ""):
                    continue
                try:
                    return float(re.sub(r"[^0-9.+-]", "", str(v)) or 0)
                except ValueError:
                    continue
            return 0.0
        x = gf("x(mm)", "x(mil)", "midx", "x")
        y = gf("y(mm)", "y(mil)", "midy", "y")
        if "x(mil)" in by or "y(mil)" in by:
            x, y = x * 0.0254, y * 0.0254
        else:
            x, y = x * scale, y * scale
        rot = gf("rotate", "rotation", "rot", "angle")
        side = _pads_side(by.get("side") or by.get("layer") or "T")
        pkg = by.get("name") or by.get("footprint") or by.get("pattern") or ""
        val = by.get("value") or by.get("comment") or pkg
        extra = {"cad": "DIPTRACE", "side": side}
        if pkg:
            extra["footprint"] = pkg
        rows.append(Placement(ref, x, y, rot, 0, 0.0, 0.0, 0.9, "DIPTRACE", part=str(val or ""), extra=extra))
    return rows


def parse_diptrace_pnp(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_diptrace_pnp_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_pcad_ascii_text(text: str, *, path: str = "") -> list[Placement]:
    """P-CAD / ACCEL ASCII *PART* (mils unless UNITS say otherwise)."""
    scale = _cad_unit_scale(text, 0.0254)
    rows: list[Placement] = []
    section = ""
    ref = ""
    pkg = ""
    for raw in (text or "").splitlines():
        line = raw.strip().strip("()")
        if not line or line.startswith("."):
            continue
        if line.startswith("*") and line.endswith("*"):
            section = line.strip("*").upper().split()[0]
            ref = pkg = ""
            continue
        if line.upper().startswith("ACCEL") or line.upper().startswith("UNITS"):
            continue
        if section not in {"PART", "COMP", "COMPONENT"}:
            continue
        bits = [tok for tok in line.replace(",", " ").replace("\t", " ").split() if tok]
        if not bits:
            continue
        if not ref:
            if not re.match(r"^[A-Za-z]+", bits[0]) or bits[0].upper() in {"TOP", "BOTTOM"}:
                continue
            ref = bits[0]
            if len(bits) >= 5:
                pkg = bits[1]
                try:
                    x, y = float(bits[2]), float(bits[3])
                    rot = float(bits[4]) if len(bits) > 4 else 0.0
                except ValueError:
                    ref = pkg = ""
                    continue
                side = "T"
                for tok in bits[5:]:
                    if tok.upper() in {"TOP", "BOTTOM", "BOT", "FRONT", "BACK"}:
                        side = _pads_side(tok)
                extra = {"cad": "PCAD", "side": side}
                if pkg:
                    extra["footprint"] = pkg
                rows.append(Placement(ref, x * scale, y * scale, rot, 0, 0.0, 0.0, 0.9, "PCAD", part=str(pkg or ""), extra=extra))
                ref = pkg = ""
            elif len(bits) > 1 and not re.match(r"^[+-]?\d", bits[1]):
                pkg = bits[1]
            continue
        try:
            x, y = float(bits[0]), float(bits[1])
        except ValueError:
            if not pkg:
                pkg = bits[0]
            elif bits[0].upper() in {"TOP", "BOTTOM", "BOT", "FRONT", "BACK"}:
                pass
            continue
        rot = 0.0
        if len(bits) > 2:
            try:
                rot = float(bits[2])
            except ValueError:
                rot = 0.0
        side = "T"
        for tok in bits[2:]:
            if tok.upper() in {"TOP", "BOTTOM", "BOT", "FRONT", "BACK"}:
                side = _pads_side(tok)
        extra = {"cad": "PCAD", "side": side}
        if pkg:
            extra["footprint"] = pkg
        rows.append(Placement(ref, x * scale, y * scale, rot, 0, 0.0, 0.0, 0.9, "PCAD", part=str(pkg or ""), extra=extra))
        ref = pkg = ""
    return rows


def parse_pcad_ascii(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_pcad_ascii_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_pcad_pads_text(text: str, *, path: str = "pcad") -> "GerberLayer":
    """P-CAD / ACCEL ASCII *PATTERN* PAD instantiated at *PART* (mm)."""
    from .gerber import Aperture, Flash, GerberLayer

    flashes: list[Flash] = []
    apertures: dict[int, Aperture] = {}
    next_d = 10
    d_of: dict[tuple, int] = {}
    layer_name = Path(path).stem or "pcad"
    scale = _cad_unit_scale(text, 0.0254)

    def dcode(kind: str, w: float, h: float) -> int:
        nonlocal next_d
        key = (kind, round(w, 4), round(h, 4))
        if key not in d_of:
            apertures[next_d] = Aperture(next_d, kind, w, h)
            d_of[key] = next_d
            next_d += 1
        return d_of[key]

    patterns: dict[str, list] = {}
    section = ""
    cur = ""
    for raw in (text or "").splitlines():
        line = raw.strip().strip("()")
        if not line or line.startswith("."):
            continue
        if line.startswith("*") and (line.endswith("*") or line.upper().startswith("*PATTERN") or line.upper().startswith("*PART")):
            section = line.strip("*").upper().split()[0]
            cur = ""
            continue
        if section not in {"PATTERN", "PARTTYPE", "DECAL", "PADSTACK", "TYPE"}:
            continue
        bits = [tok for tok in line.replace(",", " ").replace("\t", " ").split() if tok]
        if not bits:
            continue
        if bits[0].upper() == "PAD":
            nums = []
            pin = ""
            for tok in bits[1:]:
                try:
                    nums.append(float(tok))
                except ValueError:
                    if not pin:
                        pin = tok
            if len(nums) >= 5 and abs(nums[0] - int(nums[0])) < 1e-9 and 0 <= abs(nums[0]) < 10000:
                pin = pin or str(int(nums[0]))
                lx, ly = nums[1], nums[2]
                w, h = abs(nums[3]), abs(nums[4])
            elif len(nums) >= 4:
                lx, ly = nums[0], nums[1]
                w, h = abs(nums[2]), abs(nums[3])
            elif len(nums) >= 3:
                lx, ly = nums[0], nums[1]
                w = h = abs(nums[2])
            else:
                continue
            if w <= 0:
                w = h or 0.5
            if h <= 0:
                h = w
            kind = "C" if abs(w - h) < 1e-9 else "R"
            if kind == "C":
                h = w
            if cur:
                patterns.setdefault(cur, []).append((lx * scale, ly * scale, w * scale, h * scale, kind, pin))
            continue
        if re.match(r"^[A-Za-z][A-Za-z0-9_.-]*$", bits[0]) and bits[0].upper() not in {"TOP", "BOTTOM", "PAD"}:
            cur = bits[0]
            patterns.setdefault(cur, [])
    for p in parse_pcad_ascii_text(text, path=path):
        pkg = str(getattr(p, "part", "") or "")
        extra = dict(getattr(p, "extra", None) or {})
        pads = patterns.get(pkg) or patterns.get(extra.get("footprint") or "") or []
        if not pads:
            continue
        ex = float(getattr(p, "x", 0) or 0)
        ey = float(getattr(p, "y", 0) or 0)
        ang = float(getattr(p, "rotation", 0) or 0)
        mirror = str(extra.get("side") or "T")[:1].upper() == "B"
        for lx, ly, w, h, kind, pin in pads:
            bx, by = _place_local(lx, ly, ex, ey, ang, mirror=mirror)
            d = dcode(kind, w, h)
            flashes.append(Flash(layer_name, bx, by, w, h, kind, d, (), "", getattr(p, "refdes", "") or "", "", pin))
    return GerberLayer(
        path=str(path),
        unit="MM",
        decimals=4,
        apertures=apertures,
        flashes=flashes,
        regions=[],
        draws=[],
        layers=[layer_name],
        source_names=[layer_name, "pcad"],
    )


def parse_pcad_pads(path: str | Path):
    path = Path(path)
    return parse_pcad_pads_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def _norm_cad_head(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


def _len_tok(s, scale: float) -> float:
    t = str(s or "").strip()
    low = t.lower()
    m = re.search(r"[+-]?[0-9.]+", t)
    if not m:
        return 0.0
    v = float(m.group(0))
    if "mm" in low:
        return v
    if "inch" in low or re.search(r"\bin\b", low):
        return v * 25.4
    if "mil" in low:
        return v * 0.0254
    return v * scale


def _table_records(text: str) -> list[list[str]]:
    import csv
    from io import StringIO

    buf = []
    for ln in (text or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        if s[0] in {";", "#"}:
            continue
        if s.startswith("%"):
            continue
        if re.match(r"(?i)^UNITS?\b", s):
            continue
        buf.append(s)
    if not buf:
        return []
    sample = buf[0]
    for s in buf:
        if s.count(";") >= 2 or s.count(",") >= 2 or s.count("	") >= 2:
            sample = s
            break
    delim = ","
    if sample.count(";") > sample.count(","):
        delim = ";"
    if sample.count("\t") >= max(sample.count(delim), 1) and "\t" in sample:
        delim = "\t"
    out = []
    for rec in csv.reader(StringIO("\n".join(buf)), delimiter=delim):
        rec = [str(c or "").strip().strip('"') for c in rec]
        if len(rec) == 1:
            rec = [t for t in rec[0].replace(",", " ").split() if t]
        if rec and rec[0]:
            out.append(rec)
    return out


def parse_target3001_text(text: str, *, path: str = "") -> list[Placement]:
    """Target 3001! / PCB-POOL pick-place (semicolon or header CSV)."""
    scale = _cad_unit_scale(text, 1.0)
    rows: list[Placement] = []
    header = None
    for rec in _table_records(text):
        low = [_norm_cad_head(c) for c in rec]
        if header is None and any(h in {"refdes", "ref", "designator", "bauteil", "part"} for h in low):
            if any(h in {"x", "xmm", "xmil", "midx"} for h in low) or "bauteil" in low:
                header = low
                continue
        if header is None:
            if not re.match(r"^[A-Za-z]+", rec[0]) or len(rec) < 3:
                continue
            try:
                x, y = _len_tok(rec[1], scale), _len_tok(rec[2], scale)
            except (ValueError, IndexError):
                continue
            rot = _len_tok(rec[3], 1.0) if len(rec) > 3 else 0.0
            side = "T"
            pkg = rec[5] if len(rec) > 5 else (rec[4] if len(rec) > 4 else "")
            val = rec[4] if len(rec) > 4 else pkg
            for tok in rec[3:]:
                if tok.upper() in {"TOP", "BOTTOM", "BOT", "FRONT", "BACK"}:
                    side = _pads_side(tok)
            extra = {"cad": "TARGET3001", "side": side}
            if pkg:
                extra["footprint"] = pkg
            rows.append(Placement(rec[0], x, y, rot, 0, 0.0, 0.0, 0.9, "TARGET3001", part=str(val or ""), extra=extra))
            continue
        by = {header[i]: (rec[i] if i < len(rec) else "") for i in range(len(header))}
        if not re.match(r"^[A-Za-z]+", rec[0]):
            continue
        def gf(*keys):
            for k in keys:
                v = by.get(k)
                if v in (None, ""):
                    continue
                return _len_tok(v, 1.0)
            return 0.0
        x = gf("xmm", "xmil", "midx", "x")
        y = gf("ymm", "ymil", "midy", "y")
        if "xmil" in by or "ymil" in by:
            x, y = x * 0.0254, y * 0.0254
        else:
            x, y = x * scale if "xmm" not in by else x, y * scale if "ymm" not in by else y
        rot = gf("drehung", "rotation", "rot", "phi", "angle")
        side = _pads_side(by.get("lage") or by.get("layer") or by.get("side") or by.get("seite") or "T")
        pkg = by.get("gehaeuse") or by.get("package") or by.get("footprint") or by.get("gehaus") or by.get("gehuse") or ""
        val = by.get("wert") or by.get("value") or by.get("comment") or pkg
        ref = by.get("bauteil") or by.get("refdes") or by.get("ref") or by.get("designator") or rec[0]
        extra = {"cad": "TARGET3001", "side": side}
        if pkg:
            extra["footprint"] = pkg
        rows.append(Placement(ref, x, y, rot, 0, 0.0, 0.0, 0.9, "TARGET3001", part=str(val or ""), extra=extra))
    return rows


def parse_target3001(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_target3001_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_pulsonix_text(text: str, *, path: str = "") -> list[Placement]:
    """Pulsonix quoted centroid CSV (Component ID / X Coordinate)."""
    scale = _cad_unit_scale(text, 1.0)
    rows: list[Placement] = []
    header = None
    for rec in _table_records(text):
        low = [_norm_cad_head(c) for c in rec]
        if header is None and any(h in {"componentid", "refdes", "designator", "ref"} for h in low):
            header = low
            continue
        if header is None or not re.match(r"^[A-Za-z]+", rec[0]):
            continue
        by = {header[i]: (rec[i] if i < len(rec) else "") for i in range(len(header))}
        def gf(*keys):
            for k in keys:
                v = by.get(k)
                if v in (None, ""):
                    continue
                return _len_tok(v, 1.0)
            return 0.0
        x = gf("xcoordinate", "xmm", "midx", "x")
        y = gf("ycoordinate", "ymm", "midy", "y")
        x, y = x * scale, y * scale
        rot = gf("rotation", "rot", "angle", "phi")
        side = _pads_side(by.get("side") or by.get("layer") or by.get("placementlayer") or "T")
        pkg = by.get("partname") or by.get("footprint") or by.get("pattern") or by.get("package") or ""
        val = by.get("value") or by.get("comment") or pkg
        ref = by.get("componentid") or by.get("refdes") or by.get("designator") or by.get("ref") or rec[0]
        extra = {"cad": "PULSONIX", "side": side}
        if pkg:
            extra["footprint"] = pkg
        rows.append(Placement(ref, x, y, rot, 0, 0.0, 0.0, 0.9, "PULSONIX", part=str(val or ""), extra=extra))
    return rows


def parse_pulsonix(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_pulsonix_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_hyperlynx_text(text: str, *, path: str = "") -> list[Placement]:
    """Mentor HyperLynx Board File COMPONENT blocks (default mils)."""
    scale = _cad_unit_scale(text, 0.0254)
    rows: list[Placement] = []

    def one(name: str, body: str):
        def gv(*keys):
            for key in keys:
                mm = re.search(r"(?im)(?:^|[\s{(])" + re.escape(key) + r"\s*=\s*([^\s,}\r\n]+)", body)
                if mm:
                    return mm.group(1).strip().strip('"')
            return ""
        xs, ys = gv("X", "XPOS"), gv("Y", "YPOS")
        if xs == "" or ys == "":
            return
        x, y = _len_tok(xs, scale), _len_tok(ys, scale)
        rot = _len_tok(gv("ROTATION", "ROT", "ANGLE") or "0", 1.0)
        side = _pads_side(gv("LAYER", "SIDE", "PLACEMENT") or "T")
        pkg = gv("PACKAGE", "DEVICETYPE", "FOOTPRINT", "DEVICE")
        extra = {"cad": "HYPERLYNX", "side": side}
        if pkg:
            extra["footprint"] = pkg
        rows.append(Placement(name, x, y, rot, 0, 0.0, 0.0, 0.9, "HYPERLYNX", part=str(pkg or ""), extra=extra))

    for m in re.finditer(r"\{COMPONENT\s+([^\s}]+)([^}]*)\}", text or "", re.I | re.S):
        one(m.group(1).strip().strip('"'), m.group(2))
    if not rows:
        for m in re.finditer(r"\(COMPONENT\s+([^\s)]+)([^)]*)\)", text or "", re.I | re.S):
            one(m.group(1).strip().strip('"'), m.group(2))
    return rows


def parse_hyperlynx(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_hyperlynx_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_boardstation_text(text: str, *, path: str = "") -> list[Placement]:
    """Mentor Board Station / Expedition ASCII component list (default mils)."""
    scale = _cad_unit_scale(text, 0.0254)
    rows: list[Placement] = []
    cur: dict | None = None

    def flush(item):
        if not item or not item.get("ref"):
            return
        extra = {"cad": "BOARDSTATION", "side": item.get("side") or "T"}
        pkg = item.get("pkg") or ""
        if pkg:
            extra["footprint"] = pkg
        rows.append(
            Placement(
                item["ref"],
                float(item.get("x") or 0),
                float(item.get("y") or 0),
                float(item.get("rot") or 0),
                0,
                0.0,
                0.0,
                0.9,
                "BOARDSTATION",
                part=str(pkg or ""),
                extra=extra,
            )
        )

    section = ""
    for raw in (text or "").splitlines():
        line = raw.strip().strip("()")
        if not line or line.startswith(";") or line.startswith("#"):
            continue
        up = line.upper()
        if line.startswith(".") or (line.startswith("*") and line.endswith("*")):
            section = line.strip(".*").upper().split()[0]
            continue
        if up.startswith("COMPONENT") or (up.startswith("COMP ") and "=" not in line):
            flush(cur)
            bits = [t for t in line.replace(",", " ").split() if t]
            name = bits[1] if len(bits) > 1 else ""
            cur = {"ref": name, "x": 0.0, "y": 0.0, "rot": 0.0, "side": "T", "pkg": ""}
            if len(bits) >= 5:
                try:
                    cur["x"] = _len_tok(bits[2], scale)
                    cur["y"] = _len_tok(bits[3], scale)
                    cur["rot"] = _len_tok(bits[4], 1.0)
                    for tok in bits[5:]:
                        tu = tok.upper()
                        if tu in {"TOP", "BOTTOM", "BOT", "FRONT", "BACK"}:
                            cur["side"] = _pads_side(tok)
                        elif not re.match(r"^[+-]?\d", tok):
                            cur["pkg"] = tok
                    flush(cur)
                    cur = None
                except ValueError:
                    pass
            continue
        if cur is not None:
            m = re.match(
                r"(?i)^(X|Y|ROT|ROTATION|ANGLE|SIDE|LAYER|PACKAGE|FOOTPRINT|PKG)\s*[:=]?\s+(\S+)",
                line,
            )
            if m:
                key, val = m.group(1).upper(), m.group(2).strip().strip('"')
                if key == "X":
                    cur["x"] = _len_tok(val, scale)
                elif key == "Y":
                    cur["y"] = _len_tok(val, scale)
                elif key in {"ROT", "ROTATION", "ANGLE"}:
                    cur["rot"] = _len_tok(val, 1.0)
                elif key in {"SIDE", "LAYER"}:
                    cur["side"] = _pads_side(val)
                else:
                    cur["pkg"] = val
                continue
            if up in {"END", "ENDCOMPONENT", ".END"}:
                flush(cur)
                cur = None
                continue
        if section in {"COMPONENTS", "COMP", "COMPONENT", "PART"}:
            bits = [t for t in line.replace(",", " ").split() if t]
            if len(bits) >= 3 and re.match(r"^[A-Za-z]+", bits[0]) and bits[0].upper() not in {"TOP", "BOTTOM"}:
                try:
                    x, y = _len_tok(bits[1], scale), _len_tok(bits[2], scale)
                except (ValueError, IndexError):
                    continue
                rot = _len_tok(bits[3], 1.0) if len(bits) > 3 else 0.0
                side = "T"
                pkg = ""
                for tok in bits[3:]:
                    tu = tok.upper()
                    if tu in {"TOP", "BOTTOM", "BOT", "FRONT", "BACK"}:
                        side = _pads_side(tok)
                    elif not re.match(r"^[+-]?\d", tok):
                        pkg = tok
                extra = {"cad": "BOARDSTATION", "side": side}
                if pkg:
                    extra["footprint"] = pkg
                rows.append(
                    Placement(bits[0], x, y, rot, 0, 0.0, 0.0, 0.9, "BOARDSTATION", part=str(pkg or ""), extra=extra)
                )
    flush(cur)
    return rows


def parse_boardstation(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_boardstation_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_designspark_pnp_text(text: str, *, path: str = "") -> list[Placement]:
    """RS DesignSpark PCB pick-and-place (Designator / Mid X)."""
    import csv
    from io import StringIO

    scale = _cad_unit_scale(text, 1.0)
    rows: list[Placement] = []
    buf = []
    for raw in (text or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        if s.startswith("#") and "designator" not in s.lower() and "mid x" not in s.lower():
            continue
        buf.append(raw)
    if not buf:
        return rows
    header = None
    for rec in csv.reader(StringIO("\n".join(buf))):
        rec = [str(c or "").strip().strip('"') for c in rec]
        if not rec or not rec[0]:
            continue
        low = [re.sub(r"\s+", "", c.lower()) for c in rec]
        if header is None and any(h in {"designator", "refdes", "ref"} for h in low):
            header = low
            continue
        if header is None or not re.match(r"^[A-Za-z]+", rec[0]):
            continue
        by = {header[i]: (rec[i] if i < len(rec) else "") for i in range(len(header))}
        ref = by.get("designator") or by.get("refdes") or by.get("ref") or rec[0]
        def gf(*keys):
            for k in keys:
                v = by.get(k)
                if v in (None, ""):
                    continue
                try:
                    return float(re.sub(r"[^0-9.+-]", "", str(v)) or 0)
                except ValueError:
                    continue
            return 0.0
        x = gf("midx(mm)", "midx", "x(mm)", "x")
        y = gf("midy(mm)", "midy", "y(mm)", "y")
        rot = gf("rotation", "rot", "angle")
        side = _pads_side(by.get("layer") or by.get("side") or "T")
        pkg = by.get("footprint") or by.get("package") or ""
        val = by.get("comment") or by.get("value") or pkg
        extra = {"cad": "DESIGNSPARK", "side": side}
        if pkg:
            extra["footprint"] = pkg
        rows.append(
            Placement(ref, x * scale, y * scale, rot, 0, 0.0, 0.0, 0.9, "DESIGNSPARK", part=str(val or ""), extra=extra)
        )
    return rows


def parse_designspark_pnp(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_designspark_pnp_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def looks_like_designspark(text: str) -> bool:
    head = (text or "")[:4096].lower()
    return "designspark" in head or ("mid x" in head and "ref x" in head)


GEDA_EL = re.compile(
    r'Element\[\s*(?:"[^"]*"|[^\s\]]+)\s+"([^"]*)"\s+"([^"]*)"\s+"([^"]*)"\s+'
    r"([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)",
    re.I,
)


def parse_geda_pcb_text(text: str, *, path: str = "") -> list[Placement]:
    """gEDA / PCB Element[flags desc name value MX MY ...] (centimil or mm)."""
    rows: list[Placement] = []
    hits = list(GEDA_EL.finditer(text or ""))
    nums = [(float(m.group(4)), float(m.group(5))) for m in hits]
    scale = 1.0
    if nums and max(max(abs(a), abs(b)) for a, b in nums) > 100:
        scale = 0.000254
    for m in hits:
        pkg, ref, val = m.group(1), m.group(2), m.group(3)
        if not re.match(r"^[A-Za-z]+", ref or ""):
            continue
        x, y = float(m.group(4)) * scale, float(m.group(5)) * scale
        extra = {"cad": "GEDA", "side": "T"}
        if pkg:
            extra["footprint"] = pkg
        rows.append(
            Placement(ref, x, y, 0.0, 0, 0.0, 0.0, 0.9, "GEDA", part=str(val or pkg or ""), extra=extra)
        )
    return rows


def parse_geda_pcb(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_geda_pcb_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def _geda_num(tok: str, scale: float):
    t = str(tok or "").strip().strip('"')
    m = re.match(r"([+-]?\d+(?:\.\d+)?)(mm|mil|in)?$", t, re.I)
    if not m:
        return None
    v = float(m.group(1))
    u = (m.group(2) or "").lower()
    if u == "mm":
        return v
    if u == "mil":
        return v * 0.0254
    if u == "in":
        return v * 25.4
    return v * scale


def parse_geda_pads_text(text: str, *, path: str = "geda") -> "GerberLayer":
    """gEDA / PCB Element Pad[] / Pin[] as millimetre flashes (grab path)."""
    from .gerber import Aperture, Flash, GerberLayer

    flashes: list[Flash] = []
    apertures: dict[int, Aperture] = {}
    next_d = 10
    d_of: dict[tuple, int] = {}
    layer_name = Path(path).stem or "geda"
    hits = list(GEDA_EL.finditer(text or ""))
    nums = [(float(m.group(4)), float(m.group(5))) for m in hits]
    scale = 0.000254 if nums and max(max(abs(a), abs(b)) for a, b in nums) > 100 else 1.0

    def dcode(kind: str, w: float, h: float) -> int:
        nonlocal next_d
        key = (kind, round(w, 4), round(h, 4))
        if key not in d_of:
            apertures[next_d] = Aperture(next_d, kind, w, h)
            d_of[key] = next_d
            next_d += 1
        return d_of[key]

    body = text or ""
    for m in hits:
        ref = m.group(2)
        if not re.match(r"^[A-Za-z]+", ref or ""):
            continue
        ex, ey = float(m.group(4)) * scale, float(m.group(5)) * scale
        rest = body[m.end() :]
        close = rest.find("]")
        if close < 0:
            continue
        rest = rest[close + 1 :]
        k = 0
        while k < len(rest) and rest[k] in " \t\r\n":
            k += 1
        if k >= len(rest) or rest[k] != "(":
            continue
        blk = _paren_from(rest, k)
        if not blk:
            continue
        for pm in re.finditer(r"Pad\[([^\]]+)\]", blk, re.I):
            toks = pm.group(1).split()
            vals = []
            for tok in toks:
                v = _geda_num(tok, scale)
                if v is not None:
                    vals.append(v)
                if len(vals) >= 5:
                    break
            if len(vals) < 5:
                continue
            x1, y1, x2, y2, th = vals[0], vals[1], vals[2], vals[3], abs(vals[4]) or 0.3
            lx, ly = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            w = abs(x2 - x1) + (0 if abs(x2 - x1) > 1e-12 else th)
            h = abs(y2 - y1) + (0 if abs(y2 - y1) > 1e-12 else th)
            if abs(x2 - x1) < 1e-12:
                w = th
            if abs(y2 - y1) < 1e-12:
                h = th
            kind = "C" if abs(w - h) < 1e-9 else "R"
            if kind == "C":
                h = w
            d = dcode(kind, w, h)
            flashes.append(Flash(layer_name, ex + lx, ey + ly, w, h, kind, d, (), "", ref, "", ""))
        for pm in re.finditer(r"Pin\[([^\]]+)\]", blk, re.I):
            toks = pm.group(1).split()
            vals = []
            for tok in toks:
                v = _geda_num(tok, scale)
                if v is not None:
                    vals.append(v)
                if len(vals) >= 3:
                    break
            if len(vals) < 3:
                continue
            lx, ly, th = vals[0], vals[1], abs(vals[2]) or 0.5
            d = dcode("C", th, th)
            flashes.append(Flash(layer_name, ex + lx, ey + ly, th, th, "C", d, (), "", ref, "", ""))
    return GerberLayer(
        path=str(path),
        unit="MM",
        decimals=4,
        apertures=apertures,
        flashes=flashes,
        regions=[],
        draws=[],
        layers=[layer_name],
        source_names=[layer_name, "geda"],
    )


def parse_geda_pads(path: str | Path):
    path = Path(path)
    return parse_geda_pads_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def looks_like_geda_pcb(text: str) -> bool:
    head = (text or "")[:8192]
    return "Element[" in head


def parse_librepcb_pnp_text(text: str, *, path: str = "") -> list[Placement]:
    """LibrePCB pick-and-place CSV (Designator, Position X/Y)."""
    import csv
    from io import StringIO

    scale = _cad_unit_scale(text, 1.0)
    rows: list[Placement] = []
    buf = []
    for raw in (text or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        if s.startswith("#") and "designator" not in s.lower() and "position" not in s.lower():
            continue
        buf.append(raw)
    if not buf:
        return rows
    header = None
    for rec in csv.reader(StringIO("\n".join(buf))):
        rec = [str(c or "").strip().strip('"') for c in rec]
        if not rec or not rec[0]:
            continue
        low = [re.sub(r"\s+", "", c.lower()) for c in rec]
        if header is None and any(h in {"designator", "refdes", "ref"} for h in low):
            header = low
            continue
        if header is None or not re.match(r"^[A-Za-z]+", rec[0]):
            continue
        by = {header[i]: (rec[i] if i < len(rec) else "") for i in range(len(header))}
        ref = by.get("designator") or by.get("refdes") or by.get("ref") or rec[0]
        def gf(*keys):
            for k in keys:
                v = by.get(k)
                if v in (None, ""):
                    continue
                try:
                    return float(re.sub(r"[^0-9.+-]", "", str(v)) or 0)
                except ValueError:
                    continue
            return 0.0
        x = gf("positionx", "midx", "x")
        y = gf("positiony", "midy", "y")
        rot = gf("rotation", "rot", "angle")
        side = _pads_side(by.get("side") or by.get("layer") or "T")
        pkg = by.get("package") or by.get("footprint") or ""
        val = by.get("value") or by.get("comment") or pkg
        extra = {"cad": "LIBREPCB", "side": side}
        if pkg:
            extra["footprint"] = pkg
        rows.append(
            Placement(ref, x * scale, y * scale, rot, 0, 0.0, 0.0, 0.9, "LIBREPCB", part=str(val or ""), extra=extra)
        )
    return rows


def parse_librepcb_pnp(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_librepcb_pnp_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_mentor_neu_text(text: str, *, path: str = "") -> list[Placement]:
    """Mentor Graphics Neutral / $COMP placement list (mm)."""
    scale = _cad_unit_scale(text, 1.0)
    rows: list[Placement] = []
    section = False
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line[0] in {";", "#"}:
            continue
        up = line.upper()
        if up.startswith("$COMP") or up.startswith(".COMP") or up.startswith(".PART"):
            section = True
            continue
        if up.startswith("$END") or up.startswith(".END"):
            section = False
            continue
        bits = [tok for tok in line.replace(",", " ").replace("\t", " ").split() if tok]
        if up.startswith("COMP") and len(bits) >= 5:
            bits = bits[1:]
            section = True
        if not section and "NEUTRAL" not in (text or "")[:400].upper():
            continue
        if len(bits) < 4 or not re.match(r"^[A-Za-z]+", bits[0]):
            continue
        pkg = ""
        rest: list[str] = []
        try:
            x, y = float(bits[1]), float(bits[2])
            rot = 0.0
            rest = bits[3:]
            if rest:
                try:
                    rot = float(rest[0])
                    rest = rest[1:]
                except ValueError:
                    pass
        except ValueError:
            pkg = bits[1]
            try:
                x, y = float(bits[2]), float(bits[3])
            except (ValueError, IndexError):
                continue
            rot = 0.0
            rest = bits[4:]
            if rest:
                try:
                    rot = float(rest[0])
                    rest = rest[1:]
                except ValueError:
                    pass
        side = "T"
        for tok in rest:
            tu = tok.upper()
            if tu in {"TOP", "BOTTOM", "BOT", "FRONT", "BACK", "N", "S"}:
                side = "B" if tu[:1] in {"B", "S"} or "BOT" in tu or tu == "S" else "T"
            elif not pkg:
                pkg = tok
        extra = {"cad": "MENTOR", "side": side}
        if pkg:
            extra["footprint"] = pkg
        rows.append(
            Placement(bits[0], x * scale, y * scale, rot, 0, 0.0, 0.0, 0.9, "MENTOR", part=str(pkg or ""), extra=extra)
        )
    return rows


def parse_mentor_neu(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_mentor_neu_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))

def parse_easyeda_json_text(text: str, *, path: str = "") -> list[Placement]:
    """EasyEDA / LCEDA board JSON (LIB~x~y~rot + PACKAGE~footprint~refdes)."""
    import json

    blob = (text or "").lstrip("\ufeff \t\r\n")
    if not blob:
        return []
    try:
        obj = json.loads(blob)
    except json.JSONDecodeError:
        return []
    if isinstance(obj, dict) and isinstance(obj.get("dataStr"), str):
        inner = str(obj.get("dataStr") or "").strip()
        if inner[:1] in {"{", "["}:
            try:
                obj["dataStr"] = json.loads(inner)
            except json.JSONDecodeError:
                pass
    if isinstance(obj, dict) and isinstance(obj.get("result"), dict):
        nxt = obj["result"]
        if isinstance(nxt.get("dataStr"), str):
            inner = str(nxt.get("dataStr") or "").strip()
            if inner[:1] in {"{", "["}:
                try:
                    nxt["dataStr"] = json.loads(inner)
                except json.JSONDecodeError:
                    pass
        obj = nxt
    scale = 0.254
    unit_hits: list[str] = []

    def hunt_unit(o, depth: int = 0) -> None:
        if depth > 5:
            return
        if isinstance(o, dict):
            for k, v in o.items():
                if str(k).lower() in {"unit", "units"} and isinstance(v, str) and v.strip():
                    unit_hits.append(v)
                elif isinstance(v, (dict, list)):
                    hunt_unit(v, depth + 1)
        elif isinstance(o, list):
            for v in o[:40]:
                hunt_unit(v, depth + 1)

    hunt_unit(obj)
    for u in unit_hits:
        ul = str(u).strip().lower()
        if "inch" in ul or ul in {"in", "imperial"}:
            scale = 25.4
            break
        if ul in {"mm", "millimeter", "millimetre"}:
            scale = 1.0
            break

    def shape_strings(o, depth: int = 0):
        if depth > 8:
            return
        if isinstance(o, str):
            if "LIB~" in o.upper():
                yield o
            return
        if isinstance(o, list):
            for x in o:
                yield from shape_strings(x, depth + 1)
            return
        if isinstance(o, dict):
            for k in ("shape", "shapes", "dataStr", "result"):
                if k in o:
                    yield from shape_strings(o[k], depth + 1)

    rows: list[Placement] = []
    seen: set[str] = set()
    pkg_re = re.compile(r"PACKAGE~([^~]*)~([^~]*)", re.I)
    pkg2 = re.compile(r"package`([^`]+)`([^`~]*)", re.I)
    ref_re = re.compile(r"`([A-Za-z]{1,8}\d{1,5}[A-Za-z]?)`")
    for blob in shape_strings(obj):
        chunks = re.split(r"(?=LIB~)", blob, flags=re.I)
        for ch in chunks:
            if not ch.upper().startswith("LIB~"):
                continue
            bits = ch.split("~")
            if len(bits) < 3:
                continue
            try:
                x = float(bits[1] or 0)
                y = float(bits[2] or 0)
            except ValueError:
                continue
            rot = 0.0
            if len(bits) > 3:
                try:
                    rot = float(bits[3])
                except ValueError:
                    rot = 0.0
            pkg = ""
            ref = ""
            pm = pkg_re.search(ch)
            if pm:
                pkg = (pm.group(1) or "").strip()
                ref = (pm.group(2) or "").strip()
            else:
                pm2 = pkg2.search(ch)
                if pm2:
                    ref = (pm2.group(1) or "").strip()
                    pkg = (pm2.group(2) or "").strip()
            if not ref:
                rm = ref_re.search(ch)
                if rm:
                    ref = rm.group(1)
            if not ref or not re.match(r"^[A-Za-z]{1,8}\d{1,5}[A-Za-z]?$", ref):
                continue
            key = ref.upper()
            if key in seen:
                continue
            seen.add(key)
            extra = {"cad": "EASYEDA", "side": "T"}
            if pkg:
                extra["footprint"] = pkg
            rows.append(
                Placement(ref, x * scale, y * scale, rot, 0, 0.0, 0.0, 0.9, "EASYEDA", part=str(pkg or ""), extra=extra)
            )
    if rows:
        return rows

    def walk(o, depth: int = 0) -> None:
        if depth > 10:
            return
        if isinstance(o, list):
            for x in o:
                walk(x, depth + 1)
            return
        if not isinstance(o, dict):
            return
        by = {str(k).lower().replace(" ", "").replace("_", ""): v for k, v in o.items()}
        ref = str(by.get("refdes") or by.get("designator") or by.get("ref") or by.get("reference") or by.get("identifier") or by.get("name") or "")
        if re.match(r"^[A-Za-z]{1,8}\d{1,5}[A-Za-z]?$", ref):
            def num(*keys):
                for k in keys:
                    v = by.get(k)
                    if v in (None, ""):
                        continue
                    try:
                        return float(re.sub(r"[^0-9.+-]", "", str(v)) or 0)
                    except ValueError:
                        continue
                return None
            x = num("x", "posx", "centerx", "midx", "positionx")
            y = num("y", "posy", "centery", "midy", "positiony")
            if x is not None and y is not None:
                rot = num("rotation", "rot", "angle") or 0.0
                side = _pads_side(str(by.get("side") or by.get("layer") or "T"))
                pkg = str(by.get("footprint") or by.get("package") or by.get("value") or by.get("part") or "")
                key = ref.upper()
                if key not in seen:
                    seen.add(key)
                    extra = {"cad": "EASYEDA", "side": side}
                    if pkg:
                        extra["footprint"] = pkg
                    rows.append(
                        Placement(ref, x * scale, y * scale, rot, 0, 0.0, 0.0, 0.9, "EASYEDA", part=str(pkg or ""), extra=extra)
                    )
        for v in o.values():
            if isinstance(v, (dict, list)):
                walk(v, depth + 1)

    walk(obj)
    return rows


def parse_easyeda_json(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_easyeda_json_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_easyeda(path: str | Path) -> list[Placement]:
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    peek = text.lstrip("\ufeff \t\r\n")[:1]
    if path.suffix.lower() == ".json" or peek in {"{", "["}:
        return parse_easyeda_json_text(text, path=str(path))
    return parse_easyeda_pnp(path)


def parse_idx_text(text: str, *, path: str = "") -> list[Placement]:
    """IDX / IDF-XML Component+Location (not IPC-2581 CadHeader/Xform)."""
    xml = re.sub(r"<!DOCTYPE[^>]*>", "", text or "", count=1, flags=re.I)
    xml = xml.lstrip("\ufeff")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return []
    scale = _cad_unit_scale(text, 1.0)
    for el in root.iter():
        units = _attr(el, "units", "unit")
        if units:
            up = units.upper()
            if "INCH" in up or up in {"IN", "IMPERIAL"}:
                scale = 25.4
            elif "MIL" in up:
                scale = 0.0254
            elif "MM" in up or "MILLI" in up:
                scale = 1.0
            break
    rows: list[Placement] = []
    seen: set[str] = set()
    for el in root.iter():
        if _local(el.tag) != "Component":
            continue
        ref = _attr(el, "name", "refdes", "designator", "refDes", "RefDes")
        pkg = _attr(el, "package", "Package", "footprint", "decal", "Decal")
        for ch in el:
            ln = _local(ch.tag)
            if ln in {"RefDes", "Refdes", "Name", "Designator"} and (ch.text or "").strip():
                if not ref:
                    ref = (ch.text or "").strip()
            if ln in {"Package", "Footprint", "Decal"} and (ch.text or "").strip():
                if not pkg:
                    pkg = (ch.text or "").strip()
        loc = None
        for ch in el:
            if _local(ch.tag) in {"Location", "Placement"}:
                loc = ch
                break
        x = y = None
        rot = 0.0
        side = "T"
        if loc is not None:
            xa = _attr(loc, "x", "X", "locX")
            ya = _attr(loc, "y", "Y", "locY")
            if xa != "" and ya != "":
                x, y = _float(xa), _float(ya)
            else:
                xs = ys = ""
                for ch in loc:
                    ln = _local(ch.tag).lower()
                    if ln in {"x", "locx"}:
                        xs = (ch.text or "").strip()
                    if ln in {"y", "locy"}:
                        ys = (ch.text or "").strip()
                    if ln in {"rotation", "rot", "angle"}:
                        rot = _float(ch.text)
                    if ln in {"side", "layer"}:
                        side = _pads_side(ch.text or "T")
                if xs != "" and ys != "":
                    x, y = _float(xs), _float(ys)
            ra = _attr(loc, "rotation", "rot", "angle", "theta")
            if ra != "":
                rot = _float(ra)
            sa = _attr(loc, "side", "layer")
            if sa:
                side = _pads_side(sa)
        else:
            xa = _attr(el, "x", "X")
            ya = _attr(el, "y", "Y")
            if xa != "" and ya != "":
                x, y = _float(xa), _float(ya)
                rot = _float(_attr(el, "rotation", "rot", "angle"))
                side = _pads_side(_attr(el, "side", "layer") or "T")
        if x is None or y is None or not ref or not re.match(r"^[A-Za-z]+", ref):
            continue
        key = ref.upper()
        if key in seen:
            continue
        seen.add(key)
        extra = {"cad": "IDX", "side": side}
        if pkg:
            extra["footprint"] = pkg
        rows.append(
            Placement(ref, x * scale, y * scale, float(rot or 0), 0, 0.0, 0.0, 0.9, "IDX", part=str(pkg or ""), extra=extra)
        )
    return rows


def parse_idx(path: str | Path) -> list[Placement]:
    path = Path(path)
    return parse_idx_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))

def parse_idf_outline_text(text: str, *, path: str = "idf") -> "GerberLayer":
    """IDF 2.0/3.0 .BOARD_OUTLINE / .ROUTE_OUTLINE as millimetre draws."""
    from .gerber import Draw, GerberLayer

    scale = 1.0
    section = ""
    thickness = None
    loops: dict[int, list[tuple[float, float]]] = {}
    draws: list = []
    layer_name = Path(path).stem or "idf"

    def flush():
        for pts in loops.values():
            if len(pts) < 2:
                continue
            seq = list(pts)
            if math.hypot(seq[0][0] - seq[-1][0], seq[0][1] - seq[-1][1]) > 1e-6:
                seq.append(seq[0])
            for i in range(len(seq) - 1):
                x0, y0 = seq[i]
                x1, y1 = seq[i + 1]
                if abs(x1 - x0) < 1e-12 and abs(y1 - y0) < 1e-12:
                    continue
                draws.append(Draw(layer_name, x0, y0, x1, y1, 0.15, "D"))

    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        up = line.upper()
        if up.startswith(".HEADER"):
            section = "header"
            continue
        if up.startswith(".BOARD_OUTLINE") or up.startswith(".ROUTE_OUTLINE") or up.startswith(".OTHER_OUTLINE"):
            flush()
            loops = {}
            thickness = None
            section = "outline"
            bits = line.split()
            if len(bits) > 1:
                tok = bits[1].upper()
                if tok in {"THOU", "MIL"}:
                    scale = 0.0254
                elif tok in {"INCH", "IN"}:
                    scale = 25.4
                elif tok in {"MM", "MILLIMETER", "MILLIMETRE"}:
                    scale = 1.0
            continue
        if up.startswith(".END"):
            if section == "outline":
                flush()
                loops = {}
            section = ""
            continue
        if section == "header":
            token = line.split()[0].upper() if line.split() else ""
            if token in {"MM", "MILLIMETER", "MILLIMETRE"}:
                scale = 1.0
            elif token in {"THOU", "MIL"}:
                scale = 0.0254
            elif token in {"INCH", "IN"}:
                scale = 25.4
            continue
        if section != "outline":
            continue
        bits = [tok for tok in line.replace(",", " ").split() if tok]
        if not bits:
            continue
        if thickness is None:
            try:
                thickness = float(bits[0]) * scale
            except ValueError:
                thickness = 0.0
            continue
        try:
            x = float(bits[0]) * scale
            y = float(bits[1]) * scale
        except (ValueError, IndexError):
            continue
        loop = 0
        if len(bits) >= 4:
            try:
                loop = int(float(bits[3]))
            except ValueError:
                loop = 0
        elif len(bits) == 3:
            try:
                loop = int(float(bits[2]))
            except ValueError:
                loop = 0
        loops.setdefault(loop, []).append((x, y))
    flush()
    return GerberLayer(
        path=str(path),
        unit="MM",
        decimals=3,
        apertures={},
        flashes=[],
        regions=[],
        draws=draws,
        layers=[layer_name],
        source_names=[layer_name, "idf"],
    )


def parse_idf_outline(path: str | Path):
    path = Path(path)
    return parse_idf_outline_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))

def _easyeda_json_obj(text: str):
    import json

    blob = (text or "").lstrip("\ufeff \t\r\n")
    if not blob:
        return None
    try:
        obj = json.loads(blob)
    except json.JSONDecodeError:
        return None
    if isinstance(obj, dict) and isinstance(obj.get("dataStr"), str):
        inner = str(obj.get("dataStr") or "").strip()
        if inner[:1] in {"{", "["}:
            try:
                obj["dataStr"] = json.loads(inner)
            except json.JSONDecodeError:
                pass
    if isinstance(obj, dict) and isinstance(obj.get("result"), dict):
        nxt = obj["result"]
        if isinstance(nxt.get("dataStr"), str):
            inner = str(nxt.get("dataStr") or "").strip()
            if inner[:1] in {"{", "["}:
                try:
                    nxt["dataStr"] = json.loads(inner)
                except json.JSONDecodeError:
                    pass
        obj = nxt
    return obj


def _easyeda_unit_scale(obj) -> float:
    unit_hits: list[str] = []

    def hunt(o, depth: int = 0) -> None:
        if depth > 5:
            return
        if isinstance(o, dict):
            for k, v in o.items():
                if str(k).lower() in {"unit", "units"} and isinstance(v, str) and v.strip():
                    unit_hits.append(v)
                elif isinstance(v, (dict, list)):
                    hunt(v, depth + 1)
        elif isinstance(o, list):
            for v in o[:40]:
                hunt(v, depth + 1)

    hunt(obj)
    for u in unit_hits:
        ul = str(u).strip().lower()
        if "inch" in ul or ul in {"in", "imperial"}:
            return 25.4
        if ul in {"mm", "millimeter", "millimetre"}:
            return 1.0
    return 0.254


def _easyeda_shape_blobs(obj, depth: int = 0):
    if depth > 8:
        return
    if isinstance(obj, str):
        yield obj
        return
    if isinstance(obj, list):
        for x in obj:
            yield from _easyeda_shape_blobs(x, depth + 1)
        return
    if isinstance(obj, dict):
        for k in ("shape", "shapes", "dataStr", "result"):
            if k in obj:
                yield from _easyeda_shape_blobs(obj[k], depth + 1)


def parse_easyeda_pads_text(text: str, *, path: str = "easyeda") -> "GerberLayer":
    """EasyEDA / LCEDA PAD~ / TRACK~ / HOLE~ as flashes and draws (same grab path as ODB)."""
    from .gerber import Aperture, Draw, Flash, GerberLayer

    obj = _easyeda_json_obj(text)
    scale = _easyeda_unit_scale(obj) if obj is not None else 0.254
    flashes: list[Flash] = []
    draws: list[Draw] = []
    apertures: dict[int, Aperture] = {}
    next_d = 10
    d_of: dict[tuple, int] = {}
    layer_name = Path(path).stem or "easyeda"

    def dcode(kind: str, w: float, h: float) -> int:
        nonlocal next_d
        key = (kind, round(w, 4), round(h, 4))
        if key not in d_of:
            apertures[next_d] = Aperture(next_d, kind, w, h)
            d_of[key] = next_d
            next_d += 1
        return d_of[key]

    def nums_after(bits):
        out = []
        started = False
        for b in bits[1:]:
            try:
                out.append(float(b))
                started = True
            except ValueError:
                if started:
                    break
                continue
        return out

    blobs = list(_easyeda_shape_blobs(obj)) if obj is not None else []
    if not blobs and text:
        blobs = [text]
    for blob in blobs:
        parts = re.split(r"`", blob)
        if len(parts) == 1:
            parts = re.split(r"(?=(?:PAD|TRACK|HOLE)~)", blob, flags=re.I)
        for part in parts:
            u = str(part or "").strip()
            if not u:
                continue
            up = u.upper()
            bits = u.split("~")
            if up.startswith("PAD~"):
                rest = nums_after(bits)
                if rest and rest[0] in (0.0, 1.0, 2.0, 3.0) and len(rest) >= 4:
                    rest = rest[1:]
                if len(rest) < 2:
                    continue
                x, y = rest[0] * scale, rest[1] * scale
                if len(rest) >= 4:
                    w, h = abs(rest[2] * scale), abs(rest[3] * scale)
                elif len(rest) >= 3:
                    w = h = abs(rest[2] * scale)
                else:
                    w = h = 0.5
                if w <= 0:
                    w = 0.5
                if h <= 0:
                    h = w
                kind = "C" if abs(w - h) < 1e-6 else "R"
                d = dcode(kind, w, h)
                flashes.append(Flash(layer_name, x, y, w, h, kind, d, (), "", "", "", ""))
            elif up.startswith("HOLE~"):
                rest = nums_after(bits)
                if len(rest) < 2:
                    continue
                x, y = rest[0] * scale, rest[1] * scale
                dia = abs(rest[2] * scale) if len(rest) >= 3 else 0.3
                if dia <= 0:
                    dia = 0.3
                d = dcode("C", dia, dia)
                flashes.append(Flash(layer_name, x, y, dia, dia, "C", d, (), "FileFunction,Drill", "", "", ""))
            elif up.startswith("TRACK~"):
                width = 0.15
                if len(bits) > 1:
                    try:
                        width = max(0.05, abs(float(bits[1])) * scale)
                    except ValueError:
                        width = 0.15
                pts_field = ""
                for b in bits[4:]:
                    if re.search(r"[0-9].*[ \t].*[0-9]", b or ""):
                        pts_field = b
                        break
                if not pts_field and len(bits) > 4:
                    pts_field = bits[4]
                nums = [float(x) for x in re.findall(r"[+-]?\d*\.?\d+", pts_field or "")]
                pts = [(nums[i] * scale, nums[i + 1] * scale) for i in range(0, len(nums) - 1, 2)]
                for i in range(len(pts) - 1):
                    x0, y0 = pts[i]
                    x1, y1 = pts[i + 1]
                    if abs(x1 - x0) < 1e-12 and abs(y1 - y0) < 1e-12:
                        continue
                    draws.append(Draw(layer_name, x0, y0, x1, y1, width, "D"))
    return GerberLayer(
        path=str(path),
        unit="MM",
        decimals=4,
        apertures=apertures,
        flashes=flashes,
        regions=[],
        draws=draws,
        layers=[layer_name],
        source_names=[layer_name, "easyeda"],
    )


def parse_easyeda_pads(path: str | Path):
    path = Path(path)
    return parse_easyeda_pads_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))


def parse_kicad_pads_text(text: str, *, path: str = "kicad") -> "GerberLayer":
    """KiCad .kicad_pcb pad records as millimetre flashes (grab path)."""
    from .gerber import Aperture, Flash, GerberLayer

    flashes: list[Flash] = []
    apertures: dict[int, Aperture] = {}
    next_d = 10
    d_of: dict[tuple, int] = {}
    layer_name = Path(path).stem or "kicad"

    def dcode(kind: str, w: float, h: float) -> int:
        nonlocal next_d
        key = (kind, round(w, 4), round(h, 4))
        if key not in d_of:
            apertures[next_d] = Aperture(next_d, kind, w, h)
            d_of[key] = next_d
            next_d += 1
        return d_of[key]

    for block in _paren_blocks(text or "", ("footprint", "module")):
        atm = re.search(
            r"\(at\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)(?:\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?))?",
            block,
        )
        if not atm:
            continue
        fx, fy = float(atm.group(1)), float(atm.group(2))
        frot = float(atm.group(3) or 0)
        rad = math.radians(frot)
        c, s = math.cos(rad), math.sin(rad)
        for m in re.finditer(r"\(pad\s+", block, re.I):
            chunk = block[m.start() : m.start() + 700]
            at = re.search(
                r"\(at\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)(?:\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?))?",
                chunk,
            )
            sz = re.search(
                r"\(size\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)(?:\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?))?",
                chunk,
            )
            if not at or not sz:
                continue
            ly = re.search(r"\(layers?\s+([^)]*)\)", chunk, re.I)
            ly_s = (ly.group(1) if ly else "").lower()
            if ly_s and "cu" not in ly_s and "paste" not in ly_s and "*" not in ly_s:
                continue
            dx, dy = float(at.group(1)), float(at.group(2))
            w = abs(float(sz.group(1)))
            h = abs(float(sz.group(2) or sz.group(1)))
            if w <= 0:
                w = 0.3
            if h <= 0:
                h = w
            sh = ""
            shm = re.search(r"\(pad\s+\"?[^\"]*\"?\s+\S+\s+(\w+)", chunk, re.I)
            if shm:
                sh = shm.group(1).lower()
            kind = "C" if sh in {"circle", "round"} or (sh in {"oval"} and abs(w - h) < 1e-6) else ("O" if sh == "oval" else "R")
            if kind == "C":
                h = w
            bx = fx + dx * c - dy * s
            by = fy + dx * s + dy * c
            d = dcode(kind, w, h)
            pin = ""
            pm = re.search(r'\(pad\s+"?([^")\s]+)"?', chunk)
            if pm:
                pin = pm.group(1)
            flashes.append(Flash(layer_name, bx, by, w, h, kind, d, (), "", "", "", pin))
    return GerberLayer(
        path=str(path),
        unit="MM",
        decimals=4,
        apertures=apertures,
        flashes=flashes,
        regions=[],
        draws=[],
        layers=[layer_name],
        source_names=[layer_name, "kicad"],
    )


def parse_kicad_pads(path: str | Path):
    path = Path(path)
    return parse_kicad_pads_text(path.read_text(encoding="utf-8", errors="replace"), path=str(path))
