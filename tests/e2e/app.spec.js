/** Flujos completos de captura, biblioteca, configuracion y utilidades. */
import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import os from "node:os";
import path from "node:path";

function wavBuffer() {
  // Audio PCM minimo y determinista que los navegadores reconocen sin fixtures.
  const sampleRate = 8000;
  const samples = 8000;
  const buffer = Buffer.alloc(44 + samples * 2);
  buffer.write("RIFF", 0);
  buffer.writeUInt32LE(buffer.length - 8, 4);
  buffer.write("WAVEfmt ", 8);
  buffer.writeUInt32LE(16, 16);
  buffer.writeUInt16LE(1, 20);
  buffer.writeUInt16LE(1, 22);
  buffer.writeUInt32LE(sampleRate, 24);
  buffer.writeUInt32LE(sampleRate * 2, 28);
  buffer.writeUInt16LE(2, 32);
  buffer.writeUInt16LE(16, 34);
  buffer.write("data", 36);
  buffer.writeUInt32LE(samples * 2, 40);
  for (let index = 0; index < samples; index += 1) {
    buffer.writeInt16LE(Math.sin((index / sampleRate) * Math.PI * 2 * 440) * 6000, 44 + index * 2);
  }
  return buffer;
}

async function waitForApp(page) {
  // inert se retira unicamente cuando biblioteca y configuracion ya se cargaron.
  await expect(page.locator("#storageModeLabel")).not.toHaveText("Conectando...");
  await expect(page.locator(".app-shell")).toHaveAttribute("aria-busy", "false");
}

test("importa audio, guarda WNF y lo abre desde la biblioteca", async ({ page }, testInfo) => {
  const pageErrors = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  await page.goto("/");
  await waitForApp(page);
  await expect(page.getByRole("heading", { name: "Nueva nota" })).toBeVisible();
  await page.getByRole("button", { name: "Importar", exact: true }).click();
  await page.locator("#audioFile").setInputFiles({ name: "tono.wav", mimeType: "audio/wav", buffer: wavBuffer() });
  await expect(page.locator("#captureAudioStrip")).toBeVisible();

  await page.locator("#captureTitle").fill(`Nota E2E ${testInfo.project.name}`);
  await page.locator("#transcriptionText").fill("Transcripción guardada desde la prueba de extremo a extremo.");
  await page.getByRole("button", { name: "Guardar", exact: true }).click();

  await expect(page.getByRole("heading", { name: "Biblioteca" })).toBeVisible();
  await expect(page.locator("#detailTitle")).toHaveValue(`Nota E2E ${testInfo.project.name}`);
  await expect(page.locator("#detailTranscript")).toHaveValue(/Transcripción guardada/);
  await expect(page.locator("#detailAudioPlayer")).toHaveAttribute("src", /\/api\/library\/.+\/audio/);

  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: ".wnf", exact: true }).click();
  expect((await download).suggestedFilename()).toMatch(/\.wnf$/);
  await page.screenshot({ path: `screenshots/mvp-${testInfo.project.name}.png`, fullPage: true });
  expect(pageErrors).toEqual([]);
});

test("dos audios consecutivos crean notas distintas sin recargar", async ({ page }, testInfo) => {
  const suffix = `${testInfo.project.name}-${Date.now()}`;
  const firstTitle = `Primera consecutiva ${suffix}`;
  const secondTitle = `Segunda consecutiva ${suffix}`;

  await page.goto("/");
  await waitForApp(page);
  await page.getByRole("button", { name: "Importar", exact: true }).click();
  await page.locator("#audioFile").setInputFiles({ name: "primero.wav", mimeType: "audio/wav", buffer: wavBuffer() });
  await page.locator("#captureTitle").fill(firstTitle);
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(page.locator("#detailTitle")).toHaveValue(firstTitle);

  await page.getByRole("button", { name: "Capturar", exact: true }).click();
  await page.getByRole("button", { name: "Importar", exact: true }).click();
  await page.locator("#audioFile").setInputFiles({ name: "segundo.wav", mimeType: "audio/wav", buffer: wavBuffer() });
  await page.locator("#captureTitle").fill(secondTitle);
  await page.getByRole("button", { name: "Guardar", exact: true }).click();

  await expect(page.locator("#noteList")).toContainText(firstTitle);
  await expect(page.locator("#noteList")).toContainText(secondTitle);
});

test("las pantallas principales caben en el viewport", async ({ page }, testInfo) => {
  const pageErrors = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  await page.goto("/");
  await waitForApp(page);
  await expect(page.getByRole("heading", { name: "Nueva nota" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
  if (testInfo.project.name === "mobile") {
    const navBottom = await page.locator(".app-tabs").evaluate((element) => element.getBoundingClientRect().bottom);
    expect(navBottom).toBeGreaterThan(820);
  }
  await page.screenshot({ path: `screenshots/capture-${testInfo.project.name}.png` });

  await page.getByRole("button", { name: "Biblioteca", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Biblioteca", exact: true })).toBeVisible();
  await expect(page.locator("#libraryGridViewButton svg")).toBeVisible();
  await page.locator("#libraryGridViewButton").click();
  await expect(page.locator("#noteList")).toHaveClass(/is-grid-view/);
  const libraryColumns = await page.locator("#noteList").evaluate((element) => (
    getComputedStyle(element).gridTemplateColumns.split(" ").length
  ));
  if (testInfo.project.name === "mobile") expect(libraryColumns).toBe(1);
  else expect(libraryColumns).toBeGreaterThanOrEqual(3);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
  await page.screenshot({ path: `screenshots/library-${testInfo.project.name}.png`, fullPage: true });

  await page.getByRole("button", { name: "Utilidades", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Utilidades de audio", exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
  await page.screenshot({ path: `screenshots/utilities-${testInfo.project.name}.png`, fullPage: true });

  await page.getByRole("button", { name: "Ajustes", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Ajustes", exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
  await page.screenshot({ path: `screenshots/settings-${testInfo.project.name}.png`, fullPage: true });
  expect(pageErrors).toEqual([]);
});

test("la API key se administra sin volver a exponer el secreto", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "El almacén de credenciales global se prueba una sola vez.");
  const fakeKey = "sk-test-12345678901234567890";
  await page.goto("/");
  await waitForApp(page);
  await page.getByRole("button", { name: "Ajustes", exact: true }).click();
  await page.locator("#openAIKey").fill(fakeKey);
  await page.locator("#saveOpenAIKeyButton").click();
  await expect(page.locator("#openAIKey")).toHaveValue("");
  await expect(page.locator("#openAISecretStatus")).toContainText("almacén seguro");

  const status = await page.evaluate(async () => (await fetch("/api/secrets/openai")).json());
  expect(status.configured).toBe(true);
  expect(JSON.stringify(status)).not.toContain(fakeKey);
  expect(await page.evaluate((key) => JSON.stringify(localStorage).includes(key), fakeKey)).toBe(false);

  await page.locator("#deleteOpenAIKeyButton").click();
  await expect(page.locator("#confirmDialog")).toBeVisible();
  await page.locator("#confirmAcceptButton").click();
  await expect(page.locator("#openAISecretStatus")).toHaveText("No configurada");
});

test("organiza notas en carpetas, cuadrícula y papelera", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "El flujo de organización se cubre una sola vez.");
  const suffix = Date.now();
  const folderName = `Seminario ${suffix}`;
  const noteTitle = `Nota organizada ${suffix}`;
  await page.goto("/");
  await waitForApp(page);
  await page.getByRole("button", { name: "Biblioteca", exact: true }).click();
  await page.locator("#createFolderButton").click();
  await page.locator("#folderNameInput").fill(folderName);
  await page.locator("#folderDialogAcceptButton").click();
  await expect(page.locator("#folderList")).toContainText(folderName);
  await page.locator(".folder-select").filter({ hasText: "Sin carpeta" }).click();

  await page.getByRole("button", { name: "Capturar", exact: true }).click();
  await page.getByRole("button", { name: "Importar", exact: true }).click();
  await page.locator("#audioFile").setInputFiles({ name: "carpeta.wav", mimeType: "audio/wav", buffer: wavBuffer() });
  await page.locator("#captureTitle").fill(noteTitle);
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(page.locator("#detailFolder")).toHaveValue("");
  const folderId = await page.locator("#detailFolder option").filter({ hasText: folderName }).getAttribute("value");
  await page.locator("#detailFolder").selectOption(folderId);
  const updateResponse = page.waitForResponse((response) => (
    response.request().method() === "PUT" && /\/api\/library\/wn_/.test(response.url())
  ));
  await page.locator("#updateNoteButton").click();
  await updateResponse;
  await expect(page.locator("#toastRegion")).toContainText("Cambios guardados");
  await expect(page.locator("#detailFolder")).toHaveValue(folderId);
  const unfiled = await page.evaluate(async () => (await fetch("/api/library?folder=")).json());
  expect(unfiled.some((note) => note.title === noteTitle)).toBe(false);

  await page.locator("#libraryGridViewButton").click();
  await expect(page.locator("#libraryGridViewButton svg")).toBeVisible();
  await expect(page.locator("#noteList")).toHaveClass(/is-grid-view/);
  const gridColumns = await page.locator("#noteList").evaluate((element) => getComputedStyle(element).gridTemplateColumns.split(" ").length);
  expect(gridColumns).toBeGreaterThanOrEqual(3);
  await page.locator("#deleteNoteButton").click();
  await page.locator("#confirmAcceptButton").click();
  await expect(page.locator("#noteList")).not.toContainText(noteTitle);
  await expect(page.locator("#toastRegion")).not.toContainText("WinError 32");
  await page.locator("#trashViewButton").click();
  await expect(page.locator("#noteList")).toContainText(noteTitle);
  await page.getByRole("option", { name: new RegExp(noteTitle) }).click();
  await page.locator("#restoreNoteButton").click();
  await expect(page.locator("#noteList")).toContainText(noteTitle);
});

test("registra y limpia el historial de notificaciones", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "El historial persistente se cubre una sola vez.");
  await page.goto("/");
  await waitForApp(page);
  await page.getByRole("button", { name: "Ajustes", exact: true }).click();
  await page.locator("#saveSettingsButton").click();
  await expect(page.locator("#notificationBadge")).toBeVisible();
  await page.locator("#notificationButton").click();
  await expect(page.locator("#notificationList")).toContainText("Ajustes guardados");
  await page.locator("#clearNotificationsButton").click();
  await expect(page.locator("#notificationEmpty")).toBeVisible();
});

test("convierte audio y controla el receptor de red local", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "mobile", "Las utilidades del host se cubren una sola vez.");
  test.setTimeout(60_000);
  await page.goto("/");
  await waitForApp(page);
  await page.getByRole("button", { name: "Utilidades", exact: true }).click();
  await page.locator("#utilityAudioFile").setInputFiles({ name: "utilidad.wav", mimeType: "audio/wav", buffer: wavBuffer() });
  await page.locator("#convertAudioButton").click();
  await expect(page.locator("#utilityDownload")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator("#utilityDownload")).toHaveAttribute("href", /\/api\/audio-jobs\/aud_.+\/file/);

  await page.locator("#startLanButton").click();
  await expect(page.locator("#lanAddressPanel")).toBeVisible();
  await expect(page.locator("#stopLanButton svg")).toBeVisible();
  await expect(page.locator("#lanAddress")).toHaveValue(/^http:\/\/[^/]+:\d+\/r\/[A-Z2-9]{4}-[A-Z2-9]{4}$/);
  await expect(page.locator("#lanAccessCode")).toHaveText(/^[A-Z2-9]{4}-[A-Z2-9]{4}$/);
  await expect(page.locator("#lanQrImage")).toHaveAttribute("src", /^data:image\/png;base64,/);
  const status = await page.evaluate(async () => (await fetch("/api/lan-transfer")).json());
  expect(status.active).toBe(true);
  const receiver = new URL(status.shortUrl);
  receiver.hostname = "127.0.0.1";
  const receiverPage = await page.request.get(receiver.href);
  expect(receiverPage.status()).toBe(200);
  const rejected = await page.request.get(`${receiver.origin}/r/XXXX-XXXX`);
  expect(rejected.status()).toBe(404);
  const upload = await page.request.put(`${receiver.href}/upload?name=${encodeURIComponent("desde-celular.wav")}`, {
    data: wavBuffer(),
    headers: { "Content-Type": "audio/wav" },
  });
  expect(upload.status()).toBe(201);
  await page.locator("#refreshReceivedButton").click();
  await expect(page.locator("#receivedList")).toContainText("desde-celular.wav");
  await expect(page.locator(".received-file-preview")).toBeVisible();
  await page.screenshot({ path: "screenshots/utilities-lan-desktop.png", fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
  await page.screenshot({ path: "screenshots/utilities-lan-mobile.png", fullPage: true });
  await page.setViewportSize({ width: 1440, height: 920 });
  await page.getByRole("button", { name: "Usar desde-celular.wav" }).click();
  await expect(page.locator("#receivedUseDialog")).toBeVisible();
  await page.locator("#receivedUseDialog").getByRole("button", { name: "Convertir", exact: true }).click();
  await expect(page.locator("#utilityFileName")).toHaveText("desde-celular.wav");
  await page.getByRole("button", { name: "Usar desde-celular.wav" }).click();
  await page.locator("#receivedUseDialog").getByRole("button", { name: "Transcribir", exact: true }).click();
  await expect(page.locator("#captureMeta")).toContainText("desde-celular.wav");
  await page.getByRole("button", { name: "Utilidades", exact: true }).click();
  await page.locator("#stopLanButton").click();
  await expect(page.locator("#startLanButton")).toBeVisible();
});

test("un M4A guardado expone duración, MIME y solicitudes Range", async ({ page }, testInfo) => {
  const directory = mkdtempSync(path.join(os.tmpdir(), "wn-m4a-"));
  const audioPath = path.join(directory, `sample-${testInfo.project.name}.m4a`);
  try {
    execFileSync("ffmpeg", ["-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:a", "aac", "-movflags", "+faststart", audioPath]);
    await page.goto("/");
    await waitForApp(page);
    await page.getByRole("button", { name: "Importar", exact: true }).click();
    await page.locator("#audioFile").setInputFiles(audioPath);
    await page.locator("#captureTitle").fill(`M4A ${testInfo.project.name} ${Date.now()}`);
    await page.getByRole("button", { name: "Guardar", exact: true }).click();
    await expect(page.locator("#detailDuration")).not.toHaveText("00:00");
    const source = await page.locator("#detailAudioPlayer").getAttribute("src");
    const response = await page.request.get(source, { headers: { Range: "bytes=0-127" } });
    expect(response.status()).toBe(206);
    expect(response.headers()["content-type"]).toBe("audio/mp4");
  } finally {
    rmSync(directory, { recursive: true, force: true });
  }
});
