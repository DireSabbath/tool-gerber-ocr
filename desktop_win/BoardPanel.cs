using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

/// <summary>
/// GerView pcbImagePanel: AutoScroll + ScaleFactor + 1px hair in client space.
/// Erase is always a cache blit (never XOR-erase: DWM dropping a frame would
/// invert the board into a residual grid). Draw is hwnd-DC PatBlt DSTINVERT
/// on Windows (GerView XOR) or 1px FillRectangle on Mono.
/// Mouse move never Invalidates and never DrawParts.
/// A client-sized viewport bitmap is the restore source (no full-board resample).
/// Pan uses ScrollWindowEx on Windows (only the uncovered strip is painted).
/// </summary>
sealed class BoardPanel : Panel
{
    Bitmap? _board;
    Bitmap? _scaled;
    Bitmap? _overlay;
    Bitmap? _view;
    Graphics? _viewG;
    bool _overlayDirty = true;
    bool _viewDirty = true;
    int _viewDx;
    int _viewDy;
    float _viewSx;
    float _viewSy;
    Point _last;
    bool _crossOn;
    bool _userZoom;
    bool _fitting;
    bool _panning;
    bool _marquee;
    bool _marqueeOn;
    Point _panMouse;
    Point _panScroll;
    int _panNx;
    int _panNy;
    Point _marqueeA;
    Rectangle _marqueeScreen;
    Size _lastClient;
    int _hudTick;
    public float ScaleFactorX = 1f;
    public float ScaleFactorY = 1f;
    public Point CrossLocation => _last;
    public Point MouseMovePos => _last;
    public double Ppm = 7.086614173228346;
    public double[] Origin = new double[] { 0, 0, 1, 1 };
    public string HudText = "(0.00, 0.00)";
    bool _showMarkers;
    bool _showLabels;
    public bool ShowMarkers
    {
        get => _showMarkers;
        set
        {
            if (_showMarkers == value)
                return;
            _showMarkers = value;
            _overlayDirty = true;
            _viewDirty = true;
            if (IsHandleCreated)
                Invalidate();
        }
    }
    public bool ShowLabels
    {
        get => _showLabels;
        set
        {
            if (_showLabels == value)
                return;
            _showLabels = value;
            _overlayDirty = true;
            _viewDirty = true;
            if (IsHandleCreated)
                Invalidate();
        }
    }
    public readonly List<BoardPart> Parts = new();
    public event Action<Point>? CrossMoved;
    public event Action<RectangleF>? MarqueeDone;
    static readonly bool OnMono = Type.GetType("Mono.Runtime") != null;
    const int SrcCopy = 0x00CC0020;
    const int DstInvert = 0x00550009;
    const int Whiteness = 0x00FF0062;

    [DllImport("gdi32.dll")]
    static extern bool BitBlt(IntPtr hdcDest, int x, int y, int cx, int cy, IntPtr hdcSrc, int x1, int y1, int rop);

    [DllImport("gdi32.dll")]
    static extern bool PatBlt(IntPtr hdc, int x, int y, int w, int h, int rop);

    [DllImport("user32.dll")]
    static extern int ScrollWindowEx(IntPtr hWnd, int dx, int dy, IntPtr prcScroll, IntPtr prcClip, IntPtr hrgnUpdate, IntPtr prcUpdate, uint flags);

    [DllImport("user32.dll")]
    static extern IntPtr GetDC(IntPtr hWnd);

    [DllImport("user32.dll")]
    static extern int ReleaseDC(IntPtr hWnd, IntPtr hDC);

    public BoardPanel()
    {
        Name = "pcbImagePanel";
        BackColor = Color.Black;
        Dock = DockStyle.Fill;
        TabStop = true;
        DoubleBuffered = false;
        AutoScroll = true;
        SetStyle(
            ControlStyles.UserPaint
                | ControlStyles.AllPaintingInWmPaint
                | ControlStyles.Opaque,
            true);
        SetStyle(ControlStyles.OptimizedDoubleBuffer, false);
        UpdateStyles();
        MouseMove += PcbImagePanel_MouseMove;
        MouseLeave += pcbImagePanel_MouseLeave;
        MouseDown += PcbImagePanel_MouseDown;
        MouseUp += PcbImagePanel_MouseUp;
        MouseEnter += pcbImagePanel_MouseEnter;
        Paint += PcbImagePanel_Paint;
        Resize += PcbImagePanel_Resize;
        Scroll += PcbImagePanel_Scroll;
    }

    protected override CreateParams CreateParams
    {
        get
        {
            var cp = base.CreateParams;
            cp.ClassStyle |= 0x0020; // CS_OWNDC: stable hwnd DC for 1px XOR hair
            return cp;
        }
    }

    public Image? BoardImage => _board;

    public void SetBoard(Bitmap? bmp)
    {
        HideCross();
        var old = _board;
        _board = bmp;
        old?.Dispose();
        DropScaled();
        _userZoom = false;
        ShowMarkers = false;
        ShowLabels = false;
        Parts.Clear();
        FitView();
        Invalidate();
    }

    void DropScaled()
    {
        DropScaledBitmap();
        DropView();
    }

    void DropScaledBitmap()
    {
        DropOverlay();
        var old = _scaled;
        _scaled = null;
        old?.Dispose();
    }

    void DropView()
    {
        var g = _viewG;
        _viewG = null;
        g?.Dispose();
        var old = _view;
        _view = null;
        old?.Dispose();
        _viewDirty = true;
    }

    void DropOverlay()
    {
        var old = _overlay;
        _overlay = null;
        old?.Dispose();
    }

    void DestSize(out int w, out int h)
    {
        w = 1;
        h = 1;
        if (_board == null)
            return;
        w = Math.Max(1, (int)Math.Floor(_board.Width * (double)ScaleFactorX));
        h = Math.Max(1, (int)Math.Floor(_board.Height * (double)ScaleFactorY));
    }

    void RebuildScaled()
    {
        if (_board == null)
        {
            DropScaled();
            return;
        }
        DestSize(out int w, out int h);
        if (_scaled != null && _scaled.Width == w && _scaled.Height == h)
            return;
        DropScaledBitmap();
        _viewDirty = true;
        int cw = Math.Max(ClientSize.Width, 1);
        int ch = Math.Max(ClientSize.Height, 1);
        if (w > 4096 || h > 4096 || (long)w * h > Math.Max((long)cw * ch * 2, 1))
            return;
        try
        {
            var bmp = new Bitmap(w, h, PixelFormat.Format32bppPArgb);
            using (var g = Graphics.FromImage(bmp))
            {
                g.Clear(Color.Black);
                g.InterpolationMode = InterpolationMode.NearestNeighbor;
                g.PixelOffsetMode = PixelOffsetMode.Half;
                g.DrawImage(_board, new Rectangle(0, 0, w, h));
            }
            _scaled = bmp;
            _overlayDirty = true;
            _viewDirty = true;
        }
        catch (Exception)
        {
            _scaled = null;
        }
    }

    void EnsureOverlay()
    {
        if (!_overlayDirty)
            return;
        _overlayDirty = false;
        RebuildOverlay();
    }

    void RebuildOverlay()
    {
        DropOverlay();
        // Pads are baked into the viewport cache in EnsureView / RenderBoard.
    }

    public void SyncScrollSize()
    {
        DestSize(out int w, out int h);
        AutoScrollMinSize = new Size(w, h);
        RebuildScaled();
    }

    int ViewDx()
    {
        return _panning ? -_panNx : AutoScrollPosition.X;
    }

    int ViewDy()
    {
        return _panning ? -_panNy : AutoScrollPosition.Y;
    }

    public void FitView()
    {
        if (_fitting)
            return;
        _fitting = true;
        try
        {
            if (_board == null || ClientSize.Width < 8 || ClientSize.Height < 8)
            {
                ScaleFactorX = ScaleFactorY = 1f;
                SyncScrollSize();
                return;
            }
            float sx = (float)ClientSize.Width / _board.Width;
            float sy = (float)ClientSize.Height / _board.Height;
            float s = Math.Max(0.05f, Math.Min(sx, sy));
            ScaleFactorX = ScaleFactorY = s;
            SyncScrollSize();
            AutoScrollPosition = Point.Empty;
        }
        finally
        {
            _fitting = false;
        }
    }

    public PointF ClientToBoard(Point client)
    {
        float sx = Math.Max(ScaleFactorX, 1e-4f);
        float sy = Math.Max(ScaleFactorY, 1e-4f);
        return new PointF((client.X - AutoScrollPosition.X) / sx, (client.Y - AutoScrollPosition.Y) / sy);
    }

    public void MmAtClient(Point client, out double x, out double y)
    {
        PointF b = ClientToBoard(client);
        x = Origin[0] + b.X / Ppm;
        y = Origin[3] - b.Y / Ppm;
    }

    public RectangleF ClientToMmRect(Point a, Point b)
    {
        MmAtClient(a, out double x0, out double y0);
        MmAtClient(b, out double x1, out double y1);
        float l = (float)Math.Min(x0, x1);
        float t = (float)Math.Min(y0, y1);
        return new RectangleF(l, t, (float)Math.Abs(x1 - x0), (float)Math.Abs(y1 - y0));
    }

    void KeepBoardUnderClient(PointF board, Point client)
    {
        int sx = (int)Math.Round(board.X * ScaleFactorX - client.X);
        int sy = (int)Math.Round(board.Y * ScaleFactorY - client.Y);
        AutoScrollPosition = new Point(sx, sy);
    }

    protected override void OnPaintBackground(PaintEventArgs e)
    {
    }

    void PcbImagePanel_Paint(object? sender, PaintEventArgs e)
    {
        PaintVisible(e.Graphics, e.ClipRectangle.IsEmpty ? ClientRectangle : e.ClipRectangle);
        if (_crossOn)
            DrawHairOn(e.Graphics);
    }

    bool ViewReady()
    {
        int cw = Math.Max(ClientSize.Width, 1);
        int ch = Math.Max(ClientSize.Height, 1);
        return _view != null
            && !_viewDirty
            && _view.Width == cw
            && _view.Height == ch
            && _viewDx == ViewDx()
            && _viewDy == ViewDy()
            && _viewSx == ScaleFactorX
            && _viewSy == ScaleFactorY;
    }

    void EnsureView()
    {
        if (ViewReady())
            return;
        int cw = Math.Max(ClientSize.Width, 1);
        int ch = Math.Max(ClientSize.Height, 1);
        if (_view == null || _view.Width != cw || _view.Height != ch)
        {
            DropView();
            try
            {
                _view = new Bitmap(cw, ch, PixelFormat.Format32bppPArgb);
                _viewG = Graphics.FromImage(_view);
            }
            catch (Exception)
            {
                DropView();
                return;
            }
        }
        else if (_viewG == null)
        {
            try
            {
                _viewG = Graphics.FromImage(_view);
            }
            catch (Exception)
            {
                DropView();
                return;
            }
        }
        if (_viewG == null)
            return;
        RenderBoard(_viewG, new Rectangle(0, 0, cw, ch), withParts: true);
        _viewDirty = false;
        _viewDx = ViewDx();
        _viewDy = ViewDy();
        _viewSx = ScaleFactorX;
        _viewSy = ScaleFactorY;
    }

    void PaintVisible(Graphics g, Rectangle clip, bool blitOnly = false)
    {
        clip = Rectangle.Intersect(clip, ClientRectangle);
        if (clip.Width <= 0 || clip.Height <= 0)
            return;
        if (_board == null)
        {
            using (var bg = new SolidBrush(Color.Black))
                g.FillRectangle(bg, clip);
            return;
        }
        if (!blitOnly)
            EnsureView();
        if (ViewReady())
        {
            BlitCache(g, _view!, clip, clip.X, clip.Y);
            return;
        }
        RenderBoard(g, clip, withParts: !blitOnly);
    }

    void RenderBoard(Graphics g, Rectangle clip, bool withParts)
    {
        clip = Rectangle.Intersect(clip, ClientRectangle);
        if (clip.Width <= 0 || clip.Height <= 0)
            return;
        g.InterpolationMode = InterpolationMode.NearestNeighbor;
        g.PixelOffsetMode = PixelOffsetMode.Half;
        g.SmoothingMode = SmoothingMode.None;
        g.CompositingMode = CompositingMode.SourceCopy;
        if (_board == null)
        {
            using (var bg = new SolidBrush(Color.Black))
                g.FillRectangle(bg, clip);
            return;
        }
        if (withParts)
            EnsureOverlay();
        Bitmap? visBmp = _overlay ?? _scaled;
        DestSize(out int dw, out int dh);
        if (visBmp != null)
        {
            dw = visBmp.Width;
            dh = visBmp.Height;
        }
        int dx = ViewDx();
        int dy = ViewDy();
        var dest = new Rectangle(dx, dy, dw, dh);
        Rectangle vis = Rectangle.Intersect(dest, clip);
        bool cacheCovers = visBmp != null && vis.Contains(clip);
        if (!cacheCovers)
        {
            using (var bg = new SolidBrush(Color.Black))
                g.FillRectangle(bg, clip);
        }
        if (vis.Width > 0 && vis.Height > 0)
        {
            if (visBmp != null)
            {
                int srcX = vis.X - dx;
                int srcY = vis.Y - dy;
                BlitCache(g, visBmp, vis, srcX, srcY);
            }
            else
            {
                g.CompositingMode = CompositingMode.SourceOver;
                float sx = Math.Max(ScaleFactorX, 1e-4f);
                float sy = Math.Max(ScaleFactorY, 1e-4f);
                float srcX = (vis.X - dx) / sx;
                float srcY = (vis.Y - dy) / sy;
                float srcW = vis.Width / sx;
                float srcH = vis.Height / sy;
                g.DrawImage(_board, vis, srcX, srcY, srcW, srcH, GraphicsUnit.Pixel);
            }
        }
        if (withParts && _showMarkers && _overlay == null && Parts.Count > 0)
        {
            g.CompositingMode = CompositingMode.SourceOver;
            g.SetClip(clip);
            g.TranslateTransform(dx, dy);
            g.ScaleTransform(ScaleFactorX, ScaleFactorY);
            DrawParts(g);
            g.ResetTransform();
            g.ResetClip();
        }
    }

    void BlitCache(Graphics dest, Bitmap src, Rectangle vis, int srcX, int srcY)
    {
        if (!OnMono)
        {
            try
            {
                IntPtr hdcD = dest.GetHdc();
                try
                {
                    Graphics sg;
                    bool own = false;
                    if (ReferenceEquals(src, _view) && _viewG != null)
                        sg = _viewG;
                    else
                    {
                        sg = Graphics.FromImage(src);
                        own = true;
                    }
                    IntPtr hdcS = sg.GetHdc();
                    try
                    {
                        BitBlt(hdcD, vis.X, vis.Y, vis.Width, vis.Height, hdcS, srcX, srcY, SrcCopy);
                        return;
                    }
                    finally
                    {
                        sg.ReleaseHdc(hdcS);
                        if (own)
                            sg.Dispose();
                    }
                }
                finally
                {
                    dest.ReleaseHdc(hdcD);
                }
            }
            catch (Exception)
            {
            }
        }
        dest.PixelOffsetMode = PixelOffsetMode.None;
        dest.InterpolationMode = InterpolationMode.NearestNeighbor;
        dest.DrawImage(src, vis, srcX, srcY, vis.Width, vis.Height, GraphicsUnit.Pixel);
    }

    bool PanByScrollWindow(int sdx, int sdy)
    {
        if (sdx == 0 && sdy == 0)
            return true;
        try
        {
            if (ScrollWindowEx(Handle, sdx, sdy, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, 0) == 0)
                return false;
            ScrollView(sdx, sdy);
            using var g = CreateGraphics();
            PaintUncovered(g, sdx, sdy);
            return true;
        }
        catch (Exception)
        {
            return false;
        }
    }

    void ScrollView(int sdx, int sdy)
    {
        if (_view == null || _viewG == null)
        {
            _viewDirty = true;
            return;
        }
        try
        {
            if (!OnMono)
            {
                IntPtr hdc = _viewG.GetHdc();
                try
                {
                    BitBlt(hdc, sdx, sdy, _view.Width, _view.Height, hdc, 0, 0, SrcCopy);
                }
                finally
                {
                    _viewG.ReleaseHdc(hdc);
                }
            }
            else
            {
                using var tmp = (Bitmap)_view.Clone();
                _viewG.CompositingMode = CompositingMode.SourceCopy;
                _viewG.PixelOffsetMode = PixelOffsetMode.None;
                _viewG.DrawImageUnscaled(tmp, sdx, sdy);
            }
            _viewDx = ViewDx();
            _viewDy = ViewDy();
        }
        catch (Exception)
        {
            _viewDirty = true;
        }
    }

    void PaintUncovered(Graphics hwnd, int sdx, int sdy)
    {
        int w = ClientSize.Width;
        int h = ClientSize.Height;
        if (sdx > 0)
            FillViewStrip(hwnd, new Rectangle(0, 0, sdx, h));
        else if (sdx < 0)
            FillViewStrip(hwnd, new Rectangle(w + sdx, 0, -sdx, h));
        if (sdy > 0)
            FillViewStrip(hwnd, new Rectangle(0, 0, w, sdy));
        else if (sdy < 0)
            FillViewStrip(hwnd, new Rectangle(0, h + sdy, w, -sdy));
    }

    void FillViewStrip(Graphics hwnd, Rectangle strip)
    {
        strip = Rectangle.Intersect(strip, ClientRectangle);
        if (strip.Width <= 0 || strip.Height <= 0)
            return;
        if (_view != null && _viewG != null && ViewReady())
        {
            RenderBoard(_viewG, strip, withParts: true);
            BlitCache(hwnd, _view, strip, strip.X, strip.Y);
            return;
        }
        PaintVisible(hwnd, strip);
    }

    void DrawHairOn(Graphics g)
    {
        if (OnMono)
        {
            DrawGdiHair(g);
            return;
        }
        try
        {
            IntPtr hdc = g.GetHdc();
            bool ok;
            try
            {
                ok = XorHair(hdc, _last);
            }
            finally
            {
                g.ReleaseHdc(hdc);
            }
            if (!ok)
                DrawGdiHair(g);
        }
        catch (Exception)
        {
            DrawGdiHair(g);
        }
    }

    void DrawGdiHair(Graphics g)
    {
        if (!_crossOn || ClientSize.Width < 2 || ClientSize.Height < 2)
            return;
        var oldSmooth = g.SmoothingMode;
        var oldOffset = g.PixelOffsetMode;
        var oldComp = g.CompositingMode;
        g.SmoothingMode = SmoothingMode.None;
        g.PixelOffsetMode = PixelOffsetMode.None;
        g.CompositingMode = CompositingMode.SourceCopy;
        g.FillRectangle(Brushes.White, 0, _last.Y, ClientSize.Width, 1);
        g.FillRectangle(Brushes.White, _last.X, 0, 1, ClientSize.Height);
        g.SmoothingMode = oldSmooth;
        g.PixelOffsetMode = oldOffset;
        g.CompositingMode = oldComp;
    }

    /// <summary>
    /// GerView 1px XOR: invert one client scanline + one column.
    /// Skip the crossing pixel on the vertical so it is not inverted twice.
    /// </summary>
    bool XorHair(IntPtr hdc, Point p)
    {
        int w = ClientSize.Width;
        int h = ClientSize.Height;
        if (hdc == IntPtr.Zero || w < 2 || h < 2)
            return false;
        bool ok = true;
        if (p.Y >= 0 && p.Y < h)
            ok &= PatBlt(hdc, 0, p.Y, w, 1, DstInvert);
        if (p.X >= 0 && p.X < w)
        {
            if (p.Y > 0)
                ok &= PatBlt(hdc, p.X, 0, 1, p.Y, DstInvert);
            int y1 = p.Y + 1;
            if (y1 < h)
                ok &= PatBlt(hdc, p.X, y1, 1, h - y1, DstInvert);
        }
        return ok;
    }

    void DrawParts(Graphics g)
    {
        using var pad = new Pen(Color.FromArgb(210, 32, 120), 0f);
        using var sel = new Pen(Color.FromArgb(242, 225, 74), 0f);
        using var txt = new SolidBrush(Color.FromArgb(242, 225, 74));
        pad.Width = 1f / Math.Max(ScaleFactorX, 0.01f);
        sel.Width = pad.Width;
        foreach (var p in Parts)
        {
            float bw = (float)(p.W * Ppm);
            float bh = (float)(p.H * Ppm);
            float bx = (float)((p.X - Origin[0]) * Ppm) - bw / 2f;
            float by = (float)((Origin[3] - p.Y) * Ppm) - bh / 2f;
            var r = new RectangleF(bx, by, Math.Max(bw, 1f), Math.Max(bh, 1f));
            g.DrawRectangle(p.Selected ? sel : pad, r.X, r.Y, r.Width, r.Height);
            if (p.Selected)
            {
                float half = (float)(0.2 * Ppm);
                float cx = (float)((p.X - Origin[0]) * Ppm);
                float cy = (float)((Origin[3] - p.Y) * Ppm);
                g.DrawLine(sel, cx - half, cy, cx + half, cy);
                g.DrawLine(sel, cx, cy - half, cx, cy + half);
            }
            if (ShowLabels && !string.IsNullOrEmpty(p.Refdes))
                g.DrawString(p.Refdes, Font, txt, r.X, r.Y);
        }
    }

    protected override void OnMouseWheel(MouseEventArgs e)
    {
        PcbImagePanel_MouseWheel(this, e);
    }

    void PcbImagePanel_MouseWheel(object? sender, MouseEventArgs e)
    {
        if (_board == null || ClientSize.Width < 8)
            return;
        Point client = e.Location;
        PointF board = ClientToBoard(client);
        float next = ScaleFactorX * (e.Delta > 0 ? 1.25f : 0.8f);
        next = Math.Max(0.05f, Math.Min(64f, next));
        HideCross();
        _userZoom = true;
        ScaleFactorX = ScaleFactorY = next;
        SyncScrollSize();
        KeepBoardUnderClient(board, client);
        Invalidate();
        ShowCrossAt(client);
        NotifyCross();
    }

    void PcbImagePanel_Resize(object? sender, EventArgs e)
    {
        Size now = ClientSize;
        if (now.Width < 8 || now.Height < 8)
            return;
        int dw = Math.Abs(now.Width - _lastClient.Width);
        int dh = Math.Abs(now.Height - _lastClient.Height);
        if (_lastClient.Width > 0 && dw < 4 && dh < 4)
            return;
        _lastClient = now;
        HideCross();
        if (!_userZoom)
            FitView();
        else
            SyncScrollSize();
        Invalidate();
        Point client = PointToClient(MousePosition);
        if (ClientRectangle.Contains(client))
            ShowCrossAt(client);
    }

    void PcbImagePanel_Scroll(object? sender, ScrollEventArgs e)
    {
        if (_panning)
            return;
        HideCross();
        Point client = PointToClient(MousePosition);
        if (ClientRectangle.Contains(client))
            ShowCrossAt(client);
    }

    void pcbImagePanel_MouseEnter(object? sender, EventArgs e)
    {
        if (!Focused)
            Focus();
    }

    void PcbImagePanel_MouseDown(object? sender, MouseEventArgs e)
    {
        Focus();
        if (e.Button == MouseButtons.Middle || e.Button == MouseButtons.Right)
        {
            HideMarquee();
            _panning = true;
            _panMouse = e.Location;
            _panScroll = AutoScrollPosition;
            _panNx = -_panScroll.X;
            _panNy = -_panScroll.Y;
            HideCross();
            Cursor = Cursors.SizeAll;
            return;
        }
        if (e.Button == MouseButtons.Left)
        {
            HideMarquee();
            _marquee = true;
            _marqueeOn = false;
            _marqueeA = e.Location;
        }
    }

    void PcbImagePanel_MouseUp(object? sender, MouseEventArgs e)
    {
        if (_panning)
        {
            _panning = false;
            Cursor = Cursors.Default;
            AutoScrollPosition = new Point(_panNx, _panNy);
            Invalidate();
            Update();
            ShowCrossAt(e.Location);
            return;
        }
        if (_marquee && e.Button == MouseButtons.Left)
        {
            HideMarquee();
            _marquee = false;
            int dx = Math.Abs(e.X - _marqueeA.X);
            int dy = Math.Abs(e.Y - _marqueeA.Y);
            if (_marqueeOn && (dx > 3 || dy > 3))
            {
                RectangleF mm = ClientToMmRect(_marqueeA, e.Location);
                SelectInMm(mm);
                MarqueeDone?.Invoke(mm);
                Invalidate();
            }
            else
            {
                SelectAtClient(e.Location);
                Invalidate();
            }
            ShowCrossAt(e.Location);
        }
    }

    void PcbImagePanel_MouseMove(object? sender, MouseEventArgs e)
    {
        if (_panning)
        {
            int odx = ViewDx();
            int ody = ViewDy();
            _panNx = -_panScroll.X - (e.X - _panMouse.X);
            _panNy = -_panScroll.Y - (e.Y - _panMouse.Y);
            if (IsHandleCreated)
            {
                if (!OnMono && PanByScrollWindow(ViewDx() - odx, ViewDy() - ody))
                    return;
                int sdx = ViewDx() - odx;
                int sdy = ViewDy() - ody;
                try
                {
                    ScrollView(sdx, sdy);
                    using var g = CreateGraphics();
                    if (ViewReady() && _view != null)
                    {
                        int w = ClientSize.Width;
                        int h = ClientSize.Height;
                        if (sdx > 0)
                            FillViewStrip(g, new Rectangle(0, 0, sdx, h));
                        else if (sdx < 0)
                            FillViewStrip(g, new Rectangle(w + sdx, 0, -sdx, h));
                        if (sdy > 0)
                            FillViewStrip(g, new Rectangle(0, 0, w, sdy));
                        else if (sdy < 0)
                            FillViewStrip(g, new Rectangle(0, h + sdy, w, -sdy));
                        BlitCache(g, _view, ClientRectangle, 0, 0);
                    }
                    else
                        PaintVisible(g, ClientRectangle);
                }
                catch (Exception)
                {
                    AutoScrollPosition = new Point(_panNx, _panNy);
                }
            }
            return;
        }
        if (_marquee)
        {
            DrawMarquee(_marqueeOn);
            Point origin = PointToScreen(Point.Empty);
            int x0 = origin.X + Math.Min(_marqueeA.X, e.X);
            int y0 = origin.Y + Math.Min(_marqueeA.Y, e.Y);
            _marqueeScreen = new Rectangle(x0, y0, Math.Abs(e.X - _marqueeA.X), Math.Abs(e.Y - _marqueeA.Y));
            _marqueeOn = _marqueeScreen.Width > 2 && _marqueeScreen.Height > 2;
            DrawMarquee(_marqueeOn);
            return;
        }
        ShowCrossAt(e.Location);
        NotifyCross();
    }

    void pcbImagePanel_MouseLeave(object? sender, EventArgs e)
    {
        if (!_panning && !_marquee)
            HideCross();
    }

    void HideMarquee()
    {
        DrawMarquee(_marqueeOn);
        _marqueeOn = false;
    }

    void DrawMarquee(bool show)
    {
        if (!show || _marqueeScreen.Width < 2 || _marqueeScreen.Height < 2)
            return;
        ControlPaint.DrawReversibleFrame(_marqueeScreen, Color.Black, FrameStyle.Dashed);
    }

    void SelectAtClient(Point client)
    {
        MmAtClient(client, out double x, out double y);
        BoardPart? hit = null;
        foreach (var p in Parts)
        {
            if (Math.Abs(p.X - x) <= Math.Max(p.W, 0.4) / 2.0 && Math.Abs(p.Y - y) <= Math.Max(p.H, 0.4) / 2.0)
                hit = p;
        }
        foreach (var p in Parts)
            p.Selected = hit != null && ReferenceEquals(p, hit);
        _overlayDirty = true;
        _viewDirty = true;
    }

    public void SelectInMm(RectangleF mm)
    {
        foreach (var p in Parts)
            p.Selected = mm.Contains((float)p.X, (float)p.Y);
        _overlayDirty = true;
        _viewDirty = true;
    }

    public void SelectAll()
    {
        foreach (var p in Parts)
            p.Selected = true;
        InvalidateOverlay();
    }

    public void InvalidateOverlay()
    {
        _overlayDirty = true;
        _viewDirty = true;
        if (IsHandleCreated)
            Invalidate();
    }

    void NotifyCross()
    {
        int t = Environment.TickCount;
        if (t - _hudTick < 32 && t >= _hudTick)
            return;
        _hudTick = t;
        CrossMoved?.Invoke(_last);
    }

    void ShowCrossAt(Point client)
    {
        if (_crossOn && client == _last)
            return;
        Point old = _last;
        bool was = _crossOn;
        _last = client;
        _crossOn = true;
        if (!IsHandleCreated)
            return;
        try
        {
            if (OnMono)
            {
                using var g = CreateGraphics();
                if (was)
                    RestoreHair(g, old);
                DrawGdiHair(g);
            }
            else
            {
                IntPtr hdc = GetDC(Handle);
                if (hdc == IntPtr.Zero)
                    throw new InvalidOperationException("GetDC");
                try
                {
                    if (!ViewReady())
                    {
                        EnsureView();
                        PresentViewHdc(hdc);
                    }
                    else if (was)
                        RestoreHairHdc(hdc, old);
                    if (!XorHair(hdc, _last))
                        DrawWhiteHair(hdc, _last);
                }
                finally
                {
                    ReleaseDC(Handle, hdc);
                }
            }
        }
        catch (Exception)
        {
            Invalidate();
        }
    }

    void HideCross()
    {
        if (!_crossOn)
            return;
        _crossOn = false;
        if (!IsHandleCreated)
            return;
        try
        {
            if (OnMono)
            {
                using var g = CreateGraphics();
                RestoreHair(g, _last);
            }
            else
            {
                IntPtr hdc = GetDC(Handle);
                if (hdc == IntPtr.Zero)
                    throw new InvalidOperationException("GetDC");
                try
                {
                    if (!ViewReady())
                    {
                        EnsureView();
                        PresentViewHdc(hdc);
                    }
                    else
                        RestoreHairHdc(hdc, _last);
                }
                finally
                {
                    ReleaseDC(Handle, hdc);
                }
            }
        }
        catch (Exception)
        {
            Invalidate();
        }
    }

    /// <summary>Blit the cached board back over the old 1px hair. No Invalidate, no DrawParts.</summary>
    void RestoreHair(Graphics g, Point p)
    {
        if (!ViewReady())
            EnsureView();
        int w = Math.Max(ClientSize.Width, 1);
        int h = Math.Max(ClientSize.Height, 1);
        PaintVisible(g, new Rectangle(0, p.Y - 1, w, 3), blitOnly: true);
        PaintVisible(g, new Rectangle(p.X - 1, 0, 3, h), blitOnly: true);
    }

    void RestoreHairHdc(IntPtr hdc, Point p)
    {
        if (hdc == IntPtr.Zero)
            return;
        if (!ViewReady())
            EnsureView();
        if (!ViewReady() || _view == null || _viewG == null)
            return;
        int w = Math.Max(ClientSize.Width, 1);
        int h = Math.Max(ClientSize.Height, 1);
        int y = Math.Max(0, p.Y - 1);
        int x = Math.Max(0, p.X - 1);
        int bh = Math.Min(3, h - y);
        int bw = Math.Min(3, w - x);
        IntPtr src = _viewG.GetHdc();
        try
        {
            if (bh > 0)
                BitBlt(hdc, 0, y, w, bh, src, 0, y, SrcCopy);
            if (bw > 0)
                BitBlt(hdc, x, 0, bw, h, src, x, 0, SrcCopy);
        }
        finally
        {
            _viewG.ReleaseHdc(src);
        }
    }

    void PresentViewHdc(IntPtr hdc)
    {
        if (!ViewReady() || _view == null || _viewG == null || hdc == IntPtr.Zero)
            return;
        IntPtr src = _viewG.GetHdc();
        try
        {
            BitBlt(hdc, 0, 0, _view.Width, _view.Height, src, 0, 0, SrcCopy);
        }
        finally
        {
            _viewG.ReleaseHdc(src);
        }
    }

    bool DrawWhiteHair(IntPtr hdc, Point p)
    {
        int w = ClientSize.Width;
        int h = ClientSize.Height;
        if (hdc == IntPtr.Zero || w < 2 || h < 2)
            return false;
        bool ok = true;
        if (p.Y >= 0 && p.Y < h)
            ok &= PatBlt(hdc, 0, p.Y, w, 1, Whiteness);
        if (p.X >= 0 && p.X < w)
            ok &= PatBlt(hdc, p.X, 0, 1, h, Whiteness);
        return ok;
    }

    /// <summary>GerView.dll DrawMouseCross: 1px full-span hair in client space (viewport, not a child widget).</summary>
    public void DrawMouseCross(Point client, bool show)
    {
        if (show)
            ShowCrossAt(client);
        else
            HideCross();
    }
}

sealed class BoardPart
{
    public string Refdes = "";
    public double X;
    public double Y;
    public double Rot;
    public double W;
    public double H;
    public int Pads;
    public double Score;
    public string Match = "";
    public string Ocr = "";
    public string Part = "";
    public string Lib = "";
    public string Mat = "";
    public bool Selected;
}
