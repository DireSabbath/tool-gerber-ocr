"""命令行：run / serve。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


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


def cmd_serve(args: argparse.Namespace) -> int:
    from .webapp import create_app

    app = create_app(Path(args.samples) if args.samples else Path.cwd())
    print(f"Gerber OCR 服务 http://127.0.0.1:{args.port}")
    app.run(host=args.host, port=args.port, debug=False, threaded=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="gerber-ocr",
        description="导入 Gerber，抓取焊盘坐标，OCR 识别丝印位号并导出",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="处理文件夹或 Gerber 文件")
    r.add_argument("input", help="Gerber 文件夹或单个文件")
    r.add_argument("-o", "--out", default="out", help="导出目录")
    r.add_argument("--stem", default="", help="导出文件名前缀")
    r.add_argument("--no-ocr", action="store_true", help="只抓坐标，不做 OCR")
    r.add_argument("--no-roi", action="store_true", help="不做元件邻域 ROI OCR")
    r.set_defaults(func=cmd_run)

    s = sub.add_parser("serve", help="启动网页：导入 / 校正 / 导出")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--samples", default=".", help="示例 Gerber 根目录")
    s.set_defaults(func=cmd_serve)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
