"""命令行：run / serve（独立窗口）/ web。"""



from __future__ import annotations



import argparse

import json

import os

import sys

from pathlib import Path





def _configure_stdio() -> None:

    """Windows consoles default to cp1252; stats/export paths contain Chinese."""

    os.environ.setdefault("PYTHONUTF8", "1")

    os.environ.setdefault("PYTHONIOENCODING", "utf-8")

    for stream in (sys.stdout, sys.stderr):

        if stream is None:

            continue

        try:

            stream.reconfigure(encoding="utf-8", errors="replace")

        except (AttributeError, OSError, ValueError):

            pass





def cmd_run(args: argparse.Namespace) -> int:

    from .pipeline import export_all, run_pipeline



    src = Path(args.input)

    result = run_pipeline(src, do_ocr=not args.no_ocr, roi_ocr=not args.no_roi)

    out = Path(args.out)

    stem = args.stem or (src.name if src.is_dir() else src.stem)

    paths = export_all(result, out, stem=stem)

    print(json.dumps(result.stats(), ensure_ascii=False, indent=2))

    for k, v in paths.items():

        print(f"{k}: {v}")

    return 0





def cmd_preview(args: argparse.Namespace) -> int:

    from .winforms_preview import write_preview



    srcs = args.input

    if isinstance(srcs, str):

        srcs = [srcs]

    src: Path | list[Path]

    if len(srcs) == 1:

        src = Path(srcs[0])

    else:

        src = [Path(p) for p in srcs]

    dpi = int(getattr(args, "dpi", 0) or 0)
    meta = write_preview(
        src,
        Path(args.out),
        do_ocr=bool(getattr(args, "ocr", False)),
        extract=bool(getattr(args, "extract", False)),
        side=getattr(args, "side", None) or None,
        dpi=dpi if dpi > 0 else None,
    )

    print(json.dumps(meta, ensure_ascii=False))

    return 0





def cmd_tile(args: argparse.Namespace) -> int:
    from .winforms_preview import serve_aa_tiles, write_aa_tile

    if getattr(args, "serve", False):
        return serve_aa_tiles()

    if not args.image or not args.out or not args.size:
        sys.stderr.write("tile 需要 --image -o --size，以及 --src 或 --bounds\n")
        return 2
    if not args.src and not getattr(args, "bounds", ""):
        sys.stderr.write("tile 需要 --src 或 --bounds\n")
        return 2

    src = [0.0, 0.0, 1.0, 1.0]
    if args.src:
        src = [float(x) for x in args.src.split(",")]

    size = [int(x) for x in args.size.split(",")]

    origin = None
    if getattr(args, "origin", None):
        origin = [float(x) for x in args.origin.split(",")]

    ppm = float(args.ppm) if getattr(args, "ppm", None) else None

    gerber = getattr(args, "gerber", None) or None
    if isinstance(gerber, (list, tuple)):
        gerber = [g for g in gerber if g] or None

    cache = getattr(args, "cache", None) or None
    bounds = None
    if getattr(args, "bounds", None):
        bounds = tuple(float(x) for x in args.bounds.split(","))

    write_aa_tile(
        Path(args.image),
        Path(args.out),
        (src[0], src[1], src[2], src[3]),
        (size[0], size[1]),
        gerber=gerber,
        origin=origin,
        ppm=ppm,
        cache=cache,
        fast=bool(getattr(args, "fast", False)),
        bounds_mm=bounds,
    )
    return 0





def cmd_export(args: argparse.Namespace) -> int:

    from .export import export_from_plc



    plc = Path(args.plc)

    if not plc.is_file():

        print(f"缺少 plc：{plc}")

        return 1

    out = Path(args.out)

    stem = args.stem or "export"

    cache = getattr(args, "cache", "") or ""

    gerber = getattr(args, "gerber", "") or ""

    written = export_from_plc(

        plc,

        out,

        stem=stem,

        side=getattr(args, "side", "") or "T",

        cache=cache or None,

        gerber=gerber or None,

        pdf_only=bool(getattr(args, "pdf_only", False)),

    )

    print(json.dumps(written, ensure_ascii=False, indent=2))

    return 0






def cmd_table(args: argparse.Namespace) -> int:
    from .table_cli import run_table

    report = run_table(
        op=args.op,
        src=args.input or "",
        bom=getattr(args, "bom", "") or "",
        cad=getattr(args, "cad", "") or "",
        out=args.out,
        stem=args.stem or "out",
        sep=getattr(args, "sep", ",") or ",",
        dash=getattr(args, "dash", "-") or "-",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def cmd_ops(args: argparse.Namespace) -> int:
    from .board_ops import extract_isolated, extract_lamp, extract_same_size
    from .gerber import pad_features, parse_gerber

    pads = []
    gerber = getattr(args, "gerber", "") or ""
    if gerber:
        pads = pad_features(parse_gerber(gerber))
    action = args.action
    if action == "lamp":
        rows = extract_lamp(pads)
    elif action == "isolated":
        rows = extract_isolated(pads)
    elif action == "same-size":
        rows = extract_same_size(pads, int(getattr(args, "count", 4) or 4))
    else:
        raise SystemExit("unknown ops %s" % action)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    plc = ["refdes\tx\ty\trot\tw\th\tpads\tscore\tmatch\tocr\tpart\tlib\tmat"]
    for pitem in rows:
        plc.append(
            "\t".join(
                [
                    pitem.refdes,
                    "{0:.4f}".format(pitem.x),
                    "{0:.4f}".format(pitem.y),
                    "{0:.2f}".format(pitem.rotation),
                    "{0:.4f}".format(pitem.width),
                    "{0:.4f}".format(pitem.height),
                    str(pitem.pad_count),
                    "{0:.3f}".format(pitem.score),
                    pitem.match,
                    "",
                    "",
                    "",
                    "",
                ]
            )
        )
    out.write_text("\n".join(plc) + "\n", encoding="utf-8")
    print(json.dumps({"action": action, "count": len(rows), "out": str(out)}, ensure_ascii=False))
    return 0


def cmd_list_import(args: argparse.Namespace) -> int:
    from .pipeline import format_import_list, list_import_entries

    dirs, files = list_import_entries(args.dir)
    labels = format_import_list(dirs, files)
    print(json.dumps({"dir": args.dir, "dirs": dirs, "files": files, "labels": labels}, ensure_ascii=False))
    return 0


def cmd_job(args: argparse.Namespace) -> int:
    from .job_cli import run_job

    report = run_job(
        action=args.action,
        plc=getattr(args, "plc", "") or "",
        out=args.out,
        selected=getattr(args, "selected", "") or "",
        points=getattr(args, "points", "") or "",
        dx=getattr(args, "dx", 0) or 0,
        dy=getattr(args, "dy", 0) or 0,
        nx=getattr(args, "nx", 0) or 0,
        ny=getattr(args, "ny", 0) or 0,
        deg=getattr(args, "deg", 0) or 0,
        mx=getattr(args, "mx", 1),
        my=getattr(args, "my", 1),
        factor=getattr(args, "factor", 1),
        line=getattr(args, "line", "") or "",
        bom=getattr(args, "bom", "") or "",
        cad=getattr(args, "cad", "") or "",
        input=getattr(args, "input", "") or "",
        gerber=getattr(args, "gerber", "") or "",
        cache=getattr(args, "cache", "") or "",
        side=getattr(args, "side", "") or "T",
        stem=getattr(args, "stem", "") or "",
        pitch=getattr(args, "pitch", 0) or 0,
        origin=getattr(args, "origin", "") or "",
        boxes=getattr(args, "boxes", "") or "",
        rgb=getattr(args, "rgb", "") or "",
        layer=getattr(args, "layer", "") or "",
        png=getattr(args, "png", "") or "",
        color=getattr(args, "color", "") or "",
        lib_row=getattr(args, "lib_row", 0) or 0,
        lib_col=getattr(args, "lib_col", "") or "",
        lib_value=getattr(args, "lib_value", "") or "",
        lib_root=getattr(args, "lib_root", "") or "",
        visible=getattr(args, "visible", "") or "",
        axis=getattr(args, "axis", "") or "",
        count=getattr(args, "count", 0) or 0,
        seed_boxes=getattr(args, "seed_boxes", "") or "",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def cmd_serve(args: argparse.Namespace) -> int:

    from .desktop import launch



    launch(

        Path(args.samples) if args.samples else Path.cwd(),

        home=not getattr(args, "viewer", False),

    )

    return 0





def cmd_bench(args: argparse.Namespace) -> int:

    from .bench import expand_to_n, iter_gerbers, time_parse

    import tempfile



    root = Path(args.samples) if args.samples else Path.cwd()

    files = iter_gerbers(root)

    n = int(args.n or 60)

    work = Path(args.work) if args.work else Path(tempfile.mkdtemp(prefix="gerber-bench-"))

    files = expand_to_n(files, n, work)

    if not files:

        print("未找到 Gerber 文件")

        return 1

    report = time_parse(files, progress=lambda i, total, name: print(f"解析 {i}/{total}：{name}"))

    print(f"解析 {report['n']} 个文件  合计 {report['elapsed']:.3f}s  平均 {report['mean']*1000:.1f}ms  最慢 {report['max']*1000:.1f}ms")

    return 0





def cmd_web(args: argparse.Namespace) -> int:

    from .webapp import create_app



    app = create_app(Path(args.samples) if args.samples else Path.cwd())

    print(f"Gerber OCR 网页 http://127.0.0.1:{args.port} （桌面窗口请用 serve）")

    app.run(host=args.host, port=args.port, debug=False, threaded=True)

    return 0





def main(argv: list[str] | None = None) -> int:

    _configure_stdio()

    p = argparse.ArgumentParser(

        prog="gerber-ocr",

        description="导入 Gerber，抓取焊盘坐标，OCR 识别丝印位号并导出",

    )

    sub = p.add_subparsers(dest="cmd")



    r = sub.add_parser("run", help="处理文件夹或 Gerber 文件")

    r.add_argument("input", help="Gerber 文件夹或单个文件")

    r.add_argument("-o", "--out", default="out", help="导出目录")

    r.add_argument("--stem", default="", help="导出文件名前缀")

    r.add_argument("--no-ocr", action="store_true", help="只抓坐标，不做 OCR")

    r.add_argument("--no-roi", action="store_true", help="不做元件邻域 ROI OCR")

    r.set_defaults(func=cmd_run)



    s = sub.add_parser("serve", help="打开独立程序窗口")

    s.add_argument("--samples", default=".", help="示例 Gerber 根目录")

    s.add_argument("--viewer", action="store_true", help="直接打开图纸窗口，跳过启动台")

    s.set_defaults(func=cmd_serve)



    prev = sub.add_parser("preview", help="写出 WinForms 预览 PNG（GerView Panel 用）")

    prev.add_argument("input", nargs="+", help="Gerber 文件夹或单个文件")

    prev.add_argument("-o", "--out", required=True, help="预览 PNG 路径")

    prev.add_argument("--extract", action="store_true", help="从焊盘聚类抓取坐标（SMT-MES 提坐标）")

    prev.add_argument("--ocr", action="store_true", help="在坐标上识别丝印位号（隐含 --extract）")

    prev.add_argument("--dpi", type=int, default=0, help="preview DPI")

    prev.add_argument("--side", default="", help="front/T or back/B")

    prev.set_defaults(func=cmd_preview)



    tile = sub.add_parser("tile", help="矢量覆盖抗锯齿可见窗口")

    tile.add_argument("--image", default="", help="全板 PNG")

    tile.add_argument("-o", "--out", default="", help="输出 PNG")

    tile.add_argument("--src", default="", help="sx,sy,sw,sh 板图像素（无 --bounds 时）")
    tile.add_argument("--bounds", default="", help="xmin,ymin,xmax,ymax 毫米视口（smt-mes s2w）")

    tile.add_argument("--size", default="", help="dw,dh 客户区像素")

    tile.add_argument("--gerber", action="append", default=[], help="Gerber 文件夹或文件（矢量重栅，可重复）")

    tile.add_argument("--origin", default="", help="xmin,ymin,xmax,ymax")

    tile.add_argument("--ppm", default="", help="板图像素/毫米")

    tile.add_argument("--cache", default="", help="preview 写出的 job.pkl")

    tile.add_argument("--fast", action="store_true", help="smt-mes 16ms LOD：跳过小于 2.5px 的焊盘和细线")

    tile.add_argument("--serve", action="store_true", help="stdin 一行一请求，保持进程与 cache")

    tile.set_defaults(func=cmd_tile)



    exp = sub.add_parser("export", help="从当前零件 plc 写出 CSV / Excel / 位号图 PDF")

    exp.add_argument("--plc", required=True, help="WinForms 零件表 .plc")

    exp.add_argument("--out", required=True, help="导出目录")

    exp.add_argument("--stem", default="export", help="文件名前缀，含面别")

    exp.add_argument("--side", default="T", help="面别 T 或 B")

    exp.add_argument("--cache", default="", help="preview 写出的 job.pkl")

    exp.add_argument("--gerber", default="", help="Gerber 文件夹或文件")

    exp.add_argument("--pdf-only", action="store_true", help="只写位号图 PDF")

    exp.set_defaults(func=cmd_export)



    w = sub.add_parser("web", help="可选：网页版")

    w.add_argument("--host", default="127.0.0.1")

    w.add_argument("--port", type=int, default=8765)

    w.add_argument("--samples", default=".")

    w.set_defaults(func=cmd_web)




    tab = sub.add_parser("table", help="Yamaha CAD/BOM 表处理（启动台）")
    tab.add_argument("--op", required=True, help="simplify / yamaha-cad / yamaha-bom / merge / backup")
    tab.add_argument("--input", default="", help="表格或目录")
    tab.add_argument("--bom", default="", help="BOM 表")
    tab.add_argument("--cad", default="", help="CAD 表")
    tab.add_argument("-o", "--out", default=".", help="输出目录")
    tab.add_argument("--stem", default="out")
    tab.add_argument("--sep", default=",")
    tab.add_argument("--dash", default="-")
    tab.set_defaults(func=cmd_table)

    ops = sub.add_parser("ops", help="焊盘提取（灯板/孤立/同尺寸）")
    ops.add_argument("--action", required=True, help="lamp / isolated / same-size")
    ops.add_argument("--gerber", required=True, help="Gerber 文件")
    ops.add_argument("-o", "--out", required=True, help="输出 .plc")
    ops.add_argument("--count", type=int, default=4)
    ops.set_defaults(func=cmd_ops)

    li = sub.add_parser("list-import", help="List importable Gerber files in one folder")
    li.add_argument("--dir", required=True)
    li.set_defaults(func=cmd_list_import)

    job = sub.add_parser("job", help="GerView job pipelines (panel/F9/BOM/station)")
    job.add_argument("--action", required=True)
    job.add_argument("--plc", default="")
    job.add_argument("-o", "--out", default="job.out")
    job.add_argument("--selected", default="")
    job.add_argument("--points", default="")
    job.add_argument("--dx", type=float, default=0)
    job.add_argument("--dy", type=float, default=0)
    job.add_argument("--nx", type=int, default=0)
    job.add_argument("--ny", type=int, default=0)
    job.add_argument("--deg", default="0")
    job.add_argument("--line", default="")
    job.add_argument("--bom", default="")
    job.add_argument("--cad", default="")
    job.add_argument("--input", default="")
    job.add_argument("--gerber", default="")
    job.add_argument("--cache", default="")
    job.add_argument("--side", default="T")
    job.add_argument("--stem", default="")
    job.add_argument("--pitch", type=float, default=0)
    job.add_argument("--origin", default="")
    job.add_argument("--boxes", default="")
    job.add_argument("--rgb", default="")
    job.add_argument("--layer", default="")
    job.add_argument("--png", default="")
    job.add_argument("--color", default="")
    job.add_argument("--lib-row", type=int, default=0)
    job.add_argument("--lib-col", default="")
    job.add_argument("--lib-value", default="")
    job.add_argument("--lib-root", default="")
    job.add_argument("--visible", default="")
    job.add_argument("--axis", default="")
    job.add_argument("--mx", type=float, default=1)
    job.add_argument("--my", type=float, default=1)
    job.add_argument("--factor", type=float, default=1)
    job.add_argument("--count", type=int, default=0)
    job.add_argument("--seed-boxes", default="")
    job.set_defaults(func=cmd_job)



    b = sub.add_parser("bench", help="计时解析多份 Gerber（对照演示约 60 层）")

    b.add_argument("-n", type=int, default=60, help="文件数，默认 60")

    b.add_argument("--samples", default=".", help="样例根目录")

    b.add_argument("--work", default="", help="复制凑数用的工作目录")

    b.set_defaults(func=cmd_bench)



    args = p.parse_args(argv)

    if args.cmd is None:

        return cmd_serve(argparse.Namespace(samples="."))

    return args.func(args)





if __name__ == "__main__":

    sys.exit(main())

