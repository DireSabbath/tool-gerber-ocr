using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Text;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

sealed class MainForm : Form
{
    public const string AppTitle = "Gerber 位号识别";

    readonly Args _args;
    readonly BoardPanel _board = new();
    readonly BoardPanel _sub = new();
    readonly SplitContainer _split = new();
    readonly Label _mainFace = new();
    readonly Label _subFace = new();
    readonly StatusStrip _status = new();
    readonly ToolStripStatusLabel _rel = new();
    readonly ToolStripStatusLabel _scale = new();
    readonly ToolStripStatusLabel _layerName = new();
    readonly ToolStripStatusLabel _meta = new();
    readonly ListView _layers = new();
    readonly ListView _coords = new();
    readonly Label _moveHint = new();
    readonly Timer _aaFastTimer = new() { Interval = 16 };
    readonly Timer _aaTimer = new() { Interval = 120 };
    bool _busy;
    bool _previewLive;
    bool _tileBusy;
    bool _aaPending;
    Process? _tileServer;
    string? _source;
    string? _previewPng;
    string[] _files = Array.Empty<string>();
    string _side = "T";
    bool _sideFilter;
    string _coordSide = "";
    readonly List<GraphicPad> _overlayUndo = new();
    string _padUndoDir = Path.Combine(Path.GetTempPath(), "gerber-ocr-pad-undo");
    Label? _entryHint;
    double _moveMm = 0.010;
    ArrayForm? _array;
    bool _coordSync;
    readonly Dictionary<string, string> _layerViewKind = new(StringComparer.OrdinalIgnoreCase);
    double _crossX;
    double _crossY;
    string _tileTable = "";
    bool _includeSamples = true;
    double _primTol = 0.02;
    readonly List<int> _findHits = new();
    int _findAt;
    double _cadOx;
    double _cadOy;

    public MainForm(Args args)
    {
        _args = args;
        Text = AppTitle;
        Width = 1280;
        Height = 720;
        MinimumSize = new Size(960, 600);
        BackColor = Color.Black;
        StartPosition = FormStartPosition.CenterScreen;
        KeyPreview = true;

        var toolbar = BuildToolbar();
        toolbar.Dock = DockStyle.Top;

        var move = BuildMoveEntry();
        move.Dock = DockStyle.Top;

        _status.SizingGrip = false;
        _status.LayoutStyle = ToolStripLayoutStyle.Table;
        _status.BackColor = UiChrome.Status;
        _status.Renderer = new DarkToolStripRenderer();
        _rel.Name = "xLocationToolStripStatusLabel";
        _rel.AutoSize = false;
        _rel.Width = 520;
        _rel.ForeColor = UiChrome.Text;
        _rel.Text = "相对坐标: (0.000, 0.000) [基准（0.000,0.000）]";
        _scale.Name = "scaleToolStripStatusLabel";
        _scale.AutoSize = false;
        _scale.Width = 100;
        _scale.ForeColor = UiChrome.Green;
        _scale.Text = "缩放 0.00 px/mm";
        _layerName.Name = "LayerNameToolStripStatusLabel";
        _layerName.AutoSize = false;
        _layerName.Width = 160;
        _layerName.ForeColor = UiChrome.Text;
        _layerName.Text = "";
        _meta.Name = "toolStripStatusLabel2";
        _meta.AutoSize = false;
        _meta.ForeColor = UiChrome.Text;
        _meta.Spring = true;
        _meta.TextAlign = ContentAlignment.MiddleRight;
        _meta.Text = "元件定位0/0:库号码[]物料编码[]规格型号[]角度[] [焊盘]基准角[]放置角[]";
        _status.Items.Add(_rel);
        _status.Items.Add(_scale);
        _status.Items.Add(_layerName);
        _status.Items.Add(_meta);

        StyleList(_layers);
        _layers.Columns.Add("图层", 140);
        _layers.Columns.Add("数量", 50);
        _layers.Dock = DockStyle.Fill;
        _layers.HeaderStyle = ColumnHeaderStyle.None;
        _layers.DrawSubItem -= UiChrome.PaintListSubItem;
        _layers.DrawSubItem += PaintLayerSubItem;
        _layers.MouseClick += OnLayerMouseClick;
        _layers.SelectedIndexChanged += (_, _) => SyncGraphicLayer();
        _layers.MouseDoubleClick += OnLayerDoubleClick;
        _layers.MouseUp += OnLayerRightClick;

        StyleList(_coords);
        _coords.LabelEdit = true;
        _coords.HideSelection = false;
        _coords.MultiSelect = true;
        _coords.Columns.Add("位号", 70);
        _coords.Columns.Add("X", 70);
        _coords.Columns.Add("Y", 70);
        _coords.Dock = DockStyle.Fill;
        _coords.HeaderStyle = ColumnHeaderStyle.None;
        _coords.AfterLabelEdit += OnCoordLabelEdit;
        _coords.MouseDoubleClick += OnCoordDoubleClick;
        _coords.SelectedIndexChanged += (_, _) => OnCoordSel();

        var tabBar = new FlowLayoutPanel
        {
            Dock = DockStyle.Top,
            Height = 28,
            BackColor = UiChrome.Bar,
            Padding = new Padding(4, 2, 4, 2),
        };
        var tabLayers = DarkTab("图层", true);
        var tabCoords = DarkTab("坐标", false);
        var layerPage = WrapList("图层", "数量", _layers);
        var coordPage = WrapList("位号", "X / Y", _coords);
        coordPage.Visible = false;
        tabLayers.Click += (_, _) =>
        {
            layerPage.Visible = true;
            coordPage.Visible = false;
            tabLayers.BackColor = UiChrome.Header;
            tabLayers.ForeColor = UiChrome.Yellow;
            tabCoords.BackColor = UiChrome.FlatBtn;
            tabCoords.ForeColor = UiChrome.Text;
        };
        tabCoords.Click += (_, _) =>
        {
            layerPage.Visible = false;
            coordPage.Visible = true;
            tabCoords.BackColor = UiChrome.Header;
            tabCoords.ForeColor = UiChrome.Yellow;
            tabLayers.BackColor = UiChrome.FlatBtn;
            tabLayers.ForeColor = UiChrome.Text;
        };
        tabBar.Controls.Add(tabLayers);
        tabBar.Controls.Add(tabCoords);

        var left = new Panel { Dock = DockStyle.Left, Width = 240, BackColor = UiChrome.Panel };
        left.Controls.Add(layerPage);
        left.Controls.Add(coordPage);
        left.Controls.Add(tabBar);

        _board.Dock = DockStyle.Fill;
        _sub.Name = "pcbImagePanelBack";
        _sub.Dock = DockStyle.Fill;
        _sub.LockCross = false;
        _sub.ShowMarkers = false;
        _split.Dock = DockStyle.Fill;
        _split.Orientation = Orientation.Horizontal;
        _split.BackColor = Color.Black;
        _split.SplitterWidth = 6;
        _split.Panel2MinSize = 80;
        _split.Panel2Collapsed = true;
        _mainFace.Text = Gv.FrontView;
        _mainFace.Dock = DockStyle.Top;
        _mainFace.Height = 18;
        _mainFace.ForeColor = UiChrome.Yellow;
        _mainFace.BackColor = UiChrome.Header;
        _subFace.Text = Gv.BackView;
        _subFace.Dock = DockStyle.Top;
        _subFace.Height = 18;
        _subFace.ForeColor = UiChrome.Yellow;
        _subFace.BackColor = UiChrome.Header;
        var mainWrap = new Panel { Dock = DockStyle.Fill, BackColor = Color.Black };
        mainWrap.Controls.Add(_board);
        mainWrap.Controls.Add(_mainFace);
        var subWrap = new Panel { Dock = DockStyle.Fill, BackColor = Color.Black };
        subWrap.Controls.Add(_sub);
        subWrap.Controls.Add(_subFace);
        _split.Panel1.Controls.Add(mainWrap);
        _split.Panel2.Controls.Add(subWrap);
        Controls.Add(_split);
        Controls.Add(left);
        Controls.Add(move);
        Controls.Add(toolbar);
        var menu = BuildGerViewMenu();
        menu.Dock = DockStyle.Top;
        Controls.Add(menu);
        Controls.Add(_status);
        _status.Dock = DockStyle.Bottom;

        _board.CrossMoved += p => OnCross(_board, p);
        _board.ToolFlash += OnToolFlash;
        _board.MarqueeDone += _ => RefreshCoordList();
        _sub.CrossMoved += p => OnCross(_sub, p);
        _aaFastTimer.Tick += (_, _) =>
        {
            _aaFastTimer.Stop();
            // YuHua isPanning: do not replace the shifted 1:1 frame with a LOD tile.
            if (_board.Panning)
                return;
            RequestAaTile(fast: true);
            _aaFastTimer.Interval = 16;
        };
        _aaTimer.Tick += (_, _) =>
        {
            _aaTimer.Stop();
            RequestAaTile(fast: false);
        };
        _board.ViewIdle += ScheduleAaTile;
        FormClosed += (_, _) =>
        {
            _aaFastTimer.Stop();
            _aaTimer.Stop();
            StopTileServer();
        };
        AllowDrop = true;
        DragEnter += pcbImagePanel_DragEnter;
        DragDrop += pcbImagePanel_DragDrop;
        Shown += (_, _) =>
        {
            try
            {
                Autoload();
            }
            catch (Exception ex)
            {
                _meta.Text = "自动加载跳过: " + ex.Message;
            }
            BeginInvoke(new Action(() =>
            {
                _board.FitView();
                _scale.Text = string.Format(CultureInfo.InvariantCulture, "缩放 {0:0.00} px/mm", _board.PxPerMm);
                if (!_split.Panel2Collapsed && ClientSize.Height > 280)
                    _split.SplitterDistance = Math.Max(160, ClientSize.Height - 220);
            }));
        };
    }

    static void StyleList(ListView lv)
    {
        lv.View = View.Details;
        lv.FullRowSelect = true;
        lv.HeaderStyle = ColumnHeaderStyle.Nonclickable;
        lv.BackColor = UiChrome.Panel;
        lv.ForeColor = Color.White;
        lv.BorderStyle = BorderStyle.None;
        lv.OwnerDraw = true;
        lv.DrawColumnHeader += UiChrome.PaintListHeader;
        lv.DrawItem += UiChrome.PaintListItem;
        lv.DrawSubItem += UiChrome.PaintListSubItem;
        UiChrome.DropVisualTheme(lv);
    }

    static Button DarkTab(string text, bool on)
    {
        var b = FlatButton(text);
        b.BackColor = on ? UiChrome.Header : UiChrome.FlatBtn;
        b.ForeColor = on ? UiChrome.Yellow : UiChrome.Text;
        return b;
    }

    static Panel WrapList(string a, string b, ListView lv)
    {
        var page = new Panel { Dock = DockStyle.Fill, BackColor = UiChrome.Panel };
        var hdr = new Panel { Dock = DockStyle.Top, Height = 22, BackColor = UiChrome.Header };
        var la = new Label { Text = a, ForeColor = UiChrome.Yellow, BackColor = UiChrome.Header, AutoSize = true, Left = 8, Top = 3 };
        var lb = new Label { Text = b, ForeColor = UiChrome.Yellow, BackColor = UiChrome.Header, AutoSize = true, Left = 120, Top = 3 };
        hdr.Controls.Add(la);
        hdr.Controls.Add(lb);
        page.Controls.Add(lv);
        page.Controls.Add(hdr);
        return page;
    }

    MenuStrip BuildGerViewMenu()
    {
        var menu = new MenuStrip { BackColor = UiChrome.Bar, ForeColor = Color.White };
        ToolStripMenuItem top(string t)
        {
            return new ToolStripMenuItem(t) { ForeColor = Color.White };
        }
        void item(ToolStripMenuItem parent, string t, Action click)
        {
            var it = new ToolStripMenuItem(t);
            it.Click += (_, _) => click();
            parent.DropDownItems.Add(it);
        }

        var file = top("文件");
        item(file, Gv.OpenFile, OpenGerber);
        item(file, Gv.FileImport, OpenGerber);
        item(file, Gv.ImportGerber, OpenGerber);
        item(file, Gv.ClearLayers, ClearBoard);
        item(file, Gv.Merge, MergeGerber);
        item(file, Gv.Archive, SaveArchive);
        item(file, Gv.LoadArchive, LoadArchive);
        item(file, Gv.ImportOverlay, OpenGerber);
        item(file, Gv.ImportBom, ImportBom);
        item(file, Gv.ImportPnp, ImportPnp);
        item(file, Gv.ImportCrb, ImportPanasonicCrb);
        item(file, Gv.ImportYgx, ImportYamahaYgx);
        item(file, Gv.ImportOpt, ImportSamsungOpt);
        item(file, Gv.ImportStock, ImportStock);
        item(file, Gv.MergeCadBom, MergeCadBom);
        item(file, Gv.ImportPdf, ImportPdfOverlay);
        item(file, Gv.PdfInfo, ViewPdfInfo);
        item(file, Gv.CoordCheck, CheckCoords);
        item(file, Gv.ImportCoordCheck, ImportCoordCheck);
        item(file, Gv.ApplyGbrjob, ApplyGbrjob);
        item(file, Gv.YamahaCad, () => ExportYamaha("yamaha-cad"));
        item(file, Gv.YamahaBom, () => ExportYamaha("yamaha-bom"));
        item(file, Gv.YamahaExport, () => ExportYamaha("yamaha-export"));
        item(file, Gv.YsupExport, ExportYsup);
        item(file, Gv.PanasonicExport, ExportPanasonic);
        item(file, Gv.SamsungExport, ExportSamsung);
        item(file, Gv.JobDb, SaveJobDb);
        item(file, Gv.LoadJobDb, LoadJobDb);
        item(file, Gv.SimplifyBom, SimplifyBomFile);
        item(file, Gv.BackupDir, BackupDir);
        item(file, Gv.ImportLib, ImportDeviceLib);
        item(file, Gv.YamahaDb, () => OpenLibrary("common"));
        item(file, Gv.PrecheckBom, PrecheckBom);
        item(file, Gv.Export, ExportAll);
        item(file, Gv.SaveS, QuickSave);
        item(file, Gv.CopyView, CopyView);
        item(file, Gv.ToClip, CopyCoords);
        menu.Items.Add(file);

        var view = top("视图");
        item(view, Gv.Positive, () => SetPolarity(false));
        item(view, Gv.Negative, () => SetPolarity(true));
        item(view, Gv.PositiveDark, () => SetPolarity(false));
        item(view, Gv.FrontView, () => PreviewSide("T"));
        item(view, Gv.BackView, () => PreviewSide("B"));
        item(view, Gv.AllSides, ShowAllSides);
        item(view, Gv.TopSideOnly, () => FilterCoordSide("T"));
        item(view, Gv.BotSideOnly, () => FilterCoordSide("B"));
        item(view, Gv.LockCross, ToggleLockCross);
        item(view, Gv.CrossFollow, () => { _board.LockCross = false; Flash(Gv.CrossFollow); });
        item(view, Gv.AbsStatus, () => { _board.AbsStatus = !_board.AbsStatus; _sub.AbsStatus = _board.AbsStatus; Flash(Gv.AbsStatus); });
        item(view, Gv.HideArray, () => { _board.HideArray = !_board.HideArray; _sub.HideArray = _board.HideArray; _board.Invalidate(); _sub.Invalidate(); Flash(Gv.HideArray); });
        item(view, Gv.Measure, BeginMeasure);
        item(view, Gv.PickColor, PickLayerColor);
        item(view, Gv.CoordLayer, () => ToggleCoordLayer());
        item(view, Gv.MirrorFront, () => {
            if (!HasCadOverlay()) _board.MirrorFront();
            RefreshCoordList();
            _board.Invalidate();
            Flash(Gv.MirrorFront);
        });
        item(view, Gv.Local, LocalZoom);
        item(view, Gv.DrawRot, BeginDrawRot);
        menu.Items.Add(view);

        var graphic = top(Gv.GraphicAct);
        item(graphic, Gv.GraphicSelectAll, () => { _board.SelectAllGraphics(); Flash(Gv.AllSelected); });
        item(graphic, Gv.InvertGraphic, InvertGraphics);
        item(graphic, Gv.GraphicMarquee, () => { _board.GraphicMode = true; SyncGraphicLayer(); Flash(Gv.GraphicMarquee); });
        item(graphic, Gv.AltGraphic, () => { _board.GraphicMode = true; SyncGraphicLayer(); Flash(Gv.AltGraphic); });
        item(graphic, Gv.ExtractPadCenter, ExtractPadCenters);
        item(graphic, Gv.ExtractSameSize, ExtractSameSizePads);
        item(graphic, Gv.ExtractIsolated, ExtractIsolatedPads);
        item(graphic, Gv.ExtractLamp, ExtractLampPads);
        item(graphic, Gv.ExtractSameMaterial, ExtractSameMaterialPads);
        item(graphic, Gv.ExtractFiducials, ExtractFiducialPads);
        item(graphic, Gv.SetMark1, () => SetMarkFromPads(1));
        item(graphic, Gv.SetMark2, () => SetMarkFromPads(2));
        item(graphic, Gv.SetMark3, () => SetMarkFromPads(3));
        item(graphic, Gv.SetMark4, () => SetMarkFromPads(4));
        item(graphic, Gv.FiducialExport, ExportFiducials);
        item(graphic, Gv.PolarFromPads, PolarFromPads);
        item(graphic, Gv.ExtractBadmarks, ExtractBadmarkPads);
        item(graphic, Gv.BadmarkExport, ExportBadmarksCsv);
        item(graphic, Gv.RandomBga, ExtractRandomBga);
        item(graphic, Gv.SamplesOn, ToggleSamples);
        item(graphic, Gv.PrimTol, AskPrimTol);
        item(graphic, Gv.AlignPad, AlignPads);
        item(graphic, Gv.DeleteGraphic, DeleteGraphic);
        item(graphic, Gv.UndoPads, UndoDeletedPads);
        item(graphic, Gv.LayerMerge, () => RunCam("layer-merge", "", Gv.LayerMerge));
        item(graphic, Gv.XorMerge, () => RunCam("xor", "", Gv.XorMerge));
        item(graphic, Gv.LayerOffset, LayerOffset);
        item(graphic, Gv.LayerFlip, LayerFlip);
        item(graphic, Gv.LayerRot180, () => RunCam("layer-rot180", LayerArg(), Gv.LayerRot180));
        item(graphic, Gv.LayerVisRot90, () => RunCam("layer-rot90", "", Gv.LayerVisRot90));
        item(graphic, Gv.LayerVisFlipX, () => RunCam("layer-flip-vis", "--axis x", Gv.LayerVisFlipX));
        item(graphic, Gv.LayerScale, LayerScale);
        menu.Items.Add(graphic);

        var comp = top(Gv.CompAct);
        item(comp, Gv.SelectAllComp, () => { _board.SelectAll(); RefreshCoordList(); Flash(Gv.AllSelected); });
        item(comp, Gv.InvertPick, InvertParts);
        item(comp, Gv.SameKind, SelectSameKind);
        item(comp, Gv.SameRef, () => SelectSame("Refdes"));
        item(comp, Gv.SameCode, () => SelectSame("Mat"));
        item(comp, Gv.SameSpec, () => SelectSame("Part"));
        item(comp, Gv.SameStation, () => SelectExtra("station"));
        item(comp, Gv.SameFid, () => SelectExtra("fid"));
        item(comp, Gv.SameBad, () => SelectExtra("bad"));
        item(comp, Gv.SameNet, () => SelectExtra("net"));
        item(comp, Gv.SameBarcode, () => SelectExtra("barcode"));
        item(comp, Gv.SameSide, () => SelectExtra("side"));
        item(comp, Gv.SameSlot, () => SelectExtra("slot"));
        item(comp, Gv.SamePolar, () => SelectExtra("polarity"));
        item(comp, Gv.SameWidth, SelectSameSize);
        item(comp, Gv.DeleteEmpty, DeleteEmpty);
        item(comp, Gv.DupRef, MarkDup);
        item(comp, Gv.SkipSel, SkipSelected);
        item(comp, Gv.ImportSkip, ImportSkipList);
        item(comp, Gv.UnskipSel, UnskipSelected);
        item(comp, Gv.DeleteSel, DeleteSelected);
        item(comp, Gv.EditComp, EditComp);
        item(comp, Gv.FindComp, FindComp);
        item(comp, Gv.FindNext, FindNextComp);
        item(comp, Gv.FindPrev, FindPrevComp);
        item(comp, Gv.JumpIndex, JumpIndex);
        item(comp, Gv.Locate, LocateSelected);
        item(comp, Gv.Insert, InsertAtCross);
        item(comp, Gv.ReversePad, () => RunJob("reverse", "", Gv.Reversed));
        item(comp, Gv.TeachAny, () => RunJob("teach-any", "", Gv.TaughtAny));
        item(comp, Gv.FollowRot, () => { _board.FollowRot = true; Flash(Gv.FollowRot); });
        item(comp, Gv.CancelFollow, () => { _board.FollowRot = false; Flash(Gv.CancelFollow); });
        item(comp, Gv.CustomRot, () => RotateSelected(15));
        item(comp, Gv.Rot90, () => RotateSelected(90));
        item(comp, Gv.RotSameCode90, () => RotateSameCode(90));
        item(comp, Gv.InvertSet, () => RunJob("invert-set", SelectedArg(), Gv.AlreadySet));
        item(comp, Gv.MachineCtrl, OpenMachineControl);
        item(comp, Gv.UserDb, () => OpenLibrary("user"));
        item(comp, Gv.CommonDb, () => OpenLibrary("common"));
        item(comp, Gv.CopyAndSetMenu, CopyAndSetLib);
        item(comp, Gv.ApplyLib, () => OpenLibrary("user"));
        item(comp, Gv.FeederKinds, OpenFeederKinds);
        menu.Items.Add(comp);

        var job = top("作业");
        item(job, Gv.FrontBack, ApplyFrontBack);
        item(job, Gv.Independent, IndependentRecog);
        item(job, Gv.F9Align, BeginF9);
        item(job, Gv.TwoPoint, BeginTwoPoint);
        item(job, Gv.CadRot90, CadRotate90);
        item(job, Gv.CadMirrorX, () => CadMirror(-1, 1, Gv.CadMirrorX));
        item(job, Gv.CadMirrorY, () => CadMirror(1, -1, Gv.CadMirrorY));
        item(job, Gv.CadUnitMil, () => CadSetScale(0.0254, Gv.CadUnitMil));
        item(job, Gv.CadUnitInch, () => CadSetScale(25.4, Gv.CadUnitInch));
        item(job, Gv.CadOrigin, BeginCadOrigin);
        item(job, Gv.SetOrigin, SetAutoOrigin);
        item(job, Gv.FiducialOrigin, FiducialOrigin);
        item(job, Gv.Locate, LocateSelected);
        item(job, Gv.FillFromTile, FillFromTiles);
        item(job, Gv.TileInfo, ShowTileInfo);
        item(job, Gv.Method1, Method1);
        item(job, Gv.Method2, Method2);
        item(job, Gv.StationList, ExportStation);
        item(job, Gv.MesWip, ExportMesWip);
        item(job, Gv.MesJob, ExportMesJob);
        item(job, Gv.ImportMes, ImportMesTicket);
        item(job, Gv.FeederSetup, ExportFeederSetup);
        item(job, Gv.FeederCheck, CheckFeederSetup);
        item(job, Gv.NozzleSetup, ExportNozzleSetup);
        item(job, Gv.AssignNozzle, AssignNozzles);
        item(job, Gv.AssignHead, AssignHeads);
        item(job, Gv.AssignFeeder, AssignFeeders);
        item(job, Gv.AssignStation, AssignStations);
        item(job, Gv.AssignSlot, AssignSlots);
        item(job, Gv.ApplyPolarity, ApplyPolarity);
        item(job, Gv.AssignHeight, AssignHeights);
        item(job, Gv.OptimizePath, OptimizePath);
        item(job, Gv.Changeover, ExportChangeover);
        item(job, Gv.Kitting, ExportKitting);
        item(job, Gv.KittingCheck, CheckKitting);
        item(job, Gv.Shortage, ExportShortage);
        item(job, Gv.MesReport, ExportMesReport);
        item(job, Gv.BlockCopy, () => Method2());
        item(job, Gv.GeomMatch, () => RunJob("geom-match", SelectedArg(), Gv.GeomMatch));
        item(job, Gv.TeachCheck, TeachInspect);
        item(job, Gv.ImportBalls, ImportBalls);
        item(job, Gv.ExportBalls, ExportBalls);
        item(job, Gv.Line, SetLine);
        item(job, Gv.BoardEntry, AskBoardEntry);
        item(job, Gv.CoordCheck, CheckCoords);
        menu.Items.Add(job);

        var help = top("帮助");
        item(help, Gv.MarkHelp, () => ShowHelp(Gv.MarkHelp, Gv.MarkHelpBody));
        item(help, Gv.CompHelp, () => ShowHelp(Gv.CompHelp, Gv.CompHelpBody));
        menu.Items.Add(help);

        _board.ContextMenuStrip = BoardContext();
        return menu;
    }

    ContextMenuStrip BoardContext()
    {
        var m = new ContextMenuStrip();
        void add(string t, Action c)
        {
            var it = new ToolStripMenuItem(t);
            it.Click += (_, _) => c();
            m.Items.Add(it);
        }
        add(Gv.PickComp, () => { _board.ClickTool = "pick"; _board.GraphicMode = false; Flash(Gv.Selected); });
        add(Gv.CompMarquee, () => { _board.GraphicMode = false; Flash(Gv.CompMarquee); });
        add(Gv.CtrlMarquee, () => { _board.AdditiveMarquee = true; _board.GraphicMode = false; Flash(Gv.CtrlMarquee); });
        add(Gv.GraphicMarquee, () => { _board.GraphicMode = true; SyncGraphicLayer(); Flash(Gv.GraphicMarquee); });
        add(Gv.ExtractPadCenter, ExtractPadCenters);
        add(Gv.ExtractSameSize, ExtractSameSizePads);
        add(Gv.ExtractIsolated, ExtractIsolatedPads);
        add(Gv.ExtractLamp, ExtractLampPads);
        add(Gv.AlignPad, AlignPads);
        add(Gv.SameKind, SelectSameKind);
        item(m, Gv.DeleteSel, DeleteSelected);
        add(Gv.DeletedUnder, DeleteUnderCross);
        add(Gv.MachineCtrl, OpenMachineControl);
        add(Gv.ToClip, CopyCoords);
        add(Gv.SetMark1, () => SetMarkFromPads(1));
        add(Gv.SetMark2, () => SetMarkFromPads(2));
        add(Gv.SetMark3, () => SetMarkFromPads(3));
        add(Gv.SetMark4, () => SetMarkFromPads(4));
        return m;

        void item(ContextMenuStrip p, string t, Action c) => add(t, c);
    }

    void Flash(string msg) => _meta.Text = msg;

    void OnToolFlash(string msg)
    {
        if (msg == "measure-1") Flash(Gv.Measure);
        else if (msg == "f9-1") Flash(Gv.AlignPt1);
        else if (msg.StartsWith("f9-done:", StringComparison.Ordinal))
            F9AlignJob(msg.Substring("f9-done:".Length));
        else if (msg == "f9-done") { RefreshCoordList(); Flash(Gv.DrawingAligned); }
        else if (msg == "picked") { RefreshCoordList(); Flash(Gv.Selected); }
        else if (msg.StartsWith("cadorg:", StringComparison.Ordinal))
        {
            string[] bits = msg.Substring("cadorg:".Length).Split(',');
            if (bits.Length >= 2)
            {
                double.TryParse(bits[0], NumberStyles.Float, CultureInfo.InvariantCulture, out _cadOx);
                double.TryParse(bits[1], NumberStyles.Float, CultureInfo.InvariantCulture, out _cadOy);
            }
            RefreshCoordList();
            Flash(Gv.CadOrigin);
        }
        else if (msg == "rot-1") Flash(Gv.RotPt1);
        else if (msg == "map-1") Flash(Gv.MapPt1);
        else if (msg == "map-2") Flash(Gv.MapPt2);
        else if (msg == "map-3") Flash(Gv.MapPt3);
        else if (msg.StartsWith("map-done:", StringComparison.Ordinal))
        {
            string mapPts = msg.Substring("map-done:".Length);
            string mapExtra = "--points " + mapPts;
            if (!string.IsNullOrEmpty(_previewPng))
            {
                string cache = Path.ChangeExtension(_previewPng!, ".job.pkl");
                if (File.Exists(cache))
                    mapExtra += " --cache " + Q(cache) + " --png " + Q(_previewPng!);
            }
            string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
            WritePartsPlc(plc);
            string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-job.plc");
            StartPython("-m gerber_ocr job --action two-point --plc " + Q(plc) + " -o " + Q(outp) + " " + mapExtra, Gv.Mapped, () =>
            {
                if (File.Exists(outp) && !HasCadOverlay()) LoadParts(outp);
                if (!string.IsNullOrEmpty(_previewPng)) ReloadBoardGraphics();
                _board.ShowMarkers = true;
                RefreshCoordList();
                _board.Invalidate();
                Flash(Gv.Mapped);
            });
        }
        else if (msg.StartsWith("rot-done:", StringComparison.Ordinal))
        {
            RotateAlignJob(msg.Substring("rot-done:".Length));
        }
        else if (msg == "pad-miss") Flash(Gv.ClickMissPad);
        else if (msg == "marquee-miss") Flash(Gv.MarqueeMissPads);
        else if (msg.StartsWith("boxed-pads:", StringComparison.Ordinal))
            Flash(Gv.BoxedPads + " " + msg.Substring("boxed-pads:".Length));
        else if (msg == "pick-layer") Flash(Gv.PickLayerFirst);
        else if (msg == "layer-hidden") Flash(Gv.LayerHiddenPick);
        else Flash(msg);
    }

    void ToggleLockCross()
    {
        _board.LockCross = !_board.LockCross;
        Flash(_board.LockCross ? Gv.LockCross : Gv.CrossFollow);
    }

    void BeginMeasure()
    {
        _board.ClickTool = "measure";
        Flash(Gv.Measure);
    }

    void BeginTwoPoint()
    {
        _board.ClickTool = "map";
        Flash(Gv.TwoPoint);
    }

    void BeginDrawRot()
    {
        _board.ClickTool = "rot";
        Flash(Gv.RotPt1);
    }

    void BeginF9()
    {
        _board.ClickTool = "f9";
        Flash(Gv.F9Align);
    }

    void BeginCadOrigin()
    {
        _board.ClickTool = "cadorg";
        Flash(Gv.CadOrigin);
    }

    void PreviewSide(string side, bool independent = false)
    {
        _side = string.Equals(side, "B", StringComparison.OrdinalIgnoreCase) ? "B" : "T";
        _sideFilter = true;
        _coordSide = _side;
        string[] files = _files.Length > 0 ? _files : (!string.IsNullOrEmpty(_source) ? new[] { _source! } : Array.Empty<string>());
        if (files.Length == 0) { Flash(Gv.NoGerber); return; }
        if (independent)
        {
            StartPreview(files, ocr: false, after: () =>
            {
                string cache = string.IsNullOrEmpty(_previewPng) ? "" : Path.ChangeExtension(_previewPng!, ".job.pkl");
                if (!string.IsNullOrEmpty(cache) && File.Exists(cache))
                    RunJob("independent", "--side " + _side + " --cache " + Q(cache)
                        + (string.IsNullOrEmpty(_previewPng) ? "" : " --png " + Q(_previewPng!)), Gv.Independent);
                else
                    Flash(Gv.Independent);
            });
            return;
        }
        if (!string.IsNullOrEmpty(_previewPng) && File.Exists(FacePng("T")) && File.Exists(FacePng("B")))
        {
            LoadFaceBitmaps();
            Flash(_side == "B" ? Gv.BackView : Gv.FrontView);
            return;
        }
        if (!string.IsNullOrEmpty(_previewPng))
        {
            string cache = Path.ChangeExtension(_previewPng!, ".job.pkl");
            if (File.Exists(cache))
            {
                RunCam("side-view", "--side " + _side, _side == "B" ? Gv.BackView : Gv.FrontView);
                return;
            }
        }
        StartPreview(files, ocr: false, after: () => Flash(_side == "B" ? Gv.BackView : Gv.FrontView));
    }

    void IndependentRecog() => PreviewSide(_side, independent: true);

    void ApplyEntry(double deg)
    {
        double cur = _board.BoardEntryDeg;
        _board.ApplyBoardEntry(deg - cur);
        _board.BoardEntryDeg = deg;
        if (_entryHint != null) _entryHint.Text = "进板 " + deg.ToString("0", CultureInfo.InvariantCulture) + "\u00b0";
        RefreshCoordList();
        Flash(Gv.BoardEntry);
    }

    void AskBoardEntry()
    {
        string? raw = AskText(Gv.BoardEntry, _board.BoardEntryDeg.ToString("0", CultureInfo.InvariantCulture));
        if (raw == null) return;
        if (double.TryParse(raw.Replace("\u00b0", ""), NumberStyles.Float, CultureInfo.InvariantCulture, out double deg))
            ApplyEntry(deg);
    }

    void SetLine()
    {
        string? line = AskText(Gv.Line, string.IsNullOrEmpty(_board.ProductionLine) ? "生产线3" : _board.ProductionLine);
        if (string.IsNullOrEmpty(line)) return;
        _board.ProductionLine = line!;
        foreach (var p in _board.Parts)
            p.Extra["line"] = line!;
        RunJob("line", "--line " + Q(line!), Gv.Line);
    }

    void SelectExtra(string key)
    {
        BoardPart? seed = null;
        foreach (var p in _board.Parts) if (p.Selected) { seed = p; break; }
        if (seed == null) return;
        string val = ExtraOf(seed, key);
        foreach (var p in _board.Parts)
            p.Selected = string.Equals(ExtraOf(p, key), val, StringComparison.OrdinalIgnoreCase) && val.Length > 0;
        RefreshCoordList();
        _board.Invalidate();
        string msg = Gv.SameBad;
        if (key == "station") msg = Gv.SameStation;
        else if (key == "fid") msg = Gv.SameFid;
        else if (key == "bad") msg = Gv.SameBad;
        else if (key == "net") msg = Gv.SameNet;
        else if (key == "barcode") msg = Gv.SameBarcode;
        else if (key == "side") msg = Gv.SameSide;
        else if (key == "slot") msg = Gv.SameSlot;
        else if (key == "polarity") msg = Gv.SamePolar;
        Flash(msg);
    }

    static string ExtraOf(BoardPart p, string key)
    {
        if (key == "station" && !string.IsNullOrEmpty(p.Station)) return p.Station;
        if (key == "fid" && !string.IsNullOrEmpty(p.Fid)) return p.Fid;
        if (key == "bad" && !string.IsNullOrEmpty(p.Bad)) return p.Bad;
        return p.Extra.TryGetValue(key, out var v) ? v : "";
    }

    void SelectSameSize()
    {
        BoardPart? seed = null;
        foreach (var p in _board.Parts) if (p.Selected) { seed = p; break; }
        if (seed == null) return;
        foreach (var p in _board.Parts)
            p.Selected = Math.Abs(p.W - seed.W) < 0.05 && Math.Abs(p.H - seed.H) < 0.05
                || (Math.Abs(p.W - seed.H) < 0.05 && Math.Abs(p.H - seed.W) < 0.05);
        RefreshCoordList();
        _board.Invalidate();
        Flash(Gv.SameSizeDone);
    }

    void AlignPads()
    {
        if (HasCadOverlay())
        {
            AlignCadOverlay();
            return;
        }
        RunJob("align-pad", SelectedArg(), Gv.AlignPad);
    }

    void CadRotate90()
    {
        _board.CadRot += 90;
        if (_board.CadRot >= 360) _board.CadRot -= 360;
        SyncCadOverlay();
        RefreshCoordList();
        _board.Invalidate();
        _sub.Invalidate();
        Flash(Gv.CadRot90);
    }

    void CadMirror(double mx, double my, string done)
    {
        if (mx < 0) _board.CadMx *= -1;
        if (my < 0) _board.CadMy *= -1;
        SyncCadOverlay();
        RefreshCoordList();
        _board.Invalidate();
        _sub.Invalidate();
        Flash(done);
    }

    void CadSetScale(double scale, string done)
    {
        _board.CadScale = scale;
        SyncCadOverlay();
        RefreshCoordList();
        _board.Invalidate();
        _sub.Invalidate();
        Flash(done);
    }

    void SyncCadOverlay()
    {
        _sub.CadScale = _board.CadScale;
        _sub.CadMx = _board.CadMx;
        _sub.CadMy = _board.CadMy;
        _sub.CadRot = _board.CadRot;
        _sub.CadOffX = _board.CadOffX;
        _sub.CadOffY = _board.CadOffY;
    }

    void ResetCadOverlay()
    {
        _cadOx = 0;
        _cadOy = 0;
        _board.ResetCadOverlay();
        SyncCadOverlay();
    }

    void AlignCadOverlay()
    {
        double xmin = 1e9, ymin = 1e9, xmax = -1e9, ymax = -1e9;
        bool any = false;
        foreach (var gp in _board.GraphicPads)
        {
            if (!gp.Selected) continue;
            any = true;
            if (gp.Pts != null && gp.Pts.Length >= 3)
            {
                foreach (var pt in gp.Pts)
                {
                    xmin = Math.Min(xmin, pt.X);
                    xmax = Math.Max(xmax, pt.X);
                    ymin = Math.Min(ymin, pt.Y);
                    ymax = Math.Max(ymax, pt.Y);
                }
            }
            else
            {
                xmin = Math.Min(xmin, gp.X - gp.W / 2.0);
                xmax = Math.Max(xmax, gp.X + gp.W / 2.0);
                ymin = Math.Min(ymin, gp.Y - gp.H / 2.0);
                ymax = Math.Max(ymax, gp.Y + gp.H / 2.0);
            }
        }
        if (!any) { Flash(Gv.NeedGraphic); return; }
        double cx = (xmin + xmax) / 2.0;
        double cy = (ymin + ymax) / 2.0;
        BoardPart? target = null;
        foreach (var p in _board.Parts)
            if (p.Selected) { target = p; break; }
        if (target == null && _board.Parts.Count > 0) target = _board.Parts[0];
        if (target == null) { Flash(Gv.NoParts); return; }
        _board.CadWorld(target, out double wx, out double wy);
        _board.CadOffX += cx - wx;
        _board.CadOffY += cy - wy;
        SyncCadOverlay();
        RefreshCoordList();
        _board.Invalidate();
        _sub.Invalidate();
        Flash(Gv.AlignPad);
    }

    void GuessArray(out double dx, out double dy, out int nx, out int ny)
    {
        dx = 10; dy = 0; nx = 2; ny = 1;
        var sel = new System.Collections.Generic.List<BoardPart>();
        foreach (var p in _board.Parts)
        {
            if (p.Selected) sel.Add(p);
        }
        if (sel.Count < 2) return;
        dx = sel[1].X - sel[0].X;
        dy = sel[1].Y - sel[0].Y;
        double adx = Math.Abs(dx), ady = Math.Abs(dy);
        if (adx < 0.05 && ady < 0.05) { nx = 1; ny = 1; }
        else if (ady >= adx * 0.2 && adx >= ady * 0.2) { nx = 2; ny = 2; }
        else if (ady > adx)
        {
            nx = 1; ny = 2;
            if (adx < ady * 0.2) dx = 0;
        }
        else
        {
            nx = 2; ny = 1;
            if (ady < adx * 0.2) dy = 0;
        }
    }

    void Method1() => OpenArrayPanel(false);

    void Method2() => OpenArrayPanel(true);

    void OpenArrayPanel(bool block)
    {
        GuessArray(out double dx, out double dy, out int nx, out int ny);
        if (_array == null || _array.IsDisposed)
        {
            _array = new ArrayForm(Gv.Method1, dx, dy, nx, ny, true);
            if (block)
                _array.Text = Gv.Method2;
            _array.BlockCopy = block;
            _array.LiveChanged += (_, _) =>
            {
                if (_array == null || _array.IsDisposed) return;
                _board.SetArrayGhosts(_array.Dx, _array.Dy, _array.Nx, _array.Ny, _array.BlockCopy);
            };
            _array.ApplyClicked += (_, _) =>
            {
                if (_array == null || _array.IsDisposed) return;
                ApplyArray(_array);
            };
            _array.FormClosed += (_, _) =>
            {
                _board.ClearArrayGhosts();
                _array = null;
            };
            _array.Show(this);
        }
        else
        {
            _array.BlockCopy = block;
            _array.Text = block ? Gv.Method2 : Gv.Method1;
            _array.SetSpec(dx, dy, nx, ny);
            _array.BringToFront();
        }
        _array.Pull();
        _board.SetArrayGhosts(_array.Dx, _array.Dy, _array.Nx, _array.Ny, block);
        Flash(Gv.ArrayPreview);
    }

    void ApplyArray(ArrayForm dlg)
    {
        dlg.Pull();
        if (dlg.BlockCopy)
            RunJob("method2", SelectedArg() + " " + ArrayArgs(dlg), Gv.BlockCopied);
        else
            RunJob("method1", ArrayArgs(dlg), Gv.Expanded);
    }

    static string ArrayArgs(ArrayForm dlg)
    {
        return "--dx " + dlg.Dx.ToString(CultureInfo.InvariantCulture)
            + " --dy " + dlg.Dy.ToString(CultureInfo.InvariantCulture)
            + " --nx " + dlg.Nx.ToString(CultureInfo.InvariantCulture)
            + " --ny " + dlg.Ny.ToString(CultureInfo.InvariantCulture);
    }

    void ExportStation()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var opt = new MesWipForm(_side);
        if (opt.ShowDialog(this) != DialogResult.OK) return;
        using var dlg = new SaveFileDialog { Title = Gv.StationList, Filter = "Excel|*.xlsx", FileName = "station.xlsx" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string stem = string.IsNullOrEmpty(opt.Program) ? ExportStem() : opt.Program;
        string args = "-m gerber_ocr job --action station-list --plc " + Q(plc)
            + " --side " + opt.Side + " --line " + Q(opt.Machine) + " --stem " + Q(stem) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.StationList, () => Flash(Gv.StationList + " " + opt.Machine));
    }

    void ApplyFrontBack()
    {
        string hint = "50";
        var sel = new System.Collections.Generic.List<BoardPart>();
        foreach (var p in _board.Parts)
        {
            if (p.Selected) sel.Add(p);
        }
        if (sel.Count >= 2)
        {
            double px = Math.Abs(sel[1].X - sel[0].X);
            if (px > 0.2)
                hint = px.ToString("0.###", CultureInfo.InvariantCulture);
        }
        string? pitch = AskText(Gv.FrontBack, hint);
        if (pitch == null) return;
        RunJob("front-back", "--pitch " + pitch + " --side " + _side, Gv.ApplyFrontBack);
    }

    void ImportBalls()
    {
        using var dlg = ExplorerOpen(Gv.ImportBalls, "POS / CSV|*.pos;*.csv;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-balls.plc");
        string args = "-m gerber_ocr job --action import-balls --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportBalls, () => { LoadParts(outp); _board.ShowMarkers = true; Flash(Gv.ImportBalls); });
    }

    void ExportBalls()
    {
        using var dlg = new SaveFileDialog { Title = Gv.ExportBalls, Filter = "POS|*.pos|CSV|*.csv", FileName = "balls.pos" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action export-balls --plc " + Q(plc) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.ExportBalls, () => Flash(Gv.ExportBalls));
    }

    void XorMerge() => RunCam("xor", "", Gv.XorMerge);

    void OpenLibrary(string which)
    {
        using var dlg = new LibForm(which);
        dlg.ShowDialog(this);
        if (dlg.ApplyRow >= 0)
        {
            ApplyLibRow(which, dlg.ApplyRow);
            return;
        }
        Flash(which == "common" ? Gv.CommonDb : Gv.UserDb);
    }

    void ApplyLibRow(string which, int row)
    {
        string sel = SelectedArg();
        if (string.IsNullOrEmpty(sel)) { Flash(Gv.NeedSelect); return; }
        RunJob("apply-lib", sel + " --line " + which
            + " --lib-row " + row.ToString(CultureInfo.InvariantCulture), Gv.ApplyLib);
    }

    void OpenFeederKinds()
    {
        using var dlg = new FeederForm();
        dlg.ShowDialog(this);
        Flash(Gv.FeederKinds);
    }

    void CopyAndSetLib()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NeedGrab); return; }
        string sel = SelectedArg();
        if (string.IsNullOrEmpty(sel)) { Flash(Gv.NeedSelect); return; }
        RunJob("copy-and-set", sel + " --line user", Gv.CopyAndSet);
    }

    void ExportMesWip()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var opt = new MesWipForm(_side);
        if (opt.ShowDialog(this) != DialogResult.OK) return;
        using var dlg = new SaveFileDialog { Title = Gv.MesWip, Filter = "JSON|*.json", FileName = "wip.json" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action mes-wip --plc " + Q(plc)
            + " --side " + opt.Side
            + " --line " + Q(opt.Machine)
            + " --stem " + Q(opt.Program)
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.MesWip, () => Flash(Gv.MesWip + " " + opt.Machine));
    }

    string SelectedArg()
    {
        var ids = new List<string>();
        for (int i = 0; i < _board.Parts.Count; i++)
            if (_board.Parts[i].Selected) ids.Add(i.ToString(CultureInfo.InvariantCulture));
        if (ids.Count == 0) return "";
        return "--selected " + string.Join(",", ids);
    }

    void RunCam(string action, string extra, string done)
    {
        if (string.IsNullOrEmpty(_previewPng)) { Flash(Gv.NoGerber); return; }
        string cache = Path.ChangeExtension(_previewPng!, ".job.pkl");
        if (!File.Exists(cache)) { Flash(Gv.NoGerber); return; }
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action " + action
            + " --plc " + Q(plc)
            + " --cache " + Q(cache)
            + " --png " + Q(_previewPng!)
            + " -o " + Q(_previewPng!);
        if (!string.IsNullOrEmpty(extra)) args += " " + extra;
        StartPython(args, done, () =>
        {
            ReloadBoardGraphics();
            Flash(done);
        });
    }

    void ReloadPreview()
    {
        ReloadPreviewCore(true);
    }

    void ReloadBoardGraphics()
    {
        ReloadPreviewCore(false);
    }

    void ReloadPreviewCore(bool reloadParts)
    {
        if (string.IsNullOrEmpty(_previewPng) || !File.Exists(_previewPng)) return;
        LoadBitmap(_previewPng!, keepMarks: true);
        ApplySidecar(Path.ChangeExtension(_previewPng!, ".meta"), _source ?? "", reloadParts);
        ScheduleAaTile();
    }

    bool IsCoordLayerName(string t)
    {
        if (string.IsNullOrEmpty(t)) return false;
        return t == Gv.CoordLayer || string.Equals(t, "coord", StringComparison.OrdinalIgnoreCase);
    }

    static string LayerKey(ListViewItem it)
    {
        if (!string.IsNullOrEmpty(it.Name)) return it.Name;
        return it.Text ?? "";
    }

    string FirstPadLayerName()
    {
        string paste = "";
        string copper = "";
        string other = "";
        foreach (ListViewItem it in _layers.Items)
        {
            string t = LayerKey(it);
            if (IsCoordLayerName(t)) continue;
            string vk = LayerViewKind(t);
            if (vk == "silk" || vk == "outline" || vk == "mask" || vk == "coord")
                continue;
            if (vk == "paste" || IsPasteGrabName(t))
            {
                if (paste.Length == 0) paste = t;
                continue;
            }
            if (vk == "copper" || IsCopperGrabName(t))
            {
                if (copper.Length == 0) copper = t;
                continue;
            }
            if (IsSilkOrOutlineGrabName(t))
                continue;
            if (other.Length == 0) other = t;
        }
        if (paste.Length > 0) return paste;
        if (copper.Length > 0) return copper;
        return other;
    }

    string LayerViewKind(string key)
    {
        if (_layerViewKind.TryGetValue(key, out string? kind) && !string.IsNullOrEmpty(kind))
            return kind;
        return "";
    }

    static string LayerNameToken(string name)
    {
        string stem = Path.GetFileNameWithoutExtension(name ?? "") ?? "";
        int i = stem.LastIndexOf('-');
        if (i < 0 || i >= stem.Length - 1) return "";
        return stem.Substring(i + 1).Trim().ToLowerInvariant();
    }

    static bool IsPasteGrabName(string t)
    {
        string low = t.ToLowerInvariant();
        string token = LayerNameToken(t);
        if (token == "sy") return false;
        return low.IndexOf(".gtp", StringComparison.Ordinal) >= 0
            || low.IndexOf(".gbp", StringComparison.Ordinal) >= 0
            || low.IndexOf(".gpt", StringComparison.Ordinal) >= 0
            || low.IndexOf(".gpb", StringComparison.Ordinal) >= 0
            || low.IndexOf("paste", StringComparison.Ordinal) >= 0
            || low.IndexOf("stencil", StringComparison.Ordinal) >= 0
            || token == "tp";
    }

    static bool IsCopperGrabName(string t)
    {
        string low = t.ToLowerInvariant();
        string token = LayerNameToken(t);
        if (token == "tp" || token == "sy") return false;
        return low.IndexOf(".gtl", StringComparison.Ordinal) >= 0
            || low.IndexOf(".gbl", StringComparison.Ordinal) >= 0
            || low.IndexOf("copper", StringComparison.Ordinal) >= 0
            || t.IndexOf("\u94a2\u7f51") >= 0;
    }

    static bool IsSilkOrOutlineGrabName(string t)
    {
        string low = t.ToLowerInvariant();
        string token = LayerNameToken(t);
        return low.IndexOf("gko") >= 0 || low.IndexOf("gm1") >= 0
            || low.IndexOf("gto") >= 0 || low.IndexOf("gbo") >= 0
            || low.IndexOf("gts") >= 0 || low.IndexOf("gbs") >= 0
            || low.IndexOf("silk") >= 0 || t.IndexOf("\u4e1d\u5370") >= 0
            || token == "sy";
    }

    string SelectedLayerName()
    {
        if (_layers.SelectedItems.Count > 0)
        {
            string t = LayerKey(_layers.SelectedItems[0]);
            if (!IsCoordLayerName(t)) return t;
        }
        return FirstPadLayerName();
    }

    string SelectedGraphicBoxes()
    {
        var bits = new List<string>();
        foreach (var gp in _board.GraphicPads)
        {
            if (!gp.Selected) continue;
            bits.Add(string.Format(CultureInfo.InvariantCulture, "{0:0.####},{1:0.####},{2:0.####},{3:0.####}", gp.X, gp.Y, gp.W, gp.H));
        }
        return string.Join(";", bits);
    }

    string AllGraphicBoxes()
    {
        var bits = new List<string>();
        foreach (var gp in _board.GraphicPads)
            bits.Add(string.Format(CultureInfo.InvariantCulture, "{0:0.####},{1:0.####},{2:0.####},{3:0.####}", gp.X, gp.Y, gp.W, gp.H));
        return string.Join(";", bits);
    }

    void ExtractPadCenters()
    {
        string boxes = SelectedGraphicBoxes();
        if (string.IsNullOrEmpty(boxes)) { Flash(Gv.NeedGraphic); return; }
        ExtractPadsJob("extract-centers", "--boxes " + Q(boxes), Gv.ExtractPadCenter);
    }

    void ExtractSameSizePads()
    {
        string all = AllGraphicBoxes();
        string extra = string.IsNullOrEmpty(all) ? "" : "--boxes " + Q(all);
        extra += " --pitch " + _primTol.ToString(CultureInfo.InvariantCulture);
        int nSel = 0;
        foreach (var gp in _board.GraphicPads)
        {
            if (!gp.Selected) continue;
            nSel++;
            if (nSel == 1)
                extra += " --lib-value " + gp.W.ToString("0.####", CultureInfo.InvariantCulture)
                    + "," + gp.H.ToString("0.####", CultureInfo.InvariantCulture);
        }
        if (nSel > 1) extra += " --count " + nSel.ToString(CultureInfo.InvariantCulture);
        string seedBoxes = SelectedGraphicBoxes();
        if (nSel > 0 && seedBoxes.Length > 0)
            extra += " --seed-boxes " + Q(seedBoxes);
        if (!_includeSamples) extra += " --visible 0";
        string layer = SelectedLayerName();
        if (layer.Length > 0) extra += " --layer " + Q(layer);
        ExtractPadsJob("extract-same-size", extra, Gv.ExtractSameSize);
    }

    void ExtractRandomBga()
    {
        string boxes = SelectedGraphicBoxes();
        if (string.IsNullOrEmpty(boxes)) boxes = AllGraphicBoxes();
        if (string.IsNullOrEmpty(boxes)) { Flash(Gv.NeedGraphic); return; }
        ExtractPadsJob("extract-bga", "--boxes " + Q(boxes), Gv.RandomBga);
    }

    void ExtractIsolatedPads()
    {
        string extra = "";
        string all = AllGraphicBoxes();
        if (all.Length > 0) extra += " --boxes " + Q(all);
        if (!_includeSamples) extra += " --visible 0";
        string layer = SelectedLayerName();
        if (layer.Length > 0) extra += " --layer " + Q(layer);
        ExtractPadsJob("extract-isolated", extra, Gv.ExtractIsolated);
    }

    void ExtractLampPads()
    {
        string extra = "";
        string all = AllGraphicBoxes();
        if (all.Length > 0) extra += " --boxes " + Q(all);
        if (!_includeSamples) extra += " --visible 0";
        string layer = SelectedLayerName();
        if (layer.Length > 0) extra += " --layer " + Q(layer);
        ExtractPadsJob("extract-lamp", extra, Gv.ExtractLamp);
    }

    void ExtractSameMaterialPads()
    {
        string all = AllGraphicBoxes();
        if (string.IsNullOrEmpty(all)) { Flash(Gv.NeedGraphic); return; }
        string extra = "--boxes " + Q(all)
            + " --pitch " + _primTol.ToString(CultureInfo.InvariantCulture);
        foreach (var gp in _board.GraphicPads)
        {
            if (!gp.Selected) continue;
            extra += " --lib-value " + gp.W.ToString("0.####", CultureInfo.InvariantCulture)
                + "," + gp.H.ToString("0.####", CultureInfo.InvariantCulture);
            break;
        }
        if (!_includeSamples) extra += " --visible 0";
        ExtractPadsJob("extract-same-material", extra, Gv.ExtractSameMaterial);
    }

    void ExtractFiducialPads()
    {
        string boxes = SelectedGraphicBoxes();
        if (string.IsNullOrEmpty(boxes)) boxes = AllGraphicBoxes();
        if (string.IsNullOrEmpty(boxes)) { Flash(Gv.NeedGraphic); return; }
        string extra = "--boxes " + Q(boxes);
        ExtractPadsJob("extract-fiducials", extra, Gv.ExtractFiducials);
    }

    void ExtractBadmarkPads()
    {
        string boxes = SelectedGraphicBoxes();
        if (string.IsNullOrEmpty(boxes)) boxes = AllGraphicBoxes();
        if (string.IsNullOrEmpty(boxes)) { Flash(Gv.NeedGraphic); return; }
        string extra = "--boxes " + Q(boxes);
        if (!_includeSamples) extra += " --visible 0";
        ExtractPadsJob("extract-badmarks", extra, Gv.ExtractBadmarks);
    }

    void SkipSelected()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        RunJob("skip", SelectedArg(), Gv.Skipped);
    }

    void UnskipSelected()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        RunJob("unskip", SelectedArg(), Gv.UnskipSel);
    }

    void ImportSkipList()
    {
        using var dlg = ExplorerOpen(Gv.ImportSkip, "CSV / TXT|*.csv;*.txt;*.xlsx;*.xls|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        RunJob("skip-import", "--input " + Q(dlg.FileName), Gv.ImportSkip);
    }

    void AssignHeads()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        RunJob("assign-head", "", Gv.AssignHead);
    }

    void ImportAltiumPnp()
    {
        using var dlg = ExplorerOpen(Gv.ImportAltium, "Altium PnP|*.csv;*.txt;*.pnp|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-altium.plc");
        string args = "-m gerber_ocr job --action altium-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportAltium, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ImportEasyeda()
    {
        using var dlg = ExplorerOpen(Gv.ImportEasyeda, "EasyEDA|*.csv;*.txt;*.json|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-easyeda.plc");
        string args = "-m gerber_ocr job --action easyeda-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportEasyeda, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ImportExpedition()
    {
        using var dlg = ExplorerOpen(Gv.ImportExpedition, "Expedition|*.txt;*.rep;*.csv|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-expedition.plc");
        string args = "-m gerber_ocr job --action expedition-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportExpedition, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ImportProteus()
    {
        using var dlg = ExplorerOpen(Gv.ImportProteus, "Proteus|*.csv;*.txt;*.pof|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-proteus.plc");
        string args = "-m gerber_ocr job --action proteus-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportProteus, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ExportChangeover()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var opt = new MesWipForm(_side);
        if (opt.ShowDialog(this) != DialogResult.OK) return;
        using var dlg = new SaveFileDialog { Title = Gv.Changeover, Filter = "Excel|*.xlsx", FileName = "changeover.xlsx" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action changeover --plc " + Q(plc)
            + " --side " + opt.Side
            + " --line " + Q(opt.Machine)
            + " --stem " + Q(opt.Program)
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.Changeover, () => Flash(Gv.Changeover + " " + opt.Machine));
    }

    void AssignHeights()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        RunJob("assign-height", "", Gv.AssignHeight);
    }

    void AssignFeeders()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        RunJob("assign-feeder", "", Gv.AssignFeeder);
    }

    void ExportEuroplacer()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.EuroplacerExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "europlacer.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action europlacer-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.EuroplacerExport, () => Flash(Gv.EuroplacerExport));
    }

    void ImportDiptrace()
    {
        using var dlg = ExplorerOpen(Gv.ImportDiptrace, "DipTrace|*.csv;*.txt;*.xml;*.dip|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-diptrace.plc");
        string args = "-m gerber_ocr job --action diptrace-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportDiptrace, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ImportPcad()
    {
        using var dlg = ExplorerOpen(Gv.ImportPcad, "P-CAD|*.pcb;*.asc;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-pcad.plc");
        string args = "-m gerber_ocr job --action pcad-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportPcad, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void OptimizePath()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        RunJob("optimize-path", "", Gv.OptimizePath);
    }

    void ExportIpulse()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.IpulseExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "ipulse.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action ipulse-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.IpulseExport, () => Flash(Gv.IpulseExport));
    }

    void ExportEssemtec()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.EssemtecExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "essemtec.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action essemtec-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.EssemtecExport, () => Flash(Gv.EssemtecExport));
    }

    void ExportNeoden()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.NeodenExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "neoden.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action neoden-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.NeodenExport, () => Flash(Gv.NeodenExport));
    }

    void ImportTarget()
    {
        using var dlg = ExplorerOpen(Gv.ImportTarget, "Target 3001|*.csv;*.txt;*.pos|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-target.plc");
        string args = "-m gerber_ocr job --action target-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportTarget, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ImportPulsonix()
    {
        using var dlg = ExplorerOpen(Gv.ImportPulsonix, "Pulsonix|*.csv;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-pulsonix.plc");
        string args = "-m gerber_ocr job --action pulsonix-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportPulsonix, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ImportHyperlynx()
    {
        using var dlg = ExplorerOpen(Gv.ImportHyperlynx, "HyperLynx|*.hyp;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-hyperlynx.plc");
        string args = "-m gerber_ocr job --action hyperlynx-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportHyperlynx, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ExportAutotronik()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.AutotronikExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "autotronik.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action autotronik-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.AutotronikExport, () => Flash(Gv.AutotronikExport));
    }

    void ExportQuad()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.QuadExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "quad.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action quad-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.QuadExport, () => Flash(Gv.QuadExport));
    }

    void AssignStations()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        RunJob("assign-station", "", Gv.AssignStation);
    }

    void FiducialOrigin()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NeedGrab); return; }
        RunJob("fiducial-origin", "", Gv.FiducialOrigin);
    }

    void PolarFromPads()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        RunJob("polar-from-pads", "", Gv.PolarFromPads);
    }

    void AssignSlots()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        RunJob("assign-slot", "", Gv.AssignSlot);
    }

    void ApplyPolarity()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        RunJob("apply-polarity", "", Gv.ApplyPolarity);
    }

    void ImportBoardstation()
    {
        using var dlg = ExplorerOpen(Gv.ImportBoardstation, "Board Station|*.asc;*.txt;*.rpt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-boardstation.plc");
        string args = "-m gerber_ocr job --action boardstation-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportBoardstation, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ImportDesignspark()
    {
        using var dlg = ExplorerOpen(Gv.ImportDesignspark, "DesignSpark|*.csv;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-designspark.plc");
        string args = "-m gerber_ocr job --action designspark-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportDesignspark, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ImportGeda()
    {
        using var dlg = ExplorerOpen(Gv.ImportGeda, "gEDA PCB|*.pcb;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-geda.plc");
        string args = "-m gerber_ocr job --action geda-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportGeda, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ImportLibrepcb()
    {
        using var dlg = ExplorerOpen(Gv.ImportLibrepcb, "LibrePCB|*.csv;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-librepcb.plc");
        string args = "-m gerber_ocr job --action librepcb-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportLibrepcb, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ImportMentorNeu()
    {
        using var dlg = ExplorerOpen(Gv.ImportMentor, "Mentor Neutral|*.neu;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-mentor.plc");
        string args = "-m gerber_ocr job --action mentor-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportMentor, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ImportIdx()
    {
        using var dlg = ExplorerOpen(Gv.ImportIdx, "IDX|*.idx;*.xml;*.idxxml|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-idx.plc");
        string args = "-m gerber_ocr job --action idx-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportIdx, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ExportCharmhigh()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.CharmhighExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "charmhigh.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action charmhigh-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.CharmhighExport, () => Flash(Gv.CharmhighExport));
    }

    void ExportMirae()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.MiraeExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "mirae.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action mirae-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.MiraeExport, () => Flash(Gv.MiraeExport));
    }

    void ExportLpkf()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.LpkfExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "lpkf.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action lpkf-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.LpkfExport, () => Flash(Gv.LpkfExport));
    }

    void ExportOpenpnp()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.OpenpnpExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "openpnp.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action openpnp-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.OpenpnpExport, () => Flash(Gv.OpenpnpExport));
    }

    void ExportNovastar()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.NovastarExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "novastar.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action novastar-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.NovastarExport, () => Flash(Gv.NovastarExport));
    }

    void ExportLiteplacer()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.LiteplacerExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "liteplacer.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action liteplacer-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.LiteplacerExport, () => Flash(Gv.LiteplacerExport));
    }

    void ExportManncorp()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.ManncorpExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "manncorp.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action manncorp-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.ManncorpExport, () => Flash(Gv.ManncorpExport));
    }

    void ExportEton()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.EtonExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "eton.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action eton-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.EtonExport, () => Flash(Gv.EtonExport));
    }

    void ExportQihe()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.QiheExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "qihe.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action qihe-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.QiheExport, () => Flash(Gv.QiheExport));
    }

    void ExportHonde()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.HondeExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "honde.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action honde-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.HondeExport, () => Flash(Gv.HondeExport));
    }

    void ExportTm220()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.Tm220Export, Filter = "CSV|*.csv|*.*|*.*", FileName = "tm220.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action tm220-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.Tm220Export, () => Flash(Gv.Tm220Export));
    }

    void ExportApertures()
    {
        using var open = ExplorerOpen(Gv.ApertureList, Gv.Rs274 + "|*.gbx;*.gbr;*.gtl;*.gbl;*.*|*.*|*.*");
        if (open.ShowDialog(this) != DialogResult.OK) return;
        using var dlg = new SaveFileDialog { Title = Gv.ApertureList, Filter = "CSV|*.csv|*.*|*.*", FileName = "apertures.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string args = "-m gerber_ocr job --action aperture-list --input " + Q(open.FileName) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.ApertureList, () => Flash(Gv.ApertureList));
    }

    void ExportJuki()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.JukiExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "juki.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action juki-export --plc " + Q(plc) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.JukiExport, () => Flash(Gv.JukiExport));
    }

    void ExportCentroid()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.CentroidExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "centroid.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action centroid-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.CentroidExport, () => Flash(Gv.CentroidExport));
    }

    void ExportPanasonic()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.PanasonicExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "panasonic.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action panasonic-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.PanasonicExport, () => Flash(Gv.PanasonicExport));
    }

    void ExportFuji()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.FujiExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "fuji.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action fuji-export --plc " + Q(plc) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.FujiExport, () => Flash(Gv.FujiExport));
    }

    void LayerScale()
    {
        string? raw = AskText(Gv.LayerScale, "1.0");
        if (raw == null) return;
        double s;
        if (!double.TryParse(raw, NumberStyles.Float, CultureInfo.InvariantCulture, out s)) return;
        if (s == 0) return;
        RunCam("layer-scale", LayerArg() + " --dx " + s.ToString(CultureInfo.InvariantCulture), Gv.LayerScale);
    }

    void ExportYsup()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.YsupExport, Filter = "YSUP|*.ysup;*.txt|*.*|*.*", FileName = "program.ysup" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action ysup-export --plc " + Q(plc)
            + " --side " + (_side ?? "T")
            + " --line " + Q(_board.ProductionLine ?? "")
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.YsupExport, () => Flash(Gv.YsupExport));
    }

    void ExportSiemens()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.SiemensGroup, Filter = "CSV|*.csv|*.*|*.*", FileName = "YH_System.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action siemens-group --plc " + Q(plc) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.SiemensGroup, () => Flash(Gv.SiemensGroup));
    }

    void ExportMesReport()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var opt = new MesWipForm(_side);
        if (opt.ShowDialog(this) != DialogResult.OK) return;
        using var dlg = new SaveFileDialog { Title = Gv.MesReport, Filter = "Excel|*.xlsx", FileName = "report.xlsx" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action mes-report --plc " + Q(plc)
            + " --side " + opt.Side
            + " --line " + Q(opt.Machine)
            + " --stem " + Q(opt.Program)
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.MesReport, () => Flash(Gv.MesReport + " " + opt.Machine));
    }

    void SaveJobDb()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        string? name = AskText(Gv.JobDb, string.IsNullOrEmpty(_source) ? "job" : Path.GetFileName(_source));
        if (name == null) return;
        using var dlg = new SaveFileDialog { Title = Gv.JobDb, Filter = "SQLite|*.sqlite;*.db|*.*|*.*", FileName = "jobs.sqlite" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-db.json");
        string args = "-m gerber_ocr job --action db-save --plc " + Q(plc)
            + " --input " + Q(dlg.FileName)
            + " --stem " + Q(name)
            + " --side " + (_side ?? "T")
            + " --line " + Q(_board.ProductionLine ?? "")
            + " -o " + Q(outp);
        StartPython(args, Gv.JobDb, () =>
        {
            string notes = Path.ChangeExtension(outp, ".notes");
            Flash(File.Exists(notes) ? File.ReadAllText(notes, Encoding.UTF8).Trim() : Gv.JobDb);
        });
    }

    void LoadJobDb()
    {
        using var dlg = ExplorerOpen(Gv.LoadJobDb, "SQLite|*.sqlite;*.db|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string listp = Path.Combine(Path.GetTempPath(), "gerber-ocr-db-list.txt");
        string args = "-m gerber_ocr job --action db-list --input " + Q(dlg.FileName) + " -o " + Q(listp);
        StartPython(args, Gv.LoadJobDb, () =>
        {
            if (!File.Exists(listp)) { Flash(Gv.LoadJobDb); return; }
            var form = new JobDbForm(JobDbForm.FromPath(listp));
            form.Picked += id =>
            {
                string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-job.plc");
                string load = "-m gerber_ocr job --action db-load --input " + Q(dlg.FileName)
                    + " --lib-row " + id.ToString(CultureInfo.InvariantCulture)
                    + " -o " + Q(outp);
                StartPython(load, Gv.LoadJobDb, () =>
                {
                    if (File.Exists(outp)) LoadParts(outp);
                    _board.ShowMarkers = true;
                    RefreshCoordList();
                    _board.Invalidate();
                    Flash(Gv.LoadJobDb);
                });
            };
            form.Show(this);
        });
    }

    void ToggleSamples()
    {
        _includeSamples = !_includeSamples;
        Flash(Gv.SamplesOn + " " + (_includeSamples ? "1" : "0"));
    }

    void AskPrimTol()
    {
        string? raw = AskText(Gv.PrimTol, _primTol.ToString(CultureInfo.InvariantCulture));
        if (raw == null) return;
        double v;
        if (!double.TryParse(raw, NumberStyles.Float, CultureInfo.InvariantCulture, out v)) return;
        if (v < 0) v = 0;
        _primTol = v;
        Flash(Gv.PrimTol + " " + _primTol.ToString("0.###", CultureInfo.InvariantCulture));
    }

    string PreviewCacheArg()
    {
        if (string.IsNullOrEmpty(_previewPng)) return "";
        string cache = Path.ChangeExtension(_previewPng!, ".job.pkl");
        if (!File.Exists(cache)) return "";
        return " --cache " + Q(cache);
    }

    void ExtractPadsJob(string action, string extra, string done, bool replace = false)
    {
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-extract.plc");
        string args = "-m gerber_ocr job --action " + action + " --plc " + Q(plc) + " -o " + Q(outp);
        extra = (extra ?? "") + PreviewCacheArg();
        if (!string.IsNullOrEmpty(extra)) args += " " + extra;
        StartPython(args, done, () =>
        {
            if (File.Exists(outp))
            {
                if (replace)
                    LoadParts(outp);
                else
                    AppendParts(outp);
            }
            _board.ShowMarkers = true;
            RefreshCoordList();
            _board.Invalidate();
            string notes = Path.ChangeExtension(outp, ".notes");
            Flash(File.Exists(notes) ? File.ReadAllText(notes, Encoding.UTF8).Trim() : done);
        });
    }

    void AppendParts(string path)
    {
        var keep = new List<BoardPart>(_board.Parts);
        LoadParts(path);
        keep.AddRange(_board.Parts);
        _board.Parts.Clear();
        _board.Parts.AddRange(keep);
        RefreshCoordList();
    }

    void ExportFeederSetup()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var opt = new MesWipForm(_side);
        if (opt.ShowDialog(this) != DialogResult.OK) return;
        using var dlg = new SaveFileDialog { Title = Gv.FeederSetup, Filter = "Excel|*.xlsx", FileName = "feeder.xlsx" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action feeder-setup --plc " + Q(plc)
            + " --side " + opt.Side
            + " --line " + Q(opt.Machine)
            + " --stem " + Q(opt.Program)
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.FeederSetup, () => Flash(Gv.FeederSetup + " " + opt.Machine));
    }

    void CheckFeederSetup()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        RunJob("feeder-check", "", Gv.FeederCheck);
    }

    void ExportNozzleSetup()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var opt = new MesWipForm(_side);
        if (opt.ShowDialog(this) != DialogResult.OK) return;
        using var dlg = new SaveFileDialog { Title = Gv.NozzleSetup, Filter = "Excel|*.xlsx", FileName = "nozzle.xlsx" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action nozzle-setup --plc " + Q(plc)
            + " --side " + opt.Side
            + " --line " + Q(opt.Machine)
            + " --stem " + Q(opt.Program)
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.NozzleSetup, () => Flash(Gv.NozzleSetup + " " + opt.Machine));
    }

    void AssignNozzles()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        RunJob("assign-nozzle", "", Gv.AssignNozzle);
    }

    void ImportKicadPos()
    {
        using var dlg = ExplorerOpen(Gv.ImportKicad, "KiCad|*.pos;*.kicad_pcb;*.kicad_mod;*.csv;*.txt;*.net|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-kicad.plc");
        string args = "-m gerber_ocr job --action kicad-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportKicad, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ImportZukenFte()
    {
        using var dlg = ExplorerOpen(Gv.ImportZuken, "Zuken FTE|*.fte;*.txt;*.csv|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-zuken.plc");
        string args = "-m gerber_ocr job --action zuken-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportZuken, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ExportSpi()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.SpiExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "spi.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action spi-export --plc " + Q(plc) + " --side=" + Q(_side) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.SpiExport, () => Flash(Gv.SpiExport));
    }

    void ExportFiducials()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.FiducialExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "fiducial.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action fiducial-export --plc " + Q(plc) + " --side=" + Q(_side) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.FiducialExport, () => Flash(Gv.FiducialExport));
    }

    void ExportBadmarksCsv()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.BadmarkExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "badmark.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action badmark-export --plc " + Q(plc) + " --side=" + Q(_side) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.BadmarkExport, () => Flash(Gv.BadmarkExport));
    }



    void DeleteGraphic()
    {
        SnapshotPadUndo();
        string boxes = SelectedGraphicBoxes();
        if (string.IsNullOrEmpty(boxes))
        {
            _board.DeleteSelectedGraphics();
            Flash(Gv.DeleteGraphic);
            return;
        }
        RunCam("delete-graphic", "--boxes " + Q(boxes), Gv.DeleteGraphic);
    }

    void SnapshotPadUndo()
    {
        _overlayUndo.Clear();
        foreach (var gp in _board.GraphicPads)
        {
            if (!gp.Selected) continue;
            var copy = new GraphicPad { X = gp.X, Y = gp.Y, W = gp.W, H = gp.H, Layer = gp.Layer, Kind = gp.Kind };
            if (gp.Pts != null && gp.Pts.Length > 0)
            {
                copy.Pts = new PointD[gp.Pts.Length];
                Array.Copy(gp.Pts, copy.Pts, gp.Pts.Length);
            }
            _overlayUndo.Add(copy);
        }
        if (string.IsNullOrEmpty(_previewPng) || !File.Exists(_previewPng!)) return;
        try
        {
            Directory.CreateDirectory(_padUndoDir);
            foreach (var src in new[]
            {
                _previewPng!,
                Path.ChangeExtension(_previewPng!, ".job.pkl"),
                Path.ChangeExtension(_previewPng!, ".pads"),
                Path.ChangeExtension(_previewPng!, ".plc"),
                Path.ChangeExtension(_previewPng!, ".meta"),
                Path.ChangeExtension(_previewPng!, ".layers"),
            })
            {
                if (!File.Exists(src)) continue;
                File.Copy(src, Path.Combine(_padUndoDir, Path.GetFileName(src)), true);
            }
        }
        catch (Exception)
        {
        }
    }

    void UndoDeletedPads()
    {
        if (!string.IsNullOrEmpty(_previewPng))
        {
            string srcPng = Path.Combine(_padUndoDir, Path.GetFileName(_previewPng!));
            if (File.Exists(srcPng))
            {
                try
                {
                    foreach (var name in Directory.GetFiles(_padUndoDir))
                    {
                        string dest = Path.Combine(Path.GetDirectoryName(_previewPng!) ?? "", Path.GetFileName(name));
                        File.Copy(name, dest, true);
                    }
                    ReloadPreview();
                    Flash(Gv.UndoPads);
                    return;
                }
                catch (Exception)
                {
                }
            }
        }
        if (_overlayUndo.Count == 0) { Flash(Gv.UndoPads); return; }
        foreach (var gp in _overlayUndo)
            _board.GraphicPads.Add(gp);
        _overlayUndo.Clear();
        _board.Invalidate();
        Flash(Gv.UndoPads);
    }

    void LocateSelected()
    {
        BoardPart? hit = null;
        foreach (var p in _board.Parts)
            if (p.Selected) { hit = p; break; }
        if (hit == null && _board.Parts.Count > 0) hit = _board.Parts[0];
        if (hit == null) { Flash(Gv.NoParts); return; }
        _board.ShowMarkers = true;
        _board.ShowLabels = true;
        _board.CadWorld(hit, out double hx, out double hy);
        _board.CadDrawSize(hit, out double hw0, out double hh0);
        double hw = Math.Max(Math.Abs(hw0), 1.6);
        double hh = Math.Max(Math.Abs(hh0), 1.6);
        _board.ZoomToMm(hx - hw, hy - hh, hx + hw, hy + hh);
        Flash(Gv.Locate);
    }

    void InsertAtCross()
    {
        _board.MmAtClient(_board.MouseClient, out double x, out double y);
        BoardPart? seed = null;
        foreach (var p in _board.Parts)
            if (p.Selected) { seed = p; break; }
        string name = NextRefdes(seed);
        foreach (var p in _board.Parts) p.Selected = false;
        var part = new BoardPart
        {
            Refdes = name,
            X = x,
            Y = y,
            Rot = seed != null ? seed.Rot : 0,
            W = seed != null ? seed.W : 1.0,
            H = seed != null ? seed.H : 0.5,
            Part = seed != null ? seed.Part : "",
            Lib = seed != null ? seed.Lib : "",
            Mat = seed != null ? seed.Mat : "",
            Station = seed != null ? seed.Station : "",
            Selected = true,
            Match = Gv.Insert,
        };
        if (seed != null)
        {
            foreach (var kv in seed.Extra)
            {
                if (string.Equals(kv.Key, "sel", StringComparison.OrdinalIgnoreCase)) continue;
                part.Extra[kv.Key] = kv.Value;
            }
        }
        _board.Parts.Add(part);
        _board.ShowMarkers = true;
        RefreshCoordList();
        _board.Invalidate();
        Flash(Gv.Insert);
    }

    string NextRefdes(BoardPart? seed)
    {
        string text = seed != null && !string.IsNullOrEmpty(seed.Refdes) ? seed.Refdes : "";
        if (string.IsNullOrEmpty(text))
        {
            for (int i = _board.Parts.Count - 1; i >= 0; i--)
            {
                if (!string.IsNullOrEmpty(_board.Parts[i].Refdes))
                {
                    text = _board.Parts[i].Refdes;
                    break;
                }
            }
        }
        if (string.IsNullOrEmpty(text)) text = "P";
        int n = 0;
        while (n < text.Length && char.IsLetter(text[n])) n++;
        string prefix = n > 0 ? text.Substring(0, n) : "P";
        int max = 0;
        foreach (var p in _board.Parts)
        {
            string name = p.Refdes ?? "";
            if (name.StartsWith(prefix, StringComparison.OrdinalIgnoreCase) && name.Length > prefix.Length)
            {
                int v;
                if (int.TryParse(name.Substring(prefix.Length), NumberStyles.Integer, CultureInfo.InvariantCulture, out v) && v > max)
                    max = v;
            }
        }
        return prefix + (max + 1).ToString(CultureInfo.InvariantCulture);
    }

    void SetAutoOrigin()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NeedGrab); return; }
        RunJob("origin", SelectedArg(), Gv.OriginSet);
    }

    void QuickSave()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        if (!string.IsNullOrEmpty(_previewPng))
        {
            WritePartsPlc(Path.ChangeExtension(_previewPng!, ".plc"));
            Flash(Gv.SaveS);
            return;
        }
        SaveArchive();
    }

    void ImportPdfOverlay()
    {
        using var dlg = ExplorerOpen(Gv.ImportPdf, "PDF / PNG|*.pdf;*.png;*.jpg;*.jpeg;*.bmp|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        RunCam("import-pdf", "--input " + Q(dlg.FileName), Gv.ImportPdf);
    }

    void ViewPdfInfo()
    {
        using var dlg = ExplorerOpen(Gv.ViewPdf, "PDF|*.pdf|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-pdf.json");
        string args = "-m gerber_ocr job --action pdf-info --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.PdfInfo, () =>
        {
            if (File.Exists(outp))
                Flash(File.ReadAllText(outp, Encoding.UTF8));
            else
                Flash(Gv.PdfInfo);
        });
    }

    void CheckCoords()
    {
        using var dlg = ExplorerOpen(Gv.CoordCheck, "CSV / Excel|*.csv;*.xlsx;*.xls|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        RunJob("check-coords", "--input " + Q(dlg.FileName), Gv.Checked);
    }

    void ImportCoordCheck()
    {
        using var dlg = ExplorerOpen(Gv.ImportCoordCheck, "CSV / Excel|*.csv;*.xlsx;*.xls|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        RunJob("check-coords", "--input " + Q(dlg.FileName), Gv.ImportCoordCheck);
    }

    void ExportYamaha(string action)
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        string? folder = PickExportFolder();
        if (folder == null) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string outp = Path.Combine(folder, ExportStem() + ".plc");
        string args = "-m gerber_ocr job --action " + action + " --plc " + Q(plc)
            + " --stem " + Q(ExportStem()) + " -o " + Q(outp);
        StartPython(args, action == "yamaha-bom" ? Gv.YamahaBom : (action == "yamaha-export" ? Gv.YamahaExport : Gv.YamahaCad), () =>
        {
            if (File.Exists(outp)) LoadParts(outp);
            string notes = Path.ChangeExtension(outp, ".notes");
            Flash(File.Exists(notes) ? File.ReadAllText(notes, Encoding.UTF8).Trim() : Gv.YamahaCad);
        });
    }

    void RunJob(string action, string extra, string done)
    {
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-job.plc");
        string args = "-m gerber_ocr job --action " + action + " --plc " + Q(plc) + " -o " + Q(outp);
        if (!string.IsNullOrEmpty(extra)) args += " " + extra;
        StartPython(args, done, () =>
        {
            if (File.Exists(outp)) LoadParts(outp);
            ApplyPlcSelection(outp);
            _board.ShowMarkers = true;
            _board.ClearArrayGhosts();
            RefreshCoordList();
            _board.Invalidate();
            string notes = Path.ChangeExtension(outp, ".notes");
            if (File.Exists(notes))
            {
                string t = File.ReadAllText(notes, Encoding.UTF8).Trim();
                Flash(t.Length > 0 ? t : done);
            }
            else
                Flash(done);
        });
    }


    static string? AskText(string title, string value)
    {
        using var f = new Form
        {
            Text = Gv.Title,
            Width = 360,
            Height = 140,
            FormBorderStyle = FormBorderStyle.FixedDialog,
            StartPosition = FormStartPosition.CenterParent,
        };
        var box = new TextBox { Text = value, Left = 12, Top = 16, Width = 320 };
        var ok = new Button { Text = "确定", DialogResult = DialogResult.OK, Left = 160, Top = 56 };
        var cancel = new Button { Text = "取消", DialogResult = DialogResult.Cancel, Left = 250, Top = 56 };
        f.Controls.Add(box);
        f.Controls.Add(new Label { Text = title, Left = 12, Top = 0, AutoSize = true });
        f.Controls.Add(ok);
        f.Controls.Add(cancel);
        f.AcceptButton = ok;
        f.CancelButton = cancel;
        return f.ShowDialog() == DialogResult.OK ? box.Text : null;
    }

    void SetPolarity(bool neg)
    {
        _board.Negative = neg;
        _sub.Negative = neg;
        _board.Invalidate();
        _sub.Invalidate();
        Flash(neg ? Gv.Negative : Gv.Positive);
    }

    void InvertParts()
    {
        foreach (var p in _board.Parts)
            p.Selected = !p.Selected;
        RefreshCoordList();
        _board.Invalidate();
        Flash(Gv.InvertPick);
    }

    void InvertGraphics() { _board.InvertGraphicsSel(); RefreshCoordList(); Flash(Gv.InvertGraphic); }

    void SelectSameKind()
    {
        BoardPart? seed = null;
        foreach (var p in _board.Parts)
            if (p.Selected) { seed = p; break; }
        if (seed == null && _board.Parts.Count > 0) seed = _board.Parts[0];
        if (seed == null) return;
        foreach (var p in _board.Parts)
            p.Selected = p.Pads == seed.Pads;
        RefreshCoordList();
        _board.Invalidate();
        Flash(Gv.SameKindDone);
    }

    void SelectSame(string field)
    {
        BoardPart? seed = null;
        foreach (var p in _board.Parts)
            if (p.Selected) { seed = p; break; }
        if (seed == null) return;
        string val = field == "Refdes" ? seed.Refdes : field == "Mat" ? seed.Mat : seed.Part;
        foreach (var p in _board.Parts)
        {
            string cur = field == "Refdes" ? p.Refdes : field == "Mat" ? p.Mat : p.Part;
            p.Selected = string.Equals(cur, val, StringComparison.OrdinalIgnoreCase) && val.Length > 0;
        }
        RefreshCoordList();
        _board.Invalidate();
    }

    void DeleteEmpty()
    {
        _board.Parts.RemoveAll(p => string.IsNullOrWhiteSpace(p.Refdes));
        RefreshCoordList();
        _board.Invalidate();
        Flash(Gv.EmptyDeleted);
    }

    void MarkDup()
    {
        var counts = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        foreach (var p in _board.Parts)
            if (!string.IsNullOrEmpty(p.Refdes))
                counts[p.Refdes] = counts.TryGetValue(p.Refdes, out int n) ? n + 1 : 1;
        foreach (var p in _board.Parts)
            if (!string.IsNullOrEmpty(p.Refdes) && counts[p.Refdes] > 1)
                p.Match = Gv.DupMarked;
        Flash(Gv.DupMarked);
    }

    void DeleteSelected()
    {
        _board.Parts.RemoveAll(p => p.Selected);
        RefreshCoordList();
        _board.Invalidate();
        Flash(Gv.DeleteSel);
    }

    void DeleteUnderCross()
    {
        var hit = SelectedOrNearest(_crossX, _crossY);
        if (hit == null) { Flash(Gv.NoParts); return; }
        _board.Parts.Remove(hit);
        RefreshCoordList();
        _board.Invalidate();
        Flash(Gv.DeletedUnder);
    }

    void FillFromTiles()
    {
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-job.plc");
        StartPython("-m gerber_ocr job --action fill-tiles --plc " + Q(plc) + " -o " + Q(outp), Gv.FillFromTile, () =>
        {
            if (File.Exists(outp)) LoadParts(outp);
            ApplyPlcSelection(outp);
            _board.ShowMarkers = true;
            RefreshCoordList();
            _board.Invalidate();
            _tileTable = Path.ChangeExtension(outp, ".tiles");
            if (File.Exists(_tileTable))
            {
                var dlg = new TileForm(TileForm.FromPath(_tileTable));
                dlg.Show(this);
            }
            string notes = Path.ChangeExtension(outp, ".notes");
            Flash(File.Exists(notes) ? File.ReadAllText(notes, Encoding.UTF8).Trim() : Gv.FillFromTile);
        });
    }

    void ShowTileInfo()
    {
        string path = _tileTable;
        if (string.IsNullOrEmpty(path) || !File.Exists(path))
        {
            string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-job.plc");
            path = Path.ChangeExtension(outp, ".tiles");
        }
        if (!File.Exists(path)) { Flash(Gv.TileInfo); return; }
        var dlg = new TileForm(TileForm.FromPath(path));
        dlg.Show(this);
        Flash(Gv.TileInfo);
    }

    void SimplifyBomFile()
    {
        using var dlg = ExplorerOpen(Gv.SimplifyBom, "CSV / Excel|*.csv;*.xlsx;*.xls|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-simple.plc");
        StartPython("-m gerber_ocr job --action simplify-bom --input " + Q(dlg.FileName) + " -o " + Q(outp) + " --stem simple", Gv.SimplifyBom, () =>
        {
            string notes = Path.ChangeExtension(outp, ".notes");
            Flash(File.Exists(notes) ? File.ReadAllText(notes, Encoding.UTF8).Trim() : Gv.SimplifyBom);
        });
    }

    void BackupDir()
    {
        using var dlg = new FolderBrowserDialog { Description = Gv.BackupDir };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-backup.json");
        StartPython("-m gerber_ocr job --action backup-dir --input " + Q(dlg.SelectedPath) + " -o " + Q(outp), Gv.BackupDir, () =>
        {
            string notes = Path.ChangeExtension(outp, ".notes");
            Flash(File.Exists(notes) ? File.ReadAllText(notes, Encoding.UTF8).Trim() : Gv.BackupDir);
        });
    }

    void ImportDeviceLib()
    {
        using var dlg = ExplorerOpen(Gv.ImportLib, "FDX|*.fdx;*.csv|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-lib.txt");
        StartPython("-m gerber_ocr job --action lib-import --input " + Q(dlg.FileName) + " --line user -o " + Q(outp), Gv.ImportLib, () => Flash(Gv.ImportLib));
    }

    void PrecheckBom()
    {
        using var dlg = ExplorerOpen(Gv.PrecheckBom, "CSV / Excel|*.csv;*.xlsx;*.xls|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-precheck.json");
        StartPython("-m gerber_ocr job --action precheck-bom --input " + Q(dlg.FileName) + " -o " + Q(outp), Gv.PrecheckBom, () =>
        {
            string notes = Path.ChangeExtension(outp, ".notes");
            Flash(File.Exists(notes) ? File.ReadAllText(notes, Encoding.UTF8).Trim() : Gv.PrecheckBom);
        });
    }

    void ImportMesTicket()
    {
        using var dlg = ExplorerOpen(Gv.ImportMes, "JSON|*.json|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-mes.plc");
        string args = "-m gerber_ocr job --action mes-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportMes, () => { LoadParts(outp); Flash(Gv.ImportMes); });
    }

    void ExportMesJob()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var opt = new MesWipForm(_side);
        if (opt.ShowDialog(this) != DialogResult.OK) return;
        using var dlg = new SaveFileDialog { Title = Gv.MesJob, Filter = "JSON|*.json", FileName = "job.json" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action mes-job --plc " + Q(plc)
            + " --side " + opt.Side
            + " --line " + Q(opt.Machine)
            + " --stem " + Q(opt.Program)
            + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.MesJob, () => Flash(Gv.MesJob + " " + opt.Machine));
    }

    void ShowHelp(string title, string body)
    {
        MessageBox.Show(this, body, title);
    }

    void CopyView()
    {
        if (_board.BoardImage != null)
            Clipboard.SetImage(_board.BoardImage);
        Flash(Gv.CopiedView);
    }

    void CopyCoords()
    {
        var sb = new StringBuilder();
        foreach (var p in _board.Parts)
        {
            _board.CadWorld(p, out double cx, out double cy);
            sb.AppendLine(string.Format(CultureInfo.InvariantCulture, "{0}\t{1:0.000}\t{2:0.000}", p.Refdes, cx - _cadOx, cy - _cadOy));
        }
        Clipboard.SetText(sb.ToString());
        Flash(Gv.CopiedClip);
    }

    void ImportNetlist()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = ExplorerOpen(Gv.ImportNet, "IPC-D-356|*.356;*.ipc;*.net;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-net.plc");
        string args = "-m gerber_ocr job --action ipc356-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportNet, () => { LoadParts(outp); Flash(Gv.NetImported); });
    }

    void ExportIpc356()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.Ipc356Export, Filter = "IPC-D-356|*.356;*.net|*.*|*.*", FileName = "net.356" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action ipc356-export --plc " + Q(plc) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.Ipc356Export, () => Flash(Gv.Ipc356Export));
    }


    void ImportIpc2581()
    {
        using var dlg = ExplorerOpen(Gv.ImportIpc2581, "IPC-2581|*.xml;*.cvg;*.ipc|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-ipc2581.plc");
        string args = "-m gerber_ocr job --action ipc2581-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportIpc2581, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ImportOdb()
    {
        using var dlg = ExplorerOpen(Gv.ImportOdb, "ODB++|components;comp_+*;comp_-*|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-odb.plc");
        string args = "-m gerber_ocr job --action odb-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportOdb, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }


    void ImportPnp()
    {
        using var dlg = ExplorerOpen(Gv.ImportPnp, "CSV / Excel / POS|*.csv;*.xlsx;*.xls;*.txt;*.pos|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-pnp.plc");
        string args = "-m gerber_ocr job --action pnp-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportPnp, () => { LoadParts(outp); _board.ShowMarkers = true; _board.ShowLabels = true; Flash(Gv.CadImported); });
    }

    void ImportPanasonicCrb()
    {
        using var dlg = ExplorerOpen(Gv.ImportCrb, "Panasonic CRB / ZIP|*.crb;*.zip;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-crb.plc");
        string args = "-m gerber_ocr job --action crb-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportCrb, () => FinishProgramImport(outp));
    }

    void ImportYamahaYgx()
    {
        using var dlg = ExplorerOpen(Gv.ImportYgx, "Yamaha YGX / ZIP|*.ygx;*.xml;*.zip|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-ygx.plc");
        string args = "-m gerber_ocr job --action ygx-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportYgx, () => FinishProgramImport(outp));
    }

    void ImportSamsungOpt()
    {
        using var dlg = ExplorerOpen(Gv.ImportOpt, "Samsung OPT / ZIP|*.opt;*.zip|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-opt.plc");
        string args = "-m gerber_ocr job --action opt-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportOpt, () => FinishProgramImport(outp));
    }

    void ImportGencad()
    {
        using var dlg = ExplorerOpen(Gv.ImportGencad, "GenCAD|*.cad;*.gcd;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-gencad.plc");
        string args = "-m gerber_ocr job --action gencad-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportGencad, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }


    void ImportIdf()
    {
        using var dlg = ExplorerOpen(Gv.ImportIdf, "IDF|*.emn;*.emp;*.idf;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-idf.plc");
        string args = "-m gerber_ocr job --action idf-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportIdf, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ImportIdfOutline()
    {
        using var dlg = ExplorerOpen(Gv.IdfOutline, "IDF|*.emn;*.emp;*.idf;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        RunCam("idf-outline", "--input " + Q(dlg.FileName), Gv.IdfOutline);
    }


    void ImportDsn()
    {
        using var dlg = ExplorerOpen(Gv.ImportDsn, "Specctra DSN|*.dsn;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-dsn.plc");
        string args = "-m gerber_ocr job --action dsn-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportDsn, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ExportKitting()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var opt = new MesWipForm(_side);
        if (opt.ShowDialog(this) != DialogResult.OK) return;
        using var dlg = new SaveFileDialog { Title = Gv.Kitting, Filter = "Excel|*.xlsx", FileName = "kitting.xlsx" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string stem = string.IsNullOrEmpty(opt.Program) ? ExportStem() : opt.Program;
        string args = "-m gerber_ocr job --action kitting --plc " + Q(plc)
            + " --side " + opt.Side + " --line " + Q(opt.Machine) + " --stem " + Q(stem) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.Kitting, () =>
        {
            string sidecar = Path.ChangeExtension(dlg.FileName, ".plc");
            if (File.Exists(sidecar)) LoadParts(sidecar);
            Flash(Gv.Kitting + " " + opt.Machine);
        });
    }

    void CheckKitting()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = ExplorerOpen(Gv.ImportStock, "CSV / Excel|*.csv;*.xlsx;*.xls;*.txt|*.*|*.*");
        string extra = "";
        if (dlg.ShowDialog(this) == DialogResult.OK)
            extra = "--input " + Q(dlg.FileName);
        RunJob("kitting-check", extra, Gv.KittingCheck);
    }

    void ImportStock()
    {
        using var dlg = ExplorerOpen(Gv.ImportStock, "CSV / Excel|*.csv;*.xlsx;*.xls;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-stock.plc");
        string args = "-m gerber_ocr job --action stock-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportStock, () => { LoadParts(outp); Flash(Gv.ImportStock); });
    }

    void ExportShortage()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var inv = ExplorerOpen(Gv.ImportStock, "CSV / Excel|*.csv;*.xlsx;*.xls;*.txt|*.*|*.*");
        string extra = "";
        if (inv.ShowDialog(this) == DialogResult.OK)
            extra = " --input " + Q(inv.FileName);
        using var dlg = new SaveFileDialog { Title = Gv.Shortage, Filter = "Excel|*.xlsx", FileName = "shortage.xlsx" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action shortage --plc " + Q(plc) + extra + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.Shortage, () => Flash(Gv.Shortage));
    }

    void ExtractOdbPads()
    {
        using var dlg = ExplorerOpen(Gv.OdbPads, "ODB++|features;features2;matrix|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string src = dlg.FileName;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-odb-pads.plc");
        string args = "-m gerber_ocr job --action odb-pads --input " + Q(src) + " -o " + Q(outp);
        StartPython(args, Gv.OdbPads, () => { LoadParts(outp); Flash(Gv.OdbPads); });
    }

    void ApplyIpc2581Panel()
    {
        using var dlg = ExplorerOpen(Gv.Ipc2581Panel, "IPC-2581|*.xml;*.cvg;*.ipc|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-panel.plc");
        string args = "-m gerber_ocr job --action ipc2581-panel --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.Ipc2581Panel, () => { LoadParts(outp); Flash(Gv.Ipc2581Panel); });
    }

    void ApplyOdbPanel()
    {
        using var dlg = ExplorerOpen(Gv.OdbPanel, "ODB++|stephdr|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string src = dlg.FileName;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-odb-panel.plc");
        string args = "-m gerber_ocr job --action odb-panel --plc " + Q(plc)
            + " --input " + Q(src) + " -o " + Q(outp);
        StartPython(args, Gv.OdbPanel, () => { LoadParts(outp); Flash(Gv.OdbPanel); });
    }

    void ExportAoi()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.AoiExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "aoi.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action aoi-export --plc " + Q(plc) + " --side=" + Q(_side) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.AoiExport, () => Flash(Gv.AoiExport));
    }

    void ApplyIpc2581Layers()
    {
        using var dlg = ExplorerOpen(Gv.Ipc2581Layers, "IPC-2581|*.xml;*.cvg;*.ipc|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        RunCam("ipc2581-layers", "--input " + Q(dlg.FileName), Gv.Ipc2581Layers);
    }

    void ImportPadsAscii()
    {
        using var dlg = ExplorerOpen(Gv.ImportPads, "PADS ASCII|*.asc;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-pads.plc");
        string args = "-m gerber_ocr job --action pads-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportPads, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ExtractIpc2581Pads()
    {
        using var dlg = ExplorerOpen(Gv.Ipc2581Pads, "IPC-2581|*.xml;*.cvg;*.ipc|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-ipc2581-pads.plc");
        string args = "-m gerber_ocr job --action ipc2581-pads --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.Ipc2581Pads, () => { LoadParts(outp); Flash(Gv.Ipc2581Pads); });
    }

    void ExtractEasyedaPads()
    {
        using var dlg = ExplorerOpen(Gv.EasyedaPads, "EasyEDA JSON|*.json|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-easyeda-pads.plc");
        string args = "-m gerber_ocr job --action easyeda-pads --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.EasyedaPads, () => { LoadParts(outp); Flash(Gv.EasyedaPads); });
    }

    void ExtractKicadPads()
    {
        using var dlg = ExplorerOpen(Gv.KicadPads, "KiCad PCB|*.kicad_pcb;*.kicad_mod|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-kicad-pads.plc");
        string args = "-m gerber_ocr job --action kicad-pads --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.KicadPads, () => { LoadParts(outp); Flash(Gv.KicadPads); });
    }

    void ExtractEaglePads()
    {
        using var dlg = ExplorerOpen(Gv.EaglePads, "Eagle|*.brd;*.xml|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-eagle-pads.plc");
        string args = "-m gerber_ocr job --action eagle-pads --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.EaglePads, () => { LoadParts(outp); Flash(Gv.EaglePads); });
    }

    void ExtractDiptracePads()
    {
        using var dlg = ExplorerOpen(Gv.DiptracePads, "DipTrace XML|*.xml;*.dip|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-diptrace-pads.plc");
        string args = "-m gerber_ocr job --action diptrace-pads --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.DiptracePads, () => { LoadParts(outp); Flash(Gv.DiptracePads); });
    }

    void ExtractGencadPads()
    {
        using var dlg = ExplorerOpen(Gv.GencadPads, "GenCAD|*.cad;*.gcd;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-gencad-pads.plc");
        string args = "-m gerber_ocr job --action gencad-pads --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.GencadPads, () => { LoadParts(outp); Flash(Gv.GencadPads); });
    }

    void ExtractPadsPads()
    {
        using var dlg = ExplorerOpen(Gv.PadsPads, "PADS ASCII|*.asc;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-pads-pads.plc");
        string args = "-m gerber_ocr job --action pads-pads --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.PadsPads, () => { LoadParts(outp); Flash(Gv.PadsPads); });
    }

    void ExtractDsnPads()
    {
        using var dlg = ExplorerOpen(Gv.DsnPads, "Specctra DSN|*.dsn;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-dsn-pads.plc");
        string args = "-m gerber_ocr job --action dsn-pads --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.DsnPads, () => { LoadParts(outp); Flash(Gv.DsnPads); });
    }

    void ExtractGedaPads()
    {
        using var dlg = ExplorerOpen(Gv.GedaPads, "gEDA PCB|*.pcb;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-geda-pads.plc");
        string args = "-m gerber_ocr job --action geda-pads --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.GedaPads, () => { LoadParts(outp); Flash(Gv.GedaPads); });
    }

    void ApplyGbrjob()
    {
        using var dlg = ExplorerOpen(Gv.ApplyGbrjob, "Gerber Job|*.gbrjob;*.json|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        RunCam("gbrjob-apply", "--input " + Q(dlg.FileName), Gv.ApplyGbrjob);
    }

    void ExportMycronic()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.MycronicExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "mycronic.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action mycronic-export --plc " + Q(plc) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.MycronicExport, () => Flash(Gv.MycronicExport));
    }

    void ExportSamsung()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.SamsungExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "samsung.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action samsung-export --plc " + Q(plc) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.SamsungExport, () => Flash(Gv.SamsungExport));
    }


    void ImportEagleMnt()
    {
        using var dlg = ExplorerOpen(Gv.ImportEagle, "Eagle|*.brd;*.mnt;*.drd;*.txt|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-eagle.plc");
        string args = "-m gerber_ocr job --action eagle-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportEagle, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ImportCadenceReport()
    {
        using var dlg = ExplorerOpen(Gv.ImportCadence, "Cadence|*.txt;*.rpt;*.csv|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-cadence.plc");
        string args = "-m gerber_ocr job --action cadence-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportCadence, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ImportOrcadMax()
    {
        using var dlg = ExplorerOpen(Gv.ImportOrcad, "OrCAD MAX|*.max;*.txt;*.asc|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        if (_board.Parts.Count > 0) WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-orcad.plc");
        string args = "-m gerber_ocr job --action orcad-import --plc " + Q(plc)
            + " --input " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportOrcad, () => { LoadParts(outp); Flash(Gv.CadImported); });
    }

    void ExportSiplace()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.SiplaceExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "siplace.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action siplace-export --plc " + Q(plc) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.SiplaceExport, () => Flash(Gv.SiplaceExport));
    }

    void ExportAssembleon()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.AssembleonExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "assembleon.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action assembleon-export --plc " + Q(plc) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.AssembleonExport, () => Flash(Gv.AssembleonExport));
    }

    void ExportUniversal()
    {
        if (_board.Parts.Count == 0) { Flash(Gv.NoParts); return; }
        using var dlg = new SaveFileDialog { Title = Gv.UniversalExport, Filter = "CSV|*.csv|*.*|*.*", FileName = "universal.csv" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string args = "-m gerber_ocr job --action universal-export --plc " + Q(plc) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.UniversalExport, () => Flash(Gv.UniversalExport));
    }

    void ImportBom()
    {
        using var dlg = ExplorerOpen(Gv.ImportBom, "CSV / Excel|*.csv;*.xlsx;*.xls|*.*|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-bom.plc");
        string args = "-m gerber_ocr job --action apply-bom --plc " + Q(plc) + " --bom " + Q(dlg.FileName) + " -o " + Q(outp);
        StartPython(args, Gv.ImportBom, () => { LoadParts(outp); Flash(Gv.BomImported); });
    }

    void MergeCadBom()
    {
        string cad = "";
        if (_board.Parts.Count == 0)
        {
            using var cadDlg = ExplorerOpen(Gv.MergeCadBom, "CSV / Excel|*.csv;*.xlsx;*.xls|*.*|*.*");
            if (cadDlg.ShowDialog(this) != DialogResult.OK) return;
            cad = cadDlg.FileName;
        }
        using var bomDlg = ExplorerOpen(Gv.ImportBom, "CSV / Excel|*.csv;*.xlsx;*.xls|*.*|*.*");
        if (bomDlg.ShowDialog(this) != DialogResult.OK) return;
        string extra = "--bom " + Q(bomDlg.FileName);
        if (!string.IsNullOrEmpty(cad))
            extra += " --cad " + Q(cad);
        RunJob("merge-cad-bom", extra, Gv.MergeCadBom);
    }

    void EditComp()
    {
        BoardPart? p = null;
        foreach (var x in _board.Parts) if (x.Selected) { p = x; break; }
        if (p == null) { Flash(Gv.NoParts); return; }
        using var dlg = new CompForm(p);
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        p.Refdes = dlg.Refdes;
        void applyBody(BoardPart t)
        {
            t.Part = dlg.PartName;
            t.Lib = dlg.Lib;
            t.Mat = dlg.Mat;
            t.Station = dlg.Station;
            t.Fid = dlg.Fid;
            t.Bad = dlg.Bad;
            t.Rot = dlg.Rot;
            t.W = dlg.W;
            t.H = dlg.H;
            if (!string.IsNullOrEmpty(dlg.Feeder))
                t.Extra["feeder"] = dlg.Feeder;
            if (!string.IsNullOrEmpty(dlg.Nozzle))
                t.Extra["nozzle"] = dlg.Nozzle;
            if (!string.IsNullOrEmpty(dlg.WorkTable))
                t.Extra["work_table"] = dlg.WorkTable;
        }
        applyBody(p);
        if (dlg.ApplyAll)
        {
            foreach (var t in _board.Parts)
                if (t.Selected) applyBody(t);
        }
        RefreshCoordList();
        Flash(Gv.EditedComp);
    }

    void FindComp()
    {
        string? name = AskText(Gv.FindComp, "");
        if (string.IsNullOrEmpty(name)) return;
        string needle = name!.Trim();
        _findHits.Clear();
        for (int i = 0; i < _board.Parts.Count; i++)
        {
            if (!PartPassesFind(_board.Parts[i], needle))
                continue;
            _findHits.Add(i);
        }
        if (_findHits.Count == 0)
        {
            Flash(Gv.NoParts);
            return;
        }
        _findAt = 0;
        RefreshCoordList();
        FocusFound(_findHits[0]);
    }

    bool PartPassesFind(BoardPart p, string needle)
    {
        if (IsMarkLike(p))
        {
            if (needle.IndexOf("MARK", StringComparison.OrdinalIgnoreCase) < 0
                && needle.IndexOf("FID", StringComparison.OrdinalIgnoreCase) < 0)
                return false;
        }
        if (!PassesCoordSide(p))
            return false;
        string rd = p.Refdes ?? "";
        if (rd.IndexOf(needle, StringComparison.OrdinalIgnoreCase) >= 0)
            return true;
        string mat = p.Mat ?? "";
        if (mat.IndexOf(needle, StringComparison.OrdinalIgnoreCase) >= 0)
            return true;
        string part = p.Part ?? "";
        return part.IndexOf(needle, StringComparison.OrdinalIgnoreCase) >= 0;
    }

    static bool IsMarkLike(BoardPart p)
    {
        string rd = (p.Refdes ?? "").ToUpperInvariant();
        if (rd.StartsWith("MARK") || rd.StartsWith("FID")) return true;
        if (!string.IsNullOrEmpty(p.Fid)) return true;
        string fid;
        return p.Extra.TryGetValue("fid", out fid) && fid.Length > 0 && fid != "0";
    }

    bool PassesCoordSide(BoardPart p)
    {
        string want = _coordSide;
        if (string.IsNullOrEmpty(want) && _sideFilter)
            want = _side;
        if (string.IsNullOrEmpty(want))
            return true;
        string side = ExtraOf(p, "side");
        if (side.Length == 0)
            return true;
        return string.Equals(side.Substring(0, 1), want, StringComparison.OrdinalIgnoreCase);
    }

    void FilterCoordSide(string side)
    {
        if (string.IsNullOrEmpty(side) || string.Equals(side, "ALL", StringComparison.OrdinalIgnoreCase))
        {
            _coordSide = "";
            _sideFilter = false;
            RefreshCoordList();
            Flash(Gv.AllSides);
            return;
        }
        _coordSide = string.Equals(side, "B", StringComparison.OrdinalIgnoreCase) ? "B" : "T";
        RefreshCoordList();
        Flash(_coordSide == "B" ? Gv.BotSideOnly : Gv.TopSideOnly);
    }

    void ShowAllSides()
    {
        _coordSide = "";
        _sideFilter = false;
        RefreshCoordList();
        Flash(Gv.AllSides);
    }

    void SetMarkFromPads(int n)
    {
        if (n < 1) n = 1;
        if (n > 4) n = 4;
        double sx = 0, sy = 0;
        int c = 0;
        foreach (var gp in _board.GraphicPads)
        {
            if (!gp.Selected) continue;
            sx += gp.X;
            sy += gp.Y;
            c++;
        }
        if (c == 0) { Flash(Gv.NeedGraphic); return; }
        string name = "MARK" + n.ToString(CultureInfo.InvariantCulture);
        _board.Parts.RemoveAll(p => string.Equals(p.Refdes, name, StringComparison.OrdinalIgnoreCase));
        var mark = new BoardPart
        {
            Refdes = name,
            X = sx / c,
            Y = sy / c,
            W = 1.0,
            H = 1.0,
            Fid = "1",
            Match = "MARK",
        };
        mark.Extra["fid"] = "1";
        mark.Extra["cad"] = "MARK";
        mark.Extra["side"] = string.IsNullOrEmpty(_side) ? "T" : _side;
        _board.Parts.Add(mark);
        _board.ShowMarkers = true;
        RefreshCoordList();
        _board.Invalidate();
        Flash(name);
    }

    void FindNextComp()
    {
        if (_findHits.Count == 0)
        {
            FindComp();
            return;
        }
        _findAt = (_findAt + 1) % _findHits.Count;
        FocusFound(_findHits[_findAt]);
    }

    void FindPrevComp()
    {
        if (_findHits.Count == 0)
        {
            FindComp();
            return;
        }
        _findAt = (_findAt - 1 + _findHits.Count) % _findHits.Count;
        FocusFound(_findHits[_findAt]);
    }

    void FocusFound(int i)
    {
        if (i < 0 || i >= _board.Parts.Count) return;
        foreach (var p in _board.Parts) p.Selected = false;
        _board.Parts[i].Selected = true;
        RefreshCoordList();
        LocateSelected();
        _board.PulseFind();
        _board.Invalidate();
    }

    void JumpIndex()
    {
        string? raw = AskText(Gv.JumpIndex, "1");
        if (!int.TryParse(raw, out int i) || i < 1 || i > _board.Parts.Count) return;
        foreach (var p in _board.Parts) p.Selected = false;
        _board.Parts[i - 1].Selected = true;
        RefreshCoordList();
        LocateSelected();
        _board.Invalidate();
    }

    void OpenMachineControl()
    {
        using var dlg = new MachineControlForm();
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        foreach (var p in _board.Parts)
        {
            if (!p.Selected && _board.Parts.Exists(x => x.Selected)) continue;
            foreach (var kv in dlg.Values)
                p.Extra[kv.Key] = kv.Value;
        }
        Flash(Gv.MachineSet);
    }

    void TeachInspect()
    {
        if (_board.Parts.Count == 0)
        {
            using (var dlg = new TeachForm(_board))
                dlg.ShowDialog(this);
            Flash(Gv.AllCheckOk);
            return;
        }
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-teach.txt");
        string args = "-m gerber_ocr job --action teach-check --plc " + Q(plc) + " -o " + Q(outp);
        StartPython(args, Gv.TeachCheck, () =>
        {
            string text = File.Exists(outp) ? File.ReadAllText(outp, Encoding.UTF8) : "";
            string issues = Path.ChangeExtension(outp, ".issues");
            var dlg = new TeachForm(string.IsNullOrEmpty(text) ? TeachForm.FromBoardText(_board) : text, issues);
            dlg.Picked += idx =>
            {
                if (idx < 0 || idx >= _board.Parts.Count) return;
                foreach (var p in _board.Parts) p.Selected = false;
                _board.Parts[idx].Selected = true;
                RefreshCoordList();
                LocateSelected();
            };
            dlg.Show(this);
            Flash(text.IndexOf(Gv.AllCheckOk, StringComparison.Ordinal) >= 0 ? Gv.AllCheckOk : Gv.TeachCheck);
        });
    }

    string LayerArg()
    {
        string name = SelectedLayerName();
        return name.Length > 0 ? "--layer " + Q(name) : "";
    }

    void LayerOffset()
    {
        string? raw = AskText(Gv.LayerOffset, "0,0");
        if (raw == null) return;
        string[] bits = raw.Replace(" ", ",").Split(new[] { ",", ";" }, StringSplitOptions.RemoveEmptyEntries);
        if (bits.Length < 2) return;
        string dx = bits[0].Trim();
        string dy = bits[1].Trim();
        RunCam("layer-offset", LayerArg() + " --dx " + dx + " --dy " + dy, Gv.LayerOffset);
    }

    void LayerFlip()
    {
        string? axis = AskText(Gv.LayerFlip, "x");
        if (axis == null) return;
        RunCam("layer-flip", LayerArg() + " --axis " + axis.Trim(), Gv.LayerFlip);
    }

    void LocalZoom()
    {
        double minX = 1e9, minY = 1e9, maxX = -1e9, maxY = -1e9;
        bool any = false;
        foreach (var p in _board.Parts)
        {
            if (!p.Selected) continue;
            any = true;
            _board.CadWorld(p, out double px, out double py);
            _board.CadDrawSize(p, out double pw, out double ph);
            minX = Math.Min(minX, px - pw / 2.0);
            maxX = Math.Max(maxX, px + pw / 2.0);
            minY = Math.Min(minY, py - ph / 2.0);
            maxY = Math.Max(maxY, py + ph / 2.0);
        }
        foreach (var gp in _board.GraphicPads)
        {
            if (!gp.Selected) continue;
            any = true;
            minX = Math.Min(minX, gp.X - gp.W / 2.0);
            maxX = Math.Max(maxX, gp.X + gp.W / 2.0);
            minY = Math.Min(minY, gp.Y - gp.H / 2.0);
            maxY = Math.Max(maxY, gp.Y + gp.H / 2.0);
        }
        if (!any)
        {
            foreach (var p in _board.Parts)
            {
                any = true;
                _board.CadWorld(p, out double px, out double py);
                _board.CadDrawSize(p, out double pw, out double ph);
                minX = Math.Min(minX, px - pw / 2.0);
                maxX = Math.Max(maxX, px + pw / 2.0);
                minY = Math.Min(minY, py - ph / 2.0);
                maxY = Math.Max(maxY, py + ph / 2.0);
            }
        }
        if (!any) { Flash(Gv.NoParts); return; }
        _board.ZoomToMm(minX, minY, maxX, maxY);
        _sub.ZoomToMm(minX, minY, maxX, maxY);
        Flash(Gv.Local);
    }

    void RotateAlignJob(string pts) => AlignDrawingJob("rotate-align", pts, Gv.DrawingRotated);

    void F9AlignJob(string pts) => AlignDrawingJob("f9", pts, Gv.DrawingAligned);

    void AlignDrawingJob(string action, string pts, string done)
    {
        string extra = "--points " + pts;
        if (!string.IsNullOrEmpty(_previewPng))
        {
            string cache = Path.ChangeExtension(_previewPng!, ".job.pkl");
            if (File.Exists(cache))
                extra += " --cache " + Q(cache) + " --png " + Q(_previewPng!);
        }
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-job.plc");
        string args = "-m gerber_ocr job --action " + action + " --plc " + Q(plc) + " -o " + Q(outp) + " " + extra;
        StartPython(args, done, () =>
        {
            if (File.Exists(outp) && !HasCadOverlay())
                LoadParts(outp);
            ReloadBoardGraphics();
            _board.ShowMarkers = true;
            RefreshCoordList();
            _board.Invalidate();
            Flash(done);
        });
    }

    void PickLayerColor()
    {
        using var dlg = new ColorDialog();
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string name = SelectedLayerName();
        string rgb = dlg.Color.R.ToString(CultureInfo.InvariantCulture) + ","
            + dlg.Color.G.ToString(CultureInfo.InvariantCulture) + ","
            + dlg.Color.B.ToString(CultureInfo.InvariantCulture);
        string extra = "--rgb " + rgb;
        if (name.Length > 0)
            extra += " --layer " + Q(name);
        RunCam("set-color", extra, Gv.PickColor);
    }

    void Extract(string action)
    {
        if (string.IsNullOrEmpty(_source) || !File.Exists(_source!))
        {
            Flash(Gv.NoGerber);
            return;
        }
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-ops.plc");
        string args = "-m gerber_ocr ops --action " + action + " --gerber " + Q(_source!) + " -o " + Q(plc);
        StartPython(args, Gv.Parse, () =>
        {
            LoadParts(plc);
            _board.ShowMarkers = true;
            Flash(Gv.Extracted + " " + _board.Parts.Count);
        });
    }

    ToolStrip BuildToolbar()
    {
        var bar = new ToolStrip
        {
            GripStyle = ToolStripGripStyle.Hidden,
            BackColor = UiChrome.Bar,
            ForeColor = Color.White,
            Renderer = new DarkToolStripRenderer(),
            Padding = new Padding(4, 2, 4, 2),
        };
        bar.Items.Add(Btn("打开文件", Color.FromArgb(58, 110, 165), OpenGerber));
        bar.Items.Add(Btn("清空图层", Color.FromArgb(196, 106, 43), ClearBoard));
        bar.Items.Add(Btn("合并", Color.FromArgb(58, 138, 74), MergeGerber));
        bar.Items.Add(Btn("PDF", Color.FromArgb(138, 74, 138), ExportPdf));
        bar.Items.Add(Btn("存档", Color.FromArgb(42, 106, 154), SaveArchive));
        bar.Items.Add(Btn("读档", Color.FromArgb(42, 106, 106), LoadArchive));
        bar.Items.Add(Btn("导出", Color.FromArgb(90, 74, 106), ExportAll));
        return bar;
    }

    static ToolStripButton Btn(string text, Color bg, Action click)
    {
        var b = new ToolStripButton(text)
        {
            DisplayStyle = ToolStripItemDisplayStyle.Text,
            BackColor = bg,
            ForeColor = Color.White,
            AutoSize = true,
            Padding = new Padding(8, 2, 8, 2),
        };
        b.Click += (_, _) => click();
        return b;
    }

    Panel BuildMoveEntry()
    {
        var row = new FlowLayoutPanel
        {
            AutoSize = true,
            BackColor = UiChrome.Bar,
            Padding = new Padding(6, 2, 6, 2),
            WrapContents = true,
        };
        void addLbl(string t, Color c) => row.Controls.Add(new Label { Text = t, ForeColor = c, BackColor = UiChrome.Bar, AutoSize = true, Margin = new Padding(4, 6, 4, 0) });
        addLbl("移动量", UiChrome.Yellow);
        foreach (var s in new[] { "0.010", "0.100", "1.000" })
        {
            var btn = FlatButton(s);
            double mm = double.Parse(s, CultureInfo.InvariantCulture);
            btn.Click += (_, _) =>
            {
                _moveMm = mm;
                _moveHint.Text = "移动量 " + s + " mm";
            };
            row.Controls.Add(btn);
        }
        var rot = FlatButton("90度R");
        rot.Click += (_, _) => RotateSelected(90);
        row.Controls.Add(rot);
        _moveHint.Text = "移动量 0.010 mm";
        _moveHint.ForeColor = UiChrome.Green;
        _moveHint.BackColor = UiChrome.Bar;
        _moveHint.AutoSize = true;
        _moveHint.Margin = new Padding(4, 6, 4, 0);
        row.Controls.Add(_moveHint);
        var follow = FlatButton("跟随鼠标旋转");
        follow.Click += (_, _) => { _board.FollowRot = true; Flash(Gv.FollowRot); };
        row.Controls.Add(follow);
        addLbl("进板方式", UiChrome.Yellow);
        foreach (var s in new[] { "0°", "90°", "180°", "270°" })
        {
            var btn = FlatButton(s);
            double deg = double.Parse(s.TrimEnd('°'), CultureInfo.InvariantCulture);
            btn.Click += (_, _) => ApplyEntry(deg);
            row.Controls.Add(btn);
        }
        _entryHint = new Label { Text = "进板 0°", ForeColor = UiChrome.Green, BackColor = UiChrome.Bar, AutoSize = true, Margin = new Padding(4, 6, 4, 0) };
        row.Controls.Add(_entryHint);
        return row;
    }

    static Button FlatButton(string text)
    {
        var btn = new Button
        {
            Text = text,
            AutoSize = true,
            FlatStyle = FlatStyle.Flat,
            BackColor = UiChrome.FlatBtn,
            ForeColor = Color.White,
            Margin = new Padding(2, 2, 2, 2),
        };
        btn.FlatAppearance.BorderColor = UiChrome.Border;
        btn.FlatAppearance.MouseOverBackColor = UiChrome.Select;
        btn.UseVisualStyleBackColor = false;
        return btn;
    }

    void RotateSelected(double deg)
    {
        foreach (var p in _board.Parts)
        {
            if (!p.Selected) continue;
            p.Rot = (p.Rot + deg) % 360.0;
        }
        _board.Invalidate();
    }

    void RotateSameCode(double deg)
    {
        BoardPart? seed = null;
        foreach (var p in _board.Parts)
        {
            if (p.Selected) { seed = p; break; }
        }
        if (seed == null) return;
        string code = seed.Mat ?? "";
        if (code.Length == 0)
        {
            RotateSelected(deg);
            return;
        }
        foreach (var p in _board.Parts)
        {
            if (!string.Equals(p.Mat, code, StringComparison.OrdinalIgnoreCase)) continue;
            p.Rot = (p.Rot + deg) % 360.0;
            p.Selected = true;
        }
        RefreshCoordList();
        _board.Invalidate();
        Flash(Gv.RotSameCode90);
    }

    void OnCross(BoardPanel panel, Point p)
    {
        panel.MmAtClient(p, out double x, out double y);
        panel.HudText = string.Format(CultureInfo.InvariantCulture, "({0:0.00}, {1:0.00})", x, y);
        string rel = panel.AbsStatus
            ? string.Format(CultureInfo.InvariantCulture, "绝对坐标: ({0:0.000}, {1:0.000})", x, y)
            : string.Format(
            CultureInfo.InvariantCulture,
            "相对坐标: ({0:0.000}, {1:0.000}) [基准（{2:0.000},{3:0.000}）]",
            x, y, panel.Origin[0], panel.Origin[1]);
        if (_rel.Text != rel)
            _rel.Text = rel;
        string scale = string.Format(CultureInfo.InvariantCulture, "缩放 {0:0.00} px/mm", panel.PxPerMm);
        if (_scale.Text != scale)
            _scale.Text = scale;
        var hit = SelectedOrNearest(x, y);
        if (hit != null)
        {
            string baseA = ExtraGet(hit, "pick_angle", "base_angle");
            if (baseA.Length == 0) baseA = "0";
            string placeA = ExtraGet(hit, "place_angle");
            if (placeA.Length == 0)
                placeA = hit.Rot.ToString("0.###", CultureInfo.InvariantCulture);
            string meta = string.Format(
                CultureInfo.InvariantCulture,
                "元件定位1/{0}:库号码[{1}]物料编码[{2}]规格型号[{3}]角度[{4:0}] [焊盘{5}]基准角[{6}]放置角[{7}]",
                _board.Parts.Count, hit.Lib, hit.Mat, hit.Part, hit.Rot, hit.Pads, baseA, placeA);
            if (_meta.Text != meta)
                _meta.Text = meta;
        }
        _crossX = x;
        _crossY = y;
    }

    static string ExtraGet(BoardPart p, params string[] keys)
    {
        foreach (var k in keys)
        {
            string v;
            if (p.Extra != null && p.Extra.TryGetValue(k, out v) && !string.IsNullOrEmpty(v))
                return v;
        }
        return "";
    }

    BoardPart? SelectedOrNearest(double x, double y)
    {
        foreach (var p in _board.Parts)
        {
            if (p.Selected) return p;
        }
        BoardPart? best = null;
        double bestD = 1.2;
        foreach (var p in _board.Parts)
        {
            double d = Math.Abs(p.X - x) + Math.Abs(p.Y - y);
            if (d < bestD)
            {
                best = p;
                bestD = d;
            }
        }
        return best;
    }

    void pcbImagePanel_DragEnter(object? sender, DragEventArgs e)
    {
        if (e.Data?.GetDataPresent(DataFormats.FileDrop) == true)
            e.Effect = DragDropEffects.Copy;
    }

    void pcbImagePanel_DragDrop(object? sender, DragEventArgs e)
    {
        if (e.Data?.GetData(DataFormats.FileDrop) is not string[] files || files.Length == 0)
            return;
        StartPreview(files, ocr: true, after: AfterGerberImport);
    }

    OpenFileDialog ExplorerOpen(string title, string filter, bool multi = false)
    {
        string start = Args.CleanPath(_args.Samples) ?? Directory.GetCurrentDirectory();
        return ExplorerDlg.Open(title, filter, multi, start);
    }

    void OpenGerber()
    {
        using var dlg = ExplorerOpen(
            Gv.FileImport,
            Gv.Rs274 + "|*.gbx;*.gbr;*.ger;*.gtl;*.gbl;*.gto;*.gbo;*.gtp;*.gbp;*.gts;*.gbs;*.gko;*.pho;*.art;*.gm1;*.gd1;*.gml;*.dxf;*.dwg;*.drl;*.xln;*.exc;*.gbrjob;*.plt;*.hpgl;*.hpg;*.*|*.*|*.*",
            true);
        if (dlg.ShowDialog(this) != DialogResult.OK)
            return;
        if (dlg.FileNames == null || dlg.FileNames.Length == 0)
            return;
        StartPreview(dlg.FileNames, ocr: true, after: AfterGerberImport);
    }

    void MergeGerber()
    {
        using var dlg = ExplorerOpen(
            Gv.Merge,
            Gv.Rs274 + "|*.gbx;*.gbr;*.gtl;*.gbl;*.gts;*.gbs;*.gto;*.gtp;*.dxf;*.dwg;*.plt;*.hpgl;*.hpg;*.*|*.*|*.*",
            true);
        if (dlg.ShowDialog(this) != DialogResult.OK)
            return;
        var files = new List<string>();
        if (!string.IsNullOrEmpty(_source))
            files.Add(_source!);
        foreach (var name in dlg.FileNames)
        {
            if (name.EndsWith(".dwg", StringComparison.OrdinalIgnoreCase))
            {
                string? dxf = PrepDwg(name);
                if (string.IsNullOrEmpty(dxf)) continue;
                files.Add(dxf!);
            }
            else
                files.Add(name);
        }
        if (files.Count == 0) { Flash(Gv.DwgNeedDxf); return; }
        StartPreview(files.ToArray(), ocr: true, after: AfterGerberImport);
    }

    string? PrepDwg(string dwg)
    {
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-dwg.json");
        var rc = RunPython("-m gerber_ocr job --action dwg-prep --input " + Q(dwg) + " -o " + Q(outp), _ => { });
        if (rc.Code == 0 && File.Exists(outp))
        {
            string text = File.ReadAllText(outp, Encoding.UTF8);
            string? ok = JsonField(text, "ok");
            string? dxf = JsonField(text, "dxf");
            if ((ok == "true" || ok == "True") && !string.IsNullOrEmpty(dxf) && File.Exists(dxf))
                return dxf;
        }
        Flash(Gv.DwgNeedDxf);
        using var pick = ExplorerOpen(Gv.PickSavedDxf, "DXF|*.dxf|*.*|*.*");
        if (pick.ShowDialog(this) != DialogResult.OK) return null;
        return pick.FileName;
    }

    static string? JsonField(string json, string key)
    {
        string needle = "\"" + key + "\"";
        int i = json.IndexOf(needle, StringComparison.Ordinal);
        if (i < 0) return null;
        int colon = json.IndexOf(':', i + needle.Length);
        if (colon < 0) return null;
        int p = colon + 1;
        while (p < json.Length && char.IsWhiteSpace(json[p])) p++;
        if (p >= json.Length) return null;
        if (json[p] == '"')
        {
            int q2 = json.IndexOf('"', p + 1);
            if (q2 < 0) return null;
            return json.Substring(p + 1, q2 - p - 1).Replace("\\\\", "\\");
        }
        int end = p;
        while (end < json.Length && json[end] != ',' && json[end] != '}' && json[end] != '\n')
            end++;
        return json.Substring(p, end - p).Trim();
    }

    void ClearBoard()
    {
        _board.SetBoard(null);
        _layers.Items.Clear();
        _layerViewKind.Clear();
        _coords.Items.Clear();
        _source = null;
        _layerName.Text = "";
        ResetCadOverlay();
    }

    void Autoload()
    {
        if (!string.IsNullOrWhiteSpace(_args.Image) && File.Exists(_args.Image))
        {
            _previewPng = _args.Image;
            LoadBitmap(_args.Image!);
            ApplySidecar(Path.ChangeExtension(_args.Image!, ".meta"), _args.Image!);
            _source = GuessSampleGerber();
            ScheduleAaTile();
            return;
        }
        string? sample = GuessSampleGerber();
        if (!string.IsNullOrEmpty(sample))
        {
            StartPreview(new[] { sample! }, ocr: true, after: AfterGerberImport);
        }
    }

    string? GuessSampleGerber()
    {
        var names = new List<string>();
        string prefer = _layerName.Text.Trim();
        if (!string.IsNullOrEmpty(prefer))
        {
            names.Add(prefer);
            if (!prefer.EndsWith(".gbx", StringComparison.OrdinalIgnoreCase)
                && !prefer.EndsWith(".gbr", StringComparison.OrdinalIgnoreCase))
                names.Add(prefer + ".gbx");
        }
        foreach (var n in new[] { "DS2L02196A", "111", "\u706f\u677f.gbx" })
        {
            if (!names.Contains(n))
                names.Add(n);
        }
        foreach (var root in new[]
        {
            Args.CleanPath(_args.Samples),
            Args.CleanPath(_args.Root),
            Directory.GetCurrentDirectory(),
        })
        {
            if (string.IsNullOrWhiteSpace(root))
                continue;
            foreach (var name in names)
            {
                string p;
                try
                {
                    p = Path.Combine(root, name);
                }
                catch (ArgumentException)
                {
                    continue;
                }
                if (File.Exists(p) || Directory.Exists(p))
                    return p;
            }
        }
        return null;
    }

    void GrabCoords()
    {
        if (_board.Parts.Count == 0 && !string.IsNullOrEmpty(_source))
        {
            StartPreview(new[] { _source! }, ocr: false, after: () =>
            {
                _board.ShowMarkers = true;
                _board.SelectAll();
                RefreshCoordList();
                _meta.Text = "已抓取元件 " + _board.Parts.Count;
            }, extract: true);
            return;
        }
        _board.ShowMarkers = true;
        _board.SelectAll();
        RefreshCoordList();
        _meta.Text = "已抓取元件 " + _board.Parts.Count;
        _board.Invalidate();
    }

    bool HasCadOverlay()
    {
        foreach (var p in _board.Parts)
        {
            string cad = ExtraOf(p, "cad");
            if (cad.Length > 0) return true;
            string match = p.Match ?? "";
            if (match == "CRB" || match == "YGX" || match == "OPT" || match == "PNP") return true;
        }
        return false;
    }

    void Recognize()
    {
        if (string.IsNullOrEmpty(_source))
        {
            OpenGerber();
            return;
        }
        void finish()
        {
            _board.ShowMarkers = true;
            _board.ShowLabels = true;
            RefreshCoordList();
            _meta.Text = "识别完成 " + _board.Parts.Count;
        }
        void runPadRecog()
        {
            if (HasCadOverlay())
            {
                finish();
                return;
            }
            string all = AllGraphicBoxes();
            if (string.IsNullOrEmpty(all) && string.IsNullOrEmpty(PreviewCacheArg()))
            {
                finish();
                return;
            }
            string extra = string.IsNullOrEmpty(all) ? "" : "--boxes " + Q(all);
            int nSel = 0;
            foreach (var gp in _board.GraphicPads)
            {
                if (!gp.Selected) continue;
                nSel++;
                if (nSel == 1)
                    extra += " --lib-value " + gp.W.ToString("0.####", CultureInfo.InvariantCulture)
                        + "," + gp.H.ToString("0.####", CultureInfo.InvariantCulture);
            }
            if (nSel > 0) extra += " --count " + nSel.ToString(CultureInfo.InvariantCulture);
            string seedBoxes = SelectedGraphicBoxes();
            if (nSel > 0 && seedBoxes.Length > 0)
                extra += " --seed-boxes " + Q(seedBoxes);
            if (!_includeSamples) extra += " --visible 0";
            string layer = SelectedLayerName();
            if (layer.Length > 0) extra += " --layer " + Q(layer);
            ExtractPadsJob("extract-pad-recog", extra, Gv.Recognize, replace: true);
        }
        if (_board.GraphicPads.Count == 0)
            StartPreview(new[] { _source! }, ocr: false, after: runPadRecog);
        else
            runPadRecog();
    }

    void SilkOcr()
    {
        if (string.IsNullOrEmpty(_source))
        {
            OpenGerber();
            return;
        }
        void afterOcr()
        {
            _board.ShowMarkers = true;
            _board.ShowLabels = true;
            RefreshCoordList();
            int named = 0;
            foreach (var p in _board.Parts)
            {
                if (!string.IsNullOrEmpty(p.Refdes)) named++;
            }
            _meta.Text = "识别完成 " + named + "/" + _board.Parts.Count;
        }
        if (_board.Parts.Count == 0)
        {
            StartPreview(new[] { _source! }, ocr: true, after: afterOcr, extract: true);
            return;
        }
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-extract.plc");
        var sb = new StringBuilder("-m gerber_ocr job --action silk-ocr --plc ");
        sb.Append(Q(plc)).Append(" -o ").Append(Q(outp)).Append(PreviewCacheArg());
        if (!string.IsNullOrEmpty(_source) && (File.Exists(_source) || Directory.Exists(_source)))
            sb.Append(" --gerber ").Append(Q(_source!));
        StartPython(sb.ToString(), "识别丝印", () =>
        {
            if (File.Exists(outp))
                LoadParts(outp);
            afterOcr();
        });
    }

    void ExportAll() => RunExport(pdfOnly: false);

    void ExportPdf() => RunExport(pdfOnly: true);

    void RunExport(bool pdfOnly)
    {
        if (_board.Parts.Count == 0)
        {
            _meta.Text = "请先抓取坐标或识别";
            return;
        }
        using var sideDlg = new ExportSideForm();
        if (sideDlg.ShowDialog(this) != DialogResult.OK || string.IsNullOrEmpty(sideDlg.Side))
            return;
        string? folder = PickExportFolder();
        if (string.IsNullOrEmpty(folder))
            return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string stem = ExportStem() + "_" + sideDlg.Side;
        var sb = new StringBuilder();
        sb.Append("-m gerber_ocr export --plc=").Append(Q(plc));
        sb.Append(" --out=").Append(Q(folder!));
        sb.Append(" --stem=").Append(Q(stem));
        sb.Append(" --side=").Append(sideDlg.Side);
        if (!string.IsNullOrEmpty(_previewPng))
        {
            string cache = Path.ChangeExtension(_previewPng!, ".job.pkl");
            if (File.Exists(cache))
                sb.Append(" --cache=").Append(Q(cache));
        }
        if (!string.IsNullOrEmpty(_source) && (File.Exists(_source) || Directory.Exists(_source)))
            sb.Append(" --gerber=").Append(Q(_source!));
        if (pdfOnly)
            sb.Append(" --pdf-only");
        StartPython(
            sb.ToString(),
            busyText: "导出中",
            after: () => { _meta.Text = pdfOnly ? "已写出位号图 PDF" : "已导出 SMT 四表 / CSV / 位号图 PDF"; });
    }

    string ExportStem()
    {
        if (string.IsNullOrEmpty(_source))
            return "export";
        try
        {
            string p = _source!;
            if (Directory.Exists(p))
                return Path.GetFileName(p.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar));
            return Path.GetFileNameWithoutExtension(p);
        }
        catch (ArgumentException)
        {
            return "export";
        }
    }

    string? PickExportFolder()
    {
        try
        {
            using var dlg = new FolderBrowserDialog { Description = "导出到文件夹" };
            DialogResult rc = dlg.ShowDialog(this);
            if (rc == DialogResult.Cancel)
                return null;
            if (rc == DialogResult.OK && !string.IsNullOrEmpty(dlg.SelectedPath) && Directory.Exists(dlg.SelectedPath))
                return dlg.SelectedPath;
        }
        catch (Exception)
        {
        }
        using var save = new SaveFileDialog
        {
            Title = "选择导出目录（保存到该文件夹）",
            Filter = "CSV|*.csv|所有文件|*.*",
            FileName = "export.csv",
            OverwritePrompt = false,
        };
        if (save.ShowDialog(this) != DialogResult.OK)
            return null;
        string? dir = Path.GetDirectoryName(save.FileName);
        if (string.IsNullOrEmpty(dir) || !Directory.Exists(dir))
            return null;
        return dir;
    }

    void WritePartsPlc(string path)
    {
        var sb = new StringBuilder();
        sb.Append("refdes\tx\ty\trot\tw\th\tpads\tscore\tmatch\tocr\tpart\tlib\tmat\tpads_xy\textra\n");
        foreach (var p in _board.Parts)
        {
            _board.CadWorld(p, out double wx, out double wy);
            _board.CadDrawSize(p, out double ww, out double hh);
            sb.Append(SafePlc(p.Refdes)).Append('\t');
            sb.Append(wx.ToString("0.0000", CultureInfo.InvariantCulture)).Append('\t');
            sb.Append(wy.ToString("0.0000", CultureInfo.InvariantCulture)).Append('\t');
            sb.Append(p.Rot.ToString("0.00", CultureInfo.InvariantCulture)).Append('\t');
            sb.Append(ww.ToString("0.0000", CultureInfo.InvariantCulture)).Append('\t');
            sb.Append(hh.ToString("0.0000", CultureInfo.InvariantCulture)).Append('\t');
            sb.Append(p.Pads.ToString(CultureInfo.InvariantCulture)).Append('\t');
            sb.Append(p.Score.ToString("0.000", CultureInfo.InvariantCulture)).Append('\t');
            sb.Append(SafePlc(p.Match)).Append('\t');
            sb.Append(SafePlc(p.Ocr)).Append('\t');
            sb.Append(SafePlc(p.Part)).Append('\t');
            sb.Append(SafePlc(p.Lib)).Append('\t');
            sb.Append(SafePlc(p.Mat)).Append('\t');
            sb.Append(SafePlc(p.PadsXy)).Append('\t');
            sb.Append(SafePlc(ExtraLine(p))).Append('\n');
        }
        File.WriteAllText(path, sb.ToString(), new UTF8Encoding(false));
    }

    static string SafePlc(string s)
    {
        return (s ?? "").Replace('\t', ' ').Replace('\n', ' ').Replace('\r', ' ');
    }

    static string ExtraLine(BoardPart p)
    {
        var sb = new StringBuilder();
        void add(string k, string v)
        {
            if (string.IsNullOrEmpty(v)) return;
            if (sb.Length > 0) sb.Append('|');
            sb.Append(k).Append('=').Append(v.Replace("|", "/"));
        }
        add("station", p.Station);
        add("fid", p.Fid);
        add("bad", p.Bad);
        foreach (var kv in p.Extra)
        {
            if (string.Equals(kv.Key, "sel", StringComparison.OrdinalIgnoreCase)) continue;
            add(kv.Key, kv.Value);
        }
        if (p.Selected) add("sel", "1");
        return sb.ToString();
    }

    void SaveArchive()
    {
        using var dlg = new SaveFileDialog { Filter = "存档|*.gjob;*.json|所有文件|*.*", FileName = "board.gjob" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string gerber = _files.Length > 0 ? string.Join("|", _files) : (_source ?? "");
        string args = "-m gerber_ocr job --action archive-save --plc " + Q(plc)
            + " --gerber " + Q(gerber) + " -o " + Q(dlg.FileName);
        StartPython(args, Gv.Archive, () => Flash(Gv.Archive));
    }

    void LoadArchive()
    {
        using var dlg = ExplorerOpen(Gv.LoadArchive, "存档|*.gjob;*.json;*.kcjson|所有文件|*.*");
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string head = "";
        try { head = File.ReadAllText(dlg.FileName, Encoding.UTF8); } catch (Exception) { }
        if (head.StartsWith("source=", StringComparison.Ordinal))
        {
            foreach (var line in head.Split('\n'))
            {
                if (line.StartsWith("source=", StringComparison.Ordinal))
                {
                    string path = line.Substring(7).Trim();
                    if (File.Exists(path) || Directory.Exists(path))
                        StartPreview(new[] { path }, ocr: false);
                    return;
                }
            }
        }
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-job.plc");
        string args = "-m gerber_ocr job --action archive-load --input " + Q(dlg.FileName)
            + " --gerber " + Q(_source ?? ".") + " -o " + Q(outp);
        StartPython(args, Gv.LoadArchive, () =>
        {
            var files = new List<string>();
            string filesSidecar = Path.ChangeExtension(outp, ".files");
            if (File.Exists(filesSidecar))
            {
                foreach (var line in File.ReadAllLines(filesSidecar, Encoding.UTF8))
                {
                    string path = line.Trim();
                    if (path.Length == 0) continue;
                    if (File.Exists(path) || Directory.Exists(path))
                        files.Add(path);
                }
            }
            if (files.Count > 0)
            {
                StartPreview(files.ToArray(), ocr: false, after: () =>
                {
                    LoadParts(outp);
                    _board.ShowMarkers = true;
                    Flash(Gv.LoadArchive);
                });
                return;
            }
            LoadParts(outp);
            _board.ShowMarkers = true;
            Flash(Gv.LoadArchive);
        });
    }

    void AfterGerberImport()
    {
        _board.GraphicMode = true;
        SyncGraphicLayer();
        ApplyCoordLayerVisible(_board.Parts.Count > 0 || _board.PcbW > 0.01);
        RefreshCoordList();
        int named = 0;
        foreach (var p in _board.Parts)
        {
            if (!string.IsNullOrEmpty(p.Refdes)) named++;
        }
        if (_board.Parts.Count > 0)
            _meta.Text = "识别完成 " + named + "/" + _board.Parts.Count;
        else if (_board.GraphicPads.Count > 0)
            _meta.Text = Gv.GraphicMarquee;
        else
            _meta.Text = Gv.OverlayImported;
    }

    void StartPreview(string[] files, bool ocr, Action? after = null, int dpi = 0, bool extract = false)
    {
        if (files.Length == 0)
            return;
        _source = files[0];
        _files = files;
        _previewLive = false;
        string png = Path.Combine(Path.GetTempPath(), "gerber-ocr-preview.png");
        var sb = new StringBuilder("-m gerber_ocr preview -o ");
        sb.Append(Q(png));
        if (extract)
            sb.Append(" --extract");
        if (ocr)
            sb.Append(" --ocr");
        if (dpi > 0)
            sb.Append(" --dpi=").Append(dpi.ToString(CultureInfo.InvariantCulture));
        if (_sideFilter && !string.IsNullOrEmpty(_side))
            sb.Append(" --side=").Append(_side);
        foreach (var f in files)
            sb.Append(' ').Append(Q(f));
        string busy = ocr ? "识别中" : (extract ? "抓取坐标中" : "数据准备中");
        StartPython(sb.ToString(), busyText: busy, after: () =>
        {
            if (File.Exists(png))
            {
                _previewPng = png;
                LoadBitmap(png, keepMarks: _previewLive);
            }
            ApplySidecar(Path.ChangeExtension(png, ".meta"), files[0]);
            if (!_board.HasGerberPrims)
            {
                try { EnsureTileServer(); } catch { }
            }
            ScheduleAaTile();
            after?.Invoke();
        }, live: msg => ApplyPreviewStage(png, files[0], msg));
    }

    void ApplyPreviewStage(string png, string fallback, string msg)
    {
        if (string.IsNullOrEmpty(msg) || !msg.StartsWith("stage=", StringComparison.Ordinal))
            return;
        string rest = msg.Substring("stage=".Length);
        string kind = rest;
        int colon = rest.IndexOf(':');
        if (colon > 0)
            kind = rest.Substring(0, colon);
        try
        {
            if (File.Exists(png) && (kind == "layer" || kind == "layers" || kind == "done"))
            {
                _previewPng = png;
                LoadBitmap(png, keepMarks: _previewLive);
                _previewLive = true;
            }
            bool parts = kind == "parts" || kind == "ocr" || kind == "done";
            ApplySidecar(Path.ChangeExtension(png, ".meta"), fallback, reloadParts: parts);
            _board.GraphicMode = true;
            SyncGraphicLayer();
            if (kind == "layer" || kind == "layers")
            {
                _board.ShowMarkers = false;
                _board.ShowLabels = false;
            }
            else if (parts)
            {
                ApplyCoordLayerVisible(_board.Parts.Count > 0 || _board.PcbW > 0.01);
                RefreshCoordList();
            }
            if (kind == "layer" || kind == "layers")
                _meta.Text = Gv.FileLoading + " " + (colon > 0 ? rest.Substring(colon + 1) : kind);
        }
        catch (Exception ex)
        {
            _meta.Text = Gv.FileLoading + " " + ex.Message;
        }
    }

    void StartPython(string arguments, string busyText, Action? after, Action<string>? live = null)
    {
        if (_busy)
            return;
        _busy = true;
        _meta.Text = busyText;
        var worker = new BackgroundWorker { WorkerReportsProgress = true };
        worker.DoWork += (_, e) =>
        {
            e.Result = RunPython(arguments, msg => worker.ReportProgress(0, msg));
        };
        worker.ProgressChanged += (_, e) =>
        {
            if (e.UserState is not string s || s.Length == 0)
                return;
            if (s.StartsWith("stage=", StringComparison.Ordinal))
            {
                live?.Invoke(s);
                return;
            }
            if (s.StartsWith("progress=", StringComparison.Ordinal))
                _meta.Text = busyText + " " + s.Substring("progress=".Length);
            else
                _meta.Text = busyText + " " + s;
        };
        worker.RunWorkerCompleted += (_, e) =>
        {
            _busy = false;
            if (e.Error != null)
            {
                _meta.Text = "失败: " + e.Error.Message;
                return;
            }
            var rc = e.Result as PyResult;
            if (rc != null && rc.Code != 0)
            {
                _meta.Text = "失败: " + (string.IsNullOrEmpty(rc.Error) ? ("exit " + rc.Code) : rc.Error);
                return;
            }
            try
            {
                after?.Invoke();
            }
            catch (Exception ex)
            {
                _meta.Text = "失败: " + ex.Message;
            }
            if (_aaPending)
                ScheduleAaTile();
        };
        worker.RunWorkerAsync();
    }

    sealed class PyResult
    {
        public int Code;
        public string Error = "";
        public string Output = "";
    }

    PyResult RunPython(string arguments, Action<string> progress)
    {
        string python = _args.Python ?? "python";
        var psi = new ProcessStartInfo
        {
            FileName = python,
            Arguments = arguments,
            UseShellExecute = false,
            RedirectStandardError = true,
            RedirectStandardOutput = true,
            CreateNoWindow = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8,
        };
        string root = AppRoot();
        psi.WorkingDirectory = root;
        psi.EnvironmentVariables["PYTHONUTF8"] = "1";
        psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
        psi.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
        string pyPath = psi.EnvironmentVariables["PYTHONPATH"] ?? "";
        if (pyPath.Length == 0)
            psi.EnvironmentVariables["PYTHONPATH"] = root;
        else if (pyPath.IndexOf(root, StringComparison.OrdinalIgnoreCase) < 0)
            psi.EnvironmentVariables["PYTHONPATH"] = root + Path.PathSeparator + pyPath;
        var err = new StringBuilder();
        var output = new StringBuilder();
        using var proc = new Process { StartInfo = psi, EnableRaisingEvents = true };
        proc.OutputDataReceived += (_, ev) =>
        {
            if (string.IsNullOrEmpty(ev.Data))
                return;
            output.AppendLine(ev.Data);
            if (ev.Data.StartsWith("progress=", StringComparison.Ordinal)
                || ev.Data.StartsWith("stage=", StringComparison.Ordinal))
                progress(ev.Data);
        };
        proc.ErrorDataReceived += (_, ev) =>
        {
            if (!string.IsNullOrEmpty(ev.Data))
                err.AppendLine(ev.Data);
        };
        proc.Start();
        proc.BeginOutputReadLine();
        proc.BeginErrorReadLine();
        if (!proc.WaitForExit(600_000))
        {
            try { proc.Kill(); } catch { }
        }
        try { proc.WaitForExit(); } catch { }
        return new PyResult
        {
            Code = proc.HasExited ? proc.ExitCode : 1,
            Error = err.ToString().Trim(),
            Output = output.ToString(),
        };
    }

    ProcessStartInfo PythonStart(string arguments, bool stdin)
    {
        string python = _args.Python ?? "python";
        var psi = new ProcessStartInfo
        {
            FileName = python,
            Arguments = arguments,
            UseShellExecute = false,
            RedirectStandardError = true,
            RedirectStandardOutput = true,
            RedirectStandardInput = stdin,
            CreateNoWindow = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8,
        };
        string root = AppRoot();
        psi.WorkingDirectory = root;
        psi.EnvironmentVariables["PYTHONUTF8"] = "1";
        psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
        psi.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
        string pyPath = psi.EnvironmentVariables["PYTHONPATH"] ?? "";
        if (pyPath.Length == 0)
            psi.EnvironmentVariables["PYTHONPATH"] = root;
        else if (pyPath.IndexOf(root, StringComparison.OrdinalIgnoreCase) < 0)
            psi.EnvironmentVariables["PYTHONPATH"] = root + Path.PathSeparator + pyPath;
        return psi;
    }

    void StopTileServer()
    {
        var p = _tileServer;
        _tileServer = null;
        if (p == null)
            return;
        try
        {
            if (!p.HasExited)
            {
                try
                {
                    p.StandardInput.WriteLine("quit");
                    p.StandardInput.Flush();
                }
                catch { }
                if (!p.WaitForExit(800))
                {
                    try { p.Kill(); } catch { }
                    try { p.WaitForExit(); } catch { }
                }
            }
        }
        catch { }
        try { p.Dispose(); } catch { }
    }

    bool EnsureTileServer()
    {
        if (_tileServer != null && !_tileServer.HasExited)
            return true;
        StopTileServer();
        var p = new Process { StartInfo = PythonStart("-u -m gerber_ocr tile --serve", stdin: true) };
        p.ErrorDataReceived += (_, ev) => { };
        p.Start();
        p.BeginErrorReadLine();
        _tileServer = p;
        return true;
    }

    PyResult RunTile(string tileArgs)
    {
        try
        {
            if (EnsureTileServer() && _tileServer != null)
            {
                var output = new StringBuilder();
                _tileServer.StandardInput.WriteLine(tileArgs);
                _tileServer.StandardInput.Flush();
                while (true)
                {
                    var read = _tileServer.StandardOutput.ReadLineAsync();
                    if (!read.Wait(120000))
                        break;
                    string? line = read.Result;
                    if (line == null)
                        break;
                    output.AppendLine(line);
                    if (line.StartsWith("stage=aa-", StringComparison.Ordinal))
                        return new PyResult { Code = 0, Output = output.ToString() };
                }
            }
        }
        catch
        {
        }
        StopTileServer();
        return RunPython("-u -m gerber_ocr tile " + tileArgs, _ => { });
    }

    static bool AaTileIsVector(PyResult? rc, string outp)
    {
        try
        {
            string stagePath = Path.ChangeExtension(outp, ".stage");
            if (File.Exists(stagePath))
            {
                string s = File.ReadAllText(stagePath, Encoding.UTF8).Trim();
                if (s == "stage=aa-vector")
                    return true;
                if (s.StartsWith("stage=aa-", StringComparison.Ordinal))
                    return false;
            }
        }
        catch
        {
        }
        if (rc == null || string.IsNullOrEmpty(rc.Output))
            return false;
        foreach (var line in rc.Output.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries))
        {
            if (line == "stage=aa-vector")
                return true;
        }
        return false;
    }

    static string Q(string s)
    {
        if (string.IsNullOrEmpty(s))
            return "\"\"";
        if (s.IndexOfAny(new[] { ' ', '\t', '"' }) < 0)
            return s;
        return "\"" + s.Replace("\"", "\\\"") + "\"";
    }

    string AppRoot()
    {
        string? root = Args.CleanPath(_args.Root);
        if (!string.IsNullOrWhiteSpace(root) && Directory.Exists(root))
            return root!;
        string dir = AppDomain.CurrentDomain.BaseDirectory;
        if (Directory.Exists(Path.Combine(dir, "gerber_ocr")))
            return dir;
        string? samples = Args.CleanPath(_args.Samples);
        try
        {
            if (!string.IsNullOrEmpty(samples) && Directory.Exists(Path.Combine(samples, "gerber_ocr")))
                return samples!;
        }
        catch (ArgumentException)
        {
        }
        return Directory.GetCurrentDirectory();
    }

    void ApplySidecar(string metaPath, string fallbackName, bool reloadParts = true)
    {
        string layerName = Path.GetFileName(fallbackName);
        if (File.Exists(metaPath))
        {
            foreach (var raw in File.ReadAllLines(metaPath, Encoding.UTF8))
            {
                int eq = raw.IndexOf('=');
                if (eq <= 0) continue;
                string key = raw.Substring(0, eq).Trim();
                string val = raw.Substring(eq + 1).Trim();
                if (key == "ppm")
                {
                    double ppm;
                    if (double.TryParse(val, NumberStyles.Float, CultureInfo.InvariantCulture, out ppm))
                        _board.Ppm = ppm;
                }
                else if (key == "origin")
                {
                    var parts = val.Split(',');
                    if (parts.Length >= 4)
                    {
                        var origin = new double[4];
                        for (int i = 0; i < 4; i++)
                            double.TryParse(parts[i], NumberStyles.Float, CultureInfo.InvariantCulture, out origin[i]);
                        _board.Origin = origin;
                    }
                }
                else if (key == "layer_name")
                    layerName = val;
                else if (key == "notes" && val.Length > 0)
                    _meta.Text = val;
            }
        }
        _layerName.Text = layerName;
        LoadLayers(Path.ChangeExtension(metaPath, ".layers"), layerName);
        if (reloadParts)
            LoadParts(Path.ChangeExtension(metaPath, ".plc"));
        LoadGraphics(Path.ChangeExtension(metaPath, ".pads"));
        LoadFaceBitmaps();
        _board.LoadGerberGeom(Path.ChangeExtension(metaPath, ".geom"));
        _board.Invalidate();
    }

    void LoadLayers(string path, string fallback)
    {
        string keepLayer = _layers.SelectedItems.Count > 0 ? LayerKey(_layers.SelectedItems[0]) : "";
        _layers.Items.Clear();
        _layerViewKind.Clear();
        if (File.Exists(path))
        {
            foreach (var raw in File.ReadAllLines(path, Encoding.UTF8))
            {
                if (raw.Length == 0) continue;
                var cols = raw.Split('\t');
                if (cols.Length < 2) continue;
                string key = cols[0];
                string label = cols.Length > 4 ? cols[4] : "";
                if (cols.Length > 5 && cols[5].Length > 0)
                    _layerViewKind[key] = cols[5];
                string shown = (label.Length > 0 && label != key) ? label + "  " + key : key;
                var item = new ListViewItem(new[] { shown, cols[1] });
                item.Name = key;
                bool vis = cols.Length < 4 || cols[3] != "0";
                item.Tag = vis ? "1" : "0";
                _layers.Items.Add(item);
            }
        }
        if (_layers.Items.Count == 0)
        {
            var item = new ListViewItem(new[] { fallback, "" });
            item.Tag = "1";
            _layers.Items.Add(item);
        }
        if (keepLayer.Length > 0)
        {
            foreach (ListViewItem it in _layers.Items)
            {
                if (LayerKey(it) != keepLayer) continue;
                it.Selected = true;
                break;
            }
        }
        if (_layers.SelectedItems.Count == 0)
        {
            string want = FirstPadLayerName();
            foreach (ListViewItem it in _layers.Items)
            {
                if (LayerKey(it) != want) continue;
                it.Selected = true;
                break;
            }
        }
        SyncCoordLayerRow();
        SyncGraphicLayer();
    }

    void SyncCoordLayerRow()
    {
        string n = _board.Parts.Count.ToString(CultureInfo.InvariantCulture);
        foreach (ListViewItem it in _layers.Items)
        {
            if (!IsCoordLayerName(LayerKey(it))) continue;
            it.Tag = _board.CoordLayerOn ? "1" : "0";
            if (it.SubItems.Count > 1)
                it.SubItems[1].Text = n;
            break;
        }
    }

    void SyncGraphicLayer()
    {
        string name = SelectedLayerName();
        _board.GraphicLayer = name;
        bool vis = true;
        foreach (ListViewItem it in _layers.Items)
        {
            if (LayerKey(it) != name) continue;
            vis = (it.Tag as string) != "0";
            break;
        }
        _board.GraphicLayerVisible = vis;
        foreach (var gp in _board.GraphicPads)
        {
            if (!_board.PassesGraphicLayer(gp)) gp.Selected = false;
        }
        if (_board.IsHandleCreated)
            _board.Invalidate();
    }

    void PaintLayerSubItem(object? sender, DrawListViewSubItemEventArgs e)
    {
        var lv = (ListView)sender!;
        bool sel = e.Item != null && e.Item.Selected;
        using var bg = new SolidBrush(sel ? UiChrome.Select : lv.BackColor);
        e.Graphics.FillRectangle(bg, e.Bounds);
        if (e.ColumnIndex == 0 && e.Item != null)
        {
            bool on = (e.Item.Tag as string) != "0";
            var box = new Rectangle(e.Bounds.X + 2, e.Bounds.Y + 4, 12, 12);
            using var pen = new Pen(Color.White);
            e.Graphics.DrawRectangle(pen, box);
            if (on)
            {
                using var fill = new SolidBrush(UiChrome.Yellow);
                e.Graphics.FillRectangle(fill, box.X + 2, box.Y + 2, 8, 8);
            }
            var textBounds = new Rectangle(e.Bounds.X + 18, e.Bounds.Y, Math.Max(8, e.Bounds.Width - 18), e.Bounds.Height);
            TextRenderer.DrawText(
                e.Graphics,
                e.SubItem?.Text ?? "",
                lv.Font,
                textBounds,
                Color.White,
                TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis);
            return;
        }
        TextRenderer.DrawText(
            e.Graphics,
            e.SubItem?.Text ?? "",
            lv.Font,
            e.Bounds,
            Color.White,
            TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis);
    }

    void OnLayerMouseClick(object? sender, MouseEventArgs e)
    {
        if (e.Button != MouseButtons.Left) return;
        var hit = _layers.HitTest(e.Location);
        if (hit.Item == null) return;
        if (e.X > hit.Item.Bounds.Left + 18) return;
        ToggleLayerVisible(hit.Item);
    }

    void OnLayerDoubleClick(object? sender, MouseEventArgs e)
    {
        var hit = _layers.HitTest(e.Location);
        if (hit.Item == null) return;
        if (e.X <= hit.Item.Bounds.Left + 18) return;
        _layers.SelectedIndices.Clear();
        hit.Item.Selected = true;
        LayerOffset();
    }

    void OnLayerRightClick(object? sender, MouseEventArgs e)
    {
        if (e.Button != MouseButtons.Right) return;
        var hit = _layers.HitTest(e.Location);
        if (hit.Item == null) return;
        _layers.SelectedIndices.Clear();
        hit.Item.Selected = true;
        var m = new ContextMenuStrip();
        m.Items.Add(Gv.LayerOffset, null, (_, _) => LayerOffset());
        m.Items.Add(Gv.LayerFlip, null, (_, _) => LayerFlip());
        m.Items.Add(Gv.LayerRot180, null, (_, _) => RunCam("layer-rot180", LayerArg(), Gv.LayerRot180));
        m.Items.Add(Gv.LayerVisRot90, null, (_, _) => RunCam("layer-rot90", "", Gv.LayerVisRot90));
        m.Items.Add(Gv.LayerVisFlipX, null, (_, _) => RunCam("layer-flip-vis", "--axis x", Gv.LayerVisFlipX));
        m.Items.Add(Gv.PickColor, null, (_, _) => PickLayerColor());
        m.Show(_layers, e.Location);
    }

    void ToggleLayerVisible(ListViewItem row)
    {
        bool on = (row.Tag as string) != "1";
        row.Tag = on ? "1" : "0";
        _layers.Invalidate(row.Bounds);
        string key = LayerKey(row);
        if (IsCoordLayerName(key))
        {
            ApplyCoordLayerVisible(on);
            SyncGraphicLayer();
            return;
        }
        _board.SetGerberLayerVisible(key, on);
        if (_board.HasGerberPrims)
            _board.InvalidateVectorFrame();
        string extra = "--layer " + Q(key) + " --visible " + (on ? "1" : "0");
        RunCam("set-visible", extra, on ? Gv.LayerShown : Gv.LayerHidden);
        SyncGraphicLayer();
    }

    void ToggleCoordLayer()
    {
        ApplyCoordLayerVisible(!_board.CoordLayerOn);
        Flash(Gv.CoordLayer);
    }

    void ApplyCoordLayerVisible(bool on)
    {
        _board.CoordLayerOn = on;
        _board.ShowMarkers = on;
        _board.ShowLabels = on;
        SyncCoordLayerRow();
        if (_board.IsHandleCreated)
            _board.Invalidate();
    }

    void FinishProgramImport(string outp)
    {
        LoadParts(outp);
        _board.ShowMarkers = true;
        _board.ShowLabels = true;
        ApplyProgramSidecar(outp);
        Flash(Gv.CadImported);
    }

    void ApplyProgramSidecar(string plc)
    {
        if (string.IsNullOrEmpty(plc))
            return;
        string boardPath = Path.ChangeExtension(plc, ".board");
        if (File.Exists(boardPath))
            ApplyBoardFile(boardPath);
        else
            ApplyBoardFromParts();
        string tiles = Path.ChangeExtension(plc, ".tiles");
        if (File.Exists(tiles))
        {
            _tileTable = tiles;
            ApplyTilesFile(tiles);
        }
        else
            ApplyPanelsFromParts();
        _sub.PcbW = _board.PcbW;
        _sub.PcbH = _board.PcbH;
        _sub.PcbOx = _board.PcbOx;
        _sub.PcbOy = _board.PcbOy;
        _board.Invalidate();
        _sub.Invalidate();
    }

    void ApplyBoardFile(string path)
    {
        foreach (var raw in File.ReadAllLines(path, Encoding.UTF8))
        {
            if (raw.Length == 0 || raw.StartsWith("size_x", StringComparison.OrdinalIgnoreCase))
                continue;
            var c = raw.Split('\t');
            if (c.Length < 2) continue;
            double w = 0, h = 0, ox = 0, oy = 0;
            double.TryParse(c[0], NumberStyles.Float, CultureInfo.InvariantCulture, out w);
            double.TryParse(c[1], NumberStyles.Float, CultureInfo.InvariantCulture, out h);
            if (c.Length > 3)
                double.TryParse(c[3], NumberStyles.Float, CultureInfo.InvariantCulture, out ox);
            if (c.Length > 4)
                double.TryParse(c[4], NumberStyles.Float, CultureInfo.InvariantCulture, out oy);
            if (w > 0.01 || h > 0.01)
            {
                _board.PcbW = w;
                _board.PcbH = h;
                _board.PcbOx = ox;
                _board.PcbOy = oy;
            }
            break;
        }
    }

    void ApplyBoardFromParts()
    {
        foreach (var p in _board.Parts)
        {
            string sx = ExtraOf(p, "board_x");
            string sy = ExtraOf(p, "board_y");
            double w = 0, h = 0, ox = 0, oy = 0;
            double.TryParse(sx, NumberStyles.Float, CultureInfo.InvariantCulture, out w);
            double.TryParse(sy, NumberStyles.Float, CultureInfo.InvariantCulture, out h);
            double.TryParse(ExtraOf(p, "origin_x"), NumberStyles.Float, CultureInfo.InvariantCulture, out ox);
            double.TryParse(ExtraOf(p, "origin_y"), NumberStyles.Float, CultureInfo.InvariantCulture, out oy);
            if (w > 0.01 || h > 0.01)
            {
                _board.PcbW = w;
                _board.PcbH = h;
                _board.PcbOx = ox;
                _board.PcbOy = oy;
                return;
            }
        }
    }

    void ApplyTilesFile(string path)
    {
        var ox = new System.Collections.Generic.List<double>();
        var oy = new System.Collections.Generic.List<double>();
        var rot = new System.Collections.Generic.List<double>();
        foreach (var raw in File.ReadAllLines(path, Encoding.UTF8))
        {
            if (raw.Length == 0 || raw.StartsWith("index", StringComparison.OrdinalIgnoreCase))
                continue;
            var c = raw.Split('\t');
            if (c.Length < 3) continue;
            double x = 0, y = 0, r = 0;
            double.TryParse(c[1], NumberStyles.Float, CultureInfo.InvariantCulture, out x);
            double.TryParse(c[2], NumberStyles.Float, CultureInfo.InvariantCulture, out y);
            if (c.Length > 7)
                double.TryParse(c[7], NumberStyles.Float, CultureInfo.InvariantCulture, out r);
            ox.Add(x);
            oy.Add(y);
            rot.Add(r);
        }
        _board.SetPanelGhosts(ox.ToArray(), oy.ToArray(), rot.ToArray());
    }

    void ApplyPanelsFromParts()
    {
        foreach (var p in _board.Parts)
        {
            string blob = ExtraOf(p, "panels");
            if (blob.Length == 0) continue;
            var ox = new System.Collections.Generic.List<double>();
            var oy = new System.Collections.Generic.List<double>();
            var rot = new System.Collections.Generic.List<double>();
            foreach (var chunk in blob.Split(';'))
            {
                string s = chunk.Trim();
                if (s.Length == 0) continue;
                int colon = s.IndexOf(':');
                string rest = colon >= 0 ? s.Substring(colon + 1) : s;
                var bits = rest.Split(',');
                if (bits.Length < 2) continue;
                double x = 0, y = 0, r = 0;
                double.TryParse(bits[0], NumberStyles.Float, CultureInfo.InvariantCulture, out x);
                double.TryParse(bits[1], NumberStyles.Float, CultureInfo.InvariantCulture, out y);
                if (bits.Length > 2)
                    double.TryParse(bits[2], NumberStyles.Float, CultureInfo.InvariantCulture, out r);
                ox.Add(x);
                oy.Add(y);
                rot.Add(r);
            }
            if (ox.Count > 0)
                _board.SetPanelGhosts(ox.ToArray(), oy.ToArray(), rot.ToArray());
            return;
        }
    }

    void LoadParts(string path)
    {
        ResetCadOverlay();
        _board.PcbW = 0;
        _board.PcbH = 0;
        _board.PcbOx = 0;
        _board.PcbOy = 0;
        _sub.PcbW = 0;
        _sub.PcbH = 0;
        _sub.PcbOx = 0;
        _sub.PcbOy = 0;
        _board.ClearArrayGhosts();
        _board.Parts.Clear();
        if (!File.Exists(path))
        {
            RefreshCoordList();
            SyncCoordLayerRow();
            return;
        }
        foreach (var raw in File.ReadAllLines(path, Encoding.UTF8))
        {
            if (raw.Length == 0 || raw.StartsWith("refdes", StringComparison.Ordinal))
                continue;
            var c = raw.Split('\t');
            if (c.Length < 7) continue;
            var p = new BoardPart
            {
                Refdes = c[0],
            };
            double.TryParse(c[1], NumberStyles.Float, CultureInfo.InvariantCulture, out p.X);
            double.TryParse(c[2], NumberStyles.Float, CultureInfo.InvariantCulture, out p.Y);
            double.TryParse(c[3], NumberStyles.Float, CultureInfo.InvariantCulture, out p.Rot);
            double.TryParse(c[4], NumberStyles.Float, CultureInfo.InvariantCulture, out p.W);
            double.TryParse(c[5], NumberStyles.Float, CultureInfo.InvariantCulture, out p.H);
            int.TryParse(c[6], NumberStyles.Integer, CultureInfo.InvariantCulture, out p.Pads);
            if (c.Length > 7)
                double.TryParse(c[7], NumberStyles.Float, CultureInfo.InvariantCulture, out p.Score);
            if (c.Length > 8) p.Match = c[8];
            if (c.Length > 9) p.Ocr = c[9];
            if (c.Length > 10) p.Part = c[10];
            if (c.Length > 11) p.Lib = c[11];
            if (c.Length > 12) p.Mat = c[12];
            if (c.Length > 13) p.PadsXy = c[13];
            if (c.Length > 14)
            {
                string rawEx = c[14].Trim();
                if (rawEx.StartsWith("{", StringComparison.Ordinal))
                    rawEx = rawEx.Trim('{', '}').Replace("\"", "").Replace(",", "|").Replace(":", "=");
                foreach (var part in rawEx.Split('|'))
                {
                    int eq = part.IndexOf('=');
                    if (eq <= 0) continue;
                    string k = part.Substring(0, eq);
                    string v = part.Substring(eq + 1);
                    if (k == "station") p.Station = v;
                    else if (k == "fid") p.Fid = v;
                    else if (k == "bad") p.Bad = v;
                    else if (string.Equals(k, "sel", StringComparison.OrdinalIgnoreCase))
                    {
                        p.Selected = v == "1" || string.Equals(v, "true", StringComparison.OrdinalIgnoreCase);
                        continue;
                    }
                    p.Extra[k] = v;
                }
            }
            _board.Parts.Add(p);
        }
        RefreshCoordList();
        SyncCoordLayerRow();
    }

    void LoadGraphics(string path)
    {
        var keepSel = new HashSet<string>();
        foreach (var old in _board.GraphicPads)
        {
            if (!old.Selected) continue;
            keepSel.Add(GraphicPadKey(old));
        }
        _board.GraphicPads.Clear();
        if (!File.Exists(path)) return;
        foreach (var raw in File.ReadAllLines(path, Encoding.UTF8))
        {
            if (raw.Length == 0 || raw.StartsWith("x", StringComparison.Ordinal)) continue;
            var c = raw.Split('\t');
            if (c.Length < 4) continue;
            var gp = new GraphicPad();
            double.TryParse(c[0], NumberStyles.Float, CultureInfo.InvariantCulture, out gp.X);
            double.TryParse(c[1], NumberStyles.Float, CultureInfo.InvariantCulture, out gp.Y);
            double.TryParse(c[2], NumberStyles.Float, CultureInfo.InvariantCulture, out gp.W);
            double.TryParse(c[3], NumberStyles.Float, CultureInfo.InvariantCulture, out gp.H);
            if (c.Length > 4) gp.Layer = c[4];
            if (c.Length > 5 && c[5].Length > 0)
            {
                var bits = c[5].Split(';');
                var pts = new System.Collections.Generic.List<PointD>();
                for (int i = 0; i < bits.Length; i++)
                {
                    var xy = bits[i].Split(',');
                    if (xy.Length < 2) continue;
                    double px, py;
                    if (!double.TryParse(xy[0], NumberStyles.Float, CultureInfo.InvariantCulture, out px)) continue;
                    if (!double.TryParse(xy[1], NumberStyles.Float, CultureInfo.InvariantCulture, out py)) continue;
                    pts.Add(new PointD(px, py));
                }
                if (pts.Count >= 3) gp.Pts = pts.ToArray();
            }
            if (c.Length > 6) gp.Kind = c[6];
            if (keepSel.Contains(GraphicPadKey(gp))) gp.Selected = true;
            _board.GraphicPads.Add(gp);
        }
    }

    static string GraphicPadKey(GraphicPad gp)
    {
        return gp.X.ToString("0.000", CultureInfo.InvariantCulture) + "," +
            gp.Y.ToString("0.000", CultureInfo.InvariantCulture) + "," +
            (gp.Layer ?? "");
    }

    protected override bool ProcessCmdKey(ref Message msg, Keys keyData)
    {
        if (keyData == Keys.F5)
        {
            double dx = _moveMm, dy = 0;
            double e = _board.BoardEntryDeg;
            if (Math.Abs(e - 90) < 0.5) { dx = 0; dy = _moveMm; }
            else if (Math.Abs(e - 180) < 0.5) { dx = -_moveMm; dy = 0; }
            else if (Math.Abs(e - 270) < 0.5) { dx = 0; dy = -_moveMm; }
            foreach (var part in _board.Parts)
            {
                if (!part.Selected) continue;
                part.X += dx;
                part.Y += dy;
            }
            RefreshCoordList();
            _board.Invalidate();
            Flash(Gv.F5Step);
            return true;
        }
        if (keyData == Keys.Insert)
        {
            InsertAtCross();
            return true;
        }
        if (keyData == (Keys.S | Keys.Control))
        {
            QuickSave();
            return true;
        }
        if (keyData == (Keys.F | Keys.Control))
        {
            FindComp();
            return true;
        }
        if (keyData == (Keys.F3 | Keys.Shift))
        {
            FindPrevComp();
            return true;
        }
        if (keyData == Keys.F3)
        {
            FindNextComp();
            return true;
        }
        if (keyData == Keys.F4)
        {
            LocateSelected();
            return true;
        }
        if (keyData == (Keys.Z | Keys.Control | Keys.Shift))
        {
            BeginCadOrigin();
            return true;
        }
        if (keyData == Keys.F9)
        {
            BeginF9();
            return true;
        }
        if (keyData == Keys.Delete)
        {
            bool any = false;
            foreach (var part in _board.Parts)
            {
                if (part.Selected) { any = true; break; }
            }
            if (any) DeleteSelected();
            else DeleteUnderCross();
            return true;
        }
        return base.ProcessCmdKey(ref msg, keyData);
    }

    int CoordPartIndex(ListViewItem it)
    {
        if (it.Tag is int idx)
            return idx;
        return it.Index;
    }

    void OnCoordLabelEdit(object? sender, LabelEditEventArgs e)
    {
        if (e.Label == null) return;
        string name = e.Label.Trim();
        int i = -1;
        if (e.Item >= 0 && e.Item < _coords.Items.Count)
            i = CoordPartIndex(_coords.Items[e.Item]);
        if (name.Length == 0 || i < 0 || i >= _board.Parts.Count)
        {
            e.CancelEdit = true;
            return;
        }
        _board.Parts[i].Refdes = name;
        Flash(Gv.EditedComp);
    }

    void OnCoordDoubleClick(object? sender, MouseEventArgs e)
    {
        var hit = _coords.HitTest(e.Location);
        if (hit.Item == null) return;
        int i = CoordPartIndex(hit.Item);
        if (i < 0 || i >= _board.Parts.Count) return;
        foreach (var p in _board.Parts) p.Selected = false;
        _board.Parts[i].Selected = true;
        LocateSelected();
        _board.PulseFind();
    }

    void OnCoordSel()
    {
        if (_coordSync) return;
        foreach (var p in _board.Parts) p.Selected = false;
        int first = -1;
        int nSel = 0;
        foreach (ListViewItem it in _coords.SelectedItems)
        {
            int i = CoordPartIndex(it);
            if (i < 0 || i >= _board.Parts.Count) continue;
            _board.Parts[i].Selected = true;
            if (first < 0) first = i;
            nSel++;
        }
        _board.InvalidateOverlay();
        if (nSel == 1 && first >= 0)
        {
            LocateSelected();
            _board.PulseFind();
        }
    }

    void ApplyPlcSelection(string path)
    {
        string hits = Path.ChangeExtension(path, ".hits");
        if (!File.Exists(hits)) return;
        var set = new HashSet<int>();
        foreach (var tok in File.ReadAllText(hits, Encoding.UTF8).Split(new[] { ',', ';', ' ', '\t', '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries))
        {
            int i;
            if (int.TryParse(tok, NumberStyles.Integer, CultureInfo.InvariantCulture, out i))
                set.Add(i);
        }
        if (set.Count == 0) return;
        for (int i = 0; i < _board.Parts.Count; i++)
            _board.Parts[i].Selected = set.Contains(i);
    }

    void RefreshCoordList()
    {
        _coordSync = true;
        try
        {
            _coords.Items.Clear();
            for (int i = 0; i < _board.Parts.Count; i++)
            {
                var p = _board.Parts[i];
                if (!PassesCoordSide(p))
                    continue;
                _board.CadWorld(p, out double wx, out double wy);
                var item = new ListViewItem(new[]
                {
                    p.Refdes,
                    (wx - _cadOx).ToString("0.000", CultureInfo.InvariantCulture),
                    (wy - _cadOy).ToString("0.000", CultureInfo.InvariantCulture),
                });
                item.Tag = i;
                if (p.Selected)
                    item.Selected = true;
                _coords.Items.Add(item);
            }
        }
        finally
        {
            _coordSync = false;
        }
    }

    void ScheduleAaTile()
    {
        // YuHua pcbImagePanel: pan/zoom is local DrawImage. One idle full vector.
        _aaFastTimer.Stop();
        _aaTimer.Stop();
        _aaTimer.Start();
    }

    void RequestAaTile(bool fast = false)
    {
        if (_board.HasGerberPrims)
        {
            if (!fast && _board.FrameCameraLive())
                return;
            _board.InvalidateVectorFrame();
            return;
        }
        if (_tileBusy)
        {
            _aaPending = true;
            return;
        }
        if (string.IsNullOrEmpty(_previewPng) || !File.Exists(_previewPng))
            return;
        if (!_board.VisibleWorld(out double xmin, out double ymin, out double xmax, out double ymax, out Size dest))
            return;
        if (!fast && _board.AaCameraLive(dest))
            return;
        double z = _board.Scale;
        double vcx = _board.Vcx;
        double vcy = _board.Vcy;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-aa.png");
        var sb = new StringBuilder();
        sb.AppendFormat(
            CultureInfo.InvariantCulture,
            "--image={0} -o={1} --bounds={2},{3},{4},{5} --size={6},{7} --origin={8},{9},{10},{11} --ppm={12}",
            Q(_previewPng!),
            Q(outp),
            xmin,
            ymin,
            xmax,
            ymax,
            dest.Width,
            dest.Height,
            _board.Origin[0],
            _board.Origin[1],
            _board.Origin[2],
            _board.Origin[3],
            _board.Ppm);
        string[] gerbers = _files.Length > 0 ? _files : (!string.IsNullOrEmpty(_source) ? new[] { _source! } : Array.Empty<string>());
        foreach (var gpath in gerbers)
        {
            if (!string.IsNullOrEmpty(gpath) && (File.Exists(gpath) || Directory.Exists(gpath)))
                sb.Append(" --gerber=").Append(Q(gpath));
        }
        string cache = Path.ChangeExtension(_previewPng!, ".job.pkl");
        if (File.Exists(cache))
            sb.Append(" --cache=").Append(Q(cache));
        if (fast)
            sb.Append(" --fast");
        string tileArgs = sb.ToString();
        _tileBusy = true;
        _aaPending = false;
        _meta.Text = fast ? "抗锯齿快绘" : "抗锯齿中";
        var worker = new BackgroundWorker();
        worker.DoWork += (_, e) =>
        {
            e.Result = RunTile(tileArgs);
        };
        worker.RunWorkerCompleted += (_, e) =>
        {
            void apply()
            {
                _tileBusy = false;
                var rc = e.Result as PyResult;
                bool scaleStale = Math.Abs(_board.Scale - z) > 1e-4;
                bool panStale = Math.Abs(_board.Vcx - vcx) > 1e-4
                    || Math.Abs(_board.Vcy - vcy) > 1e-4;
                bool pending = _aaPending;
                _aaPending = false;
                if (scaleStale)
                {
                    ScheduleAaTile();
                    return;
                }
                if (rc == null || rc.Code != 0 || !File.Exists(outp))
                {
                    _meta.Text = "抗锯齿失败 " + (rc == null ? "" : (rc.Code + " " + rc.Error));
                    if (pending)
                        ScheduleAaTile();
                    return;
                }
                if (!AaTileIsVector(rc, outp))
                {
                    _meta.Text = "抗锯齿跳过";
                    if (pending)
                        ScheduleAaTile();
                    return;
                }
                try
                {
                    using var fs = File.OpenRead(outp);
                    using var tmp = new Bitmap(fs);
                    if (_board.SetAaTile(tmp, z, vcx, vcy))
                        _meta.Text = (fast ? "快绘 " : "抗锯齿 ") + dest.Width + "x" + dest.Height;
                    else
                        _meta.Text = "抗锯齿跳过";
                }
                catch (Exception)
                {
                }
                if (pending || panStale)
                    ScheduleAaTile();
            }
            if (IsHandleCreated && InvokeRequired)
                BeginInvoke(new Action(apply));
            else
                apply();
        };
        worker.RunWorkerAsync();
    }

    string FacePng(string side)
    {
        if (string.IsNullOrEmpty(_previewPng)) return "";
        string dir = Path.GetDirectoryName(_previewPng!) ?? "";
        string stem = Path.GetFileNameWithoutExtension(_previewPng!);
        return Path.Combine(dir, stem + "." + side + ".png");
    }

    void LoadFaceBitmaps()
    {
        string t = FacePng("T");
        string b = FacePng("B");
        bool dual = File.Exists(t) && File.Exists(b);
        _split.Panel2Collapsed = !dual;
        _mainFace.Text = _side == "B" ? Gv.BackView : Gv.FrontView;
        _subFace.Text = _side == "B" ? Gv.FrontView : Gv.BackView;
        _sub.Ppm = _board.Ppm;
        _sub.Origin = (double[])_board.Origin.Clone();
        _sub.HideArray = _board.HideArray;
        _sub.AbsStatus = _board.AbsStatus;
        _sub.Negative = _board.Negative;
        SyncCadOverlay();
        if (!dual) return;
        string mainPath = _side == "B" ? b : t;
        string subPath = _side == "B" ? t : b;
        LoadBoardBitmap(_board, mainPath, keepMarks: true);
        LoadBoardBitmap(_sub, subPath, keepMarks: true);
        _sub.FitView();
        if (ClientSize.Height > 280)
            _split.SplitterDistance = Math.Max(160, ClientSize.Height - 220);
    }

    void LoadBitmap(string path, bool keepMarks = false) => LoadBoardBitmap(_board, path, keepMarks);

    static void LoadBoardBitmap(BoardPanel panel, string path, bool keepMarks = false)
    {
        using var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
        using var tmp = new Bitmap(fs);
        // GerView board bitmap is 24bpp RGB. Cloning PNG as 32bppArgb
        // (GDI+ default) can DrawImage as a black board on Win11 DWM.
        var bmp = new Bitmap(tmp.Width, tmp.Height, PixelFormat.Format24bppRgb);
        using (var g = Graphics.FromImage(bmp))
        {
            g.Clear(Color.Black);
            g.CompositingMode = CompositingMode.SourceCopy;
            g.PixelOffsetMode = PixelOffsetMode.None;
            g.InterpolationMode = InterpolationMode.NearestNeighbor;
            g.DrawImage(tmp, new Rectangle(0, 0, tmp.Width, tmp.Height));
        }
        panel.SetBoard(bmp, keepMarks);
    }
}

/// <summary>Tk ExportDialog: pick T/B before writing {stem}_{side} files.</summary>
sealed class ExportSideForm : Form
{
    public string Side { get; private set; } = "";

    public ExportSideForm()
    {
        Text = "导出";
        FormBorderStyle = FormBorderStyle.FixedDialog;
        StartPosition = FormStartPosition.CenterParent;
        MinimizeBox = false;
        MaximizeBox = false;
        ShowInTaskbar = false;
        Width = 380;
        Height = 180;
        BackColor = UiChrome.Bar;
        ForeColor = UiChrome.Text;
        var lbl = new Label
        {
            Text = "请选择坐标所属面别（顶层 T / 底层 B）",
            Dock = DockStyle.Top,
            Height = 48,
            TextAlign = ContentAlignment.MiddleCenter,
            ForeColor = UiChrome.Text,
            BackColor = UiChrome.Bar,
        };
        var box = new ComboBox
        {
            DropDownStyle = ComboBoxStyle.DropDownList,
            Width = 80,
            Left = 150,
            Top = 58,
        };
        box.Items.Add("T");
        box.Items.Add("B");
        box.SelectedIndex = 0;
        var ok = FlatButton("确定");
        ok.Left = 90;
        ok.Top = 100;
        ok.Click += (_, _) =>
        {
            Side = (box.SelectedItem as string ?? "T").Trim().ToUpperInvariant();
            if (Side != "B")
                Side = "T";
            DialogResult = DialogResult.OK;
            Close();
        };
        var cancel = FlatButton("取消");
        cancel.Left = 200;
        cancel.Top = 100;
        cancel.Click += (_, _) =>
        {
            DialogResult = DialogResult.Cancel;
            Close();
        };
        Controls.Add(box);
        Controls.Add(ok);
        Controls.Add(cancel);
        Controls.Add(lbl);
        AcceptButton = ok;
        CancelButton = cancel;
    }

    static Button FlatButton(string text)
    {
        var b = new Button
        {
            Text = text,
            Width = 80,
            Height = 28,
            FlatStyle = FlatStyle.Flat,
            BackColor = UiChrome.FlatBtn,
            ForeColor = Color.White,
            UseVisualStyleBackColor = false,
        };
        b.FlatAppearance.BorderColor = UiChrome.Border;
        return b;
    }
}
