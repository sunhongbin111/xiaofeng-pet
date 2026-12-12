// 小疯桌宠安装器（.NET Framework 4.8 / WinForms）
// 编译：C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe /target:winexe /out:小疯桌宠安装器.exe /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:System.IO.Compression.FileSystem.dll /r:System.Web.Extensions.dll Setup.cs
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using System.Web.Script.Serialization;

public class Manifest
{
    public string version { get; set; }
    public string package { get; set; }
    public string sha256 { get; set; }
    public long size { get; set; }
    public Dictionary<string, string> sources { get; set; }
    public List<Part> parts { get; set; }
    public string quark { get; set; }
}

public class Part
{
    public string name { get; set; }
    public long size { get; set; }
}

public class SetupForm : Form
{
    private const string Repo = "sunhongbin111/xiaofeng-pet";
    private const string RawBase = "https://raw.githubusercontent.com/" + Repo + "/main";
    private const string JsBase = "https://cdn.jsdelivr.net/gh/" + Repo + "@main";
    private const string GiteeBase = "https://gitee.com/shb123001/xiaofeng-pet-mirror/raw/main";

    private TextBox txtPath;
    private ComboBox cboSource;
    private Button btnBrowse;
    private Button btnLocal;
    private Button btnInstall;
    private Button btnCancel;
    private CheckBox chkShortcut;
    private CheckBox chkLaunch;
    private Label lblStatus;
    private ProgressBar progress;
    private LinkLabel lnkQuark;
    private string localPackage = "";
    private bool installing = false;
    private volatile bool cancelled = false;

    public SetupForm()
    {
        Text = "小疯桌宠 安装器";
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        MinimizeBox = false;
        ClientSize = new Size(640, 510);
        BackColor = Color.FromArgb(251, 247, 239);
        Font = new Font("Microsoft YaHei UI", 9F);

        Panel head = new Panel();
        head.BackColor = Color.FromArgb(246, 227, 190);
        head.Dock = DockStyle.Top;
        head.Height = 92;
        Controls.Add(head);
        Label title = new Label();
        title.Text = "小疯桌宠";
        title.Font = new Font("Microsoft YaHei UI", 20F, FontStyle.Bold);
        title.ForeColor = Color.FromArgb(80, 58, 32);
        title.AutoSize = true;
        title.Location = new Point(24, 14);
        head.Controls.Add(title);
        Label sub = new Label();
        sub.Text = "抖音桌宠 · 开播榜 · 粉丝团签到 · 动画互动";
        sub.Font = new Font("Microsoft YaHei UI", 9F);
        sub.ForeColor = Color.FromArgb(120, 95, 60);
        sub.AutoSize = true;
        sub.Location = new Point(27, 58);
        head.Controls.Add(sub);

        Label l1 = MakeLabel("安装目录", 24, 112);
        Controls.Add(l1);
        txtPath = new TextBox();
        txtPath.Location = new Point(112, 108);
        txtPath.Width = 400;
        txtPath.Text = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "XiaoFengPet");
        Controls.Add(txtPath);
        btnBrowse = MakeButton("浏览…", 522, 106, 92);
        btnBrowse.Click += delegate { BrowseFolder(); };
        Controls.Add(btnBrowse);

        Label l2 = MakeLabel("下载线路", 24, 152);
        Controls.Add(l2);
        cboSource = new ComboBox();
        cboSource.DropDownStyle = ComboBoxStyle.DropDownList;
        cboSource.Location = new Point(112, 148);
        cboSource.Width = 260;
        cboSource.Items.Add("国内加速（gh-proxy）");
        cboSource.Items.Add("GitHub 官方");
        cboSource.Items.Add("Gitee 国内仓库");
        cboSource.Items.Add("本地安装包");
        cboSource.SelectedIndex = 0;
        cboSource.SelectedIndexChanged += delegate { UpdateSourceUi(); };
        Controls.Add(cboSource);

        btnLocal = MakeButton("选择安装包…", 386, 146, 140);
        btnLocal.Visible = false;
        btnLocal.Click += delegate { ChooseLocal(); };
        Controls.Add(btnLocal);

        lnkQuark = new LinkLabel();
        lnkQuark.Text = "夸克网盘下载";
        lnkQuark.AutoSize = true;
        lnkQuark.Location = new Point(538, 153);
        lnkQuark.LinkColor = Color.FromArgb(155, 95, 25);
        lnkQuark.LinkClicked += delegate { OpenQuark(); };
        Controls.Add(lnkQuark);

        chkShortcut = new CheckBox();
        chkShortcut.Text = "创建桌面快捷方式";
        chkShortcut.Checked = true;
        chkShortcut.Location = new Point(112, 188);
        chkShortcut.AutoSize = true;
        Controls.Add(chkShortcut);

        chkLaunch = new CheckBox();
        chkLaunch.Text = "安装完成后启动桌宠";
        chkLaunch.Checked = true;
        chkLaunch.Location = new Point(330, 188);
        chkLaunch.AutoSize = true;
        Controls.Add(chkLaunch);

        Panel line = new Panel();
        line.BackColor = Color.FromArgb(226, 211, 184);
        line.Location = new Point(24, 222);
        line.Size = new Size(590, 1);
        Controls.Add(line);

        lblStatus = new Label();
        lblStatus.Text = "选择安装目录，点「开始安装」。";
        lblStatus.ForeColor = Color.FromArgb(100, 80, 55);
        lblStatus.Location = new Point(24, 238);
        lblStatus.Size = new Size(590, 48);
        Controls.Add(lblStatus);

        progress = new ProgressBar();
        progress.Location = new Point(24, 292);
        progress.Size = new Size(590, 16);
        progress.Minimum = 0;
        progress.Maximum = 100;
        Controls.Add(progress);

        Label tip = new Label();
        tip.Text = "安装包约 500 MB，包含 Python 运行环境和语音模型，装完即可用，不需要另装 Python。\n" +
                   "国内网络建议选「国内加速」；Gitee 仓库不可用时会自动回退。";
        tip.ForeColor = Color.FromArgb(125, 110, 90);
        tip.Location = new Point(24, 330);
        tip.Size = new Size(590, 56);
        Controls.Add(tip);

        btnInstall = MakeButton("开始安装", 386, 428, 110);
        btnInstall.BackColor = Color.FromArgb(214, 154, 64);
        btnInstall.ForeColor = Color.White;
        btnInstall.FlatStyle = FlatStyle.Flat;
        btnInstall.FlatAppearance.BorderSize = 0;
        btnInstall.Click += delegate { StartInstall(); };
        Controls.Add(btnInstall);

        btnCancel = MakeButton("取消", 506, 428, 108);
        btnCancel.Click += delegate { Close(); };
        Controls.Add(btnCancel);

        FormClosing += delegate(object s, FormClosingEventArgs e) {
            if (installing) {
                if (MessageBox.Show("正在安装，确定要退出吗？", "小疯桌宠", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes)
                    e.Cancel = true;
                else cancelled = true;
            }
        };
    }

    private Label MakeLabel(string text, int x, int y)
    {
        Label l = new Label();
        l.Text = text;
        l.AutoSize = true;
        l.Location = new Point(x, y);
        l.ForeColor = Color.FromArgb(90, 72, 48);
        return l;
    }

    private Button MakeButton(string text, int x, int y, int w)
    {
        Button b = new Button();
        b.Text = text;
        b.Location = new Point(x, y);
        b.Size = new Size(w, 30);
        b.FlatStyle = FlatStyle.System;
        return b;
    }

    private void BrowseFolder()
    {
        using (FolderBrowserDialog d = new FolderBrowserDialog()) {
            d.Description = "选择小疯桌宠的安装目录";
            d.ShowNewFolderButton = true;
            try {
                string p = txtPath.Text.Trim();
                if (p.Length > 0 && Directory.Exists(Path.GetDirectoryName(p))) d.SelectedPath = Path.GetDirectoryName(p);
            } catch { }
            if (d.ShowDialog(this) == DialogResult.OK) txtPath.Text = Path.Combine(d.SelectedPath, "小疯桌宠");
        }
    }

    private void ChooseLocal()
    {
        using (OpenFileDialog d = new OpenFileDialog()) {
            d.Title = "选择小疯桌宠完整安装包";
            d.Filter = "安装包 (*.zip)|*.zip|所有文件 (*.*)|*.*";
            if (d.ShowDialog(this) == DialogResult.OK) {
                localPackage = d.FileName;
                lblStatus.Text = "已选择本地安装包：" + Path.GetFileName(localPackage);
            }
        }
    }

    private void UpdateSourceUi()
    {
        bool local = cboSource.SelectedIndex == 3;
        btnLocal.Visible = local;
        lnkQuark.Visible = !local;
        if (local && localPackage.Length == 0) lblStatus.Text = "请先选择本地安装包（可从夸克网盘下载）。";
    }

    private string SourceKey()
    {
        switch (cboSource.SelectedIndex) {
            case 1: return "github";
            case 2: return "gitee";
            case 3: return "local";
            default: return "ghproxy";
        }
    }

    private List<string> ManifestUrls()
    {
        List<string> a = new List<string>();
        if (cboSource.SelectedIndex == 0) {
            a.Add("https://gh-proxy.com/" + RawBase + "/installer.json");
            a.Add(JsBase + "/installer.json");
        } else if (cboSource.SelectedIndex == 1) {
            a.Add(RawBase + "/installer.json");
            a.Add(JsBase + "/installer.json");
        } else if (cboSource.SelectedIndex == 2) {
            a.Add(GiteeBase + "/installer.json");
            a.Add("https://gh-proxy.com/" + RawBase + "/installer.json");
        }
        return a;
    }

    private Manifest LoadManifest()
    {
        string last = "";
        foreach (string u in ManifestUrls()) {
            try {
                SetStatus("读取安装清单…");
                using (WebClient wc = NewClient()) {
                    string json = wc.DownloadString(u);
                    JavaScriptSerializer js = new JavaScriptSerializer();
                    Manifest m = js.Deserialize<Manifest>(json);
                    if (m != null && m.version != null && m.package != null) return m;
                }
            } catch (Exception ex) { last = ex.Message; }
        }
        throw new Exception("读取安装清单失败：" + last + "\n可以改用「本地安装包」，或换一条线路。");
    }

    private WebClient NewClient()
    {
        WebClient wc = new WebClient();
        wc.Headers.Add("User-Agent", "XiaoFengPet-Setup/1.0");
        wc.Encoding = Encoding.UTF8;
        return wc;
    }

    private void StartInstall()
    {
        if (installing) return;
        string target = txtPath.Text.Trim();
        if (target.Length < 4 || target == "\\" || Path.GetPathRoot(target) == target) {
            MessageBox.Show("安装目录不能是磁盘根目录。", "小疯桌宠", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return;
        }
        bool local = cboSource.SelectedIndex == 3;
        if (local && (localPackage.Length == 0 || !File.Exists(localPackage))) {
            MessageBox.Show("请先选择本地安装包。", "小疯桌宠", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return;
        }
        if (Directory.Exists(target) && Directory.GetFileSystemEntries(target).Length > 0) {
            if (MessageBox.Show("目标目录不是空的，继续会覆盖程序文件，但保留 data 数据目录。\n\n" + target + "\n\n继续吗？",
                "小疯桌宠", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
        }
        installing = true;
        cancelled = false;
        btnInstall.Enabled = false;
        btnBrowse.Enabled = false;
        cboSource.Enabled = false;
        btnLocal.Enabled = false;
        btnCancel.Text = "安装中…";
        progress.Value = 0;
        Thread t = new Thread(delegate() { InstallThread(target, local); });
        t.IsBackground = true;
        t.Start();
    }

    private void InstallThread(string target, bool local)
    {
        string temp = Path.Combine(Path.GetTempPath(), "XiaoFengPetSetup_" + Guid.NewGuid().ToString("N"));
        try {
            Directory.CreateDirectory(temp);
            Manifest m = null;
            string zip = "";
            if (local) {
                zip = localPackage;
                SetStatus("使用本地安装包…");
            } else {
                m = LoadManifest();
                string url = "";
                if (m.sources == null || !m.sources.TryGetValue(SourceKey(), out url) || string.IsNullOrEmpty(url)) {
                    if (m.sources != null) m.sources.TryGetValue("ghproxy", out url);
                }
                if (string.IsNullOrEmpty(url)) throw new Exception("安装清单里没有可用的下载地址。");
                zip = Path.Combine(temp, "package.zip");
                if (m.parts != null && m.parts.Count > 0) {
                    string dir = url.Substring(0, url.LastIndexOf('/') + 1);
                    long total = 0;
                    foreach (Part p in m.parts) total += p.size;
                    long done = 0;
                    using (FileStream fs = new FileStream(zip, FileMode.Create, FileAccess.Write)) {
                        foreach (Part p in m.parts) {
                            if (cancelled) throw new Exception("已取消。");
                            string partPath = Path.Combine(temp, p.name);
                            SetStatus("下载安装包分卷 " + p.name + "…");
                            Download(dir + p.name, partPath);
                            using (FileStream pf = File.OpenRead(partPath)) pf.CopyTo(fs);
                            done += new FileInfo(partPath).Length;
                            try { File.Delete(partPath); } catch { }
                            if (total > 0) SetProgress((int)(done * 100 / total));
                        }
                    }
                } else {
                    SetStatus("下载安装包（约 " + (m.size > 0 ? (m.size / 1024 / 1024).ToString() + " MB" : "500 MB") + "）…");
                    Download(url, zip);
                }
                if (cancelled) throw new Exception("已取消。");
                if (!string.IsNullOrEmpty(m.sha256)) {
                    SetStatus("校验安装包…");
                    string sha = Sha256(zip);
                    if (!sha.Equals(m.sha256, StringComparison.OrdinalIgnoreCase))
                        throw new Exception("安装包校验失败，文件可能下载不完整。\n请重试或改用本地安装包。");
                }
            }
            SetStatus("解压安装包…");
            string unpack = Path.Combine(temp, "unpack");
            Directory.CreateDirectory(unpack);
            ZipFile.ExtractToDirectory(zip, unpack);
            string src = FindRoot(unpack);
            if (src == null) throw new Exception("安装包里没有 main.py，不是有效的小疯桌宠安装包。");

            SetStatus("复制程序文件…");
            StopRunning(target);
            Directory.CreateDirectory(target);
            string userData = Path.Combine(target, "data");
            string dataBackup = Path.Combine(temp, "data_backup");
            if (Directory.Exists(userData)) CopyDir(userData, dataBackup);
            CopyDirExceptData(src, target);
            if (Directory.Exists(dataBackup)) {
                CopyDir(dataBackup, userData);
            }
            // 首次安装或旧目录缺默认配置时，把安装包 data 里缺的文件补上
            string srcData = Path.Combine(src, "data");
            if (Directory.Exists(srcData)) CopyMissing(srcData, userData);
            // 主播数据库：新电脑第一次安装时写入随包快照，已有数据绝不覆盖
            SeedAnchorData(userData);

            SetStatus("写入安装信息…");
            string info = "{\r\n  \"version\": \"" + (m != null ? m.version : "local") + "\",\r\n  \"source\": \"" + SourceKey() + "\",\r\n  \"installed_at\": \"" + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "\"\r\n}";
            File.WriteAllText(Path.Combine(target, "install.json"), info, new UTF8Encoding(false));
            WriteUninstall(target);

            if (chkShortcut.Checked) CreateShortcut(target);
            SetStatus("安装完成。");
            SetProgress(100);
            installing = false;
            BeginInvoke((Action)delegate {
                btnCancel.Text = "关闭";
                btnCancel.Enabled = true;
                MessageBox.Show("小疯桌宠安装完成。\n\n" + target, "小疯桌宠", MessageBoxButtons.OK, MessageBoxIcon.Information);
                if (chkLaunch.Checked) {
                    try {
                        string exe = Path.Combine(target, "小疯桌宠.exe");
                        if (File.Exists(exe)) Process.Start(new ProcessStartInfo(exe) { WorkingDirectory = target });
                        else Process.Start(new ProcessStartInfo(Path.Combine(target, "runtime", "pythonw.exe"), "\"" + Path.Combine(target, "main.py") + "\"") { WorkingDirectory = target });
                    } catch { }
                }
                Close();
            });
        } catch (Exception ex) {
            installing = false;
            try { BeginInvoke((Action)delegate {
                btnInstall.Enabled = true;
                btnBrowse.Enabled = true;
                cboSource.Enabled = true;
                btnLocal.Enabled = true;
                btnCancel.Text = "取消";
                SetStatus("安装失败：" + ex.Message);
                MessageBox.Show(ex.Message, "安装失败", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }); } catch { }
        } finally {
            try { if (Directory.Exists(temp)) Directory.Delete(temp, true); } catch { }
        }
    }

    private static void SeedAnchorData(string dataDir)
    {
        try {
            Directory.CreateDirectory(dataDir);
            string path = Path.Combine(dataDir, "lionheart.json");
            if (File.Exists(path)) {
                string txt = File.ReadAllText(path, Encoding.UTF8);
                int i = txt.IndexOf("\"members\"");
                if (i >= 0) {
                    int b = txt.IndexOf('[', i);
                    int e = b >= 0 ? txt.IndexOf(']', b) : -1;
                    if (b >= 0 && e > b && txt.Substring(b + 1, e - b - 1).Trim().Length > 0)
                        return;     // 已有主播数据，升级时保留
                }
            }
            using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream("lionheart_seed.json")) {
                if (s == null) return;
                using (FileStream fs = new FileStream(path, FileMode.Create, FileAccess.Write))
                    s.CopyTo(fs);
            }
        } catch {
            // 主播快照失败不能影响主程序安装
        }
    }

    private void Download(string url, string path)
    {
        using (WebClient wc = NewClient()) {
            wc.DownloadProgressChanged += delegate(object s, DownloadProgressChangedEventArgs e) {
                SetProgress(e.ProgressPercentage);
                if (e.TotalBytesToReceive > 0)
                    SetStatus("下载安装包… " + (e.BytesReceived / 1024 / 1024) + " / " + (e.TotalBytesToReceive / 1024 / 1024) + " MB");
            };
            Exception err = null;
            ManualResetEvent done = new ManualResetEvent(false);
            wc.DownloadFileCompleted += delegate(object s, AsyncCompletedEventArgs e) {
                if (e.Error != null) err = e.Error;
                done.Set();
            };
            wc.DownloadFileAsync(new Uri(url), path);
            while (!done.WaitOne(200)) {
                if (cancelled) { wc.CancelAsync(); throw new Exception("已取消。"); }
            }
            if (err != null) throw new Exception("下载失败：" + err.Message + "\n可以换一条线路，或改用夸克网盘下载后选本地安装包。");
        }
    }

    private string FindRoot(string dir)
    {
        if (File.Exists(Path.Combine(dir, "main.py"))) return dir;
        string[] subs = Directory.GetDirectories(dir);
        if (subs.Length == 1) {
            string s = FindRoot(subs[0]);
            if (s != null) return s;
        }
        foreach (string d in subs) {
            if (File.Exists(Path.Combine(d, "main.py"))) return d;
        }
        return null;
    }

    private void StopRunning(string target)
    {
        foreach (string name in new string[] { "xiaofengpet", "小疯桌宠" }) {
            foreach (Process p in Process.GetProcessesByName(name)) {
                try {
                    p.Kill();
                    p.WaitForExit(3000);
                } catch { }
            }
        }
        Thread.Sleep(500);
    }

    private void CopyDirExceptData(string src, string dst)
    {
        Directory.CreateDirectory(dst);
        foreach (string d in Directory.GetDirectories(src)) {
            string name = Path.GetFileName(d);
            if (name.Equals("data", StringComparison.OrdinalIgnoreCase)) continue;
            CopyDir(d, Path.Combine(dst, name));
        }
        foreach (string f in Directory.GetFiles(src)) {
            File.Copy(f, Path.Combine(dst, Path.GetFileName(f)), true);
        }
    }

    private void CopyMissing(string src, string dst)
    {
        Directory.CreateDirectory(dst);
        foreach (string d in Directory.GetDirectories(src)) CopyMissing(d, Path.Combine(dst, Path.GetFileName(d)));
        foreach (string f in Directory.GetFiles(src)) {
            string to = Path.Combine(dst, Path.GetFileName(f));
            if (!File.Exists(to)) File.Copy(f, to, false);
        }
    }

    private void CopyDir(string src, string dst)
    {
        Directory.CreateDirectory(dst);
        foreach (string d in Directory.GetDirectories(src)) CopyDir(d, Path.Combine(dst, Path.GetFileName(d)));
        foreach (string f in Directory.GetFiles(src)) File.Copy(f, Path.Combine(dst, Path.GetFileName(f)), true);
    }

    private void CreateShortcut(string target)
    {
        try {
            string exe = Path.Combine(target, "小疯桌宠.exe");
            if (!File.Exists(exe)) return;
            string link = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "小疯桌宠.lnk");
            object shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            object sc = shell.GetType().InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { link });
            Type t = sc.GetType();
            t.InvokeMember("TargetPath", BindingFlags.SetProperty, null, sc, new object[] { exe });
            t.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, sc, new object[] { target });
            t.InvokeMember("IconLocation", BindingFlags.SetProperty, null, sc, new object[] { exe + ",0" });
            t.InvokeMember("Description", BindingFlags.SetProperty, null, sc, new object[] { "小疯桌宠" });
            t.InvokeMember("Save", BindingFlags.InvokeMethod, null, sc, null);
        } catch { }
    }

    private void WriteUninstall(string target)
    {
        string bat = "@echo off\r\nchcp 65001 >nul\r\n" +
            "echo 正在卸载小疯桌宠…\r\n" +
            "taskkill /f /im xiaofengpet.exe >nul 2>nul\r\n" +
            "taskkill /f /im 小疯桌宠.exe >nul 2>nul\r\n" +
            "timeout /t 1 >nul\r\n" +
            "del \"%USERPROFILE%\\Desktop\\小疯桌宠.lnk\" >nul 2>nul\r\n" +
            "cd /d \"%~dp0..\"\r\n" +
            "rmdir /s /q \"" + target + "\"\r\n" +
            "echo 已卸载。\r\npause\r\n";
        File.WriteAllText(Path.Combine(target, "卸载小疯桌宠.bat"), bat, Encoding.Default);
    }

    private void OpenQuark()
    {
        string url = "";
        try {
            Manifest m = LoadManifest();
            url = m.quark;
        } catch { }
        if (string.IsNullOrEmpty(url)) url = "https://pan.quark.cn/";
        try { Process.Start(url); } catch { }
        MessageBox.Show("已打开夸克网盘。\n下载完整安装包后，回到安装器选「本地安装包」即可。", "小疯桌宠", MessageBoxButtons.OK, MessageBoxIcon.Information);
    }

    private static string Sha256(string path)
    {
        using (SHA256 sha = SHA256.Create())
        using (FileStream fs = File.OpenRead(path)) {
            byte[] h = sha.ComputeHash(fs);
            StringBuilder sb = new StringBuilder();
            foreach (byte b in h) sb.Append(b.ToString("x2"));
            return sb.ToString();
        }
    }

    private void SetStatus(string text)
    {
        if (InvokeRequired) { BeginInvoke((Action)delegate { SetStatus(text); }); return; }
        lblStatus.Text = text;
    }

    private void SetProgress(int v)
    {
        if (InvokeRequired) { BeginInvoke((Action)delegate { SetProgress(v); }); return; }
        if (v < 0) v = 0;
        if (v > 100) v = 100;
        progress.Value = v;
    }
}

public static class Program
{
    [STAThread]
    public static void Main()
    {
        ServicePointManager.SecurityProtocol = (SecurityProtocolType)3072; // TLS 1.2
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new SetupForm());
    }
}
