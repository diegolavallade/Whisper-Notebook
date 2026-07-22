/** Utilidades puras o de navegador compartidas por la interfaz y el formato WNF. */
const MIME_EXTENSIONS = new Map([
  ["audio/webm", "webm"],
  ["audio/ogg", "ogg"],
  ["audio/wav", "wav"],
  ["audio/x-wav", "wav"],
  ["audio/mpeg", "mp3"],
  ["audio/mp4", "m4a"],
  ["audio/x-m4a", "m4a"],
  ["audio/flac", "flac"],
]);

/** Crea un ID WNF aproximadamente ordenable por tiempo y con 48 bits aleatorios. */
export function createNoteId() {
  const time = Date.now().toString(36).padStart(9, "0");
  const random = new Uint8Array(6);
  crypto.getRandomValues(random);
  const suffix = Array.from(random, (value) => value.toString(16).padStart(2, "0")).join("");
  return `wn_${time}_${suffix}`;
}

/** Produce el titulo localizado que se asigna inicialmente a una captura. */
export function defaultNoteTitle(date = new Date()) {
  const day = new Intl.DateTimeFormat("es-MX", {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(date);
  const time = new Intl.DateTimeFormat("es-MX", {
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
  return `Nota del ${day}, ${time}`;
}

/** Convierte texto libre en un nombre de archivo corto y portable. */
export function safeFileStem(value, fallback = "nota") {
  const normalized = String(value || "")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-zA-Z0-9._-]+/g, "-")
    .replace(/-{2,}/g, "-")
    .replace(/^[._-]+|[._-]+$/g, "")
    .slice(0, 80);
  return normalized || fallback;
}

/** Deduce la extension de audio priorizando un MIME conocido sobre el nombre. */
export function audioExtension(fileName = "", mimeType = "") {
  const cleanMime = String(mimeType).split(";")[0].toLowerCase();
  const fromMime = MIME_EXTENSIONS.get(cleanMime);
  if (fromMime) return fromMime;

  const match = String(fileName).toLowerCase().match(/\.([a-z0-9]{2,5})$/);
  if (match && ["webm", "ogg", "wav", "mp3", "m4a", "mp4", "flac", "mpeg", "mpga"].includes(match[1])) {
    return match[1];
  }
  return "webm";
}

/** Formatea milisegundos como MM:SS o HH:MM:SS. */
export function formatDuration(milliseconds = 0) {
  const totalSeconds = Math.max(0, Math.floor(Number(milliseconds || 0) / 1000));
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  if (hours > 0) {
    return `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
  }
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

/** Presenta bytes con unidades binarias legibles para la interfaz. */
export function formatBytes(bytes = 0) {
  const value = Number(bytes || 0);
  if (!Number.isFinite(value) || value <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const index = Math.min(Math.floor(Math.log(value) / Math.log(1024)), units.length - 1);
  const amount = value / 1024 ** index;
  return `${amount.toFixed(index === 0 || amount >= 10 ? 0 : 1)} ${units[index]}`;
}

/** Formatea una fecha valida con la configuracion regional es-MX. */
export function formatDateTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return "Fecha desconocida";
  return new Intl.DateTimeFormat("es-MX", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

/** Cuenta grupos de caracteres separados por espacios. */
export function countWords(text) {
  const trimmed = String(text || "").trim();
  return trimmed ? trimmed.split(/\s+/u).length : 0;
}

/** Inicia la descarga de un Blob y revoca despues su Object URL temporal. */
export function downloadBlob(blob, fileName) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = fileName;
  anchor.style.display = "none";
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1500);
}

/** Inicia una descarga desde una URL ya servida por el host. */
export function downloadUrl(url, fileName = "") {
  const anchor = document.createElement("a");
  anchor.href = url;
  if (fileName) anchor.download = fileName;
  anchor.style.display = "none";
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
}

/** Lee metadatos con un elemento audio temporal; devuelve 0 si no son legibles. */
export function getAudioDuration(blob) {
  return new Promise((resolve) => {
    const audio = document.createElement("audio");
    const url = URL.createObjectURL(blob);
    const finish = (duration = 0) => {
      URL.revokeObjectURL(url);
      audio.removeAttribute("src");
      resolve(Number.isFinite(duration) ? Math.round(duration * 1000) : 0);
    };
    const timeout = window.setTimeout(() => finish(0), 8000);
    audio.addEventListener("loadedmetadata", () => {
      window.clearTimeout(timeout);
      finish(audio.duration);
    }, { once: true });
    audio.addEventListener("error", () => {
      window.clearTimeout(timeout);
      finish(0);
    }, { once: true });
    audio.preload = "metadata";
    audio.src = url;
  });
}

/** Rechaza rutas absolutas, retrocesos y separadores no validos dentro de ZIP. */
export function isSafeArchivePath(path) {
  if (typeof path !== "string" || !path || path.includes("\\") || path.startsWith("/")) return false;
  const parts = path.split("/");
  return parts.every((part) => part && part !== "." && part !== "..");
}

/** Envuelve texto normalizado en un Blob descargable. */
export function textBlob(text, type = "text/plain;charset=utf-8") {
  return new Blob([String(text || "")], { type });
}
