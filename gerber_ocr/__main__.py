"""桌面入口：serve。preview / tile / silk-ocr / export 仅供窗口内部调用。"""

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
    """Internal batch path. Not registered as a user-facing command."""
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


def cmd_silk_ocr(args: argparse.Namespace) -> int:
    from .export import dump_plc, load_plc
    from .gerber import guess_roles, parse_gerber
    from .pipeline import collect_job_gerbers, ocr_existing_placements, silk_layers_from_view

    plc = Path(args.plc)
    if not plc.is_file():
        print(f"缺少 plc：{plc}")
        return 1
    placements = load_plc(plc)
    silk = []
    cache = getattr(args, "cache", "") or ""
    if cache:
        try:
            from .winforms_preview import load_job_cache

            layers, _, _ = load_job_cache(cache)
            silk = silk_layers_from_view(layers)
        except Exception:
            silk = []
    gerber = getattr(args, "gerber", "") or ""
    if not silk and gerber:
        src = Path(gerber)
        files = collect_job_gerbers(src) if src.exists() else []
        if not files and src.is_file():
            files = [str(src)]
        if files:
            roles = guess_roles(files)
            silk = [parse_gerber(p) for p in (roles.get("silk") or [])]
    dest = Path(args.out)
    extra_notes: list[str] = []
    if not silk:
        extra_notes.append("未找到丝印层（GTO / SY）")

    def _emit_ocr_stage(rows, phase: str) -> None:
        dump_plc(rows, dest)
        named = sum(1 for p in rows if p.refdes)
        tag = {"selected": "选中", "rest": "其余", "all": "识别"}.get(phase, phase)
        label = "{0} {1}/{2}".format(tag, named, len(rows))
        sys.stdout.write("stage=ocr:{0}\n".format(label))
        sys.stdout.flush()

    rows, notes = ocr_existing_placements(
        placements,
        silk,
        on_progress=lambda rows, _notes, phase: _emit_ocr_stage(rows, phase),
    )
    if extra_notes:
        notes = extra_notes + list(notes)
    dump_plc(rows, dest)
    dest.with_suffix(".notes").write_text("\n".join(notes) + "\n", encoding="utf-8")
    named = sum(1 for p in rows if p.refdes)
    print(
        json.dumps(
            {"action": "silk-ocr", "count": len(rows), "named": named, "out": str(dest), "notes": notes},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from .desktop import launch

    launch(Path(args.samples) if args.samples else Path.cwd())
    return 0


def _host_main(argv: list[str]) -> int:
    """Desktop host: preview / tile / silk-ocr / export. Not listed in --help."""
    p = argparse.ArgumentParser(prog="gerber-ocr", add_help=True)
    sub = p.add_subparsers(dest="cmd", required=True)

    prev = sub.add_parser("preview")
    prev.add_argument("input", nargs="+")
    prev.add_argument("-o", "--out", required=True)
    prev.add_argument("--extract", action="store_true")
    prev.add_argument("--ocr", action="store_true")
    prev.add_argument("--dpi", type=int, default=0)
    prev.add_argument("--side", default="")
    prev.set_defaults(func=cmd_preview)

    tile = sub.add_parser("tile")
    tile.add_argument("--image", default="")
    tile.add_argument("-o", "--out", default="")
    tile.add_argument("--src", default="")
    tile.add_argument("--bounds", default="")
    tile.add_argument("--size", default="")
    tile.add_argument("--gerber", action="append", default=[])
    tile.add_argument("--origin", default="")
    tile.add_argument("--ppm", default="")
    tile.add_argument("--cache", default="")
    tile.add_argument("--fast", action="store_true")
    tile.add_argument("--serve", action="store_true")
    tile.set_defaults(func=cmd_tile)

    exp = sub.add_parser("export")
    exp.add_argument("--plc", required=True)
    exp.add_argument("--out", required=True)
    exp.add_argument("--stem", default="export")
    exp.add_argument("--side", default="T")
    exp.add_argument("--cache", default="")
    exp.add_argument("--gerber", default="")
    exp.add_argument("--pdf-only", action="store_true")
    exp.set_defaults(func=cmd_export)

    silk = sub.add_parser("silk-ocr")
    silk.add_argument("--plc", required=True)
    silk.add_argument("-o", "--out", required=True)
    silk.add_argument("--cache", default="")
    silk.add_argument("--gerber", default="")
    silk.set_defaults(func=cmd_silk_ocr)

    args = p.parse_args(argv)
    return args.func(args)


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in {"preview", "tile", "export", "silk-ocr"}:
        return _host_main(argv)
    p = argparse.ArgumentParser(
        prog="gerber-ocr",
        description="Gerber 位号识别桌面程序（导入 Gerber、提取坐标、丝印 OCR、导出）",
    )
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("serve", help="打开独立程序窗口")
    s.add_argument("--samples", default=".", help="示例 Gerber 根目录")
    s.set_defaults(func=cmd_serve)
    args = p.parse_args(argv)
    if args.cmd is None:
        return cmd_serve(argparse.Namespace(samples="."))
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
