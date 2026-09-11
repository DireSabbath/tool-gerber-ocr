using System;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

sealed class MesWipForm : Form
{
    public string Machine { get; private set; } = "S1NPM";
    public string Side { get; private set; } = "T";
    public string Program { get; private set; } = "";

    public MesWipForm(string side)
    {
        Text = Gv.MesWip;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        StartPosition = FormStartPosition.CenterParent;
        MinimizeBox = false;
        MaximizeBox = false;
        Width = 360;
        Height = 200;
        var root = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 2, Padding = new Padding(10) };
        root.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 40));
        root.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 60));
        var machine = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Dock = DockStyle.Fill };
        machine.Items.AddRange(new object[] { "S1NPM", "S2NPM" });
        machine.SelectedIndex = 0;
        var sideBox = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Dock = DockStyle.Fill };
        sideBox.Items.AddRange(new object[] { "T", "B", "TB" });
        string want = string.Equals(side, "B", StringComparison.OrdinalIgnoreCase) ? "B" : "T";
        sideBox.SelectedItem = want;
        var prog = new TextBox { Dock = DockStyle.Fill };
        root.Controls.Add(new Label { Text = "\u673a\u53f0", AutoSize = true, Anchor = AnchorStyles.Left }, 0, 0);
        root.Controls.Add(machine, 1, 0);
        root.Controls.Add(new Label { Text = Gv.PickSide, AutoSize = true, Anchor = AnchorStyles.Left }, 0, 1);
        root.Controls.Add(sideBox, 1, 1);
        root.Controls.Add(new Label { Text = Gv.PatternName, AutoSize = true, Anchor = AnchorStyles.Left }, 0, 2);
        root.Controls.Add(prog, 1, 2);
        var ok = new Button { Text = "\u786e\u5b9a", DialogResult = DialogResult.OK, AutoSize = true };
        ok.Click += (_, _) =>
        {
            Machine = machine.SelectedItem?.ToString() ?? "S1NPM";
            Side = sideBox.SelectedItem?.ToString() ?? "T";
            Program = prog.Text.Trim();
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
}
