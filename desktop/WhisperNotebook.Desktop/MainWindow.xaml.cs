using Microsoft.Web.WebView2.Core;
using Microsoft.Win32;
using System.Diagnostics;
using System.IO;
using System.Text.Json;
using System.Windows;

namespace WhisperNotebook.Desktop;

public partial class MainWindow : Window
{
    private readonly DesktopPaths _paths;
    private Uri? _applicationAddress;

    public MainWindow(DesktopPaths paths)
    {
        _paths = paths;
        InitializeComponent();
    }

    public void SetLoadingStatus(string message)
    {
        LoadingStatus.Text = message;
    }

    public async Task InitializeAsync(Uri applicationAddress)
    {
        _applicationAddress = applicationAddress;
        var environment = await CoreWebView2Environment.CreateAsync(
            browserExecutableFolder: null,
            userDataFolder: _paths.WebViewDataDirectory);

        await Web.EnsureCoreWebView2Async(environment);
        ConfigureWebView(Web.CoreWebView2);
        Web.Source = applicationAddress;
    }

    public void ShowStartupError(string title, string detail)
    {
        LoadingStatus.Text = title;
        StartupErrorDetail.Text = detail;
        StartupErrorDetail.Visibility = Visibility.Visible;
    }

    private void ConfigureWebView(CoreWebView2 core)
    {
        core.Settings.AreDevToolsEnabled =
            string.Equals(Environment.GetEnvironmentVariable("WNOTEBOOK_DEVTOOLS"), "1", StringComparison.Ordinal);
        core.Settings.IsStatusBarEnabled = false;
        core.Settings.AreBrowserAcceleratorKeysEnabled = false;
        core.NewWindowRequested += OnNewWindowRequested;
        core.NavigationStarting += OnNavigationStarting;
        core.NavigationCompleted += OnNavigationCompleted;
        core.WebMessageReceived += OnWebMessageReceived;
    }

    private void OnNavigationStarting(object? sender, CoreWebView2NavigationStartingEventArgs e)
    {
        if (_applicationAddress is null || !Uri.TryCreate(e.Uri, UriKind.Absolute, out var target))
        {
            return;
        }

        if (target.IsLoopback && target.Port == _applicationAddress.Port)
        {
            return;
        }

        e.Cancel = true;
        OpenExternalUri(target);
    }

    private void OnNavigationCompleted(object? sender, CoreWebView2NavigationCompletedEventArgs e)
    {
        if (!e.IsSuccess)
        {
            ShowStartupError(
                "No se pudo abrir la interfaz.",
                $"WebView2 informó el error {e.WebErrorStatus}.");
            return;
        }

        LoadingLayer.Visibility = Visibility.Collapsed;
        Web.Visibility = Visibility.Visible;
    }

    private static void OnNewWindowRequested(object? sender, CoreWebView2NewWindowRequestedEventArgs e)
    {
        e.Handled = true;
        if (Uri.TryCreate(e.Uri, UriKind.Absolute, out var target))
        {
            OpenExternalUri(target);
        }
    }

    private async void OnWebMessageReceived(object? sender, CoreWebView2WebMessageReceivedEventArgs e)
    {
        string? requestId = null;
        try
        {
            using var document = JsonDocument.Parse(e.WebMessageAsJson);
            var root = document.RootElement;
            if (!root.TryGetProperty("type", out var type) || type.GetString() != "wn-select-folder")
            {
                return;
            }

            requestId = root.TryGetProperty("requestId", out var id) ? id.GetString() : null;
            var initialPath = root.TryGetProperty("initialPath", out var initial) ? initial.GetString() : null;
            var dialog = new OpenFolderDialog
            {
                Title = "Selecciona una carpeta",
                Multiselect = false,
            };
            if (!string.IsNullOrWhiteSpace(initialPath) && Directory.Exists(initialPath))
            {
                dialog.InitialDirectory = initialPath;
            }

            var selected = dialog.ShowDialog(this) == true ? dialog.FolderName : string.Empty;
            await PostFolderResponseAsync(requestId, selected, null);
        }
        catch (Exception error)
        {
            await PostFolderResponseAsync(requestId, string.Empty, error.Message);
        }
    }

    private Task PostFolderResponseAsync(string? requestId, string path, string? error)
    {
        if (Web.CoreWebView2 is null)
        {
            return Task.CompletedTask;
        }

        var payload = JsonSerializer.Serialize(new
        {
            type = "wn-select-folder-result",
            requestId,
            path,
            error,
        });
        Web.CoreWebView2.PostWebMessageAsJson(payload);
        return Task.CompletedTask;
    }

    private static void OpenExternalUri(Uri target)
    {
        if (target.Scheme is not ("http" or "https"))
        {
            return;
        }

        Process.Start(new ProcessStartInfo(target.AbsoluteUri)
        {
            UseShellExecute = true,
        });
    }
}
