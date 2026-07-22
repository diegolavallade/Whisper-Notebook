/** Prepara para E2E un host real con datos aislados y lo cierra al finalizar. */
import { spawn, spawnSync } from "node:child_process";
import { rm } from "node:fs/promises";
import path from "node:path";

function stopProcess(child) {
  // taskkill incluye procesos descendientes como FFmpeg en Windows.
  if (!child?.pid) return;
  if (process.platform === "win32") {
    spawnSync("taskkill", ["/PID", String(child.pid), "/T", "/F"], { stdio: "ignore", windowsHide: true });
  } else {
    child.kill("SIGTERM");
  }
}

async function waitForHost(child, expectedDataPath) {
  // Ademas de responder, el host debe confirmar el data root temporal esperado.
  const deadline = Date.now() + 20_000;
  while (Date.now() < deadline) {
    if (child.exitCode !== null) throw new Error(`El host de pruebas terminó con código ${child.exitCode}.`);
    try {
      const response = await fetch("http://127.0.0.1:8765/api/status");
      const status = await response.json();
      if (response.ok && path.resolve(status.dataPath) === expectedDataPath) return;
    } catch {
      // El host todavía está iniciando.
    }
    await new Promise((resolve) => setTimeout(resolve, 150));
  }
  throw new Error("El host de pruebas no estuvo disponible en 20 segundos.");
}

export default async function globalSetup() {
  const root = path.resolve(import.meta.dirname, "../..");
  const dataPath = path.join(root, "tests", ".data");
  await rm(dataPath, { recursive: true, force: true });
  const python = process.platform === "win32" ? "python.exe" : "python";
  const child = spawn(
    python,
    ["runtime/server.py", "--no-open", "--port", "8765", "--data-root", dataPath],
    {
      cwd: root,
      stdio: "ignore",
      windowsHide: true,
      env: { ...process.env, WNOTEBOOK_SECRET_BACKEND: "memory" },
    },
  );

  try {
    await waitForHost(child, path.resolve(dataPath, "library"));
  } catch (error) {
    stopProcess(child);
    throw error;
  }

  return async () => {
    stopProcess(child);
  };
}
