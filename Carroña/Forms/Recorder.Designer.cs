using System.Diagnostics;

namespace WNotebook
{
    partial class Recorder
    {
        /// <summary>
        ///  Required designer variable.
        /// </summary>
        private System.ComponentModel.IContainer components = null;

        /// <summary>
        ///  Clean up any resources being used.
        /// </summary>
        /// <param name="disposing">true if managed resources should be disposed; otherwise, false.</param>
        protected override void Dispose(bool disposing)
        {
            if (disposing && (components != null))
            {
                components.Dispose();
            }
            base.Dispose(disposing);
        }

        #region Windows Form Designer generated code

        /// <summary>
        ///  Required method for Designer support - do not modify
        ///  the contents of this method with the code editor.
        /// </summary>
        private void InitializeComponent()
        {
            components = new System.ComponentModel.Container();
            System.ComponentModel.ComponentResourceManager resources = new System.ComponentModel.ComponentResourceManager(typeof(Recorder));
            RecordStop = new Button();
            Transcription = new RichTextBox();
            Model = new ComboBox();
            toolStrip1 = new ToolStrip();
            strip1 = new ToolStripButton();
            toolStripSeparator1 = new ToolStripSeparator();
            strip2 = new ToolStripButton();
            toolStripSeparator2 = new ToolStripSeparator();
            strip3 = new ToolStripButton();
            waveViewer1 = new NAudio.Gui.WaveViewer();
            Recordingtime = new Label();
            PausePlay = new Button();
            Discart = new Button();
            Save1 = new Button();
            uiTimer = new System.Windows.Forms.Timer(components);
            Listen = new Button();
            toolStrip1.SuspendLayout();
            SuspendLayout();
            // 
            // RecordStop
            // 
            RecordStop.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            RecordStop.BackColor = Color.Chocolate;
            RecordStop.BackgroundImageLayout = ImageLayout.Center;
            RecordStop.FlatStyle = FlatStyle.Flat;
            RecordStop.ForeColor = SystemColors.Window;
            RecordStop.Location = new Point(112, 63);
            RecordStop.Name = "RecordStop";
            RecordStop.Size = new Size(75, 75);
            RecordStop.TabIndex = 0;
            RecordStop.Text = "Grabar";
            RecordStop.UseVisualStyleBackColor = false;
            RecordStop.Click += RecordStop_Click;
            // 
            // Transcription
            // 
            Transcription.BackColor = Color.WhiteSmoke;
            Transcription.Font = new Font("Segoe UI", 8.25F, FontStyle.Regular, GraphicsUnit.Point, 0);
            Transcription.Location = new Point(12, 192);
            Transcription.Name = "Transcription";
            Transcription.ReadOnly = true;
            Transcription.Size = new Size(276, 96);
            Transcription.TabIndex = 1;
            Transcription.Text = "";
            // 
            // Model
            // 
            Model.FlatStyle = FlatStyle.Flat;
            Model.FormattingEnabled = true;
            Model.Location = new Point(12, 163);
            Model.Name = "Model";
            Model.Size = new Size(128, 23);
            Model.TabIndex = 2;
            Model.Text = "Select Model";
            Model.SelectionChangeCommitted += Model_SelectionChangeCommitted;
            // 
            // toolStrip1
            // 
            toolStrip1.BackColor = SystemColors.GradientActiveCaption;
            toolStrip1.Items.AddRange(new ToolStripItem[] { strip1, toolStripSeparator1, strip2, toolStripSeparator2, strip3 });
            toolStrip1.Location = new Point(0, 0);
            toolStrip1.Name = "toolStrip1";
            toolStrip1.Size = new Size(300, 25);
            toolStrip1.TabIndex = 3;
            toolStrip1.Text = "toolStrip1";
            // 
            // strip1
            // 
            strip1.BackColor = SystemColors.Window;
            strip1.DisplayStyle = ToolStripItemDisplayStyle.Text;
            strip1.Enabled = false;
            strip1.ForeColor = SystemColors.Window;
            strip1.Image = (Image)resources.GetObject("strip1.Image");
            strip1.ImageTransparentColor = Color.Magenta;
            strip1.Name = "strip1";
            strip1.Size = new Size(57, 22);
            strip1.Text = "Capturar";
            strip1.Click += strip1_Click;
            // 
            // toolStripSeparator1
            // 
            toolStripSeparator1.Name = "toolStripSeparator1";
            toolStripSeparator1.Size = new Size(6, 25);
            // 
            // strip2
            // 
            strip2.DisplayStyle = ToolStripItemDisplayStyle.Text;
            strip2.Image = (Image)resources.GetObject("strip2.Image");
            strip2.ImageTransparentColor = Color.Magenta;
            strip2.Name = "strip2";
            strip2.Size = new Size(63, 22);
            strip2.Text = "Biblioteca";
            strip2.Click += strip2_Click;
            // 
            // toolStripSeparator2
            // 
            toolStripSeparator2.Name = "toolStripSeparator2";
            toolStripSeparator2.Size = new Size(6, 25);
            // 
            // strip3
            // 
            strip3.DisplayStyle = ToolStripItemDisplayStyle.Text;
            strip3.Image = (Image)resources.GetObject("strip3.Image");
            strip3.ImageTransparentColor = Color.Magenta;
            strip3.Name = "strip3";
            strip3.Size = new Size(87, 22);
            strip3.Text = "Configuracion";
            // 
            // waveViewer1
            // 
            waveViewer1.BackColor = SystemColors.ActiveCaptionText;
            waveViewer1.Location = new Point(12, 28);
            waveViewer1.Name = "waveViewer1";
            waveViewer1.SamplesPerPixel = 128;
            waveViewer1.Size = new Size(276, 28);
            waveViewer1.StartPosition = 0L;
            waveViewer1.TabIndex = 4;
            waveViewer1.WaveStream = null;
            // 
            // Recordingtime
            // 
            Recordingtime.AutoSize = true;
            Recordingtime.Location = new Point(133, 141);
            Recordingtime.Name = "Recordingtime";
            Recordingtime.Size = new Size(34, 15);
            Recordingtime.TabIndex = 5;
            Recordingtime.Text = "00:00";
            // 
            // PausePlay
            // 
            PausePlay.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            PausePlay.BackColor = SystemColors.ActiveCaption;
            PausePlay.BackgroundImageLayout = ImageLayout.Center;
            PausePlay.FlatStyle = FlatStyle.Flat;
            PausePlay.ForeColor = SystemColors.Window;
            PausePlay.Location = new Point(56, 75);
            PausePlay.Name = "PausePlay";
            PausePlay.Size = new Size(50, 50);
            PausePlay.TabIndex = 6;
            PausePlay.Text = "Pause";
            PausePlay.UseVisualStyleBackColor = false;
            PausePlay.Visible = false;
            PausePlay.Click += PausePlay_Click;
            // 
            // Discart
            // 
            Discart.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            Discart.BackColor = Color.IndianRed;
            Discart.BackgroundImageLayout = ImageLayout.Center;
            Discart.FlatStyle = FlatStyle.Flat;
            Discart.ForeColor = SystemColors.Window;
            Discart.Location = new Point(193, 75);
            Discart.Name = "Discart";
            Discart.Size = new Size(50, 50);
            Discart.TabIndex = 7;
            Discart.Text = "Abort";
            Discart.UseVisualStyleBackColor = false;
            Discart.Visible = false;
            Discart.Click += Discart_Click;
            // 
            // Save1
            // 
            Save1.BackColor = Color.Peru;
            Save1.FlatStyle = FlatStyle.Popup;
            Save1.ForeColor = SystemColors.Window;
            Save1.Location = new Point(159, 162);
            Save1.Name = "Save1";
            Save1.Size = new Size(129, 23);
            Save1.TabIndex = 8;
            Save1.Text = "Guardar en Biblioteca";
            Save1.UseVisualStyleBackColor = false;
            Save1.Click += Save1_Click;
            // 
            // uiTimer
            // 
            uiTimer.Tick += UiTimer_Tick;
            // 
            // Listen
            // 
            Listen.Location = new Point(266, 265);
            Listen.Name = "Listen";
            Listen.Size = new Size(22, 23);
            Listen.TabIndex = 9;
            Listen.Text = "▶";
            Listen.UseVisualStyleBackColor = true;
            Listen.Click += Listen_Click;
            // 
            // Recorder
            // 
            AutoScaleDimensions = new SizeF(7F, 15F);
            AutoScaleMode = AutoScaleMode.Font;
            AutoSizeMode = AutoSizeMode.GrowAndShrink;
            ClientSize = new Size(300, 300);
            ControlBox = false;
            Controls.Add(Listen);
            Controls.Add(Save1);
            Controls.Add(Discart);
            Controls.Add(PausePlay);
            Controls.Add(Recordingtime);
            Controls.Add(waveViewer1);
            Controls.Add(toolStrip1);
            Controls.Add(Model);
            Controls.Add(Transcription);
            Controls.Add(RecordStop);
            FormBorderStyle = FormBorderStyle.None;
            Name = "Recorder";
            StartPosition = FormStartPosition.CenterParent;
            Text = "WNotebook";
            Load += Recorder_Load;
            toolStrip1.ResumeLayout(false);
            toolStrip1.PerformLayout();
            ResumeLayout(false);
            PerformLayout();
        }

        #endregion

        private Button RecordStop;
        private RichTextBox Transcription;
        private ComboBox Model;
        private ToolStrip toolStrip1;
        private ToolStripSeparator toolStripSeparator1;
        private NAudio.Gui.WaveViewer waveViewer1;
        private Label Recordingtime;
        private Button PausePlay;
        private Button Discart;
        private Button Save1;
        private ToolStripButton strip1;
        private ToolStripButton strip2;
        private ToolStripButton strip3;
        private ToolStripSeparator toolStripSeparator2;
        private System.Windows.Forms.Timer uiTimer;
        private Button Listen;
    }
}
