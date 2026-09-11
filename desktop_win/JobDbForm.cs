using System;
using System.Globalization;
using System.IO;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

sealed class JobDbForm : Form
{
    public event Action<int>? Picked;

    readonly ListView _list = new();

    public JobDbForm(string text)
    {
        Text = Gv.JobDb;
        Width = 720;
        Height = 360;
        StartPosition = FormStartPosition.CenterParent;
        ShowInTaskbar = false;
        FormBorderStyle = FormBorderStyle.SizableToolWindow;
        _list.View = View.Details;
        _list.FullRowSelect = true;
        _list.HideSelection = false;
        _list.Dock = DockStyle.Fill;
        _list.Columns.Add("ID", 50);
        _list.Columns.Add("\u7a0b\u5f0f", 140);
        _list.Columns.Add("\u9762\u522b", 50);
        _list.Columns.Add("\u673a\u53f0", 90);
        _list.Columns.Add("N", 50);
        _list.Columns.Add("\u65f6\u95f4", 160);
        _list.DoubleClick += (_, _) => Fire();
        _list.KeyDown += (_, e) =>
        {
            if (e.KeyCode == Keys.Enter)
                Fire();
        };
        Controls.Add(_list);
        Fill(text);
    }

    void Fire()
    {
        if (_list.SelectedItems.Count == 0) return;
        if (_list.SelectedItems[0].Tag is int id)
            Picked?.Invoke(id);
    }

    void Fill(string text)
    {
        _list.Items.Clear();
        foreach (var line in (text ?? "").Replace("\r", "").Split('\n'))
        {
            string s = line.Trim();
            if (s.Length == 0) continue;
            if (s.StartsWith("id", StringComparison.OrdinalIgnoreCase)) continue;
            var c = s.Split('\t');
            int id;
            if (!int.TryParse(c[0], NumberStyles.Integer, CultureInfo.InvariantCulture, out id))
                continue;
            var item = new ListViewItem(c[0]);
            item.Tag = id;
            item.SubItems.Add(c.Length > 1 ? c[1] : "");
            item.SubItems.Add(c.Length > 2 ? c[2] : "");
            item.SubItems.Add(c.Length > 3 ? c[3] : "");
            item.SubItems.Add(c.Length > 4 ? c[4] : "");
            item.SubItems.Add(c.Length > 5 ? c[5] : "");
            _list.Items.Add(item);
        }
    }

    public static string FromPath(string path)
    {
        if (string.IsNullOrEmpty(path) || !File.Exists(path))
            return "";
        return File.ReadAllText(path, System.Text.Encoding.UTF8);
    }
}
