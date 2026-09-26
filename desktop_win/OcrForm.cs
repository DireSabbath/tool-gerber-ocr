using System;
using System.Drawing;
using System.Globalization;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

/// <summary>
/// 位号OCR实时校正：预览器件图形，勾选自动标注则扫描丝印位号并贴标签，
/// 取消勾选则只显示图形，点选后手动输入位号。
/// </summary>
sealed class OcrForm : Form
{
    readonly BoardPanel _src;
    readonly BoardPanel _view = new();
    readonly ListBox _list = new() { Dock = DockStyle.Fill };
    readonly TextBox _ref = new();
    readonly CheckBox _auto = new();
    readonly Label _hint = new();
    readonly Label _zoom = new();
    readonly TrackBar _zoomBar = new();
    readonly Func<Action<string>?, Action?, bool> _startAutoOcr;
    const double ZoomMin = 0.02;
    const double ZoomMax = 600.0;
    const int ZoomTicks = 400;
    int _i;
    bool _sync;
    bool _syncZoom;
    bool _ocrStarted;
    bool _ocrDone;

    public OcrForm(BoardPanel board, Func<Action<string>?, Action?, bool> startAutoOcr)
    {
        _src = board;
        _startAutoOcr = startAutoOcr;
        Text = Gv.OcrTitle;
        UiChrome.ApplyFont(this);
        Width = 920;
        Height = 580;
        MinimumSize = new Size(640, 400);
        StartPosition = FormStartPosition.CenterParent;
        ShowInTaskbar = false;
        KeyPreview = true;
        KeyDown += OnKey;
        BackColor = SystemColors.Control;

        _list.IntegralHeight = false;
        _list.BackColor = Color.White;
        _list.ForeColor = Color.Black;
        _list.SelectedIndexChanged += (_, _) =>
        {
            if (_sync || _list.SelectedIndex < 0)
                return;
            _i = _list.SelectedIndex;
            ShowCurrent();
        };

        var right = new Panel { Dock = DockStyle.Right, Width = 168, BackColor = Color.White };
        right.Controls.Add(_list);

        _zoomBar.AutoSize = false;
        _zoomBar.Orientation = Orientation.Vertical;
        _zoomBar.TickStyle = TickStyle.None;
        _zoomBar.Minimum = 0;
        _zoomBar.Maximum = ZoomTicks;
        _zoomBar.TickFrequency = ZoomTicks;
        _zoomBar.Width = 16;
        _zoomBar.Dock = DockStyle.Right;
        _zoomBar.BackColor = SystemColors.Control;
        _zoomBar.Margin = new Padding(0);
        _zoomBar.Value = ScaleToTick(4.0);
        _zoomBar.Scroll += OnZoomBar;
        _zoomBar.ValueChanged += OnZoomBar;

        var bar = new Panel { Dock = DockStyle.Bottom, Height = 36, BackColor = SystemColors.Control };
        var refLbl = new Label
        {
            Text = Gv.RefdesLabel,
            AutoSize = true,
            Left = 8,
            Top = 10,
        };
        _ref.Left = 44;
        _ref.Top = 6;
        _ref.Width = 88;
        _ref.KeyDown += OnRefKey;
        var prev = new Button { Text = Gv.PrevF1, AutoSize = true, Left = 140, Top = 5 };
        var next = new Button { Text = Gv.NextF2, AutoSize = true, Left = 250, Top = 5 };
        prev.Click += (_, _) => Step(-1);
        next.Click += (_, _) => Step(1);
        _auto.Text = Gv.AutoMark;
        _auto.AutoSize = true;
        _auto.Left = 370;
        _auto.Top = 8;
        _auto.Checked = true;
        _auto.CheckedChanged += OnAutoChanged;
        _hint.AutoSize = true;
        _hint.Left = 470;
        _hint.Top = 10;
        _hint.ForeColor = Color.DimGray;
        _hint.Text = "RapidOCR";
        bar.Controls.Add(refLbl);
        bar.Controls.Add(_ref);
        bar.Controls.Add(prev);
        bar.Controls.Add(next);
        bar.Controls.Add(_auto);
        bar.Controls.Add(_hint);

        _view.Dock = DockStyle.Fill;
        _view.LockCross = false;
        _view.ShowMarkers = true;
        _view.ShowLabels = true;
        _view.GraphicMode = false;
        _view.ClickTool = "select";
        _view.CoordLayerOn = true;
        _view.SelectionChanged += OnViewSel;
        _view.CrossMoved += OnViewCross;
        _view.ViewIdle += OnViewCam;

        _zoom.AutoSize = true;
        _zoom.ForeColor = Color.White;
        _zoom.BackColor = Color.Black;
        _zoom.Anchor = AnchorStyles.Bottom | AnchorStyles.Right;
        _view.Controls.Add(_zoom);
        _zoom.BringToFront();

        var canvas = new Panel { Dock = DockStyle.Fill, BackColor = Color.Black };
        canvas.Controls.Add(_view);
        canvas.Resize += (_, _) => PlaceZoom();
        _view.Resize += (_, _) => PlaceZoom();

        Controls.Add(canvas);
        Controls.Add(_zoomBar);
        Controls.Add(right);
        Controls.Add(bar);

        FormClosed += (_, _) => _view.DetachBorrowed();
        Shown += (_, _) =>
        {
            OnShownFirst();
            BeginInvoke(new Action(() =>
            {
                ZoomCluster();
                PlaceZoom();
                UpdateZoom();
            }));
        };
    }

    void PlaceZoom()
    {
        if (_zoom.Parent == null)
            return;
        int w = _zoom.Parent.ClientSize.Width;
        int h = _zoom.Parent.ClientSize.Height;
        _zoom.Left = Math.Max(4, w - _zoom.Width - 8);
        _zoom.Top = Math.Max(4, h - _zoom.Height - 6);
    }

    void OnShownFirst()
    {
        _view.BorrowPreview(_src);
        SyncParts();
        _view.ShowMarkers = true;
        _view.ShowLabels = _auto.Checked;
        Reload();
        ZoomCluster();
        PlaceZoom();
        UpdateZoom();
        if (_auto.Checked)
            KickOcr();
    }

    void SyncParts()
    {
        _view.Parts.Clear();
        foreach (var p in _src.Parts)
            _view.Parts.Add(p);
    }

    public void BeginOcr() => KickOcr();

    void KickOcr()
    {
        if (_ocrStarted)
            return;
        _ocrStarted = true;
        _hint.Text = Gv.Recognizing;
        _auto.Enabled = false;
        bool ok = _startAutoOcr(msg =>
        {
            if (IsDisposed)
                return;
            _hint.Text = string.IsNullOrEmpty(msg) ? Gv.Recognizing : msg;
            SyncListNames();
            _view.InvalidateOverlay();
        }, () =>
        {
            if (IsDisposed)
                return;
            _ocrDone = true;
            _auto.Enabled = true;
            SyncParts();
            _view.ShowLabels = _auto.Checked;
            Reload();
            _view.InvalidateOverlay();
            int named = 0;
            foreach (var p in _src.Parts)
            {
                if (!string.IsNullOrEmpty(p.Refdes))
                    named++;
            }
            string prev = _hint.Text ?? "";
            if (named == 0 && prev.IndexOf("失败", StringComparison.Ordinal) >= 0)
                _hint.Text = prev;
            else
                _hint.Text = named == 0 ? Gv.SilkNone : ("识别 " + named + "/" + _src.Parts.Count);
            ShowCurrent();
        });
        if (!ok)
        {
            _ocrStarted = false;
            _auto.Enabled = true;
            _hint.Text = Gv.NeedExtract;
        }
    }

    void SyncListNames()
    {
        _sync = true;
        try
        {
            while (_list.Items.Count < _src.Parts.Count)
                _list.Items.Add(Gv.EmptyRef);
            while (_list.Items.Count > _src.Parts.Count)
                _list.Items.RemoveAt(_list.Items.Count - 1);
            for (int i = 0; i < _src.Parts.Count; i++)
            {
                string t = string.IsNullOrEmpty(_src.Parts[i].Refdes) ? Gv.EmptyRef : _src.Parts[i].Refdes;
                if (!Equals(_list.Items[i], t))
                    _list.Items[i] = t;
            }
        }
        finally
        {
            _sync = false;
        }
        if (_i >= 0 && _i < _src.Parts.Count)
            _ref.Text = _src.Parts[_i].Refdes;
    }

    void OnAutoChanged(object? sender, EventArgs e)
    {
        _view.ShowLabels = _auto.Checked;
        _src.ShowLabels = _auto.Checked;
        _view.InvalidateOverlay();
        _src.InvalidateOverlay();
        if (_auto.Checked && !_ocrDone)
            KickOcr();
    }

    void OnViewSel()
    {
        if (_sync)
            return;
        for (int i = 0; i < _src.Parts.Count; i++)
        {
            if (!_src.Parts[i].Selected)
                continue;
            _i = i;
            SyncListIndex();
            ShowCurrent(fromView: true);
            return;
        }
    }

    void OnViewCross(Point p)
    {
        _view.MmAtClient(p, out double x, out double y);
        _view.HudText = string.Format(CultureInfo.InvariantCulture, "({0:0.00}, {1:0.00})", x, y);
        UpdateZoom();
    }

    void OnViewCam()
    {
        SyncZoomBar();
        UpdateZoom();
    }

    void OnZoomBar(object? sender, EventArgs e)
    {
        if (_syncZoom)
            return;
        _view.SetScaleKeepCenter(TickToScale(_zoomBar.Value));
        UpdateZoom();
    }

    void SyncZoomBar()
    {
        int tick = ScaleToTick(_view.Scale);
        if (_zoomBar.Value == tick)
            return;
        _syncZoom = true;
        try
        {
            _zoomBar.Value = tick;
        }
        finally
        {
            _syncZoom = false;
        }
    }

    static int ScaleToTick(double scale)
    {
        scale = Math.Min(ZoomMax, Math.Max(ZoomMin, scale));
        double t = Math.Log(scale / ZoomMin) / Math.Log(ZoomMax / ZoomMin);
        int tick = (int)Math.Round(t * ZoomTicks);
        if (tick < 0)
            return 0;
        if (tick > ZoomTicks)
            return ZoomTicks;
        return tick;
    }

    static double TickToScale(int tick)
    {
        if (tick < 0)
            tick = 0;
        if (tick > ZoomTicks)
            tick = ZoomTicks;
        return ZoomMin * Math.Pow(ZoomMax / ZoomMin, tick / (double)ZoomTicks);
    }

    void UpdateZoom()
    {
        _zoom.Text = string.Format(CultureInfo.InvariantCulture, "{0:0}:{1:0}", _view.Scale * 40.0, _view.PxPerMm * 10.0);
        PlaceZoom();
    }

    void Reload()
    {
        _sync = true;
        try
        {
            _list.Items.Clear();
            foreach (var p in _src.Parts)
                _list.Items.Add(string.IsNullOrEmpty(p.Refdes) ? Gv.EmptyRef : p.Refdes);
            if (_src.Parts.Count > 0)
            {
                if (_i < 0 || _i >= _src.Parts.Count)
                    _i = 0;
                _list.SelectedIndex = _i;
            }
        }
        finally
        {
            _sync = false;
        }
        if (_src.Parts.Count > 0)
            ShowCurrent();
    }

    void SyncListIndex()
    {
        if (_i < 0 || _i >= _list.Items.Count)
            return;
        _sync = true;
        try
        {
            _list.SelectedIndex = _i;
        }
        finally
        {
            _sync = false;
        }
    }

    void Step(int d)
    {
        if (_src.Parts.Count == 0)
            return;
        _i = (_i + d + _src.Parts.Count) % _src.Parts.Count;
        SyncListIndex();
        ShowCurrent();
    }

    void Apply()
    {
        if (_i < 0 || _i >= _src.Parts.Count)
            return;
        _src.Parts[_i].Refdes = _ref.Text.Trim();
        _src.Parts[_i].Match = "已改";
        if (_i < _list.Items.Count)
            _list.Items[_i] = string.IsNullOrEmpty(_src.Parts[_i].Refdes) ? Gv.EmptyRef : _src.Parts[_i].Refdes;
        _view.InvalidateOverlay();
        _src.InvalidateOverlay();
        Step(1);
    }

    void ShowCurrent(bool fromView = false)
    {
        if (_i < 0 || _i >= _src.Parts.Count)
            return;
        var p = _src.Parts[_i];
        _ref.Text = p.Refdes;
        if (!fromView)
        {
            _sync = true;
            try
            {
                foreach (var q in _src.Parts)
                    q.Selected = false;
                p.Selected = true;
            }
            finally
            {
                _sync = false;
            }
        }
        _src.CadWorld(p, out double x, out double y);
        _view.CenterOnMm(x, y);
        _view.PulseFind();
        _src.InvalidateOverlay();
        _ref.Focus();
        _ref.SelectAll();
        UpdateZoom();
    }

    void ZoomCluster()
    {
        if (_src.Parts.Count == 0)
        {
            _view.FitView();
            return;
        }
        double x0 = 1e18, y0 = 1e18, x1 = -1e18, y1 = -1e18;
        foreach (var p in _src.Parts)
        {
            _src.CadWorld(p, out double x, out double y);
            _src.CadBodySize(p, out double w, out double h);
            x0 = Math.Min(x0, x - w);
            y0 = Math.Min(y0, y - h);
            x1 = Math.Max(x1, x + w);
            y1 = Math.Max(y1, y + h);
        }
        _view.ZoomToMm(x0, y0, x1, y1);
    }

    void OnRefKey(object? sender, KeyEventArgs e)
    {
        if (e.KeyCode == Keys.Enter)
        {
            Apply();
            e.Handled = true;
            e.SuppressKeyPress = true;
        }
    }

    void OnKey(object? sender, KeyEventArgs e)
    {
        if (e.KeyCode == Keys.F2)
        {
            Step(1);
            e.Handled = true;
        }
        else if (e.KeyCode == Keys.F1)
        {
            Step(-1);
            e.Handled = true;
        }
    }
}
