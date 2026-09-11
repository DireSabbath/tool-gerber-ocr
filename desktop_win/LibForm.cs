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

    public LibForm(string which)
    {
        _which = which;
        Text = which == "common" ? Gv.CommonDb : Gv.UserDb;
        Width = 640;
        Height = 420;
        StartPosition = FormStartPosition.CenterParent;
        var bar = new FlowLayoutPanel { Dock = DockStyle.Top, Height = 36 };
        var imp = new Button { Text = Gv.ImportLib, AutoSize = true };
        imp.Click += (_, _) => Import();
        bar.Controls.Add(imp);
        _list.Dock = DockStyle.Fill;
        _list.View = View.Details;
        _list.FullRowSelect = true;
        _list.Columns.Add("\u5e93\u53f7\u7801", 90);
        _list.Columns.Add("\u540d\u79f0", 180);
        _list.Columns.Add("\u4f9b\u6599\u5668", 120);
        _list.Columns.Add("\u5143\u4ef6\u7c7b\u522b", 120);
        Controls.Add(_list);
        Controls.Add(bar);
        Load += (_, _) => Reload();
    }

    void Reload()
    {
        _list.Items.Clear();
        string outp = Path.Combine(Path.GetTempPath(), "gerber-ocr-lib.txt");
        var psi = new ProcessStartInfo
        {
            FileName = "python",
            Arguments = "-m gerber_ocr job --action lib-list --line " + _which + " -o " + Q(outp),
            UseShellExecute = false,
            RedirectStandardOutput = true,
            CreateNoWindow = true,
            StandardOutputEncoding = Encoding.UTF8,
        };
        try
        {
            using var proc = Process.Start(psi);
            proc?.WaitForExit();
            if (!File.Exists(outp)) return;
            foreach (var line in File.ReadAllLines(outp, Encoding.UTF8))
            {
                var c = line.Trim().Split('\t');
                if (c.Length < 2) continue;
                _list.Items.Add(new ListViewItem(c));
            }
        }
        catch (Exception)
        {
        }
    }

    void Import()
    {
        using var dlg = new OpenFileDialog { Title = Gv.ImportLib, Filter = "FDX|*.fdx;*.csv|*.*|*.*" };
        if (dlg.ShowDialog(this) != DialogResult.OK) return;
        var psi = new ProcessStartInfo
        {
            FileName = "python",
            Arguments = "-m gerber_ocr job --action lib-import --input " + Q(dlg.FileName) + " --line " + _which + " -o " + Q(Path.Combine(Path.GetTempPath(), "gerber-ocr-lib.txt")),
            UseShellExecute = false,
            RedirectStandardOutput = true,
            CreateNoWindow = true,
            StandardOutputEncoding = Encoding.UTF8,
        };
        try
        {
            using var proc = Process.Start(psi);
            proc?.WaitForExit();
        }
        catch (Exception)
        {
        }
        Reload();
    }

    static string Q(string s)
    {
        if (string.IsNullOrEmpty(s)) return "\"\"";
        if (s.IndexOf(' ') < 0) return s;
        return "\"" + s.Replace("\"", "\\\"") + "\"";
    }
}
