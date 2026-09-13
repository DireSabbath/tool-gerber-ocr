"""CLI for GerView job pipelines (WinForms MainForm)."""
from __future__ import annotations

from pathlib import Path
import json
import math

from .job_ops import (
    align_cad_to_pads,
    align_to_pads,
    apply_board_entry,
    apply_cad_xform,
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
    infer_pitch_from_selected,
    insert_at,
    load_plc_ex,
    merge_cad_bom_files,
    measure_segment,
    open_job_archive,
    reverse_pad,
    rotate_align,
    save_job_archive,
    set_auto_origin,
    stamp_line,
    teach_any_angle,
    two_point_map,
    write_station_list,
    write_mes_wip,
    write_mes_job,
    write_feeder_setup,
    check_feeder_setup,
    stamp_skip,
    write_juki_csv,
    write_centroid_csv,
    write_panasonic_csv,
    write_fuji_csv,
    write_mycronic_csv,
    write_samsung_csv,
    write_siplace_csv,
    write_assembleon_csv,
    write_universal_csv,
    write_aoi_csv,
    write_spi_csv,
    write_fiducial_csv,
    write_badmark_csv,
    assign_nozzles,
    assign_heads,
    write_nozzle_setup,
    write_changeover,
    write_europlacer_csv,
    write_ipulse_csv,
    write_essemtec_csv,
    write_neoden_csv,
    write_autotronik_csv,
    write_quad_csv,
    write_charmhigh_csv,
    write_mirae_csv,
    write_lpkf_csv,
    write_openpnp_csv,
    write_novastar_csv,
    write_liteplacer_csv,
    write_manncorp_csv,
    write_eton_csv,
    write_qihe_csv,
    write_honde_csv,
    write_tm220_csv,
    write_aperture_csv,
    assign_feeders,
    assign_stations,
    assign_slots,
    origin_from_fiducials,
    stamp_polar_from_pads,
    apply_polarity,
    load_skip_list,
    apply_skip_list,
    assign_barcodes,
    check_kitting,
    write_kitting_list,
    import_pnp_table,
    load_inventory,
    apply_inventory,
    write_shortage_list,
    load_mes_ticket,
    apply_mes_ticket,
)
from .cad_cam import (
    apply_cad_nets,
    apply_cad_placements,
    parse_ipc2581,
    parse_ipc2581_nets,
    parse_odb_job,
    parse_odb_nets,
    parse_gencad,
    parse_gencad_nets,
    parse_gencad_pads,
    parse_idf,
    parse_idf_outline,
    parse_ipc2581_outline,
    stamp_board_box,
    parse_specctra,
    parse_specctra_pads,
    parse_ipc2581_layers,
    parse_pads_ascii,
    parse_pads_ascii_nets,
    parse_pads_ascii_pads,
    parse_gbrjob,
    files_from_gbrjob,
    apply_gbrjob_file_functions,
    parse_ipc2581_pads,
    parse_eagle_mnt,
    parse_eagle_brd,
    looks_like_eagle_brd,
    parse_orcad_max,
    parse_cadence,
    parse_kicad_pos,
    parse_kicad_pcb,
    looks_like_kicad_pcb,
    parse_kicad_nets,
    parse_zuken_fte,
    parse_altium_pnp,
    parse_easyeda_pnp,
    parse_easyeda,
    parse_easyeda_pads,
    parse_kicad_pads,
    parse_eagle_pads,
    parse_diptrace_pads,
    parse_idx,
    parse_expedition,
    parse_proteus_pnp,
    parse_diptrace_pnp,
    parse_pcad_ascii,
    parse_target3001,
    parse_pulsonix,
    parse_hyperlynx,
    parse_boardstation,
    parse_designspark_pnp,
    parse_geda_pcb,
    parse_geda_pads,
    parse_librepcb_pnp,
    parse_mentor_neu,
    parse_ipc2581_stackup,
    stamp_board_thickness,
    parse_ipc2581_panel,
    parse_odb_stephdr,
    find_odb_stephdr,
    apply_cad_panel,
)
from .odb import parse_odb_profile_box
from .netlist import apply_ipc356, parse_ipc356, write_ipc356
from .cam_ops import (
    apply_export_profile,
    apply_layer_roles,
    apply_side_visibility,
    check_coords,
    delete_flashes_in_boxes,
    f9_layers,
    map_layers,
    ensure_masks,
    import_pdf_overlay,
    independent_cluster,
    keep_named_merge,
    merge_visible_layers,
    parse_boxes,
    parse_rgb,
    remask_layer,
    rewrite_preview,
    rot180_named_layer,
    rot90_visible_layers,
    rotate_layers_about,
    scale_named_layer,
    set_layer_color,
    set_layer_visible,
    shift_named_layer,
    flip_named_layer,
    flip_visible_layers,
    xor_as_layer,
    append_parsed_layer,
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

    if action in (
        "extract-centers",
        "extract-same-size",
        "extract-bga",
        "extract-isolated",
        "extract-lamp",
        "extract-same-material",
        "extract-fiducials",
        "extract-badmarks",
        "extract-pad-recog",
    ):
        from .board_ops import (
            extract_bga_from_pads,
            extract_badmarks,
            extract_fiducials,
            extract_isolated,
            extract_lamp,
            extract_matching_size,
            extract_pad_centers,
            extract_pad_recog,
            extract_same_material,
            extract_same_size,
            filter_sample_pads,
            looks_like_sample_pad,
            pads_from_box_text,
        )
        from .pad_geom import pads_from_view_layers
        from .gerview import INCLUDE_SAMPLES, PRIM_TOL_MM

        pads = pads_from_box_text(kw.get("boxes") or "")
        outlines = None
        if kw.get("cache"):
            try:
                layers, _, _ = _load_cache(kw)
                cache_pads, cache_outlines = pads_from_view_layers(
                    layers, layer_name=str(kw.get("layer") or "")
                )
            except Exception:
                cache_pads, cache_outlines = [], None
            else:
                if action in (
                    "extract-pad-recog",
                    "extract-lamp",
                    "extract-isolated",
                    "extract-same-size",
                    "extract-same-material",
                ) and cache_pads:
                    pads, outlines = cache_pads, cache_outlines
                elif not pads and cache_pads:
                    pads, outlines = cache_pads, cache_outlines
        if not pads and action != "extract-pad-recog":
            idxs = selected if selected is not None else list(range(len(placements)))
            for i in idxs:
                if 0 <= i < len(placements):
                    pads.extend(list(placements[i].pads or ()))
        include = INCLUDE_SAMPLES
        vis = str(kw.get("visible") or "").strip()
        if vis in ("0", "false", "False", "off"):
            include = False
        elif vis in ("1", "true", "True", "on"):
            include = True
        if action == "extract-fiducials":
            include = True
        if outlines is not None and len(outlines) == len(pads):
            kept, kept_o = [], []
            for pad, poly in zip(pads, outlines):
                if include or not looks_like_sample_pad(pad):
                    kept.append(pad)
                    kept_o.append(poly)
            pads, outlines = kept, kept_o
        else:
            pads = filter_sample_pads(pads, include_samples=include)
            outlines = None
        tol = float(kw.get("pitch") or 0) or PRIM_TOL_MM
        if action == "extract-centers":
            rows = extract_pad_centers(pads)
        elif action == "extract-bga":
            rows = extract_bga_from_pads(pads)
        elif action == "extract-isolated":
            rows = extract_isolated(pads, outlines=outlines)
        elif action == "extract-lamp":
            rows = extract_lamp(pads, outlines=outlines)
        elif action == "extract-same-material":
            seed = None
            raw = str(kw.get("lib_value") or "")
            bits = [b.strip() for b in raw.replace(";", ",").split(",") if b.strip()]
            if len(bits) >= 2:
                try:
                    seed = (0.0, 0.0, float(bits[0]), float(bits[1]))
                except ValueError:
                    seed = None
            rows = extract_same_material(pads, seed, outlines=outlines)
        elif action == "extract-fiducials":
            rows = extract_fiducials(pads)
        elif action == "extract-badmarks":
            rows = extract_badmarks(pads)
        elif action == "extract-pad-recog":
            seed = None
            raw = str(kw.get("lib_value") or "")
            bits = [b.strip() for b in raw.replace(";", ",").split(",") if b.strip()]
            if len(bits) >= 2:
                try:
                    seed = (0.0, 0.0, float(bits[0]), float(bits[1]))
                except ValueError:
                    seed = None
            n = int(kw.get("count") or 0)
            template = pads_from_box_text(kw.get("seed_boxes") or "") or None
            rows = extract_pad_recog(
                pads, seed=seed, n=n, tol=tol or 0.001, outlines=outlines, template=template
            )
        else:
            seed = None
            raw = str(kw.get("lib_value") or "")
            bits = [b.strip() for b in raw.replace(";", ",").split(",") if b.strip()]
            if len(bits) >= 2:
                try:
                    seed = (0.0, 0.0, float(bits[0]), float(bits[1]))
                except ValueError:
                    seed = None
            n = int(kw.get("count") or 0)
            template = pads_from_box_text(kw.get("seed_boxes") or "") or None
            if n > 1:
                rows = extract_same_size(
                    pads, n, seed=seed, tol=tol or 0.001, outlines=outlines, template=template
                )
            else:
                rows = extract_matching_size(pads, seed, tol=tol, outlines=outlines)
        dump_plc(rows, dest)
        dest.with_suffix(".notes").write_text(
            "{0} n={1}\n".format(action, len(rows)), encoding="utf-8"
        )
        if action == "extract-bga" and rows:
            dest.with_suffix(".balls").write_text(
                "\n".join(p.refdes for p in rows[1:]) + "\n", encoding="utf-8"
            )
        return {"action": action, "count": len(rows), "out": str(dest)}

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
        p1, p2 = (pts[0], pts[1]), (pts[2], pts[3])
        placements = f9_align(placements, p1, p2)
        dump_plc(placements, dest)
        info = {"action": action, "count": len(placements), "out": str(dest)}
        if kw.get("cache"):
            layers, origin, ppm = _load_cache(kw)
            cam, origin = f9_layers(layers, origin, ppm, p1, p2)
            png = _preview_png(kw, dest)
            rewrite_preview(layers, origin, ppm, png, placements=placements)
            info.update(cam)
            info["png"] = str(png)
        return info

    if action == "rotate-align":
        pts = _floats(kw.get("points") or "", 4)
        if len(pts) < 4:
            raise SystemExit("rotate-align needs --points x1,y1,x2,y2")
        p1, p2 = (pts[0], pts[1]), (pts[2], pts[3])
        placements = rotate_align(placements, p1, p2)
        dump_plc(placements, dest)
        info = {"action": action, "count": len(placements), "out": str(dest)}
        if kw.get("cache"):
            layers, origin, ppm = _load_cache(kw)
            ang = -math.degrees(math.atan2(p2[1] - p1[1], p2[0] - p1[0]))
            cam = rotate_layers_about(layers, origin, ppm, p1, ang)
            png = _preview_png(kw, dest)
            rewrite_preview(layers, origin, ppm, png, placements=placements)
            info.update(cam)
            info["png"] = str(png)
        return info

    if action == "two-point":
        pts = _floats(kw.get("points") or "", 8)
        if len(pts) < 8:
            raise SystemExit("two-point needs --points sx1,sy1,sx2,sy2,dx1,dy1,dx2,dy2")
        placements = two_point_map(
            placements,
            (pts[0], pts[1]),
            (pts[2], pts[3]),
            (pts[4], pts[5]),
            (pts[6], pts[7]),
        )
        dump_plc(placements, dest)
        info = {"action": action, "count": len(placements), "out": str(dest)}
        if kw.get("cache"):
            layers, origin, ppm = _load_cache(kw)
            cam, origin = map_layers(
                layers,
                origin,
                ppm,
                (pts[0], pts[1]),
                (pts[2], pts[3]),
                (pts[4], pts[5]),
                (pts[6], pts[7]),
            )
            png = _preview_png(kw, dest)
            rewrite_preview(layers, origin, ppm, png, placements=placements)
            info.update(cam)
            info["png"] = str(png)
        return info

    if action == "front-back":
        pitch = float(kw.get("pitch") or 0) or None
        front, back = apply_front_back(placements, pitch)
        side = str(kw.get("side") or "T").upper()
        rows = back if side.startswith("B") else front
        dump_plc(rows, dest)
        return {"action": action, "front": len(front), "back": len(back), "out": str(dest)}

    if action == "infer-array":
        info = infer_pitch_from_selected(placements, selected)
        dest.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
        info.update({"action": action, "out": str(dest)})
        return info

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
        dest.with_suffix(".hits").write_text(",".join(str(i) for i in hits), encoding="utf-8")
        dest.with_suffix(".notes").write_text(
            "\u51e0\u4f55\u5339\u914d {0} \u4e2a\n".format(len(hits)), encoding="utf-8"
        )
        return {"action": action, "hits": hits, "out": str(dest)}

    if action == "insert":
        pts = _floats(kw.get("points") or "", 2)
        seed_p = placements[selected[0]] if selected else None
        new = insert_at(placements, pts[0] if pts else 0.0, pts[1] if len(pts) > 1 else 0.0, seed_p)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(new.refdes + "\n", encoding="utf-8")
        return {"action": action, "refdes": new.refdes, "count": len(placements), "out": str(dest)}

    if action in ("merge-cad-bom", "merge-cad"):
        rows, report = merge_cad_bom_files(
            placements,
            cad=kw.get("cad") or "",
            bom=kw.get("bom") or kw.get("input") or "",
            dest=dest,
            stem=kw.get("stem") or dest.stem,
        )
        dump_plc(rows, dest)
        cad_only = report.get("cad_only") or []
        bom_only = report.get("bom_only") or []
        note = "CAD={0} BOM={1} matched={2} CAD\u6709/BOM\u65e0={3} CAD\u65e0/BOM\u6709={4}".format(
            report.get("cad", report.get("count", len(rows))),
            report.get("bom", 0),
            report.get("matched", 0),
            len(cad_only),
            len(bom_only),
        )
        dest.with_suffix(".notes").write_text(note + "\n", encoding="utf-8")
        report["action"] = action
        report["out"] = str(dest)
        report["text"] = note
        return report

    if action == "fill-tiles":
        info = fill_from_tiles(placements)
        dump_plc(placements, dest)
        rows = info.get("rows") or []
        lines = ["index\tx\ty\tcount\tpitch_x\tpitch_y\tmark"]
        for row in rows:
            lines.append(
                "{index}\t{x:.4f}\t{y:.4f}\t{count}\t{pitch_x:.4f}\t{pitch_y:.4f}\t{mark}".format(**row)
            )
        dest.with_suffix(".tiles").write_text("\n".join(lines) + "\n", encoding="utf-8")
        note = "\u62fc\u5757 {0}".format(info["count"])
        if rows:
            note += " " + ",".join("{0}={1:.3f},{2:.3f}".format(r["mark"], r["x"], r["y"]) for r in rows if r.get("mark"))
        dest.with_suffix(".notes").write_text(note + "\n", encoding="utf-8")
        return {
            "action": action,
            "count": info["count"],
            "marks": info["marks"],
            "rows": rows,
            "out": str(dest),
            "tiles": str(dest.with_suffix(".tiles")),
            "notes": note,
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

    if action == "align-cad-pads":
        from .board_ops import pads_from_box_text
        from .pad_geom import pads_from_view_layers

        pads = pads_from_box_text(kw.get("boxes") or "")
        if not pads and kw.get("cache"):
            layers, _, _ = _load_cache(kw)
            pads, _out = pads_from_view_layers(layers, layer_name=str(kw.get("layer") or ""))
        n = align_cad_to_pads(placements, pads, selected)
        dump_plc(placements, dest)
        return {"action": action, "n": n, "out": str(dest)}

    if action == "cad-xform":
        n = apply_cad_xform(
            placements,
            deg=kw.get("deg") or 0,
            mx=kw.get("mx", 1),
            my=kw.get("my", 1),
            scale=kw.get("factor", 1),
        )
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("n={0}\n".format(n), encoding="utf-8")
        return {"action": action, "n": n, "out": str(dest)}

    if action == "teach-any":
        n = teach_any_angle(placements, selected)
        dump_plc(placements, dest)
        return {"action": action, "n": n, "out": str(dest)}

    if action == "invert-set":
        from .packages import invert_machine_settings

        n = 0
        for i, p in enumerate(placements):
            if selected is not None and i not in selected:
                continue
            invert_machine_settings(p)
            n += 1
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
        path = write_station_list(
            placements,
            dest.with_suffix(".xlsx"),
            program=kw.get("stem") or "",
            side=kw.get("side") or "T",
            machine=kw.get("line") or "",
        )
        return {"action": action, "out": str(path), "rows": len(placements), "machine": kw.get("line") or ""}

    if action == "archive-save":
        files = [p for p in str(kw.get("gerber") or "").split("|") if p]
        origin = _floats(kw.get("origin") or "0,0", 2) or [0, 0]
        path = save_job_archive(dest.with_suffix(".gjob"), files=files, placements=placements, origin_mm=(origin[0], origin[1] if len(origin) > 1 else 0))
        return {"action": action, "out": str(path)}

    if action == "archive-load":
        search = []
        inp = Path(kw.get("input") or plc or ".")
        search.append(inp.parent)
        gerber = str(kw.get("gerber") or "")
        for bit in gerber.split("|"):
            bit = bit.strip()
            if not bit:
                continue
            gp = Path(bit)
            search.append(gp if gp.is_dir() else gp.parent)
        data = open_job_archive(kw.get("input") or plc, search_dirs=search)
        dump_plc(data.get("placements") or [], dest)
        files = [str(f) for f in (data.get("files") or [])]
        dest.with_suffix(".files").write_text("\n".join(files) + "\n", encoding="utf-8")
        return {"action": action, "files": files, "missing": data.get("missing") or [], "out": str(dest), "origin": data.get("origin_mm")}

    if action == "origin":
        rows, origin = set_auto_origin(placements, selected=selected)
        dump_plc(rows, dest)
        return {"action": action, "origin": origin, "out": str(dest)}

    if action == "teach-check":
        from .teach import collect_teach_issues, teach_inspect_header, teach_inspect_row

        lines = [teach_inspect_header()]
        issues = collect_teach_issues(placements)
        if not issues:
            lines.append("\u5168\u90e8\u6838\u5bf9 OK")
        else:
            for n, item in enumerate(issues, start=1):
                idx, name, err, machine, mount = item
                lines.append(teach_inspect_row(n, idx, name, err, machine, mount))
        dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
        issue_lines = []
        for item in issues:
            idx, name, err, machine, mount = item
            issue_lines.append("\t".join([str(idx), str(name), str(err), str(machine), str(mount)]))
        dest.with_suffix(".issues").write_text("\n".join(issue_lines) + "\n", encoding="utf-8")
        return {"action": action, "issues": len(issues), "ok": not issues, "out": str(dest)}

    if action == "lib-list":
        from .library import lib_table_values, load_db

        which = kw.get("line") or "user"
        root = kw.get("lib_root") or None
        rows = load_db(which, root, fill_defaults=str(which).lower().startswith("common"))
        lines = []
        for i, p in enumerate(rows):
            lines.append("\t".join(lib_table_values(p, i)))
        text = "\n".join(lines)
        dest = Path(out) if out else Path("lib.txt")
        dest.write_text(text + "\n", encoding="utf-8")
        return {"action": action, "count": len(rows), "out": str(dest), "text": text}

    if action == "lib-import":
        from .library import load_db, part_from_fdx_row, save_db
        from .yamaha import parse_table, parse_yamaha_fdx

        which = kw.get("line") or "user"
        root = kw.get("lib_root") or None
        srcp = kw.get("input") or plc
        path = Path(srcp)
        if path.suffix.lower() == ".fdx":
            rows = parse_yamaha_fdx(path)
        else:
            rows = parse_table(path)
        parts = load_db(which, root)
        for row in rows:
            parts.append(part_from_fdx_row(row))
        destp = save_db(parts, which, root)
        return {"action": action, "count": len(parts), "out": str(destp)}

    if action == "lib-set":
        from .library import lib_table_values, set_lib_row

        which = kw.get("line") or "user"
        root = kw.get("lib_root") or None
        row = int(kw.get("lib_row") or 0)
        col = str(kw.get("lib_col") or "feeder")
        value = str(kw.get("lib_value") or "")
        part = set_lib_row(which, row, col, value, root)
        dest.write_text("\t".join(lib_table_values(part, row)) + "\n", encoding="utf-8")
        return {"action": action, "row": row, "col": col, "out": str(dest), "name": part.name}

    if action == "copy-and-set":
        from .library import copy_and_set_many

        which = kw.get("line") or "user"
        root = kw.get("lib_root") or None
        n, dbp = copy_and_set_many(placements, which, root, selected)
        dump_plc(placements, dest)
        return {"action": action, "count": n, "out": str(dest), "db": str(dbp)}

    if action == "apply-lib":
        from .library import apply_lib_to_selected

        which = kw.get("line") or "user"
        root = kw.get("lib_root") or None
        n, name = apply_lib_to_selected(
            placements,
            which,
            root,
            selected,
            row=int(kw.get("lib_row") or 0),
            name=str(kw.get("lib_value") or ""),
        )
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("{0} {1}\n".format(n, name), encoding="utf-8")
        return {"action": action, "count": n, "name": name, "out": str(dest)}

    if action == "feeder-list":
        from .library import load_feeder_types, load_part_kinds

        root = kw.get("lib_root") or None
        feeders = load_feeder_types(root)
        kinds = load_part_kinds(root)
        dest.write_text("\n".join(feeders) + "\n", encoding="utf-8")
        dest.with_suffix(".kinds").write_text("\n".join(kinds) + "\n", encoding="utf-8")
        return {"action": action, "feeders": list(feeders), "kinds": list(kinds), "out": str(dest)}

    if action == "feeder-add":
        from .library import add_feeder_type

        root = kw.get("lib_root") or None
        names = add_feeder_type(kw.get("lib_value") or "", root)
        dest.write_text("\n".join(names) + "\n", encoding="utf-8")
        return {"action": action, "feeders": list(names), "out": str(dest)}

    if action == "nozzle-list":
        from .library import load_nozzle_types

        root = kw.get("lib_root") or None
        names = load_nozzle_types(root)
        dest.write_text("\n".join(names) + "\n", encoding="utf-8")
        return {"action": action, "nozzles": list(names), "out": str(dest)}

    if action == "feeder-remove":
        from .library import remove_feeder_type

        root = kw.get("lib_root") or None
        names = remove_feeder_type(kw.get("lib_value") or "", root)
        dest.write_text("\n".join(names) + "\n", encoding="utf-8")
        return {"action": action, "feeders": list(names), "out": str(dest)}

    if action == "dwg-prep":
        from .dxf_io import convert_dwg, find_dwg_sidecar

        src = Path(kw.get("input") or plc or "")
        try:
            resolved = convert_dwg(src)
            payload = {
                "action": action,
                "ok": True,
                "dxf": str(resolved),
                "sidecar": str(find_dwg_sidecar(src) or ""),
            }
        except Exception as exc:
            payload = {"action": action, "ok": False, "error": str(exc), "dxf": ""}
        dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["out"] = str(dest)
        return payload

    if action == "layer-offset":
        layers, origin, ppm = _load_cache(kw)
        info = shift_named_layer(
            layers,
            kw.get("layer") or "",
            float(kw.get("dx") or 0),
            float(kw.get("dy") or 0),
            origin,
            ppm,
        )
        png = _preview_png(kw, dest)
        rewrite_preview(layers, origin, ppm, png, placements=placements)
        info.update({"action": action, "out": str(png)})
        return info

    if action == "layer-flip":
        layers, origin, ppm = _load_cache(kw)
        info = flip_named_layer(
            layers,
            kw.get("layer") or "",
            origin,
            ppm,
            axis=kw.get("axis") or kw.get("line") or "x",
        )
        png = _preview_png(kw, dest)
        rewrite_preview(layers, origin, ppm, png, placements=placements)
        info.update({"action": action, "out": str(png)})
        return info

    if action == "layer-rot180":
        layers, origin, ppm = _load_cache(kw)
        info = rot180_named_layer(layers, kw.get("layer") or "", origin, ppm)
        png = _preview_png(kw, dest)
        rewrite_preview(layers, origin, ppm, png, placements=placements)
        info.update({"action": action, "out": str(png)})
        return info

    if action == "layer-rot90":
        layers, origin, ppm = _load_cache(kw)
        info = rot90_visible_layers(layers, origin, ppm)
        png = _preview_png(kw, dest)
        rewrite_preview(layers, origin, ppm, png, placements=placements)
        info.update({"action": action, "out": str(png)})
        return info

    if action == "layer-flip-vis":
        layers, origin, ppm = _load_cache(kw)
        info = flip_visible_layers(
            layers,
            origin,
            ppm,
            axis=kw.get("axis") or kw.get("line") or "x",
        )
        png = _preview_png(kw, dest)
        rewrite_preview(layers, origin, ppm, png, placements=placements)
        info.update({"action": action, "out": str(png)})
        return info

    if action == "layer-scale":
        layers, origin, ppm = _load_cache(kw)
        scale = float(kw.get("dx") or 0) or 1.0
        info = scale_named_layer(layers, kw.get("layer") or "", origin, ppm, scale=scale)
        png = _preview_png(kw, dest)
        rewrite_preview(layers, origin, ppm, png, placements=placements)
        info.update({"action": action, "out": str(png)})
        return info

    if action == "xor":
        layers, origin, ppm = _load_cache(kw)
        info = xor_as_layer(layers, origin, ppm)
        png = _preview_png(kw, dest)
        meta = rewrite_preview(layers, origin, ppm, png, placements=placements)
        info.update({"action": action, "out": str(png), "ppm": ppm})
        info["layer_rows"] = meta.get("layers")
        return info

    if action == "delete-graphic":
        layers, origin, ppm = _load_cache(kw)
        boxes = parse_boxes(kw.get("boxes") or "")
        info = delete_flashes_in_boxes(layers, boxes, layer_name=kw.get("layer") or "")
        for layer in layers:
            if layer.name in (info.get("layers") or []) and getattr(layer, "parsed", None) is not None:
                remask_layer(layer, origin, ppm)
        png = _preview_png(kw, dest)
        rewrite_preview(layers, origin, ppm, png, placements=placements)
        info.update({"action": action, "out": str(png)})
        return info

    if action == "layer-merge":
        layers, origin, ppm = _load_cache(kw)
        ensure_masks(layers, origin, ppm)
        info = merge_visible_layers(layers, origin, ppm)
        png = _preview_png(kw, dest)
        rewrite_preview(layers, origin, ppm, png, placements=placements)
        info.update({"action": action, "out": str(png)})
        return info

    if action == "set-color":
        layers, origin, ppm = _load_cache(kw)
        rgb = parse_rgb(kw.get("rgb") or kw.get("color") or "255,0,0")
        info = set_layer_color(layers, kw.get("layer") or "", rgb)
        png = _preview_png(kw, dest)
        rewrite_preview(layers, origin, ppm, png, placements=placements)
        info.update({"action": action, "out": str(png)})
        return info

    if action == "set-visible":
        layers, origin, ppm = _load_cache(kw)
        raw = str(kw.get("visible") or "").strip().lower()
        vis = None
        if raw in ("0", "false", "off", "no"):
            vis = False
        elif raw in ("1", "true", "on", "yes"):
            vis = True
        info = set_layer_visible(layers, kw.get("layer") or "", vis)
        png = _preview_png(kw, dest)
        rewrite_preview(layers, origin, ppm, png, placements=placements)
        info.update({"action": action, "out": str(png)})
        return info

    if action == "side-view":
        layers, origin, ppm = _load_cache(kw)
        apply_side_visibility(layers, kw.get("side") or "T")
        ensure_masks(layers, origin, ppm)
        png = _preview_png(kw, dest)
        rewrite_preview(layers, origin, ppm, png, placements=placements)
        return {"action": action, "out": str(png), "side": kw.get("side") or "T"}

    if action == "import-pdf":
        layers, origin, ppm = _load_cache(kw)
        info = import_pdf_overlay(layers, kw.get("input") or plc, origin, ppm)
        png = _preview_png(kw, dest)
        rewrite_preview(layers, origin, ppm, png, placements=placements)
        info.update({"action": action, "out": str(png)})
        return info

    if action == "pdf-info":
        from .view_layers import pdf_info

        info = pdf_info(kw.get("input") or plc)
        dest.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "check-coords":
        table = kw.get("input") or kw.get("bom") or ""
        report = check_coords(placements, table)
        dump_plc(placements, dest)
        note = "matched={0} missing={1} delta={2}".format(
            report.get("matched", 0),
            report.get("missing", 0),
            len(report.get("delta") or []),
        )
        dest.with_suffix(".notes").write_text(note + "\n", encoding="utf-8")
        report["action"] = action
        report["out"] = str(dest)
        report["text"] = note
        return report

    if action in ("yamaha-cad", "yamaha-bom", "yamaha-export"):
        from .job_ops import yamaha_export_files

        folder = dest.parent if dest.suffix else dest
        files = yamaha_export_files(
            placements,
            folder,
            stem=kw.get("stem") or dest.stem or "out",
            which=action,
        )
        dump_plc(placements, dest if dest.suffix else folder / "yamaha.plc")
        files["action"] = action
        files["out"] = str(dest)
        dest.with_suffix(".notes").write_text(
            " ".join("{0}={1}".format(k, v) for k, v in files.items() if k not in ("action", "out")) + "\n",
            encoding="utf-8",
        )
        return files

    if action == "independent":
        layers, origin, ppm = _load_cache(kw)
        side = kw.get("side") or "T"
        clustered = independent_cluster(layers, side)
        rows = keep_named_merge(placements, clustered)
        other = "B" if str(side).upper().startswith("T") else "T"
        other_c = independent_cluster(layers, other)
        if other_c:
            rows = keep_named_merge(rows, other_c)
        dump_plc(rows, dest)
        notes = [
            "\u72ec\u7acb\u8bc6\u522b \u9762{0} \u805a\u7c7b{1} \u5408\u8ba1{2}".format(
                side, len(clustered), len(rows)
            )
        ]
        if other_c:
            notes.append("\u9762{0} \u805a\u7c7b{1}".format(other, len(other_c)))
        dest.with_suffix(".notes").write_text(" | ".join(notes) + "\n", encoding="utf-8")
        png = kw.get("png") or ""
        if png:
            _patch_meta_notes(png, notes)
        return {
            "action": action,
            "count": len(rows),
            "clustered": len(clustered),
            "other": len(other_c),
            "notes": notes,
            "out": str(dest),
        }

    if action == "export-profile":
        info = apply_export_profile(placements)
        dump_plc(placements, dest)
        info.update({"action": action, "out": str(dest)})
        return info

    if action == "mes-wip":
        from .gerview import MES_MACHINES, MES_SIDES, extra_get

        machine = str(kw.get("line") or MES_MACHINES[0]).strip() or MES_MACHINES[0]
        if machine not in MES_MACHINES:
            machine = MES_MACHINES[0]
        side = str(kw.get("side") or "T").upper()
        if side not in MES_SIDES:
            side = "T"
        program = str(kw.get("stem") or "")
        groups: dict[str, int] = {}
        for p in placements:
            key = extra_get(p, "station", "feeder") or p.material or p.part or p.refdes or "-"
            groups[key] = groups.get(key, 0) + 1
        stations = []
        for i, (key, qty) in enumerate(groups.items(), start=1):
            stations.append(
                {"station": i, "feeder": key, "qty": qty, "machine": machine, "side": side}
            )
        payload = {
            "action": action,
            "machine": machine,
            "program": program,
            "machines": list(MES_MACHINES),
            "sides": list(MES_SIDES),
            "side": side,
            "count": len(placements),
            "groups": groups,
            "stations": stations,
            "out": str(dest),
        }
        dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        xlsx = dest.with_suffix(".xlsx")
        write_mes_wip(placements, xlsx, machine=machine, side=side, program=program)
        payload["xlsx"] = str(xlsx)
        dest.with_suffix(".notes").write_text(
            "{0} {1} xlsx={2}\n".format(machine, side, xlsx), encoding="utf-8"
        )
        return payload

    if action == "mes-job":
        from .gerview import MES_JOB_STATUS, MES_MACHINES, MES_SIDES, extra_get

        machine = str(kw.get("line") or MES_MACHINES[0]).strip() or MES_MACHINES[0]
        if machine not in MES_MACHINES:
            machine = MES_MACHINES[0]
        side = str(kw.get("side") or "T").upper()
        if side not in MES_SIDES:
            side = "T"
        program = str(kw.get("stem") or "")
        job_no = str(kw.get("lib_value") or program or "JOB1")
        status = str(kw.get("color") or MES_JOB_STATUS) or MES_JOB_STATUS
        groups: dict[str, int] = {}
        for p in placements:
            key = extra_get(p, "station", "feeder") or p.material or p.part or p.refdes or "-"
            groups[key] = groups.get(key, 0) + 1
        payload = {
            "action": action,
            "machine": machine,
            "program": program,
            "job_no": job_no,
            "status": status,
            "side": side,
            "count": len(placements),
            "groups": groups,
            "out": str(dest),
        }
        dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        xlsx = dest.with_suffix(".xlsx")
        write_mes_job(
            placements,
            xlsx,
            machine=machine,
            side=side,
            program=program,
            job_no=job_no,
            status=status,
        )
        payload["xlsx"] = str(xlsx)
        dest.with_suffix(".notes").write_text(
            "{0} {1} {2} xlsx={3}\n".format(job_no, status, machine, xlsx), encoding="utf-8"
        )
        return payload

    if action == "mes-import":
        srcp = Path(kw.get("input") or plc)
        ticket = load_mes_ticket(srcp)
        n = apply_mes_ticket(placements, ticket)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} job={1}\n".format(n, ticket.get("job_no") or ticket.get("program") or ""),
            encoding="utf-8",
        )
        info = {"action": action, "out": str(dest), "matched": n}
        info.update({k: ticket.get(k) or "" for k in ("machine", "program", "job_no", "status", "side")})
        return info

    if action == "simplify-bom":
        from .yamaha import parse_table, simplify_bom, write_yamaha_bom

        srcp = Path(kw.get("input") or kw.get("bom") or plc or "")
        rows = parse_table(srcp)
        simple = simplify_bom(rows)
        stem = str(kw.get("stem") or dest.stem or "bom") or "bom"
        csvp = write_yamaha_bom(rows, dest.parent / "{0}_simpleBOM.csv".format(stem))
        dest.with_suffix(".notes").write_text(
            "groups={0} out={1}\n".format(len(simple), csvp), encoding="utf-8"
        )
        return {
            "action": action,
            "count": len(simple),
            "out": str(csvp),
            "groups": len(simple),
        }

    if action == "backup-dir":
        from .yamaha import backup_directory

        srcp = Path(kw.get("input") or plc or "")
        dest_root = dest.parent if dest.suffix else dest
        path = backup_directory(srcp, dest_root)
        payload = {"action": action, "out": str(path), "src": str(srcp)}
        dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return payload

    if action == "feeder-setup":
        path = write_feeder_setup(
            placements,
            dest.with_suffix(".xlsx"),
            program=kw.get("stem") or "",
            side=kw.get("side") or "T",
            machine=kw.get("line") or "",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path), "xlsx": str(path)}

    if action == "feeder-check":
        report = check_feeder_setup(placements)
        dest.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        dest.with_suffix(".notes").write_text(
            "ok={0} stations={1} issues={2}\n".format(
                report.get("ok"), report.get("stations"), len(report.get("issues") or [])
            ),
            encoding="utf-8",
        )
        report["action"] = action
        report["out"] = str(dest)
        return report

    if action == "precheck-bom":
        from .yamaha import parse_table, precheck_bom

        srcp = Path(kw.get("input") or kw.get("bom") or plc or "")
        report = precheck_bom(parse_table(srcp))
        report["action"] = action
        dest.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        dest.with_suffix(".notes").write_text(
            "ok={0} dup={1} mismatch={2}\n".format(
                report.get("ok"),
                len(report.get("duplicates") or []),
                len(report.get("mismatch") or []),
            ),
            encoding="utf-8",
        )
        report["out"] = str(dest)
        return report

    if action == "ysup-export":
        from .yamaha import write_ysup_program

        back = str(kw.get("side") or "T").upper().startswith("B")
        path = write_ysup_program(
            placements,
            dest if dest.suffix else dest.with_suffix(".ysup"),
            machine=kw.get("line") or "",
            back=back,
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path), "count": len(placements)}

    if action == "siemens-group":
        from .yamaha import write_siemens_group
        from .gerview import SIEMENS_GROUP

        path = write_siemens_group(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            group=kw.get("lib_value") or SIEMENS_GROUP,
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "mes-report":
        from .job_ops import write_mes_report

        placed = None
        try:
            placed = int(float(kw.get("nx") or 0)) or None
        except (TypeError, ValueError):
            placed = None
        xlsx = dest.with_suffix(".xlsx")
        path = write_mes_report(
            placements,
            xlsx,
            machine=kw.get("line") or "",
            side=kw.get("side") or "T",
            program=kw.get("stem") or "",
            placed=placed,
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path), "xlsx": str(path)}

    if action == "db-save":
        from .archive import job_db_path, save_job_db

        db = job_db_path(kw.get("input") or dest)
        info = save_job_db(
            db,
            placements,
            name=kw.get("stem") or dest.stem,
            side=kw.get("side") or "T",
            machine=kw.get("line") or "",
            program=kw.get("stem") or "",
        )
        dest.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
        dest.with_suffix(".notes").write_text("id={0}\n".format(info["id"]), encoding="utf-8")
        info["action"] = action
        return info

    if action == "db-list":
        from .archive import job_db_path, list_job_db

        db = job_db_path(kw.get("input") or dest)
        rows = list_job_db(db)
        lines = ["id\tname\tside\tmachine\tcount\tcreated"]
        for row in rows:
            lines.append(
                "{id}\t{name}\t{side}\t{machine}\t{count}\t{created}".format(**row)
            )
        dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return {"action": action, "count": len(rows), "out": str(dest), "db": str(db)}

    if action == "db-load":
        from .archive import job_db_path, load_job_db

        db = job_db_path(kw.get("input") or dest)
        data = load_job_db(db, int(kw.get("lib_row") or 0))
        dump_plc(data["placements"], dest)
        dest.with_suffix(".notes").write_text("n={0}\n".format(len(data["placements"])), encoding="utf-8")
        return {"action": action, "count": len(data["placements"]), "out": str(dest), "files": data.get("files") or []}

    if action == "skip" or action == "unskip":
        n = stamp_skip(placements, selected, skip=(action == "skip"))
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("n={0}\n".format(n), encoding="utf-8")
        return {"action": action, "n": n, "out": str(dest)}

    if action == "juki-export":
        path = write_juki_csv(placements, dest if dest.suffix else dest.with_suffix(".csv"))
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path), "count": len(placements)}

    if action == "centroid-export":
        path = write_centroid_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "panasonic-export":
        path = write_panasonic_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "fuji-export":
        path = write_fuji_csv(placements, dest if dest.suffix else dest.with_suffix(".csv"))
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "mycronic-export":
        path = write_mycronic_csv(placements, dest if dest.suffix else dest.with_suffix(".csv"))
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "samsung-export":
        path = write_samsung_csv(placements, dest if dest.suffix else dest.with_suffix(".csv"))
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "siplace-export":
        path = write_siplace_csv(placements, dest if dest.suffix else dest.with_suffix(".csv"))
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "assembleon-export":
        path = write_assembleon_csv(placements, dest if dest.suffix else dest.with_suffix(".csv"))
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "universal-export":
        path = write_universal_csv(placements, dest if dest.suffix else dest.with_suffix(".csv"))
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "aoi-export":
        path = write_aoi_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "ipc356-import":
        recs = parse_ipc356(kw.get("input") or plc)
        info = apply_ipc356(placements, recs)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("matched={0}\n".format(info["matched"]), encoding="utf-8")
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "ipc356-export":
        path = write_ipc356(placements, dest if dest.suffix else dest.with_suffix(".356"))
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "ipc2581-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_ipc2581(srcp)
        placements, info = apply_cad_placements(placements, imported)
        nets = parse_ipc2581_nets(srcp)
        if nets:
            info["nets"] = apply_cad_nets(placements, nets).get("matched", 0)
        box = parse_ipc2581_outline(srcp)
        if box:
            stamp_board_box(placements, box)
            info["board_w"] = round(box[2] - box[0], 4)
            info["board_h"] = round(box[3] - box[1], 4)
        thick = parse_ipc2581_stackup(srcp)
        if thick:
            stamp_board_thickness(placements, thick)
            info["board_t"] = thick
        panel = parse_ipc2581_panel(srcp)
        if panel:
            placements, pan = apply_cad_panel(placements, panel)
            info.update(pan)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "odb-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_odb_job(srcp)
        placements, info = apply_cad_placements(placements, imported)
        nets = parse_odb_nets(srcp)
        if nets:
            info["nets"] = apply_cad_nets(placements, nets).get("matched", 0)
        box = parse_odb_profile_box(srcp)
        if box:
            stamp_board_box(placements, box)
            info["board_w"] = round(box[2] - box[0], 4)
            info["board_h"] = round(box[3] - box[1], 4)
        hdr = find_odb_stephdr(srcp)
        if hdr is not None:
            placements, pan = apply_cad_panel(placements, parse_odb_stephdr(hdr))
            info.update(pan)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "kitting":
        n = assign_barcodes(placements, program=kw.get("stem") or "")
        path = write_kitting_list(
            placements,
            dest.with_suffix(".xlsx"),
            program=kw.get("stem") or "",
            side=kw.get("side") or "T",
            machine=kw.get("line") or "",
        )
        dump_plc(placements, dest.with_suffix(".plc"))
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {
            "action": action,
            "out": str(path),
            "xlsx": str(path),
            "plc": str(dest.with_suffix(".plc")),
            "barcodes": n,
        }

    if action == "kitting-check":
        assign_barcodes(placements, program=kw.get("stem") or "")
        inv = None
        srcp = Path(kw.get("input") or "")
        if srcp.is_file():
            inv = load_inventory(srcp)
            apply_inventory(placements, inv)
        report = check_kitting(placements, inventory=inv)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "ok={0} groups={1} issues={2} shortages={3}\n".format(
                report.get("ok"),
                report.get("groups"),
                len(report.get("issues") or []),
                len(report.get("shortages") or []),
            ),
            encoding="utf-8",
        )
        report["action"] = action
        report["out"] = str(dest)
        return report

    if action == "stock-import":
        srcp = Path(kw.get("input") or plc)
        inv = load_inventory(srcp)
        n = apply_inventory(placements, inv)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("matched={0} stock={1}\n".format(n, len(inv)), encoding="utf-8")
        return {"action": action, "out": str(dest), "matched": n, "stock": len(inv)}

    if action == "shortage":
        inv = None
        srcp = Path(kw.get("input") or "")
        if srcp.is_file():
            inv = load_inventory(srcp)
            apply_inventory(placements, inv)
        path = write_shortage_list(
            placements,
            dest.with_suffix(".xlsx"),
            inventory=inv,
            program=kw.get("stem") or "",
        )
        dump_plc(placements, dest.with_suffix(".plc"))
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path), "xlsx": str(path)}

    if action == "odb-pads":
        from .odb import gerber_from_odb_features, gerbers_from_odb_job
        from .match import match_hits_to_components
        from .pads import components_from_layers

        srcp = Path(kw.get("input") or plc)
        gs = gerbers_from_odb_job(srcp) if srcp.is_dir() else {str(srcp): gerber_from_odb_features(srcp)}
        comps = components_from_layers(list(gs.values()), source="odb")
        rows = match_hits_to_components(comps, [])
        dump_plc(rows, dest)
        dest.with_suffix(".notes").write_text("count={0} layers={1}\n".format(len(rows), len(gs)), encoding="utf-8")
        return {"action": action, "out": str(dest), "count": len(rows), "layers": len(gs)}

    if action == "ipc2581-layers":
        srcp = Path(kw.get("input") or plc)
        specs = parse_ipc2581_layers(srcp)
        n = 0
        if kw.get("cache"):
            layers, origin, ppm = _load_cache(kw)
            n = apply_layer_roles(layers, specs)
            from .winforms_preview import write_job_cache

            write_job_cache(kw.get("cache"), layers, origin, ppm)
        dest.write_text(json.dumps(specs, ensure_ascii=False, indent=2), encoding="utf-8")
        dest.with_suffix(".notes").write_text("layers={0} applied={1}\n".format(len(specs), n), encoding="utf-8")
        return {"action": action, "out": str(dest), "layers": len(specs), "applied": n}

    if action == "pnp-import":
        srcp = Path(kw.get("input") or kw.get("cad") or plc)
        placements, info = import_pnp_table(placements, srcp)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "gencad-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_gencad(srcp)
        placements, info = apply_cad_placements(placements, imported)
        nets = parse_gencad_nets(srcp)
        if nets:
            info["nets"] = apply_cad_nets(placements, nets).get("matched", 0)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "idf-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_idf(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "dsn-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_specctra(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "pads-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_pads_ascii(srcp)
        placements, info = apply_cad_placements(placements, imported)
        nets = parse_pads_ascii_nets(srcp)
        if nets:
            info["nets"] = apply_cad_nets(placements, nets).get("matched", 0)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "gbrjob-apply":
        srcp = Path(kw.get("input") or plc)
        specs = parse_gbrjob(srcp)
        n = 0
        if kw.get("cache"):
            layers, origin, ppm = _load_cache(kw)
            n = apply_layer_roles(layers, specs)
            parsed = {}
            for la in layers or []:
                g = getattr(la, "parsed", None)
                pth = getattr(la, "path", None) or getattr(la, "name", "")
                if g is not None and pth:
                    parsed[str(pth)] = g
            if parsed:
                apply_gbrjob_file_functions(parsed, specs)
            from .winforms_preview import write_job_cache

            write_job_cache(kw.get("cache"), layers, origin, ppm)
        dest.write_text(json.dumps(specs, ensure_ascii=False, indent=2), encoding="utf-8")
        dest.with_suffix(".notes").write_text("layers={0} applied={1}\n".format(len(specs), n), encoding="utf-8")
        return {"action": action, "out": str(dest), "layers": len(specs), "applied": n}

    if action == "ipc2581-pads":
        from .match import match_hits_to_components
        from .pads import components_from_layers

        srcp = Path(kw.get("input") or plc)
        g = parse_ipc2581_pads(srcp)
        comps = components_from_layers([g], source="ipc2581")
        rows = match_hits_to_components(comps, [])
        dump_plc(rows, dest)
        dest.with_suffix(".notes").write_text("count={0}\n".format(len(rows)), encoding="utf-8")
        return {"action": action, "out": str(dest), "count": len(rows)}

    if action == "eagle-import":
        srcp = Path(kw.get("input") or plc)
        peek = (
            srcp.read_text(encoding="utf-8", errors="replace")[:262144] if srcp.is_file() else ""
        )
        if srcp.suffix.lower() == ".brd" or looks_like_eagle_brd(peek):
            imported = parse_eagle_brd(srcp)
        else:
            imported = parse_eagle_mnt(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "cadence-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_cadence(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "orcad-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_orcad_max(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "ipc2581-panel":
        srcp = Path(kw.get("input") or plc)
        spec = parse_ipc2581_panel(srcp)
        placements, info = apply_cad_panel(placements, spec)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("copies={0}\n".format(info.get("copies")), encoding="utf-8")
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "odb-panel":
        srcp = Path(kw.get("input") or plc)
        hdr = find_odb_stephdr(srcp) or srcp
        spec = parse_odb_stephdr(hdr)
        placements, info = apply_cad_panel(placements, spec)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("copies={0}\n".format(info.get("copies")), encoding="utf-8")
        info["action"] = action
        info["out"] = str(dest)
        return info


    if action == "assign-nozzle":
        n = assign_nozzles(placements)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("assigned={0}\n".format(n), encoding="utf-8")
        return {"action": action, "out": str(dest), "assigned": n}

    if action == "nozzle-setup":
        n = assign_nozzles(placements)
        path = write_nozzle_setup(
            placements,
            dest.with_suffix(".xlsx"),
            program=kw.get("stem") or "",
            side=kw.get("side") or "T",
            machine=kw.get("line") or "",
        )
        dump_plc(placements, dest.with_suffix(".plc"))
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {
            "action": action,
            "out": str(path),
            "xlsx": str(path),
            "plc": str(dest.with_suffix(".plc")),
            "assigned": n,
        }

    if action == "spi-export":
        path = write_spi_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "kicad-import":
        srcp = Path(kw.get("input") or plc)
        info = {"matched": 0, "added": 0}
        suf = srcp.suffix.lower()
        if suf == ".net":
            nets = parse_kicad_nets(srcp)
            info.update(apply_cad_nets(placements, nets))
        else:
            peek = (
                srcp.read_text(encoding="utf-8", errors="replace")[:8192] if srcp.is_file() else ""
            )
            if suf in {".kicad_pcb", ".kicad_mod"} or looks_like_kicad_pcb(peek):
                imported = parse_kicad_pcb(srcp)
            else:
                imported = parse_kicad_pos(srcp)
            placements, info = apply_cad_placements(placements, imported)
            netp = srcp.with_suffix(".net")
            if netp.is_file():
                info["nets"] = apply_cad_nets(placements, parse_kicad_nets(netp)).get("matched", 0)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added", 0)),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "zuken-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_zuken_fte(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "fiducial-export":
        path = write_fiducial_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "badmark-export":
        path = write_badmark_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "skip-import":
        srcp = Path(kw.get("input") or plc)
        refs = load_skip_list(srcp)
        n = apply_skip_list(placements, refs)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("n={0} refs={1}\n".format(n, len(refs)), encoding="utf-8")
        return {"action": action, "n": n, "refs": len(refs), "out": str(dest)}

    if action == "assign-head":
        n = assign_heads(placements)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("assigned={0}\n".format(n), encoding="utf-8")
        return {"action": action, "out": str(dest), "assigned": n}

    if action == "altium-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_altium_pnp(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "easyeda-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_easyeda(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "expedition-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_expedition(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "proteus-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_proteus_pnp(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "changeover":
        path = write_changeover(
            placements,
            dest.with_suffix(".xlsx"),
            program=kw.get("stem") or "",
            side=kw.get("side") or "T",
            machine=kw.get("line") or "",
        )
        dump_plc(placements, dest.with_suffix(".plc"))
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path), "xlsx": str(path)}

    if action == "assign-height":
        info = apply_export_profile(placements)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("height={0}\n".format(info.get("height")), encoding="utf-8")
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "assign-feeder":
        n = assign_feeders(placements)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("assigned={0}\n".format(n), encoding="utf-8")
        return {"action": action, "out": str(dest), "assigned": n}

    if action == "europlacer-export":
        path = write_europlacer_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "diptrace-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_diptrace_pnp(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "pcad-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_pcad_ascii(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "optimize-path":
        from .gerview import optimize_path

        n = optimize_path(placements)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("n={0}\n".format(n), encoding="utf-8")
        return {"action": action, "out": str(dest), "assigned": n}

    if action == "ipulse-export":
        path = write_ipulse_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "essemtec-export":
        path = write_essemtec_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "neoden-export":
        path = write_neoden_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "assign-station":
        n = assign_stations(placements)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("assigned={0}\n".format(n), encoding="utf-8")
        return {"action": action, "out": str(dest), "assigned": n}

    if action == "fiducial-origin":
        rows, origin = origin_from_fiducials(placements)
        dump_plc(rows, dest)
        dest.with_suffix(".notes").write_text(
            "origin={0},{1}\n".format(origin[0], origin[1]), encoding="utf-8"
        )
        return {"action": action, "out": str(dest), "origin": origin}

    if action == "polar-from-pads":
        n = stamp_polar_from_pads(placements)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("n={0}\n".format(n), encoding="utf-8")
        return {"action": action, "out": str(dest), "assigned": n}

    if action == "target-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_target3001(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "pulsonix-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_pulsonix(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "hyperlynx-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_hyperlynx(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "autotronik-export":
        path = write_autotronik_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "quad-export":
        path = write_quad_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "assign-slot":
        n = assign_slots(placements)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("assigned={0}\n".format(n), encoding="utf-8")
        return {"action": action, "out": str(dest), "assigned": n}

    if action == "apply-polarity":
        n = apply_polarity(placements, where=kw.get("line") or "")
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("n={0}\n".format(n), encoding="utf-8")
        return {"action": action, "out": str(dest), "assigned": n}

    if action == "boardstation-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_boardstation(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "charmhigh-export":
        path = write_charmhigh_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "mirae-export":
        path = write_mirae_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "lpkf-export":
        path = write_lpkf_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "designspark-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_designspark_pnp(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "geda-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_geda_pcb(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "openpnp-export":
        path = write_openpnp_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "librepcb-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_librepcb_pnp(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "mentor-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_mentor_neu(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "novastar-export":
        path = write_novastar_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "liteplacer-export":
        path = write_liteplacer_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "idx-import":
        srcp = Path(kw.get("input") or plc)
        imported = parse_idx(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text(
            "matched={0} added={1}\n".format(info.get("matched"), info.get("added")),
            encoding="utf-8",
        )
        info["action"] = action
        info["out"] = str(dest)
        return info

    if action == "manncorp-export":
        path = write_manncorp_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "eton-export":
        path = write_eton_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "qihe-export":
        path = write_qihe_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "idf-outline":
        srcp = Path(kw.get("input") or plc)
        g = parse_idf_outline(srcp)
        n = len(getattr(g, "draws", ()) or ())
        info = {"action": action, "draws": n}
        if g.draws:
            xs = [d.x0 for d in g.draws] + [d.x1 for d in g.draws]
            ys = [d.y0 for d in g.draws] + [d.y1 for d in g.draws]
            stamp_board_box(placements, (min(xs), min(ys), max(xs), max(ys)))
            dump_plc(placements, dest if dest.suffix.lower() == ".plc" else dest.with_suffix(".plc"))
        if kw.get("cache"):
            layers, origin, ppm = _load_cache(kw)
            cam = append_parsed_layer(layers, origin, ppm, g, key="idf-outline", name="IDF", view_kind="outline")
            from .winforms_preview import write_job_cache

            write_job_cache(kw.get("cache"), layers, origin, ppm)
            png = _preview_png(kw, dest)
            rewrite_preview(layers, origin, ppm, png, placements=placements)
            info.update(cam)
            info["png"] = str(png)
        dest.with_suffix(".notes").write_text("draws={0}\n".format(n), encoding="utf-8")
        info["out"] = str(dest)
        return info

    if action == "aperture-list":
        from .gerber import parse_gerber

        gs = []
        srcp = Path(kw.get("input") or "")
        if srcp.is_file():
            gs.append(parse_gerber(srcp))
        elif kw.get("cache"):
            layers, origin, ppm = _load_cache(kw)
            gs = [L.parsed for L in layers if getattr(L, "parsed", None) is not None]
        path = write_aperture_csv(
            gs,
            dest if dest.suffix else dest.with_suffix(".csv"),
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path), "apertures": max(0, len(path.read_text(encoding="utf-8").splitlines()) - 2)}

    if action == "easyeda-pads":
        from .match import match_hits_to_components
        from .pads import components_from_layers

        srcp = Path(kw.get("input") or plc)
        g = parse_easyeda_pads(srcp)
        comps = components_from_layers([g], source="easyeda")
        rows = match_hits_to_components(comps, [])
        dump_plc(rows, dest)
        dest.with_suffix(".notes").write_text("count={0} flashes={1}\n".format(len(rows), len(g.flashes)), encoding="utf-8")
        return {"action": action, "out": str(dest), "count": len(rows), "flashes": len(g.flashes), "draws": len(g.draws)}

    if action == "kicad-pads":
        from .match import match_hits_to_components
        from .pads import components_from_layers

        srcp = Path(kw.get("input") or plc)
        g = parse_kicad_pads(srcp)
        comps = components_from_layers([g], source="kicad")
        rows = match_hits_to_components(comps, [])
        dump_plc(rows, dest)
        dest.with_suffix(".notes").write_text("count={0} flashes={1}\n".format(len(rows), len(g.flashes)), encoding="utf-8")
        return {"action": action, "out": str(dest), "count": len(rows), "flashes": len(g.flashes)}

    if action == "honde-export":
        path = write_honde_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "eagle-pads":
        from .match import match_hits_to_components
        from .pads import components_from_layers

        srcp = Path(kw.get("input") or plc)
        g = parse_eagle_pads(srcp)
        comps = components_from_layers([g], source="eagle")
        rows = match_hits_to_components(comps, [])
        dump_plc(rows, dest)
        dest.with_suffix(".notes").write_text("count={0} flashes={1}\n".format(len(rows), len(g.flashes)), encoding="utf-8")
        return {"action": action, "out": str(dest), "count": len(rows), "flashes": len(g.flashes)}

    if action == "diptrace-pads":
        from .match import match_hits_to_components
        from .pads import components_from_layers

        srcp = Path(kw.get("input") or plc)
        g = parse_diptrace_pads(srcp)
        comps = components_from_layers([g], source="diptrace")
        rows = match_hits_to_components(comps, [])
        dump_plc(rows, dest)
        dest.with_suffix(".notes").write_text("count={0} flashes={1}\n".format(len(rows), len(g.flashes)), encoding="utf-8")
        return {"action": action, "out": str(dest), "count": len(rows), "flashes": len(g.flashes)}

    if action == "tm220-export":
        path = write_tm220_csv(
            placements,
            dest if dest.suffix else dest.with_suffix(".csv"),
            side=kw.get("side") or "T",
        )
        dest.with_suffix(".notes").write_text(str(path) + "\n", encoding="utf-8")
        return {"action": action, "out": str(path)}

    if action == "gencad-pads":
        from .match import match_hits_to_components
        from .pads import components_from_layers

        srcp = Path(kw.get("input") or plc)
        g = parse_gencad_pads(srcp)
        comps = components_from_layers([g], source="gencad")
        rows = match_hits_to_components(comps, [])
        dump_plc(rows, dest)
        dest.with_suffix(".notes").write_text("count={0} flashes={1}\n".format(len(rows), len(g.flashes)), encoding="utf-8")
        return {"action": action, "out": str(dest), "count": len(rows), "flashes": len(g.flashes)}

    if action == "pads-pads":
        from .match import match_hits_to_components
        from .pads import components_from_layers

        srcp = Path(kw.get("input") or plc)
        g = parse_pads_ascii_pads(srcp)
        comps = components_from_layers([g], source="pads")
        rows = match_hits_to_components(comps, [])
        dump_plc(rows, dest)
        dest.with_suffix(".notes").write_text("count={0} flashes={1}\n".format(len(rows), len(g.flashes)), encoding="utf-8")
        return {"action": action, "out": str(dest), "count": len(rows), "flashes": len(g.flashes)}

    if action == "dsn-pads":
        from .match import match_hits_to_components
        from .pads import components_from_layers

        srcp = Path(kw.get("input") or plc)
        g = parse_specctra_pads(srcp)
        comps = components_from_layers([g], source="dsn")
        rows = match_hits_to_components(comps, [])
        dump_plc(rows, dest)
        dest.with_suffix(".notes").write_text("count={0} flashes={1}\n".format(len(rows), len(g.flashes)), encoding="utf-8")
        return {"action": action, "out": str(dest), "count": len(rows), "flashes": len(g.flashes)}

    if action == "geda-pads":
        from .match import match_hits_to_components
        from .pads import components_from_layers

        srcp = Path(kw.get("input") or plc)
        g = parse_geda_pads(srcp)
        comps = components_from_layers([g], source="geda")
        rows = match_hits_to_components(comps, [])
        dump_plc(rows, dest)
        dest.with_suffix(".notes").write_text("count={0} flashes={1}\n".format(len(rows), len(g.flashes)), encoding="utf-8")
        return {"action": action, "out": str(dest), "count": len(rows), "flashes": len(g.flashes)}

    if action == "set-mark":
        from .board_ops import pads_from_box_text, set_mark_from_pads

        pads = pads_from_box_text(kw.get("boxes") or "")
        n = int(kw.get("count") or 1) or 1
        placements = set_mark_from_pads(placements, pads, n)
        dump_plc(placements, dest)
        dest.with_suffix(".notes").write_text("mark=MARK{0}\n".format(max(1, min(n, 4))), encoding="utf-8")
        return {"action": action, "out": str(dest), "count": len(placements)}

    if action == "silk-ocr":
        from .gerber import guess_roles, parse_gerber
        from .pipeline import collect_job_gerbers, ocr_existing_placements, silk_layers_from_view

        silk = []
        if kw.get("cache"):
            try:
                layers, _, _ = _load_cache(kw)
                silk = silk_layers_from_view(layers)
            except Exception:
                silk = []
        if not silk:
            gerber = str(kw.get("gerber") or "").strip()
            if gerber and Path(gerber).exists():
                files = collect_job_gerbers(gerber)
                if not files and Path(gerber).is_file():
                    files = [gerber]
                if files:
                    roles = guess_roles(files)
                    silk_files = roles.get("silk") or []
                    silk = [parse_gerber(p) for p in silk_files]
        rows, notes = ocr_existing_placements(placements, silk)
        dump_plc(rows, dest)
        dest.with_suffix(".notes").write_text("\n".join(notes) + "\n", encoding="utf-8")
        named = sum(1 for p in rows if p.refdes)
        return {"action": action, "count": len(rows), "named": named, "out": str(dest), "notes": notes}

    if action in ("crb-import", "ygx-import", "opt-import", "smt-import"):
        from .smt_prog import parse_crb, parse_samsung_opt, parse_smt_program, parse_ygx, write_program_sidecars

        srcp = Path(kw.get("input") or plc)
        if action == "crb-import":
            imported = parse_crb(srcp)
        elif action == "ygx-import":
            imported = parse_ygx(srcp)
        elif action == "opt-import":
            imported = parse_samsung_opt(srcp)
        else:
            imported = parse_smt_program(srcp)
        placements, info = apply_cad_placements(placements, imported)
        dump_plc(placements, dest)
        side = write_program_sidecars(placements, dest)
        note_bits = ["matched={0} added={1}".format(info.get("matched"), info.get("added"))]
        if side.get("size_x") or side.get("size_y"):
            note_bits.append("board={0}x{1}".format(side.get("size_x") or "0", side.get("size_y") or "0"))
        if side.get("panels"):
            note_bits.append("panels={0}".format(side["panels"]))
        dest.with_suffix(".notes").write_text("\n".join(note_bits) + "\n", encoding="utf-8")
        info.update(side)
        info["action"] = action
        info["out"] = str(dest)
        return info

    raise SystemExit("unknown job action %s" % action)


def _patch_meta_notes(png: str, notes: list[str]) -> None:
    path = Path(png).with_suffix(".meta")
    if not path.is_file() or not notes:
        return
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if not ln.startswith("notes=")]
    lines.append("notes=" + " | ".join(str(n) for n in notes))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _load_cache(kw):
    from .winforms_preview import load_job_cache

    cache = kw.get("cache") or ""
    if not cache:
        raise SystemExit("need --cache")
    return load_job_cache(cache)


def _preview_png(kw, dest: Path) -> Path:
    png = kw.get("png") or ""
    if png:
        return Path(png)
    if dest.suffix.lower() == ".png":
        return dest
    return dest.with_suffix(".png")
