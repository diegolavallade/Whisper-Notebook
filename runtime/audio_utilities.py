"""Trabajos en segundo plano para convertir copias de audio mediante FFmpeg."""

from __future__ import annotations

import os
import re
import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from runtime.media_tools import find_ffmpeg, normalized_audio_mime, probe_media
from runtime.transcribers_v2 import TranscriptionError


FORMATS = {"mp3", "m4a", "webm", "wav", "flac"}
QUALITIES = {"small", "balanced", "high"}


def _now() -> str:
    """Genera una marca de tiempo UTC serializable."""
    return datetime.now(timezone.utc).isoformat()


def _safe_stem(value: str) -> str:
    """Construye una base segura a partir del nombre de entrada."""
    stem = re.sub(r"[^a-zA-Z0-9._-]+", "-", Path(value).stem).strip("._-")[:90]
    return stem or "audio"


class AudioUtilityJobManager:
    """Ejecuta una conversion a la vez y conserva salidas recientes para descarga."""

    def __init__(self, project_root: Path, jobs_dir: Path) -> None:
        """Prepara el executor y el directorio que posee entradas y resultados."""
        self.project_root = project_root.resolve()
        self.jobs_dir = jobs_dir.resolve()
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wn-audio-utility")
        self._jobs: dict[str, dict[str, Any]] = {}
        self._lock = threading.RLock()

    def submit(self, audio_path: Path, *, file_name: str, output_format: str, quality: str) -> dict[str, Any]:
        """Valida opciones, registra el trabajo y transfiere la entrada al executor."""
        output_format = output_format.casefold()
        quality = quality.casefold()
        if output_format not in FORMATS:
            raise ValueError("El formato de salida no es compatible.")
        if quality not in QUALITIES:
            quality = "balanced"
        job_id = "aud_" + uuid.uuid4().hex
        output_name = f"{_safe_stem(file_name)}-convertido.{output_format}"
        output_path = self.jobs_dir / f"{job_id}.{output_format}"
        job = {
            "id": job_id,
            "status": "queued",
            "stage": "queued",
            "progress": 0.0,
            "message": "En cola",
            "createdAt": _now(),
            "finishedAt": None,
            "error": None,
            "errorCode": None,
            "inputPath": audio_path,
            "outputPath": output_path,
            "outputName": output_name,
            "outputFormat": output_format,
            "quality": quality,
            "cancelEvent": threading.Event(),
        }
        with self._lock:
            self._prune_locked()
            self._jobs[job_id] = job
        self._executor.submit(self._run, job_id)
        return self.snapshot(job_id)

    def _command(self, input_path: Path, output_path: Path, output_format: str, quality: str) -> list[str]:
        """Compone argumentos FFmpeg sin shell para formato y calidad solicitados."""
        ffmpeg = find_ffmpeg(self.project_root)
        if not ffmpeg:
            raise TranscriptionError("Las utilidades de audio requieren FFmpeg.", "ffmpeg_required", 409)
        bitrates = {
            "mp3": {"small": "80k", "balanced": "144k", "high": "256k"},
            "m4a": {"small": "64k", "balanced": "128k", "high": "224k"},
            "webm": {"small": "48k", "balanced": "96k", "high": "160k"},
        }
        command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(input_path), "-map", "0:a:0", "-vn"]
        if output_format == "mp3":
            command.extend(["-c:a", "libmp3lame", "-b:a", bitrates["mp3"][quality]])
        elif output_format == "m4a":
            command.extend(["-c:a", "aac", "-b:a", bitrates["m4a"][quality], "-movflags", "+faststart"])
        elif output_format == "webm":
            command.extend(["-c:a", "libopus", "-b:a", bitrates["webm"][quality]])
        elif output_format == "wav":
            command.extend(["-c:a", "pcm_s16le"])
        else:
            compression = {"small": "12", "balanced": "8", "high": "5"}[quality]
            command.extend(["-c:a", "flac", "-compression_level", compression])
        command.append(str(output_path))
        return command

    def _run(self, job_id: str) -> None:
        """Sondea, convierte, atiende cancelacion y limpia siempre la entrada temporal."""
        with self._lock:
            job = self._jobs[job_id]
            job["status"] = "running"
            job["stage"] = "probing"
            job["progress"] = 0.08
            job["message"] = "Analizando audio"
            input_path = Path(job["inputPath"])
            output_path = Path(job["outputPath"])
            cancel_event = job["cancelEvent"]
        try:
            media = probe_media(input_path, self.project_root)
            command = self._command(input_path, output_path, str(job["outputFormat"]), str(job["quality"]))
            with self._lock:
                job["stage"] = "converting"
                job["progress"] = 0.22
                job["message"] = "Convirtiendo audio"
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            while process.poll() is None:
                if cancel_event.is_set():
                    process.terminate()
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        process.kill()
                    raise TranscriptionError("La conversión fue cancelada.", "audio_job_cancelled", 409)
                time.sleep(0.2)
            _, stderr = process.communicate()
            if process.returncode != 0 or not output_path.is_file() or output_path.stat().st_size <= 0:
                diagnostic = stderr.decode("utf-8", errors="replace")[-1000:]
                raise TranscriptionError(f"FFmpeg no pudo convertir el audio. {diagnostic}", "audio_conversion_failed")
            with self._lock:
                job["status"] = "completed"
                job["stage"] = "completed"
                job["progress"] = 1.0
                job["message"] = "Audio listo"
                job["finishedAt"] = _now()
                job["inputDurationMs"] = int(media.get("durationMs") or 0)
                job["outputBytes"] = output_path.stat().st_size
                job["downloadUrl"] = f"/api/audio-jobs/{job_id}/file"
        except TranscriptionError as error:
            output_path.unlink(missing_ok=True)
            with self._lock:
                cancelled = error.code == "audio_job_cancelled" or cancel_event.is_set()
                job["status"] = "cancelled" if cancelled else "failed"
                job["stage"] = job["status"]
                job["message"] = "Conversión cancelada" if cancelled else "No se pudo convertir"
                job["error"] = None if cancelled else str(error)
                job["errorCode"] = error.code
                job["finishedAt"] = _now()
        except Exception as error:  # noqa: BLE001
            output_path.unlink(missing_ok=True)
            with self._lock:
                job["status"] = "failed"
                job["stage"] = "failed"
                job["message"] = "No se pudo convertir"
                job["error"] = f"Error interno de conversión: {error}"
                job["errorCode"] = "internal_error"
                job["finishedAt"] = _now()
        finally:
            input_path.unlink(missing_ok=True)

    def snapshot(self, job_id: str) -> dict[str, Any]:
        """Devuelve el estado publico sin rutas internas ni Event de cancelacion."""
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                raise FileNotFoundError(job_id)
            return {
                key: value
                for key, value in job.items()
                if key not in {"inputPath", "outputPath", "cancelEvent"}
            }

    def file(self, job_id: str) -> tuple[Path, str, str]:
        """Resuelve archivo, nombre y MIME de una conversion completada."""
        with self._lock:
            job = self._jobs.get(job_id)
            if not job or job["status"] != "completed":
                raise FileNotFoundError(job_id)
            path = Path(job["outputPath"])
            if not path.is_file():
                raise FileNotFoundError(job_id)
            return path, str(job["outputName"]), normalized_audio_mime(str(job["outputName"]))

    def cancel(self, job_id: str) -> dict[str, Any]:
        """Marca el trabajo para terminar FFmpeg de forma cooperativa."""
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                raise FileNotFoundError(job_id)
            if job["status"] not in {"completed", "failed", "cancelled"}:
                job["cancelEvent"].set()
                job["stage"] = "cancelling"
                job["message"] = "Cancelando conversión"
            return self.snapshot(job_id)

    def _prune_locked(self) -> None:
        """Limita a 20 los resultados terminales y borra sus archivos antiguos."""
        finished = [
            job for job in self._jobs.values()
            if job["status"] in {"completed", "failed", "cancelled"}
        ]
        if len(finished) <= 20:
            return
        finished.sort(key=lambda value: str(value.get("finishedAt") or value.get("createdAt") or ""))
        for job in finished[:-20]:
            Path(job["outputPath"]).unlink(missing_ok=True)
            self._jobs.pop(str(job["id"]), None)

    def close(self) -> None:
        """Solicita cancelar trabajos activos y detiene el executor sin esperar."""
        with self._lock:
            for job in self._jobs.values():
                if job["status"] in {"queued", "running"}:
                    job["cancelEvent"].set()
        self._executor.shutdown(wait=False, cancel_futures=True)
