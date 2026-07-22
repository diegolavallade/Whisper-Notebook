// Tipos MIME preferidos para MediaRecorder. El navegador elegira el primero
// que soporte para mejorar compatibilidad entre Chromium/Firefox/Safari.
const MIME_CANDIDATES = [
  "audio/webm;codecs=opus",
  "audio/ogg;codecs=opus",
  "audio/mp4",
  "audio/webm",
];

/**
 * Devuelve el primer MIME soportado por el navegador actual.
 * Si MediaRecorder no expone deteccion, se deja que el constructor decida.
 */
function preferredMimeType() {
  if (!window.MediaRecorder?.isTypeSupported) return "";
  return MIME_CANDIDATES.find((type) => MediaRecorder.isTypeSupported(type)) || "";
}

/**
 * Adaptador pequeno alrededor de MediaRecorder + Web Audio API.
 * main.js lo usa para grabar audio real y leer niveles para el canvas.
 */
export class AudioRecorder {
  constructor() {
    // Recursos del navegador que deben liberarse al detener/cancelar.
    this.mediaRecorder = null;
    this.stream = null;
    this.audioContext = null;
    this.analyser = null;
    this.waveform = null;

    // Estado temporal de la captura actual.
    this.chunks = [];
    this.startedAt = 0;
    this.pausedAt = 0;
    this.pausedDuration = 0;
    this.state = "idle";
  }

  /**
   * Tiempo efectivo grabado, descontando pausas.
   */
  get elapsedMs() {
    if (!this.startedAt) return 0;
    const end = this.state === "paused" ? this.pausedAt : performance.now();
    return Math.max(0, end - this.startedAt - this.pausedDuration);
  }

  /**
   * Solicita microfono, crea MediaRecorder y empieza a acumular chunks.
   */
  async start() {
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      throw new Error("La grabación no está disponible en este contexto.");
    }
    if (this.state !== "idle") throw new Error("La grabadora ya está activa.");

    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
    this.chunks = [];
    this.startedAt = performance.now();
    this.pausedDuration = 0;
    this.pausedAt = 0;

    const mimeType = preferredMimeType();
    this.mediaRecorder = new MediaRecorder(this.stream, mimeType ? { mimeType } : undefined);
    this.mediaRecorder.addEventListener("dataavailable", (event) => {
      if (event.data?.size) this.chunks.push(event.data);
    });
    this.setupAnalyser();
    this.mediaRecorder.start(500);
    this.state = "recording";
  }

  /**
   * Conecta el stream de microfono a un AnalyserNode para niveles visuales.
   */
  setupAnalyser() {
    const AudioContext = window.AudioContext || window.webkitAudioContext;
    if (!AudioContext || !this.stream) return;
    this.audioContext = new AudioContext();
    const source = this.audioContext.createMediaStreamSource(this.stream);
    this.analyser = this.audioContext.createAnalyser();
    this.analyser.fftSize = 256;
    this.analyser.smoothingTimeConstant = 0.78;
    this.waveform = new Uint8Array(this.analyser.frequencyBinCount);
    source.connect(this.analyser);
  }

  /**
   * Lee los niveles de frecuencia actuales para que la UI pinte el medidor.
   */
  getLevels() {
    if (!this.analyser || !this.waveform) return null;
    this.analyser.getByteFrequencyData(this.waveform);
    return this.waveform;
  }

  /**
   * Pausa la grabacion activa sin descartar los chunks existentes.
   */
  pause() {
    if (this.state !== "recording") return;
    this.mediaRecorder?.pause();
    this.pausedAt = performance.now();
    this.state = "paused";
  }

  /**
   * Reanuda la grabacion y acumula el tiempo que estuvo en pausa.
   */
  resume() {
    if (this.state !== "paused") return;
    this.mediaRecorder?.resume();
    this.pausedDuration += performance.now() - this.pausedAt;
    this.pausedAt = 0;
    this.state = "recording";
  }

  /**
   * Detiene MediaRecorder y resuelve con el Blob final de audio.
   */
  stop() {
    if (!this.mediaRecorder || !["recording", "paused"].includes(this.state)) {
      return Promise.reject(new Error("No hay una grabación activa."));
    }
    if (this.state === "paused") {
      this.pausedDuration += performance.now() - this.pausedAt;
    }
    const durationMs = Math.round(this.elapsedMs);
    this.state = "stopping";

    return new Promise((resolve, reject) => {
      const recorder = this.mediaRecorder;
      recorder.addEventListener("error", (event) => reject(event.error || new Error("Falló la grabación.")), { once: true });
      recorder.addEventListener("stop", async () => {
        const mimeType = recorder.mimeType || this.chunks[0]?.type || "audio/webm";
        const blob = new Blob(this.chunks, { type: mimeType });
        await this.release();
        this.state = "idle";
        resolve({ blob, durationMs, mimeType });
      }, { once: true });
      recorder.stop();
    });
  }

  /**
   * Cancela una captura en curso y descarta lo grabado.
   */
  async cancel() {
    if (this.mediaRecorder && this.mediaRecorder.state !== "inactive") {
      this.mediaRecorder.stop();
    }
    this.chunks = [];
    await this.release();
    this.state = "idle";
  }

  /**
   * Libera microfono, AudioContext y referencias internas.
   */
  async release() {
    this.stream?.getTracks().forEach((track) => track.stop());
    this.stream = null;
    if (this.audioContext && this.audioContext.state !== "closed") {
      await this.audioContext.close().catch(() => undefined);
    }
    this.audioContext = null;
    this.analyser = null;
    this.waveform = null;
    this.mediaRecorder = null;
  }
}
