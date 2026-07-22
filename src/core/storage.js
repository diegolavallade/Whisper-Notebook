import { BrowserLibrary } from "./browser-library.js";

const REQUEST_TIMEOUT_MS = 1800;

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

async function requestJson(url, options = {}) {
  const response = await request(url, options);
  const contentType = response.headers.get("content-type") || "";
  if (!contentType.includes("application/json")) throw new Error("El host local no respondió con JSON.");
  return response.json();
}

export class HostLibrary {
  constructor(status) {
    this.mode = "host";
    this.status = status;
    this.sessionToken = status.sessionToken;
  }

  mutationHeaders(headers = {}) {
    return { ...headers, "X-WN-Session": this.sessionToken };
  }

  async refreshStatus() {
    this.status = await requestJson("/api/status");
    this.sessionToken = this.status.sessionToken;
    return this.status;
  }

  listNotes({ scope = "library", folderId = null } = {}) {
    const parameters = new URLSearchParams();
    if (scope === "trash") parameters.set("scope", "trash");
    if (scope !== "trash" && folderId !== null) parameters.set("folder", folderId);
    const query = parameters.size ? `?${parameters}` : "";
    return requestJson(`/api/library${query}`);
  }

  savePackage(packageBlob) {
    return requestJson("/api/library", {
      method: "POST",
      headers: this.mutationHeaders({ "Content-Type": "application/vnd.whisper-notebook+zip" }),
      body: packageBlob,
    });
  }

  getNote(id) {
    return requestJson(`/api/library/${encodeURIComponent(id)}`);
  }

  async getPackage(id) {
    return (await request(`/api/library/${encodeURIComponent(id)}/file`)).blob();
  }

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

  async createAudioSource(id) {
    return { url: `/api/library/${encodeURIComponent(id)}/audio`, revoke: false };
  }

  getMediaInfo(id) {
    return requestJson(`/api/library/${encodeURIComponent(id)}/media`);
  }

  deleteNote(id, { permanent = false } = {}) {
    return requestJson(`/api/library/${encodeURIComponent(id)}${permanent ? "?permanent=1" : ""}`, {
      method: "DELETE",
      headers: this.mutationHeaders(),
    });
  }

  trashNote(id) {
    return this.deleteNote(id);
  }

  restoreNote(id) {
    return requestJson(`/api/library/${encodeURIComponent(id)}`, {
      method: "PUT",
      headers: this.mutationHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ action: "restore" }),
    });
  }

  listFolders() {
    return requestJson("/api/library-folders");
  }

  createFolder(name) {
    return requestJson("/api/library-folders", {
      method: "POST",
      headers: this.mutationHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ name }),
    });
  }

  renameFolder(id, name) {
    return requestJson(`/api/library-folders/${encodeURIComponent(id)}`, {
      method: "PUT",
      headers: this.mutationHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ name }),
    });
  }

  deleteFolder(id) {
    return requestJson(`/api/library-folders/${encodeURIComponent(id)}`, {
      method: "DELETE",
      headers: this.mutationHeaders(),
    });
  }

  moveNote(id, folderId) {
    return requestJson(`/api/library/${encodeURIComponent(id)}`, {
      method: "PUT",
      headers: this.mutationHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ folderId }),
    });
  }

  updateNote(id, { title, transcript, folderId }) {
    return requestJson(`/api/library/${encodeURIComponent(id)}`, {
      method: "PUT",
      headers: this.mutationHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ title, transcript, folderId }),
    });
  }

  getConfig() {
    return requestJson("/api/config");
  }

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

  async createPackageSession(descriptor, mode) {
    return requestJson("/api/package-sessions", {
      method: "POST",
      headers: this.mutationHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ descriptor, mode }),
    });
  }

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

  async saveNote(descriptor, audioBlob) {
    const session = await this.createPackageSession(descriptor, "save");
    const completed = await this.finalizePackageSession(session.id, audioBlob, descriptor.audioName);
    return completed.summary;
  }

  async createDraftPackage(descriptor, audioBlob) {
    const session = await this.createPackageSession(descriptor, "export");
    return this.finalizePackageSession(session.id, audioBlob, descriptor.audioName);
  }

  packageDownload(id) {
    return { url: `/api/library/${encodeURIComponent(id)}/file?download=1`, revoke: false };
  }

  audioDownload(id) {
    return { url: `/api/library/${encodeURIComponent(id)}/audio?download=1`, revoke: false };
  }

  getOpenAISecretStatus() {
    return requestJson("/api/secrets/openai");
  }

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

  deleteOpenAIKey() {
    return requestJson("/api/secrets/openai", {
      method: "DELETE",
      headers: this.mutationHeaders(),
    }).then(async (value) => {
      await this.refreshStatus();
      return value;
    });
  }

  verifyOpenAIKey() {
    return requestJson("/api/secrets/openai/verify", {
      method: "POST",
      headers: this.mutationHeaders(),
    });
  }

  selectFolder(initialPath = "") {
    return requestJson("/api/dialog/select-folder", {
      method: "POST",
      headers: this.mutationHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ initialPath }),
    });
  }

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

  startLanTransfer() {
    return requestJson("/api/lan-transfer/start", {
      method: "POST",
      headers: this.mutationHeaders(),
    });
  }

  stopLanTransfer() {
    return requestJson("/api/lan-transfer", {
      method: "DELETE",
      headers: this.mutationHeaders(),
    });
  }

  getLanTransferStatus() {
    return requestJson("/api/lan-transfer");
  }

  listReceivedFiles() {
    return requestJson("/api/lan-transfer/files");
  }

  async getReceivedFile(id) {
    const response = await request(`/api/lan-transfer/files/${encodeURIComponent(id)}/file`);
    const disposition = response.headers.get("content-disposition") || "";
    const encodedName = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
    return {
      blob: await response.blob(),
      fileName: encodedName ? decodeURIComponent(encodedName) : "audio.bin",
    };
  }

  deleteReceivedFile(id) {
    return requestJson(`/api/lan-transfer/files/${encodeURIComponent(id)}`, {
      method: "DELETE",
      headers: this.mutationHeaders(),
    });
  }
}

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
