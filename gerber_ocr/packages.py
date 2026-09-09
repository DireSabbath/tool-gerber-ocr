"""封装几何：SOT 焊盘反识别、BGA 球栅、拼块聚类。"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class SotPose:
    x: float
    y: float
    rotation: float
    kind: str = "SOT-23"
    pitch: float = 0.0


@dataclass
class BgaGrid:
    x: float
    y: float
    pitch_x: float
    pitch_y: float
    rows: int
    cols: int
    missing: list[tuple[int, int]] = field(default_factory=list)
    balls: list[tuple[float, float]] = field(default_factory=list)


@dataclass
class TileInfo:
    index: int
    x: float
    y: float
    count: int
    pitch_x: float
    pitch_y: float


def _roundish(w: float, h: float) -> bool:
    mn, mx = min(w, h), max(w, h)
    return mn > 1e-6 and mx / mn <= 1.35


def sot23_from_pads(pads: list[tuple[float, float, float, float]]) -> SotPose | None:
    """三焊盘反推封装中心与角度。单侧两脚、对侧一脚为 SOT-23。"""
    if len(pads) != 3:
        return None
    pts = [(float(p[0]), float(p[1])) for p in pads]
    cx = sum(p[0] for p in pts) / 3.0
    cy = sum(p[1] for p in pts) / 3.0
    odd_i, odd_d = 0, -1.0
    for i, (x, y) in enumerate(pts):
        others = [pts[j] for j in range(3) if j != i]
        mx = (others[0][0] + others[1][0]) / 2
        my = (others[0][1] + others[1][1]) / 2
        d = math.hypot(x - mx, y - my)
        if d > odd_d:
            odd_i, odd_d = i, d
    ox, oy = pts[odd_i]
    ang = math.degrees(math.atan2(oy - cy, ox - cx))
    pair = [pts[j] for j in range(3) if j != odd_i]
    pitch = math.hypot(pair[0][0] - pair[1][0], pair[0][1] - pair[1][1])
    kind = "SOT-23"
    spans = [max(p[2], p[3]) for p in pads]
    if max(spans) >= 1.35:
        kind = "SOT-89"
    return SotPose(x=round(cx, 4), y=round(cy, 4), rotation=round(ang % 360, 3), kind=kind, pitch=round(pitch, 4))


def _unique_axis(vals: list[float], eps: float) -> list[float]:
    if not vals:
        return []
    ordered = sorted(vals)
    bins = [ordered[0]]
    for v in ordered[1:]:
        if abs(v - bins[-1]) > eps:
            bins.append(v)
        else:
            bins[-1] = (bins[-1] + v) / 2
    return bins


def _pitch_of(axis: list[float]) -> float:
    if len(axis) < 2:
        return 0.0
    gaps = [axis[i + 1] - axis[i] for i in range(len(axis) - 1)]
    gaps = [g for g in gaps if g > 1e-4]
    if not gaps:
        return 0.0
    gaps.sort()
    return round(gaps[len(gaps) // 2], 4)


def bga_from_pads(pads: list[tuple[float, float, float, float]], *, min_balls: int = 8) -> BgaGrid | None:
    """从圆焊盘阵列提取行列间距与缺球。"""
    balls = []
    for x, y, w, h in pads:
        if _roundish(w, h) or min(w, h) >= 0.15:
            balls.append((float(x), float(y)))
    if len(balls) < min_balls:
        return None
    xs = [p[0] for p in balls]
    ys = [p[1] for p in balls]
    span = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
    eps = max(0.08, span / 80.0)
    cols = _unique_axis(xs, eps)
    rows = _unique_axis(ys, eps)
    if len(cols) < 2 or len(rows) < 2:
        return None
    px, py = _pitch_of(cols), _pitch_of(rows)
    occupied = {(round(x, 3), round(y, 3)) for x, y in balls}
    missing = []
    for ri, y in enumerate(rows):
        for ci, x in enumerate(cols):
            if not any(math.hypot(x - ox, y - oy) < max(eps, 0.35) for ox, oy in occupied):
                missing.append((ri, ci))
    cx = (min(xs) + max(xs)) / 2
    cy = (min(ys) + max(ys)) / 2
    return BgaGrid(
        x=round(cx, 4),
        y=round(cy, 4),
        pitch_x=px,
        pitch_y=py,
        rows=len(rows),
        cols=len(cols),
        missing=missing,
        balls=balls,
    )


def _autocorr_pitch(vals: list[float], *, min_pitch: float = 18.0, max_pitch: float = 160.0) -> float | None:
    """无工艺边缝时，用坐标自相关找拼板间距（约 2～6 拼）。"""
    if len(vals) < 8:
        return None
    lo, hi = min(vals), max(vals)
    span = hi - lo
    if span < min_pitch * 1.6:
        return None
    nbin = max(8, int(span) + 2)
    bins = [0] * nbin
    for v in vals:
        i = min(nbin - 1, max(0, int(v - lo)))
        bins[i] += 1
    best_p, best_s, second = None, 0.0, 0.0
    lo_p = int(min_pitch)
    hi_p = int(min(max_pitch, span / 1.6))
    for pitch in range(lo_p, max(lo_p + 1, hi_p + 1)):
        s = 0.0
        for i in range(0, nbin - pitch):
            s += bins[i] * bins[i + pitch]
        if s > best_s:
            second = best_s
            best_s, best_p = s, float(pitch)
        elif s > second:
            second = s
    if best_p is None or best_s <= 0:
        return None
    tiles = round(span / best_p)
    if tiles < 2 or tiles > 6:
        return None
    if second > 0 and best_s < second * 1.15:
        return None
    return best_p


def detect_tiles(points: list[tuple[float, float]], *, min_count: int = 4) -> list[TileInfo]:
    """按重复间距把坐标分成拼块，原点取每块最小 XY。"""
    if len(points) < min_count * 2:
        return []
    xs = sorted({round(p[0], 2) for p in points})
    ys = sorted({round(p[1], 2) for p in points})

    def cluster_pitch(axis: list[float]):
        if len(axis) < 2:
            return None
        gaps = [axis[i + 1] - axis[i] for i in range(len(axis) - 1)]
        big = [g for g in gaps if g > 8.0]
        if not big:
            return None
        big.sort()
        mid = big[len(big) // 2]
        return mid if mid >= 10.0 else None

    px = cluster_pitch(xs)
    py = cluster_pitch(ys)
    if px is None:
        px = _autocorr_pitch([p[0] for p in points])
    if py is None:
        py = _autocorr_pitch([p[1] for p in points])
    if px is None and py is None:
        return []
    px = px or 1e9
    py = py or 1e9
    buckets: dict[tuple[int, int], list[tuple[float, float]]] = defaultdict(list)
    xmin = min(p[0] for p in points)
    ymin = min(p[1] for p in points)
    for x, y in points:
        ix = int(round((x - xmin) / px)) if px < 1e8 else 0
        iy = int(round((y - ymin) / py)) if py < 1e8 else 0
        buckets[(ix, iy)].append((x, y))
    tiles = []
    for i, ((ix, iy), pts) in enumerate(sorted(buckets.items())):
        if not pts:
            continue
        tiles.append(
            TileInfo(
                index=i,
                x=round(min(p[0] for p in pts), 4),
                y=round(min(p[1] for p in pts), 4),
                count=len(pts),
                pitch_x=0.0 if px > 1e8 else round(px, 4),
                pitch_y=0.0 if py > 1e8 else round(py, 4),
            )
        )
    if len(tiles) < 2:
        return []
    counts = [t.count for t in tiles]
    lo, hi = min(counts), max(counts)
    if lo <= 0 or hi > lo * 2.4:
        return []
    return tiles

def pad_fingerprint(pads):
    """Rotation-invariant pad pattern: count, radii, pairwise distances, sizes."""
    pts = [(float(p[0]), float(p[1]), float(p[2]), float(p[3])) for p in pads or ()]
    n = len(pts)
    if n < 2:
        return None
    cx = sum(p[0] for p in pts) / n
    cy = sum(p[1] for p in pts) / n
    radii = sorted(math.hypot(p[0] - cx, p[1] - cy) for p in pts)
    sizes = sorted(max(p[2], p[3]) for p in pts)
    dists = []
    for i in range(n):
        for j in range(i + 1, n):
            dists.append(math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1]))
    dists.sort()
    return (
        n,
        tuple(round(v, 3) for v in radii),
        tuple(round(v, 3) for v in dists),
        tuple(round(v, 3) for v in sizes),
    )


def _vec_close(a, b, rel: float = 0.12, abs_eps: float = 0.18) -> bool:
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        tol = max(abs_eps, rel * max(abs(x), abs(y), 0.25))
        if abs(x - y) > tol:
            return False
    return True


def similar_indices(placements, seed_i: int, *, rel: float = 0.12) -> list[int]:
    """Find footprints matching seed pads at any rotation."""
    rows = list(placements)
    if not (0 <= seed_i < len(rows)):
        return []
    fp = pad_fingerprint(getattr(rows[seed_i], "pads", None) or ())
    if fp is None:
        return [seed_i]
    hits = []
    for i, item in enumerate(rows):
        other = pad_fingerprint(getattr(item, "pads", None) or ())
        if other is None or other[0] != fp[0]:
            continue
        if _vec_close(other[1], fp[1], rel) and _vec_close(other[2], fp[2], rel):
            hits.append(i)
    return hits or [seed_i]


def estimate_rotation(src_pads, dst_pads) -> float:
    """Angle from seed to target using farthest-pad principal direction."""
    def axis(pads):
        pts = [(float(p[0]), float(p[1])) for p in pads or ()]
        if not pts:
            return 0.0
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        fx, fy = max(pts, key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)
        return math.degrees(math.atan2(fy - cy, fx - cx))
    return (axis(dst_pads) - axis(src_pads)) % 360


def apply_taught_angle(src, item) -> float:
    """Rotate item pads onto the seed orientation and copy the taught pick angle."""
    rel = estimate_rotation(getattr(src, "pads", None) or (), getattr(item, "pads", None) or ())
    delta = (-float(rel) + 180.0) % 360.0 - 180.0
    if abs(delta) > 0.05:
        rotate_item(item, delta)
    item.rotation = float(getattr(src, "rotation", 0) or 0)
    return delta


def parse_pos_balls(path, *, ball_size: float = 0.45) -> list[tuple[float, float, float, float]]:
    """Read a BGA .pos / CSV of ball XY into pad tuples."""
    from pathlib import Path as _P
    text = _P(path).read_text(encoding="utf-8-sig", errors="replace")
    pads = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(";") or line.startswith("$"):
            continue
        low = line.lower().replace(" ", "")
        if low.startswith("ball") or low.startswith("name") or "x,y" in low:
            continue
        parts = [x for x in line.replace(";", ",").replace("\t", ",").split(",") if x.strip()]
        if len(parts) < 2:
            parts = line.split()
        nums = []
        for tok in parts:
            tok = tok.strip().replace("mm", "")
            try:
                nums.append(float(tok))
            except ValueError:
                continue
        if len(nums) >= 3 and abs(nums[0] - round(nums[0])) < 1e-9 and abs(nums[0]) <= 100000:
            x, y = nums[1], nums[2]
        elif len(nums) >= 2:
            x, y = nums[0], nums[1]
        else:
            continue
        pads.append((x, y, ball_size, ball_size))
    return pads


def write_pos_balls(pads, path) -> None:
    from pathlib import Path as _P
    dest = _P(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    lines = ["Ball,X,Y"]
    for i, pad in enumerate(pads or (), start=1):
        lines.append(f"{i},{float(pad[0]):.4f},{float(pad[1]):.4f}")
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")


MOVE_STEPS = (0.01, 0.10, 1.00)
BGA_KINDS = ("Ball元件", "简易BGA", "BGA", "简易倒装芯片", "简易倒装片", "倒装芯片", "标准")


def shift_item(item, dx: float, dy: float) -> None:
    """Shift placement XY and pads in millimetres."""
    item.x = float(item.x) + dx
    item.y = float(item.y) + dy
    pads = []
    for px, py, w, h in item.pads or ():
        pads.append((float(px) + dx, float(py) + dy, w, h))
    item.pads = pads


def rotate_item(item, delta_deg: float, *, ox: float | None = None, oy: float | None = None) -> None:
    """Rotate placement angle and pads about origin; swap w/h on 90 deg."""
    if ox is None:
        ox = float(item.x)
    if oy is None:
        oy = float(item.y)
    a = math.radians(delta_deg)
    c, s = math.cos(a), math.sin(a)

    def rot(x: float, y: float) -> tuple[float, float]:
        dx, dy = x - ox, y - oy
        return ox + dx * c - dy * s, oy + dx * s + dy * c

    item.x, item.y = rot(float(item.x), float(item.y))
    item.rotation = (float(item.rotation) + delta_deg) % 360
    swap = abs(abs(delta_deg) % 180 - 90) < 1e-6
    pads = []
    for px, py, w, h in item.pads or ():
        qx, qy = rot(float(px), float(py))
        pads.append((qx, qy, h, w) if swap else (qx, qy, w, h))
    item.pads = pads


def next_bga_ball(
    pads: list[tuple[float, float, float, float]],
    *, pitch_x: float = 1.0, pitch_y: float = 0.0, size: float = 0.45,
) -> tuple[float, float, float, float]:
    """Insert the next ball after the last one using pitch."""
    if not pads:
        return (0.0, 0.0, size, size)
    last = pads[-1]
    return (float(last[0]) + pitch_x, float(last[1]) + pitch_y, float(last[2]), float(last[3]))


def bga_ball_name(row: int, col: int) -> str:
    """JEDEC-style ball name: row 0 -> A, col 0 -> 1."""
    n = int(row) + 1
    letters: list[str] = []
    while n > 0:
        n, r = divmod(n - 1, 26)
        letters.append(chr(65 + r))
    return "".join(reversed(letters)) + str(int(col) + 1)


def bga_ball_label(x: float, y: float, grid: BgaGrid | None, *, fallback: str = "") -> str:
    """Map a ball XY onto the fitted grid (A1, B2, ...)."""
    if grid is None or not grid.balls:
        return fallback
    eps_x = max(0.08, (grid.pitch_x or 0.5) * 0.35)
    eps_y = max(0.08, (grid.pitch_y or grid.pitch_x or 0.5) * 0.35)
    xs = _unique_axis([p[0] for p in grid.balls], eps_x)
    ys = _unique_axis([p[1] for p in grid.balls], eps_y)
    if not xs or not ys:
        return fallback
    ci = min(range(len(xs)), key=lambda i: abs(xs[i] - float(x)))
    ri = min(range(len(ys)), key=lambda i: abs(ys[i] - float(y)))
    return bga_ball_name(ri, ci) or fallback


def invert_pick_angle(angle) -> float:
    """逆设置：拾取角度翻转 180 度。"""
    try:
        a = float(angle)
    except (TypeError, ValueError):
        a = 0.0
    return round((a + 180.0) % 360.0, 3)


def invert_machine_settings(item) -> None:
    extra = dict(getattr(item, "extra", None) or {})
    extra["pick_angle"] = f"{invert_pick_angle(extra.get('pick_angle')):.3f}"
    extra["reverse"] = "0" if str(extra.get("reverse") or "") in {"1", "true", "True"} else "1"
    item.extra = extra


def set_machine_fields(
    item,
    *,
    feeder: str = "",
    nozzle: str = "",
    pick_angle: str = "",
    speed: str = "",
    kind: str = "",
    line: str = "",
) -> None:
    extra = dict(getattr(item, "extra", None) or {})
    extra["feeder"] = str(feeder)
    extra["nozzle"] = str(nozzle)
    extra["pick_angle"] = str(pick_angle)
    extra["speed"] = str(speed)
    extra["line"] = str(line)
    if line:
        from .yamaha import ysup_line_path
        extra["line_path"] = ysup_line_path(line)
    if kind:
        extra["bga_kind"] = str(kind)
    item.extra = extra


MACHINE_CONTROL_FIELDS = (
    ("vacuum_confirm", "负压确认", ("执行", "不执行"), "执行"),
    ("retry_mode", "重试方式", ("拼板", "元件", "不使用"), "拼板"),
    ("pre_pick", "提前取料", ("执行", "不执行"), "不执行"),
    ("conveyor_y_speed", "传送装置Y轴速度", ("高速", "标准", "低速"), "高速"),
    ("conveyor_motor_pct", "传送电机的速度（%）", ("标准", "高速", "低速"), "标准"),
    ("run_mode", "运行模式", ("贴装/正式点胶", "贴装", "点胶"), "贴装/正式点胶"),
    ("skip_retry", "跳过重试", ("不使用", "使用"), "不使用"),
)


def machine_control_values(extra=None) -> dict:
    extra = dict(extra or {})
    out = {}
    for key, _lab, choices, default in MACHINE_CONTROL_FIELDS:
        raw = str(extra.get(key) or default)
        out[key] = raw if raw in choices else default
    return out


def apply_machine_control(item, values=None) -> None:
    extra = dict(getattr(item, "extra", None) or {})
    extra.update(machine_control_values({**extra, **dict(values or {})}))
    item.extra = extra
