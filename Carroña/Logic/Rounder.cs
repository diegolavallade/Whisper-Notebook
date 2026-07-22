using System;
using System.Collections.Generic;
using System.Drawing.Drawing2D;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading.Tasks;

namespace WNotebook
{
    public static class Rounder
    {
        public static void ApplyRoundedRegion(Control c, int radius)
        {
            if (c == null) return;
            if (radius <= 0)
            {
                c.Region = null;
                return;
            }

            var w = c.ClientSize.Width;
            var h = c.ClientSize.Height;
            int r = Math.Min(radius, Math.Min(w, h) / 2);

            using (var gp = new GraphicsPath())
            {
                gp.AddArc(0, 0, r * 2, r * 2, 180, 90);
                gp.AddArc(w - r * 2 - 1, 0, r * 2, r * 2, 270, 90);
                gp.AddArc(w - r * 2 - 1, h - r * 2 - 1, r * 2, r * 2, 0, 90);
                gp.AddArc(0, h - r * 2 - 1, r * 2, r * 2, 90, 90);
                gp.CloseFigure();

                // Asignamos la region (dispose de la anterior si existe)
                c.Region?.Dispose();
                c.Region = new Region(gp);
            }
        }
    }

    public partial class Recorder : Form
    {

        // DWM (Windows 11) para esquinas nativas
        [DllImport("dwmapi.dll")]
        private static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int attrValue, int attrSize);
        private const int DWMWA_WINDOW_CORNER_PREFERENCE = 33;
        private enum DWM_WINDOW_CORNER_PREFERENCE { DWMWCP_DEFAULT = 0, DWMWCP_DONOTROUND = 1, DWMWCP_ROUND = 2, DWMWCP_ROUNDSMALL = 3 }

        // Constantes Win32
        private const int WM_NCHITTEST = 0x84;
        private const int HTCLIENT = 1;
        private const int HTCAPTION = 2;
        private const int WM_NCLBUTTONDBLCLK = 0xA3;

        private int cornerRadius = 20;

        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
            TryEnableDwmRoundedCorners();
        }

        protected override void OnResize(EventArgs e)
        {
            base.OnResize(e);
            if (this.WindowState == FormWindowState.Maximized)
                this.Region = null;
            else
                ApplyRoundedCorners(cornerRadius);
        }

        private void ApplyRoundedCorners(int radius)
        {
            if (this.WindowState == FormWindowState.Maximized || radius <= 0)
            {
                this.Region = null;
                return;
            }

            using (GraphicsPath gp = new GraphicsPath())
            {
                int w = this.ClientSize.Width;
                int h = this.ClientSize.Height;
                int r = Math.Min(radius, Math.Min(w, h) / 2);

                gp.AddArc(0, 0, r * 2, r * 2, 180, 90);
                gp.AddArc(w - r * 2 - 1, 0, r * 2, r * 2, 270, 90);
                gp.AddArc(w - r * 2 - 1, h - r * 2 - 1, r * 2, r * 2, 0, 90);
                gp.AddArc(0, h - r * 2 - 1, r * 2, r * 2, 90, 90);
                gp.CloseFigure();

                this.Region?.Dispose();
                this.Region = new Region(gp);
            }
        }

        private void TryEnableDwmRoundedCorners()
        {
            try
            {
                int pref = (int)DWM_WINDOW_CORNER_PREFERENCE.DWMWCP_ROUND;
                DwmSetWindowAttribute(this.Handle, DWMWA_WINDOW_CORNER_PREFERENCE, ref pref, sizeof(int));
            }
            catch { /* fallback: Region usado arriba */ }
        }
    }
}
