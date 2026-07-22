/**
 * Lector y escritor WNF para el modo puramente navegador.
 * El host Python implementa el mismo contrato con streaming y limites mayores.
 */
import JSZip from "jszip";
import { audioExtension, countWords, isSafeArchivePath, safeFileStem } from "./utils.js";

export const WNF_MIME = "application/vnd.whisper-notebook+zip";
export const WNF_FORMAT = "whisper-notebook-file";
export const WNF_VERSION = 1;
export const MAX_WNF_BYTES = 1024 * 1024 * 1024;

/** Error de validacion con codigo estable para mostrar o probar la causa. */
export class WnfError extends Error {
  constructor(message, code = "invalid_wnf") {
    super(message);
    this.name = "WnfError";
    this.code = code;
  }
}

/** Exige un objeto JSON no nulo y no compuesto por una lista. */
function requireObject(value, label) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new WnfError(`${label} no tiene una estructura válida.`);
  }
  return value;
}

/** Lee y parsea una entrada JSON aplicando ruta segura y limite defensivo. */
async function readJson(zip, path, label, maxLength = 1024 * 1024) {
  if (!isSafeArchivePath(path)) throw new WnfError(`La ruta de ${label} no es segura.`);
  const entry = zip.file(path);
  if (!entry) throw new WnfError(`Falta ${label} en el archivo.`);
  const content = await entry.async("string");
  if (content.length > maxLength) throw new WnfError(`${label} supera el tamaño permitido.`);
  try {
    return JSON.parse(content);
  } catch {
    throw new WnfError(`${label} contiene JSON inválido.`);
  }
}

/** Valida identidad, version, ID y rutas declaradas por manifest.json. */
function validateManifest(manifest) {
  requireObject(manifest, "manifest.json");
  if (manifest.format !== WNF_FORMAT) throw new WnfError("El archivo no es una nota de Whisper Notebook.");
  if (manifest.version !== WNF_VERSION) {
    throw new WnfError(`La versión WNF ${manifest.version ?? "desconocida"} no es compatible.`, "unsupported_version");
  }
  if (typeof manifest.id !== "string" || !/^wn_[a-z0-9]+_[a-f0-9]{12}$/i.test(manifest.id)) {
    throw new WnfError("El identificador de la nota no es válido.");
  }
  requireObject(manifest.entries, "entries");
  for (const key of ["metadata", "audio", "transcript", "segments"]) {
    if (!isSafeArchivePath(manifest.entries[key])) throw new WnfError(`La entrada ${key} no es válida.`);
  }
}

/**
 * Crea un paquete WNF v1 autocontenido; el audio usa STORE porque normalmente
 * ya esta comprimido y el resto de entradas usa DEFLATE.
 */
export async function createWnfPackage({
  id,
  title,
  createdAt,
  updatedAt = new Date().toISOString(),
  audioBlob,
  audioName,
  durationMs = 0,
  transcript = "",
  segments = [],
  language = "auto",
  provider = "manual",
  model = "manual",
  sourceType = "imported",
  tags = [],
}) {
  if (!(audioBlob instanceof Blob) || audioBlob.size === 0) {
    throw new WnfError("Se necesita un archivo de audio para crear la nota.", "missing_audio");
  }

  const now = new Date().toISOString();
  const normalizedCreatedAt = createdAt || now;
  const extension = audioExtension(audioName, audioBlob.type);
  const audioPath = `audio/original.${extension}`;
  const normalizedTitle = String(title || "Nota sin título").trim().slice(0, 120) || "Nota sin título";
  const normalizedTranscript = String(transcript || "");
  const normalizedSegments = Array.isArray(segments) ? segments : [];
  const mimeType = audioBlob.type.split(";")[0] || `audio/${extension}`;

  const manifest = {
    format: WNF_FORMAT,
    mimeType: WNF_MIME,
    version: WNF_VERSION,
    id,
    createdAt: normalizedCreatedAt,
    entries: {
      metadata: "metadata.json",
      audio: audioPath,
      transcript: "transcript/transcript.txt",
      segments: "transcript/segments.json",
    },
  };

  const metadata = {
    schemaVersion: WNF_VERSION,
    id,
    title: normalizedTitle,
    createdAt: normalizedCreatedAt,
    updatedAt,
    durationMs: Math.max(0, Math.round(Number(durationMs) || 0)),
    language: language || "auto",
    tags: Array.isArray(tags) ? tags.slice(0, 32).map(String) : [],
    source: {
      type: sourceType === "recorded" ? "recorded" : "imported",
      originalName: String(audioName || `audio.${extension}`).slice(0, 255),
    },
    audio: {
      entry: audioPath,
      mimeType,
      extension,
      bytes: audioBlob.size,
    },
    transcription: {
      entry: manifest.entries.transcript,
      segmentsEntry: manifest.entries.segments,
      provider: provider || "manual",
      model: model || "manual",
      status: normalizedTranscript.trim() ? "complete" : "pending",
      wordCount: countWords(normalizedTranscript),
    },
  };

  const zip = new JSZip();
  zip.file("manifest.json", JSON.stringify(manifest, null, 2));
  zip.file(manifest.entries.metadata, JSON.stringify(metadata, null, 2));
  zip.file(manifest.entries.transcript, normalizedTranscript);
  zip.file(manifest.entries.segments, JSON.stringify(normalizedSegments, null, 2));
  zip.file(audioPath, await audioBlob.arrayBuffer(), { binary: true, compression: "STORE" });

  const blob = await zip.generateAsync({
    type: "blob",
    mimeType: WNF_MIME,
    compression: "DEFLATE",
    compressionOptions: { level: 6 },
    platform: "DOS",
  });

  return {
    blob,
    manifest,
    metadata,
    fileName: `${safeFileStem(normalizedTitle)}-${id}.wnf`,
  };
}

/** Valida y lee un WNF; el audio solo se materializa cuando includeAudio es true. */
export async function readWnfPackage(blob, { includeAudio = false } = {}) {
  if (!(blob instanceof Blob)) throw new WnfError("No se recibió un archivo válido.");
  if (blob.size > MAX_WNF_BYTES) throw new WnfError("El archivo WNF supera 1 GB.", "file_too_large");

  let zip;
  try {
    zip = await JSZip.loadAsync(await blob.arrayBuffer(), { checkCRC32: false, createFolders: false });
  } catch {
    throw new WnfError("No se pudo abrir el contenedor ZIP del archivo WNF.");
  }

  const manifest = await readJson(zip, "manifest.json", "manifest.json");
  validateManifest(manifest);
  const metadata = await readJson(zip, manifest.entries.metadata, "metadata.json");
  requireObject(metadata, "metadata.json");
  if (metadata.id !== manifest.id) throw new WnfError("El ID del manifiesto y los metadatos no coincide.");

  const transcriptEntry = zip.file(manifest.entries.transcript);
  if (!transcriptEntry) throw new WnfError("Falta la transcripción en el archivo.");
  const transcript = await transcriptEntry.async("string");
  if (transcript.length > 20 * 1024 * 1024) throw new WnfError("La transcripción supera el tamaño permitido.");

  const segments = await readJson(zip, manifest.entries.segments, "segments.json", 30 * 1024 * 1024);
  if (!Array.isArray(segments)) throw new WnfError("segments.json debe contener una lista.");

  const audioEntry = zip.file(manifest.entries.audio);
  if (!audioEntry) throw new WnfError("Falta el audio en el archivo.");

  const result = { manifest, metadata, transcript, segments, packageBlob: blob };
  if (includeAudio) {
    result.audioBlob = await audioEntry.async("blob");
    result.audioBlob = result.audioBlob.slice(0, result.audioBlob.size, metadata.audio?.mimeType || "audio/webm");
  }
  return result;
}

/** Extrae el audio original y reconstruye nombre y MIME desde los metadatos. */
export async function readWnfAudio(blob) {
  const note = await readWnfPackage(blob, { includeAudio: true });
  return {
    blob: note.audioBlob,
    fileName: note.metadata.source?.originalName || `audio.${note.metadata.audio?.extension || "webm"}`,
    mimeType: note.metadata.audio?.mimeType || note.audioBlob.type,
  };
}
