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
    meta = write_preview(src, Path(args.out), do_ocr=bool(getattr(args, "ocr", False)))
    print(json.dumps(meta, ensure_ascii=False))
    return 0


def cmd_tile(args: argparse.Namespace) -> int:
    from .winforms_preview import write_aa_tile

    src = [float(x) for x in args.src.split(",")]
    size = [int(x) for x in args.size.split(",")]
    origin = None
    if getattr(args, "origin", None):
        origin = [float(x) for x in args.origin.split(",")]
    ppm = float(args.ppm) if getattr(args, "ppm", None) else None
    gerber = getattr(args, "gerber", None) or None
    cache = getattr(args, "cache", None) or None
    write_aa_tile(
        Path(args.image),
        Path(args.out),
        (src[0], src[1], src[2], src[3]),
        (size[0], size[1]),
        gerber=gerber,
        origin=origin,
        ppm=ppm,
        cache=cache,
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
    prev.add_argument("--ocr", action="store_true", help="识别丝印位号")
    prev.set_defaults(func=cmd_preview)

    tile = sub.add_parser("tile", help="LANCZOS 放大可见窗口（抗锯齿）")
    tile.add_argument("--image", required=True, help="全板 PNG")
    tile.add_argument("-o", "--out", required=True, help="输出 PNG")
    tile.add_argument("--src", required=True, help="sx,sy,sw,sh 板图像素")
    tile.add_argument("--size", required=True, help="dw,dh 客户区像素")
    tile.add_argument("--gerber", default="", help="Gerber 文件夹或文件（矢量重栅）")
    tile.add_argument("--origin", default="", help="xmin,ymin,xmax,ymax")
    tile.add_argument("--ppm", default="", help="板图像素/毫米")
    tile.add_argument("--cache", default="", help="preview 写出的 job.pkl")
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
