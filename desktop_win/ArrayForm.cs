using System;
using System.Globalization;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

sealed class ArrayForm : Form
{
    public double Dx { get; private set; } = 10;
    public double Dy { get; private set; }
    public int Nx { get; private set; } = 2;
    public int Ny { get; private set; } = 1;
    public bool BlockCopy;
    public event EventHandler? LiveChanged;
    public event EventHandler? ApplyClicked;

    readonly TextBox _dx = new() { Text = "10", Width = 80 };
    readonly TextBox _dy = new() { Text = "0", Width = 80 };
    readonly TextBox _nx = new() { Text = "2", Width = 80 };
    readonly TextBox _ny = new() { Text = "1", Width = 80 };
    readonly bool _stayOpen;

    public ArrayForm(string title) : this(title, 10, 0, 2, 1)
    {
    }

    public ArrayForm(string title, double dx, double dy, int nx, int ny) : this(title, dx, dy, nx, ny, false)
    {
    }

    public ArrayForm(string title, double dx, double dy, int nx, int ny, bool stayOpen)
    {
        _stayOpen = stayOpen;
        Text = title;
        SetSpec(dx, dy, nx, ny);
        FormBorderStyle = stayOpen ? FormBorderStyle.SizableToolWindow : FormBorderStyle.FixedDialog;
        StartPosition = FormStartPosition.CenterParent;
        ShowInTaskbar = false;
        MinimizeBox = false;
        MaximizeBox = false;
        Width = 320;
        Height = 240;
        var root = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 2, Padding = new Padding(10) };
        root.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 45));
        root.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 55));
        void row(int r, string label, TextBox box)
        {
            root.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            root.Controls.Add(new Label { Text = label, AutoSize = true, Anchor = AnchorStyles.Left }, 0, r);
            root.Controls.Add(box, 1, r);
        }
        row(0, "\u95f4\u8dddX", _dx);
        row(1, "\u95f4\u8dddY", _dy);
        row(2, "\u5217\u6570", _nx);
        row(3, "\u884c\u6570", _ny);
        _dx.TextChanged += (_, _) => NotifyLive();
        _dy.TextChanged += (_, _) => NotifyLive();
        _nx.TextChanged += (_, _) => NotifyLive();
        _ny.TextChanged += (_, _) => NotifyLive();
        var ok = new Button { Text = stayOpen ? "\u5e94\u7528" : "\u786e\u5b9a", AutoSize = true };
        if (!stayOpen)
            ok.DialogResult = DialogResult.OK;
        ok.Click += (_, _) =>
        {
            Pull();
            ApplyClicked?.Invoke(this, EventArgs.Empty);
        };
        var cancel = new Button { Text = stayOpen ? "\u5173\u95ed" : "\u53d6\u6d88", AutoSize = true };
        if (!stayOpen)
            cancel.DialogResult = DialogResult.Cancel;
        else
            cancel.Click += (_, _) => Close();
        var bar = new FlowLayoutPanel { Dock = DockStyle.Bottom, Height = 40 };
        bar.Controls.Add(ok);
        bar.Controls.Add(cancel);
        Controls.Add(root);
        Controls.Add(bar);
        AcceptButton = ok;
        if (!stayOpen)
            CancelButton = cancel;
    }

    public void SetSpec(double dx, double dy, int nx, int ny)
    {
        _dx.Text = dx.ToString("0.###", CultureInfo.InvariantCulture);
        _dy.Text = dy.ToString("0.###", CultureInfo.InvariantCulture);
        _nx.Text = Math.Max(1, nx).ToString(CultureInfo.InvariantCulture);
        _ny.Text = Math.Max(1, ny).ToString(CultureInfo.InvariantCulture);
        Pull();
    }

    public void Pull()
    {
        double.TryParse(_dx.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var dx);
        double.TryParse(_dy.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var dy);
        int.TryParse(_nx.Text, NumberStyles.Integer, CultureInfo.InvariantCulture, out var nx);
        int.TryParse(_ny.Text, NumberStyles.Integer, CultureInfo.InvariantCulture, out var ny);
        Dx = dx;
        Dy = dy;
        Nx = nx < 1 ? 1 : nx;
        Ny = ny < 1 ? 1 : ny;
    }

    void NotifyLive()
    {
        Pull();
        LiveChanged?.Invoke(this, EventArgs.Empty);
    }
}
