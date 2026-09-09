"""导入 Gerber → 抓取坐标 → OCR 位号 → 导出。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .export import render_designator_map, write_csv, write_pdf_map, write_xlsx
from .gerber import GerberLayer, guess_roles, parse_gerber, union_bounds
from .match import Placement, match_hits_to_components, _is_radial_array
from .ocr import ocr_component_rois, ocr_silk_layer
from .pads import (
    Component,
    components_from_layers,
    merge_single_pad_pairs,
    drop_nested_components,
    peel_stray_from_soic_rows,
    merge_soic_rows,
    split_round_quads,
    electrolytic_bodies_from_silk,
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


def collect_gerbers(folder: str | Path) -> list[str]:
    folder = Path(folder)
    exts = {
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
    }
    files = []
    for p in sorted(folder.iterdir()):
        if not p.is_file():
            continue
        suf = p.suffix.lower()
        if suf in exts:
            files.append(str(p))
        elif p.suffix == "" and p.stat().st_size > 200:
            # 无扩展名的 RS-274X（如 to / ts）
            head = p.read_text(encoding="latin-1", errors="ignore")[:400]
            if "%FS" in head or "G04" in head or "%ADD" in head:
                files.append(str(p))
    return files


def run_pipeline(
    files: list[str] | str | Path,
    *,
    do_ocr: bool = True,
    roi_ocr: bool = True,
    existing: PipelineResult | None = None,
) -> PipelineResult:
    if isinstance(files, (str, Path)) and Path(files).is_dir():
        files = collect_gerbers(files)
    elif isinstance(files, (str, Path)):
        files = [str(files)]
    if not files:
        raise FileNotFoundError("未找到 Gerber 文件")

    if existing is not None and not do_ocr:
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
        roles = guess_roles(list(files))
        silk = [parse_gerber(p) for p in roles.get("silk", [])]
        paste = [parse_gerber(p) for p in roles.get("paste", [])]
        pads = [parse_gerber(p) for p in roles.get("pads", [])]
        notes = []
        coord_layers = paste or pads
        if not coord_layers and silk:
            coord_layers = silk
            notes.append("未单独找到钢网/焊盘层，使用丝印几何抓取坐标")
        if not silk:
            silk = paste or pads
            notes.append("未单独找到丝印层，OCR 将使用坐标层图形")

        components = components_from_layers(coord_layers, source="paste" if paste else "pads")
        if pads and paste:
            # 补充仅出现在 TP 层、且远离已有簇的焊盘
            extra = components_from_layers(pads, source="pads")
            seen = {(round(c.x, 2), round(c.y, 2)) for c in components}
            for c in extra:
                key = (round(c.x, 2), round(c.y, 2))
                if any(abs(c.x - x) < 0.8 and abs(c.y - y) < 0.8 for x, y in seen):
                    continue
                components.append(c)
                seen.add(key)
            components.sort(key=lambda c: (-c.y, c.x))
        components = merge_single_pad_pairs(components)
        components = drop_nested_components(components)
        components = peel_stray_from_soic_rows(components)
        components = merge_soic_rows(components)
        components = split_round_quads(components)
        if silk and not _is_radial_array(components):
            components.extend(electrolytic_bodies_from_silk(silk[0], components))
            components.sort(key=lambda c: (-c.y, c.x))

    hits = []
    if do_ocr and silk:
        for sl in silk:
            hits.extend(ocr_silk_layer(sl))
        if roi_ocr and components and silk:
            if _is_radial_array(components):
                notes.append("圆形阵列跳过逐元件 ROI，由几何位号覆盖无丝印灯珠")
            else:
                prelim = match_hits_to_components(components, hits, fill=False)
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
                if need:
                    if len(need) > 400:
                        notes.append(f"ROI OCR 补识别 {400}/{len(need)} 个未贴准元件")
                        need = need[:400]
                    else:
                        notes.append(f"ROI OCR 补识别 {len(need)} 个未贴准元件")
                    hits.extend(ocr_component_rois(silk[0], need, radius_mm=10.5, dpi=520))

    placements = match_hits_to_components(components, hits)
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
    )


def export_all(result: PipelineResult, out_dir: str | Path, stem: str = "export") -> dict[str, str]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = write_csv(result.placements, out_dir / f"{stem}.csv")
    xlsx_path = write_xlsx(result.placements, out_dir / f"{stem}.xlsx")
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
        "pdf": str(pdf_path),
        "stats": str(stats_path),
        "preview": str(preview_path),
    }
