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
}

sealed class DarkColorTable : ProfessionalColorTable
{
    public override Color ToolStripGradientBegin => UiChrome.Bar;
    public override Color ToolStripGradientMiddle => UiChrome.Bar;
    public override Color ToolStripGradientEnd => UiChrome.Bar;
    public override Color ToolStripBorder => UiChrome.Bar;
    public override Color StatusStripGradientBegin => UiChrome.Status;
    public override Color StatusStripGradientEnd => UiChrome.Status;
    public override Color ButtonSelectedBorder => UiChrome.Border;
    public override Color ButtonSelectedHighlight => ControlPaint.Light(UiChrome.Select);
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
        e.TextColor = e.Item.ForeColor.IsEmpty ? Color.White : e.Item.ForeColor;
        base.OnRenderItemText(e);
    }
}
