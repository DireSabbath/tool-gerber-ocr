using System;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

sealed class MainForm : Form
{
    public const string AppTitle = "Gerber 位号识别";

    readonly Args _args;
    readonly BoardPanel _board = new();
    readonly StatusStrip _status = new();
    readonly ToolStripStatusLabel _rel = new();
    readonly ToolStripStatusLabel _meta = new();
    readonly ListView _layers = new();
    readonly Label _coord = new();
    double _ppm = 7.086614173228346;
    double[] _origin = new double[] { 0, 0, 1, 1 };

    public MainForm(Args args)
    {
        _args = args;
        Text = AppTitle;
        Width = 1280;
        Height = 800;
        MinimumSize = new Size(960, 600);
        BackColor = Color.Black;
        StartPosition = FormStartPosition.CenterScreen;
        KeyPreview = true;

        var toolbar = BuildToolbar();
        toolbar.Dock = DockStyle.Top;

        var move = BuildMoveEntry();
        move.Dock = DockStyle.Top;

        _status.SizingGrip = false;
        _status.BackColor = Color.FromArgb(17, 17, 17);
        _rel.ForeColor = Color.FromArgb(221, 221, 221);
        _rel.Text = "相对坐标: (0.000, 0.000) [基准（0.000,0.000）]";
        _meta.ForeColor = Color.FromArgb(200, 200, 200);
        _meta.Spring = true;
        _meta.TextAlign = ContentAlignment.MiddleRight;
        _meta.Text = "元件定位0/0:库号码[]物料编码[]规格型号[]角度[] [焊盘]基准角[]放置角[]";
        _status.Items.Add(_rel);
        _status.Items.Add(_meta);

        _layers.View = View.Details;
        _layers.FullRowSelect = true;
        _layers.HeaderStyle = ColumnHeaderStyle.Nonclickable;
        _layers.Columns.Add("图层", 180);
        _layers.Columns.Add("数量", 70);
        _layers.Dock = DockStyle.Fill;
        _layers.BackColor = Color.FromArgb(28, 28, 28);
        _layers.ForeColor = Color.White;

        var left = new Panel { Dock = DockStyle.Left, Width = 220, BackColor = Color.FromArgb(28, 28, 28) };
        var layerCap = new Label
        {
            Text = "图层",
            ForeColor = Color.White,
            Dock = DockStyle.Top,
            Height = 24,
            TextAlign = ContentAlignment.MiddleLeft,
        };
        left.Controls.Add(_layers);
        left.Controls.Add(layerCap);

        _coord.ForeColor = Color.FromArgb(242, 225, 74);
        _coord.BackColor = Color.Black;
        _coord.AutoSize = true;
        _coord.Location = new Point(8, 8);
        _coord.Text = "(0.00, 0.00)";
        _coord.Font = new Font(FontFamily.GenericMonospace, 10f);

        var canvasHost = new Panel { Dock = DockStyle.Fill, BackColor = Color.Black };
        canvasHost.Controls.Add(_board);
        canvasHost.Controls.Add(_coord);
        _coord.BringToFront();

        var split = new SplitContainer
        {
            Dock = DockStyle.Fill,
            SplitterWidth = 4,
            BackColor = Color.FromArgb(40, 40, 40),
        };
        split.Panel1.Controls.Add(left);
        split.Panel2.Controls.Add(canvasHost);
        split.SplitterDistance = 220;

        Controls.Add(split);
        Controls.Add(move);
        Controls.Add(toolbar);
        Controls.Add(_status);
        _status.Dock = DockStyle.Bottom;

        _board.CrossMoved += OnCross;
        AllowDrop = true;
        DragEnter += (_, e) =>
        {
            if (e.Data?.GetDataPresent(DataFormats.FileDrop) == true)
                e.Effect = DragDropEffects.Copy;
        };
        DragDrop += OnDrop;
        Shown += (_, _) => Autoload();
    }

    ToolStrip BuildToolbar()
    {
        var bar = new ToolStrip { GripStyle = ToolStripGripStyle.Hidden, BackColor = Color.FromArgb(28, 28, 28) };
        bar.Items.Add(Btn("打开文件", Color.FromArgb(58, 110, 165), OpenGerber));
        bar.Items.Add(Btn("清空图层", Color.FromArgb(196, 106, 43), () => { _board.SetBoard(null); _layers.Items.Clear(); }));
        bar.Items.Add(Btn("合并", Color.FromArgb(58, 138, 74), () => { }));
        bar.Items.Add(Btn("PDF", Color.FromArgb(138, 74, 138), () => { }));
        bar.Items.Add(Btn("存档", Color.FromArgb(42, 106, 154), () => { }));
        bar.Items.Add(Btn("读档", Color.FromArgb(42, 106, 106), () => { }));
        bar.Items.Add(Btn("抓坐标", Color.FromArgb(106, 74, 42), () => { }));
        bar.Items.Add(Btn("识别", Color.FromArgb(74, 106, 42), () => { }));
        bar.Items.Add(Btn("导出", Color.FromArgb(90, 74, 106), () => { }));
        return bar;
    }

    static ToolStripButton Btn(string text, Color bg, Action click)
    {
        var b = new ToolStripButton(text) { DisplayStyle = ToolStripItemDisplayStyle.Text, BackColor = bg, ForeColor = Color.White };
        b.Click += (_, _) => click();
        return b;
    }

    Panel BuildMoveEntry()
    {
        var row = new FlowLayoutPanel
        {
            AutoSize = true,
            BackColor = Color.FromArgb(28, 28, 28),
            Padding = new Padding(6, 2, 6, 2),
            WrapContents = true,
        };
        void addLbl(string t, Color c) => row.Controls.Add(new Label { Text = t, ForeColor = c, AutoSize = true, Margin = new Padding(4, 6, 4, 0) });
        addLbl("移动量", Color.FromArgb(242, 225, 74));
        foreach (var s in new[] { "0.010", "0.100", "1.000" })
            row.Controls.Add(new Button { Text = s, AutoSize = true });
        row.Controls.Add(new Button { Text = "90度R", AutoSize = true });
        addLbl("移动量 0.010 mm", Color.FromArgb(125, 255, 125));
        row.Controls.Add(new Button { Text = "跟随鼠标旋转", AutoSize = true });
        addLbl("进板方式", Color.FromArgb(242, 225, 74));
        foreach (var s in new[] { "0°", "90°", "180°", "270°" })
            row.Controls.Add(new Button { Text = s, AutoSize = true });
        addLbl("进板 0°", Color.FromArgb(125, 255, 125));
        return row;
    }

    void OnCross(Point p)
    {
        double x = _origin[0] + p.X / _ppm;
        double y = _origin[3] - p.Y / _ppm;
        _coord.Text = string.Format(CultureInfo.InvariantCulture, "({0:0.00}, {1:0.00})", x, y);
        _rel.Text = string.Format(
            CultureInfo.InvariantCulture,
            "相对坐标: ({0:0.000}, {1:0.000}) [基准（{2:0.000},{3:0.000}）]",
            x, y, _origin[0], _origin[1]);
    }

    void OnDrop(object? sender, DragEventArgs e)
    {
        if (e.Data?.GetData(DataFormats.FileDrop) is not string[] files || files.Length == 0)
            return;
        LoadPath(files[0]);
    }

    void OpenGerber()
    {
        using var dlg = new OpenFileDialog
        {
            Title = "打开文件",
            Filter = "RS274X 或 DXF 文件|*.gbx;*.gbr;*.gtl;*.gbl;*.gts;*.gbs;*.gto;*.gtp;*.dxf;*.*|所有文件|*.*",
            Multiselect = true,
        };
        if (dlg.ShowDialog(this) == DialogResult.OK)
            LoadPath(dlg.FileName);
    }

    void Autoload()
    {
        if (!string.IsNullOrWhiteSpace(_args.Image) && File.Exists(_args.Image))
        {
            LoadBitmap(_args.Image);
            return;
        }
        string root = _args.Samples ?? Directory.GetCurrentDirectory();
        foreach (var name in new[] { "DS2L02196A", "111", "灯板.gbx" })
        {
            string p = Path.Combine(root, name);
            if (File.Exists(p) || Directory.Exists(p))
            {
                LoadPath(p);
                return;
            }
        }
    }

    void LoadPath(string path)
    {
        string python = _args.Python ?? "python";
        string outPng = Path.Combine(Path.GetTempPath(), "gerber-ocr-preview.png");
        var psi = new ProcessStartInfo
        {
            FileName = python,
            UseShellExecute = false,
            RedirectStandardError = true,
            RedirectStandardOutput = true,
            CreateNoWindow = true,
        };
        psi.Arguments = string.Format(
            CultureInfo.InvariantCulture,
            "-m gerber_ocr preview \"{0}\" -o \"{1}\"",
            path.Replace("\"", "\\\""),
            outPng.Replace("\"", "\\\""));
        try
        {
            using var proc = Process.Start(psi);
            proc?.WaitForExit(120_000);
        }
        catch (Exception ex)
        {
            _rel.Text = "预览失败: " + ex.Message;
            return;
        }
        if (File.Exists(outPng))
            LoadBitmap(outPng);
        string metaPath = Path.ChangeExtension(outPng, ".meta");
        if (File.Exists(metaPath))
            ApplyMeta(File.ReadAllText(metaPath), path);
    }

    void ApplyMeta(string text, string fallbackName)
    {
        string layerName = fallbackName;
        foreach (var raw in text.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries))
        {
            int eq = raw.IndexOf('=');
            if (eq <= 0) continue;
            string key = raw.Substring(0, eq).Trim();
            string val = raw.Substring(eq + 1).Trim();
            if (key == "ppm")
                double.TryParse(val, NumberStyles.Float, CultureInfo.InvariantCulture, out _ppm);
            else if (key == "origin")
            {
                var parts = val.Split(',');
                if (parts.Length >= 4)
                {
                    _origin = new double[4];
                    for (int i = 0; i < 4; i++)
                        double.TryParse(parts[i], NumberStyles.Float, CultureInfo.InvariantCulture, out _origin[i]);
                }
            }
            else if (key == "layer_name")
                layerName = val;
        }
        _layers.Items.Clear();
        _layers.Items.Add(new ListViewItem(new[] { layerName, "" }));
    }

    void LoadBitmap(string path)
    {
        using var fs = File.OpenRead(path);
        using var tmp = new Bitmap(fs);
        _board.SetBoard(new Bitmap(tmp));
    }
}
