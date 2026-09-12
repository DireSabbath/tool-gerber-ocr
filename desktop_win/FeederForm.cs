using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

sealed class FeederForm : Form
{
    readonly ListBox _list = new() { Dock = DockStyle.Fill };
    readonly TextBox _name = new() { Width = 180 };

    public FeederForm()
    {
        Text = Gv.FeederKinds;
        Width = 420;
        Height = 360;
        StartPosition = FormStartPosition.CenterParent;
        var bar = new FlowLayoutPanel { Dock = DockStyle.Top, Height = 36 };
        var add = new Button { Text = Gv.Insert, AutoSize = true };
        var del = new Button { Text = Gv.DeleteSel, AutoSize = true };
        add.Click += (_, _) => Add();
        del.Click += (_, _) => Remove();
        bar.Controls.Add(_name);
        bar.Controls.Add(add);
        bar.Controls.Add(del);
        Controls.Add(_list);
        Controls.Add(bar);
        Load += (_, _) => Reload();
    }

    void Reload()
    {
        _list.Items.Clear();
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-feeders.txt");
        Run("--action feeder-list -o " + Q(outp));
        if (!File.Exists(outp)) return;
        foreach (var line in File.ReadAllLines(outp, Encoding.UTF8))
        {
            string s = line.Trim();
            if (s.Length > 0) _list.Items.Add(s);
        }
    }

    void Add()
    {
        string name = _name.Text.Trim();
        if (name.Length == 0) return;
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-feeders.txt");
        Run("--action feeder-add --lib-value " + Q(name) + " -o " + Q(outp));
        Reload();
    }

    void Remove()
    {
        if (_list.SelectedItem == null) return;
        string name = _list.SelectedItem.ToString() ?? "";
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-feeders.txt");
        Run("--action feeder-remove --lib-value " + Q(name) + " -o " + Q(outp));
        Reload();
    }

    static int Run(string extra)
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
        if (s.IndexOfAny(new[] { ' ', '\t', '"' }) < 0) return s;
        return "\"" + s.Replace("\"", "\\\"") + "\"";
    }
}
