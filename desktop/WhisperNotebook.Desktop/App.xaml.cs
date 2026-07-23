using System.Threading;
using System.Windows;

namespace WhisperNotebook.Desktop;

public partial class App : Application
{
    private Mutex? _instanceMutex;
    private BackendProcess? _backend;

    protected override async void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);

        _instanceMutex = new Mutex(true, @"Local\WhisperNotebook.Desktop", out var ownsMutex);
        if (!ownsMutex)
        {
            MessageBox.Show(
                "Whisper Notebook ya está abierto.",
                "Whisper Notebook",
                MessageBoxButton.OK,
                MessageBoxImage.Information);
            Shutdown();
            return;
        }

        var paths = DesktopPaths.Create();
        var window = new MainWindow(paths);
        MainWindow = window;
        window.Show();

        try
        {
            window.SetLoadingStatus("Preparando la aplicación...");
            var staticDirectory = await TappPackage.ExtractAsync(paths, CancellationToken.None);

            window.SetLoadingStatus("Iniciando el motor local...");
            _backend = await BackendProcess.StartAsync(paths, staticDirectory, CancellationToken.None);

            window.SetLoadingStatus("Abriendo Whisper Notebook...");
            await window.InitializeAsync(_backend.BaseAddress);
        }
        catch (Exception error)
        {
            paths.WriteLauncherError(error);
            window.ShowStartupError(
                "Whisper Notebook no pudo iniciar.",
                "Revisa que la instalación esté completa. Puedes consultar el registro desde la carpeta de datos.");
        }
    }

    protected override void OnExit(ExitEventArgs e)
    {
        if (_backend is not null)
        {
            _backend.DisposeAsync().AsTask().GetAwaiter().GetResult();
        }

        if (_instanceMutex is not null)
        {
            try
            {
                _instanceMutex.ReleaseMutex();
            }
            catch (ApplicationException)
            {
                // This process did not own the mutex.
            }
            _instanceMutex.Dispose();
        }

        base.OnExit(e);
    }
}
