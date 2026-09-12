using System;
using System.Drawing;
using System.Globalization;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

sealed class OcrForm : Form
{
    readonly BoardPanel _board;
    readonly ListBox _list = new() { Dock = DockStyle.Fill };
    readonly TextBox _ref = new();
    readonly PictureBox _zoom = new() { Dock = DockStyle.Fill, SizeMode = PictureBoxSizeMode.Zoom, BackColor = Color.Black };
    int _i;

    public OcrForm(BoardPanel board)
    {
        _board = board;
        Text = Gv.OcrTitle;
        Width = 720;
        Height = 480;
        KeyPreview = true;
        KeyDown += OnKey;

        var right = new Panel { Dock = DockStyle.Right, Width = 260 };
        var bar = new FlowLayoutPanel { Dock = DockStyle.Top, Height = 36 };
        var prev = new Button { Text = Gv.PrevF1, AutoSize = true };
        var next = new Button { Text = Gv.NextF2, AutoSize = true };
        prev.Click += (_, _) => Step(-1);
        next.Click += (_, _) => Step(1);
        bar.Controls.Add(prev);
        bar.Controls.Add(next);
        _ref.Width = 120;
        _ref.KeyDown += (_, e) =>
        {
            if (e.KeyCode == Keys.Enter)
            {
                Apply();
                e.Handled = true;
            }
        };
        bar.Controls.Add(_ref);
        right.Controls.Add(_list);
        right.Controls.Add(bar);
        bar.BringToFront();
        _list.SelectedIndexChanged += (_, _) =>
        {
            if (_list.SelectedIndex >= 0)
            {
                _i = _list.SelectedIndex;
                ShowCurrent();
            }
        };

        Controls.Add(_zoom);
        Controls.Add(right);
        Reload();
    }

    void Reload()
    {
        _list.Items.Clear();
        foreach (var p in _board.Parts)
            _list.Items.Add(string.IsNullOrEmpty(p.Refdes) ? "(\u7a7a)" : p.Refdes);
        if (_board.Parts.Count > 0)
        {
            _i = 0;
            _list.SelectedIndex = 0;
            ShowCurrent();
        }
    }

    void Step(int d)
    {
        if (_board.Parts.Count == 0) return;
        _i = (_i + d + _board.Parts.Count) % _board.Parts.Count;
        _list.SelectedIndex = _i;
        ShowCurrent();
    }

    void Apply()
    {
        if (_i < 0 || _i >= _board.Parts.Count) return;
        _board.Parts[_i].Refdes = _ref.Text.Trim();
        _board.Parts[_i].Match = "已改";
        _list.Items[_i] = _board.Parts[_i].Refdes;
        _board.Invalidate();
        Step(1);
    }

    void ShowCurrent()
    {
        if (_i < 0 || _i >= _board.Parts.Count) return;
        var p = _board.Parts[_i];
        _ref.Text = p.Refdes;
        Crop(p);
    }

    void Crop(BoardPart p)
    {
        if (_board.BoardImage is not Bitmap src) return;
        double ppm = _board.Ppm;
        var o = _board.Origin;
        int cx = (int)Math.Round((p.X - o[0]) * ppm);
        int cy = (int)Math.Round((o[3] - p.Y) * ppm);
        int w = Math.Max(24, (int)Math.Round(Math.Max(p.W, 2) * ppm * 2));
        int h = Math.Max(24, (int)Math.Round(Math.Max(p.H, 2) * ppm * 2));
        var r = Rectangle.Intersect(new Rectangle(cx - w / 2, cy - h / 2, w, h), new Rectangle(0, 0, src.Width, src.Height));
        if (r.Width < 2 || r.Height < 2) return;
        var crop = src.Clone(r, src.PixelFormat);
        var old = _zoom.Image;
        _zoom.Image = crop;
        old?.Dispose();
    }

    void OnKey(object? sender, KeyEventArgs e)
    {
        if (e.KeyCode == Keys.F2) { Step(1); e.Handled = true; }
        else if (e.KeyCode == Keys.F1) { Step(-1); e.Handled = true; }
    }
}
