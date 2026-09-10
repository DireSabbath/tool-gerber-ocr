"""网页：导入 Gerber、预览、位号校正、导出。"""

from __future__ import annotations

import io
import json
import tempfile
from pathlib import Path

from flask import Flask, jsonify, request, send_file, send_from_directory

from .export import CSV_FIELDS, render_designator_map, write_csv, write_pdf_map, write_xlsx
from .pipeline import PipelineResult, collect_gerbers, collect_job_gerbers, export_all, list_sample_jobs, run_pipeline


STATIC_DIR = Path(__file__).parent / "static"


def create_app(samples_root: Path) -> Flask:
    app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="/static")
    state: dict = {"result": None, "out": Path(tempfile.gettempdir()) / "gerber_ocr_out"}

    @app.get("/")
    def index():
        return send_from_directory(STATIC_DIR, "index.html")

    @app.get("/api/samples")
    def samples():
        root = samples_root.resolve()
        items = []
        if root.is_dir():
            for name, files in list_sample_jobs(root):
                items.append(
                    {
                        "name": name,
                        "path": str(Path(files[0]).parent if len(files) > 1 else files[0]),
                        "files": [Path(f).name for f in files],
                    }
                )
        return jsonify(items)

    @app.post("/api/process")
    def process():
        sample = request.form.get("sample") or (request.json or {}).get("sample")
        files = []
        if sample:
            folder = Path(sample)
            if not folder.is_absolute():
                folder = samples_root / sample
            if folder.is_dir():
                files = collect_gerbers(folder)
            elif folder.is_file():
                files = collect_job_gerbers(folder)
            else:
                for name, job_files in list_sample_jobs(samples_root):
                    if name == sample:
                        files = job_files
                        break
        if "files" in request.files:
            tmp = Path(tempfile.mkdtemp(prefix="gerber_up_"))
            for fs in request.files.getlist("files"):
                dest = tmp / fs.filename
                fs.save(dest)
                files.append(str(dest))
        if not files:
            return jsonify({"error": "没有 Gerber 文件"}), 400
        do_ocr = request.form.get("ocr", "1") != "0"
        result = run_pipeline(files, do_ocr=do_ocr, roi_ocr=do_ocr)
        state["result"] = result
        return jsonify(
            {
                "stats": result.stats(),
                "rows": [p.to_row() for p in result.placements],
            }
        )

    @app.get("/api/result")
    def result():
        r: PipelineResult | None = state["result"]
        if r is None:
            return jsonify({"error": "尚未处理"}), 404
        return jsonify({"stats": r.stats(), "rows": [p.to_row() for p in r.placements]})

    @app.post("/api/update")
    def update():
        r: PipelineResult | None = state["result"]
        if r is None:
            return jsonify({"error": "尚未处理"}), 404
        data = request.get_json(force=True)
        idx = int(data["index"])
        if idx < 0 or idx >= len(r.placements):
            return jsonify({"error": "索引越界"}), 400
        r.placements[idx].refdes = str(data.get("位号", "")).strip().upper()
        if "X(mm)" in data:
            r.placements[idx].x = float(data["X(mm)"])
        if "Y(mm)" in data:
            r.placements[idx].y = float(data["Y(mm)"])
        r.placements[idx].match = "手工校正"
        return jsonify(r.placements[idx].to_row())

    @app.get("/api/preview.png")
    def preview():
        r: PipelineResult | None = state["result"]
        if r is None:
            return jsonify({"error": "尚未处理"}), 404
        img = render_designator_map(r.silk, r.paste, r.placements, dpi=150)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        return send_file(buf, mimetype="image/png")

    @app.get("/api/export.csv")
    def exp_csv():
        r: PipelineResult | None = state["result"]
        if r is None:
            return jsonify({"error": "尚未处理"}), 404
        path = state["out"] / "export.csv"
        write_csv(r.placements, path)
        return send_file(path, as_attachment=True, download_name="坐标导出.csv")

    @app.get("/api/export.xlsx")
    def exp_xlsx():
        r: PipelineResult | None = state["result"]
        if r is None:
            return jsonify({"error": "尚未处理"}), 404
        path = state["out"] / "export.xlsx"
        write_xlsx(r.placements, path)
        return send_file(path, as_attachment=True, download_name="坐标导出.xlsx")

    @app.get("/api/export.pdf")
    def exp_pdf():
        r: PipelineResult | None = state["result"]
        if r is None:
            return jsonify({"error": "尚未处理"}), 404
        path = state["out"] / "位号图.pdf"
        write_pdf_map(r.silk, r.paste, r.placements, path)
        return send_file(path, as_attachment=True, download_name="位号图.pdf")

    return app
