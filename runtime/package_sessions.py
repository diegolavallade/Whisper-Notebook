"""Sesiones de dos pasos para construir WNF grandes sin cargar el audio en memoria."""

from __future__ import annotations

import os
import re
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, BinaryIO, Callable

from runtime.wnf_library import MAX_PACKAGE_BYTES, WnfLibrary, WnfValidationError


SESSION_PATTERN = re.compile(r"^pkg_[a-f0-9]{32}$")


def _safe_stem(value: str) -> str:
    """Reduce un titulo a una base de archivo portable."""
    stem = re.sub(r"[^a-zA-Z0-9._-]+", "-", value).strip("._-")[:80]
    return stem or "nota"


class PackageSessionManager:
    """Coordina descriptor JSON, subida por streaming y destino guardar/exportar."""

    def __init__(self, cache_dir: Path, library_getter: Callable[[], WnfLibrary]) -> None:
        """Prepara temporales y recibe un getter para soportar migraciones de biblioteca."""
        self.cache_dir = cache_dir.resolve()
        self.upload_dir = self.cache_dir / "package-uploads"
        self.export_dir = self.cache_dir / "exports"
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.export_dir.mkdir(parents=True, exist_ok=True)
        self.library_getter = library_getter
        self._sessions: dict[str, dict[str, Any]] = {}
        self._lock = threading.RLock()

    def create(self, descriptor: dict[str, Any], mode: str) -> dict[str, Any]:
        """Reserva una sesion de un solo uso que queda esperando el cuerpo de audio."""
        if mode not in {"save", "export"}:
            raise ValueError("El modo de empaquetado no es válido.")
        session_id = "pkg_" + uuid.uuid4().hex
        session = {
            "id": session_id,
            "mode": mode,
            "descriptor": dict(descriptor),
            "created": time.time(),
            "status": "waiting_audio",
            "summary": None,
            "packagePath": None,
            "fileName": None,
        }
        with self._lock:
            self._prune_locked()
            self._sessions[session_id] = session
        return self.snapshot(session_id)

    def finalize_audio(
        self,
        session_id: str,
        source: BinaryIO,
        length: int,
        *,
        file_name: str,
        mime_type: str,
    ) -> dict[str, Any]:
        """Copia el audio por bloques, construye el WNF y elimina siempre la subida."""
        if length <= 0 or length >= MAX_PACKAGE_BYTES:
            raise WnfValidationError("El audio está vacío o supera 16 GB.", "file_too_large")
        with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                raise FileNotFoundError(session_id)
            if session["status"] != "waiting_audio":
                raise ValueError("La sesión de empaquetado ya fue utilizada.")
            session["status"] = "packaging"
            descriptor = dict(session["descriptor"])
            mode = str(session["mode"])

        extension = Path(file_name).suffix[:10] or ".bin"
        fd, temporary_name = tempfile.mkstemp(prefix=f"{session_id}-", suffix=extension, dir=self.upload_dir)
        audio_path = Path(temporary_name)
        try:
            remaining = length
            with os.fdopen(fd, "wb") as output:
                while remaining:
                    chunk = source.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise WnfValidationError("La transferencia de audio quedó incompleta.")
                    output.write(chunk)
                    remaining -= len(chunk)
                output.flush()
                os.fsync(output.fileno())
            descriptor["audioName"] = Path(file_name).name
            descriptor["audioMimeType"] = mime_type
            library = self.library_getter()
            if mode == "save":
                summary = library.save_note_from_audio(audio_path, descriptor)
                package_path = None
            else:
                package_path = self.export_dir / f"{session_id}.wnf"
                summary = library.export_note_from_audio(audio_path, descriptor, package_path)
            title = str(descriptor.get("title") or "nota")
            file_name_out = f"{_safe_stem(title)}-{descriptor.get('id', 'nota')}.wnf"
            with self._lock:
                session = self._sessions[session_id]
                session["status"] = "completed"
                session["summary"] = summary
                session["packagePath"] = package_path
                session["fileName"] = file_name_out
            return self.snapshot(session_id)
        except Exception:
            with self._lock:
                if session_id in self._sessions:
                    self._sessions[session_id]["status"] = "failed"
            raise
        finally:
            audio_path.unlink(missing_ok=True)

    def snapshot(self, session_id: str) -> dict[str, Any]:
        """Expone solo el estado serializable y la URL de descarga cuando aplica."""
        with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                raise FileNotFoundError(session_id)
            result = {
                "id": session_id,
                "mode": session["mode"],
                "status": session["status"],
                "summary": session["summary"],
                "fileName": session["fileName"],
            }
            if session["packagePath"]:
                result["downloadUrl"] = f"/api/package-sessions/{session_id}/file"
            return result

    def package_file(self, session_id: str) -> tuple[Path, str]:
        """Resuelve un paquete de exportacion completado para servirlo por HTTP."""
        with self._lock:
            session = self._sessions.get(session_id)
            if not session or session["status"] != "completed" or not session["packagePath"]:
                raise FileNotFoundError(session_id)
            path = Path(session["packagePath"])
            if not path.is_file():
                raise FileNotFoundError(session_id)
            return path, str(session["fileName"] or f"{session_id}.wnf")

    def _prune_locked(self) -> None:
        """Descarta sesiones y exportaciones con mas de dos horas de antiguedad."""
        threshold = time.time() - 2 * 60 * 60
        expired = [session_id for session_id, value in self._sessions.items() if value["created"] < threshold]
        for session_id in expired:
            session = self._sessions.pop(session_id)
            package_path = session.get("packagePath")
            if package_path:
                Path(package_path).unlink(missing_ok=True)
