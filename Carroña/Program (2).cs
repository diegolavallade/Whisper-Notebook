namespace WNotebook
{
    internal static class Program
    {
        // ====== Rutas base de la app ======
        public static readonly string BaseDir = AppContext.BaseDirectory;
        public static readonly string RecDir = Path.Combine(BaseDir, "Recordings");
        public static readonly string ModelsDir = Path.Combine(BaseDir, "models");
        public static readonly string FWModelsDir = Path.Combine(ModelsDir, "faster-whisper");
        // Ruta "fija medio dinámica": usa variables de entorno, NO el usuario literal.
        // Si cambias de versión, edita Python311 -> Python312, etc.
        public const string PreferredExeTemplate =
            @"%LOCALAPPDATA%\Programs\Python\Python311\Scripts\whisper-ctranslate2.exe";

        /// <summary>
        ///  The main entry point for the application.
        /// </summary>
        [STAThread]
        static void Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Directory.CreateDirectory(RecDir);
            Directory.CreateDirectory(FWModelsDir);
            ApplicationConfiguration.Initialize();
            Application.Run(new Recorder());
        }
    }
}