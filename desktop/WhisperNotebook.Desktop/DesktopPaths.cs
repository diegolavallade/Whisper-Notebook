using System.IO;
using System.Text;

namespace WhisperNotebook.Desktop;

public sealed class DesktopPaths
{
    private DesktopPaths(
        string resourcesDirectory,
        string dataDirectory,
        string pythonExecutable)
    {
        ResourcesDirectory = resourcesDirectory;
        DataDirectory = dataDirectory;
        PythonExecutable = pythonExecutable;
        BackendDirectory = Path.Combine(ResourcesDirectory, "backend");
        AppPackagePath = Path.Combine(ResourcesDirectory, "app", "WhisperNotebook.tapp");
        CacheDirectory = Path.Combine(DataDirectory, "cache");
        LogDirectory = Path.Combine(DataDirectory, "logs");
        ModelDirectory = Path.Combine(DataDirectory, "models");
        WebViewDataDirectory = Path.Combine(DataDirectory, "webview2");

        Directory.CreateDirectory(DataDirectory);
        Directory.CreateDirectory(CacheDirectory);
        Directory.CreateDirectory(LogDirectory);
        Directory.CreateDirectory(ModelDirectory);
        Directory.CreateDirectory(WebViewDataDirectory);
    }

    public string ResourcesDirectory { get; }
    public string BackendDirectory { get; }
    public string AppPackagePath { get; }
    public string DataDirectory { get; }
    public string CacheDirectory { get; }
    public string LogDirectory { get; }
    public string ModelDirectory { get; }
    public string WebViewDataDirectory { get; }
    public string PythonExecutable { get; }
    public bool UsesAdvancedPython =>
        PythonExecutable.StartsWith(
            Path.Combine(ResourcesDirectory, "advanced-python") + Path.DirectorySeparatorChar,
            StringComparison.OrdinalIgnoreCase);
    public string LauncherLogPath => Path.Combine(LogDirectory, "desktop.log");

    public static DesktopPaths Create()
    {
        var resourcesDirectory = Environment.GetEnvironmentVariable("WNOTEBOOK_RESOURCES_ROOT");
        if (string.IsNullOrWhiteSpace(resourcesDirectory))
        {
            resourcesDirectory = Path.Combine(AppContext.BaseDirectory, "resources");
        }

        var dataDirectory = Environment.GetEnvironmentVariable("WNOTEBOOK_DATA_ROOT");
        if (string.IsNullOrWhiteSpace(dataDirectory))
        {
            dataDirectory = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "WhisperNotebook");
        }

        resourcesDirectory = Path.GetFullPath(Environment.ExpandEnvironmentVariables(resourcesDirectory));
        dataDirectory = Path.GetFullPath(Environment.ExpandEnvironmentVariables(dataDirectory));
        var pythonExecutable = ResolvePython(resourcesDirectory);
        return new DesktopPaths(resourcesDirectory, dataDirectory, pythonExecutable);
    }

    public void ValidateInstallation()
    {
        if (!File.Exists(AppPackagePath))
        {
            throw new FileNotFoundException("Falta el paquete de interfaz WhisperNotebook.tapp.", AppPackagePath);
        }

        var serverPath = Path.Combine(BackendDirectory, "runtime", "server.py");
        if (!File.Exists(serverPath))
        {
            throw new FileNotFoundException("Falta el host local de Whisper Notebook.", serverPath);
        }
    }

    public void WriteLauncherError(Exception error)
    {
        Directory.CreateDirectory(LogDirectory);
        var message = new StringBuilder()
            .AppendLine($"[{DateTimeOffset.Now:O}] Error de inicio")
            .AppendLine(error.ToString())
            .AppendLine()
            .ToString();
        File.AppendAllText(LauncherLogPath, message, Encoding.UTF8);
    }

    private static string ResolvePython(string resourcesDirectory)
    {
        var embeddedCandidates = new[]
        {
            Path.Combine(resourcesDirectory, "advanced-python", "pythonw.exe"),
            Path.Combine(resourcesDirectory, "advanced-python", "python.exe"),
            Path.Combine(resourcesDirectory, "python", "pythonw.exe"),
            Path.Combine(resourcesDirectory, "python", "python.exe"),
        };
        foreach (var candidate in embeddedCandidates)
        {
            if (File.Exists(candidate))
            {
                return candidate;
            }
        }

        var configured = Environment.GetEnvironmentVariable("WNOTEBOOK_PYTHON");
        return string.IsNullOrWhiteSpace(configured) ? "python" : configured;
    }
}
