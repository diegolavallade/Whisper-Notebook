using System;
using System.IO;
using System.Linq;
using System.Diagnostics;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using NAudio.Wave;
using NAudio.Lame;

namespace ConsoleMp3Recorder
{
    class Program
    {
        // ====== Rutas base de la app ======
        public static readonly string BaseDir = AppContext.BaseDirectory;
        public static readonly string RecDir = Path.Combine(BaseDir, "Recordings");
        public static readonly string ModelsDir = Path.Combine(BaseDir, "models");
        public static readonly string FWModelsDir = Path.Combine(ModelsDir, "faster-whisper");

        // Ruta "fija medio dinámica": usa variables de entorno, NO el usuario literal.
        // Si cambias de versión, edita Python311 -> Python312, etc.
        private const string PreferredExeTemplate =
            @"%LOCALAPPDATA%\Programs\Python\Python311\Scripts\whisper-ctranslate2.exe";

        static void Main()
        {
            Directory.CreateDirectory(RecDir);
            Directory.CreateDirectory(FWModelsDir);

            Console.WriteLine("=== Grabadora MP3 + Transcripción (Faster-Whisper CLI) ===");
            Console.WriteLine("[R]ecord  [P]ause/Resume  [S]top&Save  [D]iscard  [T]ranscribe  [Q]uit");
            var rec = new Mp3Recorder();

            string? lastSaved = null;

            while (true)
            {
                Console.Write("> ");
                var key = Console.ReadKey(true).Key;

                try
                {
                    switch (key)
                    {
                        case ConsoleKey.R:
                            if (!rec.IsRecording)
                            {
                                rec.Start();
                                Console.WriteLine("Grabando... (P: pausa, S: guardar, D: descartar)");
                            }
                            else Console.WriteLine("Ya estás grabando.");
                            break;

                        case ConsoleKey.P:
                            if (!rec.IsRecording) { Console.WriteLine("No hay grabación en curso."); break; }
                            if (rec.IsPaused) { rec.Resume(); Console.WriteLine("Reanudado."); }
                            else { rec.Pause(); Console.WriteLine("Pausado."); }
                            break;

                        case ConsoleKey.S:
                            if (!rec.IsRecording) { Console.WriteLine("No hay grabación en curso."); break; }
                            lastSaved = rec.StopAndSave();
                            Console.WriteLine($"Guardado: {lastSaved}");
                            break;

                        case ConsoleKey.D:
                            if (!rec.IsRecording) { Console.WriteLine("No hay grabación en curso."); break; }
                            rec.Discard();
                            Console.WriteLine("Grabación descartada.");
                            break;

                        case ConsoleKey.T:
                            if (string.IsNullOrWhiteSpace(lastSaved) || !File.Exists(lastSaved))
                            {
                                Console.WriteLine("No hay archivo reciente para transcribir.");
                                break;
                            }
                            DoTranscriptionMenu(lastSaved);
                            break;

                        case ConsoleKey.Q:
                            if (rec.IsRecording) rec.Discard();
                            return;
                    }
                }
                catch (Exception ex)
                {
                    Console.WriteLine("Error: " + ex.Message);
                }
            }
        }

        // ========= Menú de transcripción (solo Faster-Whisper) =========

        static void DoTranscriptionMenu(string mp3Path)
        {
            // Lista modelos CT2 en .\models\faster-whisper\*
            var models = ListSubdirs(FWModelsDir)
                .Where(d => !string.Equals(Path.GetFileName(d), "vosk", StringComparison.OrdinalIgnoreCase))
                .ToList();

            if (models.Count == 0)
            {
                Console.WriteLine($"\nNo hay modelos en {FWModelsDir}");
                Console.WriteLine("Coloca un modelo CT2 (p. ej. 'faster-whisper-small', 'medium', 'large-v3').\n");
                return;
            }

            Console.WriteLine("\n== Elegir modelo Faster-Whisper ==");
            int midx = PickFromList(models.Select(Path.GetFileName).ToList(), "Modelo");
            var modelDir = Path.Combine(FWModelsDir, models[midx]);

            Console.Write("Idioma (ej. es, en) [es]: ");
            var lang = ReadOrDefault("es");

            Console.Write("compute_type [int8/float16/float32] [int8]: ");
            var compute = ReadOrDefault("int8"); // CPU: int8 suele ir mejor
            
            Console.Write("device [auto/cpu/cuda/dml] [cpu]: ");
            var device = ReadOrDefault("cpu");
            try
            {
                var exe = ResolveWhisperCliExe();
                if (exe == null)
                    throw new InvalidOperationException(
                        "No encontré 'whisper-ctranslate2'. Asegúrate de tenerlo instalado con pip y/o agrega su Scripts al PATH.");

                Console.WriteLine($"Usando CLI: {exe}");
                Console.WriteLine("Transcribiendo con Faster-Whisper...");
                var text = FasterWhisperTranscribeViaCli(exe, mp3Path, modelDir, lang, compute, device);
                PrintTranscript(text);
            }
            catch (Exception ex)
            {
                Console.WriteLine("Error en transcripción: " + ex.Message);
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
                Console.WriteLine("⚠️  GPU/cuDNN no disponible. Reintentando en CPU (int8)...");
                return FasterWhisperTranscribeViaCli(exePath, audioPath, modelDir, language, "int8", "cpu", triedFallback: true);
            }

            // Si no hubo archivo de salida, devuelve logs para diagnóstico
            return string.IsNullOrWhiteSpace(stdout) ? stderr : stdout;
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
        

        // ====== Utilidades de UI consola ======
        static int PickFromList(IList<string> items, string title)
        {
            Console.WriteLine($"-- {title} --");
            for (int i = 0; i < items.Count; i++) Console.WriteLine($"  {i + 1}) {items[i]}");
            int idx = -1;
            while (idx < 0 || idx >= items.Count)
            {
                Console.Write($"Selecciona 1..{items.Count}: ");
                if (int.TryParse(Console.ReadLine(), out int n)) idx = n - 1;
            }
            return idx;
        }

        static string ReadOrDefault(string def)
        {
            var s = Console.ReadLine();
            return string.IsNullOrWhiteSpace(s) ? def : s.Trim();
        }

        static List<string> ListSubdirs(string path)
        {
            if (!Directory.Exists(path)) return new List<string>();
            return Directory.GetDirectories(path).ToList();
        }

        static void PrintTranscript(string text)
        {
            Console.WriteLine("\n--- TRANSCRIPCIÓN ---");
            Console.WriteLine(string.IsNullOrWhiteSpace(text) ? "(vacío)" : text);
            Console.WriteLine("---------------------\n");
        }
    }

    // ========= Grabadora MP3 (NAudio + LAME) =========

    public class Mp3Recorder
    {
        private WaveInEvent? _waveIn;
        private LameMP3FileWriter? _mp3Writer;
        private volatile bool _isPaused;
        private string? _currentPath;
        private readonly object _lock = new();

        public bool IsRecording { get; private set; }
        public bool IsPaused => _isPaused;

        public void Start(int sampleRate = 44100, int channels = 1, int mp3BitrateKbps = 128)
        {
            if (IsRecording) throw new InvalidOperationException("Ya estás grabando.");
            Directory.CreateDirectory(Program.RecDir);
            _currentPath = Path.Combine(Program.RecDir, $"grab_{DateTime.Now:yyyyMMdd_HHmmss}.mp3");

            _waveIn = new WaveInEvent { WaveFormat = new WaveFormat(sampleRate, channels) };
            _mp3Writer = new LameMP3FileWriter(_currentPath, _waveIn.WaveFormat, mp3BitrateKbps);

            _waveIn.DataAvailable += (s, e) =>
            {
                if (_isPaused) return; // no escribe durante la pausa
                lock (_lock) _mp3Writer?.Write(e.Buffer, 0, e.BytesRecorded);
            };

            _waveIn.RecordingStopped += (s, e) =>
            {
                lock (_lock)
                {
                    _mp3Writer?.Dispose();
                    _mp3Writer = null;
                    _waveIn?.Dispose();
                    _waveIn = null;
                    IsRecording = false;
                    _isPaused = false;
                }
            };

            _isPaused = false;
            IsRecording = true;
            _waveIn.StartRecording();
        }

        public void Pause() { if (!IsRecording) return; _isPaused = true; }
        public void Resume() { if (!IsRecording) return; _isPaused = false; }

        public string StopAndSave()
        {
            if (!IsRecording) throw new InvalidOperationException("No hay grabación en curso.");
            _waveIn!.StopRecording();
            return _currentPath!;
        }

        public void Discard()
        {
            if (!IsRecording) return;
            var path = _currentPath;
            _waveIn!.StopRecording();
            if (!string.IsNullOrEmpty(path) && File.Exists(path))
            {
                try { File.Delete(path); } catch { /* ignore */ }
            }
        }
    }
}
