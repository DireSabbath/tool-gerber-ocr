namespace GerberOcr.Desktop;

static class Gv
{
    public const string Title = "Gerber 位号识别";
    public const string OpenFile = "打开文件";
    public const string ClearLayers = "清空图层";
    public const string LayersCleared = "已清空图层";
    public const string SilkOcr = "识别丝印";
    public const string SilkTip = "读取丝印层上的 R12、C10 等文字，写到坐标位号。导出 CSV 第一列就是这些名字。";
    public const string SilkNone = "丝印上没读到位号。请确认有丝印层（GTO / SY），再点识别丝印。";
    public const string PickComp = "选中元件";
    public const string Locate = "元件定位";
    public const string NoParts = "没有元件";
    public const string FrontView = "主视图 正面";
    public const string BackView = "子视图 反面";
    public const string LockCross = "锁定十字";
    public const string OverlayImported = "已导入图纸";
    public const string ToClip = "到剪贴板";
    public const string CopiedClip = "已复制到剪贴板";
    public const string Positive = "正片";
    public const string Negative = "负片";
    public const string GraphicMarquee = "光绘框选";
    public const string Export = "导出";
    public const string Selected = "已选";
    public const string FileLoading = "文件加载中";
    public const string CrossFollow = "十字跟随";
    public const string NoGerber = "未找到 Gerber 文件";
    public const string EditedComp = "已编辑元件";
    public const string FileImport = "文件导入";
    public const string ImportGerber = "导入 Gerber";
    public const string CoordLayer = "坐标层";
    public const string Rs274 = "RS-274X Gerber";
    public const string LayerHidden = "图层已隐藏";
    public const string LayerShown = "图层已显示";
    public const string MarqueeMissPads = "框选范围内没有焊盘（需框住焊盘中心）";
    public const string ClickMissPad = "未点中焊盘（可点击焊盘位置，或按住左键框选）";
    public const string BoxedPads = "已框选焊盘";
    public const string PickLayerFirst = "请先点击左侧图层名选中图层，再选择焊盘";
    public const string LayerHiddenPick = "选中图层当前不可见，请勾选显示";
    public const string AllSides = "全部面";
    public const string TopSideOnly = "仅T面";
    public const string BotSideOnly = "仅B面";
}
