using System;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

/// <summary>
/// GerView chrome: dark #1c1c1c bars, colored command buttons, yellow labels.
/// Default WinForms renderers ignore BackColor (the washed-out system chrome).
/// </summary>
static class UiChrome
{
    public static readonly Color Bar = Color.FromArgb(0x1c, 0x1c, 0x1c);
    public static readonly Color Status = Color.FromArgb(0x11, 0x11, 0x11);
    public static readonly Color Panel = Color.FromArgb(0x1c, 0x1c, 0x1c);
    public static readonly Color Header = Color.FromArgb(0x24, 0x24, 0x24);
    public static readonly Color Text = Color.FromArgb(0xdd, 0xdd, 0xdd);
    public static readonly Color Yellow = Color.FromArgb(0xf2, 0xe1, 0x4a);
    public static readonly Color Green = Color.FromArgb(0x7d, 0xff, 0x7d);
    public static readonly Color Select = Color.FromArgb(0x3a, 0x6e, 0xa5);
    public static readonly Color FlatBtn = Color.FromArgb(0x3a, 0x3a, 0x3a);
    public static readonly Color Border = Color.FromArgb(0x5a, 0x5a, 0x5a);

    static Font? _uiFont;

    /// <summary>GerViewConfig 坐标字体：微软雅黑。缺字库时退回系统字体。</summary>
    public static Font UiFont
    {
        get
        {
            if (_uiFont != null)
                return _uiFont;
            try
            {
                _uiFont = new Font("微软雅黑", 9f, FontStyle.Regular, GraphicsUnit.Point);
            }
            catch (ArgumentException)
            {
                _uiFont = SystemFonts.MessageBoxFont;
            }
            return _uiFont;
        }
    }

    public static void ApplyFont(Control c)
    {
        c.Font = UiFont;
    }

    [DllImport("uxtheme.dll", CharSet = CharSet.Unicode)]
    static extern int SetWindowTheme(IntPtr hwnd, string pszSubAppName, string pszSubIdList);

    public static void DropVisualTheme(Control c)
    {
        if (c.IsHandleCreated)
        {
            try
            {
                SetWindowTheme(c.Handle, "", "");
            }
            catch
            {
            }
        }
        c.HandleCreated += (_, _) =>
        {
            try
            {
                SetWindowTheme(c.Handle, "", "");
            }
            catch
            {
            }
        };
    }

    public static void PaintListHeader(object? sender, DrawListViewColumnHeaderEventArgs e)
    {
        if (e.Graphics == null)
            return;
        using var bg = new SolidBrush(Header);
        e.Graphics.FillRectangle(bg, e.Bounds);
        using var edge = new Pen(Border);
        e.Graphics.DrawRectangle(edge, e.Bounds.X, e.Bounds.Y, e.Bounds.Width - 1, e.Bounds.Height - 1);
        TextRenderer.DrawText(
            e.Graphics,
            e.Header?.Text ?? "",
            e.Font ?? SystemFonts.DefaultFont,
            e.Bounds,
            Yellow,
            TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis);
    }

    public static void PaintListSubItem(object? sender, DrawListViewSubItemEventArgs e)
    {
        var lv = (ListView)sender!;
        bool sel = e.Item != null && e.Item.Selected;
        using var bg = new SolidBrush(sel ? Select : lv.BackColor);
        e.Graphics.FillRectangle(bg, e.Bounds);
        TextRenderer.DrawText(
            e.Graphics,
            e.SubItem?.Text ?? "",
            lv.Font,
            e.Bounds,
            Color.White,
            TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis);
    }

    public static void PaintListItem(object? sender, DrawListViewItemEventArgs e)
    {
    }

    const int WmSetRedraw = 0x000B;
    const int LvmFirst = 0x1000;
    const int LvmEnsureVisible = LvmFirst + 19;
    const int LvmScroll = LvmFirst + 20;
    const int LvmGetTopIndex = LvmFirst + 39;
    const int LvmGetCountPerPage = LvmFirst + 40;
    const int SbVert = 1;

    [DllImport("user32.dll", CharSet = CharSet.Auto)]
    static extern IntPtr SendMessage(IntPtr hWnd, int msg, IntPtr wParam, IntPtr lParam);

    [DllImport("user32.dll")]
    static extern int GetScrollPos(IntPtr hWnd, int nBar);

    static int SendList(IntPtr hwnd, int msg, int wParam, int lParam)
    {
        return unchecked((int)(long)SendMessage(hwnd, msg, (IntPtr)wParam, (IntPtr)lParam));
    }

    public readonly struct ListScroll
    {
        public readonly int TopIndex;
        public readonly int VertPos;
        public readonly bool Valid;

        public ListScroll(int topIndex, int vertPos, bool valid)
        {
            TopIndex = topIndex;
            VertPos = vertPos;
            Valid = valid;
        }
    }

    public static void BufferNativeList(ListView lv)
    {
        try
        {
            typeof(ListView).InvokeMember(
                "DoubleBuffered",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.SetProperty,
                null,
                lv,
                new object[] { true });
        }
        catch
        {
        }
    }

    public static void SetListRedraw(ListView lv, bool on)
    {
        if (!lv.IsHandleCreated)
            return;
        SendList(lv.Handle, WmSetRedraw, on ? 1 : 0, 0);
        if (on)
        {
            lv.Invalidate();
            lv.Update();
        }
    }

    public static ListScroll CaptureListScroll(ListView lv)
    {
        if (!lv.IsHandleCreated || lv.Items.Count == 0)
            return default;
        int top = SendList(lv.Handle, LvmGetTopIndex, 0, 0);
        if (top < 0)
            top = 0;
        int vert = GetScrollPos(lv.Handle, SbVert);
        return new ListScroll(top, vert, true);
    }

    public static void RestoreListScroll(ListView lv, ListScroll scroll)
    {
        if (!scroll.Valid || !lv.IsHandleCreated || lv.Items.Count == 0)
            return;
        int last = lv.Items.Count - 1;
        int top = scroll.TopIndex;
        if (top < 0)
            top = 0;
        if (top > last)
            top = last;
        int page = SendList(lv.Handle, LvmGetCountPerPage, 0, 0);
        if (page < 1)
            page = 1;
        int bottom = top + page - 1;
        if (bottom > last)
            bottom = last;
        SendList(lv.Handle, LvmEnsureVisible, bottom, 0);
        SendList(lv.Handle, LvmEnsureVisible, top, 0);
        try
        {
            lv.TopItem = lv.Items[top];
        }
        catch
        {
        }
        int now = GetScrollPos(lv.Handle, SbVert);
        int dy = scroll.VertPos - now;
        if (dy != 0)
            SendList(lv.Handle, LvmScroll, 0, dy);
        try
        {
            lv.TopItem = lv.Items[top];
        }
        catch
        {
        }
    }
}

sealed class DarkColorTable : ProfessionalColorTable
{
    public DarkColorTable()
    {
        // System highlight is light-on-light against Bar; never mix in ControlText.
        UseSystemColors = false;
    }

    public override Color ToolStripGradientBegin => UiChrome.Bar;
    public override Color ToolStripGradientMiddle => UiChrome.Bar;
    public override Color ToolStripGradientEnd => UiChrome.Bar;
    public override Color ToolStripBorder => UiChrome.Bar;
    public override Color MenuStripGradientBegin => UiChrome.Bar;
    public override Color MenuStripGradientEnd => UiChrome.Bar;
    public override Color ToolStripDropDownBackground => UiChrome.Bar;
    public override Color ImageMarginGradientBegin => UiChrome.Bar;
    public override Color ImageMarginGradientMiddle => UiChrome.Bar;
    public override Color ImageMarginGradientEnd => UiChrome.Bar;
    public override Color ImageMarginRevealedGradientBegin => UiChrome.Bar;
    public override Color ImageMarginRevealedGradientEnd => UiChrome.Bar;
    public override Color MenuItemSelected => UiChrome.Select;
    public override Color MenuItemSelectedGradientBegin => UiChrome.Select;
    public override Color MenuItemSelectedGradientEnd => UiChrome.Select;
    public override Color MenuItemPressedGradientBegin => UiChrome.Select;
    public override Color MenuItemPressedGradientMiddle => UiChrome.Select;
    public override Color MenuItemPressedGradientEnd => UiChrome.Select;
    public override Color MenuItemBorder => UiChrome.Select;
    public override Color MenuBorder => UiChrome.Border;
    public override Color SeparatorDark => UiChrome.Border;
    public override Color SeparatorLight => UiChrome.Border;
    public override Color StatusStripGradientBegin => UiChrome.Status;
    public override Color StatusStripGradientEnd => UiChrome.Status;
    public override Color ButtonSelectedBorder => UiChrome.Border;
    public override Color ButtonSelectedHighlight => UiChrome.Select;
    public override Color OverflowButtonGradientBegin => UiChrome.Bar;
    public override Color OverflowButtonGradientEnd => UiChrome.Bar;
}

/// <summary>
/// WinForms ToolStrip/MenuStrip swallows the first click while another
/// control (pcbImagePanel) has focus: WM_MOUSEACTIVATE returns
/// MA_ACTIVATEANDEAT. Restore MA_ACTIVATE so 打开文件 / 清空图层 / 导出 fire on the
/// first press.
/// </summary>
static class ClickThrough
{
    public const int WmMouseActivate = 0x0021;
    public const int MaActivate = 1;
    public const int MaActivateAndEat = 2;

    public static void AfterWndProc(ref Message m)
    {
        if (m.Msg == WmMouseActivate && unchecked((int)(long)m.Result) == MaActivateAndEat)
            m.Result = (IntPtr)MaActivate;
    }
}

sealed class ClickThroughMenuStrip : MenuStrip
{
    protected override void WndProc(ref Message m)
    {
        base.WndProc(ref m);
        ClickThrough.AfterWndProc(ref m);
    }
}

sealed class ClickThroughToolStrip : ToolStrip
{
    protected override void WndProc(ref Message m)
    {
        base.WndProc(ref m);
        ClickThrough.AfterWndProc(ref m);
    }
}

sealed class DarkToolStripRenderer : ToolStripProfessionalRenderer
{
    public DarkToolStripRenderer()
        : base(new DarkColorTable())
    {
        RoundedEdges = false;
    }

    protected override void OnRenderToolStripBackground(ToolStripRenderEventArgs e)
    {
        Color bg = e.ToolStrip is StatusStrip ? UiChrome.Status : UiChrome.Bar;
        using var br = new SolidBrush(bg);
        e.Graphics.FillRectangle(br, e.AffectedBounds);
    }

    protected override void OnRenderToolStripBorder(ToolStripRenderEventArgs e)
    {
    }

    protected override void OnRenderImageMargin(ToolStripRenderEventArgs e)
    {
        using var br = new SolidBrush(UiChrome.Bar);
        e.Graphics.FillRectangle(br, e.AffectedBounds);
    }

    protected override void OnRenderMenuItemBackground(ToolStripItemRenderEventArgs e)
    {
        var r = new Rectangle(Point.Empty, e.Item.Size);
        Color bg = e.Item.Selected || e.Item.Pressed ? UiChrome.Select : UiChrome.Bar;
        using var br = new SolidBrush(bg);
        e.Graphics.FillRectangle(br, r);
    }

    protected override void OnRenderButtonBackground(ToolStripItemRenderEventArgs e)
    {
        Color bg = e.Item.BackColor.IsEmpty ? UiChrome.FlatBtn : e.Item.BackColor;
        if (e.Item.Pressed)
            bg = ControlPaint.Dark(bg);
        else if (e.Item.Selected)
            bg = ControlPaint.Light(bg);
        using var br = new SolidBrush(bg);
        var r = new Rectangle(Point.Empty, e.Item.Size);
        e.Graphics.FillRectangle(br, r);
        using var pen = new Pen(UiChrome.Border);
        e.Graphics.DrawRectangle(pen, 0, 0, r.Width - 1, r.Height - 1);
    }

    protected override void OnRenderItemText(ToolStripItemTextRenderEventArgs e)
    {
        // Menu items default to ControlText (black). Status labels keep their own color
        // (green scale). Everything else is forced white on Bar / Select.
        if (e.ToolStrip is StatusStrip)
            e.TextColor = e.Item.ForeColor.IsEmpty ? UiChrome.Text : e.Item.ForeColor;
        else
            e.TextColor = Color.White;
        base.OnRenderItemText(e);
    }
}
