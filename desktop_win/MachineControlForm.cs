using System;
using System.Collections.Generic;
using System.Drawing;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

sealed class MachineControlForm : Form
{
    public Dictionary<string, string> Values { get; } = new(StringComparer.OrdinalIgnoreCase);

    static readonly (string Key, string Label, string[] Choices, string Default)[] Fields =
    {
        ("vacuum_confirm", "\u8d1f\u538b\u786e\u8ba4", new[] { "\u6267\u884c", "\u4e0d\u6267\u884c" }, "\u6267\u884c"),
        ("retry_mode", "\u91cd\u8bd5\u65b9\u5f0f", new[] { "\u62fc\u677f", "\u5143\u4ef6", "\u4e0d\u4f7f\u7528" }, "\u62fc\u677f"),
        ("pre_pick", "\u63d0\u524d\u53d6\u6599", new[] { "\u6267\u884c", "\u4e0d\u6267\u884c" }, "\u4e0d\u6267\u884c"),
        ("conveyor_y_speed", "\u4f20\u9001\u88c5\u7f6eY\u8f74\u901f\u5ea6", new[] { "\u9ad8\u901f", "\u6807\u51c6", "\u4f4e\u901f" }, "\u9ad8\u901f"),
        ("conveyor_motor_pct", "\u4f20\u9001\u7535\u673a\u7684\u901f\u5ea6\uff08%\uff09", new[] { "\u6807\u51c6", "\u9ad8\u901f", "\u4f4e\u901f" }, "\u6807\u51c6"),
        ("run_mode", "\u8fd0\u884c\u6a21\u5f0f", new[] { "\u8d34\u88c5/\u6b63\u5f0f\u70b9\u80f6", "\u8d34\u88c5", "\u70b9\u80f6" }, "\u8d34\u88c5/\u6b63\u5f0f\u70b9\u80f6"),
        ("skip_retry", "\u8df3\u8fc7\u91cd\u8bd5", new[] { "\u4e0d\u4f7f\u7528", "\u4f7f\u7528" }, "\u4e0d\u4f7f\u7528"),
    };

    readonly Dictionary<string, ComboBox> _boxes = new();

    public MachineControlForm(Dictionary<string, string>? seed = null)
    {
        Text = Gv.MachineCtrl;
        Width = 420;
        Height = 360;
        StartPosition = FormStartPosition.CenterParent;
        var root = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 2, Padding = new Padding(8) };
        root.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 45));
        root.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 55));
        int r = 0;
        foreach (var f in Fields)
        {
            root.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            var box = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Dock = DockStyle.Fill };
            box.Items.AddRange(f.Choices);
            string cur = "";
            if (seed != null) seed.TryGetValue(f.Key, out cur);
            if (string.IsNullOrEmpty(cur) || Array.IndexOf(f.Choices, cur) < 0) cur = f.Default;
            box.SelectedItem = cur;
            _boxes[f.Key] = box;
            root.Controls.Add(new Label { Text = f.Label, AutoSize = true, Anchor = AnchorStyles.Left }, 0, r);
            root.Controls.Add(box, 1, r);
            r++;
        }
        var ok = new Button { Text = "\u786e\u5b9a", DialogResult = DialogResult.OK, AutoSize = true };
        ok.Click += (_, _) =>
        {
            foreach (var f in Fields)
                Values[f.Key] = _boxes[f.Key].SelectedItem?.ToString() ?? f.Default;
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
