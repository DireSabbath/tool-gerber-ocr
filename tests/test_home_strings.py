from pathlib import Path

def test_home_and_new_modules_keep_product_title():
    from gerber_ocr import archive, bench, desktop, dnd, dxf_io, home, layer_ops, layer_panel, library, packages, panel, viewer_tools, view_input, yamaha
    assert home.APP_TITLE == "Gerber 位号识别"
    assert desktop.APP_TITLE == "Gerber 位号识别"
    assert viewer_tools.APP_TITLE == "Gerber 位号识别"
    for mod in (home, yamaha, dxf_io, panel, desktop, archive, packages, layer_ops, viewer_tools, library, layer_panel, bench, dnd, view_input):
        src = Path(mod.__file__).read_text(encoding="utf-8")
        assert "cad与bom" not in src
        assert "by_QQ" not in src
    src = Path(home.__file__).read_text(encoding="utf-8")
    for s in ("选择BOM文件", "转化yamahaCAD模板", "转化yamahaBOM模板", "处理Gerber或Dxf", "合并CAD与BOM", "目录备份", "查看PDF与坐标", "导入设备库"):
        assert s in src
    tools = Path(viewer_tools.__file__).read_text(encoding="utf-8")
    for s in ("打开文件", "清空图层", "存档", "读档", "选中元件", "相对坐标", "焊盘反识别", "正反拼板", "任意角度示教", "编辑元件", "复制画面", "导入图纸", "导入BOM", "一键反选", "同类元件", "删除空位号", "重复位号标注", "导入球位", "导出球位", "元件定位", "光绘动作", "元件动作", "光绘全选中", "提取选中焊盘中心", "提取相同尺寸焊盘", "提取孤立焊盘", "一键提取灯板", "元件中心对齐焊盘", "元件全选中", "一键反选光绘", "选中同站位", "选中同部基准", "选中同坏板标记", "用户数据库", "COMMON数据库", "移动量", "主视图 正面", "子视图 反面", "插入", "跟随鼠标旋转", "查找元件", "跳到序号", "锁定十字", "从拼块填入", "已记下对齐点1", "图纸已对齐", "已记下旋转点1", "图纸已旋转对齐", "已导入图纸", "F5步进", "到剪贴板", "已复制到剪贴板", "供料器", "吸嘴", "标记帮助", "元件帮助", "应用正反坐标", "局部", "保存（S）", "x={x:.3f}:y={y:.3f}", "自动示教 检查结果", "因无法继续而未执行", "库号码", "坐标核对", "已核对", "全部核对 OK", "导入坐标核对", "选择已另存的 DXF", "逆设置", "已设置", "已复制并设置", "PDF 信息", "页数", "图样名", "错误内容", "基准角", "放置角"):
        assert s in tools
    assert "独立识别" in tools
    assert "图层合并" in tools
    assert "XOR 合并差" in tools
    assert "库号码" in tools
    assert "镜像正面" in tools
    assert "生产线" in tools
    assert "机器控制" in tools
    assert "已设置机器控制" in tools
    assert "def open_machine_control" in tools
    pkg = Path(packages.__file__).read_text(encoding="utf-8")
    for s in ("负压确认", "提前取料", "传送装置Y轴速度", "传送电机的速度（%）", "运行模式", "跳过重试", "贴装/正式点胶"):
        assert s in pkg
    desk = Path(desktop.__file__).read_text(encoding="utf-8")
    assert "块复制" in desk
    assert "几何匹配" in desk
    assert "已导入BOM" in desk
    assert "导入BOM" in desk
    assert "导入PDF" in desk
    assert "状态栏显示绝对坐标" in desk
    assert "光绘框选" in desk
    assert "元件框选" in desk
    assert "Ctrl框选元件" in desk
    assert "Alt框选光绘" in desk
    assert "解析" in desk
    assert "移动量" in desk
    assert "90度R" in desk
    assert "隐藏阵列" in desk
    assert "从拼块填入" in desk
    assert "F9两点对齐" in desk
    assert "到剪贴板" in desk
    assert "方法1 确认扩展" in desk
    assert "方法2 块复制" in desk
    assert "查找元件" in desk
    assert "跳到序号" in desk
    assert "锁定十字" in desk
    assert "导出" in desk
    assert "跟随鼠标旋转" in desk
    assert "已选" in desk
    assert "松开完成" in desk
    assert "测距" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "正片（暗层）" in Path(layer_panel.__file__).read_text(encoding="utf-8")
    assert "用户数据库" in Path(library.__file__).read_text(encoding="utf-8")
    assert "COMMON数据库" in Path(library.__file__).read_text(encoding="utf-8")
    assert "Ball元件" in Path(packages.__file__).read_text(encoding="utf-8")
    assert "简易BGA" in Path(packages.__file__).read_text(encoding="utf-8")
    assert "简易倒装片" in Path(packages.__file__).read_text(encoding="utf-8")
    assert "含样品" in desk
    assert "图元，容差" in desk
    assert "已全选" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "删除选中元件" in desk
    ysrc = Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "检测到问题" in ysrc
    assert "仍然继续" in ysrc
    assert "取消（先处理）" in ysrc
    assert "同名 .dxf" in Path(dxf_io.__file__).read_text(encoding="utf-8")
    assert "1-yg200" in Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "YSUPLine3-555" in ysrc
    assert "ysup_line_path" in ysrc
    assert "雅马哈数据库" in Path(home.__file__).read_text(encoding="utf-8")
    assert "part_from_fdx_row" in Path(library.__file__).read_text(encoding="utf-8")
    assert "invert_pick_angle" in Path(packages.__file__).read_text(encoding="utf-8")
    assert "ysup_line_path" in Path(viewer_tools.__file__).read_text(encoding="utf-8")

    assert "_show_common_db" in Path(home.__file__).read_text(encoding="utf-8")
    assert "COMMON\u6570\u636e\u5e93" in Path(home.__file__).read_text(encoding="utf-8")
    assert "数据准备中" in Path(desktop.__file__).read_text(encoding="utf-8")
    assert "_paint_load_hud" in Path(desktop.__file__).read_text(encoding="utf-8")
    assert "已提取元件" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "已清空" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "90度R" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "merge_done_text" in Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "合并完成" in Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "BOM组" in Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "文件加载中" in Path(desktop.__file__).read_text(encoding="utf-8")

    assert "<ButtonPress-2>" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "def _lpress" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "_drain_job" in Path(desktop.__file__).read_text(encoding="utf-8")

    assert "_dual_comp_menu" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "_dual_gfx_menu" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "元件动作" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "光绘框选" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    home_src = Path(home.__file__).read_text(encoding="utf-8")
    assert "askopenfilename" in home_src[home_src.find("def _view_pdf"):]
    assert "import_overlay(path)" in home_src
    assert "withdraw()" in home_src
    assert "master=self.root" in home_src
    assert "launch_winforms" in home_src[home_src.find("def _launch_cad"):home_src.find("def _open_drawings")]
    assert "winforms_argv" in home_src
    assert ".3f} mm" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "删除选中光绘" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "已示教位置" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "拼块信息" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "已设零点" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "十字跟随" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "已反识别" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "_jump_tile" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "x+" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "X+" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "struct.pack" in Path(yamaha.__file__).read_text(encoding="utf-8")

    assert "中心 (" in Path(viewer_tools.__file__).read_text(encoding="utf-8")

    desk = Path(desktop.__file__).read_text(encoding="utf-8")
    i = desk.find("comp = tk.Menu(menu, tearoff=0, font=FONT_UI)")
    j = desk.find('menu.add_cascade(label="元件动作"', i)
    block = desk[i:j]
    for s in ("同类元件", "一键同宽高", "选中同位号", "选中同编码", "选中同规格"):
        assert s in block
    tools = Path(viewer_tools.__file__).read_text(encoding="utf-8")
    for s in ("已复制画面", "已选同类", "已同宽高", "已删除空位号", "重复位号"):
        assert s in tools

    desk = Path(desktop.__file__).read_text(encoding="utf-8")
    assert "已扩展" in desk
    assert "已块复制" in desk
    tools = Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert 'flash(f"F5步进 {step:g}")' in tools

    tools = Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "自定义旋转" in tools
    assert "已任意角度示教" in tools
    assert "取消跟随旋转" in tools

    assert "_dual_xy_mm" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "_dual_local_zoom" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "def _hover" in Path(viewer_tools.__file__).read_text(encoding="utf-8")

    assert "def copy_and_set" in Path(library.__file__).read_text(encoding="utf-8")
    assert "已复制并设置" in Path(viewer_tools.__file__).read_text(encoding="utf-8")

    assert "apply_taught_angle" in Path(packages.__file__).read_text(encoding="utf-8")
    assert "def _teach_pattern_name" in Path(viewer_tools.__file__).read_text(encoding="utf-8")

    assert "ysup_count_line" in Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "\u8d34\u88c5\u70b9\u6570" in Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "def _fit_local" in Path(viewer_tools.__file__).read_text(encoding="utf-8")

    assert "def apply_back_mirror" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "\u5df2\u5e94\u7528\u53cd\u9762\u955c\u50cf" in Path(viewer_tools.__file__).read_text(encoding="utf-8")

    assert "def merge_result_lines" in Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "show_merge_result" in Path(home.__file__).read_text(encoding="utf-8")
    assert "CAD\u6709/BOM\u65e0" in Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "def show_export_list" in Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "YSFD" in Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "show_export_list" in Path(home.__file__).read_text(encoding="utf-8")
    assert "def time_parse" in Path(bench.__file__).read_text(encoding="utf-8")
    assert "cmd_bench" in Path(__import__("gerber_ocr.__main__", fromlist=["main"]).__file__).read_text(encoding="utf-8")
    assert "open_placement_list()" in Path(viewer_tools.__file__).read_text(encoding="utf-8").split("def apply_front_back", 1)[1]
    assert "\u57fa\u51c6\uff08" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "{ox:.3f},{oy:.3f}" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "def _flash_status" in Path(home.__file__).read_text(encoding="utf-8")
    assert "\u5df2\u8f7d\u5165" in Path(home.__file__).read_text(encoding="utf-8")
    assert "\u5df2\u5907\u4efd\u5230" in Path(home.__file__).read_text(encoding="utf-8")
    assert "def ellipse_points" in Path(dxf_io.__file__).read_text(encoding="utf-8")
    assert "expand_insert" in Path(dxf_io.__file__).read_text(encoding="utf-8")
    desk_src = Path(desktop.__file__).read_text(encoding="utf-8")
    i = desk_src.find("def _apply_loaded")
    j = desk_src.find("def _index_pad_shapes")
    assert "showinfo" not in desk_src[i:j]
    assert "_flash_hud(dxf_note)" in desk_src[i:j]
    assert "\u5df2\u5bfc\u5165 DXF" in desk_src
    assert "callable(flash) and msg" in Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "def write_binary_dxf" in Path(dxf_io.__file__).read_text(encoding="utf-8")
    assert "AutoCAD Binary DXF" in Path(dxf_io.__file__).read_text(encoding="utf-8")
    tools = Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "a.visible = False" in tools
    assert "b.visible = False" in tools
    assert "\u5e93\u53f7\u7801[]\u7269\u6599\u7f16\u7801[]" in tools
    i = tools.find("def reverse_sot")
    j = tools.find("def open_bga_editor")
    assert "showinfo" not in tools[i:j]


def test_excel_table_hooks_in_home_and_yamaha():
    from gerber_ocr import home, yamaha
    home_src = Path(home.__file__).read_text(encoding="utf-8")
    i = home_src.find("def _pick_csv")
    j = home_src.find("def _process_bom")
    assert "*.xlsx" in home_src[i:j]
    assert "*.xls" in home_src[i:j]
    ysrc = Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "\u8d34\u7247\u4f4d\u7f6e" in ysrc
    assert "load_workbook" in ysrc
    assert "xlrd" in ysrc
    assert "_glued_refdes" in ysrc
    assert "_read_xlsx_rows" in ysrc
    assert "_read_xls_rows" in ysrc


def test_drop_and_empty_gerber_hud_hooks():
    from gerber_ocr import desktop, dnd, home
    home_src = Path(home.__file__).read_text(encoding="utf-8")
    assert "csv\u6216Excel" in home_src
    assert "def _ingest_tables" in home_src
    assert "bind_file_drop" in home_src
    desk = Path(desktop.__file__).read_text(encoding="utf-8")
    assert "def _on_os_drop" in desk
    i = desk.find("def _load_files")
    j = desk.find("from .archive import is_archive")
    assert "showerror" not in desk[i:j]
    assert "\u672a\u627e\u5230 Gerber \u6587\u4ef6" in desk[i:j]
    assert "bind_file_drop" in Path(dnd.__file__).read_text(encoding="utf-8")
    assert "split_drop_data" in Path(dnd.__file__).read_text(encoding="utf-8")
    assert "_bind_x11_xdnd" in Path(dnd.__file__).read_text(encoding="utf-8")
    assert "send_xdnd_drop" in Path(dnd.__file__).read_text(encoding="utf-8")


def test_drop_folder_hud_string_in_desktop():
    from gerber_ocr import desktop
    desk = Path(desktop.__file__).read_text(encoding="utf-8")
    i = desk.find("def _on_os_drop")
    j = desk.find("def _load_files")
    assert "\u5df2\u62d6\u5165" in desk[i:j]
    assert "len(files)" in desk[i:j]


def test_delete_hud_strings_in_desktop_and_tools():
    from gerber_ocr import desktop, viewer_tools
    desk = Path(desktop.__file__).read_text(encoding="utf-8")
    tools = Path(viewer_tools.__file__).read_text(encoding="utf-8")
    i = desk.find("def _delete_boxed")
    j = desk.find("def _nudge_angle")
    assert "askokcancel" not in desk[i:j]
    assert "\u5220\u9664\u9009\u4e2d\u5143\u4ef6" in desk[i:j]
    assert "\u5df2\u5220\u9664\u9f20\u6807\u4e0b\u5143\u4ef6" in tools
    assert "\u64a4\u9500\u5df2\u5220\u9664\u710a\u76d8" in tools
    di = tools.find("def _dual_delete_boxed")
    dj = tools.find("def _dual_nearest_at")
    assert di != -1 and dj != -1
    assert "askokcancel" not in tools[di:dj]
    assert "\u5220\u9664\u9009\u4e2d\u5143\u4ef6" in tools[di:dj]
    assert "def _dual_on_delete" in tools
    assert "def _dual_undo_pads" in tools
    assert "win.bind(\"<Shift-Delete>\"" in tools
    assert "win.bind(\"<Control-z>\"" in tools


def test_ysup_lib_table_and_board_entry_hooks():
    from gerber_ocr import desktop, home, library, viewer_tools
    lib = Path(library.__file__).read_text(encoding="utf-8")
    assert "pack_lib_table" in lib
    assert "FEEDER_TYPES" in lib
    assert "def set_lib_cell" in lib
    assert "def bind_lib_table_edit" in lib
    assert "def begin_lib_cell_edit" in lib
    assert "def load_feeder_types" in lib
    assert "def save_feeder_types" in lib
    assert "def open_feeder_catalog" in lib
    assert "元件类别" in lib
    assert "R0805" in lib
    assert "R1806" in lib
    assert "FULL_YSUP_LIB_EDITOR = False" in lib
    assert "不需要完整 YSUP 元件库编辑器" in lib
    tools = Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "进板方式" in tools
    assert "def rotate_board_entry" in tools
    assert "def set_board_entry" in tools
    assert "def open_board_entry" in tools
    assert "def _mirror_under_cursor" in tools
    assert "ttk.Combobox" in tools
    assert "FEEDER_TYPES" in tools
    assert "load_feeder_types" in tools
    assert "open_feeder_catalog" in tools
    assert "不需要完整 YSUP 元件库编辑器" in tools
    assert "供料器种类" in tools
    assert 'self.rotate_board_entry()' in tools
    desk = Path(desktop.__file__).read_text(encoding="utf-8")
    assert "进板方式" in desk
    assert "open_board_entry" in desk
    assert "没有元件" in desk
    home_src = Path(home.__file__).read_text(encoding="utf-8")
    assert "pack_lib_table" in home_src
    assert "open_feeder_catalog" in home_src
    assert "供料器种类" in home_src
    assert "双击单元格可改供料器和元件类别" in home_src
    assert "lib_row_text" not in home_src[home_src.find("def _show_common_db"):home_src.find("def _import_fdx")]


def test_work_table_and_nozzle_type_hooks():
    from gerber_ocr import yamaha, viewer_tools
    ysrc = Path(yamaha.__file__).read_text(encoding="utf-8")
    assert "A工作台" in ysrc
    assert "B工作台" in ysrc
    assert "TYPE-201" in ysrc
    assert "def ysup_work_table" in ysrc
    assert "def stamp_work_table" in ysrc
    tools = Path(viewer_tools.__file__).read_text(encoding="utf-8")
    assert "工作台" in tools
    assert "TYPE-201" in tools
    assert "stamp_work_table(front" in tools
    assert "stamp_work_table(back" in tools
    assert 'back=bool(st.get("mirror"))' in tools
    i = tools.find("def _dual_comp_menu")
    j = tools.find("def _dual_gfx_menu")
    block = tools[i:j]
    assert "编辑元件" in block
    assert "机器控制" in block
    assert "已编辑元件" in tools
    from gerber_ocr.export import CSV_FIELDS
    assert "工作台" in CSV_FIELDS and "TYPE" in CSV_FIELDS
