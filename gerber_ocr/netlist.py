"""IPC-D-356 / 356A netlist (industrial CAM / flying probe).

GerView has no netlist pipeline in the install zip. This follows IPC-D-356A
record 317/327 coordinates plus a decimal millimetre dialect used by CAM tools.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

XY_RE = re.compile(r"X\s*([+-]?\d+(?:\.\d+)?)\s*Y\s*([+-]?\d+(?:\.\d+)?)", re.I)
REC_RE = re.compile(r"^(3\d{2})")
REF_RE = re.compile(r"\b([A-Z]{1,8}\d{1,5}[A-Z]?)\b", re.I)
PIN_RE = re.compile(r"(?:PIN|PA|P)(\d{1,4})\b", re.I)
SKIP_REF = frozenset({"VIA", "PAD", "THRU", "NET", "TH", "SMD", "SM"})


def parse_ipc356_text(text: str) -> list[dict]:
    inch = True
    scale = 0.0001 * 25.4
    rows: list[dict] = []
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line or line[:1] in "Cc#":
            continue
        up = line.upper()
        if line[:1] in "Pp" and "UNIT" in up:
            if any(k in up for k in ("MM", "METRIC", "SI")):
                inch = False
                scale = 1.0
            elif "INCH" in up or "CUST 0" in up:
                inch = True
                scale = 0.0001 * 25.4
            continue
        if not REC_RE.match(line):
            continue
        xy = XY_RE.search(line)
        if not xy:
            continue
        xs, ys = xy.group(1), xy.group(2)
        x, y = float(xs), float(ys)
        if "." not in xs and "." not in ys:
            x, y = x * scale, y * scale
        elif inch and scale != 1.0 and "." in xs:
            x, y = x * 25.4, y * 25.4
        rest = line[3:]
        tokens = rest.split()
        net = tokens[0] if tokens else ""
        refs = [t for t in REF_RE.findall(rest) if t.upper() not in SKIP_REF]
        refdes = refs[0] if refs else ""
        if net.upper() in SKIP_REF and len(tokens) > 1:
            net = tokens[1]
        pin = ""
        pm = PIN_RE.search(rest)
        if pm:
            pin = pm.group(1)
        rows.append(
            {
                "kind": line[:3],
                "net": str(net or "").strip(),
                "refdes": str(refdes or "").strip(),
                "pin": pin,
                "x": x,
                "y": y,
            }
        )
    return rows


def parse_ipc356(path: str | Path) -> list[dict]:
    return parse_ipc356_text(Path(path).read_text(encoding="latin-1", errors="replace"))


def apply_ipc356(placements, records, *, tol: float = 0.8) -> dict:
    used: set[int] = set()
    n = 0
    by_ref: dict[str, list[int]] = {}
    for i, rec in enumerate(records or []):
        rd = str(rec.get("refdes") or "").upper()
        if rd:
            by_ref.setdefault(rd, []).append(i)
    for p in placements or []:
        rd = str(getattr(p, "refdes", "") or "").upper()
        hit = None
        if rd and rd in by_ref:
            best = None
            for i in by_ref[rd]:
                if i in used:
                    continue
                rec = records[i]
                d = math.hypot(float(p.x) - float(rec["x"]), float(p.y) - float(rec["y"]))
                if best is None or d < best[0]:
                    best = (d, i)
            if best is not None:
                hit = records[best[1]]
                used.add(best[1])
        if hit is None:
            best = None
            for i, rec in enumerate(records or []):
                if i in used:
                    continue
                d = math.hypot(float(p.x) - float(rec["x"]), float(p.y) - float(rec["y"]))
                if d > tol:
                    continue
                if best is None or d < best[0]:
                    best = (d, i)
            if best is not None:
                hit = records[best[1]]
                used.add(best[1])
        if hit is None:
            continue
        extra = dict(getattr(p, "extra", None) or {})
        extra["net"] = hit.get("net") or ""
        if hit.get("pin"):
            extra["pin"] = str(hit["pin"])
        p.extra = extra
        n += 1
    return {"matched": n, "records": len(records or []), "out": n}


def write_ipc356(placements, path: str | Path) -> Path:
    from .gerview import extra_get, for_run

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["C  Gerber IPC-D-356", "P  UNITS MM"]
    for p in for_run(placements):
        net = extra_get(p, "net") or "N/C"
        ref = str(getattr(p, "refdes", "") or "") or "P"
        pin = extra_get(p, "pin") or "1"
        lines.append(
            "317{0} {1} PA{2}X {3:.4f}Y {4:.4f}".format(
                net.replace(" ", ""),
                ref,
                pin,
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="ascii", errors="replace")
    return path
