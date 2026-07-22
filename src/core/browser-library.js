/**
 * Biblioteca de respaldo para ejecucion sin host local.
 * Guarda paquetes WNF completos en IndexedDB y preferencias ligeras en
 * localStorage, conservando la misma interfaz publica que HostLibrary.
 */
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

/** Abre la base y crea el almacen de notas durante la primera migracion. */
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

/** Ejecuta una operacion IndexedDB y cierra la conexion al terminar. */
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

/** Implementa persistencia local sin capacidades de transcripcion ni FFmpeg. */
export class BrowserLibrary {
  constructor() {
    this.mode = "browser";
    this.status = {
      mode: "browser",
      dataPath: "IndexedDB",
      providers: { local: false, openai: false },
    };
  }

  /** Lista resumenes filtrados por papelera/carpeta sin devolver los blobs WNF. */
  async listNotes({ scope = "library", folderId = null } = {}) {
    const records = (await runTransaction("readonly", (store) => store.getAll())) || [];
    return records
      .filter((record) => scope === "trash" ? Boolean(record.trashedAt) : !record.trashedAt)
      .filter((record) => scope === "trash" || folderId === null || (record.folderId || "") === folderId)
      .map(({ packageBlob, ...record }) => ({ ...record, fileSize: packageBlob?.size || record.fileSize || 0 }))
      .sort((left, right) => String(right.updatedAt).localeCompare(String(left.updatedAt)));
  }

  /** Valida un WNF, conserva organizacion previa y lo inserta o reemplaza. */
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

  /** Recupera el registro IndexedDB completo o falla si ya no existe. */
  async getRecord(id) {
    const record = await runTransaction("readonly", (store) => store.get(id));
    if (!record) throw new Error("La nota no existe en la biblioteca.");
    return record;
  }

  /** Proyecta un registro al contrato de detalle usado por main.js. */
  async getNote(id) {
    const record = await this.getRecord(id);
    return {
      metadata: Object.fromEntries(Object.entries(record).filter(([key]) => !["packageBlob", "transcript"].includes(key))),
      transcript: record.transcript || "",
      segments: [],
    };
  }

  /** Devuelve el paquete WNF original almacenado. */
  async getPackage(id) {
    return (await this.getRecord(id)).packageBlob;
  }

  /** Extrae el audio del paquete WNF bajo demanda. */
  async getAudio(id) {
    return readWnfAudio(await this.getPackage(id));
  }

  /** Crea una URL temporal que el llamador debe revocar. */
  async createAudioSource(id) {
    const audio = await this.getAudio(id);
    return { url: URL.createObjectURL(audio.blob), revoke: true };
  }

  /** Elimina definitivamente una nota del almacen. */
  async deleteNote(id) {
    await runTransaction("readwrite", (store) => store.delete(id));
  }

  /** Marca una nota como enviada a papelera sin alterar su WNF. */
  async trashNote(id) {
    const record = await this.getRecord(id);
    record.trashedAt = new Date().toISOString();
    await runTransaction("readwrite", (store) => store.put(record));
    return { trashed: true, id };
  }

  /** Quita la marca de papelera y devuelve el resumen actualizado. */
  async restoreNote(id) {
    const record = await this.getRecord(id);
    record.trashedAt = null;
    await runTransaction("readwrite", (store) => store.put(record));
    const { packageBlob: ignored, ...summary } = record;
    return summary;
  }

  /** Cambia la asignacion de carpeta en el registro de organizacion. */
  async moveNote(id, folderId) {
    const record = await this.getRecord(id);
    record.folderId = folderId || "";
    await runTransaction("readwrite", (store) => store.put(record));
    const { packageBlob: ignored, ...summary } = record;
    return summary;
  }

  /** Lee carpetas de localStorage y calcula sus conteos con notas activas. */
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

  /** Crea una carpeta con nombre normalizado y unico sin distincion de mayusculas. */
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

  /** Renombra una carpeta existente y persiste solo sus campos estables. */
  async renameFolder(id, name) {
    const folders = await this.listFolders();
    const folder = folders.find((item) => item.id === id);
    if (!folder) throw new Error("La carpeta no existe.");
    folder.name = String(name || "").trim().replace(/\s+/g, " ").slice(0, 80);
    if (!folder.name) throw new Error("Escribe un nombre para la carpeta.");
    localStorage.setItem(FOLDERS_KEY, JSON.stringify(folders.map(({ noteCount, ...item }) => item)));
    return folder;
  }

  /** Elimina la carpeta y mueve sus notas a la raiz logica. */
  async deleteFolder(id) {
    const folders = await this.listFolders();
    localStorage.setItem(FOLDERS_KEY, JSON.stringify(folders.filter((folder) => folder.id !== id).map(({ noteCount, ...item }) => item)));
    const notes = await this.listNotes({ folderId: id });
    await Promise.all(notes.map((note) => this.moveNote(note.id, "")));
  }

  /** Combina preferencias guardadas con valores predeterminados actuales. */
  async getConfig() {
    try {
      const stored = JSON.parse(localStorage.getItem(CONFIG_KEY) || "{}");
      return { ...DEFAULT_CONFIG, ...stored };
    } catch {
      return { ...DEFAULT_CONFIG };
    }
  }

  /** Persiste preferencias compatibles con el modo navegador. */
  async saveConfig(config) {
    const value = { ...DEFAULT_CONFIG, ...config };
    localStorage.setItem(CONFIG_KEY, JSON.stringify(value));
    return value;
  }

  /** Explica de forma estable por que esta capacidad requiere el host. */
  async transcribe() {
    const error = new Error("La transcripción requiere ejecutar run.ps1 y configurar un proveedor.");
    error.code = "host_required";
    throw error;
  }

  /** Explica de forma estable por que FFmpeg no esta disponible en este modo. */
  async convertAudio() {
    const error = new Error("La conversión requiere ejecutar run.ps1 para usar FFmpeg.");
    error.code = "host_required";
    throw error;
  }
}
