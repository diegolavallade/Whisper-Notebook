import { readWnfAudio, readWnfPackage } from "./wnf.js";

const DATABASE_NAME = "whisper-notebook-library";
const DATABASE_VERSION = 1;
const STORE_NAME = "notes";
const CONFIG_KEY = "whisper-notebook-config-v1";
const FOLDERS_KEY = "whisper-notebook-folders-v1";

const DEFAULT_CONFIG = Object.freeze({
  provider: "manual",
  language: "auto",
  localModel: "tiny",
  whisperCppModel: "",
  localDevice: "auto",
  computeType: "int8",
  openaiModel: "gpt-4o-mini-transcribe",
  openAfterSave: true,
  confirmDelete: true,
  trashEnabled: true,
  libraryView: "list",
  notificationHistoryEnabled: true,
  soundsEnabled: true,
  soundVolume: 0.45,
  libraryPath: "",
  modelPaths: [],
});

function openDatabase() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DATABASE_NAME, DATABASE_VERSION);
    request.addEventListener("upgradeneeded", () => {
      const database = request.result;
      if (!database.objectStoreNames.contains(STORE_NAME)) {
        const store = database.createObjectStore(STORE_NAME, { keyPath: "id" });
        store.createIndex("updatedAt", "updatedAt");
      }
    });
    request.addEventListener("success", () => resolve(request.result));
    request.addEventListener("error", () => reject(request.error || new Error("No se pudo abrir IndexedDB.")));
  });
}

async function runTransaction(mode, operation) {
  const database = await openDatabase();
  try {
    return await new Promise((resolve, reject) => {
      const transaction = database.transaction(STORE_NAME, mode);
      const store = transaction.objectStore(STORE_NAME);
      let result;
      try {
        result = operation(store);
      } catch (error) {
        reject(error);
        return;
      }
      transaction.addEventListener("complete", () => resolve(result?.result));
      transaction.addEventListener("abort", () => reject(transaction.error || new Error("La operación fue cancelada.")));
      transaction.addEventListener("error", () => reject(transaction.error || new Error("Falló IndexedDB.")));
    });
  } finally {
    database.close();
  }
}

export class BrowserLibrary {
  constructor() {
    this.mode = "browser";
    this.status = {
      mode: "browser",
      dataPath: "IndexedDB",
      providers: { local: false, openai: false },
    };
  }

  async listNotes({ scope = "library", folderId = null } = {}) {
    const records = (await runTransaction("readonly", (store) => store.getAll())) || [];
    return records
      .filter((record) => scope === "trash" ? Boolean(record.trashedAt) : !record.trashedAt)
      .filter((record) => scope === "trash" || folderId === null || (record.folderId || "") === folderId)
      .map(({ packageBlob, ...record }) => ({ ...record, fileSize: packageBlob?.size || record.fileSize || 0 }))
      .sort((left, right) => String(right.updatedAt).localeCompare(String(left.updatedAt)));
  }

  async savePackage(packageBlob) {
    const parsed = await readWnfPackage(packageBlob);
    const existing = await this.getRecord(parsed.metadata.id).catch(() => null);
    const record = {
      id: parsed.metadata.id,
      ...parsed.metadata,
      transcript: parsed.transcript,
      fileSize: packageBlob.size,
      packageBlob,
      folderId: existing?.folderId || "",
      trashedAt: existing?.trashedAt || null,
    };
    await runTransaction("readwrite", (store) => store.put(record));
    const { packageBlob: ignored, ...summary } = record;
    return summary;
  }

  async getRecord(id) {
    const record = await runTransaction("readonly", (store) => store.get(id));
    if (!record) throw new Error("La nota no existe en la biblioteca.");
    return record;
  }

  async getNote(id) {
    const record = await this.getRecord(id);
    return {
      metadata: Object.fromEntries(Object.entries(record).filter(([key]) => !["packageBlob", "transcript"].includes(key))),
      transcript: record.transcript || "",
      segments: [],
    };
  }

  async getPackage(id) {
    return (await this.getRecord(id)).packageBlob;
  }

  async getAudio(id) {
    return readWnfAudio(await this.getPackage(id));
  }

  async createAudioSource(id) {
    const audio = await this.getAudio(id);
    return { url: URL.createObjectURL(audio.blob), revoke: true };
  }

  async deleteNote(id) {
    await runTransaction("readwrite", (store) => store.delete(id));
  }

  async trashNote(id) {
    const record = await this.getRecord(id);
    record.trashedAt = new Date().toISOString();
    await runTransaction("readwrite", (store) => store.put(record));
    return { trashed: true, id };
  }

  async restoreNote(id) {
    const record = await this.getRecord(id);
    record.trashedAt = null;
    await runTransaction("readwrite", (store) => store.put(record));
    const { packageBlob: ignored, ...summary } = record;
    return summary;
  }

  async moveNote(id, folderId) {
    const record = await this.getRecord(id);
    record.folderId = folderId || "";
    await runTransaction("readwrite", (store) => store.put(record));
    const { packageBlob: ignored, ...summary } = record;
    return summary;
  }

  async listFolders() {
    let folders = [];
    try {
      folders = JSON.parse(localStorage.getItem(FOLDERS_KEY) || "[]");
    } catch {
      folders = [];
    }
    const notes = await this.listNotes();
    return folders.map((folder) => ({
      ...folder,
      noteCount: notes.filter((note) => note.folderId === folder.id).length,
    }));
  }

  async createFolder(name) {
    const cleanName = String(name || "").trim().replace(/\s+/g, " ").slice(0, 80);
    if (!cleanName) throw new Error("Escribe un nombre para la carpeta.");
    const folders = await this.listFolders();
    if (folders.some((folder) => folder.name.toLocaleLowerCase("es") === cleanName.toLocaleLowerCase("es"))) {
      throw new Error("Ya existe una carpeta con ese nombre.");
    }
    const folder = { id: `fld_${crypto.randomUUID().replaceAll("-", "").slice(0, 12)}`, name: cleanName, createdAt: new Date().toISOString() };
    localStorage.setItem(FOLDERS_KEY, JSON.stringify([...folders.map(({ noteCount, ...item }) => item), folder]));
    return { ...folder, noteCount: 0 };
  }

  async renameFolder(id, name) {
    const folders = await this.listFolders();
    const folder = folders.find((item) => item.id === id);
    if (!folder) throw new Error("La carpeta no existe.");
    folder.name = String(name || "").trim().replace(/\s+/g, " ").slice(0, 80);
    if (!folder.name) throw new Error("Escribe un nombre para la carpeta.");
    localStorage.setItem(FOLDERS_KEY, JSON.stringify(folders.map(({ noteCount, ...item }) => item)));
    return folder;
  }

  async deleteFolder(id) {
    const folders = await this.listFolders();
    localStorage.setItem(FOLDERS_KEY, JSON.stringify(folders.filter((folder) => folder.id !== id).map(({ noteCount, ...item }) => item)));
    const notes = await this.listNotes({ folderId: id });
    await Promise.all(notes.map((note) => this.moveNote(note.id, "")));
  }

  async getConfig() {
    try {
      const stored = JSON.parse(localStorage.getItem(CONFIG_KEY) || "{}");
      return { ...DEFAULT_CONFIG, ...stored };
    } catch {
      return { ...DEFAULT_CONFIG };
    }
  }

  async saveConfig(config) {
    const value = { ...DEFAULT_CONFIG, ...config };
    localStorage.setItem(CONFIG_KEY, JSON.stringify(value));
    return value;
  }

  async transcribe() {
    const error = new Error("La transcripción requiere ejecutar run.ps1 y configurar un proveedor.");
    error.code = "host_required";
    throw error;
  }

  async convertAudio() {
    const error = new Error("La conversión requiere ejecutar run.ps1 para usar FFmpeg.");
    error.code = "host_required";
    throw error;
  }
}
