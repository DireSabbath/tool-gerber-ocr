using System;
using System.Collections.Generic;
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
    readonly ListBox _list = new() { Dock = DockStyle.Fill };
    public string? SelectedPath { get; private set; }

    public ImportListForm(string start)
    {
        Text = Gv.FileImport;
        Width = 520;
        Height = 480;
        StartPosition = FormStartPosition.CenterParent;
        _path.Dock = DockStyle.Top;
        _path.KeyDown += (_, e) =>
        {
            if (e.KeyCode == Keys.Enter)
            {
                LoadDir(_path.Text);
                e.Handled = true;
            }
        };
        var bar = new FlowLayoutPanel { Dock = DockStyle.Bottom, Height = 40 };
        var ok = new Button { Text = "\u786e\u5b9a", DialogResult = DialogResult.OK, AutoSize = true };
        var cancel = new Button { Text = "\u53d6\u6d88", DialogResult = DialogResult.Cancel, AutoSize = true };
        ok.Click += (_, _) => PickCurrent();
        bar.Controls.Add(ok);
        bar.Controls.Add(cancel);
        _list.DoubleClick += (_, _) =>
        {
            if (EnterSelected()) return;
            PickCurrent();
            DialogResult = DialogResult.OK;
            Close();
        };
        Controls.Add(_list);
        Controls.Add(bar);
        Controls.Add(_path);
        AcceptButton = ok;
        CancelButton = cancel;
        LoadDir(Directory.Exists(start) ? start : Directory.GetCurrentDirectory());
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

    bool EnterSelected()
    {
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

    void PickCurrent()
    {
        string folder = _path.Text;
        if (_list.SelectedItem is string name && name != "..")
        {
            if (name.StartsWith("[DIR] ", StringComparison.Ordinal))
                SelectedPath = Path.Combine(folder, name.Substring(6));
            else
                SelectedPath = Path.Combine(folder, name);
        }
        else
            SelectedPath = folder;
    }
}
