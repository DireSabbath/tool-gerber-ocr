using System.IO;
using System.Windows.Forms;

namespace GerberOcr.Desktop;

static class ExplorerDlg
{
    public static OpenFileDialog Open(string title, string filter, bool multi = false, string? startDir = null)
    {
        var dlg = new OpenFileDialog
        {
            Title = title ?? "",
            Filter = filter,
            Multiselect = multi,
            CheckFileExists = true,
            RestoreDirectory = true,
            AutoUpgradeEnabled = true,
        };
        if (!string.IsNullOrEmpty(startDir) && Directory.Exists(startDir))
            dlg.InitialDirectory = startDir;
        return dlg;
    }
}
