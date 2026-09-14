using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

static class Program
{
    [DllImport("user32.dll")]
    static extern bool SetProcessDPIAware();

    [STAThread]
    static void Main(string[] args)
    {
        // System DPI: 1px GDI hair matches mouse client pixels (PerMonitorV2 + net472 mismatches).
        try
        {
            SetProcessDPIAware();
        }
        catch (Exception)
        {
        }
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
        Application.ThreadException += (_, e) => ShowCrash(e.Exception);
        try
        {
            Application.Run(new MainForm(Args.Parse(args)));
        }
        catch (Exception ex)
        {
            ShowCrash(ex);
        }
    }

    static void ShowCrash(Exception ex)
    {
        try
        {
            string text = ex.ToString();
            try
            {
                File.WriteAllText(
                    Path.Combine(Path.GetTempPath(), "gerber-ocr-crash.log"),
                    text);
            }
            catch
            {
            }
            MessageBox.Show(text, "Gerber 位号识别", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
        catch
        {
        }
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
            if (n == "--samples" && v != null) { a.Samples = CleanPath(v); i++; }
            else if (n == "--python" && v != null) { a.Python = CleanPath(v); i++; }
            else if (n == "--image" && v != null) { a.Image = CleanPath(v); i++; }
            else if (n == "--root" && v != null) { a.Root = CleanPath(v); i++; }
            else if (!n.StartsWith("-") && a.Samples == null) a.Samples = CleanPath(n);
        }
        return a;
    }

    /// <summary>
    /// Windows cmd: --samples "%~dp0" becomes C:\foo" because the trailing
    /// backslash escapes the closing quote. Quote is an illegal path char
    /// on .NET Framework and Path.Combine throws ArgumentException.
    /// </summary>
    public static string? CleanPath(string? v)
    {
        if (string.IsNullOrWhiteSpace(v))
            return v;
        return v!.Trim().Trim('"');
    }
}
