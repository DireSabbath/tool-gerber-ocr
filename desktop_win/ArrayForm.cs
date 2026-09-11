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

    public ArrayForm(string title)
    {
        Text = title;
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
        row(0, "X mm", _dx);
        row(1, "Y mm", _dy);
        row(2, "Nx", _nx);
        row(3, "Ny", _ny);
        _dx.TextChanged += (_, _) => NotifyLive();
        _dy.TextChanged += (_, _) => NotifyLive();
        _nx.TextChanged += (_, _) => NotifyLive();
        _ny.TextChanged += (_, _) => NotifyLive();
        var ok = new Button { Text = "OK", DialogResult = DialogResult.OK, AutoSize = true };
        ok.Click += (_, _) =>
        {
            double.TryParse(_dx.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var dx);
            double.TryParse(_dy.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var dy);
            int.TryParse(_nx.Text, NumberStyles.Integer, CultureInfo.InvariantCulture, out var nx);
            int.TryParse(_ny.Text, NumberStyles.Integer, CultureInfo.InvariantCulture, out var ny);
            Dx = dx;
            Dy = dy;
            Nx = nx < 1 ? 1 : nx;
            Ny = ny < 1 ? 1 : ny;
        };
        var cancel = new Button { Text = "Cancel", DialogResult = DialogResult.Cancel, AutoSize = true };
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
