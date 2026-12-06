using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Reflection;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace CvStudioInstaller
{
    internal static class Program
    {
        private const string RepoZipUrl = "https://github.com/JoseArH/CV-Studio-vChile/archive/refs/heads/main.zip";

        private static readonly HashSet<string> ProtectedTop = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        {
            "data", ".env", ".venv", "venv", "vendor", ".git", "dist_release", "claves_privadas", "__pycache__", ".pytest_cache"
        };

        [STAThread]
        private static int Main(string[] args)
        {
            string sourceDir = "";
            string installDir = "";
            bool silentTest = false;

            for (int i = 0; i < args.Length; i++)
            {
                string a = args[i];
                if (a.Equals("--source-dir", StringComparison.OrdinalIgnoreCase) && i + 1 < args.Length)
                    sourceDir = args[++i];
                else if (a.Equals("--install-dir", StringComparison.OrdinalIgnoreCase) && i + 1 < args.Length)
                    installDir = args[++i];
                else if (a.Equals("--silent-test", StringComparison.OrdinalIgnoreCase))
                    silentTest = true;
            }

            if (string.IsNullOrWhiteSpace(installDir))
            {
                string localApp = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                installDir = Path.Combine(localApp, "CVStudio", "app");
            }

            if (silentTest)
            {
                string logPath = Path.Combine(installDir, "silent_test.log");
                Directory.CreateDirectory(installDir);
                try
                {
                    RunInstallation(sourceDir, installDir, false, false, (pct, msg) =>
                    {
                        File.AppendAllText(logPath, "[" + pct + "%] " + msg + Environment.NewLine);
                    });
                    return 0;
                }
                catch (Exception ex)
                {
                    File.AppendAllText(logPath, "ERROR: " + ex + Environment.NewLine);
                    return 1;
                }
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new InstallerForm(sourceDir, installDir));
            return 0;
        }

        internal static void RunInstallation(
            string sourceDir,
            string installDir,
            bool makeDesktop,
            bool makeStartMenu,
            Action<int, string> report)
        {
            report(6, "Preparando la instalación de CV Studio...");

            string tempRoot = null;
            string payloadDir = null;

            try
            {
                if (!string.IsNullOrWhiteSpace(sourceDir) &&
                    File.Exists(Path.Combine(sourceDir, "app.py")) &&
                    File.Exists(Path.Combine(sourceDir, "version.json")))
                {
                    payloadDir = Path.GetFullPath(sourceDir);
                }
                else
                {
                    report(14, "Descargando la última versión desde GitHub...");
                    tempRoot = Path.Combine(Path.GetTempPath(), "cvstudio_setup_" + Guid.NewGuid().ToString("N"));
                    Directory.CreateDirectory(tempRoot);
                    string zipPath = Path.Combine(tempRoot, "cvstudio.zip");

                    ServicePointManager.SecurityProtocol = (SecurityProtocolType)3072 | SecurityProtocolType.Tls12;
                    using (var client = new WebClient())
                    {
                        client.Headers.Add("User-Agent", "CV-Studio-Installer/2.3");
                        client.DownloadFile(RepoZipUrl, zipPath);
                    }

                    report(30, "Descomprimiendo archivos de la aplicación...");
                    string extractDir = Path.Combine(tempRoot, "extracted");
                    ZipFile.ExtractToDirectory(zipPath, extractDir);

                    string appPy = Directory.GetFiles(extractDir, "app.py", SearchOption.AllDirectories).FirstOrDefault();
                    if (string.IsNullOrEmpty(appPy))
                        throw new Exception("No se encontró una estructura válida de CV Studio en el paquete descargado.");
                    payloadDir = Path.GetDirectoryName(appPy);
                }

                report(42, "Instalando archivos (tus datos previos y claves se conservan)...");
                CopyAppTree(payloadDir, installDir);

                // Si el usuario coloco un .env junto al ejecutable, respaldarlo en %LOCALAPPDATA%\CVStudio\.env
                string exeDir = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location) ?? "";
                string sideEnv = Path.Combine(exeDir, ".env");
                string userEnv = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "CVStudio", ".env");
                if (File.Exists(sideEnv) && !File.Exists(userEnv))
                {
                    Directory.CreateDirectory(Path.GetDirectoryName(userEnv));
                    File.Copy(sideEnv, userEnv, false);
                }
            }
            finally
            {
                if (!string.IsNullOrEmpty(tempRoot) && Directory.Exists(tempRoot))
                {
                    try { Directory.Delete(tempRoot, true); } catch { }
                }
            }

            report(54, "Verificando Python 3.10+ en este equipo...");
            PythonInfo py = FindPython310(installDir);
            if (py == null)
            {
                if (CommandExists("winget"))
                {
                    report(60, "Instalando Python 3.12 automáticamente (puede tardar 1-2 min)...");
                    RunHidden("winget", "install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements --silent", installDir);
                    py = FindPython310(installDir);
                }
            }
            if (py == null)
                throw new Exception("NO_PYTHON");

            string venvDir = Path.Combine(installDir, ".venv");
            string venvPy = Path.Combine(venvDir, "Scripts", "python.exe");
            if (!py.IsVenv)
            {
                report(70, "Creando entorno privado de la aplicación (.venv)...");
                string vArgs = (string.IsNullOrEmpty(py.PrefixArgs) ? "" : py.PrefixArgs + " ") + "-m venv \"" + venvDir + "\"";
                int vc = RunHidden(py.Exe, vArgs, installDir);
                if (vc == 0 && File.Exists(venvPy))
                    py = new PythonInfo { Exe = venvPy, PrefixArgs = "", IsVenv = true };
            }

            report(80, "Instalando librerías necesarias (Flask, PDF, imágenes)...");
            string bootstrapScript = Path.Combine(installDir, "services", "bootstrap_env.py");
            string bArgs = (string.IsNullOrEmpty(py.PrefixArgs) ? "" : py.PrefixArgs + " ") + "\"" + bootstrapScript + "\" --ensure";
            int bc = RunHidden(py.Exe, bArgs, installDir);
            if (bc != 0)
                throw new Exception("No se pudieron instalar las librerías de Python. Verifica tu conexión a internet e inténtalo de nuevo.");

            report(93, "Creando icono de aplicación en Windows...");
            string scScript = Path.Combine(installDir, "sistema", "crear_acceso_directo.ps1");
            if (File.Exists(scScript))
            {
                string scArgs = "-NoProfile -ExecutionPolicy Bypass -File \"" + scScript + "\"";
                if (makeDesktop) scArgs += " -Desktop";
                if (makeStartMenu) scArgs += " -StartMenu";
                RunHidden("powershell", scArgs, installDir);
            }

            report(100, "¡CV Studio se instaló correctamente!");
        }

        private static void CopyAppTree(string fromDir, string toDir)
        {
            Directory.CreateDirectory(toDir);
            string fromFull = Path.GetFullPath(fromDir).TrimEnd('\\', '/');
            int prefixLen = fromFull.Length + 1;

            foreach (string srcFile in Directory.GetFiles(fromFull, "*", SearchOption.AllDirectories))
            {
                string rel = srcFile.Substring(prefixLen);
                string top = rel.Split(new[] { '\\', '/' }, StringSplitOptions.RemoveEmptyEntries).FirstOrDefault() ?? "";
                if (ProtectedTop.Contains(top)) continue;

                string low = rel.ToLowerInvariant();
                if (low.EndsWith(".env") && low != ".env.example") continue;
                if (low.EndsWith(".pdf") || low.EndsWith(".lnk") || low.EndsWith(".xlsx") || low.EndsWith(".exe")) continue;

                string dstFile = Path.Combine(toDir, rel);
                string dstDir = Path.GetDirectoryName(dstFile);
                if (!string.IsNullOrEmpty(dstDir)) Directory.CreateDirectory(dstDir);
                File.Copy(srcFile, dstFile, true);
            }
        }

        private sealed class PythonInfo
        {
            public string Exe;
            public string PrefixArgs;
            public bool IsVenv;
        }

        private static bool CheckPython310(string exe, string prefixArgs)
        {
            try
            {
                string args = (string.IsNullOrEmpty(prefixArgs) ? "" : prefixArgs + " ") + "-c \"import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)\"";
                return RunHidden(exe, args, Environment.CurrentDirectory) == 0;
            }
            catch
            {
                return false;
            }
        }

        private static PythonInfo FindPython310(string installDir)
        {
            string venvPy = Path.Combine(installDir, ".venv", "Scripts", "python.exe");
            if (File.Exists(venvPy) && CheckPython310(venvPy, ""))
                return new PythonInfo { Exe = venvPy, PrefixArgs = "", IsVenv = true };

            if (CommandExists("py") && CheckPython310("py", "-3"))
                return new PythonInfo { Exe = "py", PrefixArgs = "-3", IsVenv = false };

            if (CommandExists("python") && CheckPython310("python", ""))
                return new PythonInfo { Exe = "python", PrefixArgs = "", IsVenv = false };

            string[] bases =
            {
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Python"),
                Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),
                Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86),
                @"C:\"
            };

            foreach (string b in bases)
            {
                if (string.IsNullOrEmpty(b) || !Directory.Exists(b)) continue;
                try
                {
                    foreach (string dir in Directory.GetDirectories(b, "Python3*").OrderByDescending(d => d))
                    {
                        string cand = Path.Combine(dir, "python.exe");
                        if (File.Exists(cand) && CheckPython310(cand, ""))
                            return new PythonInfo { Exe = cand, PrefixArgs = "", IsVenv = false };
                    }
                }
                catch { }
            }
            return null;
        }

        private static bool CommandExists(string name)
        {
            try
            {
                return RunHidden("where", name, Environment.CurrentDirectory) == 0;
            }
            catch
            {
                return false;
            }
        }

        private static int RunHidden(string fileName, string arguments, string workDir)
        {
            var psi = new ProcessStartInfo
            {
                FileName = fileName,
                Arguments = arguments,
                WorkingDirectory = Directory.Exists(workDir) ? workDir : Environment.CurrentDirectory,
                UseShellExecute = false,
                CreateNoWindow = true,
                WindowStyle = ProcessWindowStyle.Hidden
            };
            using (var proc = Process.Start(psi))
            {
                if (proc == null) return 1;
                proc.WaitForExit();
                return proc.ExitCode;
            }
        }
    }

    internal sealed class InstallerForm : Form
    {
        private readonly string _sourceDir;
        private readonly string _installDir;
        private readonly CheckBox _chkDesktop;
        private readonly CheckBox _chkStart;
        private readonly CheckBox _chkLaunch;
        private readonly Label _lblDesc;
        private readonly Label _lblStatus;
        private readonly ProgressBar _progress;
        private readonly Button _btnInstall;
        private readonly Button _btnCancel;
        private bool _done;

        public InstallerForm(string sourceDir, string installDir)
        {
            _sourceDir = sourceDir;
            _installDir = installDir;

            Text = "Instalador de CV Studio";
            Size = new Size(528, 368);
            StartPosition = FormStartPosition.CenterScreen;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = true;
            BackColor = Color.FromArgb(15, 23, 42);
            ForeColor = Color.FromArgb(241, 245, 249);
            Font = new Font("Segoe UI", 9.5f);

            Icon appIcon = Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location);
            if (appIcon != null) Icon = appIcon;

            var header = new Panel
            {
                Dock = DockStyle.Top,
                Height = 86,
                BackColor = Color.FromArgb(17, 34, 64)
            };
            Controls.Add(header);

            if (appIcon != null)
            {
                var pic = new PictureBox
                {
                    Location = new Point(22, 16),
                    Size = new Size(54, 54),
                    SizeMode = PictureBoxSizeMode.Zoom,
                    Image = appIcon.ToBitmap()
                };
                header.Controls.Add(pic);
            }

            header.Controls.Add(new Label
            {
                Text = "CV Studio",
                Font = new Font("Segoe UI Semibold", 16f),
                ForeColor = Color.White,
                Location = new Point(88, 16),
                AutoSize = true
            });

            header.Controls.Add(new Label
            {
                Text = "Instalador oficial para Windows · 1 clic",
                Font = new Font("Segoe UI", 9.5f),
                ForeColor = Color.FromArgb(148, 163, 184),
                Location = new Point(90, 48),
                AutoSize = true
            });

            _lblDesc = new Label
            {
                Text = "Este asistente instalará CV Studio en tu equipo y dejará un único icono en tu Escritorio. Luego podrás borrar este archivo sin problema.",
                Location = new Point(24, 102),
                Size = new Size(466, 44),
                ForeColor = Color.FromArgb(203, 213, 225)
            };
            Controls.Add(_lblDesc);

            _chkDesktop = new CheckBox
            {
                Text = "Crear acceso directo en el Escritorio (Recomendado)",
                Checked = true,
                Location = new Point(26, 152),
                AutoSize = true
            };
            Controls.Add(_chkDesktop);

            _chkStart = new CheckBox
            {
                Text = "Agregar CV Studio al Menú Inicio",
                Checked = true,
                Location = new Point(26, 178),
                AutoSize = true
            };
            Controls.Add(_chkStart);

            _chkLaunch = new CheckBox
            {
                Text = "Abrir CV Studio al finalizar la instalación",
                Checked = true,
                Location = new Point(26, 204),
                AutoSize = true
            };
            Controls.Add(_chkLaunch);

            _lblStatus = new Label
            {
                Text = "Listo para instalar en: " + _installDir,
                Location = new Point(24, 238),
                Size = new Size(466, 22),
                ForeColor = Color.FromArgb(56, 189, 248)
            };
            Controls.Add(_lblStatus);

            _progress = new ProgressBar
            {
                Location = new Point(24, 264),
                Size = new Size(464, 14),
                Minimum = 0,
                Maximum = 100,
                Value = 0
            };
            Controls.Add(_progress);

            _btnInstall = new Button
            {
                Text = "Instalar ahora",
                Location = new Point(270, 290),
                Size = new Size(126, 32),
                BackColor = Color.FromArgb(6, 182, 212),
                ForeColor = Color.FromArgb(15, 23, 42),
                FlatStyle = FlatStyle.Flat,
                Font = new Font("Segoe UI Semibold", 9.5f)
            };
            _btnInstall.FlatAppearance.BorderSize = 0;
            _btnInstall.Click += OnInstallClick;
            Controls.Add(_btnInstall);

            _btnCancel = new Button
            {
                Text = "Cancelar",
                Location = new Point(404, 290),
                Size = new Size(84, 32),
                BackColor = Color.FromArgb(30, 41, 59),
                ForeColor = Color.White,
                FlatStyle = FlatStyle.Flat
            };
            _btnCancel.FlatAppearance.BorderColor = Color.FromArgb(71, 85, 105);
            _btnCancel.Click += (s, e) => Close();
            Controls.Add(_btnCancel);
        }

        private async void OnInstallClick(object sender, EventArgs e)
        {
            if (_done)
            {
                Close();
                return;
            }

            _btnInstall.Enabled = false;
            _btnCancel.Enabled = false;
            _chkDesktop.Enabled = false;
            _chkStart.Enabled = false;
            _chkLaunch.Enabled = false;

            bool makeDesktop = _chkDesktop.Checked;
            bool makeStart = _chkStart.Checked;
            bool launchAfter = _chkLaunch.Checked;

            Action<int, string> report = (pct, msg) =>
            {
                if (InvokeRequired)
                {
                    BeginInvoke(new Action(() =>
                    {
                        _progress.Value = Math.Max(0, Math.Min(100, pct));
                        _lblStatus.Text = msg;
                    }));
                }
                else
                {
                    _progress.Value = Math.Max(0, Math.Min(100, pct));
                    _lblStatus.Text = msg;
                }
            };

            try
            {
                await Task.Run(() => Program.RunInstallation(_sourceDir, _installDir, makeDesktop, makeStart, report));
                _done = true;
                _btnInstall.Text = "Finalizar";
                _btnInstall.Enabled = true;
                _lblDesc.Text = "¡Listo! CV Studio quedó instalado como aplicación. Ya puedes cerrar este asistente, borrar este instalador y abrir la app desde el icono en tu Escritorio.";

                if (launchAfter)
                {
                    string lnk = Path.Combine(_installDir, "CV Studio.lnk");
                    if (File.Exists(lnk))
                        Process.Start(new ProcessStartInfo { FileName = lnk, UseShellExecute = true });
                }
            }
            catch (Exception ex)
            {
                if (ex.Message == "NO_PYTHON")
                {
                    _lblStatus.Text = "Falta Python 3.10+ en este equipo.";
                    var res = MessageBox.Show(
                        "CV Studio requiere Python 3.10 o superior instalado una sola vez.\n\n¿Deseas abrir la página oficial de Python para instalarlo? (Recuerda marcar 'Add python.exe to PATH' y volver a abrir este instalador).",
                        "Python requerido - CV Studio",
                        MessageBoxButtons.YesNo,
                        MessageBoxIcon.Information
                    );
                    if (res == DialogResult.Yes)
                        Process.Start(new ProcessStartInfo { FileName = "https://www.python.org/downloads/windows/", UseShellExecute = true });
                }
                else
                {
                    _lblStatus.Text = "Error durante la instalación.";
                    MessageBox.Show(
                        "No se pudo completar la instalación:\n\n" + ex.Message,
                        "Error - CV Studio",
                        MessageBoxButtons.OK,
                        MessageBoxIcon.Error
                    );
                }
                _btnInstall.Enabled = true;
                _btnCancel.Enabled = true;
                _chkDesktop.Enabled = true;
                _chkStart.Enabled = true;
                _chkLaunch.Enabled = true;
            }
        }
    }
}
