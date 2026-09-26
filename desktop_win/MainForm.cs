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
    readonly Timer _aaFastTimer = new() { Interval = 16 };
    readonly Timer _aaTimer = new() { Interval = 220 };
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
    bool _coordSync;
    bool _sideLaidOut;
    bool _statusLayout;
    readonly Dictionary<string, string> _layerViewKind = new(StringComparer.OrdinalIgnoreCase);
    readonly Dictionary<string, Color> _layerColor = new(StringComparer.OrdinalIgnoreCase);
    const int LayerVisHit = 16;
    double _cadOx;
    double _cadOy;
    int _jobEpoch;
    readonly SplitContainer _shell = new();
    readonly SplitContainer _mid = new();
    const int CoordPaneMin = 280;
    const int LayerPaneMin = 160;
    const int CanvasPaneMin = 280;

    public MainForm(Args args)
    {
        _args = args;
        Text = AppTitle;
        UiChrome.ApplyFont(this);
        Width = 1280;
        Height = 720;
        MinimumSize = new Size(960, 600);
        BackColor = Color.Black;
        StartPosition = FormStartPosition.CenterScreen;
        KeyPreview = true;

        var toolbar = BuildChrome();
        toolbar.Dock = DockStyle.Top;

        _status.SizingGrip = false;
        _status.LayoutStyle = ToolStripLayoutStyle.HorizontalStackWithOverflow;
        _status.CanOverflow = true;
        _status.ShowItemToolTips = true;
        _status.BackColor = UiChrome.Status;
        _status.Renderer = new DarkToolStripRenderer();
        _rel.Name = "xLocationToolStripStatusLabel";
        _rel.AutoSize = false;
        _rel.Overflow = ToolStripItemOverflow.Never;
        _rel.Width = 280;
        _rel.ForeColor = UiChrome.Text;
        _rel.Text = "相对坐标: (0.000, 0.000) [基准（0.000,0.000）]";
        _scale.Name = "scaleToolStripStatusLabel";
        _scale.AutoSize = false;
        _scale.Overflow = ToolStripItemOverflow.Never;
        _scale.Width = 100;
        _scale.ForeColor = UiChrome.Green;
        _scale.Text = "缩放 0.00 px/mm";
        _layerName.Name = "LayerNameToolStripStatusLabel";
        _layerName.AutoSize = false;
        _layerName.Overflow = ToolStripItemOverflow.Never;
        _layerName.Width = 160;
        _layerName.ForeColor = UiChrome.Text;
        _layerName.Text = "";
        _meta.Name = "toolStripStatusLabel2";
        _meta.AutoSize = false;
        _meta.Spring = false;
        _meta.Overflow = ToolStripItemOverflow.Never;
        _meta.ForeColor = UiChrome.Text;
        _meta.TextAlign = ContentAlignment.MiddleRight;
        _meta.Text = "元件 0/0";
        _status.Items.Add(_rel);
        _status.Items.Add(_scale);
        _status.Items.Add(_layerName);
        _status.Items.Add(_meta);
        _status.SizeChanged += (_, _) => LayoutStatusBar();

        StyleList(_layers);
        _layers.Columns.Add("图层", 160);
        _layers.Columns.Add("数量", 56);
        _layers.Dock = DockStyle.Fill;
        _layers.DrawSubItem -= UiChrome.PaintListSubItem;
        _layers.DrawSubItem += PaintLayerSubItem;
        _layers.MouseClick += OnLayerMouseClick;
        _layers.SelectedIndexChanged += (_, _) => SyncGraphicLayer();
        _layers.MouseDoubleClick += OnLayerDoubleClick;
        _layers.ContextMenuStrip = LayerContext();

        StyleList(_coords);
        _coords.LabelEdit = true;
        _coords.HideSelection = false;
        _coords.MultiSelect = true;
        _coords.Scrollable = true;
        _coords.Columns.Add("位号", 120);
        _coords.Columns.Add("X(mm)", 88);
        _coords.Columns.Add("Y(mm)", 88);
        _coords.Columns.Add("旋转", 56);
        _coords.Columns.Add("层", 88);
        _coords.Dock = DockStyle.Fill;
        _coords.AfterLabelEdit += OnCoordLabelEdit;
        _coords.MouseDoubleClick += OnCoordDoubleClick;
        _coords.SelectedIndexChanged += (_, _) => OnCoordSel();

        var left = TitledPane("图层", _layers);
        var right = TitledPane("坐标", _coords);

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

        var boardHost = new Panel { Dock = DockStyle.Fill, BackColor = Color.Black };
        boardHost.Controls.Add(_split);

        _mid.Dock = DockStyle.Fill;
        _mid.Orientation = Orientation.Vertical;
        _mid.BackColor = Color.Black;
        _mid.SplitterWidth = 6;
        _mid.Panel1.Controls.Add(boardHost);
        _mid.Panel2.Controls.Add(right);

        _shell.Dock = DockStyle.Fill;
        _shell.Orientation = Orientation.Vertical;
        _shell.BackColor = Color.Black;
        _shell.SplitterWidth = 6;
        _shell.Panel1.Controls.Add(left);
        _shell.Panel2.Controls.Add(_mid);
        Controls.Add(_shell);
        Controls.Add(toolbar);
        MainMenuStrip = toolbar;
        Controls.Add(_status);
        _status.Dock = DockStyle.Bottom;

        _board.CrossMoved += p => OnCross(_board, p);
        _board.ToolFlash += OnToolFlash;
        _board.MarqueeDone += _ => RefreshCoordList();
        _sub.CrossMoved += p => OnCross(_sub, p);
        _aaFastTimer.Tick += (_, _) =>
        {
            _aaFastTimer.Stop();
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
            LayoutSidePanels();
            Resize += (_, _) => LayoutSidePanels();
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
                try
                {
                    LayoutSidePanels();
                    LayoutStatusBar();
                    _board.FitView();
                    _scale.Text = string.Format(CultureInfo.InvariantCulture, "缩放 {0:0.00} px/mm", _board.PxPerMm);
                    if (!_split.Panel2Collapsed && _split.Height > 280)
                        SafeSplitterDistance(_split, Math.Max(160, _split.Height - 220));
                }
                catch (Exception ex)
                {
                    _meta.Text = ex.Message;
                }
            }));
        };
    }

    MenuStrip BuildChrome()
    {
        var bar = new ClickThroughMenuStrip
        {
            BackColor = UiChrome.Bar,
            ForeColor = Color.White,
            GripStyle = ToolStripGripStyle.Hidden,
            Padding = new Padding(4, 2, 4, 2),
            Renderer = new DarkToolStripRenderer(),
            ShowItemToolTips = true,
            CanOverflow = true,
            Stretch = true,
            AutoSize = false,
            Height = 28,
            LayoutStyle = ToolStripLayoutStyle.HorizontalStackWithOverflow,
        };
        ToolStripMenuItem top(string t) => new ToolStripMenuItem(t)
        {
            ForeColor = Color.White,
            BackColor = UiChrome.Bar,
        };
        void item(ToolStripMenuItem parent, string t, Action click)
        {
            var it = new ToolStripMenuItem(t)
            {
                ForeColor = Color.White,
                BackColor = UiChrome.Bar,
            };
            it.Click += (_, _) => click();
            parent.DropDownItems.Add(it);
        }
        void themeDrop(ToolStripMenuItem parent)
        {
            parent.DropDown.BackColor = UiChrome.Bar;
            parent.DropDown.ForeColor = Color.White;
            parent.DropDown.Renderer = bar.Renderer;
        }

        var file = top("文件");
        item(file, Gv.OpenFile, OpenGerber);
        item(file, Gv.ClearLayers, ClearBoard);
        item(file, Gv.OcrMenu, OpenOcrForm);
        item(file, Gv.Export, ExportAll);
        item(file, Gv.ToClip, CopyCoords);
        themeDrop(file);
        bar.Items.Add(file);

        var view = top("视图");
        item(view, Gv.Positive, () => SetPolarity(false));
        item(view, Gv.Negative, () => SetPolarity(true));
        item(view, Gv.FrontView, () => PreviewSide("T"));
        item(view, Gv.BackView, () => PreviewSide("B"));
        item(view, Gv.AllSides, ShowAllSides);
        item(view, Gv.TopSideOnly, () => FilterCoordSide("T"));
        item(view, Gv.BotSideOnly, () => FilterCoordSide("B"));
        item(view, Gv.LockCross, ToggleLockCross);
        item(view, Gv.CoordLayer, () => ToggleCoordLayer());
        themeDrop(view);
        bar.Items.Add(view);

        var layers = top(Gv.LayersMenu);
        item(layers, Gv.LayerPositive, () => SetLayerPolarity(true));
        item(layers, Gv.LayerNegative, () => SetLayerPolarity(false));
        item(layers, Gv.MirrorX, () => ToggleLayerMirror(x: true));
        item(layers, Gv.MirrorY, () => ToggleLayerMirror(x: false));
        item(layers, Gv.Rot90, () => RotateSelectedLayer(90));
        item(layers, Gv.Rot180, () => RotateSelectedLayer(180));
        item(layers, Gv.Nudge, NudgeSelectedLayer);
        themeDrop(layers);
        bar.Items.Add(layers);

        var edit = top("编辑");
        item(edit, Gv.SelectSamePads, SelectSamePads);
        item(edit, Gv.ExtractPads, ExtractPadsFromSelection);
        item(edit, Gv.LampBoard, ExtractLampBoard);
        item(edit, Gv.ExtractOblique1, () => ExtractPadsFromSelection(1));
        item(edit, Gv.ExtractOblique2, () => ExtractPadsFromSelection(2));
        item(edit, Gv.Rot90Layer, () => RotateSelectedLayer(90));
        item(edit, Gv.ApplyPadCenter, ApplySameMaterialPadCenter);
        item(edit, Gv.AutoOrigin, () => { SetAutoOriginFromSelected(); Flash(Gv.OriginSet); });
        item(edit, Gv.CropLayer, CropLayers);
        item(edit, Gv.PanelToBoard, PanelToWholeBoard);
        themeDrop(edit);
        bar.Items.Add(edit);

        var ocr = top(Gv.OcrMenu);
        ocr.Click += (_, _) => OpenOcrForm();
        bar.Items.Add(ocr);

        _board.ContextMenuStrip = BoardContext();
        return bar;
    }

    ContextMenuStrip BoardContext()
    {
        var m = new ContextMenuStrip
        {
            Renderer = new DarkToolStripRenderer(),
            BackColor = UiChrome.Bar,
            ForeColor = Color.White,
        };
        ToolStripMenuItem add(string t, Action c)
        {
            var it = new ToolStripMenuItem(t)
            {
                ForeColor = Color.White,
                BackColor = UiChrome.Bar,
            };
            it.Click += (_, _) => c();
            m.Items.Add(it);
            return it;
        }
        var extract = add(Gv.ExtractPads, ExtractPadsFromSelection);
        var lamp = add(Gv.LampBoard, ExtractLampBoard);
        add(Gv.SelectSamePads, SelectSamePads);
        add(Gv.ExtractOblique1, () => ExtractPadsFromSelection(1));
        add(Gv.ExtractOblique2, () => ExtractPadsFromSelection(2));
        add(Gv.Rot90Layer, () => RotateSelectedLayer(90));
        add(Gv.ApplyPadCenter, ApplySameMaterialPadCenter);
        add(Gv.PickComp, () => { _board.ClickTool = "pick"; _board.GraphicMode = false; Flash(Gv.Selected); });
        var del = add(Gv.DeleteSel, DeleteSelParts);
        var keep = add(Gv.KeepOnePanel, KeepSelParts);
        add(Gv.CropLayer, CropLayers);
        add(Gv.PanelToBoard, PanelToWholeBoard);
        add(Gv.OcrMenu, OpenOcrForm);
        add(Gv.ToClip, CopyCoords);
        m.Opening += (_, e) =>
        {
            if (_board.RightDragged)
            {
                e.Cancel = true;
                return;
            }
            bool any = false;
            foreach (var p in _board.Parts)
            {
                if (!p.Selected)
                    continue;
                any = true;
                break;
            }
            bool pads = false;
            foreach (var gp in _board.GraphicPads)
            {
                if (!gp.Selected)
                    continue;
                pads = true;
                break;
            }
            extract.Enabled = pads;
            lamp.Enabled = pads;
            del.Enabled = any;
            keep.Enabled = any;
        };
        return m;
    }

    ContextMenuStrip LayerContext()
    {
        var m = new ContextMenuStrip
        {
            Renderer = new DarkToolStripRenderer(),
            BackColor = UiChrome.Bar,
            ForeColor = Color.White,
        };
        void add(string t, Action c)
        {
            var it = new ToolStripMenuItem(t)
            {
                ForeColor = Color.White,
                BackColor = UiChrome.Bar,
            };
            it.Click += (_, _) => c();
            m.Items.Add(it);
        }
        add(Gv.LayerPositive, () => SetLayerPolarity(true));
        add(Gv.LayerNegative, () => SetLayerPolarity(false));
        add(Gv.MirrorX, () => ToggleLayerMirror(x: true));
        add(Gv.MirrorY, () => ToggleLayerMirror(x: false));
        add(Gv.Rot90, () => RotateSelectedLayer(90));
        add(Gv.Rot180, () => RotateSelectedLayer(180));
        add(Gv.Nudge, NudgeSelectedLayer);
        m.Opening += (_, e) =>
        {
            var pos = _layers.PointToClient(Cursor.Position);
            var hit = _layers.HitTest(pos);
            if (hit.Item == null)
            {
                e.Cancel = true;
                return;
            }
            _layers.SelectedIndices.Clear();
            hit.Item.Selected = true;
            SyncGraphicLayer();
        };
        return m;
    }

    void OnToolFlash(string msg)
    {
        if (msg == "picked") { RefreshCoordList(); Flash(Gv.Selected); }
        else if (msg == "pad-miss") Flash(Gv.ClickMissPad);
        else if (msg == "marquee-miss") Flash(Gv.MarqueeMissPads);
        else if (msg.StartsWith("boxed-pads:", StringComparison.Ordinal))
        {
            int n = 0;
            int.TryParse(msg.Substring("boxed-pads:".Length), NumberStyles.Integer, CultureInfo.InvariantCulture, out n);
            Flash(Gv.BoxedPads + " " + n + "，右键「" + Gv.ExtractPads + "」");
        }
        else if (msg == "pick-layer") Flash(Gv.PickLayerFirst);
        else if (msg == "layer-hidden") Flash(Gv.LayerHiddenPick);
        else Flash(msg);
    }

    void PreviewSide(string side)
    {
        _side = string.Equals(side, "B", StringComparison.OrdinalIgnoreCase) ? "B" : "T";
        _sideFilter = true;
        _coordSide = _side;
        string[] files = _files.Length > 0 ? _files : (!string.IsNullOrEmpty(_source) ? new[] { _source! } : Array.Empty<string>());
        if (files.Length == 0) { Flash(Gv.NoGerber); return; }
        if (!string.IsNullOrEmpty(_previewPng) && File.Exists(FacePng("T")) && File.Exists(FacePng("B")))
        {
            LoadFaceBitmaps();
            Flash(_side == "B" ? Gv.BackView : Gv.FrontView);
            return;
        }
        StartPreview(files, ocr: false, after: () => Flash(_side == "B" ? Gv.BackView : Gv.FrontView));
    }

    void OpenGerber()
    {
        using var dlg = ExplorerOpen(
            Gv.FileImport,
            Gv.Rs274 + "|*.gbx;*.gbr;*.ger;*.gtl;*.gbl;*.gto;*.gbo;*.gtp;*.gbp;*.gts;*.gbs;*.gko;*.pho;*.art;*.gm1;*.gd1;*.gml;*.*|*.*|*.*",
            true);
        if (dlg.ShowDialog(this) != DialogResult.OK)
            return;
        if (dlg.FileNames == null || dlg.FileNames.Length == 0)
            return;
        StartPreview(dlg.FileNames, ocr: false, after: AfterGerberImport, extract: false);
    }

    void ClearBoard()
    {
        _jobEpoch++;
        _busy = false;
        _aaFastTimer.Stop();
        _aaTimer.Stop();
        _aaPending = false;
        _previewPng = null;
        _files = Array.Empty<string>();
        _source = null;
        _previewLive = false;
        _sideFilter = false;
        _coordSide = "";
        _layers.Items.Clear();
        _layerViewKind.Clear();
        _layerColor.Clear();
        _coords.Items.Clear();
        _layerName.Text = "";
        _board.Unload();
        _sub.Unload();
        _aaFastTimer.Stop();
        _aaTimer.Stop();
        _split.Panel2Collapsed = true;
        ResetCadOverlay();
        Flash(Gv.LayersCleared);
    }

    static void StyleList(ListView lv)
    {
        lv.View = View.Details;
        lv.FullRowSelect = true;
        lv.HeaderStyle = ColumnHeaderStyle.Nonclickable;
        lv.AllowColumnReorder = false;
        lv.Scrollable = true;
        lv.BackColor = UiChrome.Panel;
        lv.ForeColor = Color.White;
        lv.BorderStyle = BorderStyle.None;
        lv.OwnerDraw = true;
        lv.DrawColumnHeader += UiChrome.PaintListHeader;
        lv.DrawItem += UiChrome.PaintListItem;
        lv.DrawSubItem += UiChrome.PaintListSubItem;
        UiChrome.BufferNativeList(lv);
        UiChrome.DropVisualTheme(lv);
    }

    static Panel TitledPane(string title, ListView lv)
    {
        var page = new Panel { Dock = DockStyle.Fill, BackColor = UiChrome.Panel };
        var hdr = new Panel { Dock = DockStyle.Top, Height = 22, BackColor = UiChrome.Header };
        var la = new Label { Text = title, ForeColor = UiChrome.Yellow, BackColor = UiChrome.Header, AutoSize = true, Left = 8, Top = 3 };
        hdr.Controls.Add(la);
        lv.Dock = DockStyle.Fill;
        page.Controls.Add(lv);
        page.Controls.Add(hdr);
        return page;
    }

    static readonly TextFormatFlags ColMeasureFlags =
        TextFormatFlags.NoPadding | TextFormatFlags.NoPrefix | TextFormatFlags.SingleLine;

    static int MeasureColText(string text, Font font)
    {
        if (string.IsNullOrEmpty(text))
            return 0;
        return TextRenderer.MeasureText(text, font, new Size(int.MaxValue, 32), ColMeasureFlags).Width;
    }

    static int[] MeasureListColumnWidths(ListView lv, bool checkboxPad)
    {
        int n = lv.Columns.Count;
        var widths = new int[n];
        for (int i = 0; i < n; i++)
        {
            int pad = i == 0 && checkboxPad ? 48 : 12;
            widths[i] = Math.Max(36, MeasureColText(lv.Columns[i].Text ?? "", lv.Font) + pad);
        }
        foreach (ListViewItem it in lv.Items)
        {
            for (int i = 0; i < n && i < it.SubItems.Count; i++)
            {
                int pad = i == 0 && checkboxPad ? 48 : 12;
                int w = MeasureColText(it.SubItems[i].Text ?? "", lv.Font) + pad;
                if (w > widths[i])
                    widths[i] = w;
            }
        }
        return widths;
    }

    static int NeededListWidth(ListView lv, bool checkboxPad)
    {
        int sum = 0;
        foreach (int w in MeasureListColumnWidths(lv, checkboxPad))
            sum += w;
        return sum + SystemInformation.VerticalScrollBarWidth + 8;
    }

    static void ApplyListColumnWidths(ListView lv, int[] widths, bool fillLast)
    {
        int n = lv.Columns.Count;
        if (n == 0 || widths.Length < n)
            return;
        lv.BeginUpdate();
        try
        {
            int used = 0;
            for (int i = 0; i < n - 1; i++)
            {
                lv.Columns[i].Width = widths[i];
                used += widths[i];
            }
            int last = widths[n - 1];
            int client = lv.ClientSize.Width;
            if (fillLast && client > used + last)
                last = client - used;
            if (last < 40)
                last = 40;
            lv.Columns[n - 1].Width = last;
        }
        finally
        {
            lv.EndUpdate();
        }
    }

    static void FitListColumns(ListView lv, bool checkboxPad)
    {
        if (lv.Columns.Count == 0)
            return;
        ApplyListColumnWidths(lv, MeasureListColumnWidths(lv, checkboxPad), fillLast: true);
    }

    static void FillLastListColumn(ListView lv)
    {
        if (lv.Columns.Count == 0)
            return;
        int n = lv.Columns.Count;
        int used = 0;
        for (int i = 0; i < n - 1; i++)
            used += lv.Columns[i].Width;
        int last = lv.Columns[n - 1].Width;
        int client = lv.ClientSize.Width;
        if (client > used + last)
            lv.Columns[n - 1].Width = client - used;
    }

    void EnsureColumnFits(ListView lv, int col, bool checkboxPad)
    {
        if (col < 0 || col >= lv.Columns.Count)
            return;
        int pad = col == 0 && checkboxPad ? 48 : 12;
        int w = Math.Max(36, MeasureColText(lv.Columns[col].Text ?? "", lv.Font) + pad);
        foreach (ListViewItem it in lv.Items)
        {
            if (col >= it.SubItems.Count)
                continue;
            int m = MeasureColText(it.SubItems[col].Text ?? "", lv.Font) + pad;
            if (m > w)
                w = m;
        }
        if (w > lv.Columns[col].Width)
            lv.Columns[col].Width = w;
    }

    void LayoutSidePanels()
    {
        // Vertical SplitContainer default is 150×100. Do not set Panel min-sizes
        // until the control is wide enough (otherwise 启动闪退).
        if (!_sideLaidOut)
            GrowPanesToContent();
        else
            EnsureSplitMins();
        FillLastListColumn(_layers);
        FillLastListColumn(_coords);
        LayoutStatusBar();
    }

    void GrowPanesToContent()
    {
        int sw = Math.Max(1, _shell.SplitterWidth);
        int shellW = _shell.Width;
        if (shellW < CoordPaneMin + CanvasPaneMin + LayerPaneMin + sw * 2)
            return;
        int wantLayer = _layers.Items.Count == 0 ? 220 : Math.Max(LayerPaneMin, NeededListWidth(_layers, checkboxPad: true));
        int wantCoord = _coords.Items.Count == 0 ? 420 : Math.Max(CoordPaneMin, NeededListWidth(_coords, checkboxPad: false));
        if (_sideLaidOut)
        {
            wantLayer = Math.Max(wantLayer, _shell.SplitterDistance);
            int curCoord = Math.Max(0, _mid.Width - _mid.SplitterDistance - sw);
            wantCoord = Math.Max(wantCoord, curCoord);
        }
        int maxLayer = shellW - CanvasPaneMin - CoordPaneMin - sw * 2;
        if (wantLayer > maxLayer)
            wantLayer = maxLayer;
        if (wantLayer < LayerPaneMin)
            wantLayer = LayerPaneMin;
        _shell.Panel1MinSize = 0;
        _shell.Panel2MinSize = 0;
        if (SafeSplitterDistance(_shell, wantLayer))
        {
            _shell.Panel1MinSize = LayerPaneMin;
            _shell.Panel2MinSize = CanvasPaneMin + CoordPaneMin + sw;
        }
        int midW = _mid.Width;
        if (midW >= CanvasPaneMin + CoordPaneMin + sw)
        {
            if (wantCoord < CoordPaneMin)
                wantCoord = CoordPaneMin;
            int maxCoord = midW - CanvasPaneMin - sw;
            if (wantCoord > maxCoord)
                wantCoord = maxCoord;
            int wantCanvas = midW - wantCoord - sw;
            if (wantCanvas < CanvasPaneMin)
                wantCanvas = CanvasPaneMin;
            _mid.Panel1MinSize = 0;
            _mid.Panel2MinSize = 0;
            if (SafeSplitterDistance(_mid, wantCanvas))
            {
                _mid.Panel1MinSize = CanvasPaneMin;
                _mid.Panel2MinSize = CoordPaneMin;
            }
        }
        _sideLaidOut = true;
        FillLastListColumn(_layers);
        FillLastListColumn(_coords);
    }

    void EnsureSplitMins()
    {
        int sw = Math.Max(1, _shell.SplitterWidth);
        int shellW = _shell.Width;
        if (shellW >= CoordPaneMin + CanvasPaneMin + LayerPaneMin + sw * 2)
        {
            try
            {
                if (_shell.Panel1MinSize != LayerPaneMin)
                    _shell.Panel1MinSize = LayerPaneMin;
                int want2 = CanvasPaneMin + CoordPaneMin + sw;
                if (_shell.Panel2MinSize != want2)
                    _shell.Panel2MinSize = want2;
            }
            catch (InvalidOperationException)
            {
            }
            catch (ArgumentOutOfRangeException)
            {
            }
        }
        int midW = _mid.Width;
        if (midW >= CanvasPaneMin + CoordPaneMin + sw)
        {
            try
            {
                if (_mid.Panel1MinSize != CanvasPaneMin)
                    _mid.Panel1MinSize = CanvasPaneMin;
                if (_mid.Panel2MinSize != CoordPaneMin)
                    _mid.Panel2MinSize = CoordPaneMin;
            }
            catch (InvalidOperationException)
            {
            }
            catch (ArgumentOutOfRangeException)
            {
            }
        }
    }

    static int MeasureStatusText(string text, Font font)
    {
        if (string.IsNullOrEmpty(text))
            return 0;
        return TextRenderer.MeasureText(text, font, new Size(int.MaxValue, 24), ColMeasureFlags).Width + 16;
    }

    static int ShrinkStatus(int want, int min, ref int over)
    {
        if (over <= 0 || want <= min)
            return want;
        int cut = Math.Min(over, want - min);
        over -= cut;
        return want - cut;
    }

    void LayoutStatusBar()
    {
        if (_statusLayout)
            return;
        _statusLayout = true;
        try
        {
            int avail = _status.DisplayRectangle.Width;
            if (avail < 32)
                avail = Math.Max(32, _status.ClientSize.Width);
            Font font = _status.Font ?? Font;
            int relW = Math.Max(96, MeasureStatusText(_rel.Text, font));
            int scaleW = Math.Max(88, MeasureStatusText(_scale.Text, font));
            bool showLayer = !string.IsNullOrEmpty(_layerName.Text);
            int layerW = showLayer ? Math.Max(48, MeasureStatusText(_layerName.Text, font)) : 0;
            int metaW = Math.Max(72, MeasureStatusText(_meta.Text, font));
            int sum = relW + scaleW + layerW + metaW;
            if (sum > avail)
            {
                int over = sum - avail;
                layerW = ShrinkStatus(layerW, showLayer ? 0 : 0, ref over);
                relW = ShrinkStatus(relW, 88, ref over);
                metaW = ShrinkStatus(metaW, 64, ref over);
                scaleW = ShrinkStatus(scaleW, 72, ref over);
            }
            _rel.Width = relW;
            _scale.Width = scaleW;
            _layerName.Width = Math.Max(layerW, 0);
            _layerName.Visible = showLayer && layerW > 8;
            _meta.Width = metaW;
            _rel.ToolTipText = _rel.Text;
            _scale.ToolTipText = _scale.Text;
            _layerName.ToolTipText = _layerName.Text;
            _meta.ToolTipText = _meta.Text;
        }
        finally
        {
            _statusLayout = false;
        }
    }

    static bool SafeSplitterDistance(SplitContainer split, int want)
    {
        if (split.IsDisposed)
            return false;
        int span = split.Orientation == Orientation.Horizontal ? split.Height : split.Width;
        int sw = Math.Max(1, split.SplitterWidth);
        int min = Math.Max(0, split.Panel1MinSize);
        int max = span - Math.Max(0, split.Panel2MinSize) - sw;
        if (max < min)
            return false;
        if (want < min)
            want = min;
        if (want > max)
            want = max;
        try
        {
            split.SplitterDistance = want;
            return true;
        }
        catch (InvalidOperationException)
        {
            return false;
        }
        catch (ArgumentOutOfRangeException)
        {
            return false;
        }
    }

    void Flash(string msg)
    {
        _meta.Text = msg;
        LayoutStatusBar();
    }

    void ToggleLockCross()
    {
        _board.LockCross = !_board.LockCross;
        Flash(_board.LockCross ? Gv.LockCross : Gv.CrossFollow);
    }

    static string ExtraOf(BoardPart p, string key)
    {
        if (key == "station" && !string.IsNullOrEmpty(p.Station)) return p.Station;
        if (key == "fid" && !string.IsNullOrEmpty(p.Fid)) return p.Fid;
        if (key == "bad" && !string.IsNullOrEmpty(p.Bad)) return p.Bad;
        return p.Extra.TryGetValue(key, out var v) ? v : "";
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

    string CoordSideText(BoardPart p)
    {
        string side = ExtraGet(p, "side", "面");
        if (string.IsNullOrEmpty(side))
            return _sideFilter ? _side : "";
        return side.Substring(0, 1).ToUpperInvariant();
    }

    string CoordLayerText(BoardPart p)
    {
        string layer = ExtraGet(p, "layer");
        if (!string.IsNullOrEmpty(layer))
            return layer;
        string side = CoordSideText(p);
        if (side.StartsWith("B", StringComparison.OrdinalIgnoreCase))
            return "BottomLayer";
        return "TopLayer";
    }

    static string FormatPpNum(double n)
    {
        if (Math.Abs(n - Math.Round(n)) < 1e-9)
            return ((int)Math.Round(n)).ToString(CultureInfo.InvariantCulture);
        string s = n.ToString("0.000", CultureInfo.InvariantCulture).TrimEnd('0').TrimEnd('.');
        return string.IsNullOrEmpty(s) ? "0" : s;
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

    void OnCross(BoardPanel panel, Point p)
    {
        panel.MmAtClient(p, out double x, out double y);
        panel.HudText = string.Format(CultureInfo.InvariantCulture, "({0:0.00}, {1:0.00})", x, y);
        double ox = _board.Parts.Count > 0 ? _cadOx : panel.Origin[0];
        double oy = _board.Parts.Count > 0 ? _cadOy : panel.Origin[1];
        string rel = panel.AbsStatus
            ? string.Format(CultureInfo.InvariantCulture, "绝对坐标: ({0:0.000}, {1:0.000})", x, y)
            : string.Format(
            CultureInfo.InvariantCulture,
            "相对坐标: ({0:0.000}, {1:0.000}) [基准（{2:0.000},{3:0.000}）]",
            x - ox, y - oy, ox, oy);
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
        LayoutStatusBar();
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

    string PreviewCacheArg()
    {
        if (string.IsNullOrEmpty(_previewPng)) return "";
        string cache = Path.ChangeExtension(_previewPng!, ".job.pkl");
        if (!File.Exists(cache)) return "";
        return " --cache " + Q(cache);
    }

    string SilkOcrGerberPath()
    {
        if (_files != null && _files.Length > 0)
        {
            string dir = Path.GetDirectoryName(_files[0]) ?? "";
            if (dir.Length > 0 && Directory.Exists(dir))
                return dir;
            if (File.Exists(_files[0]) || Directory.Exists(_files[0]))
                return _files[0];
        }
        if (!string.IsNullOrEmpty(_source))
        {
            if (Directory.Exists(_source))
                return _source!;
            if (File.Exists(_source))
            {
                string dir = Path.GetDirectoryName(_source) ?? "";
                if (dir.Length > 0 && Directory.Exists(dir))
                    return dir;
                return _source!;
            }
        }
        return "";
    }

    void SetPolarity(bool neg)
    {
        _board.Negative = neg;
        _sub.Negative = neg;
        _board.Invalidate();
        _sub.Invalidate();
        Flash(neg ? Gv.Negative : Gv.Positive);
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

    void pcbImagePanel_DragEnter(object? sender, DragEventArgs e)
    {
        if (e.Data?.GetDataPresent(DataFormats.FileDrop) == true)
            e.Effect = DragDropEffects.Copy;
    }

    void pcbImagePanel_DragDrop(object? sender, DragEventArgs e)
    {
        if (e.Data?.GetData(DataFormats.FileDrop) is not string[] files || files.Length == 0)
            return;
        StartPreview(files, ocr: false, after: AfterGerberImport, extract: false);
    }

    OpenFileDialog ExplorerOpen(string title, string filter, bool multi = false)
    {
        string start = Args.CleanPath(_args.Samples) ?? Directory.GetCurrentDirectory();
        return ExplorerDlg.Open(title, filter, multi, start);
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
            StartPreview(new[] { sample! }, ocr: false, after: AfterGerberImport, extract: false);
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

    void EnsureSilkLayerVisible()
    {
        foreach (ListViewItem it in _layers.Items)
        {
            string key = LayerKey(it);
            if (IsCoordLayerName(key))
                continue;
            string vk = LayerViewKind(key);
            if (vk != "silk" && !IsSilkName(key))
                continue;
            if ((it.Tag as string) == "0")
            {
                it.Tag = "1";
                _layers.Invalidate(it.Bounds);
                _board.SetGerberLayerVisible(key, true);
            }
        }
        if (_board.HasGerberPrims)
            _board.InvalidateVectorFrame();
    }

    static bool IsSilkName(string t)
    {
        string low = (t ?? "").ToLowerInvariant();
        return low.IndexOf(".gto", StringComparison.Ordinal) >= 0
            || low.IndexOf(".gbo", StringComparison.Ordinal) >= 0
            || low.IndexOf("silk", StringComparison.Ordinal) >= 0
            || LayerNameToken(t) == "sy";
    }

    void ExportAll() => RunExport(pdfOnly: false);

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

    static string FormatPadsXy(IList<GraphicPad> layer, IList<int> g)
    {
        var sb = new StringBuilder();
        foreach (int i in g)
        {
            if (i < 0 || i >= layer.Count)
                continue;
            var q = layer[i];
            if (sb.Length > 0)
                sb.Append(';');
            sb.Append(q.X.ToString("0.0000", CultureInfo.InvariantCulture)).Append(',');
            sb.Append(q.Y.ToString("0.0000", CultureInfo.InvariantCulture)).Append(',');
            sb.Append(q.W.ToString("0.0000", CultureInfo.InvariantCulture)).Append(',');
            sb.Append(q.H.ToString("0.0000", CultureInfo.InvariantCulture));
        }
        return sb.ToString();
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

    void AfterGerberImport()
    {
        ApplyCoordLayerVisible(_board.Parts.Count > 0 || _board.PcbW > 0.01);
        _board.ShowMarkers = _board.Parts.Count > 0;
        _board.ShowLabels = false;
        SyncGraphicLayer();
        RefreshCoordList();
        _meta.Text = Gv.ImportHint;
        LayoutStatusBar();
    }

    void PresentCoordOcrStatus()
    {
        if (_board.Parts.Count == 0)
        {
            _meta.Text = _board.GraphicPads.Count > 0 ? Gv.GraphicMarquee : Gv.OverlayImported;
            LayoutStatusBar();
            return;
        }
        int named = 0;
        var samples = new List<string>();
        foreach (var p in _board.Parts)
        {
            if (string.IsNullOrEmpty(p.Refdes))
                continue;
            named++;
            if (samples.Count < 3 && !samples.Contains(p.Refdes))
                samples.Add(p.Refdes);
        }
        if (named == 0)
        {
            _meta.Text = Gv.SilkNone;
            LayoutStatusBar();
            return;
        }
        string like = samples.Count > 0 ? string.Join("、", samples) : "R12";
        _meta.Text = "识别完成 " + named + "/" + _board.Parts.Count
            + "，位号已写入坐标栏（如 " + like + "）。";
        LayoutStatusBar();
    }

    void PresentCoordOcrLive(string label)
    {
        int named = 0;
        foreach (var p in _board.Parts)
        {
            if (!string.IsNullOrEmpty(p.Refdes))
                named++;
        }
        string msg = "识别中 " + named + "/" + _board.Parts.Count;
        if (!string.IsNullOrEmpty(label))
            msg += " " + label;
        _meta.Text = msg;
        LayoutStatusBar();
    }

    void StartPreview(string[] files, bool ocr, Action? after = null, int dpi = 0, bool extract = false)
    {
        if (files.Length == 0)
            return;
        int epoch = _jobEpoch;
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
        string busy = ocr ? Gv.Recognizing : (extract ? "抓取坐标中" : "数据准备中");
        StartPython(sb.ToString(), busyText: busy, after: () =>
        {
            if (_jobEpoch != epoch)
                return;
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
        }, live: msg =>
        {
            if (_jobEpoch != epoch)
                return;
            ApplyPreviewStage(png, files[0], msg);
        });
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
            if (kind == "ocr")
            {
                ApplyPlcLive(Path.ChangeExtension(png, ".plc"));
                ApplyCoordLayerVisible(_board.Parts.Count > 0 || _board.PcbW > 0.01);
                SyncGraphicLayer();
                string label = colon > 0 ? rest.Substring(colon + 1) : "";
                PresentCoordOcrLive(label);
                return;
            }
            if (File.Exists(png) && (kind == "layer" || kind == "layers" || kind == "done"))
            {
                _previewPng = png;
                LoadBitmap(png, keepMarks: _previewLive);
                _previewLive = true;
            }
            bool haveParts = _board.Parts.Count > 0;
            bool parts = kind == "parts" || kind == "done";
            bool reloadParts = kind == "parts" || (kind == "done" && !haveParts);
            ApplySidecar(Path.ChangeExtension(png, ".meta"), fallback, reloadParts: reloadParts);
            if (kind == "done" && haveParts)
                ApplyPlcLive(Path.ChangeExtension(png, ".plc"));
            SyncGraphicLayer();
            if (kind == "layer" || kind == "layers")
            {
                _board.ShowMarkers = false;
                _board.ShowLabels = false;
            }
            else if (parts)
            {
                ApplyCoordLayerVisible(_board.Parts.Count > 0 || _board.PcbW > 0.01);
            }
            if (kind == "layer" || kind == "layers")
                _meta.Text = Gv.FileLoading + " " + (colon > 0 ? rest.Substring(colon + 1) : kind);
            LayoutStatusBar();
        }
        catch (Exception ex)
        {
            _meta.Text = Gv.FileLoading + " " + ex.Message;
            LayoutStatusBar();
        }
    }

    void StartPython(string arguments, string busyText, Action? after, Action<string>? live = null, Action? finished = null)
    {
        if (_busy)
        {
            _meta.Text = busyText + "（请稍候）";
            return;
        }
        int epoch = _jobEpoch;
        _busy = true;
        _meta.Text = busyText;
        var worker = new BackgroundWorker { WorkerReportsProgress = true };
        worker.DoWork += (_, e) =>
        {
            e.Result = RunPython(arguments, msg => worker.ReportProgress(0, msg));
        };
        worker.ProgressChanged += (_, e) =>
        {
            if (epoch != _jobEpoch)
                return;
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
            LayoutStatusBar();
        };
        worker.RunWorkerCompleted += (_, e) =>
        {
            if (epoch != _jobEpoch)
                return;
            _busy = false;
            try
            {
                if (e.Error != null)
                {
                    _meta.Text = "失败: " + e.Error.Message;
                    live?.Invoke("stage=ocr:失败: " + e.Error.Message);
                    return;
                }
                var rc = e.Result as PyResult;
                if (rc != null && rc.Code != 0)
                {
                    string err = string.IsNullOrEmpty(rc.Error) ? ("exit " + rc.Code) : rc.Error;
                    _meta.Text = "失败: " + err;
                    live?.Invoke("stage=ocr:失败: " + err);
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
            }
            finally
            {
                finished?.Invoke();
                if (_aaPending)
                    ScheduleAaTile();
            }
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
        ApplyListLayerVisibility();
        _board.Invalidate();
        LayoutStatusBar();
    }

    void LoadLayers(string path, string fallback)
    {
        string keepLayer = _layers.SelectedItems.Count > 0 ? LayerKey(_layers.SelectedItems[0]) : "";
        _layers.Items.Clear();
        _layerViewKind.Clear();
        _layerColor.Clear();
        if (File.Exists(path))
        {
            foreach (var raw in File.ReadAllLines(path, Encoding.UTF8))
            {
                if (raw.Length == 0) continue;
                var cols = raw.Split('\t');
                if (cols.Length < 2) continue;
                string key = cols[0];
                if (cols.Length > 5 && cols[5].Length > 0)
                    _layerViewKind[key] = cols[5];
                if (cols.Length > 6 && TryParseHtmlColor(cols[6], out Color swatch))
                    _layerColor[key] = swatch;
                string shown = cols.Length > 4 && cols[4].Length > 0 ? cols[4] : key;
                var item = new ListViewItem(new[] { shown, cols[1] });
                item.Name = key;
                bool vis = !IsCoordLayerName(key) || (cols.Length >= 4 && cols[3] != "0");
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
        _board.AllowPreviewPng = AnyGerberLayerVisible();
        FitListColumns(_layers, checkboxPad: true);
        GrowPanesToContent();
    }

    void ApplyListLayerVisibility()
    {
        foreach (ListViewItem it in _layers.Items)
        {
            string key = LayerKey(it);
            if (IsCoordLayerName(key))
                continue;
            _board.SetGerberLayerVisible(key, (it.Tag as string) != "0");
        }
        _board.AllowPreviewPng = AnyGerberLayerVisible();
        if (_board.HasGerberPrims || !_board.AllowPreviewPng)
            _board.InvalidateVectorFrame();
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
        string prev = _board.GraphicLayer ?? "";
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
        _board.GraphicMode = LayerCanGrabPads(name);
        foreach (var gp in _board.GraphicPads)
        {
            if (!_board.PassesGraphicLayer(gp)) gp.Selected = false;
        }
        if (!_board.IsHandleCreated)
            return;
        if (!string.Equals(prev, name, StringComparison.OrdinalIgnoreCase))
            _board.InvalidateVectorFrame();
        else
            _board.Invalidate();
    }

    bool LayerCanGrabPads(string name)
    {
        if (string.IsNullOrEmpty(name) || IsCoordLayerName(name))
            return false;
        string vk = LayerViewKind(name);
        if (vk == "silk" || vk == "outline" || vk == "mask" || vk == "coord")
            return false;
        if (IsSilkOrOutlineGrabName(name))
            return false;
        if (vk == "paste" || vk == "copper" || vk == "pads")
            return true;
        if (IsPasteGrabName(name) || IsCopperGrabName(name))
            return true;
        foreach (var gp in _board.GraphicPads)
        {
            if (string.Equals(gp.Layer, name, StringComparison.OrdinalIgnoreCase))
                return true;
        }
        return false;
    }

    BoardPart? FindPartNear(double x, double y, double maxMm)
    {
        BoardPart? best = null;
        double bestD = maxMm;
        foreach (var p in _board.Parts)
        {
            _board.CadWorld(p, out double px, out double py);
            double dx = px - x, dy = py - y;
            double d = Math.Sqrt(dx * dx + dy * dy);
            if (d <= bestD)
            {
                best = p;
                bestD = d;
            }
        }
        return best;
    }

    BoardPart? FindPartCovering(GraphicPad gp) => FindPartCoveringAt(gp.X, gp.Y);

    BoardPart? FindPartCoveringAt(double x, double y)
    {
        foreach (var p in _board.Parts)
        {
            _board.CadWorld(p, out double px, out double py);
            _board.CadBodySize(p, out double pw, out double ph);
            double hw = Math.Max(Math.Abs(pw), 0.4) / 2.0 + 0.25;
            double hh = Math.Max(Math.Abs(ph), 0.4) / 2.0 + 0.25;
            if (Math.Abs(x - px) <= hw && Math.Abs(y - py) <= hh)
                return p;
        }
        return null;
    }

    void ExtractPadsFromSelection() => ExtractPadsFromSelection(0);

    void ExtractLampBoard()
    {
        var layer = new List<GraphicPad>();
        var boxed = new List<int>();
        var src = new List<GraphicPad>();
        foreach (var gp in _board.GraphicPads)
        {
            if (!_board.PassesGraphicLayer(gp))
                continue;
            if (IsTracePad(gp))
                continue;
            if (_board.HasCrop && !_board.PassesCrop(gp.X, gp.Y))
                continue;
            if (gp.Selected)
                boxed.Add(layer.Count);
            layer.Add(DisplayPad(gp));
            src.Add(gp);
        }
        if (boxed.Count == 0)
        {
            Flash(Gv.NeedBoxPads);
            return;
        }
        var exp = PadCluster.ExpandLampTemplate(layer, boxed);
        foreach (var gp in _board.GraphicPads)
            gp.Selected = false;
        foreach (int i in exp)
        {
            if (i >= 0 && i < src.Count)
                src[i].Selected = true;
        }
        ExtractPadsFromSelection(2);
    }

    void ExtractPadsFromSelection(int obliqueAlgo)
    {
        int boxed = 0;
        foreach (var gp in _board.GraphicPads)
        {
            if (gp.Selected)
                boxed++;
        }
        if (boxed == 0)
        {
            Flash(Gv.NeedBoxPads);
            return;
        }
        int added = ExtractSelectedGraphics(out int per, out int boxedN, obliqueAlgo);
        int marked = 0;
        foreach (var p in _board.Parts)
        {
            if (p.Selected)
                marked++;
        }
        if (added > 0 || marked > 0)
            Flash("已提取 " + (added > 0 ? added : marked) + " 只（框选 " + boxedN + " 颗焊盘，每只 " + per + "）。" + Gv.ExtractedThenOcr);
        else
            Flash(Gv.MarqueeMissPads);
    }

    int ExtractSelectedGraphics() => ExtractSelectedGraphics(out _, out _, 0);

    int ExtractSelectedGraphics(out int padsPer, out int boxedN) =>
        ExtractSelectedGraphics(out padsPer, out boxedN, 0);

    int ExtractSelectedGraphics(out int padsPer, out int boxedN, int obliqueAlgo)
    {
        padsPer = 0;
        boxedN = 0;
        var layer = new List<GraphicPad>();
        var boxed = new List<int>();
        var src = new List<GraphicPad>();
        var boxedGps = new List<GraphicPad>();
        foreach (var gp in _board.GraphicPads)
        {
            if (!_board.PassesGraphicLayer(gp))
                continue;
            if (IsTracePad(gp))
                continue;
            if (_board.HasCrop && !_board.PassesCrop(gp.X, gp.Y))
                continue;
            if (gp.Selected)
            {
                boxed.Add(layer.Count);
                boxedGps.Add(gp);
            }
            layer.Add(DisplayPad(gp));
            src.Add(gp);
        }
        boxedN = boxed.Count;
        var groups = obliqueAlgo > 0
            ? PadCluster.ExtractOblique(layer, boxed, obliqueAlgo)
            : PadCluster.ExtractSame(layer, boxed);
        if (groups.Count == 0 && boxed.Count > 0)
        {
            var fresh = new List<GraphicPad>();
            foreach (int i in boxed)
                fresh.Add(layer[i]);
            foreach (var g in PadCluster.Group(fresh))
            {
                var mapped = new List<int>(g.Count);
                foreach (int j in g)
                    mapped.Add(boxed[j]);
                groups.Add(mapped);
            }
        }
        foreach (var gp in _board.GraphicPads)
            gp.Selected = false;
        foreach (var g in groups)
        {
            foreach (int i in g)
            {
                if (i >= 0 && i < src.Count)
                    src[i].Selected = true;
            }
        }
        foreach (var p in _board.Parts)
            p.Selected = false;
        int added = 0;
        foreach (var g in groups)
        {
            if (g.Count > 0 && padsPer == 0)
                padsPer = g.Count;
            PadCluster.Bounds(layer, g, out double x, out double y, out double w, out double h, out double rot);
            var near = FindPartNear(x, y, 0.2) ?? FindPartCoveringAt(x, y);
            if (near != null)
            {
                near.Selected = true;
                continue;
            }
            var p = new BoardPart
            {
                Refdes = "",
                X = x,
                Y = y,
                W = Math.Max(w, 0.2),
                H = Math.Max(h, 0.2),
                Rot = rot,
                Pads = g.Count,
                Match = obliqueAlgo > 0 ? "斜角度" + obliqueAlgo : "框选",
                PadsXy = FormatPadsXy(layer, g),
            };
            if (!string.IsNullOrEmpty(_side))
                p.Extra["side"] = _side;
            p.Selected = true;
            _board.Parts.Add(p);
            added++;
        }
        if (groups.Count > 0)
        {
            // YuHua 自动原点条件=选择的焊盘: the boxed nets, not every later match.
            SetAutoOriginFromGraphicPads(boxedGps);
            ApplyCoordLayerVisible(true);
            _board.ShowLabels = false;
            _board.GraphicMode = LayerCanGrabPads(SelectedLayerName());
            _board.ClickTool = "select";
            RefreshCoordList();
            SyncCoordLayerRow();
            _board.InvalidateOverlay();
        }
        else
            RefreshCoordList();
        return added;
    }

    GraphicPad DisplayPad(GraphicPad gp)
    {
        _board.PadDisplayXY(gp, out double x, out double y);
        bool sameXy = Math.Abs(x - gp.X) < 1e-12 && Math.Abs(y - gp.Y) < 1e-12;
        if (sameXy)
            return gp;
        var copy = new GraphicPad
        {
            X = x,
            Y = y,
            W = gp.W,
            H = gp.H,
            Selected = gp.Selected,
            Layer = gp.Layer,
            Kind = gp.Kind,
            Tint = gp.Tint,
        };
        if (gp.Pts != null && gp.Pts.Length >= 3)
        {
            var xf = _board.LayerXformOf(gp.Layer);
            var pts = new PointD[gp.Pts.Length];
            for (int i = 0; i < gp.Pts.Length; i++)
            {
                double px = gp.Pts[i].X, py = gp.Pts[i].Y;
                xf.Apply(ref px, ref py, (_board.Origin[0] + _board.Origin[2]) * 0.5, (_board.Origin[1] + _board.Origin[3]) * 0.5);
                pts[i] = new PointD(px, py);
            }
            copy.Pts = pts;
            BoardPanel.PadLocalCenter(copy, out copy.X, out copy.Y);
        }
        return copy;
    }

    void SelectSamePads()
    {
        var layer = new List<GraphicPad>();
        var boxed = new List<int>();
        var src = new List<GraphicPad>();
        foreach (var gp in _board.GraphicPads)
        {
            if (!_board.PassesGraphicLayer(gp))
                continue;
            if (IsTracePad(gp))
                continue;
            if (gp.Selected)
                boxed.Add(layer.Count);
            layer.Add(DisplayPad(gp));
            src.Add(gp);
        }
        if (boxed.Count == 0)
        {
            Flash(Gv.NeedBoxPads);
            return;
        }
        var hit = PadCluster.SelectSame(layer, boxed);
        foreach (var gp in _board.GraphicPads)
            gp.Selected = false;
        foreach (int i in hit)
        {
            if (i >= 0 && i < src.Count)
                src[i].Selected = true;
        }
        _board.InvalidateOverlay();
        Flash(Gv.SamePadsMarked + " " + hit.Count);
    }

    void ApplySameMaterialPadCenter()
    {
        int n = 0;
        foreach (var p in _board.Parts)
        {
            if (!p.Selected)
                continue;
            var idx = new List<int>();
            var pads = new List<GraphicPad>();
            foreach (var gp in _board.GraphicPads)
            {
                if (IsTracePad(gp))
                    continue;
                var world = DisplayPad(gp);
                if (FindPartCoveringAt(world.X, world.Y) != p && FindPartCoveringAt(gp.X, gp.Y) != p)
                    continue;
                idx.Add(pads.Count);
                pads.Add(world);
            }
            if (idx.Count == 0)
                continue;
            PadCluster.PadsObb(pads, idx, out double x, out double y, out double w, out double h, out double rot);
            p.X = x;
            p.Y = y;
            p.W = Math.Max(w, 0.2);
            p.H = Math.Max(h, 0.2);
            p.Rot = PadCluster.PackageRot(idx.Count, w, h, rot);
            p.Pads = idx.Count;
            n++;
        }
        if (n == 0)
        {
            Flash(Gv.NeedSelect);
            return;
        }
        SetAutoOriginFromSelected();
        RefreshCoordList();
        _board.InvalidateOverlay();
        Flash(Gv.PadCenterApplied + " " + n);
    }

    static bool IsTracePad(GraphicPad gp) =>
        string.Equals(gp.Kind, "path", StringComparison.OrdinalIgnoreCase);

    void SetAutoOriginFromSelected()
    {
        // YuHua 自动原点条件=选择的焊盘, 自动原点位置=左下, 设置原点坐标不跟随.
        var pads = new List<GraphicPad>();
        foreach (var gp in _board.GraphicPads)
        {
            if (gp.Selected)
                pads.Add(gp);
        }
        if (pads.Count > 0)
        {
            SetAutoOriginFromGraphicPads(pads);
            return;
        }
        double minX = 1e18, minY = 1e18;
        int n = 0;
        foreach (var p in _board.Parts)
        {
            if (!p.Selected)
                continue;
            _board.CadWorld(p, out double wx, out double wy);
            _board.CadBodySize(p, out double pw, out double ph);
            minX = Math.Min(minX, wx - Math.Abs(pw) / 2.0);
            minY = Math.Min(minY, wy - Math.Abs(ph) / 2.0);
            n++;
        }
        if (n == 0)
            return;
        _cadOx = minX;
        _cadOy = minY;
        LayoutStatusBar();
    }

    void SetAutoOriginFromGraphicPads(IList<GraphicPad> pads)
    {
        double minX = 1e18, minY = 1e18;
        int n = 0;
        foreach (var gp in pads)
        {
            _board.PadWorldExtent(gp, out double left, out double bottom, out _, out _);
            minX = Math.Min(minX, left);
            minY = Math.Min(minY, bottom);
            n++;
        }
        if (n == 0)
            return;
        _cadOx = minX;
        _cadOy = minY;
        LayoutStatusBar();
    }

    void DeleteSelParts()
    {
        int n = _board.DeleteSelectedParts();
        if (n == 0)
        {
            Flash(Gv.NeedSelect);
            return;
        }
        RefreshCoordList();
        SyncCoordLayerRow();
        Flash(Gv.DeletedComp + " " + n);
    }

    void KeepSelParts()
    {
        int n = _board.KeepSelectedParts();
        if (n == 0)
        {
            Flash(Gv.NeedSelect);
            return;
        }
        if (TrySelectionBounds(out double xmin, out double ymin, out double xmax, out double ymax))
        {
            _board.SetCropWorld(xmin, ymin, xmax, ymax);
            _board.FilterPadsToCrop();
            WriteViewSidecars();
        }
        RefreshCoordList();
        SyncCoordLayerRow();
        Flash(Gv.KeepPanelDone);
    }

    void CropLayers()
    {
        if (!TryCropBounds(out double xmin, out double ymin, out double xmax, out double ymax))
        {
            Flash(Gv.NeedBoxOrSel);
            return;
        }
        _board.SetCropWorld(xmin - 0.4, ymin - 0.4, xmax + 0.4, ymax + 0.4);
        _board.FilterPadsToCrop();
        WriteViewSidecars();
        Flash(Gv.CropDone);
    }

    void PanelToWholeBoard()
    {
        int kept = _board.KeepSelectedParts();
        if (!TryCropBounds(out double xmin, out double ymin, out double xmax, out double ymax))
        {
            Flash(kept > 0 ? Gv.KeepPanelDone : Gv.NeedBoxOrSel);
            return;
        }
        _board.SetCropWorld(xmin - 0.4, ymin - 0.4, xmax + 0.4, ymax + 0.4);
        _board.FilterPadsToCrop();
        SetAutoOriginFromSelected();
        WriteViewSidecars();
        RefreshCoordList();
        SyncCoordLayerRow();
        Flash(Gv.PanelBoardDone);
    }

    bool TryCropBounds(out double xmin, out double ymin, out double xmax, out double ymax)
    {
        if (TrySelectionBounds(out xmin, out ymin, out xmax, out ymax))
            return true;
        if (_board.HasLastMarquee)
        {
            var mm = _board.LastMarqueeMm;
            xmin = mm.Left;
            ymin = mm.Top;
            xmax = mm.Right;
            ymax = mm.Bottom;
            return xmax - xmin > 0.2 && ymax - ymin > 0.2;
        }
        xmin = ymin = xmax = ymax = 0;
        return false;
    }

    bool TrySelectionBounds(out double xmin, out double ymin, out double xmax, out double ymax)
    {
        xmin = ymin = 1e18;
        xmax = ymax = -1e18;
        int n = 0;
        foreach (var p in _board.Parts)
        {
            if (!p.Selected)
                continue;
            _board.CadWorld(p, out double wx, out double wy);
            _board.CadBodySize(p, out double pw, out double ph);
            xmin = Math.Min(xmin, wx - Math.Abs(pw) / 2.0);
            ymin = Math.Min(ymin, wy - Math.Abs(ph) / 2.0);
            xmax = Math.Max(xmax, wx + Math.Abs(pw) / 2.0);
            ymax = Math.Max(ymax, wy + Math.Abs(ph) / 2.0);
            n++;
        }
        foreach (var gp in _board.GraphicPads)
        {
            if (!gp.Selected)
                continue;
            _board.PadWorldExtent(gp, out double left, out double bottom, out double right, out double top);
            xmin = Math.Min(xmin, left);
            ymin = Math.Min(ymin, bottom);
            xmax = Math.Max(xmax, right);
            ymax = Math.Max(ymax, top);
            n++;
        }
        return n > 0 && xmax - xmin > 0.05 && ymax - ymin > 0.05;
    }

    string SelectedLayerKey()
    {
        if (_layers.SelectedItems.Count > 0)
            return LayerKey(_layers.SelectedItems[0]);
        return "";
    }

    bool RequireLayer(out string name)
    {
        name = SelectedLayerKey();
        if (string.IsNullOrEmpty(name) || IsCoordLayerName(name))
        {
            Flash(Gv.NeedLayer);
            return false;
        }
        return true;
    }

    void SetLayerPolarity(bool positive)
    {
        if (!RequireLayer(out string name))
            return;
        var xf = _board.LayerXformOf(name);
        xf.Positive = positive;
        _board.TouchLayerXform(name);
        WriteViewSidecars();
        Flash(positive ? Gv.LayerPositive : Gv.LayerNegative);
    }

    void ToggleLayerMirror(bool x)
    {
        if (!RequireLayer(out string name))
            return;
        var xf = _board.LayerXformOf(name);
        if (x)
            xf.FlipX = !xf.FlipX;
        else
            xf.FlipY = !xf.FlipY;
        _board.TouchLayerXform(name);
        WriteViewSidecars();
        Flash(x ? Gv.MirrorX : Gv.MirrorY);
    }

    void RotateSelectedLayer(double deg)
    {
        string name = SelectedLayerKey();
        if (string.IsNullOrEmpty(name) || IsCoordLayerName(name))
            name = _board.GraphicLayer ?? "";
        if (string.IsNullOrEmpty(name) || IsCoordLayerName(name))
        {
            Flash(Gv.NeedLayer);
            return;
        }
        var xf = _board.LayerXformOf(name);
        if (Math.Abs(deg - 180) < 0.1 && Math.Abs(xf.Angle) < 1e-9)
            xf.Rot180 = !xf.Rot180;
        else
        {
            xf.Angle = (xf.Angle + deg) % 360.0;
            if (xf.Angle < 0)
                xf.Angle += 360.0;
        }
        _board.TouchLayerXform(name);
        WriteViewSidecars();
        Flash(Math.Abs(deg - 180) < 0.1 ? Gv.Rot180 : Gv.Rot90);
    }

    void NudgeSelectedLayer()
    {
        if (!RequireLayer(out string name))
            return;
        using var dlg = new NudgeForm();
        if (dlg.ShowDialog(this) != DialogResult.OK)
            return;
        NudgeLayer(name, dlg.Dx, dlg.Dy);
    }

    void NudgeLayer(string name, double dx, double dy)
    {
        if (string.IsNullOrEmpty(name) || IsCoordLayerName(name))
            return;
        var xf = _board.LayerXformOf(name);
        xf.OffX += dx;
        xf.OffY += dy;
        _board.TouchLayerXform(name);
        WriteViewSidecars();
        Flash(Gv.NudgeDone + string.Format(CultureInfo.InvariantCulture, " ({0:0.###},{1:0.###})", xf.OffX, xf.OffY));
    }

    void WriteViewSidecars()
    {
        if (string.IsNullOrEmpty(_previewPng))
            return;
        try
        {
            var sb = new StringBuilder();
            foreach (var pair in _board.LayerXforms())
            {
                var xf = pair.Value;
                sb.AppendFormat(
                    CultureInfo.InvariantCulture,
                    "{0}\t{1}\t{2}\t{3}\t{4}\t{5}\t{6}\t{7}\n",
                    pair.Key,
                    xf.Positive ? 1 : 0,
                    xf.FlipX ? 1 : 0,
                    xf.FlipY ? 1 : 0,
                    xf.Rot180 ? 1 : 0,
                    xf.Angle,
                    xf.OffX,
                    xf.OffY);
            }
            File.WriteAllText(Path.ChangeExtension(_previewPng!, ".xform"), sb.ToString(), Encoding.UTF8);
            if (_board.HasCrop)
            {
                File.WriteAllText(
                    Path.ChangeExtension(_previewPng!, ".crop"),
                    string.Format(
                        CultureInfo.InvariantCulture,
                        "{0},{1},{2},{3}\n",
                        _board.CropMinX,
                        _board.CropMinY,
                        _board.CropMaxX,
                        _board.CropMaxY),
                    Encoding.UTF8);
            }
            else
            {
                string crop = Path.ChangeExtension(_previewPng!, ".crop");
                if (File.Exists(crop))
                    File.Delete(crop);
            }
        }
        catch (IOException)
        {
        }
        catch (UnauthorizedAccessException)
        {
        }
    }

    void OpenOcrForm()
    {
        if (_board.Parts.Count == 0)
        {
            Flash(Gv.NeedExtract);
            return;
        }
        EnsureSilkLayerVisible();
        ApplyCoordLayerVisible(true);
        using var dlg = new OcrForm(_board, StartSilkOcr);
        dlg.BeginOcr();
        dlg.ShowDialog(this);
        RefreshCoordList();
        _board.InvalidateOverlay();
    }

    bool StartSilkOcr(Action<string>? progress, Action? done)
    {
        if (_board.Parts.Count == 0)
        {
            Flash(Gv.NeedExtract);
            return false;
        }
        if (string.IsNullOrEmpty(_source))
        {
            Flash(Gv.NoGerber);
            return false;
        }
        if (_busy)
        {
            Flash(Gv.Recognizing + "（请稍候）");
            return false;
        }
        string plc = Path.Combine(Path.GetTempPath(), "gerber-ocr-export.plc");
        WritePartsPlc(plc);
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-extract.plc");
        var sb = new StringBuilder("-m gerber_ocr silk-ocr --plc ");
        sb.Append(Q(plc)).Append(" -o ").Append(Q(outp)).Append(PreviewCacheArg());
        string gerber = SilkOcrGerberPath();
        if (!string.IsNullOrEmpty(gerber) && (File.Exists(gerber) || Directory.Exists(gerber)))
            sb.Append(" --gerber ").Append(Q(gerber));
        progress?.Invoke(Gv.Recognizing);
        StartPython(sb.ToString(), Gv.Recognizing, () =>
        {
            if (File.Exists(outp))
                ApplyPlcLive(outp);
            _board.ShowLabels = true;
            RefreshCoordList();
            PresentCoordOcrStatus();
        }, live: msg =>
        {
            if (string.IsNullOrEmpty(msg) || !msg.StartsWith("stage=ocr", StringComparison.Ordinal))
                return;
            if (File.Exists(outp))
                ApplyPlcLive(outp);
            _board.ShowLabels = true;
            RefreshCoordList();
            string rest = msg.Substring("stage=".Length);
            int colon = rest.IndexOf(':');
            string label = colon > 0 ? rest.Substring(colon + 1) : "";
            PresentCoordOcrLive(label);
            progress?.Invoke(string.IsNullOrEmpty(label) ? Gv.Recognizing : label);
        }, finished: done);
        return true;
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
            var swatch = new Rectangle(e.Bounds.X + 18, e.Bounds.Y + 4, 12, 12);
            using (var sw = new SolidBrush(LayerSwatchColor(e.Item)))
                e.Graphics.FillRectangle(sw, swatch);
            e.Graphics.DrawRectangle(pen, swatch);
            var textBounds = new Rectangle(e.Bounds.X + 34, e.Bounds.Y, Math.Max(8, e.Bounds.Width - 34), e.Bounds.Height);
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

    Color LayerSwatchColor(ListViewItem it)
    {
        string key = LayerKey(it);
        if (IsCoordLayerName(key))
            return Color.Red;
        if (_layerColor.TryGetValue(key, out Color named))
            return named;
        if (_board.TryGerberLayerRgb(key, out int r, out int g, out int b))
            return Color.FromArgb(r, g, b);
        return Color.White;
    }

    static bool TryParseHtmlColor(string s, out Color color)
    {
        color = Color.White;
        if (string.IsNullOrEmpty(s))
            return false;
        s = s.Trim();
        if (s.Length != 7 || s[0] != '#')
            return false;
        if (!int.TryParse(s.Substring(1), NumberStyles.HexNumber, CultureInfo.InvariantCulture, out int rgb))
            return false;
        color = Color.FromArgb((rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255);
        return true;
    }

    void OnLayerMouseClick(object? sender, MouseEventArgs e)
    {
        if (e.Button != MouseButtons.Left) return;
        var hit = _layers.HitTest(e.Location);
        if (hit.Item == null) return;
        if (e.X > hit.Item.Bounds.Left + LayerVisHit) return;
        ToggleLayerVisible(hit.Item);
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
        if (!on)
            _board.ShowLabels = false;
        SyncCoordLayerRow();
        if (_board.IsHandleCreated)
            _board.Invalidate();
    }

    void ResetCadOverlay()
    {
        _cadOx = 0;
        _cadOy = 0;
        _board.ResetCadOverlay();
        SyncCadOverlay();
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

    static void MergePlcInto(BoardPart dst, BoardPart src)
    {
        dst.Refdes = src.Refdes;
        dst.X = src.X;
        dst.Y = src.Y;
        dst.Rot = src.Rot;
        dst.W = src.W;
        dst.H = src.H;
        dst.Pads = src.Pads;
        dst.Score = src.Score;
        dst.Match = src.Match;
        dst.Ocr = src.Ocr;
        dst.Part = src.Part;
        dst.Lib = src.Lib;
        dst.Mat = src.Mat;
        dst.PadsXy = src.PadsXy;
        dst.Station = src.Station;
        dst.Fid = src.Fid;
        dst.Bad = src.Bad;
        dst.Extra = src.Extra;
    }

    static BoardPart? ParsePlcLine(string raw)
    {
        if (raw.Length == 0 || raw.StartsWith("refdes", StringComparison.Ordinal))
            return null;
        var c = raw.Split('\t');
        if (c.Length < 7)
            return null;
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
        return p;
    }

    static List<BoardPart> ReadPlcParts(string path)
    {
        var rows = new List<BoardPart>();
        if (!File.Exists(path))
            return rows;
        foreach (var raw in File.ReadAllLines(path, Encoding.UTF8))
        {
            var p = ParsePlcLine(raw);
            if (p != null)
                rows.Add(p);
        }
        return rows;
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
        foreach (var p in ReadPlcParts(path))
            _board.Parts.Add(p);
        RefreshCoordList();
        SyncCoordLayerRow();
    }

    void ApplyPlcLive(string path)
    {
        var rows = ReadPlcParts(path);
        if (rows.Count == 0)
            return;
        if (_board.Parts.Count != rows.Count)
        {
            _board.Parts.Clear();
            foreach (var p in rows)
                _board.Parts.Add(p);
            SyncCoordList(fitIfEmpty: _coords.Items.Count == 0);
            SyncCoordLayerRow();
            _board.InvalidateOverlay();
            return;
        }
        for (int i = 0; i < rows.Count; i++)
            MergePlcInto(_board.Parts[i], rows[i]);
        PatchCoordList();
        SyncCoordLayerRow();
        _board.InvalidateOverlay();
    }

    static void SetCoordSub(ListViewItem item, int i, string t)
    {
        if (i == 0)
        {
            if (item.Text != t)
                item.Text = t;
            return;
        }
        while (item.SubItems.Count <= i)
            item.SubItems.Add("");
        if (item.SubItems[i].Text != t)
            item.SubItems[i].Text = t;
    }

    struct CoordRow
    {
        public int PartIndex;
        public string Refdes;
        public string X;
        public string Y;
        public string Rot;
        public string Layer;
        public bool Selected;
    }

    void PatchCoordList() => SyncCoordList(fitIfEmpty: false);

    void RefreshCoordList() => SyncCoordList(fitIfEmpty: true);

    ListViewItem MakeCoordItem(CoordRow row)
    {
        var item = new ListViewItem(new[]
        {
            row.Refdes, row.X, row.Y, row.Rot, row.Layer,
        });
        item.Tag = row.PartIndex;
        item.Selected = row.Selected;
        return item;
    }

    void ApplyCoordRow(ListViewItem item, CoordRow row)
    {
        item.Tag = row.PartIndex;
        SetCoordSub(item, 0, row.Refdes);
        SetCoordSub(item, 1, row.X);
        SetCoordSub(item, 2, row.Y);
        SetCoordSub(item, 3, row.Rot);
        SetCoordSub(item, 4, row.Layer);
        if (item.Selected != row.Selected)
            item.Selected = row.Selected;
    }

    void SyncCoordList(bool fitIfEmpty)
    {
        var want = new List<CoordRow>();
        for (int i = 0; i < _board.Parts.Count; i++)
        {
            var p = _board.Parts[i];
            if (!PassesCoordSide(p))
                continue;
            _board.CadWorld(p, out double wx, out double wy);
            want.Add(new CoordRow
            {
                PartIndex = i,
                Refdes = p.Refdes,
                // YuHua CadList: GerberNetCenterCoordinates(..., 是否以坐标原点获取=false).
                // 设置原点坐标不跟随=true — auto-origin only moves the HUD 相对基准,
                // not CoordinateX/Y. Subtracting boxed-pad LL made a 0.8mm pad
                // list as (0.400, 0.400) instead of BoundingBox.ToCenter.
                X = FormatPpNum(wx),
                Y = FormatPpNum(wy),
                Rot = FormatPpNum(p.Rot),
                Layer = CoordLayerText(p),
                Selected = p.Selected,
            });
        }
        bool firstFill = _coords.Items.Count == 0 && want.Count > 0;
        bool countChange = _coords.Items.Count != want.Count;
        var scroll = (!firstFill && _coords.Items.Count > 0)
            ? UiChrome.CaptureListScroll(_coords)
            : default;
        _coordSync = true;
        if (countChange)
            UiChrome.SetListRedraw(_coords, false);
        try
        {
            int n = want.Count;
            int keep = Math.Min(n, _coords.Items.Count);
            for (int row = 0; row < keep; row++)
                ApplyCoordRow(_coords.Items[row], want[row]);
            for (int row = keep; row < n; row++)
                _coords.Items.Add(MakeCoordItem(want[row]));
            for (int row = _coords.Items.Count - 1; row >= n; row--)
                _coords.Items.RemoveAt(row);
            if (firstFill && fitIfEmpty)
            {
                FitListColumns(_coords, checkboxPad: false);
                GrowPanesToContent();
            }
            else if (!firstFill)
            {
                EnsureColumnFits(_coords, 0, checkboxPad: false);
                EnsureColumnFits(_coords, 4, checkboxPad: false);
            }
        }
        finally
        {
            if (countChange)
                UiChrome.SetListRedraw(_coords, true);
            _coordSync = false;
        }
        if (countChange && scroll.Valid)
            UiChrome.RestoreListScroll(_coords, scroll);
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
                if (pts.Count >= 3)
                {
                    gp.Pts = pts.ToArray();
                    // YuHua GerberNet.BoundingBox.ToCenter(), not D03 flash XY.
                    BoardPanel.PadLocalCenter(gp, out gp.X, out gp.Y);
                }
            }
            if (c.Length > 6) gp.Kind = c[6];
            if (IsTracePad(gp))
                continue;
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
            _board.RebuildLiveVectorFrame();
            return;
        }
        if (string.IsNullOrEmpty(_previewPng) || !File.Exists(_previewPng) || !_board.HasContent)
            return;
        if (!_board.AllowPreviewPng)
            return;
        if (_tileBusy)
        {
            _aaPending = true;
            return;
        }
        if (!_board.VisibleWorld(out double xmin, out double ymin, out double xmax, out double ymax, out Size dest))
            return;
        if (!fast && _board.AaCameraLive(dest))
            return;
        double z = _board.Scale;
        double vcx = _board.Vcx;
        double vcy = _board.Vcy;
        int epoch = _jobEpoch;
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
                if (epoch != _jobEpoch || string.IsNullOrEmpty(_previewPng))
                    return;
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
        if (_split.Height > 280)
            SafeSplitterDistance(_split, Math.Max(160, _split.Height - 220));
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

    void CopyCoords()
    {
        var sb = new StringBuilder();
        foreach (var p in _board.Parts)
        {
            _board.CadWorld(p, out double cx, out double cy);
            sb.AppendLine(string.Format(CultureInfo.InvariantCulture,
                "{0}\t{1}\t{2}\t{3}\t{4}",
                p.Refdes, FormatPpNum(cx), FormatPpNum(cy), FormatPpNum(p.Rot), CoordLayerText(p)));
        }
        Clipboard.SetText(sb.ToString());
        Flash(Gv.CopiedClip);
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
        _board.AllowPreviewPng = AnyGerberLayerVisible();
        if (_board.HasGerberPrims || !_board.AllowPreviewPng)
            _board.InvalidateVectorFrame();
        Flash(on ? Gv.LayerShown : Gv.LayerHidden);
        SyncGraphicLayer();
    }

    bool AnyGerberLayerVisible()
    {
        foreach (ListViewItem it in _layers.Items)
        {
            if (IsCoordLayerName(LayerKey(it)))
                continue;
            if ((it.Tag as string) != "0")
                return true;
        }
        return false;
    }

    void RunExport(bool pdfOnly)
    {
        if (string.IsNullOrEmpty(_source) && _board.Parts.Count == 0)
        {
            _meta.Text = "请先导入 Gerber";
            return;
        }
        if (_board.Parts.Count == 0)
        {
            _meta.Text = Gv.NeedExtract;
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
            after: () => { _meta.Text = pdfOnly ? "已写出位号图 PDF" : "已导出 CSV / Excel / 位号图 PDF"; });
    }

    void OnLayerDoubleClick(object? sender, MouseEventArgs e)
    {
        var hit = _layers.HitTest(e.Location);
        if (hit.Item == null) return;
        if (e.X <= hit.Item.Bounds.Left + LayerVisHit) return;
        _layers.SelectedIndices.Clear();
        hit.Item.Selected = true;
        SyncGraphicLayer();
    }

    protected override bool ProcessCmdKey(ref Message msg, Keys keyData)
    {
        if (keyData == (Keys.C | Keys.Control))
        {
            CopyCoords();
            return true;
        }
        if (keyData == Keys.Delete && !_coords.Focused && !_layers.Focused)
        {
            DeleteSelParts();
            return true;
        }
        if (_layers.Focused)
        {
            double step = 0.1;
            if ((keyData & Keys.Control) == Keys.Control)
                step = 1.0;
            else if ((keyData & Keys.Shift) == Keys.Shift)
                step = 0.01;
            Keys k = keyData & Keys.KeyCode;
            if (k == Keys.Left)
            {
                if (RequireLayer(out string name))
                    NudgeLayer(name, -step, 0);
                return true;
            }
            if (k == Keys.Right)
            {
                if (RequireLayer(out string name))
                    NudgeLayer(name, step, 0);
                return true;
            }
            if (k == Keys.Up)
            {
                if (RequireLayer(out string name))
                    NudgeLayer(name, 0, step);
                return true;
            }
            if (k == Keys.Down)
            {
                if (RequireLayer(out string name))
                    NudgeLayer(name, 0, -step);
                return true;
            }
        }
        return base.ProcessCmdKey(ref msg, keyData);
    }
}


sealed class ExportSideForm : Form
{
    public string Side { get; private set; } = "";

    public ExportSideForm()
    {
        Text = "导出";
        UiChrome.ApplyFont(this);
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

sealed class NudgeForm : Form
{
    public double Dx { get; private set; }
    public double Dy { get; private set; }

    public NudgeForm()
    {
        Text = Gv.NudgeTitle;
        UiChrome.ApplyFont(this);
        FormBorderStyle = FormBorderStyle.FixedDialog;
        StartPosition = FormStartPosition.CenterParent;
        MinimizeBox = false;
        MaximizeBox = false;
        ShowInTaskbar = false;
        Width = 320;
        Height = 170;
        BackColor = UiChrome.Bar;
        ForeColor = UiChrome.Text;
        var lx = new Label { Text = "X (mm)", Left = 16, Top = 18, AutoSize = true, ForeColor = UiChrome.Text };
        var ly = new Label { Text = "Y (mm)", Left = 16, Top = 50, AutoSize = true, ForeColor = UiChrome.Text };
        var tx = new TextBox { Left = 90, Top = 14, Width = 180, Text = "0.1" };
        var ty = new TextBox { Left = 90, Top = 46, Width = 180, Text = "0" };
        var ok = new Button
        {
            Text = "确定",
            Left = 90,
            Top = 90,
            Width = 80,
            Height = 28,
            FlatStyle = FlatStyle.Flat,
            BackColor = UiChrome.FlatBtn,
            ForeColor = Color.White,
        };
        ok.FlatAppearance.BorderColor = UiChrome.Border;
        ok.Click += (_, _) =>
        {
            if (!double.TryParse(tx.Text.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out double dx))
                dx = 0;
            if (!double.TryParse(ty.Text.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out double dy))
                dy = 0;
            Dx = dx;
            Dy = dy;
            DialogResult = DialogResult.OK;
            Close();
        };
        var cancel = new Button
        {
            Text = "取消",
            Left = 190,
            Top = 90,
            Width = 80,
            Height = 28,
            FlatStyle = FlatStyle.Flat,
            BackColor = UiChrome.FlatBtn,
            ForeColor = Color.White,
            DialogResult = DialogResult.Cancel,
        };
        cancel.FlatAppearance.BorderColor = UiChrome.Border;
        Controls.Add(lx);
        Controls.Add(ly);
        Controls.Add(tx);
        Controls.Add(ty);
        Controls.Add(ok);
        Controls.Add(cancel);
        AcceptButton = ok;
        CancelButton = cancel;
    }
}
