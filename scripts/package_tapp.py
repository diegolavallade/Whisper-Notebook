"""Compila opcionalmente y empaqueta dist junto con tapp.json para TAPP Launcher."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import zipfile
from pathlib import Path


def parse_args() -> argparse.Namespace:
    """Lee destino y opcion de compilacion desde la linea de comandos."""
    parser = argparse.ArgumentParser(description="Empaqueta Whisper Notebook para TAPP Launcher")
    parser.add_argument("--out", type=Path, default=None, help="Ruta del archivo .tapp")
    parser.add_argument("--build", action="store_true", help="Compilar el frontend antes de empaquetar")
    return parser.parse_args()


def main() -> int:
    """Valida el manifiesto y crea un ZIP .tapp con rutas relativas estables."""
    args = parse_args()
    project = Path(__file__).resolve().parent.parent
    if args.build:
        npm = "npm.cmd" if sys.platform == "win32" else "npm"
        subprocess.run([npm, "run", "build"], cwd=project, check=True)

    manifest_path = project / "tapp.json"
    dist = project / "dist"
    if not manifest_path.is_file():
        raise SystemExit("Falta tapp.json.")
    if not (dist / "index.html").is_file():
        raise SystemExit("Falta dist/index.html. Ejecuta npm.cmd run build.")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entry = str(manifest.get("entry") or "")
    if entry != "dist/index.html":
        raise SystemExit("La entrada TAPP debe ser dist/index.html.")

    output = (args.out or project / "release" / "WhisperNotebook.tapp").resolve()
    if output.suffix.lower() != ".tapp":
        output = output.with_suffix(".tapp")
    output.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        archive.write(manifest_path, "tapp.json")
        for path in sorted(dist.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(project).as_posix())

    print(f"TAPP creado: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
