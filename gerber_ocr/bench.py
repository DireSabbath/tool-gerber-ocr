"""Gerber 解析计时：对照演示一次加载约 60 个光绘文件。"""

from __future__ import annotations

import time
from pathlib import Path

GERBER_SUFFIXES = {
    ".gbr", ".gbx", ".ger", ".gtl", ".gbl", ".gts", ".gbs",
    ".gto", ".gbo", ".gtp", ".gbp", ".gko", ".gm1", ".gd1", ".gml",
}


def iter_gerbers(root: str | Path) -> list[Path]:
    root = Path(root)
    out: list[Path] = []
    if not root.exists():
        return out
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        if any(part.startswith(".") for part in p.parts):
            continue
        if any(part in {"dist", "pack", "build", "__pycache__"} for part in p.parts):
            continue
        if p.suffix.lower() in GERBER_SUFFIXES:
            out.append(p)
    return sorted(out)


def expand_to_n(files: list[Path], n: int, work: str | Path | None = None) -> list[Path]:
    """不足 n 份时，把最大的样例复制到工作目录凑满（用于 60 层加载计时）。"""
    src = [Path(p) for p in files if Path(p).is_file()]
    if n <= 0:
        return []
    if len(src) >= n:
        return src[:n]
    if not src:
        return []
    largest = max(src, key=lambda p: p.stat().st_size)
    out = list(src)
    dest_root = Path(work) if work is not None else largest.parent
    dest_root.mkdir(parents=True, exist_ok=True)
    i = 0
    while len(out) < n:
        i += 1
        dest = dest_root / f"bench_{i:03d}{largest.suffix.lower() or '.gbx'}"
        if not dest.exists():
            dest.write_bytes(largest.read_bytes())
        out.append(dest)
    return out[:n]


def time_parse(files, progress=None, *, parallel: bool = True) -> dict:
    from .gerber import clear_parse_cache, parse_gerber, parse_gerbers

    paths = [Path(p) for p in files]
    clear_parse_cache()
    per: list[float] = []
    t0 = time.perf_counter()
    if parallel and len(paths) > 1:
        if callable(progress):
            progress(0, len(paths), "parallel")
        parse_gerbers(paths)
        elapsed = time.perf_counter() - t0
        per = [elapsed / len(paths)] * len(paths)
    else:
        for i, path in enumerate(paths, start=1):
            if callable(progress):
                progress(i, len(paths), path.name)
            s = time.perf_counter()
            parse_gerber(path)
            per.append(time.perf_counter() - s)
        elapsed = time.perf_counter() - t0
    n = len(paths)
    return {
        "n": n,
        "elapsed": elapsed,
        "per_file": per,
        "mean": (sum(per) / n) if n else 0.0,
        "max": max(per) if per else 0.0,
    }
