using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Text;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

sealed class LibForm : Form
{
    readonly string _which;
    readonly ListView _list = new();
    string[] _feeders = DefaultFeeders;
    string[] _kinds = DefaultKinds;
    public int ApplyRow { get; private set; } = -1;

    static readonly string[] DefaultFeeders =
    {
        "8mm\u5e26\u5f0f",
        "12mm\u5e26\u5f0f",
        "16mm\u5e26\u5f0f",
        "24mm\u5e26\u5f0f",
        "32mm\u5e26\u5f0f",
        "\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668",
    };

    static readonly string[] DefaultKinds =
    {
        "\u6807\u51c6\u7247\u5f0f\u5143\u4ef6",
        "\u7279\u6b8a\u5f62\u72b6",
        "\u5012\u88c5\u82af\u7247",
        "Ball\u5143\u4ef6",
        "\u7b80\u6613BGA",
        "BGA",
        "\u7b80\u6613\u5012\u88c5\u82af\u7247",
        "\u7b80\u6613\u5012\u88c5\u7247",
    };

    public LibForm(string which)
    {
        _which = which;
        Text = which == "common" ? Gv.CommonDb : Gv.UserDb;
        Width = 780;
        Height = 460;
        StartPosition = FormStartPosition.CenterParent;
        var bar = new FlowLayoutPanel { Dock = DockStyle.Top, Height = 36 };
        var imp = new Button { Text = Gv.ImportLib, AutoSize = true };
        imp.Click += (_, _) => Import();
        var feed = new Button { Text = Gv.FeederKinds, AutoSize = true };
        feed.Click += (_, _) =>
        {
            using var dlg = new FeederForm();
            dlg.ShowDialog(this);
            LoadCatalog();
        };
        var apply = new Button { Text = Gv.ApplyLib, AutoSize = true };
        apply.Click += (_, _) =>
        {
            if (_list.SelectedItems.Count == 0) return;
            ApplyRow = _list.SelectedItems[0].Index;
            DialogResult = DialogResult.OK;
            Close();
        };
        bar.Controls.Add(imp);
        bar.Controls.Add(feed);
        bar.Controls.Add(apply);
        var hint = new Label
        {
            Text = Gv.LibHint,
            AutoSize = true,
            Padding = new Padding(8, 8, 0, 0),
        };
        bar.Controls.Add(hint);
        _list.Dock = DockStyle.Fill;
        _list.View = View.Details;
        _list.FullRowSelect = true;
        _list.HideSelection = false;
        _list.Columns.Add("\u5e8f\u53f7", 50);
        _list.Columns.Add("\u5e93\u53f7\u7801", 90);
        _list.Columns.Add("\u540d\u79f0", 160);
        _list.Columns.Add("\u4f9b\u6599\u5668", 120);
        _list.Columns.Add("\u5143\u4ef6\u7c7b\u522b", 120);
        _list.Columns.Add("W", 60);
        _list.Columns.Add("H", 60);
        _list.DoubleClick += (_, _) => EditCell();
        Controls.Add(_list);
        Controls.Add(bar);
        Load += (_, _) =>
        {
            LoadCatalog();
            Reload();
        };
    }

    void LoadCatalog()
    {
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-feeders.txt");
        RunJob("--action feeder-list -o " + Q(outp));
        if (File.Exists(outp))
        {
            var rows = File.ReadAllLines(outp, Encoding.UTF8);
            var keep = new System.Collections.Generic.List<string>();
            foreach (var line in rows)
            {
                string s = line.Trim();
                if (s.Length > 0) keep.Add(s);
            }
            if (keep.Count > 0) _feeders = keep.ToArray();
        }
        string kinds = Path.ChangeExtension(outp, ".kinds");
        if (File.Exists(kinds))
        {
            var rows = File.ReadAllLines(kinds, Encoding.UTF8);
            var keep = new System.Collections.Generic.List<string>();
            foreach (var line in rows)
            {
                string s = line.Trim();
                if (s.Length > 0) keep.Add(s);
            }
            if (keep.Count > 0) _kinds = keep.ToArray();
        }
    }

    void Reload()
    {
        _list.Items.Clear();
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-lib.txt");
        RunJob("--action lib-list --line " + _which + " -o " + Q(outp));
        if (!File.Exists(outp)) return;
        foreach (var line in File.ReadAllLines(outp, Encoding.UTF8))
        {
            var c = line.Trim().Split('\t');
            if (c.Length < 3) continue;
            _list.Items.Add(new ListViewItem(c));
        }
    }

    void EditCell()
    {
        if (_list.SelectedItems.Count == 0) return;
        var row = _list.SelectedItems[0];
        int idx = row.Index;
        string feeder = row.SubItems.Count > 3 ? row.SubItems[3].Text : "";
        string kind = row.SubItems.Count > 4 ? row.SubItems[4].Text : "";
        string w = row.SubItems.Count > 5 ? row.SubItems[5].Text : "";
        string h = row.SubItems.Count > 6 ? row.SubItems[6].Text : "";
        using var dlg = new LibEditForm(_feeders, _kinds, feeder, kind, w, h);
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        SetCell(idx, "feeder", dlg.Feeder);
        SetCell(idx, "kind", dlg.Kind);
        SetCell(idx, "w", dlg.W);
        SetCell(idx, "h", dlg.H);
        Reload();
    }

    void SetCell(int row, string col, string value)
    {
        RunJob("--action lib-set --line " + _which
            + " --lib-row " + row.ToString(System.Globalization.CultureInfo.InvariantCulture)
            + " --lib-col " + col
            + " --lib-value " + Q(value)
            + " -o " + Q(Path.Combine(Path.GetTempPath(), "gerber-ocr-lib-set.txt")));
    }

    void Import()
    {
        using var dlg = new OpenFileDialog { Title = Gv.ImportLib, Filter = "FDX|*.fdx;*.csv|*.*|*.*" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        RunJob("--action lib-import --input " + Q(dlg.FileName) + " --line " + _which
            + " -o " + Q(Path.Combine(Path.GetTempPath(), "gerber-ocr-lib.txt")));
        Reload();
    }

    static int RunJob(string extra)
    {
        var psi = new ProcessStartInfo
        {
            FileName = "python",
            Arguments = "-m gerber_ocr job " + extra,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            CreateNoWindow = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8,
        };
        psi.EnvironmentVariables["PYTHONUTF8"] = "1";
        psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
        try
        {
            using var proc = Process.Start(psi);
            proc?.WaitForExit();
            return proc?.ExitCode ?? 1;
        }
        catch (Exception)
        {
            return 1;
        }
    }

    static string Q(string s)
    {
        if (string.IsNullOrEmpty(s)) return "\"\"";
        if (s.IndexOfAny(new[] { ' ', '\t', '"', '|' }) < 0) return s;
        return "\"" + s.Replace("\"", "\\\"") + "\"";
    }
}

sealed class LibEditForm : Form
{
    public string Feeder { get; private set; } = "";
    public string Kind { get; private set; } = "";
    public string W { get; private set; } = "0";
    public string H { get; private set; } = "0";

    public LibEditForm(string[] feeders, string[] kinds, string feeder, string kind, string w, string h)
    {
        Text = Gv.LibHint;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        StartPosition = FormStartPosition.CenterParent;
        MinimizeBox = false;
        MaximizeBox = false;
        Width = 380;
        Height = 240;
        var root = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 2, Padding = new Padding(10) };
        root.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 40));
        root.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 60));
        var feederBox = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Dock = DockStyle.Fill };
        feederBox.Items.AddRange(feeders);
        if (!string.IsNullOrEmpty(feeder) && feederBox.Items.IndexOf(feeder) < 0)
            feederBox.Items.Add(feeder);
        feederBox.SelectedItem = string.IsNullOrEmpty(feeder) ? feeders[0] : feeder;
        var kindBox = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Dock = DockStyle.Fill };
        kindBox.Items.AddRange(kinds);
        if (!string.IsNullOrEmpty(kind) && kindBox.Items.IndexOf(kind) < 0)
            kindBox.Items.Add(kind);
        kindBox.SelectedItem = string.IsNullOrEmpty(kind) ? kinds[0] : kind;
        var wBox = new TextBox { Text = w, Dock = DockStyle.Fill };
        var hBox = new TextBox { Text = h, Dock = DockStyle.Fill };
        root.Controls.Add(new Label { Text = Gv.Feeder, AutoSize = true, Anchor = AnchorStyles.Left }, 0, 0);
        root.Controls.Add(feederBox, 1, 0);
        root.Controls.Add(new Label { Text = Gv.SameKind.Length > 0 ? "\u5143\u4ef6\u7c7b\u522b" : "kind", AutoSize = true, Anchor = AnchorStyles.Left }, 0, 1);
        root.Controls.Add(kindBox, 1, 1);
        root.Controls.Add(new Label { Text = "W", AutoSize = true, Anchor = AnchorStyles.Left }, 0, 2);
        root.Controls.Add(wBox, 1, 2);
        root.Controls.Add(new Label { Text = "H", AutoSize = true, Anchor = AnchorStyles.Left }, 0, 3);
        root.Controls.Add(hBox, 1, 3);
        var ok = new Button { Text = "\u786e\u5b9a", DialogResult = DialogResult.OK, AutoSize = true };
        ok.Click += (_, _) =>
        {
            Feeder = feederBox.SelectedItem?.ToString() ?? feeder;
            Kind = kindBox.SelectedItem?.ToString() ?? kind;
            W = wBox.Text;
            H = hBox.Text;
        };
        var cancel = new Button { Text = "\u53d6\u6d88", DialogResult = DialogResult.Cancel, AutoSize = true };
        var bar = new FlowLayoutPanel { Dock = DockStyle.Bottom, Height = 40 };
        bar.Controls.Add(ok);
        bar.Controls.Add(cancel);
        Controls.Add(root);
        Controls.Add(bar);
        AcceptButton = ok;
        CancelButton = cancel;
    }
}
