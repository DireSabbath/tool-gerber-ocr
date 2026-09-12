using System;
using System.Globalization;
using System.IO;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

sealed class TileForm : Form
{
    readonly ListView _list = new();

    public TileForm(string text)
    {
        Text = Gv.TileInfo;
        Width = 640;
        Height = 320;
        StartPosition = FormStartPosition.CenterParent;
        ShowInTaskbar = false;
        FormBorderStyle = FormBorderStyle.SizableToolWindow;
        _list.View = View.Details;
        _list.FullRowSelect = true;
        _list.HideSelection = false;
        _list.Dock = DockStyle.Fill;
        _list.Columns.Add("\u62fc\u5757", 70);
        _list.Columns.Add("Mark", 80);
        _list.Columns.Add("X", 90);
        _list.Columns.Add("Y", 90);
        _list.Columns.Add("N", 60);
        _list.Columns.Add("dX", 90);
        _list.Columns.Add("dY", 90);
        Controls.Add(_list);
        Fill(text);
    }

    void Fill(string text)
    {
        _list.Items.Clear();
        foreach (var line in (text ?? "").Replace("\r", "").Split('\n'))
        {
            string s = line.Trim();
            if (s.Length == 0) continue;
            if (s.StartsWith("index", StringComparison.OrdinalIgnoreCase)) continue;
            var c = s.Split('\t');
            if (c.Length < 3) continue;
            var item = new ListViewItem(c[0]);
            item.SubItems.Add(c.Length > 6 ? c[6] : "");
            item.SubItems.Add(c.Length > 1 ? c[1] : "");
            item.SubItems.Add(c.Length > 2 ? c[2] : "");
            item.SubItems.Add(c.Length > 3 ? c[3] : "");
            item.SubItems.Add(c.Length > 4 ? c[4] : "");
            item.SubItems.Add(c.Length > 5 ? c[5] : "");
            _list.Items.Add(item);
        }
        if (_list.Items.Count == 0)
            _list.Items.Add(new ListViewItem(new[] { "0", "", "0", "0", "0", "0", "0" }));
    }

    public static string FromPath(string path)
    {
        if (string.IsNullOrEmpty(path) || !File.Exists(path))
            return "";
        return File.ReadAllText(path, System.Text.Encoding.UTF8);
    }

    public static string FormatMm(double v)
    {
        return v.ToString("0.000", CultureInfo.InvariantCulture);
    }
}
