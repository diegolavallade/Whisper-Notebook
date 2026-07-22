/**
 * Señales sonoras sintetizadas para confirmar acciones sin cargar archivos.
 * Cada cue es una secuencia de tonos con frecuencia, duracion y desfase.
 */
const CUES = Object.freeze({
  recordStart: [
    { frequency: 520, duration: 0.07, offset: 0 },
    { frequency: 720, duration: 0.09, offset: 0.075 },
  ],
  recordStop: [
    { frequency: 660, duration: 0.08, offset: 0 },
    { frequency: 430, duration: 0.1, offset: 0.085 },
  ],
  pause: [{ frequency: 430, duration: 0.06, offset: 0 }],
  resume: [{ frequency: 620, duration: 0.06, offset: 0 }],
  complete: [
    { frequency: 523.25, duration: 0.12, offset: 0 },
    { frequency: 659.25, duration: 0.12, offset: 0.13 },
    { frequency: 783.99, duration: 0.22, offset: 0.26 },
  ],
  error: [
    { frequency: 260, duration: 0.13, offset: 0 },
    { frequency: 210, duration: 0.18, offset: 0.15 },
  ],
});

/** Gestiona un unico AudioContext reutilizable y el volumen de los avisos. */
export class SoundFeedback {
  constructor() {
    this.enabled = true;
    this.volume = 0.45;
    this.context = null;
  }

  /** Aplica preferencias sin permitir valores de volumen fuera de 0..1. */
  configure({ enabled, volume } = {}) {
    if (typeof enabled === "boolean") this.enabled = enabled;
    if (Number.isFinite(Number(volume))) this.volume = Math.min(1, Math.max(0, Number(volume)));
  }

  /** Crea o reanuda AudioContext despues de una interaccion del usuario. */
  async unlock() {
    if (!this.enabled) return;
    const AudioContext = window.AudioContext || window.webkitAudioContext;
    if (!AudioContext) return;
    if (!this.context) this.context = new AudioContext();
    if (this.context.state === "suspended") await this.context.resume().catch(() => undefined);
  }

  /** Sintetiza en paralelo los tonos definidos para el cue solicitado. */
  async play(name) {
    if (!this.enabled || this.volume <= 0 || !CUES[name]) return;
    await this.unlock();
    if (!this.context || this.context.state !== "running") return;
    const baseTime = this.context.currentTime + 0.015;
    for (const note of CUES[name]) {
      const oscillator = this.context.createOscillator();
      const gain = this.context.createGain();
      const start = baseTime + note.offset;
      const end = start + note.duration;
      oscillator.type = "sine";
      oscillator.frequency.setValueAtTime(note.frequency, start);
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.exponentialRampToValueAtTime(Math.max(0.0001, this.volume * 0.14), start + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, end);
      oscillator.connect(gain);
      gain.connect(this.context.destination);
      oscillator.start(start);
      oscillator.stop(end + 0.02);
    }
  }
}
