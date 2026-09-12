"""ODB++ features / matrix (Valor CAM).

GerView has no ODB++ copper pipeline in the install zip. This follows the
published features `P`/`L`/`$symbol` subset and matrix LAYER blocks so an ODB
job can feed the same pad-grab path as RS-274X.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import math

from .gerber import Aperture, Draw, Flash, GerberLayer, Region

P_HEAD = re.compile(r"^P\s+", re.I)
L_HEAD = re.compile(r"^L\s+", re.I)
SYM_RE = re.compile(r"^\$(\d+)\s+(.+)$")
LAYER_KEY_RE = re.compile(r"^(\w+)\s*=\s*(.*)$")


def looks_like_odb_features(text: str) -> bool:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return False
    gerberish = sum(1 for ln in lines[:40] if ln.startswith("%") or ln.endswith("*"))
    if gerberish >= 3:
        return False
    p_n = sum(
        1
        for ln in lines[:80]
        if P_HEAD.match(ln)
        or ln[:2].upper() in {"A ", "S ", "T ", "B "}
        or ln.upper().startswith("PAD ")
        or ln.upper().startswith("BARCODE ")
        or ln.upper().startswith("FID ")
        or ln[:2].upper() == "C "
    )
    dollar = sum(1 for ln in lines[:80] if ln.startswith("$") and len(ln) > 1)
    return (p_n >= 1 and dollar >= 1) or (p_n >= 3)


def _function_from_name(name: str) -> str:
    n = str(name or "").lower()
    if "paste" in n:
        return "FileFunction,Paste"
    if "silk" in n or "legend" in n:
        return "FileFunction,Legend"
    if "mask" in n or "resist" in n:
        return "FileFunction,Soldermask"
    if "comp" in n:
        return "FileFunction,Component"
    if "drill" in n or "npth" in n or "pth" in n:
        return "FileFunction,Drill"
    if "profile" in n or "outline" in n or "route" in n:
        return "FileFunction,Profile"
    if "copper" in n or "signal" in n or n in {"top", "bot", "bottom"}:
        return "FileFunction,Copper"
    return ""


def parse_odb_symbol_spec(spec: str) -> tuple[str, float, float]:
    raw = str(spec or "").strip()
    glued = re.match(r"^([A-Za-z]+)([0-9.]+(?:\s*[xX]\s*[0-9.]+)?)$", raw)
    if glued:
        kind_raw, rest = glued.group(1).lower(), glued.group(2)
        nums = [float(x) for x in re.findall(r"[0-9.]+", rest)]
    else:
        parts = raw.replace(",", " ").replace("x", " ").replace("X", " ").split()
        kind_raw = (parts[0] if parts else "r").lower()
        nums = []
        for p in parts:
            try:
                nums.append(float(p))
            except ValueError:
                nums.extend(float(x) for x in re.findall(r"[0-9.]+", p))
    w = nums[0] if nums else 0.5
    h = nums[1] if len(nums) > 1 else w
    if w < 1e-9:
        w = 0.5
    if h < 1e-9:
        h = w
    if kind_raw.startswith(("rect", "sq", "s")) and not kind_raw.startswith("si"):
        return "R", w, h
    if kind_raw.startswith(("ov", "ob")):
        return "O", w, h
    return "C", w, w


def parse_odb_symbols(text: str) -> dict[str, tuple[str, float, float]]:
    out: dict[str, tuple[str, float, float]] = {}
    for raw in (text or "").splitlines():
        m = SYM_RE.match(raw.strip())
        if not m:
            continue
        out[m.group(1)] = parse_odb_symbol_spec(m.group(2))
    return out


def _parse_p(parts: list[str]) -> tuple[float, float, float, str, str] | None:
    if len(parts) < 3:
        return None
    try:
        x, y = float(parts[1]), float(parts[2])
    except ValueError:
        return None
    rest = parts[3:]
    rot = 0.0
    sym = "0"
    pol = "P"
    nums: list[float] = []
    words: list[str] = []
    for t in rest:
        tu = t.upper()
        if tu in {"P", "N"}:
            pol = tu
            continue
        try:
            nums.append(float(t))
        except ValueError:
            words.append(t)
    if nums:
        rot = nums[0]
        if len(nums) > 1 and nums[1] == int(nums[1]):
            sym = str(int(nums[1]))
        elif len(nums) > 1:
            sym = str(int(nums[1])) if nums[1] >= 0 else "0"
    if words:
        sym = words[0].lstrip("$")
    return x, y, rot, sym, pol


def _parse_l(parts: list[str]) -> tuple[float, float, float, float, str] | None:
    if len(parts) < 5:
        return None
    try:
        x0, y0, x1, y1 = float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4])
    except ValueError:
        return None
    pol = "P"
    for t in parts[5:]:
        if t.upper() in {"P", "N"}:
            pol = t.upper()
            break
    return x0, y0, x1, y1, pol



def parse_odb_tools_text(text: str) -> dict[str, tuple[str, float, float]]:
    """Valor ODB++ layer `tools` (NUM/FINISH_SIZE or Tnn diameter). File units."""
    out: dict[str, tuple[str, float, float]] = {}
    cur_num = ""
    cur_dia = 0.0
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = SYM_RE.match(line)
        if m:
            out[m.group(1)] = parse_odb_symbol_spec(m.group(2))
            continue
        tm = re.match(r"^T(\d+)\s*[C=]?\s*([0-9.]+)\s*$", line, re.I)
        if tm:
            d = float(tm.group(2))
            out[str(int(tm.group(1)))] = ("C", d, d)
            continue
        m = re.match(r"^(\w+)\s*=\s*(.*)$", line)
        if not m:
            if line.startswith("}"):
                if cur_num and cur_dia > 0:
                    out[cur_num] = ("C", cur_dia, cur_dia)
                cur_num, cur_dia = "", 0.0
            continue
        key, val = m.group(1).upper(), m.group(2).strip()
        if key == "NUM":
            if cur_num and cur_dia > 0:
                out[cur_num] = ("C", cur_dia, cur_dia)
            cur_num = str(int(float(val))) if val else ""
            cur_dia = 0.0
        elif key in {"FINISH_SIZE", "FINISH", "DRILL_SIZE", "SIZE", "DIA", "DIAMETER"}:
            try:
                cur_dia = float(val)
            except ValueError:
                cur_dia = 0.0
            if cur_num and cur_dia > 0:
                out[cur_num] = ("C", cur_dia, cur_dia)
    if cur_num and cur_dia > 0:
        out[cur_num] = ("C", cur_dia, cur_dia)
    return out

def gerber_from_odb_features_text(text: str, *, path: str = "features", extra_symbols=None) -> GerberLayer:
    symbols = parse_odb_symbols(text)
    for k, v in (extra_symbols or {}).items():
        symbols.setdefault(str(k), v)
    flashes: list[Flash] = []
    draws: list[Draw] = []
    regions: list[Region] = []
    apertures: dict[int, Aperture] = {}
    next_d = 10
    sym_d: dict[str, int] = {}
    layer = Path(path).parent.name or "odb"

    def dcode_for(sym: str) -> tuple[int, str, float, float]:
        nonlocal next_d
        key = str(sym or "0")
        if key in symbols:
            kind, w, h = symbols[key]
        else:
            kind, w, h = parse_odb_symbol_spec(key)
        if key not in sym_d:
            apertures[next_d] = Aperture(next_d, kind, w * scale, h * scale)
            sym_d[key] = next_d
            next_d += 1
        d = sym_d[key]
        ap = apertures[d]
        return d, ap.kind, ap.width_mm, ap.height_mm

    def arc_draws(xs, ys, xe, ye, xc, yc, cw, width, pol):
        fx0, fy0 = xs * scale, ys * scale
        fx1, fy1 = xe * scale, ye * scale
        fcx, fcy = xc * scale, yc * scale
        a0 = math.atan2(fy0 - fcy, fx0 - fcx)
        a1 = math.atan2(fy1 - fcy, fx1 - fcx)
        if cw:
            if a1 >= a0:
                a1 -= 2 * math.pi
        else:
            if a1 <= a0:
                a1 += 2 * math.pi
        rad = math.hypot(fx0 - fcx, fy0 - fcy) or 0.15
        steps = 16
        prev = (fcx + rad * math.cos(a0), fcy + rad * math.sin(a0))
        for i in range(1, steps + 1):
            t = a0 + (a1 - a0) * i / steps
            cur = (fcx + rad * math.cos(t), fcy + rad * math.sin(t))
            draws.append(Draw(layer, prev[0], prev[1], cur[0], cur[1], width, "D" if pol != "N" else "C"))
            prev = cur

    scale = 25.4 if re.search(r"(?im)^\s*UNITS?\s*[:=]\s*INCH", text or "") else 1.0
    surf_pts: list[tuple[float, float]] | None = None
    surf_pol = "D"
    for raw in (text or "").splitlines():
        line = raw.split(";", 1)[0].strip()
        if not line or line.startswith("#") or line.startswith("$"):
            continue
        parts = line.split()
        if not parts:
            continue
        head = parts[0].upper()
        if P_HEAD.match(line) or head == "PAD":
            parsed = _parse_p(["P"] + parts[1:] if head == "PAD" else parts)
            if not parsed:
                continue
            x, y, _rot, sym, pol = parsed
            if pol == "N":
                continue
            d, kind, w, h = dcode_for(sym)
            flashes.append(Flash(layer, x * scale, y * scale, w, h, kind, d))
            continue
        if L_HEAD.match(line):
            parsed = _parse_l(parts)
            if not parsed:
                continue
            x0, y0, x1, y1, pol = parsed
            draws.append(Draw(layer, x0 * scale, y0 * scale, x1 * scale, y1 * scale, 0.15 * scale, "D" if pol != "N" else "C"))
            continue
        if head == "A" and len(parts) >= 8:
            try:
                xs, ys, xe, ye, xc, yc = (float(parts[i]) for i in range(1, 7))
            except ValueError:
                continue
            cw_tok = parts[7].upper()
            cw = cw_tok in {"Y", "1", "CW", "YES"}
            pol = "P"
            for t in parts[8:]:
                if t.upper() in {"P", "N"}:
                    pol = t.upper()
                    break
            if pol == "N":
                continue
            arc_draws(xs, ys, xe, ye, xc, yc, cw, 0.15 * scale, pol)
            continue
        if head in {"B", "BARCODE"} and len(parts) >= 3:
            try:
                x, y = float(parts[1]), float(parts[2])
            except ValueError:
                continue
            pol = "P"
            for t in parts[3:]:
                if t.upper() in {"P", "N"}:
                    pol = t.upper()
                    break
            if pol == "N":
                continue
            d, kind, w, h = dcode_for("r0.4")
            flashes.append(Flash(layer, x * scale, y * scale, w, h, kind, d, function="Barcode"))
            continue
        if head in {"FID", "FIDUCIAL"} and len(parts) >= 3:
            try:
                x, y = float(parts[1]), float(parts[2])
            except ValueError:
                continue
            pol = "P"
            for t in parts[3:]:
                if t.upper() in {"P", "N"}:
                    pol = t.upper()
                    break
            if pol == "N":
                continue
            d, kind, w, h = dcode_for("r1.0")
            flashes.append(Flash(layer, x * scale, y * scale, w, h, kind, d, function="Fiducial"))
            continue
        if head == "C" and len(parts) >= 3:
            parsed = _parse_p(["P"] + parts[1:])
            if not parsed:
                continue
            x, y, _rot, sym, pol = parsed
            if pol == "N":
                continue
            d, kind, w, h = dcode_for(sym)
            flashes.append(Flash(layer, x * scale, y * scale, w, h, kind, d))
            continue
        if head == "T" and len(parts) >= 3:
            try:
                x, y = float(parts[1]), float(parts[2])
            except ValueError:
                continue
            pol = "P"
            for t in parts[3:]:
                if t.upper() in {"P", "N"}:
                    pol = t.upper()
                    break
            if pol == "N":
                continue
            d, kind, w, h = dcode_for("r0.2")
            flashes.append(Flash(layer, x * scale, y * scale, w, h, kind, d, function="Text"))
            continue
        if head == "S":
            if surf_pts and len(surf_pts) >= 3:
                regions.append(Region(layer, surf_pol, list(surf_pts)))
            surf_pol = "C" if any(t.upper() == "N" for t in parts[1:]) else "D"
            surf_pts = []
            continue
        if head == "OB" and len(parts) >= 3:
            try:
                surf_pts = [(float(parts[1]) * scale, float(parts[2]) * scale)]
            except ValueError:
                surf_pts = []
            continue
        if head == "OS" and surf_pts is not None and len(parts) >= 3:
            try:
                surf_pts.append((float(parts[1]) * scale, float(parts[2]) * scale))
            except ValueError:
                pass
            continue
        if head == "OE":
            if surf_pts and len(surf_pts) >= 3:
                regions.append(Region(layer, surf_pol, list(surf_pts)))
            surf_pts = []
            continue
        if head == "SE":
            if surf_pts and len(surf_pts) >= 3:
                regions.append(Region(layer, surf_pol, list(surf_pts)))
            surf_pts = None
            continue
    if surf_pts and len(surf_pts) >= 3:
        regions.append(Region(layer, surf_pol, list(surf_pts)))
    ff = _function_from_name(layer) or _function_from_name(Path(path).name)
    return GerberLayer(
        path=path,
        unit="mm",
        decimals=4,
        apertures=apertures,
        flashes=flashes,
        regions=regions,
        draws=draws,
        layers=[layer],
        source_names=[Path(path).name],
        file_function=ff,
    )

def gerber_from_odb_features(path: str | Path) -> GerberLayer:
    path = Path(path)
    extra = {}
    tools = path.parent / "tools"
    if tools.is_file():
        extra = parse_odb_tools_text(tools.read_text(encoding="latin-1", errors="replace"))
    return gerber_from_odb_features_text(
        path.read_text(encoding="latin-1", errors="replace"),
        path=str(path),
        extra_symbols=extra,
    )


def parse_odb_matrix_text(text: str) -> list[dict]:
    rows: list[dict] = []
    cur: dict[str, str] | None = None
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        up = line.upper()
        if up.startswith("LAYER") and "{" in line:
            cur = {}
            continue
        if cur is not None and line.startswith("}"):
            if cur.get("name"):
                rows.append(cur)
            cur = None
            continue
        if cur is None:
            continue
        m = LAYER_KEY_RE.match(line.replace(" ", ""))
        if not m:
            m = re.match(r"^(\w+)\s*=\s*(.*)$", line)
        if not m:
            continue
        key, val = m.group(1).lower(), m.group(2).strip().strip(";")
        if key == "name":
            cur["name"] = val
        elif key == "type":
            cur["type"] = val
            low = val.lower()
            cur["function"] = _function_from_name(val) or _function_from_name(low)
            role = ""
            for token, r in (
                ("paste", "paste"),
                ("silk", "silk"),
                ("legend", "silk"),
                ("mask", "mask"),
                ("resist", "mask"),
                ("signal", "copper"),
                ("copper", "copper"),
                ("board", "outline"),
                ("rout", "outline"),
                ("drill", "copper"),
            ):
                if token in low:
                    role = r
                    break
            cur["role"] = role
        elif key == "side":
            cur["side"] = "B" if val.upper()[:1] in {"B", "D"} or "BOT" in val.upper() else "T"
        elif key == "polarity":
            cur["polarity"] = val
        elif key == "context":
            cur["context"] = val
    return rows


def parse_odb_matrix(path: str | Path) -> list[dict]:
    path = Path(path)
    if path.is_file():
        return parse_odb_matrix_text(path.read_text(encoding="latin-1", errors="replace"))
    for child in path.rglob("matrix"):
        if child.is_file():
            return parse_odb_matrix_text(child.read_text(encoding="latin-1", errors="replace"))
    return []


def odb_feature_files(job: str | Path) -> list[Path]:
    path = Path(job)
    if path.is_file():
        return [path]
    out: list[Path] = []
    for child in path.rglob("*"):
        if not child.is_file():
            continue
        if child.name.lower() in {"features", "features2"}:
            parent = child.parent.name.lower()
            if parent.startswith("comp_") or parent.startswith("comp-"):
                continue
            out.append(child)
    return sorted(out)


def looks_like_odb_job(path: str | Path) -> bool:
    folder = Path(path)
    if folder.is_file():
        return folder.name.lower() in {"features", "features2", "matrix"}
    if (folder / "matrix").exists() or (folder / "steps").is_dir() or (folder / "layers").is_dir():
        return True
    try:
        with os.scandir(folder) as it:
            for ent in it:
                n = ent.name.lower()
                try:
                    is_file = ent.is_file(follow_symlinks=False)
                    is_dir = ent.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                if is_file and n in {"features", "features2", "matrix"}:
                    return True
                if is_dir and (Path(ent.path) / "layers").is_dir():
                    return True
    except OSError:
        return False
    return False


def gerbers_from_odb_job(path: str | Path) -> dict[str, GerberLayer]:
    out: dict[str, GerberLayer] = {}
    matrix = parse_odb_matrix(path)
    by = {str(r.get("name") or "").lower(): r for r in matrix}
    for feat in odb_feature_files(path):
        g = gerber_from_odb_features(feat)
        spec = by.get(feat.parent.name.lower())
        if spec and spec.get("function") and not g.file_function:
            g.file_function = spec["function"]
        out[str(feat)] = g
    return out


_PROFILE_PARENTS = (
    "profile",
    "outline",
    "board_outline",
    "board-outline",
    "rout",
    "route",
    "dimension",
)


def _odb_job_roots(path: Path) -> list[Path]:
    roots: list[Path] = []
    if path.is_file():
        cur = path.parent
        roots.append(cur)
        for _ in range(10):
            if (cur / "matrix").exists() or (cur / "steps").is_dir() or (cur / "layers").is_dir():
                if cur not in roots:
                    roots.append(cur)
                break
            if cur.parent == cur:
                break
            cur = cur.parent
        return roots
    return [path]


def find_odb_profile(path: str | Path) -> Path | None:
    """Valor ODB++ profile / outline features (board outline)."""
    path = Path(path)
    if path.is_file():
        parent = path.parent.name.lower()
        low = path.name.lower()
        if parent in _PROFILE_PARENTS or low in _PROFILE_PARENTS:
            return path
    wanted: set[str] = set()
    for root in _odb_job_roots(path):
        for row in parse_odb_matrix(root):
            name = str(row.get("name") or "").lower()
            blob = " ".join(
                str(row.get(k) or "") for k in ("name", "type", "function", "role")
            ).lower()
            if "comp" in name:
                continue
            if any(tok in blob for tok in ("profile", "outline", "rout")):
                wanted.add(name)
        hits: list[Path] = []
        try:
            for child in root.rglob("*"):
                if not child.is_file():
                    continue
                low = child.name.lower()
                parent = child.parent.name.lower()
                if parent in _PROFILE_PARENTS and low in {"features", "features2"}:
                    hits.append(child)
                    continue
                if low in _PROFILE_PARENTS:
                    hits.append(child)
                    continue
                if parent in wanted and low in {"features", "features2"}:
                    hits.append(child)
        except OSError:
            continue
        if hits:
            hits.sort(key=lambda p: (0 if p.parent.name.lower() == "profile" else 1, str(p)))
            return hits[0]
    return None


def parse_odb_profile_box(path: str | Path):
    feat = find_odb_profile(path)
    if feat is None:
        return None
    g = gerber_from_odb_features(feat)
    box = g.bounds
    if abs(box[2] - box[0]) < 1e-9 and abs(box[3] - box[1]) < 1e-9:
        return None
    return box
