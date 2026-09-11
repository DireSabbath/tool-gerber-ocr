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
    public event EventHandler? LiveChanged;

    readonly TextBox _dx = new() { Text = "10", Width = 80 };
    readonly TextBox _dy = new() { Text = "0", Width = 80 };
    readonly TextBox _nx = new() { Text = "2", Width = 80 };
    readonly TextBox _ny = new() { Text = "1", Width = 80 };

    public ArrayForm(string title) : this(title, 10, 0, 2, 1)
    {
    }

    public ArrayForm(string title, double dx, double dy, int nx, int ny)
    {
        Text = title;
        _dx.Text = dx.ToString("0.###", CultureInfo.InvariantCulture);
        _dy.Text = dy.ToString("0.###", CultureInfo.InvariantCulture);
        _nx.Text = Math.Max(1, nx).ToString(CultureInfo.InvariantCulture);
        _ny.Text = Math.Max(1, ny).ToString(CultureInfo.InvariantCulture);
        FormBorderStyle = FormBorderStyle.FixedDialog;
        StartPosition = FormStartPosition.CenterParent;
        MinimizeBox = false;
        MaximizeBox = false;
        Width = 320;
        Height = 220;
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
        var ok = new Button { Text = "\u786e\u5b9a", DialogResult = DialogResult.OK, AutoSize = true };
        ok.Click += (_, _) =>
        {
            double.TryParse(_dx.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var dxv);
            double.TryParse(_dy.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var dyv);
            int.TryParse(_nx.Text, NumberStyles.Integer, CultureInfo.InvariantCulture, out var nxv);
            int.TryParse(_ny.Text, NumberStyles.Integer, CultureInfo.InvariantCulture, out var nyv);
            Dx = dxv;
            Dy = dyv;
            Nx = nxv < 1 ? 1 : nxv;
            Ny = nyv < 1 ? 1 : nyv;
        };
        var cancel = new Button { Text = "\u53d6\u6d88", DialogResult = DialogResult.Cancel, AutoSize = true };
        var bar = new FlowLayoutPanel { Dock = DockStyle.Bottom, Height = 40 };
        bar.Controls.Add(ok);
        bar.Controls.Add(cancel);
        Controls.Add(root);
        Controls.Add(bar);
        AcceptButton = ok;
        CancelButton = cancel;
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
