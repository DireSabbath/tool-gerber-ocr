using System;
using System.Drawing;
using System.Text;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

sealed class TeachForm : Form
{
    public TeachForm(BoardPanel board) : this(FromBoard(board))
    {
    }

    public TeachForm(string text)
    {
        Text = Gv.TeachCheck;
        Width = 860;
        Height = 420;
        StartPosition = FormStartPosition.CenterParent;
        var box = new TextBox
        {
            Multiline = true,
            ReadOnly = true,
            Dock = DockStyle.Fill,
            Font = new Font("Consolas", 9f),
            ScrollBars = ScrollBars.Both,
            WordWrap = false,
            Text = string.IsNullOrWhiteSpace(text) ? Gv.AllCheckOk : text,
        };
        Controls.Add(box);
    }

    static string FromBoard(BoardPanel board)
    {
        var sb = new StringBuilder();
        sb.AppendLine(Header());
        int n = 0;
        for (int i = 0; i < board.Parts.Count; i++)
        {
            var p = board.Parts[i];
            if (p.Pads > 0) continue;
            n++;
            string name = string.IsNullOrEmpty(p.Lib) ? (string.IsNullOrEmpty(p.Part) ? p.Refdes : p.Part) : p.Lib + p.Refdes;
            if (string.IsNullOrEmpty(name)) name = "#" + (i + 1);
            sb.AppendLine(Row(n, i, name, Gv.CannotContinue));
        }
        if (n == 0)
            sb.AppendLine(Gv.AllCheckOk);
        return sb.ToString();
    }

    static string Header()
    {
        return Pad("\u79cd\u7c7b", 8) + Pad("\u673a\u5668", 12) + Pad("\u8d34\u88c5", 10) + Pad("\u5143\u4ef6", 10) + Pad("\u56fe\u6837\u540d", 16) + "\u9519\u8bef\u5185\u5bb9";
    }

    static string Row(int n, int idx, string name, string err)
    {
        return Pad(n + "\u9519\u8bef", 8) + Pad("", 12) + Pad("", 10) + Pad("\u5143\u4ef6 " + (idx + 1), 10) + Pad(name, 16) + err;
    }

    static string Pad(string s, int width)
    {
        int w = 0;
        foreach (var ch in s) w += ch > 127 ? 2 : 1;
        return s + new string(' ', Math.Max(0, width - w));
    }
}
