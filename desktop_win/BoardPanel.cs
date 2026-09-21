using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

/// <summary>
/// YuHua GerView pcbImagePanel mouse names + SMT-MES camera/redraw.
/// Camera is smt-mes S: Scale (px/mm), Vcx/Vcy (mm). w2s/s2w match gerber.py.
/// Idle redraw: local GerberDraw of the .geom sidecar (RenderLayer SourceCopy
/// then SourceOver, alpha 177). PNG/Python tile is only the no-geom fallback.
/// Wheel is GerView: immediately DrawImage the last 1:1 vector frame around
/// the cursor (bilinear). Idle rebuilds that 1:1 frame on a worker (never
/// DropFrame first — that made the next wheel hit a full GerberDraw).
/// Right-drag is YuHua isPanning: shift that frame with the mouse (black at
/// newly exposed edges). Pads/refdes overlay is painted in the same client
/// DC via w2s — never baked into the frame. Never user32 scroll, never
/// upsample the preview PNG.
/// </summary>
sealed class BoardPanel : Panel
{
    Bitmap? _board;
    Bitmap? _aa;
    Bitmap? _frame;
    Bitmap? _scratch;
    Bitmap? _primScratch;
    Graphics? _frameG;
    Graphics? _scratchG;
    Graphics? _primScratchG;
    List<GerberDrawLayer>? _gerberLayers;
    int _viewGen;
    double _aaScale;
    double _aaVcx;
    double _aaVcy;
    double _frameScale;
    double _frameVcx;
    double _frameVcy;
    bool _frameCamValid;
    Point _last;
    bool _crossOn;
    bool _userZoom;
    bool _fitting;
    bool _panning;
    bool _panShifted;
    bool _marquee;
    bool _marqueeOn;
    Point _panMouse;
    Point _panLast;
    double _panVcx;
    double _panVcy;
    Point _marqueeA;
    Point _marqueeB;
    Size _lastClient;
    int _hudTick;
    bool _hidingBars;
    readonly Timer _findTimer = new() { Interval = 280 };
    bool _findPulse;
    int _findPulseLeft;
    /// <summary>smt-mes S['scale']: screen pixels per millimetre. 100% is 4.0.</summary>
    public double Scale = 4.0;
    public double Vcx;
    public double Vcy;
    /// <summary>YuHua GerView zoom factor relative to the preview PNG (Scale/Ppm).</summary>
    public float ScaleFactorX
    {
        get => (float)(Scale / Math.Max(Ppm, 1e-9));
        set => Scale = value * Math.Max(Ppm, 1e-9);
    }
    public float ScaleFactorY
    {
        get => ScaleFactorX;
        set => ScaleFactorX = value;
    }
    public double PxPerMm => Scale;
    public bool Panning => _panning;
    public bool RightDragged => _panShifted;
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
    public RectangleF LastMarqueeMm;
    public bool HasLastMarquee;
    public bool HasCrop;
    public double CropMinX, CropMinY, CropMaxX, CropMaxY;
    readonly Dictionary<string, LayerXform> _layerXf = new(StringComparer.OrdinalIgnoreCase);
    public bool FollowRot;
    public bool CoordLayerOn = false;
    public bool AllowPreviewPng = true;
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
    public event Action? SelectionChanged;
    bool _borrowedPreview;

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

    [DllImport("user32.dll")]
    static extern bool ShowScrollBar(IntPtr hWnd, int wBar, bool bShow);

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

    public bool Negative;
    public Image? BoardImage => _board;
    public bool HasGerberPrims => _gerberLayers != null && _gerberLayers.Count > 0;

    bool UseFrameCache()
    {
        // YuHua pcbImagePanel: present the last client-sized vector canvas.
        return HasGerberPrims || _aa != null || _panning || _panShifted || _frameCamValid;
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

    public bool HasContent => _board != null || HasGerberPrims;

    /// <summary>
    /// Drop the preview PNG, vector geom, tiles and CAD marks so 清空图层
    /// cannot leave the first composite as a ghost under an empty list.
    /// </summary>
    public void Unload()
    {
        HideCross();
        DropAa();
        DropFrame();
        ClearGerberGeom();
        GraphicPads.Clear();
        ClearArrayGhosts();
        Parts.Clear();
        ShowMarkers = false;
        ShowLabels = false;
        CoordLayerOn = false;
        GraphicMode = false;
        GraphicLayer = "";
        GraphicLayerVisible = true;
        AllowPreviewPng = true;
        ClearLayerXforms();
        ClearCrop();
        PcbW = 0;
        PcbH = 0;
        PcbOx = 0;
        PcbOy = 0;
        Origin = new double[] { 0, 0, 1, 1 };
        var old = _board;
        _board = null;
        if (!_borrowedPreview)
            old?.Dispose();
        _userZoom = false;
        FitView();
        if (IsHandleCreated)
            Invalidate();
    }

    /// <summary>
    /// Share Gerber prims / preview bitmap with another panel (OCR dialog).
    /// Does not take ownership; call DetachBorrowed before dispose.
    /// </summary>
    public void BorrowPreview(BoardPanel src)
    {
        DetachBorrowed();
        _borrowedPreview = true;
        _gerberLayers = src._gerberLayers;
        _board = src._board;
        Origin = (double[])src.Origin.Clone();
        Ppm = src.Ppm;
        PcbW = src.PcbW;
        PcbH = src.PcbH;
        PcbOx = src.PcbOx;
        PcbOy = src.PcbOy;
        Scale = src.Scale;
        Vcx = src.Vcx;
        Vcy = src.Vcy;
        Negative = src.Negative;
        AllowPreviewPng = src.AllowPreviewPng;
        CadScale = src.CadScale;
        CadMx = src.CadMx;
        CadMy = src.CadMy;
        CadRot = src.CadRot;
        CadOffX = src.CadOffX;
        CadOffY = src.CadOffY;
        CoordLayerOn = true;
        DropAa();
        DropFrame();
        if (IsHandleCreated)
            Invalidate();
    }

    public void DetachBorrowed()
    {
        if (!_borrowedPreview)
            return;
        _borrowedPreview = false;
        _board = null;
        _gerberLayers = null;
        DropAa();
        DropFrame();
        DropPrimScratch();
        Parts.Clear();
    }

    public void SetBoard(Bitmap? bmp, bool keepMarks = false)
    {
        HideCross();
        DropAa();
        DropFrame();
        var old = _board;
        _board = bmp;
        if (!_borrowedPreview)
            old?.Dispose();
        if (bmp == null)
        {
            ClearGerberGeom();
            GraphicPads.Clear();
            ClearArrayGhosts();
        }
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
        _scratchG?.Dispose();
        _frameG = null;
        _scratchG = null;
        var a = _frame;
        var b = _scratch;
        _frame = null;
        _scratch = null;
        a?.Dispose();
        b?.Dispose();
        _panShifted = false;
        _frameCamValid = false;
    }

    void DropAa()
    {
        var old = _aa;
        _aa = null;
        old?.Dispose();
    }

    public bool SetAaTile(Bitmap? bmp, RectangleF srcBoard)
    {
        return SetAaTile(bmp, Scale, Vcx, Vcy);
    }

    public bool SetAaTile(Bitmap? bmp, double scale, double vcx, double vcy)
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
        _aaScale = scale;
        _aaVcx = vcx;
        _aaVcy = vcy;
        old?.Dispose();
        _panShifted = false;
        if (IsHandleCreated)
            Invalidate();
        return true;
    }

    /// <summary>
    /// True when the live 1:1 vector tile already matches this camera.
    /// YuHua does not re-parse Gerber until Scale/Vcx/Vcy or the client size change.
    /// </summary>
    public bool AaCameraLive(Size dest)
    {
        if (_aa == null || dest.Width < 8 || dest.Height < 8)
            return false;
        if (_aa.Width != dest.Width || _aa.Height != dest.Height)
            return false;
        return Math.Abs(Scale - _aaScale) <= 1e-4
            && Math.Abs(Vcx - _aaVcx) <= 1e-4
            && Math.Abs(Vcy - _aaVcy) <= 1e-4;
    }

    public bool FrameCameraLive()
    {
        if (_frame == null || !_frameCamValid || _panShifted)
            return false;
        if (_frame.Width != ClientSize.Width || _frame.Height != ClientSize.Height)
            return false;
        return Math.Abs(Scale - _frameScale) <= 1e-4
            && Math.Abs(Vcx - _frameVcx) <= 1e-4
            && Math.Abs(Vcy - _frameVcy) <= 1e-4;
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

    public bool VisibleWorld(out double xmin, out double ymin, out double xmax, out double ymax, out Size dest)
    {
        xmin = ymin = xmax = ymax = 0;
        dest = Size.Empty;
        int cw = ClientSize.Width;
        int ch = ClientSize.Height;
        if (cw < 8 || ch < 8 || Scale < 1e-12)
            return false;
        ScreenToWorld(0, 0, out xmin, out ymax);
        ScreenToWorld(cw, ch, out xmax, out ymin);
        if (xmin > xmax)
        {
            double t = xmin;
            xmin = xmax;
            xmax = t;
        }
        if (ymin > ymax)
        {
            double t = ymin;
            ymin = ymax;
            ymax = t;
        }
        dest = new Size(cw, ch);
        return xmax - xmin > 1e-9 && ymax - ymin > 1e-9;
    }

    public bool VisibleBoard(out RectangleF src, out Size dest)
    {
        src = RectangleF.Empty;
        dest = Size.Empty;
        if (!VisibleWorld(out double xmin, out double ymin, out double xmax, out double ymax, out dest))
            return false;
        double ppm = Math.Max(Ppm, 1e-9);
        float x = (float)((xmin - Origin[0]) * ppm);
        float y = (float)((Origin[3] - ymax) * ppm);
        src = new RectangleF(x, y, (float)((xmax - xmin) * ppm), (float)((ymax - ymin) * ppm));
        return src.Width >= 1f && src.Height >= 1f;
    }

    public void SyncScrollSize()
    {
        HideScrollBars();
    }

    /// <summary>smt-mes w2s: sx = W/2 + (x - vcx)*scale; sy = H/2 - (y - vcy)*scale.</summary>
    public void WorldToScreen(double x, double y, out float sx, out float sy)
    {
        int w = Math.Max(ClientSize.Width, 1);
        int h = Math.Max(ClientSize.Height, 1);
        double sc = Math.Max(Scale, 1e-12);
        sx = (float)(w / 2.0 + (x - Vcx) * sc);
        sy = (float)(h / 2.0 - (y - Vcy) * sc);
    }

    /// <summary>smt-mes s2w: x = vcx + (sx - W/2)/scale; y = vcy + (H/2 - sy)/scale.</summary>
    public void ScreenToWorld(double sx, double sy, out double x, out double y)
    {
        int w = Math.Max(ClientSize.Width, 1);
        int h = Math.Max(ClientSize.Height, 1);
        double sc = Math.Max(Scale, 1e-12);
        x = Vcx + (sx - w / 2.0) / sc;
        y = Vcy + (h / 2.0 - sy) / sc;
    }

    int ViewDx()
    {
        return (int)Math.Round(ClientSize.Width / 2.0 + (Origin[0] - Vcx) * Scale);
    }

    int ViewDy()
    {
        return (int)Math.Round(ClientSize.Height / 2.0 + (Vcy - Origin[3]) * Scale);
    }

    public void FitView()
    {
        if (_fitting)
            return;
        _fitting = true;
        try
        {
            int cw = ClientSize.Width;
            int ch = ClientSize.Height;
            if (cw < 8 || ch < 8)
            {
                Scale = 4.0;
                return;
            }
            double spanX = Origin[2] - Origin[0];
            double spanY = Origin[3] - Origin[1];
            if (_board != null && Ppm > 1e-9)
            {
                double bx = _board.Width / Ppm;
                double by = _board.Height / Ppm;
                if (spanX < 0.5 || spanY < 0.5
                    || Math.Abs(spanX - bx) / Math.Max(bx, 1e-9) > 0.35)
                {
                    spanX = Math.Max(bx, 1e-6);
                    spanY = Math.Max(by, 1e-6);
                }
            }
            else if (spanX < 0.5 || spanY < 0.5)
            {
                spanX = 4.0;
                spanY = 4.0;
            }
            // smt-mes fit_view: 0.92 margin, center on bbox, scale = px/mm.
            double pxMm = Math.Min(cw / Math.Max(spanX, 1e-9), ch / Math.Max(spanY, 1e-9)) * 0.92;
            Scale = Math.Min(600.0, Math.Max(0.02, pxMm));
            Vcx = Origin[0] + spanX / 2.0;
            Vcy = Origin[1] + spanY / 2.0;
            DropFrame();
            _viewGen++;
        }
        finally
        {
            _fitting = false;
        }
        // Empty board (after 清空图层) must not idle-redraw the last PNG tile.
        if (IsHandleCreated && HasContent)
            ViewIdle?.Invoke();
    }

    public PointF ClientToBoard(Point client)
    {
        ScreenToWorld(client.X, client.Y, out double x, out double y);
        return new PointF(
            (float)((x - Origin[0]) * Math.Max(Ppm, 1e-9)),
            (float)((Origin[3] - y) * Math.Max(Ppm, 1e-9)));
    }

    public void MmAtClient(Point client, out double x, out double y)
    {
        ScreenToWorld(client.X, client.Y, out x, out y);
    }

    public RectangleF ClientToMmRect(Point a, Point b)
    {
        MmAtClient(a, out double x0, out double y0);
        MmAtClient(b, out double x1, out double y1);
        float l = (float)Math.Min(x0, x1);
        float t = (float)Math.Min(y0, y1);
        return new RectangleF(l, t, (float)Math.Abs(x1 - x0), (float)Math.Abs(y1 - y0));
    }

    void KeepWorldUnderClient(double x, double y, Point client)
    {
        // smt-mes on_wheel: vcx = tx - (e.x - W/2)/scale after scale change.
        int w = Math.Max(ClientSize.Width, 1);
        int h = Math.Max(ClientSize.Height, 1);
        double sc = Math.Max(Scale, 1e-12);
        Vcx = x - (client.X - w / 2.0) / sc;
        Vcy = y + (client.Y - h / 2.0) / sc;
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
        if (_frame != null && _scratch != null
            && _frame.Width == cw && _frame.Height == ch
            && _scratch.Width == cw && _scratch.Height == ch
            && _frameG != null && _scratchG != null)
            return;
        DropFrame();
        _frame = new Bitmap(cw, ch, PixelFormat.Format24bppRgb);
        _scratch = new Bitmap(cw, ch, PixelFormat.Format24bppRgb);
        _frameG = Graphics.FromImage(_frame);
        _scratchG = Graphics.FromImage(_scratch);
        PrepBlit(_frameG);
        PrepBlit(_scratchG);
        _frameG.Clear(Color.Black);
        _scratchG.Clear(Color.Black);
    }

    static void PrepBlit(Graphics g)
    {
        g.CompositingMode = CompositingMode.SourceCopy;
        g.PixelOffsetMode = PixelOffsetMode.None;
        g.InterpolationMode = InterpolationMode.NearestNeighbor;
        g.SmoothingMode = SmoothingMode.None;
        g.CompositingQuality = CompositingQuality.HighSpeed;
    }

    void PresentFrame(Graphics dest, Rectangle clip)
    {
        if (_frame == null)
            return;
        dest.PixelOffsetMode = PixelOffsetMode.None;
        dest.InterpolationMode = InterpolationMode.NearestNeighbor;
        dest.DrawImage(_frame, clip, clip.X, clip.Y, clip.Width, clip.Height, GraphicsUnit.Pixel);
    }

    void CaptureFrameCamera()
    {
        _frameScale = Scale;
        _frameVcx = Vcx;
        _frameVcy = Vcy;
        _frameCamValid = _frame != null;
    }

    bool FrameZoomFollow()
    {
        return _frame != null && _frameCamValid && Math.Abs(Scale - _frameScale) > 1e-4;
    }

    /// <summary>
    /// GerView DrawImage of the last 1:1 canvas at the new Scale/Vcx/Vcy.
    /// Maps frame pixel (px,py) by w2s of the world under the old camera.
    /// Bilinear of the vector snapshot — never nearest-neighbor the PNG.
    /// </summary>
    void PresentAffineFrame(Graphics dest, Rectangle clip)
    {
        if (_frame == null || !_frameCamValid)
            return;
        int w = Math.Max(ClientSize.Width, 1);
        int h = Math.Max(ClientSize.Height, 1);
        double fs = Math.Max(_frameScale, 1e-12);
        double k = Scale / fs;
        float left = (float)(w / 2.0 * (1.0 - k) + (_frameVcx - Vcx) * Scale);
        float top = (float)(h / 2.0 * (1.0 - k) - (_frameVcy - Vcy) * Scale);
        var oldClip = dest.Clip;
        var oldComp = dest.CompositingMode;
        var oldInterp = dest.InterpolationMode;
        var oldOffset = dest.PixelOffsetMode;
        dest.SetClip(clip, CombineMode.Intersect);
        dest.CompositingMode = CompositingMode.SourceCopy;
        dest.PixelOffsetMode = PixelOffsetMode.Half;
        dest.InterpolationMode = InterpolationMode.Bilinear;
        float dw = (float)(w * k);
        float dh = (float)(h * k);
        bool covers = k >= 1.0 && left <= clip.X && top <= clip.Y
            && left + dw >= clip.Right && top + dh >= clip.Bottom;
        if (!covers)
        {
            using (var bg = new SolidBrush(Color.Black))
                dest.FillRectangle(bg, clip);
        }
        dest.DrawImage(_frame, new RectangleF(left, top, dw, dh));
        dest.Clip = oldClip;
        dest.CompositingMode = oldComp;
        dest.InterpolationMode = oldInterp;
        dest.PixelOffsetMode = oldOffset;
    }

    /// <summary>
    /// smt-mes redraw: fill black then Image.new(client W×H) via OverlayAa.
    /// Never nearest-neighbor upsample the preview PNG; that is the staircased
    /// magenta copper in the 24× screenshot.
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
            DrawOverlays(g);
            return;
        }
        EnsureFrame();
        bool tileLive = _aa != null && Math.Abs(Scale - _aaScale) <= 1e-4;
        if (_panShifted && _frame != null && !FrameZoomFollow())
            PresentFrame(g, clip);
        else if (FrameZoomFollow() && !tileLive)
            PresentAffineFrame(g, clip);
        else
        {
            if (_aa != null && AllowPreviewPng)
                PaintAaFrame(clip);
            else
                PaintBoardInto(_frameG!, clip);
            CaptureFrameCamera();
            PresentFrame(g, clip);
        }
        DrawOverlays(g);
    }

    /// <summary>
    /// YuHua: CAD/焊盘/位号 overlay is painted in the same client DC as the
    /// board, via w2s. Never bake it into the panned 1:1 Gerber frame.
    /// </summary>
    void DrawOverlays(Graphics g)
    {
        if (!ShouldDrawParts())
            return;
        var oldT = g.Transform;
        var oldSmooth = g.SmoothingMode;
        var oldOffset = g.PixelOffsetMode;
        g.ResetTransform();
        g.SmoothingMode = SmoothingMode.None;
        g.PixelOffsetMode = PixelOffsetMode.None;
        DrawParts(g, skipPadGlow: FrameZoomFollow());
        g.Transform = oldT;
        g.SmoothingMode = oldSmooth;
        g.PixelOffsetMode = oldOffset;
    }

    bool ShouldDrawParts()
    {
        if (_showMarkers && (Parts.Count > 0 || PcbW > 0.01))
            return true;
        foreach (var gp in GraphicPads)
        {
            if (gp.Selected)
                return true;
        }
        return false;
    }

    void DrawBoardVis(Graphics g, Rectangle vis, int dx, int dy, float sx, float sy)
    {
        if (_board == null || vis.Width <= 0 || vis.Height <= 0)
            return;
        if (!AllowPreviewPng)
            return;
        // Preview PNG is GerView 1:1 placeholder only when no vector canvas
        // and Scale matches the sidecar ppm. Zoomed PNG upsample is the stairs.
        if (_aa != null)
            return;
        if (Math.Abs(Scale / Math.Max(Ppm, 1e-9) - 1.0) > 0.02)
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
        if (_aa == null || !AllowPreviewPng)
            return;
        AaTileOffset(out int ax, out int ay);
        g.PixelOffsetMode = PixelOffsetMode.None;
        g.InterpolationMode = InterpolationMode.NearestNeighbor;
        g.DrawImageUnscaled(_aa, ax, ay);
    }

    void AaTileOffset(out int ax, out int ay)
    {
        // YuHua: pan the last 1:1 PhotoImage. Same-scale tile follows Vcx/Vcy.
        // A different Scale is PresentAffineFrame of the last vector frame.
        ax = 0;
        ay = 0;
        if (_aa == null)
            return;
        if (Math.Abs(Scale - _aaScale) > 1e-4)
            return;
        ax = (int)Math.Round((_aaVcx - Vcx) * Scale);
        ay = (int)Math.Round((Vcy - _aaVcy) * Scale);
    }

    void PaintAaFrame(Rectangle clip)
    {
        if (_frame == null || _aa == null)
            return;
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
        }
        AaTileOffset(out int ax, out int ay);
        BlitRgb24(_aa, _frame, ax, ay, clip);
        _frameG = Graphics.FromImage(_frame);
        PrepBlit(_frameG);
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
        var oldClip = g.Clip;
        g.SetClip(clip, CombineMode.Intersect);
        if (HasGerberPrims)
        {
            DrawGerberPrims(g, clip);
            g.Clip = oldClip;
            return;
        }
        int dx = ViewDx();
        int dy = ViewDy();
        float sx = Math.Max(ScaleFactorX, 1e-4f);
        float sy = Math.Max(ScaleFactorY, 1e-4f);
        if (_board != null)
        {
            int dw = Math.Max(1, (int)Math.Round(_board.Width * (double)ScaleFactorX));
            int dh = Math.Max(1, (int)Math.Round(_board.Height * (double)ScaleFactorY));
            var dest = new Rectangle(dx, dy, dw, dh);
            Rectangle vis = Rectangle.Intersect(dest, clip);
            if (vis.Width > 0 && vis.Height > 0)
                DrawBoardVis(g, vis, dx, dy, sx, sy);
        }
        OverlayAa(g, dx, dy, sx, sy);
        g.Clip = oldClip;
    }

    public void InvalidateVectorFrame()
    {
        DropAa();
        DropFrame();
        if (IsHandleCreated)
            Invalidate();
    }

    /// <summary>
    /// Rebuild the 1:1 Gerber frame at the live camera without dropping the
    /// last presentable snapshot. Wheel/pan keep PresentAffineFrame until this
    /// worker finishes. Stale cameras are discarded via _viewGen.
    /// </summary>
    public void RebuildLiveVectorFrame()
    {
        if (!HasGerberPrims)
        {
            if (IsHandleCreated)
                Invalidate();
            return;
        }
        if (FrameCameraLive())
            return;
        int cw = Math.Max(ClientSize.Width, 1);
        int ch = Math.Max(ClientSize.Height, 1);
        if (cw < 8 || ch < 8)
            return;
        var cam = ViewCam.Of(this);
        var layers = PaintGerberLayers();
        int gen = _viewGen;
        System.Threading.ThreadPool.QueueUserWorkItem(_ =>
        {
            Bitmap? bmp = null;
            try
            {
                bmp = new Bitmap(cw, ch, PixelFormat.Format24bppRgb);
                using var scratch = new Bitmap(cw, ch, PixelFormat.Format32bppArgb);
                using var tg = Graphics.FromImage(scratch);
                using var g = Graphics.FromImage(bmp);
                g.Clear(Color.Black);
                DrawGerberPrims(g, new Rectangle(0, 0, cw, ch), cam, scratch, tg, layers);
            }
            catch (Exception)
            {
                bmp?.Dispose();
                return;
            }
            void apply()
            {
                if (bmp == null)
                    return;
                if (gen != _viewGen || !IsHandleCreated
                    || ClientSize.Width != cw || ClientSize.Height != ch
                    || Math.Abs(Scale - cam.Scale) > 1e-4
                    || Math.Abs(Vcx - cam.Vcx) > 1e-4
                    || Math.Abs(Vcy - cam.Vcy) > 1e-4)
                {
                    bmp.Dispose();
                    return;
                }
                try
                {
                    EnsureFrame();
                    if (_frameG == null || _frame == null)
                    {
                        bmp.Dispose();
                        return;
                    }
                    _frameG.ResetClip();
                    PrepBlit(_frameG);
                    _frameG.DrawImageUnscaled(bmp, 0, 0);
                    CaptureFrameCamera();
                    _panShifted = false;
                    Invalidate();
                }
                finally
                {
                    bmp.Dispose();
                }
            }
            try
            {
                if (IsHandleCreated)
                    BeginInvoke((Action)apply);
                else
                    bmp.Dispose();
            }
            catch (Exception)
            {
                bmp.Dispose();
            }
        });
    }

    public void SetGerberLayerVisible(string name, bool visible)
    {
        if (_gerberLayers == null || string.IsNullOrEmpty(name))
            return;
        foreach (var layer in _gerberLayers)
        {
            if (string.Equals(layer.Name, name, StringComparison.OrdinalIgnoreCase))
                layer.Visible = visible;
        }
    }

    public void LoadGerberGeom(string path)
    {
        ClearGerberGeom();
        if (string.IsNullOrEmpty(path) || !File.Exists(path))
            return;
        var layers = new List<GerberDrawLayer>();
        GerberDrawLayer? cur = null;
        foreach (var raw in File.ReadLines(path, Encoding.UTF8))
        {
            if (raw.Length == 0)
                continue;
            var cols = raw.Split('\t');
            if (cols.Length == 0)
                continue;
            if (cols[0] == "L")
            {
                cur = ParseGerberLayerHeader(cols);
                if (cur != null)
                    layers.Add(cur);
                continue;
            }
            if (cur == null)
                continue;
            var prim = ParseGerberPrim(cols);
            if (prim != null)
                cur.Prims.Add(prim);
        }
        if (layers.Count == 0)
            return;
        _gerberLayers = layers;
        ApplyStoredLayerXforms();
        DropAa();
    }

    void ApplyStoredLayerXforms()
    {
        if (_gerberLayers == null)
            return;
        foreach (var layer in _gerberLayers)
        {
            if (!_layerXf.TryGetValue(layer.Name, out var xf))
                continue;
            layer.Xf = xf;
        }
    }

    public LayerXform LayerXformOf(string name)
    {
        if (string.IsNullOrEmpty(name))
            return new LayerXform();
        if (_layerXf.TryGetValue(name, out var xf))
            return xf;
        xf = new LayerXform();
        _layerXf[name] = xf;
        if (_gerberLayers != null)
        {
            foreach (var layer in _gerberLayers)
            {
                if (string.Equals(layer.Name, name, StringComparison.OrdinalIgnoreCase))
                    layer.Xf = xf;
            }
        }
        return xf;
    }

    public void TouchLayerXform(string name)
    {
        var xf = LayerXformOf(name);
        if (_gerberLayers != null)
        {
            foreach (var layer in _gerberLayers)
            {
                if (string.Equals(layer.Name, name, StringComparison.OrdinalIgnoreCase))
                    layer.Xf = xf;
            }
        }
        InvalidateVectorFrame();
    }

    public void ClearLayerXforms()
    {
        _layerXf.Clear();
        if (_gerberLayers == null)
            return;
        foreach (var layer in _gerberLayers)
            layer.Xf = new LayerXform();
    }

    public IEnumerable<KeyValuePair<string, LayerXform>> LayerXforms()
    {
        return _layerXf;
    }

    public void SetCropWorld(double xmin, double ymin, double xmax, double ymax)
    {
        if (xmax < xmin)
        {
            double t = xmin;
            xmin = xmax;
            xmax = t;
        }
        if (ymax < ymin)
        {
            double t = ymin;
            ymin = ymax;
            ymax = t;
        }
        if (xmax - xmin < 0.2 || ymax - ymin < 0.2)
            return;
        HasCrop = true;
        CropMinX = xmin;
        CropMinY = ymin;
        CropMaxX = xmax;
        CropMaxY = ymax;
        Origin = new[] { xmin, ymin, xmax, ymax };
        _userZoom = false;
        FitView();
        InvalidateVectorFrame();
    }

    public void ClearCrop()
    {
        HasCrop = false;
        HasLastMarquee = false;
    }

    public bool PassesCrop(double x, double y)
    {
        if (!HasCrop)
            return true;
        return x >= CropMinX && x <= CropMaxX && y >= CropMinY && y <= CropMaxY;
    }

    public int FilterPadsToCrop()
    {
        if (!HasCrop)
            return 0;
        int before = GraphicPads.Count;
        GraphicPads.RemoveAll(gp => !PassesCrop(gp.X, gp.Y));
        int n = before - GraphicPads.Count;
        if (n > 0)
            Invalidate();
        return n;
    }

    void ClearGerberGeom()
    {
        _gerberLayers = null;
        DropPrimScratch();
    }

    void DropPrimScratch()
    {
        _primScratchG?.Dispose();
        _primScratchG = null;
        var old = _primScratch;
        _primScratch = null;
        old?.Dispose();
    }

    static GerberPrim Bound(GerberPrim p)
    {
        if (p.Kind == 'C')
        {
            p.MinX = p.X - p.Rad;
            p.MaxX = p.X + p.Rad;
            p.MinY = p.Y - p.Rad;
            p.MaxY = p.Y + p.Rad;
            return p;
        }
        if (p.Kind == 'R')
        {
            float hw = Math.Abs(p.W) * 0.5f;
            float hh = Math.Abs(p.H) * 0.5f;
            p.MinX = p.X - hw;
            p.MaxX = p.X + hw;
            p.MinY = p.Y - hh;
            p.MaxY = p.Y + hh;
            return p;
        }
        if (p.Pts != null && p.Pts.Length > 0)
        {
            float pad = p.Kind == 'S' ? Math.Abs(p.Width) * 0.5f : 0f;
            float minX = p.Pts[0].X, maxX = minX, minY = p.Pts[0].Y, maxY = minY;
            for (int i = 1; i < p.Pts.Length; i++)
            {
                float x = p.Pts[i].X, y = p.Pts[i].Y;
                if (x < minX) minX = x;
                if (x > maxX) maxX = x;
                if (y < minY) minY = y;
                if (y > maxY) maxY = y;
            }
            p.MinX = minX - pad;
            p.MaxX = maxX + pad;
            p.MinY = minY - pad;
            p.MaxY = maxY + pad;
        }
        return p;
    }

    static GerberDrawLayer? ParseGerberLayerHeader(string[] cols)
    {
        if (cols.Length < 8)
            return null;
        var layer = new GerberDrawLayer { Name = cols[1] };
        int.TryParse(cols[2], NumberStyles.Integer, CultureInfo.InvariantCulture, out layer.R);
        int.TryParse(cols[3], NumberStyles.Integer, CultureInfo.InvariantCulture, out layer.G);
        int.TryParse(cols[4], NumberStyles.Integer, CultureInfo.InvariantCulture, out layer.B);
        int.TryParse(cols[5], NumberStyles.Integer, CultureInfo.InvariantCulture, out layer.A);
        layer.Visible = cols[6] != "0";
        return layer;
    }

    static GerberPrim? ParseGerberPrim(string[] cols)
    {
        if (cols.Length < 2)
            return null;
        char kind = cols[0].Length == 1 ? cols[0][0] : '\0';
        if (kind != 'C' && kind != 'R' && kind != 'P' && kind != 'S')
            return null;
        bool clear = cols[1] == "1";
        if (kind == 'C' && cols.Length >= 5)
        {
            if (!TryF(cols[2], out float x) || !TryF(cols[3], out float y) || !TryF(cols[4], out float rad))
                return null;
            return Bound(new GerberPrim { Kind = 'C', Clear = clear, X = x, Y = y, Rad = rad });
        }
        if (kind == 'R' && cols.Length >= 6)
        {
            if (!TryF(cols[2], out float x) || !TryF(cols[3], out float y)
                || !TryF(cols[4], out float w) || !TryF(cols[5], out float h))
                return null;
            return Bound(new GerberPrim { Kind = 'R', Clear = clear, X = x, Y = y, W = w, H = h });
        }
        if (kind == 'P' && cols.Length >= 3)
        {
            if (!int.TryParse(cols[2], NumberStyles.Integer, CultureInfo.InvariantCulture, out int n) || n < 3)
                return null;
            var pts = ReadPoints(cols, 3, n);
            if (pts == null)
                return null;
            return Bound(new GerberPrim { Kind = 'P', Clear = clear, Pts = pts });
        }
        if (kind == 'S' && cols.Length >= 4)
        {
            if (!int.TryParse(cols[2], NumberStyles.Integer, CultureInfo.InvariantCulture, out int n) || n < 2)
                return null;
            if (!TryF(cols[3], out float width))
                return null;
            var pts = ReadPoints(cols, 4, n);
            if (pts == null)
                return null;
            return Bound(new GerberPrim { Kind = 'S', Clear = clear, Width = width, Pts = pts });
        }
        return null;
    }

    static PointF[]? ReadPoints(string[] cols, int start, int n)
    {
        if (start + n * 2 > cols.Length)
            return null;
        var pts = new PointF[n];
        for (int i = 0; i < n; i++)
        {
            if (!TryF(cols[start + i * 2], out float x) || !TryF(cols[start + i * 2 + 1], out float y))
                return null;
            pts[i] = new PointF(x, y);
        }
        return pts;
    }

    static bool TryF(string s, out float v)
    {
        return float.TryParse(s, NumberStyles.Float, CultureInfo.InvariantCulture, out v);
    }

    void EnsurePrimScratch(int w, int h)
    {
        if (_primScratch != null && _primScratchG != null
            && _primScratch.Width == w && _primScratch.Height == h)
            return;
        DropPrimScratch();
        _primScratch = new Bitmap(w, h, PixelFormat.Format32bppArgb);
        _primScratchG = Graphics.FromImage(_primScratch);
    }

    /// <summary>
    /// GerberVS RenderLayer: SourceCopy onto a temp bitmap, then SourceOver.
    /// Circles FillEllipse, rects FillRectangle, macros FillPolygon, traces
    /// DrawLines with LineCap.Round. O apertures are exported as polygons.
    /// Idle path keeps AntiAlias; pan/zoom present the last 1:1 frame instead
    /// of rebuilding this (see PaintBoard / PanByScrollWindow).
    /// </summary>
    void DrawGerberPrims(Graphics dest, Rectangle clip)
    {
        if (_gerberLayers == null || _gerberLayers.Count == 0)
            return;
        int w = Math.Max(clip.Width, 1);
        int h = Math.Max(clip.Height, 1);
        EnsurePrimScratch(w, h);
        if (_primScratch == null || _primScratchG == null)
            return;
        DrawGerberPrims(dest, clip, ViewCam.Of(this), _primScratch, _primScratchG, PaintGerberLayers());
    }

    void DrawGerberPrims(
        Graphics dest,
        Rectangle clip,
        ViewCam cam,
        Bitmap scratch,
        Graphics tg,
        List<GerberDrawLayer> layers)
    {
        int w = Math.Max(clip.Width, 1);
        int h = Math.Max(clip.Height, 1);
        float ox = clip.X;
        float oy = clip.Y;
        cam.ScreenToWorld(clip.Left, clip.Top, out double wx0, out double wy0);
        cam.ScreenToWorld(clip.Right, clip.Bottom, out double wx1, out double wy1);
        double xmin = Math.Min(wx0, wx1) - 1.25;
        double xmax = Math.Max(wx0, wx1) + 1.25;
        double ymin = Math.Min(wy0, wy1) - 1.25;
        double ymax = Math.Max(wy0, wy1) + 1.25;
        var oldComp = dest.CompositingMode;
        var oldInterp = dest.InterpolationMode;
        var oldSmooth = dest.SmoothingMode;
        dest.CompositingMode = CompositingMode.SourceOver;
        dest.InterpolationMode = InterpolationMode.NearestNeighbor;
        dest.PixelOffsetMode = PixelOffsetMode.None;
        var oldDestClip = dest.Clip;
        if (HasCrop)
        {
            cam.WorldToScreen(CropMinX, CropMaxY, out float x0, out float y0);
            cam.WorldToScreen(CropMaxX, CropMinY, out float x1, out float y1);
            float l = Math.Min(x0, x1);
            float t = Math.Min(y0, y1);
            dest.SetClip(new RectangleF(l, t, Math.Max(Math.Abs(x1 - x0), 1), Math.Max(Math.Abs(y1 - y0), 1)), CombineMode.Intersect);
        }
        foreach (var layer in layers)
        {
            tg.Clear(Color.Transparent);
            tg.CompositingMode = CompositingMode.SourceCopy;
            tg.SmoothingMode = SmoothingMode.AntiAlias;
            tg.PixelOffsetMode = PixelOffsetMode.HighQuality;
            var color = Color.FromArgb(Math.Max(0, Math.Min(255, layer.A)), layer.R, layer.G, layer.B);
            var clear = Color.FromArgb(0, 0, 0, 0);
            using var darkBrush = new SolidBrush(color);
            using var clearBrush = new SolidBrush(clear);
            using var darkPen = new Pen(color)
            {
                StartCap = LineCap.Round,
                EndCap = LineCap.Round,
                LineJoin = LineJoin.Round,
            };
            using var clearPen = new Pen(clear)
            {
                StartCap = LineCap.Round,
                EndCap = LineCap.Round,
                LineJoin = LineJoin.Round,
            };
            var xf = layer.Xf;
            foreach (var p in layer.Prims)
            {
                if (!PrimHitsWorld(p, xf, cam, xmin, ymin, xmax, ymax))
                    continue;
                bool dark = xf.Positive ? !p.Clear : p.Clear;
                DrawOneGerberPrim(tg, p, xf, ox, oy, w, h, dark ? darkBrush : clearBrush, dark ? darkPen : clearPen, cam);
            }
            dest.DrawImageUnscaled(scratch, clip.X, clip.Y);
        }
        dest.Clip = oldDestClip;
        dest.CompositingMode = oldComp;
        dest.InterpolationMode = oldInterp;
        dest.SmoothingMode = oldSmooth;
    }

    static bool PrimHitsWorld(
        GerberPrim p,
        LayerXform xf,
        ViewCam cam,
        double xmin,
        double ymin,
        double xmax,
        double ymax)
    {
        double a = p.MinX, b = p.MinY, c = p.MaxX, d = p.MaxY;
        if (xf != null && !xf.IsIdentity)
        {
            double x0 = a, y0 = b, x1 = c, y1 = b, x2 = c, y2 = d, x3 = a, y3 = d;
            xf.Apply(ref x0, ref y0, cam.Cx, cam.Cy);
            xf.Apply(ref x1, ref y1, cam.Cx, cam.Cy);
            xf.Apply(ref x2, ref y2, cam.Cx, cam.Cy);
            xf.Apply(ref x3, ref y3, cam.Cx, cam.Cy);
            a = Math.Min(Math.Min(x0, x1), Math.Min(x2, x3));
            c = Math.Max(Math.Max(x0, x1), Math.Max(x2, x3));
            b = Math.Min(Math.Min(y0, y1), Math.Min(y2, y3));
            d = Math.Max(Math.Max(y0, y1), Math.Max(y2, y3));
        }
        return c >= xmin && a <= xmax && d >= ymin && b <= ymax;
    }

    List<GerberDrawLayer> PaintGerberLayers()
    {
        var ordered = new List<GerberDrawLayer>();
        if (_gerberLayers == null)
            return ordered;
        GerberDrawLayer? front = null;
        foreach (var layer in _gerberLayers)
        {
            if (!layer.Visible || layer.Prims.Count == 0)
                continue;
            if (!string.IsNullOrEmpty(GraphicLayer)
                && string.Equals(layer.Name, GraphicLayer, StringComparison.OrdinalIgnoreCase))
            {
                front = layer;
                continue;
            }
            ordered.Add(layer);
        }
        if (front != null)
            ordered.Add(front);
        return ordered;
    }

    public bool TryGerberLayerRgb(string name, out int r, out int g, out int b)
    {
        r = g = b = 0;
        if (_gerberLayers == null || string.IsNullOrEmpty(name))
            return false;
        foreach (var layer in _gerberLayers)
        {
            if (!string.Equals(layer.Name, name, StringComparison.OrdinalIgnoreCase))
                continue;
            r = layer.R;
            g = layer.G;
            b = layer.B;
            return true;
        }
        return false;
    }

    void DrawOneGerberPrim(
        Graphics g,
        GerberPrim p,
        LayerXform xf,
        float ox,
        float oy,
        int w,
        int h,
        Brush brush,
        Pen pen,
        ViewCam cam)
    {
        float sc = (float)Math.Max(cam.Scale, 1e-12);
        if (p.Kind == 'C')
        {
            double wx = p.X, wy = p.Y;
            XformWorld(xf, ref wx, ref wy, cam);
            cam.WorldToScreen(wx, wy, out float cx, out float cy);
            cx -= ox;
            cy -= oy;
            float rx = Math.Max(0.4f, p.Rad * sc);
            if (cx + rx < 0 || cy + rx < 0 || cx - rx > w || cy - rx > h)
                return;
            g.FillEllipse(brush, cx - rx, cy - rx, rx * 2f, rx * 2f);
            return;
        }
        if (p.Kind == 'R')
        {
            float hw = Math.Abs(p.W) * 0.5f;
            float hh = Math.Abs(p.H) * 0.5f;
            if (xf.NeedsPoly)
            {
                var box = new PointF[]
                {
                    new((float)(p.X - hw), (float)(p.Y - hh)),
                    new((float)(p.X + hw), (float)(p.Y - hh)),
                    new((float)(p.X + hw), (float)(p.Y + hh)),
                    new((float)(p.X - hw), (float)(p.Y + hh)),
                };
                var pts = MapPoints(box, ox, oy, xf, cam);
                if (pts.Length >= 3 && PolyHits(pts, w, h))
                    g.FillPolygon(brush, pts, FillMode.Winding);
                return;
            }
            double x0w = p.X - hw, y0w = p.Y + hh, x1w = p.X + hw, y1w = p.Y - hh;
            XformWorld(xf, ref x0w, ref y0w, cam);
            XformWorld(xf, ref x1w, ref y1w, cam);
            cam.WorldToScreen(x0w, y0w, out float x0, out float y0);
            cam.WorldToScreen(x1w, y1w, out float x1, out float y1);
            x0 -= ox;
            y0 -= oy;
            x1 -= ox;
            y1 -= oy;
            float left = Math.Min(x0, x1);
            float top = Math.Min(y0, y1);
            float rw = Math.Abs(x1 - x0);
            float rh = Math.Abs(y1 - y0);
            if (left + rw < 0 || top + rh < 0 || left > w || top > h)
                return;
            g.FillRectangle(brush, left, top, Math.Max(rw, 0.4f), Math.Max(rh, 0.4f));
            return;
        }
        if (p.Kind == 'P')
        {
            var pts = MapPoints(p.Pts, ox, oy, xf, cam);
            if (pts.Length < 3)
                return;
            if (!PolyHits(pts, w, h))
                return;
            g.FillPolygon(brush, pts, FillMode.Winding);
            return;
        }
        if (p.Kind == 'S')
        {
            var pts = MapPoints(p.Pts, ox, oy, xf, cam);
            if (pts.Length < 2)
                return;
            float pw = Math.Max(0.6f, p.Width * sc);
            if (!StrokeHits(pts, pw, w, h))
                return;
            pen.Width = pw;
            if (pts.Length == 2)
                g.DrawLine(pen, pts[0], pts[1]);
            else
                g.DrawLines(pen, pts);
        }
    }

    PointF[] MapPoints(PointF[] world, float ox, float oy, LayerXform? xf, ViewCam cam)
    {
        var pts = new PointF[world.Length];
        for (int i = 0; i < world.Length; i++)
        {
            double wx = world[i].X, wy = world[i].Y;
            XformWorld(xf, ref wx, ref wy, cam);
            cam.WorldToScreen(wx, wy, out float sx, out float sy);
            pts[i] = new PointF(sx - ox, sy - oy);
        }
        return pts;
    }

    void XformWorld(LayerXform? xf, ref double x, ref double y, ViewCam cam)
    {
        if (xf == null || xf.IsIdentity)
            return;
        xf.Apply(ref x, ref y, cam.Cx, cam.Cy);
    }

    void XformWorld(LayerXform? xf, ref double x, ref double y)
    {
        if (xf == null || xf.IsIdentity)
            return;
        double cx = (Origin[0] + Origin[2]) * 0.5;
        double cy = (Origin[1] + Origin[3]) * 0.5;
        xf.Apply(ref x, ref y, cx, cy);
    }

    void InverseWorld(LayerXform? xf, ref double x, ref double y)
    {
        if (xf == null || xf.IsIdentity)
            return;
        double cx = (Origin[0] + Origin[2]) * 0.5;
        double cy = (Origin[1] + Origin[3]) * 0.5;
        xf.Inverse(ref x, ref y, cx, cy);
    }

    public void PadDisplayXY(GraphicPad gp, out double x, out double y)
    {
        x = gp.X;
        y = gp.Y;
        XformWorld(LayerXformOf(gp.Layer), ref x, ref y);
    }

    static bool PolyHits(PointF[] pts, int w, int h)
    {
        float minX = pts[0].X, maxX = pts[0].X, minY = pts[0].Y, maxY = pts[0].Y;
        for (int i = 1; i < pts.Length; i++)
        {
            float x = pts[i].X, y = pts[i].Y;
            if (x < minX) minX = x;
            if (x > maxX) maxX = x;
            if (y < minY) minY = y;
            if (y > maxY) maxY = y;
        }
        return maxX >= 0 && maxY >= 0 && minX <= w && minY <= h;
    }

    static bool StrokeHits(PointF[] pts, float width, int w, int h)
    {
        float pad = width * 0.5f + 1f;
        float minX = pts[0].X, maxX = pts[0].X, minY = pts[0].Y, maxY = pts[0].Y;
        for (int i = 1; i < pts.Length; i++)
        {
            float x = pts[i].X, y = pts[i].Y;
            if (x < minX) minX = x;
            if (x > maxX) maxX = x;
            if (y < minY) minY = y;
            if (y > maxY) maxY = y;
        }
        return maxX + pad >= 0 && maxY + pad >= 0 && minX - pad <= w && minY - pad <= h;
    }

    sealed class GerberDrawLayer
    {
        public string Name = "";
        public int R, G, B, A = 177;
        public bool Visible = true;
        public LayerXform Xf = new();
        public readonly List<GerberPrim> Prims = new();
    }

    sealed class GerberPrim
    {
        public char Kind;
        public bool Clear;
        public float X, Y, W, H, Rad, Width;
        public float MinX, MinY, MaxX, MaxY;
        public PointF[] Pts = new PointF[0];
    }

    readonly struct ViewCam
    {
        public readonly double Scale, Vcx, Vcy, Cx, Cy;
        public readonly int W, H;

        public static ViewCam Of(BoardPanel p)
        {
            var s = p.ClientSize;
            return new ViewCam(
                p.Scale,
                p.Vcx,
                p.Vcy,
                (p.Origin[0] + p.Origin[2]) * 0.5,
                (p.Origin[1] + p.Origin[3]) * 0.5,
                Math.Max(s.Width, 1),
                Math.Max(s.Height, 1));
        }

        public ViewCam(double scale, double vcx, double vcy, double cx, double cy, int w, int h)
        {
            Scale = scale;
            Vcx = vcx;
            Vcy = vcy;
            Cx = cx;
            Cy = cy;
            W = w;
            H = h;
        }

        public void WorldToScreen(double x, double y, out float sx, out float sy)
        {
            double sc = Scale < 1e-12 ? 1e-12 : Scale;
            sx = (float)(W / 2.0 + (x - Vcx) * sc);
            sy = (float)(H / 2.0 - (y - Vcy) * sc);
        }

        public void ScreenToWorld(double sx, double sy, out double x, out double y)
        {
            double sc = Scale < 1e-12 ? 1e-12 : Scale;
            x = Vcx + (sx - W / 2.0) / sc;
            y = Vcy + (H / 2.0 - sy) / sc;
        }
    }

    bool PanByScrollWindow(int sdx, int sdy)
    {
        // YuHua isPanning: blit the last client 1:1 frame by the mouse delta.
        // Newly exposed edges stay black until the idle GerberDraw redraw.
        // Never fill those edges from the preview PNG (zoomed NN stairs).
        if (sdx == 0 && sdy == 0)
            return true;
        int w = ClientSize.Width;
        int h = ClientSize.Height;
        if (w < 2 || h < 2)
            return false;
        try
        {
            EnsureFrame();
            if (_frame == null || _scratch == null || _frameG == null || _scratchG == null)
                return false;
            if (Math.Abs(sdx) >= w || Math.Abs(sdy) >= h)
            {
                _frameG.ResetClip();
                PrepBlit(_frameG);
                _frameG.Clear(Color.Black);
                _panShifted = true;
                CaptureFrameCamera();
                return true;
            }
            _scratchG.ResetClip();
            PrepBlit(_scratchG);
            _scratchG.Clear(Color.Black);
            _scratchG.DrawImageUnscaled(_frame, sdx, sdy);
            var swapBmp = _frame;
            _frame = _scratch;
            _scratch = swapBmp;
            var swapG = _frameG;
            _frameG = _scratchG;
            _scratchG = swapG;
            _panShifted = true;
            CaptureFrameCamera();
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
        g.FillRectangle(Brushes.Red, _last.X - 1, _last.Y - 1, 3, 3);
        g.SmoothingMode = oldSmooth;
        g.PixelOffsetMode = oldOffset;
        g.CompositingMode = oldComp;
    }

    void DrawParts(Graphics g, bool skipPadGlow = false)
    {
        // YuHua coord layer: red @ 50 alpha. Never yellow CAD boxes/labels on the Gerber.
        using var coordFill = new SolidBrush(Color.FromArgb(50, 255, 0, 0));
        using var coordPen = new Pen(Color.FromArgb(80, 255, 0, 0), 1f);
        using var sel = new Pen(Color.FromArgb(242, 225, 74), 1f);
        using var txt = new SolidBrush(Color.FromArgb(242, 225, 74));
        int cw = Math.Max(ClientSize.Width, 1);
        int ch = Math.Max(ClientSize.Height, 1);
        if (ShowMarkers)
            DrawPcbFrame(g, 1f);
        if (!skipPadGlow)
        {
            using var glowPad = new SolidBrush(Color.FromArgb(90, 255, 255, 255));
            foreach (var gp in GraphicPads)
            {
                if (!gp.Selected) continue;
                if (!PassesGraphicLayer(gp)) continue;
                var outline = ScreenPoly(gp);
                if (outline.Length >= 3)
                {
                    if (!PolyHits(outline, cw, ch)) continue;
                    g.FillPolygon(glowPad, outline, FillMode.Winding);
                    g.DrawPolygon(sel, outline);
                }
                else
                {
                    PointF[] box = ScreenPadBox(gp);
                    if (box.Length < 3 || !PolyHits(box, cw, ch)) continue;
                    g.FillPolygon(glowPad, box, FillMode.Winding);
                    g.DrawPolygon(sel, box);
                }
            }
        }
        if (!ShowMarkers)
            return;
        foreach (var p in Parts)
        {
            if (HideArray && IsArrayCopy(p.Refdes))
                continue;
            CadWorld(p, out double px, out double py);
            CadBodySize(p, out double pw, out double ph);
            double deg = p.Rot + CadRot;
            PointF[] box = WorldBoxScreen(px, py, pw, ph, deg);
            if (!PolyHits(box, cw, ch))
                continue;
            if (_findPulse && p.Selected)
            {
                using var glow = new SolidBrush(Color.FromArgb(160, 242, 225, 74));
                g.FillPolygon(glow, box, FillMode.Winding);
            }
            if (p.Selected)
            {
                g.DrawPolygon(sel, box);
                DrawPolarDot(g, p, px, py, pw, ph, deg, sel);
                WorldToScreen(px, py, out float cx, out float cy);
                float half = (float)(SelectCrossMm * Scale);
                g.DrawLine(sel, cx - half, cy, cx + half, cy);
                g.DrawLine(sel, cx, cy - half, cx, cy + half);
            }
            else
            {
                g.FillPolygon(coordFill, box, FillMode.Winding);
                g.DrawPolygon(coordPen, box);
            }
            if (ShowLabels && !string.IsNullOrEmpty(p.Refdes))
                g.DrawString(p.Refdes, Font, txt, box[0].X, box[0].Y);
        }
        if (!HideArray && ArrayGhosts.Count > 0)
        {
            using var ghost = new Pen(Color.FromArgb(120, 242, 225, 74), 1f);
            ghost.DashStyle = DashStyle.Dash;
            foreach (var p in ArrayGhosts)
            {
                CadWorld(p, out double gx, out double gy);
                CadBodySize(p, out double gw, out double gh);
                PointF[] box = WorldBoxScreen(gx, gy, gw, gh, p.Rot + CadRot);
                if (!PolyHits(box, cw, ch))
                    continue;
                g.DrawPolygon(ghost, box);
            }
        }
    }

    protected override void OnMouseWheel(MouseEventArgs e)
    {
        PcbImagePanel_MouseWheel(this, e);
    }

    void PcbImagePanel_MouseWheel(object? sender, MouseEventArgs e)
    {
        if (ClientSize.Width < 8)
            return;
        Point client = e.Location;
        ScreenToWorld(client.X, client.Y, out double wx, out double wy);
        // GerView: snapshot the last 1:1 canvas camera, then scale around the cursor.
        if (_frame != null && (!_frameCamValid || Math.Abs(Scale - _frameScale) <= 1e-4))
            CaptureFrameCamera();
        // smt-mes on_wheel: factor = 1.1 ** (delta/120), scale clamp 0.02..600 px/mm.
        double factor = Math.Pow(1.1, e.Delta / 120.0);
        double old = Scale;
        Scale = Math.Min(600.0, Math.Max(0.02, old * factor));
        _userZoom = true;
        _panShifted = false;
        KeepWorldUnderClient(wx, wy, client);
        _last = client;
        _crossOn = true;
        _viewGen++;
        Invalidate();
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
        _viewGen++;
        HideScrollBars();
        if (!_userZoom)
            FitView();
        Invalidate();
        ViewIdle?.Invoke();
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
            _panLast = e.Location;
            _panVcx = Vcx;
            _panVcy = Vcy;
            _panShifted = false;
            HideCross();
            Cursor = Cursors.SizeAll;
            EnsureFrame();
            if (_frame != null && !FrameZoomFollow())
            {
                bool stale = !_frameCamValid
                    || Math.Abs(Scale - _frameScale) > 1e-4
                    || _frame.Width != ClientSize.Width
                    || _frame.Height != ClientSize.Height;
                if (stale)
                {
                    if (_aa != null && Math.Abs(Scale - _aaScale) <= 1e-4)
                        PaintAaFrame(ClientRectangle);
                    else if (_frameG != null)
                        PaintBoardInto(_frameG, ClientRectangle);
                    CaptureFrameCamera();
                }
            }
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
            ShowCrossAt(e.Location);
            ViewIdle?.Invoke();
            return;
        }
        if (_marquee && e.Button == MouseButtons.Left)
        {
            int dx = Math.Abs(e.X - _marqueeA.X);
            int dy = Math.Abs(e.Y - _marqueeA.Y);
            _marqueeB = e.Location;
            bool dragged = dx > 3 || dy > 3;
            _marquee = false;
            _marqueeOn = false;
            Capture = false;
            if (dragged)
            {
                RectangleF mm = ClientToMmRect(_marqueeA, e.Location);
                LastMarqueeMm = mm;
                HasLastMarquee = mm.Width > 0.05 && mm.Height > 0.05;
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
            // smt-mes on_drag_r: vcx = vx - dx/scale; vcy = vy + dy/scale.
            // YuHua isPanning: shift the last 1:1 frame by the same pixel delta.
            double sc = Math.Max(Scale, 1e-12);
            Vcx = _panVcx - (e.X - _panMouse.X) / sc;
            Vcy = _panVcy + (e.Y - _panMouse.Y) / sc;
            int sdx = e.X - _panLast.X;
            int sdy = e.Y - _panLast.Y;
            _panLast = e.Location;
            _viewGen++;
            if (IsHandleCreated && (sdx != 0 || sdy != 0))
            {
                try
                {
                    if (FrameZoomFollow())
                        _panShifted = false;
                    else if (!PanByScrollWindow(sdx, sdy))
                        _panShifted = false;
                    Invalidate();
                }
                catch (Exception)
                {
                    Invalidate();
                }
            }
            ViewIdle?.Invoke();
            return;
        }
        if (_marquee)
        {
            _marqueeB = e.Location;
            _marqueeOn = Math.Abs(e.X - _marqueeA.X) > 2 || Math.Abs(e.Y - _marqueeA.Y) > 2;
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
        Invalidate();
        try
        {
            Update();
        }
        catch (Exception)
        {
        }
    }

    static Rectangle NormClientRect(Point a, Point b)
    {
        int x = Math.Min(a.X, b.X);
        int y = Math.Min(a.Y, b.Y);
        return new Rectangle(x, y, Math.Abs(b.X - a.X), Math.Abs(b.Y - a.Y));
    }

    /// <summary>smt-mes on_drag_l: yellow dashed create_rectangle, client DC, under the hair.</summary>
    void DrawMarqueeGdi(Graphics g)
    {
        if (!_marquee)
            return;
        Rectangle r = NormClientRect(_marqueeA, _marqueeB);
        if (r.Width < 2 && r.Height < 2)
            return;
        if (r.Width < 2)
            r.Width = 2;
        if (r.Height < 2)
            r.Height = 2;
        var oldSmooth = g.SmoothingMode;
        g.SmoothingMode = SmoothingMode.None;
        using (var p = new Pen(Color.Yellow, 1f))
        {
            p.DashStyle = DashStyle.Dash;
            g.DrawRectangle(p, r);
        }
        g.SmoothingMode = oldSmooth;
    }

    void SelectAtClient(Point client)
    {
        MmAtClient(client, out double x, out double y);
        if (ShowMarkers && Parts.Count > 0 && SelectPartAt(client, x, y))
        {
            ToolFlash?.Invoke("picked");
            return;
        }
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
                double lx = x, ly = y;
                InverseWorld(LayerXformOf(gp.Layer), ref lx, ref ly);
                if (!HitsGraphicPoint(gp, lx, ly)) continue;
                double d = (gp.X - lx) * (gp.X - lx) + (gp.Y - ly) * (gp.Y - ly);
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
            SelectionChanged?.Invoke();
            return;
        }
        SelectPartAt(client, x, y);
    }

    bool SelectPartAt(Point client, double x, double y)
    {
        BoardPart? hit = null;
        foreach (var p in Parts)
        {
            CadWorld(p, out double px, out double py);
            CadBodySize(p, out double pw, out double ph);
            if (HitsRotated(px, py, pw, ph, p.Rot + CadRot, x, y) || HitsPartLabel(p, client))
                hit = p;
        }
        foreach (var p in Parts)
            p.Selected = hit != null && ReferenceEquals(p, hit);
        SelectionChanged?.Invoke();
        return hit != null;
    }

    bool HitsPartLabel(BoardPart p, Point client)
    {
        if (!ShowLabels || string.IsNullOrEmpty(p.Refdes))
            return false;
        CadWorld(p, out double px, out double py);
        CadBodySize(p, out double pw, out double ph);
        PointF[] box = WorldBoxScreen(px, py, pw, ph, p.Rot + CadRot);
        if (box.Length == 0)
            return false;
        Size sz = TextRenderer.MeasureText(p.Refdes, Font);
        var r = new Rectangle((int)Math.Floor(box[0].X), (int)Math.Floor(box[0].Y), Math.Max(sz.Width, 8), Math.Max(sz.Height, 8));
        r.Inflate(2, 2);
        return r.Contains(client);
    }

    public void SelectInMm(RectangleF mm)
    {
        // 羽华 ObjectInSelectedRegion(..., IsSpecialPad=true, IsCtrl=false)：
        // 默认替换当前框；Ctrl 连框连选。无 Shift 减去。
        bool add = (Control.ModifierKeys & Keys.Control) != 0;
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
            int total = 0;
            foreach (var gp in GraphicPads)
            {
                if (!PassesGraphicLayer(gp))
                {
                    if (!add) gp.Selected = false;
                    continue;
                }
                bool hit = GraphicHitsMarquee(gp, mm);
                gp.Selected = hit || (add && gp.Selected);
                if (hit) n++;
                if (gp.Selected) total++;
            }
            if (n == 0)
                ToolFlash?.Invoke("marquee-miss");
            else
                ToolFlash?.Invoke("boxed-pads:" + total.ToString());
            SelectionChanged?.Invoke();
            return;
        }
        int hitParts = 0;
        foreach (var p in Parts)
        {
            CadWorld(p, out double px, out double py);
            CadDrawSize(p, out double pw, out double ph);
            var box = new BoardPart { X = px, Y = py, W = pw, H = ph };
            bool hit = HitsMarquee(box, mm);
            if (hit)
            {
                p.Selected = true;
                hitParts++;
            }
            else if (!add)
                p.Selected = false;
        }
        if (hitParts == 0)
            ToolFlash?.Invoke("marquee-miss");
        SelectionChanged?.Invoke();
    }

    PointF[] ScreenPoly(GraphicPad gp)
    {
        if (gp.Pts == null || gp.Pts.Length < 3)
            return new PointF[0];
        var xf = LayerXformOf(gp.Layer);
        var pts = new PointF[gp.Pts.Length];
        for (int i = 0; i < gp.Pts.Length; i++)
        {
            double wx = gp.Pts[i].X, wy = gp.Pts[i].Y;
            XformWorld(xf, ref wx, ref wy);
            WorldToScreen(wx, wy, out float sx, out float sy);
            pts[i] = new PointF(sx, sy);
        }
        return pts;
    }

    PointF[] ScreenPadBox(GraphicPad gp)
    {
        PadLocalExtent(gp, out double minX, out double minY, out double maxX, out double maxY);
        var xf = LayerXformOf(gp.Layer);
        double[] xs = { minX, maxX, maxX, minX };
        double[] ys = { minY, minY, maxY, maxY };
        var pts = new PointF[4];
        for (int i = 0; i < 4; i++)
        {
            double wx = xs[i], wy = ys[i];
            XformWorld(xf, ref wx, ref wy);
            WorldToScreen(wx, wy, out float sx, out float sy);
            pts[i] = new PointF(sx, sy);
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
            WorldToScreen(wx, wy, out float sx, out float sy);
            pts[i] = new PointF(sx, sy);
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
        WorldToScreen(px + dx, py + dy, out float zx, out float zy);
        float rr = Math.Max(2f, (float)(0.25 * Scale));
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
    /// YuHua / GerberVS BoundingBox of a pad: outline AABB, else aperture around flash XY.
    /// ToCenter = midpoint of this box.
    /// </summary>
    public static void PadLocalExtent(
        GraphicPad gp,
        out double minX,
        out double minY,
        out double maxX,
        out double maxY)
    {
        if (gp.Pts != null && gp.Pts.Length >= 3)
        {
            minX = maxX = gp.Pts[0].X;
            minY = maxY = gp.Pts[0].Y;
            for (int i = 1; i < gp.Pts.Length; i++)
            {
                double x = gp.Pts[i].X, y = gp.Pts[i].Y;
                if (x < minX) minX = x;
                if (x > maxX) maxX = x;
                if (y < minY) minY = y;
                if (y > maxY) maxY = y;
            }
            return;
        }
        double hw = Math.Max(Math.Abs(gp.W), 0.05) / 2.0;
        double hh = Math.Max(Math.Abs(gp.H), 0.05) / 2.0;
        minX = gp.X - hw;
        maxX = gp.X + hw;
        minY = gp.Y - hh;
        maxY = gp.Y + hh;
    }

    /// <summary>YuHua BoundingBox.ToCenter: AABB midpoint, not D03 flash XY.</summary>
    public static void PadLocalCenter(GraphicPad gp, out double x, out double y)
    {
        PadLocalExtent(gp, out double minX, out double minY, out double maxX, out double maxY);
        x = (minX + maxX) / 2.0;
        y = (minY + maxY) / 2.0;
    }

    public void PadWorldExtent(
        GraphicPad gp,
        out double minX,
        out double minY,
        out double maxX,
        out double maxY)
    {
        var xf = LayerXformOf(gp.Layer);
        if (gp.Pts != null && gp.Pts.Length >= 3)
        {
            minX = minY = 1e18;
            maxX = maxY = -1e18;
            for (int i = 0; i < gp.Pts.Length; i++)
            {
                double wx = gp.Pts[i].X, wy = gp.Pts[i].Y;
                XformWorld(xf, ref wx, ref wy);
                if (wx < minX) minX = wx;
                if (wx > maxX) maxX = wx;
                if (wy < minY) minY = wy;
                if (wy > maxY) maxY = wy;
            }
            return;
        }
        PadLocalExtent(gp, out double a, out double b, out double c, out double d);
        double[] xs = { a, c, c, a };
        double[] ys = { b, b, d, d };
        minX = minY = 1e18;
        maxX = maxY = -1e18;
        for (int i = 0; i < 4; i++)
        {
            double wx = xs[i], wy = ys[i];
            XformWorld(xf, ref wx, ref wy);
            if (wx < minX) minX = wx;
            if (wx > maxX) maxX = wx;
            if (wy < minY) minY = wy;
            if (wy > maxY) maxY = wy;
        }
    }

    static bool ExtentHitsMarquee(
        double minX,
        double minY,
        double maxX,
        double maxY,
        RectangleF mm)
    {
        // YuHua ObjectInSelectedRegion(..., IsSpecialPad=true): Graphics.IsVisible
        // on BoundingBox.ToRectangle — AABB ∩ marquee, not flash-center-only.
        return minX <= mm.Right && maxX >= mm.Left && minY <= mm.Bottom && maxY >= mm.Top;
    }

    public bool GraphicHitsMarquee(GraphicPad gp, RectangleF mm)
    {
        PadWorldExtent(gp, out double minX, out double minY, out double maxX, out double maxY);
        return ExtentHitsMarquee(minX, minY, maxX, maxY, mm);
    }

    /// <summary>
    /// YuHua ObjectInSelectedRegion IsSpecialPad: pad BoundingBox intersects the box.
    /// </summary>
    public static bool HitsGraphic(GraphicPad gp, RectangleF mm)
    {
        PadLocalExtent(gp, out double minX, out double minY, out double maxX, out double maxY);
        return ExtentHitsMarquee(minX, minY, maxX, maxY, mm);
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

    public int DeleteSelectedParts()
    {
        int n = Parts.RemoveAll(p => p.Selected);
        if (n > 0)
            Invalidate();
        return n;
    }

    public int KeepSelectedParts()
    {
        int sel = 0;
        foreach (var p in Parts)
        {
            if (p.Selected)
                sel++;
        }
        if (sel == 0)
            return 0;
        int before = Parts.Count;
        Parts.RemoveAll(p => !p.Selected);
        int n = before - Parts.Count;
        if (n > 0)
            Invalidate();
        return n;
    }

    public void CenterOnMm(double x, double y)
    {
        if (ClientSize.Width < 8)
            return;
        _userZoom = true;
        Vcx = x;
        Vcy = y;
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
        if (ClientSize.Width < 8)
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
        double pxMm = Math.Min(ClientSize.Width / w, ClientSize.Height / h) * 0.92;
        Scale = Math.Min(600.0, Math.Max(0.02, pxMm));
        _userZoom = true;
        Vcx = (minX + maxX) / 2.0;
        Vcy = (minY + maxY) / 2.0;
        DropFrame();
        _viewGen++;
        Invalidate();
        ViewIdle?.Invoke();
    }

    public void SetScaleKeepCenter(double scale)
    {
        if (ClientSize.Width < 8)
            return;
        Point client = new Point(ClientSize.Width / 2, ClientSize.Height / 2);
        ScreenToWorld(client.X, client.Y, out double wx, out double wy);
        if (_frame != null && (!_frameCamValid || Math.Abs(Scale - _frameScale) <= 1e-4))
            CaptureFrameCamera();
        double next = Math.Min(600.0, Math.Max(0.02, scale));
        if (Math.Abs(next - Scale) < 1e-9)
            return;
        Scale = next;
        _userZoom = true;
        _panShifted = false;
        KeepWorldUnderClient(wx, wy, client);
        _viewGen++;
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
            WorldToScreen(wx, wy, out float sx, out float sy);
            pts[i] = new PointF(sx, sy);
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
        if (LockCross && _crossOn && !_marquee)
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
        if (_marquee)
            Invalidate();
        else
        {
            if (was)
                InvalidateHair(old);
            InvalidateHair(client);
        }
    }

    void HideCross()
    {
        if (!_crossOn)
            return;
        Point old = _last;
        _crossOn = false;
        if (IsHandleCreated)
            InvalidateHair(old);
    }

    void InvalidateHair(Point p)
    {
        int w = Math.Max(ClientSize.Width, 1);
        int h = Math.Max(ClientSize.Height, 1);
        Invalidate(new Rectangle(0, p.Y - 1, w, 3));
        Invalidate(new Rectangle(p.X - 1, 0, 3, h));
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

sealed class LayerXform
{
    public bool Positive = true;
    public bool FlipX;
    public bool FlipY;
    public bool Rot180;
    public double Angle;
    public double OffX;
    public double OffY;

    public bool IsIdentity =>
        Positive
        && !FlipX
        && !FlipY
        && !Rot180
        && Math.Abs(Angle) < 1e-9
        && Math.Abs(OffX) < 1e-12
        && Math.Abs(OffY) < 1e-12;

    public bool NeedsPoly =>
        Math.Abs(Angle) > 1e-6 || (FlipX && FlipY && !Rot180 && Math.Abs(Angle) > 1e-6);

    public void CopyFrom(LayerXform other)
    {
        Positive = other.Positive;
        FlipX = other.FlipX;
        FlipY = other.FlipY;
        Rot180 = other.Rot180;
        Angle = other.Angle;
        OffX = other.OffX;
        OffY = other.OffY;
    }

    public void Apply(ref double x, ref double y, double cx, double cy)
    {
        if (FlipX)
            x = 2.0 * cx - x;
        if (FlipY)
            y = 2.0 * cy - y;
        if (Rot180)
        {
            x = 2.0 * cx - x;
            y = 2.0 * cy - y;
        }
        if (Math.Abs(Angle) > 1e-9)
        {
            double rad = Angle * Math.PI / 180.0;
            double dx = x - cx, dy = y - cy;
            double c = Math.Cos(rad), s = Math.Sin(rad);
            x = cx + dx * c - dy * s;
            y = cy + dx * s + dy * c;
        }
        x += OffX;
        y += OffY;
    }

    public void Inverse(ref double x, ref double y, double cx, double cy)
    {
        x -= OffX;
        y -= OffY;
        if (Math.Abs(Angle) > 1e-9)
        {
            double rad = -Angle * Math.PI / 180.0;
            double dx = x - cx, dy = y - cy;
            double c = Math.Cos(rad), s = Math.Sin(rad);
            x = cx + dx * c - dy * s;
            y = cy + dx * s + dy * c;
        }
        if (Rot180)
        {
            x = 2.0 * cx - x;
            y = 2.0 * cy - y;
        }
        if (FlipY)
            y = 2.0 * cy - y;
        if (FlipX)
            x = 2.0 * cx - x;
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
