using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

/// <summary>
/// GerView pcbImagePanel 1:1: Paint is Clear(Black) + DrawImage(_board).
/// Fit downsamples onto the hwnd DC. Zoom upsamples into a 24bpp frame
/// then PresentFrame 1:1. Vector AA tiles are LockBits-copied (libgdiplus
/// DrawImage 32→24 paints black). Hair is 1px FillRectangle.
/// </summary>
sealed class BoardPanel : Panel
{
    Bitmap? _board;
    Bitmap? _aa;
    Bitmap? _frame;
    Bitmap? _scratch;
    Graphics? _frameG;
    RectangleF _aaSrc;
    float _aaSx;
    float _aaSy;
    Point _last;
    bool _crossOn;
    bool _xorVisible;
    Point _xorAt;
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
    Point _marqueeB;
    Size _lastClient;
    Size _virt = new Size(1, 1);
    Point _scroll;
    int _hudTick;
    bool _hidingBars;
    readonly Timer _findTimer = new() { Interval = 280 };
    bool _findPulse;
    int _findPulseLeft;
    public float ScaleFactorX = 1f;
    public float ScaleFactorY = 1f;
    public Point CrossLocation => _last;
    public Point MouseMovePos => _last;
    public const double SelectCrossMm = 0.2;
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
            if (IsHandleCreated)
                Invalidate();
        }
    }
    public readonly List<BoardPart> Parts = new();
    public readonly List<GraphicPad> GraphicPads = new();
    public readonly List<BoardPart> ArrayGhosts = new();
    public bool LockCross;
    public bool AbsStatus;
    public bool HideArray;
    public bool GraphicMode;
    public string GraphicLayer = "";
    public bool GraphicLayerVisible = true;
    public bool FollowRot;
    public bool AdditiveMarquee;
    public bool CoordLayerOn = true;
    public string ClickTool = "select";
    public double CadScale = 1;
    public double CadMx = 1;
    public double CadMy = 1;
    public double CadRot;
    public double CadOffX;
    public double CadOffY;
    public double PcbW;
    public double PcbH;
    public double PcbOx;
    public double PcbOy;
    public double BoardEntryDeg { get; set; }
    public string ProductionLine = "";
    public Point MouseClient => _mouse;
    Point _mouse;
    public event Action<Point>? CrossMoved;
    public event Action<string>? ToolFlash;
    public event Action<RectangleF>? MarqueeDone;
    public event Action? ViewIdle;
    const int DstInvert = 0x00550009;

    public void CadWorld(BoardPart p, out double x, out double y)
    {
        x = p.X * CadScale;
        y = p.Y * CadScale;
        x *= CadMx;
        y *= CadMy;
        if (Math.Abs(CadRot) > 1e-12)
        {
            double rad = CadRot * Math.PI / 180.0;
            double c = Math.Cos(rad), s = Math.Sin(rad);
            double nx = x * c - y * s;
            double ny = x * s + y * c;
            x = nx;
            y = ny;
        }
        x += CadOffX;
        y += CadOffY;
    }

    public void CadDrawSize(BoardPart p, out double w, out double h)
    {
        CadBodySize(p, out w, out h);
        double a = Math.Abs(CadRot);
        a = a - Math.Floor(a / 180.0) * 180.0;
        if (Math.Abs(a - 90.0) < 0.5)
        {
            double t = w;
            w = h;
            h = t;
        }
    }

    public void CadBodySize(BoardPart p, out double w, out double h)
    {
        w = Math.Abs(p.W * CadScale);
        h = Math.Abs(p.H * CadScale);
    }

    public void ResetCadOverlay()
    {
        CadScale = 1;
        CadMx = 1;
        CadMy = 1;
        CadRot = 0;
        CadOffX = 0;
        CadOffY = 0;
    }

    [DllImport("gdi32.dll")]
    static extern bool PatBlt(IntPtr hdc, int x, int y, int w, int h, int rop);

    [DllImport("user32.dll")]
    static extern int ScrollWindowEx(IntPtr hWnd, int dx, int dy, IntPtr prcScroll, IntPtr prcClip, IntPtr hrgnUpdate, IntPtr prcUpdate, uint flags);

    [DllImport("user32.dll")]
    static extern bool ShowScrollBar(IntPtr hWnd, int wBar, bool bShow);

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
        DoubleBuffered = true;
        AutoScroll = false;
        SetStyle(
            ControlStyles.UserPaint
                | ControlStyles.AllPaintingInWmPaint
                | ControlStyles.Opaque
                | ControlStyles.OptimizedDoubleBuffer,
            true);
        UpdateStyles();
        MouseMove += PcbImagePanel_MouseMove;
        MouseLeave += pcbImagePanel_MouseLeave;
        MouseDown += PcbImagePanel_MouseDown;
        MouseUp += PcbImagePanel_MouseUp;
        MouseEnter += pcbImagePanel_MouseEnter;
        Paint += PcbImagePanel_Paint;
        Resize += PcbImagePanel_Resize;
        Scroll += PcbImagePanel_Scroll;
        HandleCreated += (_, _) => HideScrollBars();
        _findTimer.Tick += (_, _) => OnFindPulseTick();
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

    public bool Negative;
    public Image? BoardImage => _board;

    bool UseFrameCache()
    {
        // libgdiplus: downsample into a 24bpp Bitmap paints black; blit to the
        // hwnd DC works. Upsample to the hwnd DC paints black; 24bpp frame +
        // 1:1 PresentFrame works. Vector AA is copied with LockBits, never DrawImage.
        return ScaleFactorX > 1.02f || (_aa != null && !_panning);
    }

    void HideScrollBars()
    {
        if (_hidingBars)
            return;
        _hidingBars = true;
        try
        {
            try
            {
                HScroll = false;
                VScroll = false;
            }
            catch (Exception)
            {
            }
            try
            {
                HorizontalScroll.Visible = false;
                VerticalScroll.Visible = false;
            }
            catch (Exception)
            {
            }
            if (!IsHandleCreated)
                return;
            try
            {
                ShowScrollBar(Handle, 3, false);
            }
            catch (Exception)
            {
            }
        }
        finally
        {
            _hidingBars = false;
        }
    }

    public void SetBoard(Bitmap? bmp, bool keepMarks = false)
    {
        HideCross();
        DropAa();
        DropFrame();
        var old = _board;
        _board = bmp;
        old?.Dispose();
        foreach (var gp in GraphicPads)
            gp.Tint = Color.Empty;
        if (!keepMarks)
        {
            _userZoom = false;
            ShowMarkers = false;
            ShowLabels = false;
            Parts.Clear();
            FitView();
        }
        Invalidate();
    }

    void DropFrame()
    {
        _frameG?.Dispose();
        _frameG = null;
        var a = _frame;
        var b = _scratch;
        _frame = null;
        _scratch = null;
        a?.Dispose();
        b?.Dispose();
    }

    void DropAa()
    {
        var old = _aa;
        _aa = null;
        old?.Dispose();
    }

    public bool SetAaTile(Bitmap? bmp, RectangleF srcBoard)
    {
        if (bmp == null)
        {
            DropAa();
            if (IsHandleCreated)
                Invalidate();
            return false;
        }
        Bitmap copy;
        try
        {
            copy = CopyRgb24(bmp);
        }
        catch (Exception)
        {
            return false;
        }
        if (!Rgb24HasSignal(copy))
        {
            copy.Dispose();
            return false;
        }
        var old = _aa;
        _aa = copy;
        old?.Dispose();
        _aaSrc = srcBoard;
        _aaSx = ScaleFactorX;
        _aaSy = ScaleFactorY;
        if (IsHandleCreated)
        {
            Invalidate();
            Update();
            try
            {
                using var g = CreateGraphics();
                PaintBoard(g);
                if (_crossOn)
                    DrawGdiHair(g);
            }
            catch (Exception)
            {
            }
        }
        return true;
    }

    static Bitmap CopyRgb24(Bitmap src)
    {
        var dst = new Bitmap(src.Width, src.Height, PixelFormat.Format24bppRgb);
        BlitRgb24(src, dst, 0, 0, new Rectangle(0, 0, src.Width, src.Height));
        return dst;
    }

    static bool Rgb24HasSignal(Bitmap bmp)
    {
        var data = bmp.LockBits(
            new Rectangle(0, 0, bmp.Width, bmp.Height),
            ImageLockMode.ReadOnly,
            PixelFormat.Format24bppRgb);
        try
        {
            int w = bmp.Width;
            int h = bmp.Height;
            byte[] row = new byte[Math.Max(Math.Abs(data.Stride), w * 3)];
            for (int y = 0; y < h; y++)
            {
                Marshal.Copy(IntPtr.Add(data.Scan0, y * data.Stride), row, 0, w * 3);
                for (int i = 0; i < w * 3; i++)
                {
                    if (row[i] > 16)
                        return true;
                }
            }
            return false;
        }
        finally
        {
            bmp.UnlockBits(data);
        }
    }

    static void BlitRgb24(Bitmap src, Bitmap dst, int dx, int dy, Rectangle clip)
    {
        var dest = Rectangle.Intersect(
            Rectangle.Intersect(new Rectangle(dx, dy, src.Width, src.Height), clip),
            new Rectangle(0, 0, dst.Width, dst.Height));
        if (dest.Width <= 0 || dest.Height <= 0)
            return;
        int sx0 = dest.X - dx;
        int sy0 = dest.Y - dy;
        PixelFormat srcFmt = src.PixelFormat;
        int srcBpp = Image.GetPixelFormatSize(srcFmt) / 8;
        if (srcBpp < 3)
            return;
        var srcData = src.LockBits(
            new Rectangle(sx0, sy0, dest.Width, dest.Height),
            ImageLockMode.ReadOnly,
            srcFmt);
        var dstData = dst.LockBits(dest, ImageLockMode.WriteOnly, PixelFormat.Format24bppRgb);
        try
        {
            int copySrc = dest.Width * srcBpp;
            int copyDst = dest.Width * 3;
            byte[] sbuf = new byte[Math.Max(Math.Abs(srcData.Stride), copySrc)];
            byte[] dbuf = new byte[copyDst];
            for (int y = 0; y < dest.Height; y++)
            {
                IntPtr sRow = IntPtr.Add(srcData.Scan0, y * srcData.Stride);
                IntPtr dRow = IntPtr.Add(dstData.Scan0, y * dstData.Stride);
                Marshal.Copy(sRow, sbuf, 0, copySrc);
                if (srcBpp == 3)
                    Marshal.Copy(sbuf, 0, dRow, copyDst);
                else
                {
                    for (int x = 0; x < dest.Width; x++)
                    {
                        dbuf[x * 3] = sbuf[x * srcBpp];
                        dbuf[x * 3 + 1] = sbuf[x * srcBpp + 1];
                        dbuf[x * 3 + 2] = sbuf[x * srcBpp + 2];
                    }
                    Marshal.Copy(dbuf, 0, dRow, copyDst);
                }
            }
        }
        finally
        {
            src.UnlockBits(srcData);
            dst.UnlockBits(dstData);
        }
    }

    public bool VisibleBoard(out RectangleF src, out Size dest)
    {
        src = RectangleF.Empty;
        dest = Size.Empty;
        if (_board == null || ClientSize.Width < 8 || ClientSize.Height < 8)
            return false;
        int dx = ViewDx();
        int dy = ViewDy();
        int dw = Math.Max(1, (int)Math.Round(_board.Width * (double)ScaleFactorX));
        int dh = Math.Max(1, (int)Math.Round(_board.Height * (double)ScaleFactorY));
        var vis = Rectangle.Intersect(new Rectangle(dx, dy, dw, dh), ClientRectangle);
        if (vis.Width < 8 || vis.Height < 8)
            return false;
        float sx = Math.Max(ScaleFactorX, 1e-4f);
        float sy = Math.Max(ScaleFactorY, 1e-4f);
        src = new RectangleF((vis.X - dx) / sx, (vis.Y - dy) / sy, vis.Width / sx, vis.Height / sy);
        dest = vis.Size;
        return true;
    }

    public void SyncScrollSize()
    {
        int w = 1;
        int h = 1;
        if (_board != null)
        {
            w = Math.Max(1, (int)Math.Ceiling(_board.Width * (double)ScaleFactorX));
            h = Math.Max(1, (int)Math.Ceiling(_board.Height * (double)ScaleFactorY));
        }
        _virt = new Size(w, h);
        ClampScroll();
        HideScrollBars();
    }

    void ClampScroll()
    {
        int maxX = Math.Max(0, _virt.Width - Math.Max(ClientSize.Width, 1));
        int maxY = Math.Max(0, _virt.Height - Math.Max(ClientSize.Height, 1));
        _scroll = new Point(
            Math.Max(0, Math.Min(_scroll.X, maxX)),
            Math.Max(0, Math.Min(_scroll.Y, maxY)));
    }

    int ViewDx()
    {
        return _panning ? -_panNx : -_scroll.X;
    }

    int ViewDy()
    {
        return _panning ? -_panNy : -_scroll.Y;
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
            _scroll = Point.Empty;
            DropFrame();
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
        return new PointF((client.X - ViewDx()) / sx, (client.Y - ViewDy()) / sy);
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
        _scroll = new Point(sx, sy);
        ClampScroll();
    }

    protected override void OnPaintBackground(PaintEventArgs e)
    {
    }

    /// <summary>
    /// GerView paint: board then 1px hair in the same Graphics.
    /// Hair is drawn here (not hwnd XOR) so double-buffer present cannot strobe.
    /// </summary>
    protected override void OnPaint(PaintEventArgs e)
    {
        _xorVisible = false;
        base.OnPaint(e);
        DrawMarqueeGdi(e.Graphics);
        if (_crossOn)
            DrawGdiHair(e.Graphics);
    }

    void PcbImagePanel_Paint(object? sender, PaintEventArgs e)
    {
        PaintBoard(e.Graphics, e.ClipRectangle.IsEmpty ? ClientRectangle : e.ClipRectangle);
    }

    void EnsureFrame()
    {
        int cw = Math.Max(ClientSize.Width, 1);
        int ch = Math.Max(ClientSize.Height, 1);
        if (_frame != null && _frame.Width == cw && _frame.Height == ch && _frameG != null)
            return;
        DropFrame();
        _frame = new Bitmap(cw, ch, PixelFormat.Format24bppRgb);
        _scratch = new Bitmap(cw, ch, PixelFormat.Format24bppRgb);
        _frameG = Graphics.FromImage(_frame);
        _frameG.Clear(Color.Black);
    }

    void PresentFrame(Graphics dest, Rectangle clip)
    {
        if (_frame == null)
            return;
        dest.PixelOffsetMode = PixelOffsetMode.None;
        dest.InterpolationMode = InterpolationMode.NearestNeighbor;
        dest.DrawImage(_frame, clip, clip.X, clip.Y, clip.Width, clip.Height, GraphicsUnit.Pixel);
    }

    /// <summary>
    /// GerView pcbImagePanel_Paint: fill black + DrawImage(_board) at scroll*scale.
    /// NearestNeighbor keeps copper pixels sharp while zooming; vector AA
    /// overlays after idle (smt-mes: fast blit during wheel, full redraw after).
    /// </summary>
    void PaintBoard(Graphics g)
    {
        PaintBoard(g, ClientRectangle);
    }

    void PaintBoard(Graphics g, Rectangle clip)
    {
        clip = Rectangle.Intersect(clip, ClientRectangle);
        if (clip.Width <= 0 || clip.Height <= 0)
            return;
        if (!UseFrameCache())
        {
            PaintBoardInto(g, clip);
            return;
        }
        EnsureFrame();
        bool aa = !_panning && _aa != null && Math.Abs(_aaSx - ScaleFactorX) < 1e-4f;
        if (aa)
            PaintAaFrame(clip);
        else
            PaintBoardInto(_frameG!, clip);
        PresentFrame(g, clip);
    }

    bool ShouldDrawParts()
    {
        return GraphicPads.Count > 0 || (_showMarkers && (Parts.Count > 0 || PcbW > 0.01));
    }

    void DrawBoardVis(Graphics g, Rectangle vis, int dx, int dy, float sx, float sy)
    {
        if (_board == null || vis.Width <= 0 || vis.Height <= 0)
            return;
        float srcX = (vis.X - dx) / sx;
        float srcY = (vis.Y - dy) / sy;
        float srcW = vis.Width / sx;
        float srcH = vis.Height / sy;
        g.InterpolationMode = InterpolationMode.NearestNeighbor;
        g.PixelOffsetMode = PixelOffsetMode.None;
        if (Negative)
        {
            using var ia = new ImageAttributes();
            ia.SetColorMatrix(new ColorMatrix(new float[][]
            {
                new float[] { -1, 0, 0, 0, 0 },
                new float[] { 0, -1, 0, 0, 0 },
                new float[] { 0, 0, -1, 0, 0 },
                new float[] { 0, 0, 0, 1, 0 },
                new float[] { 1, 1, 1, 0, 1 },
            }));
            g.DrawImage(_board, vis, srcX, srcY, srcW, srcH, GraphicsUnit.Pixel, ia);
        }
        else
            g.DrawImage(_board, vis, srcX, srcY, srcW, srcH, GraphicsUnit.Pixel);
    }

    void OverlayAa(Graphics g, int dx, int dy, float sx, float sy)
    {
        if (_aa == null)
            return;
        if (Math.Abs(_aaSx - ScaleFactorX) < 1e-4f)
        {
            int ax = dx + (int)Math.Round(_aaSrc.X * sx);
            int ay = dy + (int)Math.Round(_aaSrc.Y * sy);
            g.PixelOffsetMode = PixelOffsetMode.None;
            g.InterpolationMode = InterpolationMode.NearestNeighbor;
            g.DrawImageUnscaled(_aa, ax, ay);
            return;
        }
        // Scale changed: skip stale AA. Bicubic-stretching it is the
        // "zoom then instantly blur" path. Idle tile replaces it.
    }

    void PaintAaFrame(Rectangle clip)
    {
        if (_frame == null || _aa == null)
            return;
        int dx = ViewDx();
        int dy = ViewDy();
        float sx = Math.Max(ScaleFactorX, 1e-4f);
        float sy = Math.Max(ScaleFactorY, 1e-4f);
        int ax = dx + (int)Math.Round(_aaSrc.X * sx);
        int ay = dy + (int)Math.Round(_aaSrc.Y * sy);
        _frameG?.Dispose();
        _frameG = null;
        using (var g = Graphics.FromImage(_frame))
        {
            if (clip.Contains(ClientRectangle))
                g.Clear(Color.Black);
            else
            {
                using var bg = new SolidBrush(Color.Black);
                g.FillRectangle(bg, clip);
            }
            if (_board != null)
            {
                int dw = Math.Max(1, (int)Math.Round(_board.Width * (double)ScaleFactorX));
                int dh = Math.Max(1, (int)Math.Round(_board.Height * (double)ScaleFactorY));
                var dest = new Rectangle(dx, dy, dw, dh);
                Rectangle vis = Rectangle.Intersect(dest, clip);
                if (vis.Width > 0 && vis.Height > 0)
                    DrawBoardVis(g, vis, dx, dy, sx, sy);
            }
        }
        BlitRgb24(_aa, _frame, ax, ay, clip);
        _frameG = Graphics.FromImage(_frame);
        if (ShouldDrawParts())
        {
            var oldClip = _frameG.Clip;
            _frameG.SetClip(clip, CombineMode.Intersect);
            _frameG.SmoothingMode = SmoothingMode.HighQuality;
            _frameG.PixelOffsetMode = PixelOffsetMode.Default;
            _frameG.CompositingQuality = CompositingQuality.Default;
            _frameG.TranslateTransform(dx, dy);
            _frameG.ScaleTransform(ScaleFactorX, ScaleFactorY);
            DrawParts(_frameG);
            _frameG.ResetTransform();
            _frameG.SmoothingMode = SmoothingMode.None;
            _frameG.PixelOffsetMode = PixelOffsetMode.None;
            _frameG.CompositingQuality = CompositingQuality.HighSpeed;
            _frameG.Clip = oldClip;
        }
    }

    void PaintBoardInto(Graphics g, Rectangle clip)
    {
        clip = Rectangle.Intersect(clip, ClientRectangle);
        if (clip.Width <= 0 || clip.Height <= 0)
            return;
        g.InterpolationMode = InterpolationMode.NearestNeighbor;
        g.PixelOffsetMode = PixelOffsetMode.None;
        g.CompositingQuality = CompositingQuality.HighSpeed;
        g.SmoothingMode = SmoothingMode.None;
        if (clip.Contains(ClientRectangle))
            g.Clear(Color.Black);
        else
        {
            using var bg = new SolidBrush(Color.Black);
            g.FillRectangle(bg, clip);
        }
        if (_board == null)
            return;
        var oldClip = g.Clip;
        g.SetClip(clip, CombineMode.Intersect);
        int dx = ViewDx();
        int dy = ViewDy();
        int dw = Math.Max(1, (int)Math.Round(_board.Width * (double)ScaleFactorX));
        int dh = Math.Max(1, (int)Math.Round(_board.Height * (double)ScaleFactorY));
        var dest = new Rectangle(dx, dy, dw, dh);
        Rectangle vis = Rectangle.Intersect(dest, clip);
        float sx = Math.Max(ScaleFactorX, 1e-4f);
        float sy = Math.Max(ScaleFactorY, 1e-4f);
        bool haveAa = _aa != null && Math.Abs(_aaSx - ScaleFactorX) < 1e-4f;
        if (vis.Width > 0 && vis.Height > 0)
        {
            DrawBoardVis(g, vis, dx, dy, sx, sy);
            OverlayAa(g, dx, dy, sx, sy);
        }
        if (ShouldDrawParts())
        {
            // GerView/GerberVS ScaleAndTranslate: SmoothingMode from RenderQuality,
            // then ScaleTransform in world units. HighQuality == AntiAlias; they
            // do not set PixelOffsetMode.HighQuality.
            g.SmoothingMode = SmoothingMode.HighQuality;
            g.PixelOffsetMode = PixelOffsetMode.Default;
            g.CompositingQuality = CompositingQuality.Default;
            g.TranslateTransform(dx, dy);
            g.ScaleTransform(ScaleFactorX, ScaleFactorY);
            if (!haveAa && ScaleFactorX > 1.02f)
                DrawPadEdgesAa(g);
            DrawParts(g);
            g.ResetTransform();
            g.SmoothingMode = SmoothingMode.None;
            g.PixelOffsetMode = PixelOffsetMode.None;
            g.CompositingQuality = CompositingQuality.HighSpeed;
        }
        g.Clip = oldClip;
    }

    bool PanByScrollWindow(int sdx, int sdy)
    {
        if (sdx == 0 && sdy == 0)
            return true;
        if (!UseFrameCache() || ScaleFactorX <= 1.02f)
            return false;
        int w = ClientSize.Width;
        int h = ClientSize.Height;
        if (Math.Abs(sdx) >= w || Math.Abs(sdy) >= h)
            return false;
        try
        {
            EnsureFrame();
            if (_frame == null || _scratch == null)
                return false;
            _frameG?.Dispose();
            _frameG = null;
            using (var g = Graphics.FromImage(_scratch))
            {
                g.Clear(Color.Black);
                g.CompositingMode = CompositingMode.SourceCopy;
                g.PixelOffsetMode = PixelOffsetMode.None;
                g.DrawImageUnscaled(_frame, sdx, sdy);
            }
            var swap = _frame;
            _frame = _scratch;
            _scratch = swap;
            _frameG = Graphics.FromImage(_frame);
            if (sdx > 0)
                PaintBoardInto(_frameG, new Rectangle(0, 0, sdx, h));
            else if (sdx < 0)
                PaintBoardInto(_frameG, new Rectangle(w + sdx, 0, -sdx, h));
            if (sdy > 0)
                PaintBoardInto(_frameG, new Rectangle(0, 0, w, sdy));
            else if (sdy < 0)
                PaintBoardInto(_frameG, new Rectangle(0, h + sdy, w, -sdy));
            using var hwnd = CreateGraphics();
            PresentFrame(hwnd, ClientRectangle);
            return true;
        }
        catch (Exception)
        {
            DropFrame();
            return false;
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
        DrawPcbFrame(g, pad.Width);
        using var glowPad = new SolidBrush(Color.FromArgb(90, 255, 255, 255));
        foreach (var gp in GraphicPads)
        {
            if (!gp.Selected) continue;
            if (!PassesGraphicLayer(gp)) continue;
            var outline = ScreenPoly(gp);
            if (outline.Length >= 3)
            {
                g.FillPolygon(glowPad, outline, FillMode.Winding);
                g.DrawPolygon(sel, outline);
            }
            else
            {
                float gw = (float)(Math.Max(gp.W, 0.2) * Ppm);
                float gh = (float)(Math.Max(gp.H, 0.2) * Ppm);
                float gx = (float)((gp.X - Origin[0]) * Ppm) - gw / 2f;
                float gy = (float)((Origin[3] - gp.Y) * Ppm) - gh / 2f;
                g.FillRectangle(glowPad, gx, gy, Math.Max(gw, 1f), Math.Max(gh, 1f));
                g.DrawRectangle(sel, gx, gy, Math.Max(gw, 1f), Math.Max(gh, 1f));
            }
        }
        foreach (var p in Parts)
        {
            if (HideArray && IsArrayCopy(p.Refdes))
                continue;
            CadWorld(p, out double px, out double py);
            CadBodySize(p, out double pw, out double ph);
            double deg = p.Rot + CadRot;
            PointF[] box = WorldBoxScreen(px, py, pw, ph, deg);
            if (_findPulse && p.Selected)
            {
                using var glow = new SolidBrush(Color.FromArgb(160, 242, 225, 74));
                g.FillPolygon(glow, box, FillMode.Winding);
            }
            g.DrawPolygon(p.Selected ? sel : pad, box);
            DrawPolarDot(g, p, px, py, pw, ph, deg, sel);
            if (p.Selected)
            {
                float half = (float)(SelectCrossMm * Ppm);
                float cx = (float)((px - Origin[0]) * Ppm);
                float cy = (float)((Origin[3] - py) * Ppm);
                g.DrawLine(sel, cx - half, cy, cx + half, cy);
                g.DrawLine(sel, cx, cy - half, cx, cy + half);
            }
            if (ShowLabels && !string.IsNullOrEmpty(p.Refdes))
                g.DrawString(p.Refdes, Font, txt, box[0].X, box[0].Y);
        }
        if (!HideArray && ArrayGhosts.Count > 0)
        {
            using var ghost = new Pen(Color.FromArgb(120, 242, 225, 74), 0f);
            ghost.Width = pad.Width;
            ghost.DashStyle = DashStyle.Dash;
            foreach (var p in ArrayGhosts)
            {
                CadWorld(p, out double gx, out double gy);
                CadBodySize(p, out double gw, out double gh);
                PointF[] box = WorldBoxScreen(gx, gy, gw, gh, p.Rot + CadRot);
                g.DrawPolygon(ghost, box);
            }
        }
    }

    /// <summary>
    /// GerView/GerberVS flash at the current zoom: GraphicsPath by aperture
    /// type (AddEllipse / AddRectangle / CreateOblongPath / AddPolygon), then
    /// FillPath. SmoothingMode is already HighQuality from ScaleAndTranslate.
    /// </summary>
    void DrawPadEdgesAa(Graphics g)
    {
        if (GraphicPads.Count == 0)
            return;
        EnsurePadTints();
        Color last = Color.Empty;
        SolidBrush? fill = null;
        try
        {
            foreach (var gp in GraphicPads)
            {
                if (!ShouldAaFill(gp))
                    continue;
                Color tint = gp.Tint.IsEmpty ? Color.FromArgb(210, 32, 120) : gp.Tint;
                if (tint.R < 8 && tint.G < 8 && tint.B < 8)
                    continue;
                if (fill == null || tint.ToArgb() != last.ToArgb())
                {
                    fill?.Dispose();
                    fill = new SolidBrush(tint);
                    last = tint;
                }
                DrawOnePadFill(g, gp, fill);
            }
        }
        finally
        {
            fill?.Dispose();
        }
    }

    static bool ShouldAaFill(GraphicPad gp)
    {
        return gp.Kind == null
            || gp.Kind.Length == 0
            || !string.Equals(gp.Kind, "path", StringComparison.OrdinalIgnoreCase);
    }

    void DrawOnePadFill(Graphics g, GraphicPad gp, Brush fill)
    {
        float gw = (float)(Math.Abs(gp.W) * Ppm);
        float gh = (float)(Math.Abs(gp.H) * Ppm);
        if (gw < 0.15f && gh < 0.15f)
            return;
        float cx = (float)((gp.X - Origin[0]) * Ppm);
        float cy = (float)((Origin[3] - gp.Y) * Ppm);
        string kind = (gp.Kind ?? "").Trim().ToUpperInvariant();
        var state = g.Save();
        try
        {
            g.TranslateTransform(cx, cy);
            using var path = new GraphicsPath();
            path.FillMode = FillMode.Alternate;
            // GerberVS GerberDraw.RenderImageToTarget Flash: C AddEllipse(p0),
            // R AddRectangle, O CreateOblongPath, P CreatePolygonPath, else macro outline.
            if (kind == "C")
            {
                float d = Math.Max(Math.Max(gw, gh), 0.2f);
                path.AddEllipse(-d / 2f, -d / 2f, d, d);
            }
            else if (kind == "R")
                path.AddRectangle(new RectangleF(-gw / 2f, -gh / 2f, Math.Max(gw, 0.2f), Math.Max(gh, 0.2f)));
            else if (kind == "O")
                CreateOblongPath(path, Math.Max(gw, 0.2f), Math.Max(gh, 0.2f));
            else if (kind == "P")
            {
                var outline = ScreenPoly(gp);
                if (outline.Length >= 3)
                    path.AddPolygon(LocalOutline(outline, cx, cy));
                else
                    CreatePolygonPath(path, Math.Max(gw, gh), 6, 0f);
            }
            else
            {
                var outline = ScreenPoly(gp);
                if (outline.Length >= 3)
                    path.AddPolygon(LocalOutline(outline, cx, cy));
                else
                    path.AddRectangle(new RectangleF(-gw / 2f, -gh / 2f, Math.Max(gw, 0.2f), Math.Max(gh, 0.2f)));
            }
            if (path.PointCount > 0)
                g.FillPath(fill, path);
        }
        finally
        {
            g.Restore(state);
        }
    }

    static PointF[] LocalOutline(PointF[] outline, float cx, float cy)
    {
        var local = new PointF[outline.Length];
        for (int i = 0; i < outline.Length; i++)
            local[i] = new PointF(outline[i].X - cx, outline[i].Y - cy);
        return local;
    }

    /// <summary>
    /// GerberVS CreateOblongPath (BSD-3, Milton Neal / gerbv): stadium from two arcs.
    /// </summary>
    static void CreateOblongPath(GraphicsPath path, float width, float height)
    {
        float left = -(width / 2);
        float top = -(height / 2);
        var location = new PointF(left, top);
        if (width > height)
        {
            float diameter = height;
            var sizeF = new SizeF(diameter, diameter);
            var arc = new RectangleF(location, sizeF);
            path.AddArc(arc, 90, 180);
            arc.X = (left + width) - diameter;
            path.AddArc(arc, 270, 180);
        }
        else if (width < height)
        {
            float diameter = width;
            var sizeF = new SizeF(diameter, diameter);
            var arc = new RectangleF(location, sizeF);
            path.AddArc(arc, 180, 180);
            arc.Y = (top + height) - diameter;
            path.AddArc(arc, 0, 180);
        }
        else
            path.AddEllipse(left, top, width, height);
        path.CloseFigure();
    }

    /// <summary>GerberVS CreatePolygonPath: regular n-gon on the flash diameter.</summary>
    static void CreatePolygonPath(GraphicsPath path, float diameter, float numberOfSides, float rotation)
    {
        int n = Math.Max(3, (int)numberOfSides);
        var points = new PointF[n];
        points[0] = new PointF(diameter / 2f, 0f);
        for (int i = 1; i < n; i++)
        {
            double angle = (double)i / n * Math.PI * 2.0;
            points[i] = new PointF(
                (float)(Math.Cos(angle) * diameter / 2.0),
                (float)(Math.Sin(angle) * diameter / 2.0));
        }
        if (Math.Abs(rotation) > 1e-6)
        {
            using var m = new Matrix();
            m.Rotate(rotation);
            m.TransformPoints(points);
        }
        path.AddPolygon(points);
    }

    void EnsurePadTints()
    {
        if (_board == null)
            return;
        foreach (var gp in GraphicPads)
        {
            if (!gp.Tint.IsEmpty)
                continue;
            Color tint = SamplePadTint(gp);
            gp.Tint = tint.IsEmpty ? Color.FromArgb(1, 0, 0, 0) : tint;
        }
    }

    Color SamplePadTint(GraphicPad gp)
    {
        if (_board == null)
            return Color.Empty;
        int cx = (int)Math.Round((gp.X - Origin[0]) * Ppm);
        int cy = (int)Math.Round((Origin[3] - gp.Y) * Ppm);
        int rad = Math.Max(1, (int)Math.Round(Math.Min(Math.Abs(gp.W), Math.Abs(gp.H)) * Ppm * 0.25));
        int[] ox = { 0, rad, -rad, 0, 0, rad, -rad };
        int[] oy = { 0, 0, 0, rad, -rad, rad, -rad };
        for (int i = 0; i < ox.Length; i++)
        {
            Color c = SampleBoardPx(cx + ox[i], cy + oy[i]);
            if (c.R >= 8 || c.G >= 8 || c.B >= 8)
                return c;
        }
        return Color.Empty;
    }

    Color SampleBoardPx(int x, int y)
    {
        if (_board == null)
            return Color.Empty;
        if (x < 0 || y < 0 || x >= _board.Width || y >= _board.Height)
            return Color.Empty;
        return _board.GetPixel(x, y);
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
        if (next <= 1.02f)
            DropFrame();
        Invalidate();
        ShowCrossAt(client);
        NotifyCross();
        ViewIdle?.Invoke();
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
        DropFrame();
        HideScrollBars();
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
            Capture = true;
            _panMouse = e.Location;
            _panScroll = new Point(-_scroll.X, -_scroll.Y);
            _panNx = _scroll.X;
            _panNy = _scroll.Y;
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
            _marqueeB = e.Location;
            Capture = true;
            ShowCrossAt(e.Location);
        }
    }

    void PcbImagePanel_MouseUp(object? sender, MouseEventArgs e)
    {
        if (_panning)
        {
            _panning = false;
            Capture = false;
            Cursor = Cursors.Default;
            _scroll = new Point(_panNx, _panNy);
            ClampScroll();
            ShowCrossAt(e.Location);
            ViewIdle?.Invoke();
            return;
        }
        if (_marquee && e.Button == MouseButtons.Left)
        {
            int dx = Math.Abs(e.X - _marqueeA.X);
            int dy = Math.Abs(e.Y - _marqueeA.Y);
            _marqueeB = e.Location;
            bool dragged = _marqueeOn && (dx > 3 || dy > 3);
            _marquee = false;
            _marqueeOn = false;
            Capture = false;
            if (dragged)
            {
                RectangleF mm = ClientToMmRect(_marqueeA, e.Location);
                SelectInMm(mm);
                MarqueeDone?.Invoke(mm);
            }
            else if (!HandleToolClick(e.Location))
                SelectAtClient(e.Location);
            PresentBoardAndHair();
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
            int maxX = Math.Max(0, _virt.Width - Math.Max(ClientSize.Width, 1));
            int maxY = Math.Max(0, _virt.Height - Math.Max(ClientSize.Height, 1));
            _panNx = Math.Max(0, Math.Min(_panNx, maxX));
            _panNy = Math.Max(0, Math.Min(_panNy, maxY));
            if (IsHandleCreated)
            {
                int sdx = ViewDx() - odx;
                int sdy = ViewDy() - ody;
                try
                {
                    if (!PanByScrollWindow(sdx, sdy))
                    {
                        using var g = CreateGraphics();
                        PaintBoard(g);
                    }
                }
                catch (Exception)
                {
                    _scroll = new Point(_panNx, _panNy);
                    ClampScroll();
                }
            }
            return;
        }
        if (_marquee)
        {
            _marqueeB = e.Location;
            _marqueeOn = Math.Abs(e.X - _marqueeA.X) > 2 && Math.Abs(e.Y - _marqueeA.Y) > 2;
            ShowCrossAt(e.Location);
            NotifyCross();
            return;
        }
        if (FollowRot)
            ApplyFollowRot(e.Location);
        ShowCrossAt(e.Location);
        if (FollowRot && !_marquee)
            PresentBoardAndHair();
        NotifyCross();
    }

    void pcbImagePanel_MouseLeave(object? sender, EventArgs e)
    {
        if (!_panning && !_marquee)
            HideCross();
    }

    void HideMarquee()
    {
        bool shown = _marquee && _marqueeOn;
        _marquee = false;
        _marqueeOn = false;
        if (shown)
            PresentBoardAndHair();
    }

    void PresentBoardAndHair()
    {
        if (!IsHandleCreated)
            return;
        try
        {
            using var g = CreateGraphics();
            PaintBoard(g);
            if (_crossOn)
                DrawGdiHair(g);
        }
        catch (Exception)
        {
            Invalidate();
        }
    }

    static Rectangle NormClientRect(Point a, Point b)
    {
        int x = Math.Min(a.X, b.X);
        int y = Math.Min(a.Y, b.Y);
        return new Rectangle(x, y, Math.Abs(b.X - a.X), Math.Abs(b.Y - a.Y));
    }

    /// <summary>Tk white dashed rectangle, client DC, under the hair.</summary>
    void DrawMarqueeGdi(Graphics g)
    {
        if (!_marquee)
            return;
        Rectangle r = NormClientRect(_marqueeA, _marqueeB);
        if (r.Width < 2 || r.Height < 2)
            return;
        var oldSmooth = g.SmoothingMode;
        g.SmoothingMode = SmoothingMode.None;
        using (var p = new Pen(Color.White, 1f))
        {
            p.DashStyle = DashStyle.Dash;
            g.DrawRectangle(p, r);
        }
        g.SmoothingMode = oldSmooth;
    }

    void SelectAtClient(Point client)
    {
        MmAtClient(client, out double x, out double y);
        if (GraphicMode)
        {
            if (string.IsNullOrEmpty(GraphicLayer))
            {
                ToolFlash?.Invoke("pick-layer");
                return;
            }
            if (!GraphicLayerVisible)
            {
                ToolFlash?.Invoke("layer-hidden");
                return;
            }
            GraphicPad? ghit = null;
            double best = 1e18;
            foreach (var gp in GraphicPads)
            {
                if (!PassesGraphicLayer(gp)) continue;
                if (!HitsGraphicPoint(gp, x, y)) continue;
                double d = (gp.X - x) * (gp.X - x) + (gp.Y - y) * (gp.Y - y);
                if (d < best)
                {
                    best = d;
                    ghit = gp;
                }
            }
            foreach (var gp in GraphicPads)
                gp.Selected = ghit != null && ReferenceEquals(gp, ghit);
            if (ghit == null)
                ToolFlash?.Invoke("pad-miss");
            return;
        }
        BoardPart? hit = null;
        foreach (var p in Parts)
        {
            CadWorld(p, out double px, out double py);
            CadBodySize(p, out double pw, out double ph);
            if (HitsRotated(px, py, pw, ph, p.Rot + CadRot, x, y))
                hit = p;
        }
        foreach (var p in Parts)
            p.Selected = hit != null && ReferenceEquals(p, hit);
    }

    public void SelectInMm(RectangleF mm)
    {
        bool add = AdditiveMarquee || (Control.ModifierKeys & Keys.Control) != 0;
        if (GraphicMode)
        {
            if (string.IsNullOrEmpty(GraphicLayer))
            {
                ToolFlash?.Invoke("pick-layer");
                return;
            }
            if (!GraphicLayerVisible)
            {
                ToolFlash?.Invoke("layer-hidden");
                return;
            }
            int n = 0;
            foreach (var gp in GraphicPads)
            {
                if (!PassesGraphicLayer(gp))
                {
                    if (!add) gp.Selected = false;
                    continue;
                }
                bool hit = HitsGraphic(gp, mm);
                gp.Selected = hit || (add && gp.Selected);
                if (hit) n++;
            }
            if (n == 0)
                ToolFlash?.Invoke("marquee-miss");
            else
                ToolFlash?.Invoke("boxed-pads:" + n.ToString());
            return;
        }
        foreach (var p in Parts)
        {
            CadWorld(p, out double px, out double py);
            CadDrawSize(p, out double pw, out double ph);
            var box = new BoardPart { X = px, Y = py, W = pw, H = ph };
            bool hit = HitsMarquee(box, mm);
            if (hit) p.Selected = true;
            else if (!add) p.Selected = false;
        }
    }

    PointF[] ScreenPoly(GraphicPad gp)
    {
        if (gp.Pts == null || gp.Pts.Length < 3)
            return new PointF[0];
        var pts = new PointF[gp.Pts.Length];
        for (int i = 0; i < gp.Pts.Length; i++)
        {
            pts[i] = new PointF(
                (float)((gp.Pts[i].X - Origin[0]) * Ppm),
                (float)((Origin[3] - gp.Pts[i].Y) * Ppm));
        }
        return pts;
    }

    PointF[] WorldBoxScreen(double cx, double cy, double w, double h, double deg)
    {
        double hw = Math.Max(w, 0.2) / 2.0;
        double hh = Math.Max(h, 0.2) / 2.0;
        double rad = deg * Math.PI / 180.0;
        double c = Math.Cos(rad), s = Math.Sin(rad);
        double[] lx = { -hw, hw, hw, -hw };
        double[] ly = { -hh, -hh, hh, hh };
        var pts = new PointF[4];
        for (int i = 0; i < 4; i++)
        {
            double wx = cx + lx[i] * c - ly[i] * s;
            double wy = cy + lx[i] * s + ly[i] * c;
            pts[i] = new PointF(
                (float)((wx - Origin[0]) * Ppm),
                (float)((Origin[3] - wy) * Ppm));
        }
        return pts;
    }

    static bool HitsGraphicPoint(GraphicPad gp, double x, double y)
    {
        if (gp.Pts != null && gp.Pts.Length >= 3)
            return PtInPoly(gp.Pts, x, y);
        double hw = Math.Abs(gp.W) / 2.0;
        double hh = Math.Abs(gp.H) / 2.0;
        return Math.Abs(gp.X - x) <= hw && Math.Abs(gp.Y - y) <= hh;
    }

    static bool HitsRotated(double cx, double cy, double w, double h, double deg, double x, double y)
    {
        double hw = Math.Max(w, 0.4) / 2.0;
        double hh = Math.Max(h, 0.4) / 2.0;
        double rad = -deg * Math.PI / 180.0;
        double c = Math.Cos(rad), s = Math.Sin(rad);
        double dx = x - cx, dy = y - cy;
        double lx = dx * c - dy * s;
        double ly = dx * s + dy * c;
        return Math.Abs(lx) <= hw && Math.Abs(ly) <= hh;
    }

    static bool PtInPoly(PointD[] pts, double x, double y)
    {
        bool inside = false;
        int n = pts.Length;
        int j = n - 1;
        for (int i = 0; i < n; i++)
        {
            double yi = pts[i].Y, yj = pts[j].Y;
            double xi = pts[i].X, xj = pts[j].X;
            if ((yi > y) != (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi + 1e-18) + xi)
                inside = !inside;
            j = i;
        }
        return inside;
    }

    void DrawPolarDot(Graphics g, BoardPart p, double px, double py, double pw, double ph, double deg, Pen sel)
    {
        double dx = pw / 2.0;
        double dy = ph / 2.0;
        if (p.Extra.TryGetValue("polar_x", out string? sx)
            && p.Extra.TryGetValue("polar_y", out string? sy)
            && double.TryParse(sx, NumberStyles.Float, CultureInfo.InvariantCulture, out double ox)
            && double.TryParse(sy, NumberStyles.Float, CultureInfo.InvariantCulture, out double oy))
        {
            dx = ox * CadScale * CadMx;
            dy = oy * CadScale * CadMy;
            if (Math.Abs(CadRot) > 1e-12)
            {
                double rad = CadRot * Math.PI / 180.0;
                double c = Math.Cos(rad), s = Math.Sin(rad);
                double nx = dx * c - dy * s;
                double ny = dx * s + dy * c;
                dx = nx;
                dy = ny;
            }
        }
        else
        {
            double rad = deg * Math.PI / 180.0;
            double c = Math.Cos(rad), s = Math.Sin(rad);
            double lx = -pw / 2.0, ly = -ph / 2.0;
            dx = lx * c - ly * s;
            dy = lx * s + ly * c;
        }
        float zx = (float)((px + dx - Origin[0]) * Ppm);
        float zy = (float)((Origin[3] - (py + dy)) * Ppm);
        float rr = Math.Max(2f, (float)(0.25 * Ppm));
        using var fill = new SolidBrush(Color.FromArgb(220, 242, 225, 74));
        g.FillEllipse(fill, zx - rr, zy - rr, rr * 2f, rr * 2f);
        g.DrawEllipse(sel, zx - rr, zy - rr, rr * 2f, rr * 2f);
    }

    public static bool HitsPad(double x, double y, double w, double h, RectangleF mm)
    {
        float bw = (float)Math.Max(w, 0.4);
        float bh = (float)Math.Max(h, 0.4);
        float left = (float)x - bw * 0.5f;
        float right = (float)x + bw * 0.5f;
        float bottom = (float)y - bh * 0.5f;
        float top = (float)y + bh * 0.5f;
        return left <= mm.Right && right >= mm.Left && bottom <= mm.Bottom && top >= mm.Top;
    }

    public bool PassesGraphicLayer(GraphicPad gp)
    {
        if (string.IsNullOrEmpty(GraphicLayer)) return false;
        return string.Equals(gp.Layer, GraphicLayer, StringComparison.OrdinalIgnoreCase);
    }

    /// <summary>
    /// smt-mes: left-drag marquee hits a pad only when its center is inside the box.
    /// </summary>
    public static bool HitsGraphic(GraphicPad gp, RectangleF mm)
    {
        return gp.X >= mm.Left && gp.X <= mm.Right && gp.Y >= mm.Top && gp.Y <= mm.Bottom;
    }

    static bool IsArrayCopy(string name)
    {
        int u = name.LastIndexOf('_');
        if (u <= 0) return false;
        for (int i = u + 1; i < name.Length; i++)
            if (!char.IsDigit(name[i])) return false;
        return name.Length - u > 1;
    }

    bool HandleToolClick(Point client)
    {
        MmAtClient(client, out double x, out double y);
        if (ClickTool == "cadorg")
        {
            ToolFlash?.Invoke(string.Format(System.Globalization.CultureInfo.InvariantCulture,
                "cadorg:{0:0.###},{1:0.###}", x, y));
            ClickTool = "select";
            return true;
        }
        if (ClickTool == "measure")
        {
            if (_measureA == null)
            {
                _measureA = new PointD(x, y);
                ToolFlash?.Invoke("measure-1");
            }
            else
            {
                double dx = x - _measureA.Value.X;
                double dy = y - _measureA.Value.Y;
                double dist = Math.Sqrt(dx * dx + dy * dy);
                ToolFlash?.Invoke(string.Format(System.Globalization.CultureInfo.InvariantCulture,
                    "dx={0:0.000} dy={1:0.000} L={2:0.000}mm", dx, dy, dist));
                _measureA = null;
                ClickTool = "select";
            }
            return true;
        }
        if (ClickTool == "f9")
        {
            if (_alignA == null)
            {
                _alignA = new PointD(x, y);
                ToolFlash?.Invoke("f9-1");
            }
            else
            {
                string pts = string.Format(System.Globalization.CultureInfo.InvariantCulture,
                    "f9-done:{0:0.###},{1:0.###},{2:0.###},{3:0.###}",
                    _measureOr(_alignA).X, _measureOr(_alignA).Y, x, y);
                _alignA = null;
                ClickTool = "select";
                ToolFlash?.Invoke(pts);
            }
            return true;
        }
        if (ClickTool == "pick")
        {
            SelectAtClient(client);
            ClickTool = "select";
            ToolFlash?.Invoke("picked");
            return true;
        }
        if (ClickTool == "rot")
        {
            if (_rotA == null)
            {
                _rotA = new PointD(x, y);
                ToolFlash?.Invoke("rot-1");
            }
            else
            {
                string pts = string.Format(System.Globalization.CultureInfo.InvariantCulture,
                    "rot-done:{0:0.###},{1:0.###},{2:0.###},{3:0.###}",
                    _measureOr(_rotA).X, _measureOr(_rotA).Y, x, y);
                _rotA = null;
                ClickTool = "select";
                ToolFlash?.Invoke(pts);
            }
            return true;
        }
        if (ClickTool == "map")
        {
            if (_mapA == null)
            {
                _mapA = new PointD(x, y);
                ToolFlash?.Invoke("map-1");
            }
            else if (_mapB == null)
            {
                _mapB = new PointD(x, y);
                ToolFlash?.Invoke("map-2");
            }
            else if (_mapC == null)
            {
                _mapC = new PointD(x, y);
                ToolFlash?.Invoke("map-3");
            }
            else
            {
                string pts = string.Format(System.Globalization.CultureInfo.InvariantCulture,
                    "map-done:{0:0.###},{1:0.###},{2:0.###},{3:0.###},{4:0.###},{5:0.###},{6:0.###},{7:0.###}",
                    _measureOr(_mapA).X, _measureOr(_mapA).Y,
                    _measureOr(_mapB).X, _measureOr(_mapB).Y,
                    _measureOr(_mapC).X, _measureOr(_mapC).Y,
                    x, y);
                _mapA = _mapB = _mapC = null;
                ClickTool = "select";
                ToolFlash?.Invoke(pts);
            }
            return true;
        }
        return false;
    }

    PointD? _measureA;
    PointD? _alignA;
    PointD? _rotA;
    PointD? _mapA;
    PointD? _mapB;
    PointD? _mapC;

    PointD _measureOr(PointD? a) => a ?? new PointD(0, 0);

    public void ApplyF9(PointD a, double x2, double y2)
    {
        double x1 = a.X, y1 = a.Y;
        double ang = Math.Atan2(y2 - y1, x2 - x1);
        double c = Math.Cos(-ang), s = Math.Sin(-ang);
        foreach (var p in Parts)
        {
            double rx = p.X - x1, ry = p.Y - y1;
            p.X = rx * c - ry * s;
            p.Y = rx * s + ry * c;
            p.Rot = (p.Rot - ang * 180.0 / Math.PI) % 360;
        }
        Invalidate();
    }

    void ApplyFollowRot(Point client)
    {
        MmAtClient(client, out double x, out double y);
        foreach (var p in Parts)
        {
            if (!p.Selected) continue;
            CadWorld(p, out double px, out double py);
            p.Rot = Math.Atan2(y - py, x - px) * 180.0 / Math.PI;
            if (p.Rot < 0) p.Rot += 360;
        }
    }

    public void InvertGraphicsSel()
    {
        if (GraphicPads.Count == 0)
        {
            foreach (var p in Parts) p.Selected = !p.Selected;
            return;
        }
        foreach (var gp in GraphicPads)
        {
            if (!PassesGraphicLayer(gp)) continue;
            gp.Selected = !gp.Selected;
        }
        Invalidate();
    }

    public void SelectAllGraphics()
    {
        foreach (var gp in GraphicPads)
            gp.Selected = PassesGraphicLayer(gp);
        Invalidate();
    }

    public void DeleteSelectedGraphics()
    {
        GraphicPads.RemoveAll(gp => gp.Selected);
        Invalidate();
    }

    public void CenterOnMm(double x, double y)
    {
        if (_board == null || ClientSize.Width < 8)
            return;
        _userZoom = true;
        float bx = (float)((x - Origin[0]) * Ppm);
        float by = (float)((Origin[3] - y) * Ppm);
        KeepBoardUnderClient(new PointF(bx, by), new Point(ClientSize.Width / 2, ClientSize.Height / 2));
        DropFrame();
        Invalidate();
        ViewIdle?.Invoke();
    }

    public void PulseFind()
    {
        _findPulseLeft = 8;
        _findPulse = true;
        _findTimer.Stop();
        _findTimer.Start();
        if (IsHandleCreated)
            Invalidate();
    }

    void OnFindPulseTick()
    {
        _findPulseLeft--;
        if (_findPulseLeft <= 0)
        {
            _findPulse = false;
            _findTimer.Stop();
        }
        else
            _findPulse = !_findPulse;
        if (IsHandleCreated)
            Invalidate();
    }

    public void ZoomToMm(double x0, double y0, double x1, double y1)
    {
        if (_board == null || ClientSize.Width < 8 || Ppm <= 0)
            return;
        double minX = Math.Min(x0, x1);
        double maxX = Math.Max(x0, x1);
        double minY = Math.Min(y0, y1);
        double maxY = Math.Max(y0, y1);
        double w = Math.Max(0.4, maxX - minX);
        double h = Math.Max(0.4, maxY - minY);
        minX -= w * 0.15;
        maxX += w * 0.15;
        minY -= h * 0.15;
        maxY += h * 0.15;
        w = maxX - minX;
        h = maxY - minY;
        float zx = (float)(ClientSize.Width / Math.Max(1.0, w * Ppm));
        float zy = (float)(ClientSize.Height / Math.Max(1.0, h * Ppm));
        float s = Math.Max(0.05f, Math.Min(64f, Math.Min(zx, zy)));
        _userZoom = true;
        ScaleFactorX = ScaleFactorY = s;
        SyncScrollSize();
        float cx = (float)((minX + maxX) / 2.0);
        float cy = (float)((minY + maxY) / 2.0);
        float bx = (float)((cx - Origin[0]) * Ppm);
        float by = (float)((Origin[3] - cy) * Ppm);
        KeepBoardUnderClient(new PointF(bx, by), new Point(ClientSize.Width / 2, ClientSize.Height / 2));
        DropFrame();
        Invalidate();
        ViewIdle?.Invoke();
    }

    public void ClearArrayGhosts()
    {
        if (ArrayGhosts.Count == 0) return;
        ArrayGhosts.Clear();
        Invalidate();
    }

    public void SetArrayGhosts(double dx, double dy, int nx, int ny, bool selectedOnly)
    {
        ArrayGhosts.Clear();
        nx = nx < 1 ? 1 : nx;
        ny = ny < 1 ? 1 : ny;
        var src = new List<BoardPart>();
        foreach (var p in Parts)
        {
            if (selectedOnly && !p.Selected) continue;
            src.Add(p);
        }
        if (src.Count == 0)
        {
            foreach (var p in Parts) src.Add(p);
        }
        for (int iy = 0; iy < ny; iy++)
        {
            for (int ix = 0; ix < nx; ix++)
            {
                if (ix == 0 && iy == 0) continue;
                foreach (var p in src)
                {
                    ArrayGhosts.Add(new BoardPart
                    {
                        Refdes = p.Refdes,
                        X = p.X + ix * dx,
                        Y = p.Y + iy * dy,
                        W = p.W,
                        H = p.H,
                        Rot = p.Rot,
                    });
                }
            }
        }
        Invalidate();
    }

    public void SetPanelGhosts(double[] ox, double[] oy, double[] rot)
    {
        ArrayGhosts.Clear();
        if (ox == null || oy == null || rot == null)
        {
            Invalidate();
            return;
        }
        int n = ox.Length;
        if (oy.Length < n) n = oy.Length;
        if (rot.Length < n) n = rot.Length;
        if (n < 2)
        {
            Invalidate();
            return;
        }
        double ox0 = ox[0];
        double oy0 = oy[0];
        for (int k = 1; k < n; k++)
        {
            double pr = rot[k];
            double th = pr * Math.PI / 180.0;
            double c = Math.Cos(th);
            double s = Math.Sin(th);
            bool spin = Math.Abs(pr) > 1e-12;
            foreach (var p in Parts)
            {
                double nx, ny;
                if (spin)
                {
                    double dx = p.X - ox0;
                    double dy = p.Y - oy0;
                    nx = ox[k] + dx * c - dy * s;
                    ny = oy[k] + dx * s + dy * c;
                }
                else
                {
                    nx = p.X + ox[k];
                    ny = p.Y + oy[k];
                }
                ArrayGhosts.Add(new BoardPart
                {
                    Refdes = p.Refdes,
                    X = nx,
                    Y = ny,
                    W = p.W,
                    H = p.H,
                    Rot = p.Rot + pr,
                });
            }
        }
        Invalidate();
    }

    void DrawPcbFrame(Graphics g, float width)
    {
        if (PcbW < 0.01 || PcbH < 0.01)
            return;
        using var pen = new Pen(Color.FromArgb(160, 80, 180, 220), 0f);
        pen.Width = width;
        pen.DashStyle = DashStyle.Dash;
        var dummy = new BoardPart();
        var pts = new PointF[4];
        double[] xs = { PcbOx, PcbOx + PcbW, PcbOx + PcbW, PcbOx };
        double[] ys = { PcbOy, PcbOy, PcbOy + PcbH, PcbOy + PcbH };
        for (int i = 0; i < 4; i++)
        {
            dummy.X = xs[i];
            dummy.Y = ys[i];
            CadWorld(dummy, out double wx, out double wy);
            pts[i] = new PointF(
                (float)((wx - Origin[0]) * Ppm),
                (float)((Origin[3] - wy) * Ppm));
        }
        g.DrawPolygon(pen, pts);
    }

    static bool gpSel(GraphicPad g) => g.Selected;

    public void ApplyBoardEntry(double deg)
    {
        BoardEntryDeg = deg;
        double a = deg * Math.PI / 180.0;
        double c = Math.Cos(a), s = Math.Sin(a);
        foreach (var p in Parts)
        {
            double x = p.X, y = p.Y;
            p.X = x * c - y * s;
            p.Y = x * s + y * c;
            p.Rot = (p.Rot + deg) % 360;
        }
        Invalidate();
    }

    public void MirrorFront()
    {
        double mid = (Origin[0] + Origin[2]) / 2.0;
        foreach (var p in Parts)
        {
            p.X = 2 * mid - p.X;
            p.Rot = (180 - p.Rot) % 360;
        }
        Invalidate();
    }

    /// <summary>
    /// Closed-interval AABB vs marquee. Body uses W/H (at least 0.4mm),
    /// so a pad that only overlaps the box still counts — not just the center.
    /// </summary>
    public static bool HitsMarquee(BoardPart p, RectangleF mm)
    {
        float w = (float)Math.Max(p.W, 0.4);
        float h = (float)Math.Max(p.H, 0.4);
        float left = (float)p.X - w * 0.5f;
        float right = (float)p.X + w * 0.5f;
        float bottom = (float)p.Y - h * 0.5f;
        float top = (float)p.Y + h * 0.5f;
        return left <= mm.Right && right >= mm.Left && bottom <= mm.Bottom && top >= mm.Top;
    }

    public void SelectAll()
    {
        foreach (var p in Parts)
            p.Selected = true;
        Invalidate();
    }

    public void InvalidateOverlay()
    {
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
        _mouse = client;
        if (LockCross && _crossOn)
        {
            NotifyCross();
            return;
        }
        if (_crossOn && client == _last && !_marquee)
            return;
        Point old = _last;
        bool was = _crossOn;
        _last = client;
        _crossOn = true;
        if (!IsHandleCreated)
            return;
        try
        {
            using var g = CreateGraphics();
            if (_marquee)
            {
                PaintBoard(g);
                DrawMarqueeGdi(g);
            }
            else if (was)
                RestoreHair(g, old);
            DrawGdiHair(g);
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
            using var g = CreateGraphics();
            RestoreHair(g, _last);
        }
        catch (Exception)
        {
            Invalidate();
        }
    }

    /// <summary>GerView EraseMouseCross: XOR the live hair off. No-op if not on the DC.</summary>
    void EraseMouseCross()
    {
        if (!_xorVisible || !IsHandleCreated)
            return;
        IntPtr hdc = GetDC(Handle);
        if (hdc == IntPtr.Zero)
        {
            _xorVisible = false;
            return;
        }
        try
        {
            XorHair(hdc, _xorAt);
        }
        finally
        {
            ReleaseDC(Handle, hdc);
        }
        _xorVisible = false;
    }

    /// <summary>1px hair: restore board under the old line, then FillRectangle.</summary>
    void PaintMouseCross(Point p)
    {
        if (!IsHandleCreated)
            return;
        using var g = CreateGraphics();
        RestoreHair(g, _xorAt);
        _last = p;
        DrawGdiHair(g);
        _xorAt = p;
    }

    /// <summary>Redraw board strips under the old 1px hair from the 24bpp frame.</summary>
    void RestoreHair(Graphics g, Point p)
    {
        int w = Math.Max(ClientSize.Width, 1);
        int h = Math.Max(ClientSize.Height, 1);
        var hz = new Rectangle(0, p.Y - 1, w, 3);
        var vt = new Rectangle(p.X - 1, 0, 3, h);
        if (_frame != null && UseFrameCache())
        {
            PresentFrame(g, hz);
            PresentFrame(g, vt);
            return;
        }
        PaintBoard(g, hz);
        PaintBoard(g, vt);
    }

    /// <summary>GerView.dll DrawMouseCross: 1px full-span hair in client space.</summary>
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
    public Dictionary<string, string> Extra = new(StringComparer.OrdinalIgnoreCase);
    public string PadsXy = "";
    public string Station = "";
    public string Fid = "";
    public string Bad = "";
}

sealed class GraphicPad
{
    public double X;
    public double Y;
    public double W = 0.4;
    public double H = 0.4;
    public bool Selected;
    public string Layer = "";
    public string Kind = "";
    public PointD[] Pts = new PointD[0];
    public Color Tint;
}

readonly struct PointD
{
    public readonly double X;
    public readonly double Y;
    public PointD(double x, double y) { X = x; Y = y; }
}
