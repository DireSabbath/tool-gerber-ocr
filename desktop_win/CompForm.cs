using System;
using System.Globalization;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

sealed class CompForm : Form
{
    public string Refdes { get; private set; } = "";
    public string PartName { get; private set; } = "";
    public string Lib { get; private set; } = "";
    public string Mat { get; private set; } = "";
    public string Station { get; private set; } = "";
    public string Fid { get; private set; } = "";
    public string Bad { get; private set; } = "";
    public string Feeder { get; private set; } = "";
    public string Nozzle { get; private set; } = "";
    public string WorkTable { get; private set; } = "";
    public double Rot { get; private set; }
    public double W { get; private set; } = 1;
    public double H { get; private set; } = 0.5;
    public bool ApplyAll { get; private set; }

    readonly TextBox _ref = new() { Width = 180 };
    readonly TextBox _part = new() { Width = 180 };
    readonly TextBox _lib = new() { Width = 180 };
    readonly TextBox _mat = new() { Width = 180 };
    readonly TextBox _st = new() { Width = 180 };
    readonly TextBox _fid = new() { Width = 180 };
    readonly TextBox _bad = new() { Width = 180 };
    readonly TextBox _feeder = new() { Width = 180 };
    readonly TextBox _nozzle = new() { Width = 180 };
    readonly TextBox _table = new() { Width = 180 };
    readonly TextBox _rot = new() { Width = 180 };
    readonly TextBox _w = new() { Width = 180 };
    readonly TextBox _h = new() { Width = 180 };
    readonly CheckBox _all = new() { Text = "\u5e94\u7528\u5230\u9009\u4e2d", AutoSize = true };

    public CompForm(BoardPart p)
    {
        Text = Gv.EditComp;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        StartPosition = FormStartPosition.CenterParent;
        MinimizeBox = false;
        MaximizeBox = false;
        Width = 360;
        Height = 520;
        _ref.Text = p.Refdes ?? "";
        _part.Text = p.Part ?? "";
        _lib.Text = p.Lib ?? "";
        _mat.Text = p.Mat ?? "";
        _st.Text = p.Station ?? "";
        _fid.Text = p.Fid ?? "";
        _bad.Text = p.Bad ?? "";
        _feeder.Text = ExtraOf(p, "feeder");
        _nozzle.Text = ExtraOf(p, "nozzle");
        _table.Text = ExtraOf(p, "work_table");
        _rot.Text = p.Rot.ToString("0.###", CultureInfo.InvariantCulture);
        _w.Text = p.W.ToString("0.###", CultureInfo.InvariantCulture);
        _h.Text = p.H.ToString("0.###", CultureInfo.InvariantCulture);
        var root = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 2, Padding = new Padding(10) };
        root.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 40));
        root.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 55));
        void row(int r, string label, TextBox box)
        {
            root.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            root.Controls.Add(new Label { Text = label, AutoSize = true, Anchor = AnchorStyles.Left }, 0, r);
            root.Controls.Add(box, 1, r);
        }
        row(0, "\u4f4d\u53f7", _ref);
        row(1, "\u89c4\u683c\u578b\u53f7", _part);
        row(2, "\u5e93\u53f7", _lib);
        row(3, "\u7269\u6599\u7f16\u7801", _mat);
        row(4, "\u7ad9\u4f4d", _st);
        row(5, "\u90e8\u57fa\u51c6", _fid);
        row(6, "\u574f\u677f\u6807\u8bb0", _bad);
        row(7, "\u4f9b\u6599\u5668", _feeder);
        row(8, "\u5438\u5634", _nozzle);
        row(9, "\u5de5\u4f5c\u53f0", _table);
        row(10, "\u89d2\u5ea6", _rot);
        row(11, "W", _w);
        row(12, "H", _h);
        root.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        root.Controls.Add(_all, 0, 13);
        root.SetColumnSpan(_all, 2);
        var ok = new Button { Text = "\u786e\u5b9a", DialogResult = DialogResult.OK, AutoSize = true };
        ok.Click += (_, _) => Pull();
        var cancel = new Button { Text = "\u53d6\u6d88", DialogResult = DialogResult.Cancel, AutoSize = true };
        var bar = new FlowLayoutPanel { Dock = DockStyle.Bottom, Height = 40 };
        bar.Controls.Add(ok);
        bar.Controls.Add(cancel);
        Controls.Add(root);
        Controls.Add(bar);
        AcceptButton = ok;
        CancelButton = cancel;
    }

    static string ExtraOf(BoardPart p, string key)
    {
        if (p.Extra.TryGetValue(key, out var v))
            return v;
        return "";
    }

    void Pull()
    {
        Refdes = _ref.Text.Trim();
        PartName = _part.Text.Trim();
        Lib = _lib.Text.Trim();
        Mat = _mat.Text.Trim();
        Station = _st.Text.Trim();
        Fid = _fid.Text.Trim();
        Bad = _bad.Text.Trim();
        Feeder = _feeder.Text.Trim();
        Nozzle = _nozzle.Text.Trim();
        WorkTable = _table.Text.Trim();
        double.TryParse(_rot.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var rot);
        double.TryParse(_w.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var w);
        double.TryParse(_h.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var h);
        Rot = rot;
        W = w;
        H = h;
        ApplyAll = _all.Checked;
    }
}
