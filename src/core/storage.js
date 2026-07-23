/**
 * Frontera de persistencia y servicios para la interfaz.
 * HostLibrary habla con la API local; createLibrary cae de forma transparente
 * a BrowserLibrary cuando el host no responde durante el arranque.
 */
import { BrowserLibrary } from "./browser-library.js";

const REQUEST_TIMEOUT_MS = 1800;

/** Ejecuta fetch y convierte respuestas de error del host en Error enriquecido. */
async function request(url, options = {}) {
  const response = await fetch(url, options);
  if (response.ok) return response;

  let message = `La solicitud falló (${response.status}).`;
  let code = "request_failed";
  try {
    const payload = await response.json();
    message = payload.error || message;
    code = payload.code || code;
  } catch {
    // El servidor puede responder texto para errores de archivos estáticos.
  }
  const error = new Error(message);
  error.code = code;
  error.status = response.status;
  throw error;
}

/** Exige una respuesta JSON valida despues de aplicar el manejo comun de errores. */
async function requestJson(url, options = {}) {
  const response = await request(url, options);
  const contentType = response.headers.get("content-type") || "";
  if (!contentType.includes("application/json")) throw new Error("El host local no respondió con JSON.");
  return response.json();
}

/** Usa el selector del contenedor WebView2 cuando la app corre como escritorio. */
function requestDesktopFolder(initialPath) {
  const bridge = globalThis.chrome?.webview;
  if (!bridge?.postMessage || !bridge?.addEventListener) return Promise.resolve(null);

  return new Promise((resolve, reject) => {
    const requestId = globalThis.crypto?.randomUUID?.() || `folder-${Date.now()}-${Math.random()}`;
    const timeout = globalThis.setTimeout(() => {
      bridge.removeEventListener("message", handleMessage);
      reject(new Error("El selector de carpetas no respondió."));
    }, 120_000);

    function finish(callback, value) {
      globalThis.clearTimeout(timeout);
      bridge.removeEventListener("message", handleMessage);
      callback(value);
    }

    function handleMessage(event) {
      const payload = event.data;
      if (payload?.type !== "wn-select-folder-result" || payload.requestId !== requestId) return;
      if (payload.error) finish(reject, new Error(payload.error));
      else finish(resolve, { path: String(payload.path || "") });
    }

    bridge.addEventListener("message", handleMessage);
    try {
      bridge.postMessage({
        type: "wn-select-folder",
        requestId,
        initialPath: String(initialPath || ""),
      });
    } catch {
      finish(resolve, null);
    }
  });
}

/** Cliente de la API local que implementa el contrato consumido por main.js. */
export class HostLibrary {
  constructor(status) {
    this.mode = "host";
    this.status = status;
    this.sessionToken = status.sessionToken;
  }

  /** Añade el token efimero requerido por todas las operaciones mutables. */
  mutationHeaders(headers = {}) {
    return { ...headers, "X-WN-Session": this.sessionToken };
  }

  /** Refresca capacidades y rota el token de sesion si el host lo cambio. */
  async refreshStatus() {
    this.status = await requestJson("/api/status");
    this.sessionToken = this.status.sessionToken;
    return this.status;
  }

  /** Consulta resumenes de biblioteca, papelera o una carpeta concreta. */
  listNotes({ scope = "library", folderId = null } = {}) {
    const parameters = new URLSearchParams();
    if (scope === "trash") parameters.set("scope", "trash");
    if (scope !== "trash" && folderId !== null) parameters.set("folder", folderId);
    const query = parameters.size ? `?${parameters}` : "";
    return requestJson(`/api/library${query}`);
  }

  /** Importa al host un paquete WNF ya construido. */
  savePackage(packageBlob) {
    return requestJson("/api/library", {
      method: "POST",
      headers: this.mutationHeaders({ "Content-Type": "application/vnd.whisper-notebook+zip" }),
      body: packageBlob,
    });
  }

  /** Obtiene metadatos, segmentos y transcripcion de una nota. */
  getNote(id) {
    return requestJson(`/api/library/${encodeURIComponent(id)}`);
  }

  /** Descarga como Blob el contenedor WNF completo. */
  async getPackage(id) {
    return (await request(`/api/library/${encodeURIComponent(id)}/file`)).blob();
  }

  /** Descarga el audio y recupera nombre/MIME desde los encabezados HTTP. */
  async getAudio(id) {
    const response = await request(`/api/library/${encodeURIComponent(id)}/audio`);
    const disposition = response.headers.get("content-disposition") || "";
    const encodedName = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
    return {
      blob: await response.blob(),
      fileName: encodedName ? decodeURIComponent(encodedName) : "audio.webm",
      mimeType: response.headers.get("content-type") || "audio/webm",
    };
  }

  /** Devuelve una URL del host apta para streaming y solicitudes Range. */
  async createAudioSource(id) {
    return { url: `/api/library/${encodeURIComponent(id)}/audio`, revoke: false };
  }

  /** Solicita duracion, codec y formato detectados por ffprobe. */
  getMediaInfo(id) {
    return requestJson(`/api/library/${encodeURIComponent(id)}/media`);
  }

  /** Mueve a papelera o elimina definitivamente segun permanent. */
  deleteNote(id, { permanent = false } = {}) {
    return requestJson(`/api/library/${encodeURIComponent(id)}${permanent ? "?permanent=1" : ""}`, {
      method: "DELETE",
      headers: this.mutationHeaders(),
    });
  }

  /** Alias explicito para el borrado recuperable. */
  trashNote(id) {
    return this.deleteNote(id);
  }

  /** Restaura una nota actualmente ubicada en la papelera. */
  restoreNote(id) {
    return requestJson(`/api/library/${encodeURIComponent(id)}`, {
      method: "PUT",
      headers: this.mutationHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ action: "restore" }),
    });
  }

  /** Lista carpetas y conteos mantenidos fuera de los paquetes WNF. */
  listFolders() {
    return requestJson("/api/library-folders");
  }

  /** Crea una carpeta logica en el estado de biblioteca. */
  createFolder(name) {
    return requestJson("/api/library-folders", {
      method: "POST",
      headers: this.mutationHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ name }),
    });
  }

  /** Cambia el nombre de una carpeta logica. */
  renameFolder(id, name) {
    return requestJson(`/api/library-folders/${encodeURIComponent(id)}`, {
      method: "PUT",
      headers: this.mutationHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ name }),
    });
  }

  /** Elimina la carpeta sin eliminar las notas asignadas. */
  deleteFolder(id) {
    return requestJson(`/api/library-folders/${encodeURIComponent(id)}`, {
      method: "DELETE",
      headers: this.mutationHeaders(),
    });
  }

  /** Actualiza solamente la asignacion de carpeta de una nota. */
  moveNote(id, folderId) {
    return requestJson(`/api/library/${encodeURIComponent(id)}`, {
      method: "PUT",
      headers: this.mutationHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ folderId }),
    });
  }

  /** Actualiza contenido editable y organizacion en una sola solicitud. */
  updateNote(id, { title, transcript, folderId }) {
    return requestJson(`/api/library/${encodeURIComponent(id)}`, {
      method: "PUT",
      headers: this.mutationHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ title, transcript, folderId }),
    });
  }

  /** Lee la configuracion saneada por el host. */
  getConfig() {
    return requestJson("/api/config");
  }

  /** Guarda preferencias y refresca las capacidades que dependan de ellas. */
  saveConfig(config) {
    return requestJson("/api/config", {
      method: "PUT",
      headers: this.mutationHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify(config),
    }).then(async (value) => {
      await this.refreshStatus();
      return value;
    });
  }

  /** Reserva una sesion host para guardar o exportar audio mediante streaming. */
  async createPackageSession(descriptor, mode) {
    return requestJson("/api/package-sessions", {
      method: "POST",
      headers: this.mutationHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ descriptor, mode }),
    });
  }

  /** Sube el audio de una sesion y solicita la construccion final del WNF. */
  async finalizePackageSession(sessionId, audioBlob, fileName) {
    return requestJson(`/api/package-sessions/${encodeURIComponent(sessionId)}/audio`, {
      method: "PUT",
      headers: this.mutationHeaders({
        "Content-Type": audioBlob.type || "application/octet-stream",
        "X-WN-Filename": encodeURIComponent(fileName || "audio.webm"),
      }),
      body: audioBlob,
    });
  }

  /** Construye el WNF en el host y lo incorpora a la biblioteca. */
  async saveNote(descriptor, audioBlob) {
    const session = await this.createPackageSession(descriptor, "save");
    const completed = await this.finalizePackageSession(session.id, audioBlob, descriptor.audioName);
    return completed.summary;
  }

  /** Construye un WNF exportable sin incorporarlo a la biblioteca. */
  async createDraftPackage(descriptor, audioBlob) {
    const session = await this.createPackageSession(descriptor, "export");
    return this.finalizePackageSession(session.id, audioBlob, descriptor.audioName);
  }

  /** Describe la descarga directa del paquete; no requiere Object URL. */
  packageDownload(id) {
    return { url: `/api/library/${encodeURIComponent(id)}/file?download=1`, revoke: false };
  }

  /** Describe la descarga directa del audio original. */
  audioDownload(id) {
    return { url: `/api/library/${encodeURIComponent(id)}/audio?download=1`, revoke: false };
  }

  /** Consulta solo metadatos de la credencial, nunca su valor. */
  getOpenAISecretStatus() {
    return requestJson("/api/secrets/openai");
  }

  /** Entrega la API key al almacen seguro y refresca disponibilidad. */
  saveOpenAIKey(apiKey) {
    return requestJson("/api/secrets/openai", {
      method: "PUT",
      headers: this.mutationHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ apiKey }),
    }).then(async (value) => {
      await this.refreshStatus();
      return value;
    });
  }

  /** Elimina la clave persistida y refresca disponibilidad. */
  deleteOpenAIKey() {
    return requestJson("/api/secrets/openai", {
      method: "DELETE",
      headers: this.mutationHeaders(),
    }).then(async (value) => {
      await this.refreshStatus();
      return value;
    });
  }

  /** Solicita al host una comprobacion remota de la credencial vigente. */
  verifyOpenAIKey() {
    return requestJson("/api/secrets/openai/verify", {
      method: "POST",
      headers: this.mutationHeaders(),
    });
  }

  /** Abre el selector del contenedor de escritorio o usa el fallback del host. */
  async selectFolder(initialPath = "") {
    const desktopResult = await requestDesktopFolder(initialPath);
    if (desktopResult) return desktopResult;
    return requestJson("/api/dialog/select-folder", {
      method: "POST",
      headers: this.mutationHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ initialPath }),
    });
  }

  /**
   * Crea un trabajo de transcripcion, sondea su progreso y enlaza AbortSignal
   * con la cancelacion del proceso que corre en el host.
   */
  async transcribe(audioBlob, { provider, model, language, fileName, onProgress, signal }) {
    if (signal?.aborted) throw new DOMException("La transcripción fue cancelada.", "AbortError");
    const created = await requestJson("/api/transcription-jobs", {
      method: "POST",
      headers: this.mutationHeaders({
        "Content-Type": audioBlob.type || "application/octet-stream",
        "X-WN-Provider": provider,
        "X-WN-Model": model,
        "X-WN-Language": language || "auto",
        "X-WN-Filename": encodeURIComponent(fileName || "audio.webm"),
      }),
      body: audioBlob,
      signal,
    });
    const cancel = () => request(`/api/transcription-jobs/${encodeURIComponent(created.id)}`, {
      method: "DELETE",
      headers: this.mutationHeaders(),
    }).catch(() => undefined);
    signal?.addEventListener("abort", cancel, { once: true });
    try {
      if (signal?.aborted) {
        await cancel();
        throw new DOMException("La transcripción fue cancelada.", "AbortError");
      }
      let job = created;
      while (!["completed", "failed", "cancelled"].includes(job.status)) {
        onProgress?.(job);
        await new Promise((resolve) => window.setTimeout(resolve, 450));
        if (signal?.aborted) throw new DOMException("La transcripción fue cancelada.", "AbortError");
        job = await requestJson(`/api/transcription-jobs/${encodeURIComponent(created.id)}`);
      }
      onProgress?.(job);
      if (job.status === "completed") return job.result;
      if (job.status === "cancelled") throw new DOMException("La transcripción fue cancelada.", "AbortError");
      const error = new Error(job.error || "No se pudo completar la transcripción.");
      error.code = job.errorCode || "transcription_failed";
      error.status = job.errorStatus || 422;
      throw error;
    } finally {
      signal?.removeEventListener("abort", cancel);
    }
  }

  /** Crea y sigue un trabajo FFmpeg con el mismo contrato de cancelacion. */
  async convertAudio(audioBlob, { fileName, outputFormat, quality, onProgress, signal }) {
    if (signal?.aborted) throw new DOMException("La conversión fue cancelada.", "AbortError");
    const created = await requestJson("/api/audio-jobs", {
      method: "POST",
      headers: this.mutationHeaders({
        "Content-Type": audioBlob.type || "application/octet-stream",
        "X-WN-Filename": encodeURIComponent(fileName || "audio.bin"),
        "X-WN-Output-Format": outputFormat,
        "X-WN-Quality": quality,
      }),
      body: audioBlob,
      signal,
    });
    const cancel = () => request(`/api/audio-jobs/${encodeURIComponent(created.id)}`, {
      method: "DELETE",
      headers: this.mutationHeaders(),
    }).catch(() => undefined);
    signal?.addEventListener("abort", cancel, { once: true });
    try {
      let job = created;
      while (!["completed", "failed", "cancelled"].includes(job.status)) {
        onProgress?.(job);
        await new Promise((resolve) => window.setTimeout(resolve, 450));
        if (signal?.aborted) throw new DOMException("La conversión fue cancelada.", "AbortError");
        job = await requestJson(`/api/audio-jobs/${encodeURIComponent(created.id)}`);
      }
      onProgress?.(job);
      if (job.status === "completed") return job;
      if (job.status === "cancelled") throw new DOMException("La conversión fue cancelada.", "AbortError");
      const error = new Error(job.error || "No se pudo convertir el audio.");
      error.code = job.errorCode || "audio_conversion_failed";
      throw error;
    } finally {
      signal?.removeEventListener("abort", cancel);
    }
  }

  /** Abre una sesion temporal para recibir audios desde la red local. */
  startLanTransfer() {
    return requestJson("/api/lan-transfer/start", {
      method: "POST",
      headers: this.mutationHeaders(),
    });
  }

  /** Cierra la sesion LAN y deja de aceptar nuevas cargas. */
  stopLanTransfer() {
    return requestJson("/api/lan-transfer", {
      method: "DELETE",
      headers: this.mutationHeaders(),
    });
  }

  /** Consulta direccion, codigo de acceso y archivos recibidos. */
  getLanTransferStatus() {
    return requestJson("/api/lan-transfer");
  }

  /** Lista la bandeja de entrada LAN. */
  listReceivedFiles() {
    return requestJson("/api/lan-transfer/files");
  }

  /** Descarga un recibido y reconstruye su nombre desde Content-Disposition. */
  async getReceivedFile(id) {
    const response = await request(`/api/lan-transfer/files/${encodeURIComponent(id)}/file`);
    const disposition = response.headers.get("content-disposition") || "";
    const encodedName = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
    return {
      blob: await response.blob(),
      fileName: encodedName ? decodeURIComponent(encodedName) : "audio.bin",
    };
  }

  /** Elimina permanentemente un archivo de la bandeja de entrada. */
  deleteReceivedFile(id) {
    return requestJson(`/api/lan-transfer/files/${encodeURIComponent(id)}`, {
      method: "DELETE",
      headers: this.mutationHeaders(),
    });
  }
}

/**
 * Detecta el host con un timeout corto; si no esta disponible, devuelve la
 * implementacion IndexedDB para conservar las funciones basicas de biblioteca.
 */
export async function createLibrary() {
  if (typeof indexedDB === "undefined") throw new Error("Este navegador no ofrece almacenamiento local.");
  let timeout;
  try {
    const controller = new AbortController();
    timeout = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
    const status = await requestJson("/api/status", { signal: controller.signal });
    if (status?.app !== "whisper-notebook") throw new Error("Host incompatible.");
    return new HostLibrary(status);
  } catch {
    return new BrowserLibrary();
  } finally {
    if (timeout) window.clearTimeout(timeout);
  }
}
