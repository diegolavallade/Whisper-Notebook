using NAudio.Wave;
using NAudio.Lame;
using System.IO;

namespace WNotebook 
{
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
            if (IsRecording) MessageBox.Show("Ya estás grabando.");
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
            if (!IsRecording) MessageBox.Show("No hay grabación en curso.");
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
                try { File.Delete(path); } catch { MessageBox.Show("Error al descartar la grabacion: Eliminacion fallida"); }
            }
        }
    }
}