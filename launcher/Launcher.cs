using System;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Windows.Forms;

class XiaoFengLauncher
{
    [STAThread]
    static void Main(string[] args)
    {
        string dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        string py = Path.Combine(dir, @"runtime\xiaofengpet.exe");
        if (!File.Exists(py)) py = Path.Combine(dir, @"runtime\pythonw.exe");
        string main = Path.Combine(dir, "main.py");

        if (!File.Exists(py) || !File.Exists(main))
        {
            MessageBox.Show(
                "没有找到 runtime 或 main.py。\n\n请把整个文件夹解压出来再运行，别只拿这一个 exe。",
                "小疯桌宠", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return;
        }

        // 已经有一只小疯在跑，就别再起第二只
        if (Process.GetProcessesByName("xiaofengpet").Length > 0)
        {
            var r = MessageBox.Show("小疯好像已经在桌面上了，还要再开一只吗？",
                                    "小疯桌宠", MessageBoxButtons.YesNo, MessageBoxIcon.Question);
            if (r != DialogResult.Yes) return;
        }

        try
        {
            var psi = new ProcessStartInfo(py, "\"" + main + "\"");
            psi.WorkingDirectory = dir;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            Process.Start(psi);
        }
        catch (Exception e)
        {
            MessageBox.Show("启动失败：" + e.Message, "小疯桌宠",
                            MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
