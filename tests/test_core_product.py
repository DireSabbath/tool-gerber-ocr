"""Core product surface: import Gerber -> extract pads -> OCR silk -> export."""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

from gerber_ocr import export as export_mod
from gerber_ocr import pipeline


ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "gerber_ocr"
WF = ROOT / "desktop_win"


def test_python_package_has_no_smt_cad_modules() -> None:
    names = {p.name for p in PKG.glob("*.py")}
    banned = {
        "job_cli.py",
        "job_ops.py",
        "cad_cam.py",
        "odb.py",
        "netlist.py",
        "yamaha.py",
        "dxf_io.py",
        "hpgl.py",
        "excellon.py",
        "cam_ops.py",
        "board_ops.py",
        "panel.py",
        "library.py",
        "archive.py",
        "smt_prog.py",
        "teach.py",
        "table_cli.py",
        "webapp.py",
        "dnd.py",
        "bench.py",
        "layer_ops.py",
        "packages.py",
        "view_input.py",
    }
    assert not (names & banned)
    kept = {
        "gerber.py",
        "pads.py",
        "ocr.py",
        "match.py",
        "pipeline.py",
        "export.py",
        "render.py",
        "view_layers.py",
        "winforms_preview.py",
        "winforms_host.py",
        "desktop.py",
        "load_job.py",
        "__main__.py",
    }
    assert kept <= names
    assert not (PKG / "static").exists()


def test_winforms_has_only_preview_forms() -> None:
    names = {p.name for p in WF.glob("*.cs")}
    banned = {
        "HomeForm.cs",
        "TeachForm.cs",
        "CompForm.cs",
        "LibForm.cs",
        "FeederForm.cs",
        "ArrayForm.cs",
        "JobDbForm.cs",
        "MesWipForm.cs",
        "MachineControlForm.cs",
        "TileForm.cs",
    }
    assert not (names & banned)
    assert {"MainForm.cs", "BoardPanel.cs", "Program.cs", "UiChrome.cs"} <= names


def test_cli_help_only_lists_desktop() -> None:
    help_text = subprocess.check_output(
        [sys.executable, "-m", "gerber_ocr", "--help"],
        cwd=ROOT,
        text=True,
    )
    assert "run" not in help_text
    assert "serve" in help_text
    assert "打开独立程序窗口" in help_text
    assert "preview" not in help_text
    assert "silk-ocr" not in help_text
    choices = re.search(r"\{([^}]+)\}", help_text)
    if choices:
        names = {part.strip() for part in choices.group(1).split(",")}
        assert names == {"serve"}
    proc = subprocess.run(
        [sys.executable, "-m", "gerber_ocr", "run", "x", "-o", "out"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0


def test_cli_unknown_job_command_fails() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "gerber_ocr", "job", "list"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0


def test_mainform_has_no_smt_menus() -> None:
    src = "\n".join(p.read_text(encoding="utf-8") for p in WF.glob("*.cs"))
    for needle in (
        "\u5143\u4ef6\u5e93",
        "\u98de\u8fbe",
        "\u6863\u6848",
        "\u673a\u53f0",
        "HomeForm",
        "YamahaExport",
        "RunCam(",
        "OpenDxf",
        "ExtractOdbPads",
        "MergeGerber",
        "OpenPdf",
        "OpenHpgl",
    ):
        assert needle not in src
    for needle in (
        "\u6253\u5f00\u6587\u4ef6",
        "\u5bfc\u51fa",
        "\u6e05\u7a7a\u56fe\u5c42",
        "\u6587\u4ef6\u5bfc\u5165",
        "\u4f4d\u53f7OCR",
        "\u81ea\u52a8\u6807\u6ce8",
    ):
        assert needle in src
    assert "\u8bc6\u522b\u4e1d\u5370" not in src
    assert "item(file, Gv.ImportGerber" not in src


def test_import_exts_are_gerber_only() -> None:
    assert pipeline.IMPORT_EXTS == pipeline.GERBER_EXTS
    assert ".dxf" not in pipeline.IMPORT_EXTS
    assert ".drl" not in pipeline.IMPORT_EXTS
    assert ".hpgl" not in pipeline.IMPORT_EXTS
    assert ".pdf" not in pipeline.IMPORT_EXTS


def test_export_csv_fields_are_placement_only() -> None:
    assert list(export_mod.CSV_FIELDS) == [
        "Designator",
        "Center-X(mm)",
        "Center-Y(mm)",
        "Rotation",
        "Layer",
    ]
    assert not hasattr(export_mod, "MES_XLSX_SHEETS")
    assert not hasattr(export_mod, "MES_STATION_HINT")


def test_parse_gerber_does_not_route_excellon() -> None:
    src = (PKG / "gerber.py").read_text(encoding="utf-8")
    assert "parse_excellon" not in src
    assert "parse_odb" not in src
    tree = ast.parse(src)
    names = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
    assert "parse_gerber" in names
