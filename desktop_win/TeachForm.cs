using System;
using System.Drawing;
using System.IO;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

sealed class TeachForm : Form
{
    public event Action<int>? Picked;

    readonly ListView _list = new();

    public TeachForm(BoardPanel board) : this(FromBoard(board), "")
    {
    }

    public TeachForm(string text) : this(text, "")
    {
    }

    public TeachForm(string text, string issuesPath)
    {
        Text = Gv.TeachCheck;
        Width = 920;
        Height = 420;
        StartPosition = FormStartPosition.CenterParent;
        ShowInTaskbar = false;
        FormBorderStyle = FormBorderStyle.SizableToolWindow;
        _list.View = View.Details;
        _list.FullRowSelect = true;
        _list.HideSelection = false;
        _list.Dock = DockStyle.Fill;
        _list.Columns.Add("\u79cd\u7c7b", 80);
        _list.Columns.Add("\u673a\u5668", 90);
        _list.Columns.Add("\u8d34\u88c5", 80);
        _list.Columns.Add("\u5143\u4ef6", 90);
        _list.Columns.Add("\u56fe\u6837\u540d", 160);
        _list.Columns.Add("\u9519\u8bef\u5185\u5bb9", 360);
        _list.DoubleClick += (_, _) => FirePick();
        _list.KeyDown += (_, e) =>
        {
            if (e.KeyCode == Keys.Enter)
                FirePick();
        };
        Controls.Add(_list);
        Fill(text, issuesPath);
    }

    public static string FromBoardText(BoardPanel board) => FromBoard(board);

    void FirePick()
    {
        if (_list.SelectedItems.Count == 0) return;
        if (_list.SelectedItems[0].Tag is int idx)
            Picked?.Invoke(idx);
    }

    void Fill(string text, string issuesPath)
    {
        _list.Items.Clear();
        if (!string.IsNullOrEmpty(issuesPath) && File.Exists(issuesPath))
        {
            int n = 0;
            foreach (var line in File.ReadAllLines(issuesPath, System.Text.Encoding.UTF8))
            {
                if (string.IsNullOrWhiteSpace(line)) continue;
                var c = line.Split('\t');
                int idx;
                if (!int.TryParse(c[0], out idx)) continue;
                n++;
                string name = c.Length > 1 ? c[1] : "";
                string err = c.Length > 2 ? c[2] : "";
                string machine = c.Length > 3 ? c[3] : "";
                string mount = c.Length > 4 ? c[4] : "";
                AddRow(n, idx, name, err, machine, mount);
            }
            if (_list.Items.Count == 0)
                AddOk();
            return;
        }
        if (string.IsNullOrWhiteSpace(text) || text.IndexOf(Gv.AllCheckOk, StringComparison.Ordinal) >= 0)
        {
            AddOk();
            return;
        }
        foreach (var line in text.Split('\n'))
        {
            string s = line.TrimEnd('\r');
            if (s.Length == 0) continue;
            if (s.StartsWith("\u79cd\u7c7b", StringComparison.Ordinal)) continue;
            var item = new ListViewItem(s);
            _list.Items.Add(item);
        }
        if (_list.Items.Count == 0)
            AddOk();
    }

    void AddOk()
    {
        var item = new ListViewItem(new[] { Gv.AllCheckOk, "", "", "", "", "" });
        _list.Items.Add(item);
    }

    void AddRow(int n, int idx, string name, string err, string machine, string mount)
    {
        var item = new ListViewItem(new[]
        {
            n + "\u9519\u8bef",
            machine ?? "",
            mount ?? "",
            "\u5143\u4ef6 " + (idx + 1).ToString(System.Globalization.CultureInfo.InvariantCulture),
            name ?? "",
            err ?? "",
        });
        item.Tag = idx;
        _list.Items.Add(item);
    }

    static string FromBoard(BoardPanel board)
    {
        int n = 0;
        for (int i = 0; i < board.Parts.Count; i++)
        {
            if (board.Parts[i].Pads > 0) continue;
            n++;
        }
        return n == 0 ? Gv.AllCheckOk : Gv.CannotContinue;
    }
}
