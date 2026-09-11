using System;
using System.Drawing;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

/// <summary>
/// GerView pcbImagePanel: WinForms Panel + GDI XOR cross via ControlPaint.DrawReversibleLine.
/// Same model as GerView.dll DrawMouseCross / PcbImagePanel_MouseMove — not a Tk overlay widget.
/// </summary>
sealed class BoardPanel : Panel
{
    Bitmap? _board;
    Point _last;
    bool _crossOn;
    public event Action<Point>? CrossMoved;

    public BoardPanel()
    {
        Name = "pcbImagePanel";
        BackColor = Color.Black;
        Dock = DockStyle.Fill;
        TabStop = true;
        DoubleBuffered = true;
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true);
        UpdateStyles();
        MouseMove += PcbImagePanel_MouseMove;
        MouseLeave += PcbImagePanel_MouseLeave;
        Paint += PcbImagePanel_Paint;
        Resize += (_, _) => HideCross();
    }

    public Image? BoardImage => _board;

    public void SetBoard(Bitmap? bmp)
    {
        HideCross();
        var old = _board;
        _board = bmp;
        old?.Dispose();
        Invalidate();
    }

    void PcbImagePanel_Paint(object? sender, PaintEventArgs e)
    {
        if (_board == null)
            return;
        e.Graphics.InterpolationMode = System.Drawing.Drawing2D.InterpolationMode.NearestNeighbor;
        e.Graphics.PixelOffsetMode = System.Drawing.Drawing2D.PixelOffsetMode.Half;
        e.Graphics.DrawImage(_board, ClientRectangle);
    }

    void PcbImagePanel_MouseMove(object? sender, MouseEventArgs e)
    {
        DrawMouseCross(_last, _crossOn);
        _last = e.Location;
        DrawMouseCross(_last, true);
        _crossOn = true;
        CrossMoved?.Invoke(_last);
    }

    void PcbImagePanel_MouseLeave(object? sender, EventArgs e) => HideCross();

    void HideCross()
    {
        DrawMouseCross(_last, _crossOn);
        _crossOn = false;
    }

    /// <summary>GerView.dll DrawMouseCross: XOR 1px full-span hair in screen space.</summary>
    public void DrawMouseCross(Point client, bool show)
    {
        if (!show || !IsHandleCreated || Width < 2 || Height < 2)
            return;
        Point origin = PointToScreen(Point.Empty);
        int x = origin.X + client.X;
        int y = origin.Y + client.Y;
        ControlPaint.DrawReversibleLine(new Point(origin.X, y), new Point(origin.X + Width, y), Color.Black);
        ControlPaint.DrawReversibleLine(new Point(x, origin.Y), new Point(x, origin.Y + Height), Color.Black);
    }
}
