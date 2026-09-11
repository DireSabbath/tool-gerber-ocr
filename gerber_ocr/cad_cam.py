"""IPC-2581 and ODB++ component / net import.

GerView has no IPC-2581 / ODB++ pipeline in the install zip. This follows the
published IPC-2581 CadData Component/Xform + LogicalNet subset and Valor ODB++
CMP / $NETS records used by industrial CAM and SMT CAD.
"""

from __future__ import annotations

import re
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
    rows: list[Placement] = []
    for el in root.iter():
        name = _local(el.tag)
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
        if layer:
            extra["side"] = (
                "B"
                if str(layer).upper()[:1] in {"B", "D"} or "BOTTOM" in layer.upper()
                else "T"
            )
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


def parse_odb_components_text(text: str) -> list[Placement]:
    rows: list[Placement] = []
    pkg = ""
    last = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.upper().startswith("PRP") and "PACKAGE" in line.upper():
            m = re.search(r"['\"]([^'\"]+)['\"]", line)
            pkg = (m.group(1) if m else line.split()[-1]).strip()
            if last is not None and pkg and not last.part:
                last.part = pkg
            continue
        m = CMP_RE.match(line)
        if m:
            ref = m.group(4)
            part = ""
            if ";" in line:
                part = line.split(";", 1)[1].strip()
            p = Placement(
                ref,
                float(m.group(1)),
                float(m.group(2)),
                float(m.group(3)),
                0,
                0.0,
                0.0,
                0.9,
                "ODB++",
                part=part or pkg,
                extra={"cad": "ODB++"},
            )
            rows.append(p)
            last = p
            continue
        m = COMP_RE.match(line)
        if m:
            p = Placement(
                m.group(1),
                float(m.group(2)),
                float(m.group(3)),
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
    return rows


def parse_odb_job(path: str | Path) -> list[Placement]:
    """Read an ODB++ job folder or a single components file."""
    path = Path(path)
    if path.is_file():
        return parse_odb_components_text(path.read_text(encoding="latin-1", errors="replace"))
    rows: list[Placement] = []
    names = ("components", "comp_+_top", "comp_+_bot", "comp_-_top", "comp_-_bot")
    for child in path.rglob("*"):
        if not child.is_file():
            continue
        low = child.name.lower()
        if low in names or low.startswith("comp_+") or low.startswith("comp_-"):
            rows.extend(parse_odb_components_text(child.read_text(encoding="latin-1", errors="replace")))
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
