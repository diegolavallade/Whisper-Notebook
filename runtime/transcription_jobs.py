"""Cola en memoria para ejecutar transcripciones sin bloquear el servidor HTTP."""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from runtime.provider_registry import ProviderRegistry
from runtime.transcribers_v2 import TranscriptionError


def _now() -> str:
    """Devuelve una marca ISO 8601 en UTC para estados serializables."""
    return datetime.now(timezone.utc).isoformat()


class TranscriptionJobManager:
    """Administra ciclo de vida, progreso y cancelacion de trabajos concurrentes."""

    def __init__(self, registry: ProviderRegistry, jobs_dir: Path, max_workers: int = 2) -> None:
        """Crea la cola y el directorio propietario de audios temporales."""
        self.registry = registry
        self.jobs_dir = jobs_dir.resolve()
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="wn-transcription")
        self._jobs: dict[str, dict[str, Any]] = {}
        self._lock = threading.RLock()

    def submit(
        self,
        audio_path: Path,
        *,
        provider: str,
        model: str,
        language: str,
        device: str,
        compute_type: str,
    ) -> dict[str, Any]:
        """Registra un trabajo, transfiere la propiedad del audio y lo encola."""
        job_id = "job_" + uuid.uuid4().hex
        job = {
            "id": job_id,
            "status": "queued",
            "stage": "queued",
            "progress": 0.0,
            "message": "En cola",
            "createdAt": _now(),
            "startedAt": None,
            "finishedAt": None,
            "result": None,
            "error": None,
            "errorCode": None,
            "errorStatus": None,
            "cancelEvent": threading.Event(),
            "audioPath": audio_path,
            "options": {
                "provider": provider,
                "model": model,
                "language": language,
                "device": device,
                "compute_type": compute_type,
            },
        }
        with self._lock:
            self._prune_locked()
            self._jobs[job_id] = job
        self._executor.submit(self._run, job_id)
        return self.snapshot(job_id)

    def _run(self, job_id: str) -> None:
        """Ejecuta el proveedor, traduce errores y elimina el audio en todos los casos."""
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            job["status"] = "running"
            job["stage"] = "preparing"
            job["progress"] = 0.03
            job["message"] = "Preparando audio"
            job["startedAt"] = _now()
            audio_path = Path(job["audioPath"])
            options = dict(job["options"])
            cancel_event = job["cancelEvent"]

        def update(stage: str, progress: float, message: str) -> None:
            with self._lock:
                current = self._jobs.get(job_id)
                if not current or current["status"] in {"cancelled", "failed", "completed"}:
                    return
                current["stage"] = stage
                current["progress"] = progress
                current["message"] = message

        try:
            result = self.registry.transcribe(
                audio_path,
                provider=options["provider"],
                model=options["model"],
                language=options["language"],
                device=options["device"],
                compute_type=options["compute_type"],
                progress=update,
                cancel_event=cancel_event,
            )
            with self._lock:
                job = self._jobs.get(job_id)
                if not job:
                    return
                if cancel_event.is_set():
                    job["status"] = "cancelled"
                    job["stage"] = "cancelled"
                    job["message"] = "Transcripcion cancelada"
                else:
                    job["status"] = "completed"
                    job["stage"] = "completed"
                    job["progress"] = 1.0
                    job["message"] = "Transcripcion completada"
                    job["result"] = result
                job["finishedAt"] = _now()
        except TranscriptionError as error:
            with self._lock:
                job = self._jobs.get(job_id)
                if not job:
                    return
                cancelled = error.code == "transcription_cancelled" or cancel_event.is_set()
                job["status"] = "cancelled" if cancelled else "failed"
                job["stage"] = job["status"]
                job["message"] = "Transcripcion cancelada" if cancelled else "No se pudo transcribir"
                job["error"] = None if cancelled else str(error)
                job["errorCode"] = error.code
                job["errorStatus"] = error.status
                job["finishedAt"] = _now()
        except Exception as error:  # noqa: BLE001 - translated into a job failure
            with self._lock:
                job = self._jobs.get(job_id)
                if job:
                    job["status"] = "failed"
                    job["stage"] = "failed"
                    job["message"] = "No se pudo transcribir"
                    job["error"] = f"Error interno de transcripcion: {error}"
                    job["errorCode"] = "internal_error"
                    job["errorStatus"] = 500
                    job["finishedAt"] = _now()
        finally:
            audio_path.unlink(missing_ok=True)

    def snapshot(self, job_id: str) -> dict[str, Any]:
        """Devuelve un estado apto para JSON ocultando rutas y objetos de sincronizacion."""
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                raise FileNotFoundError(job_id)
            return {
                key: value
                for key, value in job.items()
                if key not in {"cancelEvent", "audioPath", "options"}
            }

    def cancel(self, job_id: str) -> dict[str, Any]:
        """Solicita cancelacion cooperativa; el adaptador revisa el Event periodicamente."""
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                raise FileNotFoundError(job_id)
            if job["status"] in {"completed", "failed", "cancelled"}:
                return self.snapshot(job_id)
            job["cancelEvent"].set()
            job["message"] = "Cancelando transcripcion"
            job["stage"] = "cancelling"
            return self.snapshot(job_id)

    def _prune_locked(self) -> None:
        """Conserva como maximo los 40 trabajos terminales mas recientes."""
        finished = [
            job
            for job in self._jobs.values()
            if job["status"] in {"completed", "failed", "cancelled"}
        ]
        if len(finished) <= 40:
            return
        finished.sort(key=lambda value: str(value.get("finishedAt") or value.get("createdAt")))
        for job in finished[:-40]:
            self._jobs.pop(str(job["id"]), None)

    def close(self) -> None:
        """Cancela pendientes y apaga el executor durante el cierre del host."""
        with self._lock:
            for job in self._jobs.values():
                if job["status"] in {"queued", "running"}:
                    job["cancelEvent"].set()
        self._executor.shutdown(wait=False, cancel_futures=True)
