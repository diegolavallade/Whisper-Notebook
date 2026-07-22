/** Contrato WNF del modo navegador: creacion, lectura y validacion defensiva. */
import assert from "node:assert/strict";
import test from "node:test";
import { createNoteId } from "../../src/core/utils.js";
import { createWnfPackage, readWnfPackage, WnfError } from "../../src/core/wnf.js";

test("crea y vuelve a abrir un WNF con audio sin compresión", async () => {
  const id = createNoteId();
  const audio = new Blob([new Uint8Array([82, 73, 70, 70, 1, 2, 3, 4])], { type: "audio/wav" });
  const created = await createWnfPackage({
    id,
    title: "Prueba de formato",
    createdAt: "2026-07-14T12:00:00.000Z",
    audioBlob: audio,
    audioName: "prueba.wav",
    durationMs: 1250,
    transcript: "Hola desde la prueba.",
    language: "es",
    provider: "manual",
    model: "manual",
  });

  assert.equal(created.blob.type, "application/vnd.whisper-notebook+zip");
  const parsed = await readWnfPackage(created.blob, { includeAudio: true });
  assert.equal(parsed.manifest.id, id);
  assert.equal(parsed.metadata.title, "Prueba de formato");
  assert.equal(parsed.transcript, "Hola desde la prueba.");
  assert.equal(parsed.audioBlob.size, audio.size);
  assert.equal(parsed.audioBlob.type, "audio/wav");
});

test("rechaza un contenedor que no sea WNF", async () => {
  await assert.rejects(
    () => readWnfPackage(new Blob(["esto no es zip"])),
    (error) => error instanceof WnfError && error.code === "invalid_wnf",
  );
});
