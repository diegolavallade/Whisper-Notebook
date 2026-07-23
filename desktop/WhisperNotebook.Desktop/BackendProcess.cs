using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;

namespace WhisperNotebook.Desktop;

public sealed class BackendProcess : IAsyncDisposable
{
    private readonly Process _process;
    private readonly object _logLock = new();
    private readonly string _logPath;
    private readonly string _readyFilePath;
    private bool _disposed;

    private BackendProcess(Process process, string logPath, string readyFilePath)
    {
        _process = process;
        _logPath = logPath;
        _readyFilePath = readyFilePath;
    }

    public Uri BaseAddress { get; private set; } = null!;

    public static async Task<BackendProcess> StartAsync(
        DesktopPaths paths,
        string staticDirectory,
        CancellationToken cancellationToken)
    {
        paths.ValidateInstallation();
        var readyFilePath = Path.Combine(
            paths.CacheDirectory,
            $"backend-ready-{Environment.ProcessId}-{Guid.NewGuid():N}.json");
        var serverPath = Path.Combine(paths.BackendDirectory, "runtime", "server.py");
        var startInfo = new ProcessStartInfo
        {
            FileName = paths.PythonExecutable,
            WorkingDirectory = paths.BackendDirectory,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
        };
        startInfo.ArgumentList.Add(serverPath);
        startInfo.ArgumentList.Add("--no-open");
        startInfo.ArgumentList.Add("--host");
        startInfo.ArgumentList.Add("127.0.0.1");
        startInfo.ArgumentList.Add("--port");
        startInfo.ArgumentList.Add("0");
        startInfo.ArgumentList.Add("--static");
        startInfo.ArgumentList.Add(staticDirectory);
        startInfo.ArgumentList.Add("--data-root");
        startInfo.ArgumentList.Add(Path.Combine(paths.DataDirectory, "data"));
        startInfo.ArgumentList.Add("--parent-pid");
        startInfo.ArgumentList.Add(Environment.ProcessId.ToString());
        startInfo.ArgumentList.Add("--ready-file");
        startInfo.ArgumentList.Add(readyFilePath);
        startInfo.Environment["PYTHONUTF8"] = "1";
        startInfo.Environment["PYTHONIOENCODING"] = "utf-8";
        startInfo.Environment["WNOTEBOOK_PACKAGED"] = "1";
        startInfo.Environment["WNOTEBOOK_MODELS_ROOT"] = paths.ModelDirectory;
        if (paths.UsesAdvancedPython)
        {
            startInfo.Environment["WNOTEBOOK_WHISPER_PYTHON"] = paths.PythonExecutable;
        }

        var process = new Process
        {
            StartInfo = startInfo,
            EnableRaisingEvents = true,
        };
        var backend = new BackendProcess(process, paths.LauncherLogPath, readyFilePath);
        process.OutputDataReceived += (_, eventArgs) => backend.AppendLog("host", eventArgs.Data);
        process.ErrorDataReceived += (_, eventArgs) => backend.AppendLog("error", eventArgs.Data);

        try
        {
            if (!process.Start())
            {
                throw new InvalidOperationException("No se pudo iniciar el host local.");
            }
            process.BeginOutputReadLine();
            process.BeginErrorReadLine();
            await backend.WaitUntilReadyAsync(cancellationToken);
            return backend;
        }
        catch
        {
            await backend.DisposeAsync();
            throw;
        }
    }

    public async ValueTask DisposeAsync()
    {
        if (_disposed)
        {
            return;
        }
        _disposed = true;

        try
        {
            if (!_process.HasExited)
            {
                _process.Kill(entireProcessTree: true);
                using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(5));
                await _process.WaitForExitAsync(timeout.Token);
            }
        }
        catch (Exception error) when (error is InvalidOperationException or System.ComponentModel.Win32Exception or OperationCanceledException)
        {
            AppendLog("launcher", $"No se pudo cerrar el host limpiamente: {error.Message}");
        }
        finally
        {
            _process.Dispose();
            try
            {
                File.Delete(_readyFilePath);
            }
            catch (IOException error)
            {
                AppendLog("launcher", $"No se pudo limpiar el archivo de arranque: {error.Message}");
            }
        }
    }

    private async Task WaitUntilReadyAsync(CancellationToken cancellationToken)
    {
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        timeout.CancelAfter(TimeSpan.FromSeconds(30));
        try
        {
            BaseAddress = await WaitForAddressAsync(timeout.Token);
            await WaitForStatusAsync(timeout.Token);
        }
        catch (OperationCanceledException) when (!cancellationToken.IsCancellationRequested)
        {
            throw new TimeoutException("El host local no respondió en 30 segundos.");
        }
    }

    private async Task<Uri> WaitForAddressAsync(CancellationToken cancellationToken)
    {
        var options = new JsonSerializerOptions { PropertyNameCaseInsensitive = true };
        while (!cancellationToken.IsCancellationRequested)
        {
            EnsureProcessIsRunning();
            if (File.Exists(_readyFilePath))
            {
                try
                {
                    await using var stream = new FileStream(
                        _readyFilePath,
                        FileMode.Open,
                        FileAccess.Read,
                        FileShare.Read,
                        bufferSize: 4096,
                        FileOptions.Asynchronous | FileOptions.SequentialScan);
                    var ready = await JsonSerializer.DeserializeAsync<BackendReady>(
                        stream,
                        options,
                        cancellationToken);
                    if (
                        Uri.TryCreate(ready?.Url, UriKind.Absolute, out var address)
                        && address.Scheme == Uri.UriSchemeHttp
                        && address.Host == "127.0.0.1"
                        && address.Port == ready.Port)
                    {
                        return address;
                    }
                    throw new InvalidDataException("El host publicó una dirección local no válida.");
                }
                catch (IOException)
                {
                    // The atomic ready file is still becoming visible to this process.
                }
            }
            await Task.Delay(100, cancellationToken);
        }
        throw new OperationCanceledException(cancellationToken);
    }

    private async Task WaitForStatusAsync(CancellationToken cancellationToken)
    {
        using var client = new HttpClient
        {
            BaseAddress = BaseAddress,
            Timeout = TimeSpan.FromSeconds(2),
        };
        while (!cancellationToken.IsCancellationRequested)
        {
            EnsureProcessIsRunning();
            try
            {
                var status = await client.GetFromJsonAsync<BackendStatus>("api/status", cancellationToken);
                if (string.Equals(status?.App, "whisper-notebook", StringComparison.Ordinal))
                {
                    return;
                }
            }
            catch (Exception error) when (
                error is HttpRequestException
                || (error is TaskCanceledException && !cancellationToken.IsCancellationRequested))
            {
                // The host is still starting.
            }
            await Task.Delay(150, cancellationToken);
        }
        throw new OperationCanceledException(cancellationToken);
    }

    private void EnsureProcessIsRunning()
    {
        if (_process.HasExited)
        {
            throw new InvalidOperationException($"El host local terminó con código {_process.ExitCode}.");
        }
    }

    private void AppendLog(string source, string? line)
    {
        if (string.IsNullOrWhiteSpace(line))
        {
            return;
        }

        lock (_logLock)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(_logPath)!);
            File.AppendAllText(
                _logPath,
                $"[{DateTimeOffset.Now:O}] [{source}] {line}{Environment.NewLine}",
                Encoding.UTF8);
        }
    }

    private sealed record BackendStatus(string? App);
    private sealed record BackendReady(string? Url, int Port, int Pid);
}
