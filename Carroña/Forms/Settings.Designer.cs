using NAudio.Gui;
using System.Windows.Forms;
using Vosk;
using static System.Runtime.InteropServices.JavaScript.JSType;

namespace WNotebook.Forms
{
    partial class Settings
    {
        /// <summary>
        /// Required designer variable.
        /// </summary>
        private System.ComponentModel.IContainer components = null;

        /// <summary>
        /// Clean up any resources being used.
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
        /// Required method for Designer support - do not modify
        /// the contents of this method with the code editor.
        /// </summary>
        private void InitializeComponent()
        {
            System.ComponentModel.ComponentResourceManager resources = new System.ComponentModel.ComponentResourceManager(typeof(Settings));
            toolStrip1 = new ToolStrip();
            strip1 = new ToolStripButton();
            toolStripSeparator1 = new ToolStripSeparator();
            strip2 = new ToolStripButton();
            toolStripSeparator2 = new ToolStripSeparator();
            strip3 = new ToolStripButton();
            toolStrip1.SuspendLayout();
            SuspendLayout();
            // 
            // toolStrip1
            // 
            toolStrip1.BackColor = SystemColors.GradientActiveCaption;
            toolStrip1.Items.AddRange(new ToolStripItem[] { strip1, toolStripSeparator1, strip2, toolStripSeparator2, strip3 });
            toolStrip1.Location = new Point(0, 0);
            toolStrip1.Name = "toolStrip1";
            toolStrip1.Size = new Size(300, 25);
            toolStrip1.TabIndex = 4;
            toolStrip1.Text = "toolStrip1";
            // 
            // strip1
            // 
            strip1.BackColor = Color.Transparent;
            strip1.DisplayStyle = ToolStripItemDisplayStyle.Text;
            strip1.Image = (Image)resources.GetObject("strip1.Image");
            strip1.ImageTransparentColor = Color.Magenta;
            strip1.Name = "strip1";
            strip1.Size = new Size(57, 22);
            strip1.Text = "Capturar";
            // 
            // toolStripSeparator1
            // 
            toolStripSeparator1.Name = "toolStripSeparator1";
            toolStripSeparator1.Size = new Size(6, 25);
            // 
            // strip2
            // 
            strip2.BackColor = Color.Transparent;
            strip2.DisplayStyle = ToolStripItemDisplayStyle.Text;
            strip2.Image = (Image)resources.GetObject("strip2.Image");
            strip2.ImageTransparentColor = Color.Magenta;
            strip2.Name = "strip2";
            strip2.Size = new Size(63, 22);
            strip2.Text = "Biblioteca";
            // 
            // toolStripSeparator2
            // 
            toolStripSeparator2.Name = "toolStripSeparator2";
            toolStripSeparator2.Size = new Size(6, 25);
            // 
            // strip3
            // 
            strip3.BackColor = SystemColors.Window;
            strip3.DisplayStyle = ToolStripItemDisplayStyle.Text;
            strip3.Enabled = false;
            strip3.Image = (Image)resources.GetObject("strip3.Image");
            strip3.ImageTransparentColor = Color.Magenta;
            strip3.Name = "strip3";
            strip3.Size = new Size(87, 22);
            strip3.Text = "Configuracion";
            // 
            // Settings
            // 
            AutoScaleDimensions = new SizeF(7F, 15F);
            AutoScaleMode = AutoScaleMode.Font;
            AutoSizeMode = AutoSizeMode.GrowAndShrink;
            ClientSize = new Size(300, 300);
            ControlBox = false;
            Controls.Add(toolStrip1);
            FormBorderStyle = FormBorderStyle.None;
            Name = "Settings";
            StartPosition = FormStartPosition.CenterParent;
            Text = "WNotebook";
            toolStrip1.ResumeLayout(false);
            toolStrip1.PerformLayout();
            ResumeLayout(false);
            PerformLayout();
        }

        #endregion

        private ToolStrip toolStrip1;
        private ToolStripButton strip1;
        private ToolStripSeparator toolStripSeparator1;
        private ToolStripButton strip2;
        private ToolStripSeparator toolStripSeparator2;
        private ToolStripButton strip3;
    }
}