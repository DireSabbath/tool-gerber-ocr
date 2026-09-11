"""自动示教检查：列宽对齐与问题行（无 Tk）。"""
from __future__ import annotations

from .packages import pad_fingerprint

TEACH_COL_SPECS = (
    ("kind", "\u79cd\u7c7b", 8),
    ("machine", "\u673a\u5668", 12),
    ("mount", "\u8d34\u88c5", 10),
    ("comp", "\u5143\u4ef6", 10),
    ("pattern", "\u56fe\u6837\u540d", 16),
    ("err", "\u9519\u8bef\u5185\u5bb9", 0),
)


def _disp_w(s: str) -> int:
    return sum(2 if ord(ch) > 127 else 1 for ch in str(s))


def _pad_disp(s: str, width: int) -> str:
    s = str(s)
    return s + " " * max(0, width - _disp_w(s))


def teach_inspect_header() -> str:
    parts = []
    for _key, lab, width in TEACH_COL_SPECS:
        parts.append(_pad_disp(lab, width) if width else lab)
    return "".join(parts)


def teach_inspect_row(n: int, idx: int, name: str, err: str, machine: str = "", mount: str = "") -> str:
    vals = {
        "kind": f"{int(n)}\u9519\u8bef",
        "machine": machine or "",
        "mount": mount or "",
        "comp": "\u5143\u4ef6 " + str(int(idx) + 1),
        "pattern": name or "",
        "err": err or "",
    }
    parts = []
    for key, _lab, width in TEACH_COL_SPECS:
        parts.append(_pad_disp(vals[key], width) if width else vals[key])
    return "".join(parts)


def collect_teach_issues(rows) -> list:
    issues = []
    for i, p in enumerate(rows):
        pads = list(getattr(p, "pads", None) or ())
        extra = dict(getattr(p, "extra", None) or {})
        machine = str(extra.get("machine") or extra.get("line") or "")
        mount = str(extra.get("mount") or extra.get("run_mode") or "")
        if "/" in mount:
            mount = mount.split("/", 1)[0]
        lib = str(getattr(p, "library", "") or "").strip()
        lib = lib or str(getattr(p, "Lib", "") or "").strip()
        ref = str(getattr(p, "refdes", "") or getattr(p, "Refdes", "") or "").strip()
        part = str(getattr(p, "part", "") or getattr(p, "Part", "") or "").strip()
        if lib and ref:
            name = f"{lib}{ref}"
        else:
            name = part or ref or f"#{i + 1}"
        if not pads:
            issues.append((i, name, "\u89d2\u5ea6\uff1a\u672a\u627e\u5230\u793a\u6559\u89d2\u5ea6\u3002XY\uff1a\u56e0\u65e0\u6cd5\u7ee7\u7eed\u800c\u672a\u6267\u884c", machine, mount))
            continue
        areas = [max(a[2] * a[3], 1e-6) for a in pads]
        if min(areas) < 0.04:
            issues.append((i, name, "XY\uff1a\u5c0f\u4e8e\u710a\u76d8\u6700\u5c0f\u9762\u79ef\u6bd4\u7387", machine, mount))
        if 3 <= len(pads) <= 8:
            fp = pad_fingerprint(pads)
            if fp is not None and fp[1]:
                radii = sorted(fp[1], reverse=True)
                k = min(3, len(radii) - 1)
                if radii[0] > 0 and (radii[0] - radii[k]) / radii[0] < 0.12:
                    issues.append((i, name, "\u89d2\u5ea6\uff1a\u672a\u627e\u5230\u793a\u6559\u89d2\u5ea6\u3002XY\uff1a\u56e0\u65e0\u6cd5\u7ee7\u7eed\u800c\u672a\u6267\u884c", machine, mount))
    return issues
