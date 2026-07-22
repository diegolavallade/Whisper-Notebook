using System.Diagnostics;
using static System.Windows.Forms.AxHost;

namespace WNotebook
{
    public partial class Recorder : Form
    {

        public Recorder()
        {
            InitializeComponent();
            this.FormBorderStyle = FormBorderStyle.None;
            this.DoubleBuffered = true;
            ApplyRoundedCorners(cornerRadius);
            stopwatch = new Stopwatch();
            Model.DataSource = Directory.Exists(Program.FWModelsDir) ? Directory.GetDirectories(Program.FWModelsDir).Select(d => Path.GetFileName(d)).ToList() : new List<string>();

        }
        protected override void WndProc(ref Message m)
        {
            const int WM_NCHITTEST = 0x84;
            const int HTCLIENT = 1;
            const int HTCAPTION = 2;
            const int WM_NCLBUTTONDBLCLK = 0xA3;

            // Primero manejamos el hit-test para convertir zonas "cliente vacías" en HTCAPTION (arrastre)
            if (m.Msg == WM_NCHITTEST)
            {
                base.WndProc(ref m);
                if ((int)m.Result == HTCLIENT)
                {
                    m.Result = (IntPtr)HTCAPTION;
                }
                return;
            }

            // Interceptamos el doble clic en la zona no-cliente (barra de título simulada)
            if (m.Msg == WM_NCLBUTTONDBLCLK)
            {
                int hit = m.WParam.ToInt32(); // hit-test value
                if (hit == HTCAPTION)
                {
                    this.Close();          // <-- aquí cerramos en lugar de maximizar
                    m.Result = IntPtr.Zero; // evitamos la acción por defecto
                    return;
                }
            }

            base.WndProc(ref m);
        }


        private void Recorder_Load(object sender, EventArgs e)
        {
            Rounder.ApplyRoundedRegion(RecordStop, 12);
            Rounder.ApplyRoundedRegion(PausePlay, 12);
            Rounder.ApplyRoundedRegion(Discart, 12);
            Rounder.ApplyRoundedRegion(Transcription, 12);
            Rounder.ApplyRoundedRegion(Model, 12);
            Rounder.ApplyRoundedRegion(Save1, 12);
            Rounder.ApplyRoundedRegion(waveViewer1, 12);
            Rounder.ApplyRoundedRegion(Listen, 12);
        }

        private void strip1_Click(object sender, EventArgs e)
        {

        }

        private void strip2_Click(object sender, EventArgs e)
        {

        }

        private void RecordStop_Click(object sender, EventArgs e)
        {
            if (!recording && !recorded)
            {
                StartRecording();
            }
            else if (recording)
            {
                StopRecording();
                Transcript(Model.Text);
            }
            else if (!recording && recorded)
            {
                StartRecording();
            }
        }

        private void PausePlay_Click(object sender, EventArgs e)
        {
            if (!rec.IsRecording)
            {
                MessageBox.Show("No hay grabación en curso.");
            }
            if (rec.IsPaused)
            {
                rec.Resume();
                PausePlay.Text = "Pause";
                // Reanudar
                stopwatch.Start();
            }
            else
            {
                rec.Pause();
                PausePlay.Text = "Play";
                // Pausar sin resetear
                stopwatch.Stop();
            }
        }

        private void Discart_Click(object sender, EventArgs e)
        {
            StopAndDiscard();
        }
        private void Save1_Click(object sender, EventArgs e)
        {

        }
        private void UiTimer_Tick(object sender, EventArgs e)
        {
            TimeSpan ts = stopwatch.Elapsed;
            string texto;
            if (ts.Hours > 0)
                texto = string.Format("{0:D2}:{1:D2}:{2:D2}", ts.Hours, ts.Minutes, ts.Seconds);
            else
                texto = string.Format("{0:D2}:{1:D2}", ts.Minutes, ts.Seconds);

            Recordingtime.Text = texto;
        }

        private void Model_SelectionChangeCommitted(object sender, EventArgs e)
        {
            Transcript(Model.Text);
        }

        private void Listen_Click(object sender, EventArgs e)
        {

        }
    }
}
