using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Text;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

sealed class HomeForm : Form
{
    readonly Args _args;
    readonly TextBox _bom = new();
    readonly TextBox _stem = new() { Text = "out" };
    readonly TextBox _sep = new() { Text = ",", Width = 40 };
    readonly TextBox _dash = new() { Text = "-", Width = 40 };
    readonly Label _status = new();
    string _cadPath = "";
    string _bomPath = "";

    public HomeForm(Args args)
    {
        _args = args;
        Text = Gv.Title;
        Width = 720;
        Height = 480;
        BackColor = Color.FromArgb(240, 240, 240);
        StartPosition = FormStartPosition.CenterScreen;
        AllowDrop = true;
        DragEnter += (_, e) =>
        {
            if (e.Data?.GetDataPresent(DataFormats.FileDrop) == true)
                e.Effect = DragDropEffects.Copy;
        };
        DragDrop += OnDrop;

        var root = new FlowLayoutPanel { Dock = DockStyle.Fill, Padding = new Padding(8), AutoScroll = true };
        Controls.Add(root);

        root.Controls.Add(Btn(Gv.PickBom, PickBom));
        _bom.Width = 360;
        root.Controls.Add(_bom);
        root.Controls.Add(Lbl(Gv.SaveName));
        _stem.Width = 120;
        root.Controls.Add(_stem);
        root.Controls.Add(Btn(Gv.ProcessBom, () => RunTable("simplify", _bomPath)));

        var drop = new Label
        {
            Text = Gv.DropHint,
            AutoSize = false,
            Width = 660,
            Height = 56,
            BackColor = Color.FromArgb(244, 244, 244),
            BorderStyle = BorderStyle.FixedSingle,
            TextAlign = ContentAlignment.MiddleCenter,
            AllowDrop = true,
        };
        drop.DragEnter += (_, e) =>
        {
            if (e.Data?.GetDataPresent(DataFormats.FileDrop) == true)
                e.Effect = DragDropEffects.Copy;
        };
        drop.DragDrop += OnDrop;
        drop.Click += (_, _) => PickTable();
        root.Controls.Add(drop);

        root.Controls.Add(Btn(Gv.YamahaCad, () => RunTable("yamaha-cad", _cadPath)));
        root.Controls.Add(Btn(Gv.YamahaBom, () => RunTable("yamaha-bom", _bomPath)));
        root.Controls.Add(Btn(Gv.OpenDrawings, OpenBoard));
        root.Controls.Add(Btn(Gv.MergeCadBom, () => RunTable("merge", _cadPath)));
        root.Controls.Add(Btn(Gv.ProcessDrawings, OpenBoard));
        root.Controls.Add(Btn(Gv.SimplifyBom, () => RunTable("simplify", _bomPath)));
        root.Controls.Add(Btn(Gv.BackupDir, Backup));
        root.Controls.Add(Btn(Gv.ViewPdf, ViewPdf));
        root.Controls.Add(Btn(Gv.ImportLib, ImportLib));
        root.Controls.Add(Lbl(Gv.YamahaDb));
        root.Controls.Add(Lbl("\u5206\u9694\u7b26:"));
        root.Controls.Add(_sep);
        root.Controls.Add(Lbl("\u8fde\u5b57\u7b26:"));
        root.Controls.Add(_dash);

        _status.AutoSize = true;
        _status.Width = 660;
        root.Controls.Add(_status);
    }

    static Label Lbl(string t) => new() { Text = t, AutoSize = true, Margin = new Padding(6, 8, 4, 0) };

    static Button Btn(string text, Action click)
    {
        var b = new Button { Text = text, AutoSize = true, Margin = new Padding(4) };
        b.Click += (_, _) => click();
        return b;
    }

    void Flash(string msg) => _status.Text = msg;

    string Python()
    {
        if (!string.IsNullOrWhiteSpace(_args.Python) && File.Exists(_args.Python))
            return _args.Python!;
        return "python";
    }

    string Samples() => Args.CleanPath(_args.Samples) ?? Directory.GetCurrentDirectory();

    static string Q(string s)
    {
        if (string.IsNullOrEmpty(s)) return "\"" + "\"";
        if (s.IndexOf(' ') < 0 && s.IndexOf('\t') < 0 && s.IndexOf('"') < 0)
            return s;
        return "\"" + s.Replace("\"", "\\" + "\"") + "\"";
    }

    void PickBom()
    {
        using var dlg = new OpenFileDialog
        {
            Title = Gv.PickBom,
            Filter = "CSV / Excel|*.csv;*.xlsx;*.xls|\u5168\u90e8|*.*",
        };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        _bomPath = dlg.FileName;
        _bom.Text = _bomPath;
        Flash(Gv.Loaded + " " + Path.GetFileName(_bomPath));
    }

    void PickTable()
    {
        using var dlg = new OpenFileDialog
        {
            Title = "CAD / BOM",
            Filter = "CSV / Excel|*.csv;*.xlsx;*.xls|\u5168\u90e8|*.*",
        };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        Ingest(dlg.FileName);
    }

    void OnDrop(object? sender, DragEventArgs e)
    {
        if (e.Data?.GetData(DataFormats.FileDrop) is not string[] files) return;
        foreach (var f in files)
            Ingest(f);
    }

    void Ingest(string path)
    {
        if (!File.Exists(path)) return;
        string ext = Path.GetExtension(path).ToLowerInvariant();
        if (ext is ".csv" or ".xlsx" or ".xls")
        {
            if (string.IsNullOrEmpty(_cadPath))
                _cadPath = path;
            else
            {
                _bomPath = path;
                _bom.Text = path;
            }
            Flash(Gv.Loaded + " " + Path.GetFileName(path));
        }
    }

    void RunTable(string op, string src)
    {
        if (string.IsNullOrEmpty(src) && op != "backup")
        {
            if (op.IndexOf("bom", StringComparison.OrdinalIgnoreCase) >= 0) PickBom();
            else PickTable();
            src = string.IsNullOrEmpty(_bomPath) ? _cadPath : _bomPath;
        }
        if (string.IsNullOrEmpty(src) && op != "backup") return;
        string outDir = Path.GetDirectoryName(src) ?? Samples();
        string stem = string.IsNullOrWhiteSpace(_stem.Text) ? "out" : _stem.Text.Trim();
        string args = "-m gerber_ocr table --op " + Q(op)
            + " --input " + Q(src)
            + (string.IsNullOrEmpty(_bomPath) ? "" : " --bom " + Q(_bomPath))
            + (string.IsNullOrEmpty(_cadPath) ? "" : " --cad " + Q(_cadPath))
            + " --out " + Q(outDir)
            + " --stem " + Q(stem)
            + " --sep " + Q(_sep.Text)
            + " --dash " + Q(_dash.Text);
        var psi = new ProcessStartInfo
        {
            FileName = Python(),
            Arguments = args,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            CreateNoWindow = true,
            StandardOutputEncoding = Encoding.UTF8,
        };
        try
        {
            using var proc = Process.Start(psi);
            if (proc == null) return;
            string stdout = proc.StandardOutput.ReadToEnd();
            proc.WaitForExit();
            Flash(stdout.Length > 400 ? stdout.Substring(0, 400) : stdout);
            if (!string.IsNullOrWhiteSpace(stdout))
                MessageBox.Show(this, stdout, Gv.Title);
        }
        catch (Exception ex)
        {
            MessageBox.Show(this, ex.Message, Gv.Title);
        }
    }

    void Backup()
    {
        using var dlg = new FolderBrowserDialog { Description = Gv.BackupDir };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        RunTable("backup", dlg.SelectedPath);
    }

        void ViewPdf()
    {
        using var dlg = new OpenFileDialog { Title = Gv.ViewPdf, Filter = "PDF|*.pdf|全部|*.*" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        RunTable("pdf-info", dlg.FileName);
        if (!string.IsNullOrEmpty(_cadPath) && !string.IsNullOrEmpty(_bomPath))
            RunTable("check-coords", _cadPath);
    }

    void ImportLib()
    {
        using var dlg = new OpenFileDialog { Title = Gv.ImportLib, Filter = "FDX|*.fdx;*.csv|\u5168\u90e8|*.*" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        string args = "-m gerber_ocr job --action lib-import --input " + Q(dlg.FileName) + " --line user -o " + Q(Path.Combine(Path.GetTempPath(), "gerber-ocr-lib.txt"));
        var psi = new ProcessStartInfo
        {
            FileName = Python(),
            Arguments = args,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            CreateNoWindow = true,
            StandardOutputEncoding = Encoding.UTF8,
        };
        try
        {
            using var proc = Process.Start(psi);
            if (proc == null) return;
            string stdout = proc.StandardOutput.ReadToEnd();
            proc.WaitForExit();
            Flash(Gv.Loaded + " " + Path.GetFileName(dlg.FileName));
            if (!string.IsNullOrWhiteSpace(stdout))
                MessageBox.Show(this, stdout, Gv.Title);
        }
        catch (Exception ex)
        {
            MessageBox.Show(this, ex.Message, Gv.Title);
        }
    }

    void OpenBoard()
    {
        Hide();
        using var board = new MainForm(_args);
        board.ShowDialog(this);
        Show();
    }
}
