using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

sealed class ImportListForm : Form
{
    static readonly HashSet<string> SkipDirs = new(StringComparer.OrdinalIgnoreCase)
    {
        ".git", "__pycache__", ".pytest_cache", ".venv", "node_modules", ".cursor",
    };

    static readonly HashSet<string> Exts = new(StringComparer.OrdinalIgnoreCase)
    {
        ".gbr", ".ger", ".gbl", ".gtl", ".gto", ".gbo", ".gtp", ".gbp", ".pho",
        ".gts", ".gbs", ".gko", ".gbx", ".art", ".gm1", ".gd1", ".gml", ".dxf",
        ".dwg", ".kcjson", ".kc", ".drl", ".xln", ".exc", ".gbrjob", ".asc", ".plt", ".hpgl", ".hpg",
    };

    static readonly HashSet<string> NoExt = new(StringComparer.OrdinalIgnoreCase)
    {
        "to", "ts", "gto", "gbo", "gtl", "gbl", "gtp", "gbp", "gts", "gbs", "gko", "gm1", "pho", "art",
        "features", "features2", "matrix",
    };

    readonly TextBox _path = new();
    readonly ListBox _list = new();
    readonly TextBox _fileName = new();
    readonly TextBox _fontPtBox = new() { Text = "9", Width = 80 };
    readonly TextBox _refPtBox = new() { Text = "9", Width = 80 };
    readonly TextBox _dpiBox = new() { Text = "180", Width = 80 };

    public string? SelectedPath { get; private set; }
    public string[] SelectedPaths { get; private set; } = Array.Empty<string>();
    public int PreviewDpi { get; private set; }
    public float FontPt { get; private set; }

    public ImportListForm(string start)
    {
        Text = Gv.FileImport;
        Width = 760;
        Height = 480;
        MinimumSize = new Size(640, 400);
        StartPosition = FormStartPosition.CenterParent;
        Padding = new Padding(6);

        _list.Dock = DockStyle.Fill;
        _list.SelectionMode = SelectionMode.MultiExtended;
        _list.HorizontalScrollbar = true;
        _list.IntegralHeight = false;
        _list.Font = new Font(FontFamily.GenericMonospace, 9f);
        _list.DoubleClick += (_, _) => TryAccept();
        _list.KeyDown += (_, e) =>
        {
            if (e.KeyCode == Keys.Enter)
            {
                TryAccept();
                e.Handled = true;
            }
        };
        _list.SelectedIndexChanged += (_, _) => SyncFileName();

        _path.Dock = DockStyle.Fill;
        _path.KeyDown += (_, e) =>
        {
            if (e.KeyCode == Keys.Enter)
            {
                LoadDir(_path.Text);
                e.Handled = true;
            }
        };

        var look = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 3,
            RowCount = 1,
            Margin = new Padding(0),
        };
        look.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        look.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
        look.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        var lookLbl = new Label
        {
            Text = Gv.LookIn,
            AutoSize = true,
            Anchor = AnchorStyles.Left,
            TextAlign = ContentAlignment.MiddleLeft,
        };
        var browse = new Button { Text = Gv.Browse, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink };
        browse.Click += (_, _) => BrowseFolder();
        look.Controls.Add(lookLbl, 0, 0);
        look.Controls.Add(_path, 1, 0);
        look.Controls.Add(browse, 2, 0);

        var left = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 2 };
        left.RowStyles.Add(new RowStyle(SizeType.Absolute, 32f));
        left.RowStyles.Add(new RowStyle(SizeType.Percent, 100f));
        left.Controls.Add(look, 0, 0);
        left.Controls.Add(_list, 0, 1);

        var right = new Panel
        {
            Dock = DockStyle.Fill,
            Width = 210,
            BackColor = Color.FromArgb(243, 243, 243),
            Padding = new Padding(8, 6, 8, 6),
        };
        var opts = new Label { Text = Gv.ProcessOpts, AutoSize = true, BackColor = Color.FromArgb(243, 243, 243) };
        var import = new Button { Text = Gv.ImportGerber, Width = 160, Height = 28 };
        import.Click += (_, _) => TryAccept();
        var fontLbl = new Label { Text = Gv.FontSize, AutoSize = true, BackColor = Color.FromArgb(243, 243, 243) };
        var refLbl = new Label { Text = Gv.RefSize, AutoSize = true, BackColor = Color.FromArgb(243, 243, 243) };
        var dpiLbl = new Label { Text = Gv.PreviewDpi, AutoSize = true, BackColor = Color.FromArgb(243, 243, 243) };
        var stack = new FlowLayoutPanel
        {
            Dock = DockStyle.Fill,
            FlowDirection = FlowDirection.TopDown,
            WrapContents = false,
            BackColor = Color.FromArgb(243, 243, 243),
        };
        stack.Controls.Add(opts);
        stack.Controls.Add(import);
        stack.Controls.Add(fontLbl);
        stack.Controls.Add(_fontPtBox);
        stack.Controls.Add(refLbl);
        stack.Controls.Add(_refPtBox);
        stack.Controls.Add(dpiLbl);
        stack.Controls.Add(_dpiBox);
        right.Controls.Add(stack);

        var body = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 2, RowCount = 1 };
        body.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
        body.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 210f));
        body.Controls.Add(left, 0, 0);
        body.Controls.Add(right, 1, 0);

        var bot = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 5,
            RowCount = 1,
            Margin = new Padding(0),
        };
        bot.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        bot.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
        bot.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        bot.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        bot.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        var nameLbl = new Label
        {
            Text = Gv.FileNameN,
            AutoSize = true,
            Anchor = AnchorStyles.Left,
            TextAlign = ContentAlignment.MiddleLeft,
        };
        _fileName.Dock = DockStyle.Fill;
        var typeLbl = new Label
        {
            Text = Gv.Rs274 + " (*.*)",
            AutoSize = true,
            Anchor = AnchorStyles.Left,
            TextAlign = ContentAlignment.MiddleLeft,
        };
        var open = new Button { Text = Gv.OpenO, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink };
        var cancel = new Button { Text = Gv.DlgCancel, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, DialogResult = DialogResult.Cancel };
        open.Click += (_, _) => TryAccept();
        bot.Controls.Add(nameLbl, 0, 0);
        bot.Controls.Add(_fileName, 1, 0);
        bot.Controls.Add(typeLbl, 2, 0);
        bot.Controls.Add(open, 3, 0);
        bot.Controls.Add(cancel, 4, 0);

        var root = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 2 };
        root.RowStyles.Add(new RowStyle(SizeType.Percent, 100f));
        root.RowStyles.Add(new RowStyle(SizeType.Absolute, 40f));
        root.Controls.Add(body, 0, 0);
        root.Controls.Add(bot, 0, 1);

        Controls.Add(root);
        AcceptButton = open;
        CancelButton = cancel;
        LoadDir(Directory.Exists(start) ? start : Directory.GetCurrentDirectory());
    }

    void BrowseFolder()
    {
        using var dlg = new FolderBrowserDialog
        {
            Description = Gv.LookIn,
            SelectedPath = Directory.Exists(_path.Text) ? _path.Text : Directory.GetCurrentDirectory(),
        };
        if (dlg.ShowDialog(this) == DialogResult.OK && Directory.Exists(dlg.SelectedPath))
            LoadDir(dlg.SelectedPath);
    }

    void LoadDir(string folder)
    {
        if (!Directory.Exists(folder)) return;
        folder = Path.GetFullPath(folder);
        _path.Text = folder;
        _list.Items.Clear();
        _list.Items.Add("..");
        try
        {
            foreach (var d in Directory.GetDirectories(folder).Select(Path.GetFileName).Where(n => n != null && !n.StartsWith(".") && !SkipDirs.Contains(n!)).OrderBy(n => n, StringComparer.OrdinalIgnoreCase))
                _list.Items.Add("[DIR] " + d);
            foreach (var f in Directory.GetFiles(folder).Select(Path.GetFileName).Where(KeepFile).OrderBy(n => n, StringComparer.OrdinalIgnoreCase))
                _list.Items.Add(f);
        }
        catch (IOException)
        {
        }
        SyncFileName();
    }

    static bool KeepFile(string? name)
    {
        if (string.IsNullOrEmpty(name) || name!.StartsWith(".")) return false;
        string ext = Path.GetExtension(name!);
        if (Exts.Contains(ext)) return true;
        if (ext.Length >= 3 && ext[0] == '.' && ext[1] is 'g' or 'G' && ext.Skip(2).All(char.IsDigit))
            return true;
        return string.IsNullOrEmpty(ext) && NoExt.Contains(name);
    }

    void SyncFileName()
    {
        var names = new List<string>();
        foreach (var obj in _list.SelectedItems)
        {
            if (obj is not string name) continue;
            if (name == ".." || name.StartsWith("[DIR] ", StringComparison.Ordinal)) continue;
            names.Add(name);
        }
        _fileName.Text = names.Count == 0 ? "" : string.Join(";", names);
    }

    bool EnterSelected()
    {
        if (_list.SelectedItems.Count != 1) return false;
        if (_list.SelectedItem is not string name) return false;
        string folder = _path.Text;
        if (name == "..")
        {
            var parent = Directory.GetParent(folder);
            if (parent != null) LoadDir(parent.FullName);
            return true;
        }
        if (name.StartsWith("[DIR] ", StringComparison.Ordinal))
        {
            LoadDir(Path.Combine(folder, name.Substring(6)));
            return true;
        }
        return false;
    }

    void ReadOptions()
    {
        PreviewDpi = 0;
        FontPt = 0;
        int dpi;
        if (int.TryParse(_dpiBox.Text.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out dpi) && dpi >= 24 && dpi <= 1200)
            PreviewDpi = dpi;
        float pt;
        if (float.TryParse(_fontPtBox.Text.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out pt) && pt >= 6f && pt <= 48f)
            FontPt = pt;
        else if (float.TryParse(_refPtBox.Text.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out pt) && pt >= 6f && pt <= 48f)
            FontPt = pt;
    }

    bool PickCurrent()
    {
        string folder = _path.Text;
        var files = new List<string>();
        foreach (var obj in _list.SelectedItems)
        {
            if (obj is not string name) continue;
            if (name == ".." || name.StartsWith("[DIR] ", StringComparison.Ordinal)) continue;
            files.Add(Path.Combine(folder, name));
        }
        if (files.Count == 0)
        {
            string typed = _fileName.Text.Trim();
            if (typed.Length > 0)
            {
                foreach (var part in typed.Split(new[] { ';' }, StringSplitOptions.RemoveEmptyEntries))
                {
                    string raw = part.Trim();
                    if (raw.Length == 0) continue;
                    string p = Path.IsPathRooted(raw) ? raw : Path.Combine(folder, raw);
                    if (File.Exists(p) || Directory.Exists(p))
                        files.Add(p);
                }
            }
        }
        ReadOptions();
        if (files.Count > 0)
        {
            SelectedPaths = files.ToArray();
            SelectedPath = files[0];
            return true;
        }
        if (!Directory.Exists(folder))
            return false;
        SelectedPath = folder;
        SelectedPaths = new[] { folder };
        return true;
    }

    void TryAccept()
    {
        if (EnterSelected()) return;
        if (!PickCurrent()) return;
        DialogResult = DialogResult.OK;
        Close();
    }
}
