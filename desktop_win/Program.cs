using System;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

static class Program
{
    [STAThread]
    static void Main(string[] args)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new MainForm(Args.Parse(args)));
    }
}

sealed class Args
{
    public string? Samples;
    public string? Python;
    public string? Image;
    public string? Root;

    public static Args Parse(string[] args)
    {
        var a = new Args();
        for (int i = 0; i < args.Length; i++)
        {
            string n = args[i];
            string? v = i + 1 < args.Length ? args[i + 1] : null;
            if (n == "--samples" && v != null) { a.Samples = v; i++; }
            else if (n == "--python" && v != null) { a.Python = v; i++; }
            else if (n == "--image" && v != null) { a.Image = v; i++; }
            else if (n == "--root" && v != null) { a.Root = v; i++; }
            else if (!n.StartsWith("-") && a.Samples == null) a.Samples = n;
        }
        return a;
    }
}
