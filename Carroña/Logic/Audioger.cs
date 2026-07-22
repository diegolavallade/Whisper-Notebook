using NAudio.CoreAudioApi;
using System.Diagnostics;
using System.Drawing.Drawing2D;
using System.Net;
using System.Runtime.InteropServices;

namespace WNotebook
{
    public partial class Recorder
    {
        // Variables de grabación
        public static Mp3Recorder rec = new Mp3Recorder();
        public static  string? lastSaved = null;
        bool recording = false;
        bool paused = false;
        bool recorded = false;
        int recTime = 0;
        private readonly Stopwatch stopwatch;
        private enum TimerState { Stopped, Running, Paused }

        // Grabadora
        protected void StartRecording()
        {
            if (!rec.IsRecording)
            {
                rec.Start();
                recording = true;
                PausePlay.Visible = true; Discart.Visible = true;
                paused = false;
                recorded = false;
                recTime = 0;
                Recordingtime.Text = "00:00";
                RecordStop.Text = "Detener";

                Transcription.Text = ""; Transcription.ReadOnly = true; Transcription.BackColor = Color.WhiteSmoke;
                stopwatch.Restart();
                uiTimer.Start();
            }
        }
        protected void StopRecording()
        {
            lastSaved = rec.StopAndSave();
            PausePlay.Visible = false; Discart.Visible = false; Save1.Visible = true;
            recording = false;
            paused = false;
            recorded = true;
            RecordStop.Text = "Grabar";

            Transcription.ReadOnly = false; Transcription.BackColor = Color.White;
            // Detener + reset (desde Running o Paused)
            stopwatch.Reset();
            uiTimer.Stop();

        }
        protected void StopAndDiscard()
        {
            rec.Discard();
            PausePlay.Visible = false; Discart.Visible = false; Save1.Visible = false;
            recording = false;
            paused = false;
            recorded = false;
            recTime = 0;
            Recordingtime.Text = "00:00";
            RecordStop.Text = "Grabar";
            stopwatch.Reset();
            uiTimer.Stop();
        }

        // Transcriptor
        protected void Transcript(string model)
        {            
            if (string.IsNullOrWhiteSpace(lastSaved) || !File.Exists(lastSaved))
            {
                MessageBox.Show("No se encontró la grabación para transcribir.", "Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return;
            }
            try
            {
                var modelDir = Path.Combine(Program.FWModelsDir, Model.Text);

                //lang [auto/es/en/fr/it/de/pt/ru/zh] [es]
                var lang = ReadOrDefault("es");

                //compute_type [int8/float16/float32] [int8]
                var compute = ReadOrDefault("int8"); // CPU: int8 suele ir mejor

                //device [auto/cpu/cuda/dml] [cpu]
                var device = ReadOrDefault("cuda");
                try
                {
                    var exe = ResolveWhisperCliExe();
                    if (exe == null)
                        MessageBox.Show(
                            "No encontré 'whisper-ctranslate2'. Asegúrate de tenerlo instalado con pip y/o agrega su Scripts al PATH.");

                    MessageBox.Show("Se esta transcribiendo tu grabacion, espera un segundo", "Transcribiendo", MessageBoxButtons.OK, MessageBoxIcon.Information);
                    var text = FasterWhisperTranscribeViaCli(exe, lastSaved!, modelDir, lang, compute, device);
                    Transcription.Text = text;
                }
                catch (Exception ex)
                {
                    Console.WriteLine("Error en transcripción: " + ex.Message);
                }
            }
            catch (Exception ex)
            {
                MessageBox.Show($"Error durante la transcripción: {ex.Message}", "Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }
        string ReadOrDefault(string defaultValue)
        {
            return defaultValue;
        }

        // ====== Resolución "semi-fija" del exe ======
        static string? ResolveWhisperCliExe()
        {
            // Nombre (Windows/Linux/macOS)
            string exeName = RuntimeInformation.IsOSPlatform(OSPlatform.Windows)
                                ? "whisper-ctranslate2.exe"
                                : "whisper-ctranslate2";

            // Ruta preferida "semi-fija" usando variables de entorno (edita Python311 -> Python312 si cambias de versión)
            var preferred = Environment.ExpandEnvironmentVariables(
                @"%LOCALAPPDATA%\Programs\Python\Python311\Scripts\whisper-ctranslate2.exe"
            );

            var candidates = new List<string>
            {
                // 0) Plantilla preferida
                preferred,

                // 1) venv local
                Path.Combine(Program.BaseDir, ".venv", "Scripts", exeName),
                Path.Combine(Program.BaseDir, ".venv", "bin", exeName), // linux/mac

                // 2) %LOCALAPPDATA%\Programs\Python\Python3xx\Scripts
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                             "Programs", "Python", "Python311", "Scripts", exeName),

                // 3) %APPDATA%\Python\Python3xx\Scripts
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
                             "Python", "Python311", "Scripts", exeName),

                // 4) Program Files habituales
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),
                             "Python311", "Scripts", exeName),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86),
                             "Python311", "Scripts", exeName),

                // 5) PATH (último recurso, nombre pelado)
                exeName
            };

            foreach (var c in candidates)
            {
                // Si es una ruta (contiene separadores) y EXISTE el archivo, acéptala sin más
                if ((c.Contains(Path.DirectorySeparatorChar) || c.Contains(Path.AltDirectorySeparatorChar)) && File.Exists(c))
                    return c;

                // Si es un comando en PATH, prueba ejecución breve
                if (!c.Contains(Path.DirectorySeparatorChar) && !c.Contains(Path.AltDirectorySeparatorChar))
                {
                    if (TestCommand(c, "--help")) return c;
                    if (TestCommand(c, "--version")) return c;
                }
            }

            return null;
        }
        static bool TestCommand(string file, string args)
        {
            try
            {
                var psi = new ProcessStartInfo
                {
                    FileName = file,
                    Arguments = args,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    UseShellExecute = false,
                    CreateNoWindow = true
                };
                using var p = Process.Start(psi);
                if (p == null) return false;
                p.WaitForExit(3000);

                // Considera “usable” si logró arrancar y escribió algo en stdout/stderr
                var so = p.StandardOutput.ReadToEnd();
                var se = p.StandardError.ReadToEnd();
                return (so.Length + se.Length) > 0;
            }
            catch
            {
                return false;
            }
        }

        // Ejecuta CLI directamente (no requiere exe en la carpeta de la app)
        static string FasterWhisperTranscribeViaCli(
        string exePath,
        string audioPath,
        string modelDir,
        string language,
        string computeType,
        string device,
        bool triedFallback = false)
        {
            if (!File.Exists(audioPath)) throw new FileNotFoundException(audioPath);
            if (!Directory.Exists(modelDir)) throw new DirectoryNotFoundException(modelDir);

            string outDir = Path.Combine(Path.GetDirectoryName(audioPath)!, "fw_out");
            Directory.CreateDirectory(outDir);

            // Armamos args incluyendo --device
            string args = $"\"{audioPath}\" --language {language} --output_format txt " +
                          $"--output_dir \"{outDir}\" --model_directory \"{modelDir}\" " +
                          $"--compute_type {computeType} --device {device}";

            var psi = new ProcessStartInfo
            {
                FileName = exePath,
                Arguments = args,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                UseShellExecute = false,
                CreateNoWindow = true
            };

            // Si explícitamente elegimos CPU, le “sugerimos” a CTranslate2 forzar CPU
            if (device.Equals("cpu", StringComparison.OrdinalIgnoreCase))
                psi.EnvironmentVariables["CT2_FORCE_CPU"] = "1";

            using var proc = Process.Start(psi)!;
            string stdout = proc.StandardOutput.ReadToEnd();
            string stderr = proc.StandardError.ReadToEnd();
            proc.WaitForExit();

            var txt = Path.Combine(outDir, Path.GetFileNameWithoutExtension(audioPath) + ".txt");
            if (File.Exists(txt)) return File.ReadAllText(txt);

            // Fallback automático si falló por cuDNN (GPU) -> reintenta en CPU una sola vez
            string logs = (stdout + "\n" + stderr).ToLowerInvariant();
            bool looksLikeCuDnn =
                logs.Contains("cudnn") ||
                logs.Contains("could not locate cudnn") ||
                logs.Contains("cannot load symbol cudnn") ||
                logs.Contains("cuda error");

            if (!triedFallback && device != "cpu" && looksLikeCuDnn)
            {
                MessageBox.Show("⚠️  GPU/cuDNN no disponible. Reintentando en CPU (int8)...");
                return FasterWhisperTranscribeViaCli(exePath, audioPath, modelDir, language, "int8", "cpu", triedFallback: true);
            }

            // Si no hubo archivo de salida, devuelve logs para diagnóstico
            return string.IsNullOrWhiteSpace(stdout) ? stderr : stdout;
        }
    }

}