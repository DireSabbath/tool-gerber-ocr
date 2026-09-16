"""导入 Gerber → 抓取坐标 → OCR 位号 → 导出。"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, replace
from pathlib import Path

from .export import render_designator_map, write_csv, write_pdf_map, write_xlsx
from .pick_place import find_pick_place_csv, load_pick_place_csv, write_pick_place_csv
from .gerber import GerberLayer, guess_roles, has_stroke_silk, parse_gerber, path_side, union_bounds
from .match import Placement, match_hits_to_components, _is_radial_array
from .ocr import ocr_component_rois, ocr_focus_bounds, ocr_silk_layer
from .pads import (
    Component,
    components_from_layers,
    merge_single_pad_pairs,
    merge_lamp_quads,
    drop_nested_components,
    peel_stray_from_soic_rows,
    merge_soic_rows,
    split_round_quads,
    electrolytic_bodies_from_silk,
    supplement_ics_from_copper,
    apply_package_rotations,
)


@dataclass
class PipelineResult:
    roles: dict[str, list[str]]
    components: list[Component]
    placements: list[Placement]
    bounds: tuple[float, float, float, float]
    silk: list[GerberLayer]
    paste: list[GerberLayer]
    pads: list[GerberLayer]
    notes: list[str] = field(default_factory=list)
    all_files: list[str] = field(default_factory=list)
    side: str = "front"
    from_cad: bool = False

    def stats(self) -> dict:
        named = sum(1 for p in self.placements if p.refdes)
        return {
            "files": self.roles,
            "components": len(self.components),
            "named": named,
            "unnamed": len(self.placements) - named,
            "bounds_mm": [round(v, 3) for v in self.bounds],
            "notes": self.notes,
        }


GERBER_EXTS = {
    ".gbr",
    ".ger",
    ".gbl",
    ".gtl",
    ".gto",
    ".gbo",
    ".gtp",
    ".gbp",
    ".pho",
    ".gts",
    ".gbs",
    ".gko",
    ".gbx",
    ".art",
    ".gm1",
    ".gd1",
    ".gml",
}

IMPORT_EXTS = GERBER_EXTS
SKIP_DIR_NAMES = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".venv",
    "node_modules",
    ".cursor",
}
_NOEXT_GERBER_NAMES = {
    "to",
    "ts",
    "gto",
    "gbo",
    "gtl",
    "gbl",
    "gtp",
    "gbp",
    "gts",
    "gbs",
    "gko",
    "gm1",
    "pho",
    "art",
}
_NOEXT_NAME_TOKENS = (
    "silk",
    "paste",
    "mask",
    "copper",
    "steel",
    "outline",
    "silkscreen",
    "soldermask",
    "legend",
    "edge_cuts",
)
_NOEXT_NAME_ENDS = (
    "_cu",
    "-cu",
    "_sm",
    "_ss",
    "_sp",
    "_edge",
    "_mask",
    "_silk",
    "_paste",
)


def is_gerber_suffix(suffix: str) -> bool:
    s = (suffix or "").lower()
    if s in GERBER_EXTS:
        return True
    # inner copper / mixed layers: .g1 .g2 ... .g32
    if len(s) >= 3 and s[0] == "." and s[1] == "g" and s[2:].isdigit():
        return True
    return False


def is_import_suffix(suffix: str) -> bool:
    s = (suffix or "").lower()
    return is_gerber_suffix(s) or s in IMPORT_EXTS


def looks_like_extensionless_gerber_name(name: str) -> bool:
    n = Path(name).name.lower()
    if "." in n:
        return False
    if n in _NOEXT_GERBER_NAMES:
        return True
    if any(n.endswith(end) for end in _NOEXT_NAME_ENDS):
        return True
    if len(n) <= 40 and any(tok in n for tok in _NOEXT_NAME_TOKENS):
        return True
    return False


def _sniff_gerber_header(path: Path, *, max_read: int = 400) -> bool:
    try:
        size = path.stat().st_size
        if size < 8 or size > 80_000_000:
            return False
        with path.open("rb") as fh:
            head = fh.read(max_read).decode("latin-1", "ignore")
    except OSError:
        return False
    return "%FS" in head or "G04" in head or "%ADD" in head


def list_import_entries(folder: str | Path) -> tuple[list[str], list[str]]:
    """One folder: subdirs and importable files. No recursive walk, no full-file reads."""
    folder = Path(folder)
    dirs: list[str] = []
    files: list[str] = []
    try:
        with os.scandir(folder) as it:
            for ent in it:
                name = ent.name
                try:
                    is_dir = ent.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                if is_dir:
                    if name.startswith(".") or name in SKIP_DIR_NAMES:
                        continue
                    dirs.append(name)
                    continue
                if name.startswith("."):
                    continue
                suf = Path(name).suffix.lower()
                if is_import_suffix(suf) or looks_like_extensionless_gerber_name(name):
                    files.append(name)
    except OSError:
        return [], []
    dirs.sort(key=str.lower)
    files.sort(key=str.lower)
    return dirs, files


def format_import_list(dirs, files) -> list[str]:
    """Same labels the old ImportDialog used: .., [DIR] name, files."""
    return [".."] + [f"[DIR] {d}" for d in dirs] + list(files)


def collect_gerbers(folder: str | Path) -> list[str]:
    folder = Path(folder)
    if folder.is_file():
        return [str(folder)]
    if not folder.is_dir():
        return []
    files = []
    try:
        with os.scandir(folder) as it:
            entries = list(it)
    except OSError:
        return []
    for ent in entries:
        try:
            if not ent.is_file(follow_symlinks=False):
                continue
        except OSError:
            continue
        name = ent.name
        suf = Path(name).suffix.lower()
        path = Path(ent.path)
        if is_gerber_suffix(suf):
            files.append(str(path))
        elif suf == "" and _sniff_gerber_header(path):
            files.append(str(path))
    seen: set[str] = set()
    uniq: list[str] = []
    for item in files:
        key = str(Path(item))
        if key in seen:
            continue
        seen.add(key)
        uniq.append(item)
    uniq.sort(key=lambda s: Path(s).as_posix().lower())
    return uniq


def job_key(name: str) -> str:
    """同一套 Gerber 工程的公共前缀：LV46260.gtl.gbx 与 灯板.gbx 都能分开。"""
    stem = Path(name).name.lower()
    if Path(stem).suffix in GERBER_EXTS or is_gerber_suffix(Path(stem).suffix):
        stem = Path(stem).stem
    for ext in ("gts", "gbs", "gtl", "gbl", "gto", "gbo", "gtp", "gbp", "gko", "gm1"):
        if stem.endswith("." + ext):
            stem = stem[: -(len(ext) + 1)]
            break
    for token in ("钢网", "-sy", "-tp", "-silk", "-paste", "-mask", "_silk", "_paste"):
        idx = stem.find(token)
        if idx > 2:
            stem = stem[:idx]
            break
    return stem.strip("-_. ")


def collect_job_gerbers(path: str | Path) -> list[str]:
    """打开单个文件时带上同工程其它层；合并导出的单 .gbx 只开它自己。"""
    path = Path(path)
    if path.is_dir():
        return collect_gerbers(path)
    files = collect_gerbers(path.parent)
    resolved = path.resolve()
    if not any(Path(f).resolve() == resolved for f in files):
        files = [str(path)] + files
    if len(files) <= 1:
        return files or [str(path)]
    key = job_key(path.name)
    same = [f for f in files if job_key(Path(f).name) == key]
    return same or [str(path)]


def list_sample_jobs(root: str | Path) -> list[tuple[str, list[str]]]:
    """样例子目录 + 根目录独立 Gerber，便于新板单文件导入。"""
    root = Path(root)
    jobs: list[tuple[str, list[str]]] = []
    if not root.is_dir():
        return jobs
    children: list[os.DirEntry] = []
    try:
        with os.scandir(root) as it:
            children = list(it)
    except OSError:
        return jobs
    def _dir_key(ent: os.DirEntry) -> tuple:
        try:
            is_dir = ent.is_dir(follow_symlinks=False)
        except OSError:
            is_dir = False
        return (not is_dir, ent.name.lower())

    children.sort(key=_dir_key)
    for child in children:
        name = child.name
        try:
            is_dir = child.is_dir(follow_symlinks=False)
        except OSError:
            continue
        if is_dir:
            if name.startswith(".") or name in SKIP_DIR_NAMES:
                continue
            files = collect_gerbers(child.path)
            if files:
                jobs.append((name, files))
        elif child.is_file(follow_symlinks=False) and is_gerber_suffix(Path(name).suffix):
            jobs.append((Path(name).stem, [child.path]))
    return jobs


def files_for_side(files: list[str], side: str) -> list[str]:
    """Keep outline (both) plus layers that belong to front or back."""
    want = normalize_work_side(side)
    out: list[str] = []
    for item in files:
        s = path_side(item)
        if s == "both" or s == want:
            out.append(str(item))
    return out


def normalize_work_side(side: str | None) -> str:
    s = str(side or "").strip().lower()
    if s in ("b", "back", "bottom", "bot"):
        return "back"
    return "front"


def side_letter(work_side: str | None) -> str:
    return "B" if normalize_work_side(work_side) == "back" else "T"


def stamp_placement_side(placements: list[Placement], work_side: str | None) -> None:
    letter = side_letter(work_side)
    for p in placements:
        extra = dict(getattr(p, "extra", None) or {})
        extra["side"] = letter
        extra["面"] = letter
        p.extra = extra


def _ocr_hit_label(hits) -> str:
    for h in hits or ():
        t = str(getattr(h, "text", "") or "").strip()
        if t:
            return t
    return ""


def _flush_ocr(on_ocr, components, hits, work_side, new_hits) -> None:
    if on_ocr is None or not new_hits:
        return
    placements = match_hits_to_components(components, hits)
    stamp_placement_side(placements, work_side)
    on_ocr(placements, _ocr_hit_label(new_hits))


def run_pipeline(
    files: list[str] | str | Path,
    *,
    do_ocr: bool = True,
    roi_ocr: bool = True,
    existing: PipelineResult | None = None,
    side: str | None = None,
    parsed: dict | None = None,
    on_ocr=None,
    cad: bool = True,
) -> PipelineResult:
    cad_src: list[str] | Path
    if isinstance(files, (str, Path)):
        cad_src = Path(files)
        files = collect_gerbers(files) if Path(files).is_dir() else [str(files)]
    else:
        cad_src = [str(f) for f in files]
        files = list(cad_src)
    files = [
        str(f)
        for f in files
        if Path(f).suffix.lower()
        not in {".dxf", ".dwg", ".csv", ".xlsx", ".xls", ".xlsm", ".txt", ".pdf", ".png", ".jpg", ".jpeg", ".plc"}
    ]
    if not files:
        raise FileNotFoundError("未找到 Gerber 文件")

    parsed_map = {str(k): v for k, v in dict(parsed or {}).items()}

    def _parsed_layer(path: str):
        hit = parsed_map.get(path) or parsed_map.get(str(Path(path)))
        if hit is not None:
            return hit
        return parse_gerber(path)

    all_files = list(getattr(existing, "all_files", None) or files)
    dedicated_back = [f for f in files if path_side(f) == "back"]
    dedicated_front = [f for f in files if path_side(f) == "front"]
    if side:
        work_side = normalize_work_side(side)
        picked = files_for_side(files, work_side)
        if picked:
            files = picked
    elif dedicated_back and dedicated_front:
        files = files_for_side(files, "front") or files
        work_side = "front"
    else:
        work_side = normalize_work_side(side or getattr(existing, "side", None) or "front")

    if existing is not None and (not do_ocr or existing.from_cad):
        return existing

    if existing is not None:
        roles = existing.roles
        silk = existing.silk
        paste = existing.paste
        pads = existing.pads
        components = existing.components
        notes: list[str] = []
        coord_layers = paste or pads or silk
    else:
        roles = guess_roles(list(files), parsed=parsed_map)
        silk = [_parsed_layer(p) for p in roles.get("silk", [])]
        paste = [_parsed_layer(p) for p in roles.get("paste", [])]
        pads = [_parsed_layer(p) for p in roles.get("pads", [])]
        notes = []
        if dedicated_back and dedicated_front and work_side == "front":
            notes.append("已按正面层抓取坐标")
        coord_layers = paste or pads
        if not coord_layers and silk:
            coord_layers = silk
            notes.append("未单独找到钢网/焊盘层，使用丝印几何抓取坐标")
        if not silk:
            silk = paste or pads
            notes.append("未单独找到丝印层，OCR 将使用坐标层图形")

        cad_path = find_pick_place_csv(cad_src) if cad else None
        if cad_path:
            cad_rows = load_pick_place_csv(cad_path)
            if cad_rows:
                components = placements_to_components(cad_rows)
                notes.append("坐标来自 " + cad_path.name)
                bounds = union_bounds(silk + paste + pads) if (silk or paste or pads) else (0.0, 0.0, 1.0, 1.0)
                return PipelineResult(
                    roles=roles,
                    components=components,
                    placements=cad_rows,
                    bounds=bounds,
                    silk=silk,
                    paste=paste or coord_layers,
                    pads=pads,
                    notes=notes,
                    all_files=all_files,
                    side=work_side,
                    from_cad=True,
                )

        # YuHua: grab from 焊盘层 (paste/TP). Copper pours are not mixed in.
        components = components_from_layers(coord_layers, source="paste" if paste else "pads")
        components = merge_single_pad_pairs(components)
        components = merge_lamp_quads(components)
        components = drop_nested_components(components)
        components = peel_stray_from_soic_rows(components)
        components = merge_soic_rows(components)
        components = split_round_quads(components)
        if paste and pads:
            components = supplement_ics_from_copper(components, pads)
        if silk and not _is_radial_array(components):
            components.extend(electrolytic_bodies_from_silk(silk[0], components))
            components.sort(key=lambda c: (-c.y, c.x))
        apply_package_rotations(components, radial=_is_radial_array(components))

    hits = []
    if do_ocr and silk:
        readable = [sl for sl in silk if has_stroke_silk(sl)]
        if silk and not readable:
            notes.append("未检测到笔画丝印，跳过整板 OCR（按焊盘几何补号）")

        def _on_tile(extra):
            hits.extend(extra)
            _flush_ocr(on_ocr, components, hits, work_side, extra)

        for sl in readable:
            got = ocr_silk_layer(sl, on_tile_hits=_on_tile if on_ocr else None)
            if not on_ocr:
                hits.extend(got)
        if readable and not hits:
            from .ocr import _rapidocr

            if _rapidocr() is None:
                notes.append("未加载 RapidOCR，丝印识别为空（请安装 rapidocr-onnxruntime）")
        if roi_ocr and components and readable:
            def _on_comp(extra):
                hits.extend(extra)
                _flush_ocr(on_ocr, components, hits, work_side, extra)

            _append_roi_ocr(
                readable[0],
                components,
                hits,
                notes,
                on_comp=_on_comp if on_ocr else None,
            )

    placements = match_hits_to_components(components, hits)
    stamp_placement_side(placements, work_side)
    bounds = union_bounds(silk + paste + pads)
    return PipelineResult(
        roles=roles,
        components=components,
        placements=placements,
        bounds=bounds,
        silk=silk,
        paste=paste or coord_layers,
        pads=pads,
        notes=notes,
        all_files=all_files,
        side=work_side,
    )


def components_needing_roi(components, prelim) -> list:
    """Unnamed or wrong-prefix footprints that still need a local silk ROI."""
    by_xy = {
        (round(p.x, 3), round(p.y, 3)): p
        for p in prelim
        if p.pad_count > 0
    }
    need = []
    seen_need: set[tuple[float, float]] = set()
    for c in components:
        p = by_xy.get((round(c.x, 3), round(c.y, 3)))
        named = p.refdes if p else ""
        pref = named[:1] if named else ""
        ic_stole_passive = c.pad_count >= 8 and pref in "RCL"
        q_wrong = c.pad_count == 3 and not named.startswith("Q")
        conn = (
            4 <= c.pad_count <= 8
            and max(c.width, c.height) >= 4.0
            and min(c.width, c.height) <= 1.6
        )
        j_wrong = conn and not named.startswith("J")
        u_wrong = c.pad_count >= 8 and not named.startswith("U")
        five_u = c.pad_count == 5 and not named.startswith("U")
        body_wrong = getattr(c, "source", "") == "silk-body" and not named.startswith("EC")
        six_btn = c.pad_count == 6 and not (
            named.startswith("B") or named.startswith("SW")
        )
        two_open = c.pad_count == 2 and not named
        if q_wrong or j_wrong or u_wrong or five_u or body_wrong or six_btn or two_open or (
            c.pad_count >= 8 and (not named or ic_stole_passive)
        ):
            key = (round(c.x, 3), round(c.y, 3))
            if key in seen_need:
                continue
            seen_need.add(key)
            need.append(c)
    return need


def _append_roi_ocr(silk, components, hits, notes, *, on_comp=None) -> None:
    if _is_radial_array(components):
        notes.append("圆形阵列跳过逐元件 ROI，由几何位号覆盖无丝印灯珠")
        return
    prelim = match_hits_to_components(components, hits, fill=False)
    need = components_needing_roi(components, prelim)
    if not need:
        return
    if len(need) > 400:
        notes.append(f"ROI OCR 补识别 {400}/{len(need)} 个未贴准元件")
        need = need[:400]
    else:
        notes.append(f"ROI OCR 补识别 {len(need)} 个未贴准元件")
    got = ocr_component_rois(
        silk,
        need,
        radius_mm=10.5,
        dpi=520,
        on_comp_hits=on_comp,
        bounds=ocr_focus_bounds(need, margin_mm=10.5),
    )
    if on_comp is None:
        hits.extend(got)


def silk_layers_from_view(layers) -> list[GerberLayer]:
    """Pick silkscreen Gerber layers from a preview job cache."""
    silk: list[GerberLayer] = []
    fallback: list[GerberLayer] = []
    for vl in layers or []:
        parsed = getattr(vl, "parsed", None)
        if parsed is None:
            continue
        vk = str(getattr(vl, "view_kind", "") or "").lower()
        if vk == "silk":
            silk.append(parsed)
        elif vk not in ("coord", "outline") and has_stroke_silk(parsed):
            fallback.append(parsed)
    return silk or fallback


def placements_to_components(placements: list[Placement]) -> list[Component]:
    comps: list[Component] = []
    for p in placements:
        pads = list(p.pads or ())
        comps.append(
            Component(
                x=float(p.x),
                y=float(p.y),
                rotation=float(p.rotation),
                pad_count=int(p.pad_count or len(pads) or 0),
                width=float(p.width or 0.4),
                height=float(p.height or 0.4),
                pads=pads,
                source=str(p.source or "paste"),
                refdes=str(p.refdes or ""),
                part=str(p.part or ""),
            )
        )
    return comps


def placement_selected(p: Placement) -> bool:
    extra = getattr(p, "extra", None) or {}
    v = str(extra.get("sel") or extra.get("selected") or "").strip().lower()
    return v in {"1", "true", "yes", "y"}


def _xy_key(p) -> tuple[float, float]:
    return (round(float(p.x), 3), round(float(p.y), 3))


def _ocr_note(notes: list[str], msg: str) -> None:
    if msg not in notes:
        notes.append(msg)


def _ocr_placements_pass(
    placements: list[Placement],
    silk: list[GerberLayer],
    focus: list[Placement],
    *,
    roi_ocr: bool,
    notes: list[str],
) -> list[Placement]:
    if not focus:
        return list(placements)
    comps = placements_to_components(focus)
    hits = []
    readable = [sl for sl in (silk or []) if has_stroke_silk(sl)]
    if silk and not readable:
        _ocr_note(notes, "未检测到笔画丝印，跳过整板 OCR")
    for sl in readable:
        hits.extend(ocr_silk_layer(sl, bounds=ocr_focus_bounds(comps)))
    if readable and not hits:
        from .ocr import _rapidocr

        if _rapidocr() is None:
            _ocr_note(notes, "未加载 RapidOCR，丝印识别为空（请安装 rapidocr-onnxruntime）")
    if roi_ocr and comps and readable:
        _append_roi_ocr(readable[0], comps, hits, notes)
    matched = match_hits_to_components(comps, hits, fill=False)
    by_xy = {(round(m.x, 3), round(m.y, 3)): m for m in matched}
    out: list[Placement] = []
    named = 0
    for p in placements:
        m = by_xy.get((round(p.x, 3), round(p.y, 3)))
        if m is None:
            out.append(p)
            if p.refdes:
                named += 1
            continue
        refdes = m.refdes or p.refdes
        if refdes:
            named += 1
        new_match = p.match
        if m.ocr_text and (not p.match or p.match == "坐标未匹配"):
            new_match = m.match
        out.append(
            replace(
                p,
                refdes=refdes,
                ocr_text=m.ocr_text or p.ocr_text,
                score=max(float(p.score or 0), float(m.score or 0)),
                match=new_match,
            )
        )
    notes.append("丝印识别 {0}/{1}".format(named, len(out)))
    return out


def ocr_existing_placements(
    placements: list[Placement],
    silk: list[GerberLayer],
    *,
    roi_ocr: bool = True,
    on_progress=None,
) -> tuple[list[Placement], list[str]]:
    """Append silkscreen OCR onto existing coords. Does not recluster pads.

    Selected placements (plc extra sel=1) are recognized first with a cropped
    silk window so the dialog can show names while the rest of the board runs.
    """
    notes: list[str] = []
    if not placements:
        notes.append("没有零件，无法追加丝印识别")
        return list(placements), notes
    selected = [p for p in placements if placement_selected(p)]
    focus = selected if selected else list(placements)
    out = _ocr_placements_pass(placements, silk, focus, roi_ocr=roi_ocr, notes=notes)
    if on_progress is not None:
        on_progress(out, notes, "selected" if selected else "all")
    if selected and len(selected) < len(placements):
        focus_xy = {_xy_key(p) for p in selected}
        unnamed_rest = [p for p in out if _xy_key(p) not in focus_xy and not p.refdes]
        if unnamed_rest:
            out = _ocr_placements_pass(out, silk, unnamed_rest, roi_ocr=roi_ocr, notes=notes)
            if on_progress is not None:
                on_progress(out, notes, "rest")
    return out, notes


def export_all(result: PipelineResult, out_dir: str | Path, stem: str = "export") -> dict[str, str]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = write_csv(result.placements, out_dir / f"{stem}.csv")
    xlsx_path = write_xlsx(result.placements, out_dir / f"{stem}.xlsx")
    pnp_path = write_pick_place_csv(
        result.placements, out_dir / f"Pick Place for {stem}.csv", title=f"Pick Place for {stem}.csv"
    )
    pdf_path = write_pdf_map(
        result.silk, result.paste, result.placements, out_dir / f"{stem}_位号图.pdf"
    )
    stats_path = out_dir / f"{stem}_stats.json"
    stats_path.write_text(
        json.dumps(result.stats(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    preview = render_designator_map(result.silk, result.paste, result.placements, dpi=160)
    preview_path = out_dir / f"{stem}_preview.png"
    preview.save(preview_path)
    return {
        "csv": str(csv_path),
        "xlsx": str(xlsx_path),
        "pick_place": str(pnp_path),
        "pdf": str(pdf_path),
        "stats": str(stats_path),
        "preview": str(preview_path),
    }
