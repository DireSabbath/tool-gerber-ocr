from pathlib import Path

from gerber_ocr import archive, bench, desktop, dnd, dxf_io, layer_ops, library, packages, panel, view_input, yamaha
from gerber_ocr import gerview, board_ops, table_cli, teach, job_ops, job_cli, cam_ops

ROOT = Path(__file__).resolve().parents[1]
CS = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "desktop_win").glob("*.cs"))
PY_MODS = (archive, bench, desktop, dnd, dxf_io, layer_ops, library, packages, panel, view_input, yamaha, gerview, board_ops, table_cli, teach, job_ops, job_cli, cam_ops)


def test_product_title_and_no_forbidden_marks():
    assert desktop.APP_TITLE == "Gerber 位号识别"
    assert "Gerber 位号识别" in CS
    for mod in PY_MODS:
        src = Path(mod.__file__).read_text(encoding="utf-8")
        assert "cad与bom" not in src
        assert "by_QQ" not in src
        assert "tkinter" not in src
    assert "tkinter" not in CS.lower()
    assert "class CadApp" not in Path(desktop.__file__).read_text(encoding="utf-8")


def test_home_and_gerview_commands_live_in_winforms():
    for s in (
        "选择BOM文件",
        "转化yamahaCAD模板",
        "转化yamahaBOM模板",
        "处理Gerber或Dxf",
        "合并CAD与BOM",
        "目录备份",
        "查看PDF与坐标",
        "导入设备库",
        "雅马哈数据库",
        "打开文件",
        "清空图层",
        "存档",
        "读档",
        "选中元件",
        "相对坐标",
        "焊盘反识别",
        "正反拼板",
        "任意角度示教",
        "编辑元件",
        "复制画面",
        "导入图纸",
        "导入BOM",
        "一键反选",
        "同类元件",
        "删除空位号",
        "重复位号标注",
        "导入球位",
        "导出球位",
        "元件定位",
        "光绘动作",
        "元件动作",
        "光绘全选中",
        "提取选中焊盘中心",
        "提取相同尺寸焊盘",
        "提取孤立焊盘",
        "一键提取灯板",
        "元件中心对齐焊盘",
        "元件全选中",
        "一键反选光绘",
        "选中同站位",
        "选中同部基准",
        "选中同坏板标记",
        "用户数据库",
        "COMMON数据库",
        "移动量",
        "主视图 正面",
        "子视图 反面",
        "插入",
        "跟随鼠标旋转",
        "查找元件",
        "跳到序号",
        "锁定十字",
        "从拼块填入",
        "已记下对齐点1",
        "图纸已对齐",
        "已记下旋转点1",
        "图纸已旋转对齐",
        "已导入图纸",
        "F5步进",
        "到剪贴板",
        "已复制到剪贴板",
        "供料器",
        "吸嘴",
        "标记帮助",
        "元件帮助",
        "应用正反坐标",
        "局部",
        "保存（S）",
        "x={x:.3f}:y={y:.3f}",
        "自动示教 检查结果",
        "因无法继续而未执行",
        "库号码",
        "坐标核对",
        "已核对",
        "全部核对 OK",
        "导入坐标核对",
        "选择已另存的 DXF",
        "逆设置",
        "已设置",
        "已复制并设置",
        "PDF 信息",
        "页数",
        "图样名",
        "错误内容",
        "基准角",
        "放置角",
        "独立识别",
        "图层合并",
        "XOR 合并差",
        "镜像正面",
        "生产线",
        "机器控制",
        "已设置机器控制",
        "测距",
        "正片（暗层）",
        "块复制",
        "几何匹配",
        "已导入BOM",
        "导入PDF",
        "状态栏显示绝对坐标",
        "光绘框选",
        "元件框选",
        "Ctrl框选元件",
        "Alt框选光绘",
        "隐藏阵列",
        "90度R",
        "F9两点对齐",
        "方法1 确认扩展",
        "方法2 块复制",
        "下一个(F2)",
        "上一个(F1)",
        "OpenMachineControl",
        "HomeForm",
        "--home",
        "PreviewSide",
        "RunJob",
        "LibForm",
        "LoadGraphics",
        "BeginF9",
        "BeginMeasure",
        "RunCam",
        "IndependentRecog",
        "ImportPdfOverlay",
        "delete-graphic",
        "set-color",
        "check-coords",
        "pdf-info",
        "--boxes",
        "side-view",
        "ArrayForm",
        "pcbImagePanelBack",
        "导出站位表",
        "SplitContainer",
        "CopyAndSetLib",
        "FeederForm",
        "LibEditForm",
        "copy-and-set",
        "lib-set",
        "set-visible",
        "PrepDwg",
        "*.dwg",
        "复制并设置",
        "MES 在制品",
        "双击单元格可改供料器和元件类别",
        "MesWipForm",
        "keepMarks",
        "_sub.LockCross = false",
        "CenterOnMm",
        "SetArrayGhosts",
        "UndoDeletedPads",
        "设零点",
        "阵列预览",
        "图层偏移",
        "图层镜像",
        "图层旋转180",
        "图纸旋转对齐",
        "ZoomToMm",
        "layer-offset",
        "rotate-align",
        "teach-check",
        "BeginDrawRot",
        "LocalZoom",
        "invert-set",
        "两点映射",
        "BeginTwoPoint",
        "two-point",
        'ClickTool = "map"',
        "OnLayerDoubleClick",
        "GuessArray",
        "AfterLabelEdit",
        "OnCoordLabelEdit",
        "CompForm",
        "MergeCadBom",
        "merge-cad-bom",
        "ApplyClicked",
        "NextRefdes",
        "ApplyPlcSelection",
        "OpenArrayPanel",
        ".hits",
        "F9AlignJob",
        "AlignDrawingJob",
        "ExportYamaha",
        "ImportCoordCheck",
        "f9-done:",
        "Picked",
        ".issues",
        "ApplyLib",
        "ApplyLibRow",
        "DeleteUnderCross",
        "FillFromTiles",
        "TileForm",
        "ExtraGet",
        "YamahaExport",
        "MesJob",
        "simplify-bom",
        "apply-lib",
        "mes-job",
        "Keys.Delete",
        "基准角[{6}]",
        "应用到选中",
        "ExtractPadCenters",
        "ExtractRandomBga",
        "FeederSetup",
        "extract-centers",
        "extract-bga",
        "随机球栅",
        "上料表",
        "含样品",
        "图元，容差",
        "YsupExport",
        "JobDbForm",
        "extract-isolated",
        "extract-lamp",
        "extract-same-material",
        "ExtractSameMaterial",
        "JobDb",
        "ExtractFiducials",
        "SkipSel",
        "JukiExport",
        "CentroidExport",
        "PanasonicExport",
        "LayerScale",
        "extract-fiducials",
        "ImportNet",
        "ipc356-import",
        "SameNet",
        "ImportIpc2581",
        "ImportOdb",
        "Kitting",
        "KittingCheck",
        "SameBarcode",
        "ImportPnp",
        "ImportCrb",
        "ImportYgx",
        "ImportOpt",
        "ImportGencad",
        "ImportIdf",
        "SameSide",
        "ImportDsn",
        "ImportStock",
        "Shortage",
        "OdbPads",
        "Ipc2581Layers",
        "ImportPads",
        "ApplyGbrjob",
        "Ipc2581Pads",
        "MycronicExport",
        "SamsungExport",
        "ImportEagle",
        "ImportOrcad",
        "SiplaceExport",
        "AssembleonExport",
        "UniversalExport",
        "ImportMes",
        "ImportCadence",
        "Ipc2581Panel",
        "OdbPanel",
        "AoiExport",
        "NozzleSetup",
        "AssignNozzle",
        "ImportKicad",
        "ImportZuken",
        "SpiExport",
        "FiducialExport",
        "BadmarkExport",
        "ImportSkip",
        "AssignHead",
        "ImportAltium",
        "ImportEasyeda",
        "ImportExpedition",
        "ImportProteus",
        "Changeover",
        "AssignHeight",
        "AssignFeeder",
        "EuroplacerExport",
        "ImportDiptrace",
        "ImportPcad",
        "OptimizePath",
        "IpulseExport",
        "EssemtecExport",
        "NeodenExport",
        "LpkfExport",
        "ImportDesignspark",
        "ImportGeda",
        "OpenpnpExport",
        "ImportLibrepcb",
        "ImportMentor",
        "NovastarExport",
        "LiteplacerExport",
        "ImportIdx",
        "ManncorpExport",
        "EtonExport",
        "QiheExport",
        "IdfOutline",
        "ApertureList",
        "EasyedaPads",
        "KicadPads",
        "HondeExport",
    ):
        assert s in CS, s


def test_remaining_python_feature_hooks():
    pkg = Path(packages.__file__).read_text(encoding="utf-8")
    for s in ("负压确认", "提前取料", "传送装置Y轴速度", "传送电机的速度（%）", "运行模式", "跳过重试", "贴装/正式点胶", "Ball元件", "简易BGA", "简易倒装片", "invert_pick_angle"):
        assert s in pkg
    lib = Path(library.__file__).read_text(encoding="utf-8")
    assert "FULL_YSUP_LIB_EDITOR = False" in lib
    assert "不需要完整 YSUP 元件库编辑器" in lib
    assert "用户数据库" in lib
    assert "COMMON数据库" in lib
    assert "part_from_fdx_row" in lib
    assert "copy_and_set" in lib
    assert "set_lib_cell" in lib
    assert "tkinter" not in lib
    ysrc = Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "检测到问题" in ysrc
    assert "仍然继续" in ysrc
    assert "取消（先处理）" in ysrc
    assert "1-yg200" in ysrc or "yg200" in ysrc
    assert "YSUPLine3-555" in ysrc
    assert "ysup_line_path" in ysrc
    assert "merge_done_text" in ysrc
    assert "CAD有/BOM无" in ysrc
    assert "A工作台" in ysrc
    assert "TYPE-201" in ysrc
    assert "tkinter" not in ysrc
    assert "同名 .dxf" in Path(dxf_io.__file__).read_text(encoding="utf-8")
    assert "def time_parse" in Path(bench.__file__).read_text(encoding="utf-8")
    assert "cmd_bench" in Path(ROOT / "gerber_ocr" / "__main__.py").read_text(encoding="utf-8")
    assert "cmd_table" in Path(ROOT / "gerber_ocr" / "__main__.py").read_text(encoding="utf-8")
    assert "cmd_ops" in Path(ROOT / "gerber_ocr" / "__main__.py").read_text(encoding="utf-8")
    assert "cmd_list_import" in Path(ROOT / "gerber_ocr" / "__main__.py").read_text(encoding="utf-8")
    assert "cmd_job" in Path(ROOT / "gerber_ocr" / "__main__.py").read_text(encoding="utf-8")
    assert "add_parser(\"job\"" in Path(ROOT / "gerber_ocr" / "__main__.py").read_text(encoding="utf-8")
    from gerber_ocr.export import CSV_FIELDS
    assert "工作台" in CSV_FIELDS and "TYPE" in CSV_FIELDS
    assert "PACKAGE_OPTIMIZE_LED_FIRST" in Path(gerview.__file__).read_text(encoding="utf-8")
    assert "CHIP_PREFIX" in Path(gerview.__file__).read_text(encoding="utf-8")
    assert "MES_MACHINES" in Path(gerview.__file__).read_text(encoding="utf-8")
    assert "arrange_bom_name" in Path(gerview.__file__).read_text(encoding="utf-8")
    assert "def f9_align" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def write_station_list" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def run_job" in Path(job_cli.__file__).read_text(encoding="utf-8")
    assert "def delete_flashes_in_boxes" in Path(cam_ops.__file__).read_text(encoding="utf-8")
    assert "def apply_export_profile" in Path(cam_ops.__file__).read_text(encoding="utf-8")
    assert "def set_lib_row" in Path(library.__file__).read_text(encoding="utf-8")
    assert "def copy_and_set_many" in Path(library.__file__).read_text(encoding="utf-8")
    assert "def set_layer_visible" in Path(cam_ops.__file__).read_text(encoding="utf-8")
    job_src = Path(job_cli.__file__).read_text(encoding="utf-8")
    assert 'action == "lib-set"' in job_src
    assert 'action == "copy-and-set"' in job_src
    assert 'action == "feeder-list"' in job_src
    assert 'action == "dwg-prep"' in job_src
    assert 'action == "set-visible"' in job_src
    assert 'action == "layer-offset"' in job_src
    assert 'action == "rotate-align"' in job_src
    assert 'action == "teach-check"' in job_src
    assert 'action == "infer-array"' in job_src
    assert "def infer_pitch_from_selected" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def insert_at" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def merge_cad_bom_files" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def yamaha_export_files" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def write_mes_wip" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def f9_layers" in Path(cam_ops.__file__).read_text(encoding="utf-8")
    assert "def map_layers" in Path(cam_ops.__file__).read_text(encoding="utf-8")
    assert "def next_refdes" in Path(gerview.__file__).read_text(encoding="utf-8")
    assert 'action == "merge-cad-bom"' in job_src or "merge-cad-bom" in job_src
    assert 'action == "insert"' in job_src
    assert "yamaha-export" in job_src
    assert "def sort_for_run" in Path(gerview.__file__).read_text(encoding="utf-8")
    assert "def rotate_align" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def shift_named_layer" in Path(cam_ops.__file__).read_text(encoding="utf-8")
    assert "def rotate_layers_about" in Path(cam_ops.__file__).read_text(encoding="utf-8")
    assert 'action == "apply-lib"' in job_src
    assert 'action == "mes-job"' in job_src
    assert 'action == "simplify-bom"' in job_src
    assert 'action == "backup-dir"' in job_src
    assert 'action == "precheck-bom"' in job_src
    assert "def apply_lib_to_selected" in Path(library.__file__).read_text(encoding="utf-8")
    assert "def write_mes_job" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def dwg_converter_commands" in Path(dxf_io.__file__).read_text(encoding="utf-8")
    assert "dwgread" in Path(dxf_io.__file__).read_text(encoding="utf-8")
    assert '"-O"' in Path(dxf_io.__file__).read_text(encoding="utf-8")
    assert 'action == "extract-centers"' in job_src or "extract-centers" in job_src
    assert "extract-bga" in job_src
    assert "feeder-setup" in job_src
    assert "def extract_pad_centers" in Path(board_ops.__file__).read_text(encoding="utf-8")
    assert "def write_feeder_setup" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "AM_SAMPLE_COUNT" in Path(gerview.__file__).read_text(encoding="utf-8")
    assert "ysup-export" in job_src
    assert "siemens-group" in job_src
    assert "mes-report" in job_src
    assert "db-save" in job_src
    assert "extract-isolated" in job_src
    assert "extract-same-material" in job_src
    assert "def write_ysup_program" in Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "def write_siemens_group" in Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "def write_mes_report" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def save_job_db" in Path(archive.__file__).read_text(encoding="utf-8")
    assert "def extract_same_material" in Path(board_ops.__file__).read_text(encoding="utf-8")
    assert "SR_RE" in Path(ROOT / "gerber_ocr" / "gerber.py").read_text(encoding="utf-8")
    assert "looks_like_excellon" in Path(ROOT / "gerber_ocr" / "excellon.py").read_text(encoding="utf-8")
    assert "extract-fiducials" in job_src
    assert "juki-export" in job_src
    assert "centroid-export" in job_src
    assert "panasonic-export" in job_src
    assert "fuji-export" in job_src
    assert "layer-scale" in job_src
    assert "def for_run" in Path(gerview.__file__).read_text(encoding="utf-8")
    assert "def is_skipped" in Path(gerview.__file__).read_text(encoding="utf-8")
    assert "def scale_named_layer" in Path(cam_ops.__file__).read_text(encoding="utf-8")
    assert "file_function" in Path(ROOT / "gerber_ocr" / "gerber.py").read_text(encoding="utf-8")
    assert "_x2_named_pads" in Path(ROOT / "gerber_ocr" / "pads.py").read_text(encoding="utf-8")
    assert "current_c" in Path(ROOT / "gerber_ocr" / "gerber.py").read_text(encoding="utf-8")
    assert "def write_juki_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def extract_fiducials" in Path(board_ops.__file__).read_text(encoding="utf-8")
    assert "ipc356-import" in job_src
    assert "def parse_ipc356_text" in Path(ROOT / "gerber_ocr" / "netlist.py").read_text(encoding="utf-8")
    assert "ipc2581-import" in job_src
    assert "odb-import" in job_src
    assert "kitting-check" in job_src
    assert "def parse_ipc2581" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def write_kitting_list" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "pnp-import" in job_src
    assert "gencad-import" in job_src
    assert "def parse_gencad" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "idf-import" in job_src
    assert "def parse_idf" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "dsn-import" in job_src
    assert "def parse_specctra" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "midx" in Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "stock-import" in job_src
    assert "odb-pads" in job_src
    assert "ipc2581-layers" in job_src
    assert "shortage" in job_src
    assert "def gerber_from_odb_features" in Path(ROOT / "gerber_ocr" / "odb.py").read_text(encoding="utf-8")
    assert "def load_inventory" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def apply_layer_roles" in Path(cam_ops.__file__).read_text(encoding="utf-8")
    assert "pads-import" in job_src
    assert "gbrjob-apply" in job_src
    assert "ipc2581-pads" in job_src
    assert "mycronic-export" in job_src
    assert "samsung-export" in job_src
    assert "def parse_pads_ascii" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_gbrjob" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def write_mycronic_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def write_samsung_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "eagle-import" in job_src
    assert "orcad-import" in job_src
    assert "siplace-export" in job_src
    assert "def parse_eagle_mnt" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_orcad_max" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def write_siplace_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "assembleon-export" in job_src
    assert "universal-export" in job_src
    assert "def write_assembleon_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def write_universal_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "mes-import" in job_src
    assert "def load_mes_ticket" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "cadence-import" in job_src
    assert "def parse_cadence" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "ipc2581-panel" in job_src
    assert "odb-panel" in job_src
    assert "aoi-export" in job_src
    assert "def parse_ipc2581_panel" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def write_aoi_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "assign-nozzle" in job_src
    assert "nozzle-setup" in job_src
    assert "kicad-import" in job_src
    assert "zuken-import" in job_src
    assert "spi-export" in job_src
    assert "def assign_nozzles" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def write_nozzle_setup" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def parse_kicad_pos" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_zuken_fte" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_odb_profile_box" in Path(ROOT / "gerber_ocr" / "odb.py").read_text(encoding="utf-8")
    assert "def write_spi_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "fiducial-export" in job_src
    assert "badmark-export" in job_src
    assert "def write_fiducial_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def parse_kicad_nets" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_odb_tools_text" in Path(ROOT / "gerber_ocr" / "odb.py").read_text(encoding="utf-8")
    assert "skip-import" in job_src
    assert "assign-head" in job_src
    assert "def load_skip_list" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def assign_heads" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "altium-import" in job_src
    assert "easyeda-import" in job_src
    assert "expedition-import" in job_src
    assert "proteus-import" in job_src
    assert "changeover" in job_src
    assert "assign-height" in job_src
    assert "assign-feeder" in job_src
    assert "europlacer-export" in job_src
    assert "nozzle-list" in job_src
    assert "def parse_altium_pnp" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_expedition" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_proteus_pnp" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def write_changeover" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def assign_feeders" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def parse_odb_eda_text" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def load_nozzle_types" in Path(library.__file__).read_text(encoding="utf-8")
    assert "diptrace-import" in job_src
    assert "pcad-import" in job_src
    assert "optimize-path" in job_src
    assert "ipulse-export" in job_src
    assert "essemtec-export" in job_src
    assert "neoden-export" in job_src
    assert "def parse_diptrace_pnp" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_pcad_ascii" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def optimize_path" in Path(gerview.__file__).read_text(encoding="utf-8")
    assert "def write_ipulse_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "target-import" in job_src
    assert "pulsonix-import" in job_src
    assert "hyperlynx-import" in job_src
    assert "autotronik-export" in job_src
    assert "quad-export" in job_src
    assert "assign-station" in job_src
    assert "fiducial-origin" in job_src
    assert "polar-from-pads" in job_src
    assert "def parse_target3001" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_pulsonix" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_hyperlynx" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def assign_stations" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def origin_from_fiducials" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def stamp_polar_from_pads" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def write_autotronik_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def write_quad_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "assign-slot" in job_src
    assert "apply-polarity" in job_src
    assert "boardstation-import" in job_src
    assert "charmhigh-export" in job_src
    assert "mirae-export" in job_src
    assert "def assign_slots" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def apply_polarity" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def parse_boardstation" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def write_charmhigh_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def write_mirae_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "lpkf-export" in job_src
    assert "def write_lpkf_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def parse_kicad_pcb" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_eagle_brd" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "designspark-import" in job_src
    assert "geda-import" in job_src
    assert "openpnp-export" in job_src
    assert "def parse_designspark_pnp" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_geda_pcb" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def write_openpnp_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "librepcb-import" in job_src
    assert "mentor-import" in job_src
    assert "novastar-export" in job_src
    assert "liteplacer-export" in job_src
    assert "def parse_librepcb_pnp" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_mentor_neu" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def write_novastar_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def write_liteplacer_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "idx-import" in job_src
    assert "manncorp-export" in job_src
    assert "def parse_easyeda_json_text" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_idx_text" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def write_manncorp_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def parse_hpgl_text" in Path(ROOT / "gerber_ocr" / "hpgl.py").read_text(encoding="utf-8")
    assert "eton-export" in job_src
    assert "qihe-export" in job_src
    assert "def write_eton_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def write_qihe_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def parse_rs274d_text" in Path(ROOT / "gerber_ocr" / "rs274d.py").read_text(encoding="utf-8")
    assert "idf-outline" in job_src
    assert "aperture-list" in job_src
    assert "def parse_idf_outline_text" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def write_aperture_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "def append_parsed_layer" in Path(cam_ops.__file__).read_text(encoding="utf-8")
    assert "easyeda-pads" in job_src
    assert "kicad-pads" in job_src
    assert "honde-export" in job_src
    assert "def parse_easyeda_pads_text" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_kicad_pads_text" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def write_honde_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "eagle-pads" in job_src
    assert "diptrace-pads" in job_src
    assert "tm220-export" in job_src
    assert "def parse_eagle_pads_text" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_diptrace_xml_text" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_diptrace_pads_text" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def write_tm220_csv" in Path(job_ops.__file__).read_text(encoding="utf-8")
    assert "gencad-pads" in job_src
    assert "def parse_gencad_pads_text" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "pads-pads" in job_src
    assert "dsn-pads" in job_src
    assert "geda-pads" in job_src
    assert "def parse_pads_ascii_pads_text" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_specctra_pads_text" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")
    assert "def parse_geda_pads_text" in Path(ROOT / "gerber_ocr" / "cad_cam.py").read_text(encoding="utf-8")


def test_excel_table_hooks_in_yamaha():
    ysrc = Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "贴片位置" in ysrc
    assert "load_workbook" in ysrc
    assert "xlrd" in ysrc
    assert "_glued_refdes" in ysrc
    assert "_read_xlsx_rows" in ysrc
    assert "*.xlsx" in CS
    assert "*.xls" in CS


def test_menu_keeps_ocr_and_smt_mes_only():
    src = Path(ROOT / "desktop_win" / "MainForm.cs").read_text(encoding="utf-8")
    job_src = Path(ROOT / "gerber_ocr" / "job_cli.py").read_text(encoding="utf-8")
    assert "item(job, Gv.Grab" not in src
    assert "item(job, Gv.Recognize" not in src
    assert 'Btn("抓坐标"' not in src
    assert 'Btn("识别"' not in src
    assert "item(graphic, Gv.ExtractPadCenter" in src
    assert "item(file, Gv.ImportCrb" in src
    assert "item(file, Gv.ImportYgx" in src
    assert "item(file, Gv.ImportOpt" in src
    assert "item(view, Gv.AllSides" in src
    assert "item(view, Gv.TopSideOnly" in src
    assert "item(view, Gv.BotSideOnly" in src
    assert "void FilterCoordSide" in src
    assert "void FinishProgramImport" in src
    assert "void ApplyProgramSidecar" in src
    assert "void ApplyTilesFile" in src
    filt = src[src.find("void FilterCoordSide") : src.find("void ShowAllSides")]
    assert "PreviewSide" not in filt
    assert "StartPreview" not in filt
    assert "StartPython" not in filt
    show = src[src.find("void ShowAllSides") : src.find("void SetMarkFromPads")]
    assert "PreviewSide" not in show
    assert "StartPreview" not in show
    assert "item(graphic, Gv.SetMark1" in src
    assert "item(graphic, Gv.SetMark4" in src
    assert "void SetMarkFromPads" in src
    assert "void ShowAllSides" in src
    assert "static bool IsMarkLike" in src
    assert "CadBodySize" in CS
    assert "def set_mark_from_pads" in Path(board_ops.__file__).read_text(encoding="utf-8")
    assert "_PATTR_RE" in Path(ROOT / "gerber_ocr" / "smt_prog.py").read_text(encoding="utf-8")
    assert "BodyX" in Path(ROOT / "gerber_ocr" / "smt_prog.py").read_text(encoding="utf-8")
    assert 'action == "set-mark"' in job_src
    assert "item(file, Gv.YamahaExport" in src
    assert "item(file, Gv.PanasonicExport" in src
    assert "item(file, Gv.SamsungExport" in src
    for extra in (
        "ImportOrcad",
        "ImportKicad",
        "ImportEasyeda",
        "EuroplacerExport",
        "NeodenExport",
        "OpenpnpExport",
        "JukiExport",
        "FujiExport",
        "MycronicExport",
        "SiemensGroup",
        "CentroidExport",
    ):
        assert "item(file, Gv.{0}".format(extra) not in src, extra
    assert "crb-import" in job_src
    assert "ygx-import" in job_src
    assert "opt-import" in job_src
    assert "smt-import" in job_src
    assert "def parse_crb_text" in Path(ROOT / "gerber_ocr" / "smt_prog.py").read_text(encoding="utf-8")
    src = Path(ROOT / "desktop_win" / "MainForm.cs").read_text(encoding="utf-8")
    assert "void SilkOcr()" in src
    assert "StartPreview(new[] { _source! }, ocr: false, after: runPadRecog)" in src
    assert "StartPreview(new[] { sample! }, ocr: true, after: AfterGerberImport)" in src
    assert "item(job, Gv.Recognize, SilkOcr)" not in src
    assert "item(job, Gv.AutoMark, SilkOcr)" not in src
    assert "OcrForm" not in src
    assert "void AfterGerberImport()" in src
    assert "_board.GraphicMode = true" in src[src.find("void AfterGerberImport") : src.find("void StartPreview")]
    assert "StartPreview(dlg.FileNames, ocr: true, after: AfterGerberImport)" in src
    assert 'Btn("抓坐标"' not in src
    assert 'Btn("识别"' not in src
    assert "ApplyPreviewStage" in src
    assert "live: msg => ApplyPreviewStage" in src
    assert "ExplorerOpen(" in src
    assert "ExplorerDlg.Open" in src
    assert "new OpenFileDialog" not in src
    silk = src[src.find("void SilkOcr()") : src.find("void ExportAll()")]
    assert "silk-ocr" in silk
    assert "extract: true" in silk
    assert "ocr: true" in silk
    grab = src[src.find("void GrabCoords()") : src.find("bool HasCadOverlay()")]
    assert "extract: true" in grab
    assert src.count("ocr: true") >= 4
    assert "ocr: false, after: runPadRecog" in src
    assert "--extract" in src[src.find("void StartPreview") : src.find("void ApplyPreviewStage")]
    assert "extract-pad-recog" in src
    assert "HasCadOverlay" in src
    assert "extract-pad-recog" in job_src
    assert "AlignCadOverlay" in src
    assert "PreviewCacheArg" in src
    assert "ZoomToMm" in src
    assert "FindNextComp" in src
    assert "FindPrevComp" in src
    assert "IndexOf(needle" in src
    assert "PartPassesFind" in src
    assert "PulseFind" in src
    assert "CadRot += 90" in src
    assert "CadMx *=" in src
    assert "CadSetScale(0.0254" in src
    assert "BeginCadOrigin" in src
    assert "ClickTool = \"cadorg\"" in src
    assert "void CadWorld" in CS
    assert "extra[\"cad\"] = extra.get(\"cad\") or \"PNP\"" in Path(ROOT / "gerber_ocr" / "job_ops.py").read_text(encoding="utf-8")
    assert "match == \"PNP\"" in src
    assert "def pads_from_view_layers" in Path(ROOT / "gerber_ocr" / "pad_geom.py").read_text(encoding="utf-8")
    assert "def align_cad_to_pads" in Path(ROOT / "gerber_ocr" / "job_ops.py").read_text(encoding="utf-8")
    assert "def apply_cad_xform" in Path(ROOT / "gerber_ocr" / "job_ops.py").read_text(encoding="utf-8")
    assert "def cad_world_pos" in Path(ROOT / "gerber_ocr" / "job_ops.py").read_text(encoding="utf-8")
    assert "cad-xform" in job_src
    assert "align-cad-pads" in job_src
    assert "if (n > 0) LoadParts(outp)" not in src
    assert "FirstPadLayerName" in src
    assert "IsPasteGrabName" in src
    assert "def prefer_pad_layer_name" in Path(ROOT / "gerber_ocr" / "view_layers.py").read_text(encoding="utf-8")
    assert "layer-rot90" in src
    assert "layer-flip-vis" in src
    assert "def rot90_visible_layers" in Path(ROOT / "gerber_ocr" / "cam_ops.py").read_text(encoding="utf-8")
    assert "def _layer_role" in Path(ROOT / "gerber_ocr" / "pad_geom.py").read_text(encoding="utf-8")
    pg = Path(ROOT / "gerber_ocr" / "pad_geom.py").read_text(encoding="utf-8")
    assert "MIN_PAD_EDGE = 0.15" in pg
    assert "def match_pad_rotation" in pg
    assert "--seed-boxes" in src
    assert "--seed-boxes" in Path(ROOT / "gerber_ocr" / "__main__.py").read_text(encoding="utf-8")
    assert "layer-rot90" in job_src
    assert "DrawPolygon" in CS
    assert "DrawPolarDot" in CS
    assert "static string LayerKey" in src
    assert "def pad_overlay_prims" in pg
    assert "def layer_display_name" in Path(ROOT / "gerber_ocr" / "view_layers.py").read_text(encoding="utf-8")
    assert "def write_program_sidecars" in Path(ROOT / "gerber_ocr" / "smt_prog.py").read_text(encoding="utf-8")
    assert "write_program_sidecars" in job_src
    assert "PcbW" in CS
    assert "SetPanelGhosts" in CS
    assert "DrawPcbFrame" in CS
    assert "TopSideOnly" in CS
    assert "BotSideOnly" in CS
    assert "p.Rot + pr" in CS
    assert "HitsGraphic" in CS
    assert "gp.Pts" in src[src.find("void AlignCadOverlay") : src.find("void GuessArray")]
    assert "add(Gv.ExtractLamp, ExtractLampPads)" in src
    assert "ReloadBoardGraphics" in src
    assert "reloadParts" in src
    assert "RotateSameCode" in src
    assert "RotSameCode90" in src
    rot = src[src.find("void RotateSelected") : src.find("void RotateSameCode")]
    assert "p.W = p.H" not in rot
    assert "p.Rot + deg" in rot
    assert "add(Gv.AlignPad, AlignPads)" in src
    assert '"extract-lamp"' in job_src
    assert '"extract-isolated"' in job_src
    lamp = Path(ROOT / "gerber_ocr" / "job_cli.py").read_text(encoding="utf-8")
    assert "extract-same-size" in lamp[lamp.find("if action in (") : lamp.find("elif not pads and cache_pads")]

def test_drop_helpers_have_no_tk():
    src = Path(dnd.__file__).read_text(encoding="utf-8")
    assert "split_drop_data" in src
    assert "uris_to_paths" in src
    assert "tkinter" not in src
    assert "DragDrop" in CS
    assert "FileDrop" in CS
