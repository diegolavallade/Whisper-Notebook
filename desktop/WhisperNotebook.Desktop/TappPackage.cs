using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text.Json;

namespace WhisperNotebook.Desktop;

public static class TappPackage
{
    private const int MaximumEntries = 2048;
    private const long MaximumExpandedBytes = 512L * 1024 * 1024;

    public static async Task<string> ExtractAsync(DesktopPaths paths, CancellationToken cancellationToken)
    {
        paths.ValidateInstallation();
        var hash = await ComputeHashAsync(paths.AppPackagePath, cancellationToken);
        var cacheRoot = Path.Combine(paths.CacheDirectory, "tapp");
        var destination = Path.Combine(cacheRoot, hash);
        var marker = Path.Combine(destination, ".complete");
        var expectedIndex = Path.Combine(destination, "dist", "index.html");
        if (File.Exists(marker) && File.Exists(expectedIndex))
        {
            return Path.GetDirectoryName(expectedIndex)!;
        }

        Directory.CreateDirectory(cacheRoot);
        var temporary = Path.Combine(cacheRoot, $".extract-{hash}-{Guid.NewGuid():N}");
        Directory.CreateDirectory(temporary);
        try
        {
            ExtractValidated(paths.AppPackagePath, temporary);
            ValidateManifest(temporary);
            File.WriteAllText(Path.Combine(temporary, ".complete"), hash);

            if (Directory.Exists(destination))
            {
                Directory.Delete(destination, recursive: true);
            }
            Directory.Move(temporary, destination);
            return Path.Combine(destination, "dist");
        }
        finally
        {
            if (Directory.Exists(temporary))
            {
                Directory.Delete(temporary, recursive: true);
            }
        }
    }

    private static async Task<string> ComputeHashAsync(string packagePath, CancellationToken cancellationToken)
    {
        await using var stream = new FileStream(
            packagePath,
            FileMode.Open,
            FileAccess.Read,
            FileShare.Read,
            bufferSize: 1024 * 1024,
            FileOptions.Asynchronous | FileOptions.SequentialScan);
        var hash = await SHA256.HashDataAsync(stream, cancellationToken);
        return Convert.ToHexString(hash).ToLowerInvariant();
    }

    private static void ExtractValidated(string packagePath, string destination)
    {
        using var archive = ZipFile.OpenRead(packagePath);
        if (archive.Entries.Count > MaximumEntries)
        {
            throw new InvalidDataException("El paquete TAPP contiene demasiados archivos.");
        }

        long expandedBytes = 0;
        var destinationPrefix = Path.GetFullPath(destination) + Path.DirectorySeparatorChar;
        foreach (var entry in archive.Entries)
        {
            expandedBytes += entry.Length;
            if (expandedBytes > MaximumExpandedBytes)
            {
                throw new InvalidDataException("El paquete TAPP supera el límite de extracción.");
            }

            var outputPath = Path.GetFullPath(
                Path.Combine(destination, entry.FullName.Replace('/', Path.DirectorySeparatorChar)));
            if (!outputPath.StartsWith(destinationPrefix, StringComparison.OrdinalIgnoreCase))
            {
                throw new InvalidDataException("El paquete TAPP contiene una ruta insegura.");
            }

            if (string.IsNullOrEmpty(entry.Name))
            {
                Directory.CreateDirectory(outputPath);
                continue;
            }

            Directory.CreateDirectory(Path.GetDirectoryName(outputPath)!);
            entry.ExtractToFile(outputPath, overwrite: false);
        }
    }

    private static void ValidateManifest(string root)
    {
        var manifestPath = Path.Combine(root, "tapp.json");
        if (!File.Exists(manifestPath))
        {
            throw new InvalidDataException("El paquete no contiene tapp.json.");
        }

        using var document = JsonDocument.Parse(File.ReadAllText(manifestPath));
        var entry = document.RootElement.TryGetProperty("entry", out var value)
            ? value.GetString()
            : null;
        if (!string.Equals(entry, "dist/index.html", StringComparison.Ordinal))
        {
            throw new InvalidDataException("La entrada del paquete TAPP no es compatible.");
        }

        if (!File.Exists(Path.Combine(root, "dist", "index.html")))
        {
            throw new InvalidDataException("El paquete TAPP no contiene la interfaz compilada.");
        }
    }
}
