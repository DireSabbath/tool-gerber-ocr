"""CLI for GerView job pipelines (WinForms MainForm)."""
from __future__ import annotations

from pathlib import Path

from .job_ops import (
    align_to_pads,
    apply_board_entry,
    apply_bom,
    apply_front_back,
    array_method1,
    block_copy,
    dump_plc,
    export_balls,
    f9_align,
    fill_from_tiles,
    geom_match,
    import_balls,
    load_plc_ex,
    measure_segment,
    open_job_archive,
    reverse_pad,
    save_job_archive,
    set_auto_origin,
    stamp_line,
    teach_any_angle,
    write_station_list,
)
from .match import Placement
from .panel import PanelSpec


def _idx_list(raw: str, n: int) -> list[int] | None:
    if not raw:
        return None
    out = []
    for tok in str(raw).replace(";", ",").split(","):
        tok = tok.strip()
        if not tok:
            continue
        try:
            i = int(tok)
        except ValueError:
            continue
        if 0 <= i < n:
            out.append(i)
    return out


def _floats(raw: str, n: int) -> list[float]:
    out = []
    for tok in str(raw or "").replace(";", ",").split(","):
        tok = tok.strip()
        if not tok:
            continue
        try:
            out.append(float(tok))
        except ValueError:
            continue
        if len(out) >= n:
            break
    return out


def run_job(*, action: str, plc: str = "", out: str = "", **kw) -> dict:
    action = (action or "").strip().lower()
    src = Path(plc) if plc else None
    placements: list[Placement] = load_plc_ex(src) if src and src.is_file() else []
    selected = _idx_list(kw.get("selected") or "", len(placements))
    dest = Path(out) if out else (src.with_suffix(".out.plc") if src else Path("job.plc"))

    if action == "measure":
        pts = _floats(kw.get("points") or "", 4)
        if len(pts) < 4:
            raise SystemExit("measure needs --points x1,y1,x2,y2")
        report = measure_segment((pts[0], pts[1]), (pts[2], pts[3]))
        return {"action": action, **report}

    if action == "f9":
        pts = _floats(kw.get("points") or "", 4)
        if len(pts) < 4:
            raise SystemExit("f9 needs --points x1,y1,x2,y2")
        placements = f9_align(placements, (pts[0], pts[1]), (pts[2], pts[3]))
        dump_plc(placements, dest)
        return {"action": action, "count": len(placements), "out": str(dest)}

    if action == "front-back":
        pitch = float(kw.get("pitch") or 0) or None
        front, back = apply_front_back(placements, pitch)
        side = str(kw.get("side") or "T").upper()
        rows = back if side.startswith("B") else front
        dump_plc(rows, dest)
        return {"action": action, "front": len(front), "back": len(back), "out": str(dest)}

    if action == "method1":
        spec = PanelSpec(
            pitch_x=float(kw.get("dx") or 0),
            pitch_y=float(kw.get("dy") or 0),
            count_x=int(kw.get("nx") or 0) or 1,
            count_y=int(kw.get("ny") or 0) or 1,
        )
        if spec.pitch_x == 0 and spec.pitch_y == 0:
            spec = None
        rows = array_method1(placements, spec)
        dump_plc(rows, dest)
        return {"action": action, "count": len(rows), "out": str(dest)}

    if action == "method2" or action == "block-copy":
        rows = block_copy(
            placements,
            selected,
            dx=float(kw.get("dx") or 0),
            dy=float(kw.get("dy") or 0),
            nx=int(kw.get("nx") or 2),
            ny=int(kw.get("ny") or 1),
        )
        dump_plc(rows, dest)
        return {"action": action, "count": len(rows), "out": str(dest)}

    if action == "geom-match":
        seed = (selected or [0])[0]
        hits = geom_match(placements, seed)
        dump_plc(placements, dest)
        return {"action": action, "hits": hits, "out": str(dest)}

    if action == "fill-tiles":
        info = fill_from_tiles(placements)
        dump_plc(placements, dest)
        return {
            "action": action,
            "count": info["count"],
            "marks": info["marks"],
            "out": str(dest),
        }

    if action == "board-entry":
        origin = _floats(kw.get("origin") or "0,0", 2)
        ox = origin[0] if origin else 0.0
        oy = origin[1] if len(origin) > 1 else 0.0
        rows = apply_board_entry(placements, kw.get("deg") or 0, (ox, oy))
        dump_plc(rows, dest)
        return {"action": action, "count": len(rows), "out": str(dest)}

    if action == "line":
        stamp_line(placements, kw.get("line") or "\u751f\u4ea7\u7ebf3")
        dump_plc(placements, dest)
        return {"action": action, "line": (placements[0].extra.get("line_path") if placements else ""), "out": str(dest)}

    if action == "reverse":
        n = reverse_pad(placements, selected)
        dump_plc(placements, dest)
        return {"action": action, "n": n, "out": str(dest)}

    if action == "align-pad":
        n = align_to_pads(placements, selected)
        dump_plc(placements, dest)
        return {"action": action, "n": n, "out": str(dest)}

    if action == "teach-any":
        n = teach_any_angle(placements, selected)
        dump_plc(placements, dest)
        return {"action": action, "n": n, "out": str(dest)}

    if action == "import-balls":
        rows = import_balls(kw.get("input") or plc)
        dump_plc(rows, dest)
        return {"action": action, "count": len(rows), "out": str(dest)}

    if action == "export-balls":
        path = export_balls(placements, dest.with_suffix(".pos"))
        return {"action": action, "out": str(path)}

    if action == "apply-bom":
        bom = kw.get("bom") or kw.get("input") or ""
        report = apply_bom(placements, bom)
        dump_plc(placements, dest)
        report["action"] = action
        report["out"] = str(dest)
        return report

    if action == "station-list":
        path = write_station_list(placements, dest.with_suffix(".xlsx"), program=kw.get("stem") or "", side=kw.get("side") or "T")
        return {"action": action, "out": str(path), "rows": len(placements)}

    if action == "archive-save":
        files = [p for p in str(kw.get("gerber") or "").split("|") if p]
        origin = _floats(kw.get("origin") or "0,0", 2) or [0, 0]
        path = save_job_archive(dest.with_suffix(".gjob"), files=files, placements=placements, origin_mm=(origin[0], origin[1] if len(origin) > 1 else 0))
        return {"action": action, "out": str(path)}

    if action == "archive-load":
        data = open_job_archive(kw.get("input") or plc, search_dirs=[Path(kw.get("gerber") or ".").parent])
        dump_plc(data.get("placements") or [], dest)
        return {"action": action, "files": data.get("files") or [], "missing": data.get("missing") or [], "out": str(dest), "origin": data.get("origin_mm")}

    if action == "origin":
        rows, origin = set_auto_origin(placements)
        dump_plc(rows, dest)
        return {"action": action, "origin": origin, "out": str(dest)}

    if action == "lib-list":
        from .library import load_db

        which = kw.get("line") or "user"
        rows = load_db(which, fill_defaults=which == "common")
        lines = []
        for p in rows:
            lines.append("\t".join([p.library, p.name, p.feeder, p.kind, str(p.width), str(p.height)]))
        text = "\n".join(lines)
        dest = Path(out) if out else Path("lib.txt")
        dest.write_text(text + "\n", encoding="utf-8")
        return {"action": action, "count": len(rows), "out": str(dest), "text": text}

    if action == "lib-import":
        from .library import load_db, part_from_fdx_row, save_db
        from .yamaha import parse_table, parse_yamaha_fdx

        which = kw.get("line") or "user"
        srcp = kw.get("input") or plc
        path = Path(srcp)
        if path.suffix.lower() == ".fdx":
            rows = parse_yamaha_fdx(path)
        else:
            rows = parse_table(path)
        parts = load_db(which)
        for row in rows:
            parts.append(part_from_fdx_row(row))
        dest = save_db(parts, which)
        return {"action": action, "count": len(parts), "out": str(dest)}

    if action == "xor":
        from .winforms_preview import load_job_cache
        from .view_layers import compose_xor

        cache = kw.get("cache") or ""
        layers, origin, ppm = load_cache(cache)
        img = compose_xor(layers)
        dest.parent.mkdir(parents=True, exist_ok=True)
        png = dest.with_suffix(".png") if dest.suffix.lower() != ".png" else dest
        img.save(png)
        return {"action": action, "out": str(png), "ppm": ppm, "origin": origin}

    raise SystemExit("unknown job action %s" % action)
