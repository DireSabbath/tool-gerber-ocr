"""CLI for Yamaha CAD/BOM tables (WinForms HomeForm)."""
from __future__ import annotations

import json
from pathlib import Path

from .yamaha import (
    backup_directory,
    bom_cad_report,
    cad_bom_continue_prompt,
    merge_cad_bom,
    parse_table,
    precheck_bom,
    show_export_list,
    show_merge_result,
    simplify_bom,
    write_merged_csv,
    write_yamaha_bom,
    write_yamaha_cad,
    write_yamaha_fdx,
    yamaha_bom_lines,
    yamaha_cad_lines,
)


def run_table(
    *,
    op: str,
    src: str,
    bom: str = "",
    cad: str = "",
    out: str = ".",
    stem: str = "out",
    sep: str = ",",
    dash: str = "-",
) -> dict:
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    note = ""
    if op == "backup":
        dest = backup_directory(src)
        return {"op": op, "out": str(dest), "note": f"已备份到 {dest}"}
    if op == "simplify":
        rows = parse_table(src)
        check = precheck_bom(rows, sep=sep, dash=dash)
        if not check.get("ok"):
            note = cad_bom_continue_prompt(json.dumps(check, ensure_ascii=False))
        simple = simplify_bom(rows, sep=sep, dash=dash)
        path = write_yamaha_bom(simple, out_dir / f"{stem}_简化BOM.csv", sep=sep)
        text = show_export_list(None, "简化 BOM", yamaha_bom_lines(simple, sep=sep), extra=str(path))
        return {"op": op, "out": str(path), "rows": len(simple), "note": note, "text": text}
    if op == "yamaha-cad":
        rows = parse_table(cad or src)
        path = write_yamaha_cad(rows, out_dir / f"{stem}_yamahaCAD.csv")
        fdx = write_yamaha_fdx(rows, out_dir / f"{stem}_yamaha.fdx")
        text = show_export_list(None, "Yamaha CAD", yamaha_cad_lines(rows), extra=f"{path}\n{fdx}")
        return {"op": op, "out": str(path), "fdx": str(fdx), "text": text}
    if op == "yamaha-bom":
        rows = parse_table(bom or src)
        path = write_yamaha_bom(rows, out_dir / f"{stem}_yamahaBOM.csv", sep=sep)
        text = show_export_list(None, "Yamaha BOM", yamaha_bom_lines(rows, sep=sep), extra=str(path))
        return {"op": op, "out": str(path), "text": text}
    if op == "merge":
        cad_rows = parse_table(cad or src)
        bom_rows = parse_table(bom) if bom else []
        report = bom_cad_report(cad_rows, bom_rows, sep=sep, dash=dash)
        merged_rows = merge_cad_bom(cad_rows, bom_rows, sep=sep, dash=dash)
        path = write_merged_csv(merged_rows, out_dir / f"{stem}_合并.csv")
        extra = f"合并 {len(merged_rows)} \u884c\n{path}"
        text = show_merge_result(None, report, cad_rows, extra=extra)
        return {"op": op, "out": str(path), "rows": len(merged_rows), "text": text}
    raise ValueError(f"unknown table op {op}")
