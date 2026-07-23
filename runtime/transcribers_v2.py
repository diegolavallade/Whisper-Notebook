"""Motores faster-whisper y OpenAI con progreso, cancelacion y audio largo."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from threading import Event
from typing import Any, Callable


MODEL_PATTERN = re.compile(r"^[a-zA-Z0-9._-]{1,100}$")
VALID_DEVICES = {"auto", "cpu", "cuda"}
VALID_COMPUTE_TYPES = {"int8", "float16", "float32"}
OPENAI_MODELS = {
    "gpt-4o-mini-transcribe",
    "gpt-4o-transcribe",
    "gpt-4o-transcribe-diarize",
    "whisper-1",
}
OPENAI_INPUT_SUFFIXES = {".mp3", ".mp4", ".mpeg", ".mpga", ".m4a", ".wav", ".webm"}
# Leave room for multipart headers and providers that interpret 25 MB as decimal.
OPENAI_PART_BYTES = 23 * 1024 * 1024
REMOTE_PART_SECONDS = 15 * 60
DIARIZED_PART_SECONDS = 10 * 60
REMOTE_OVERLAP_SECONDS = 1.0

ProgressCallback = Callable[[str, float, str], None]


class TranscriptionError(Exception):
    """Fallo esperado de proveedor con codigo estable y estado HTTP sugerido."""

    def __init__(self, message: str, code: str = "transcription_failed", status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


def _report(callback: ProgressCallback | None, stage: str, progress: float, message: str) -> None:
    """Emite una etapa limitando siempre el progreso al intervalo 0..1."""
    if callback:
        callback(stage, min(1.0, max(0.0, progress)), message)


def _ensure_not_cancelled(cancel_event: Event | None) -> None:
    """Convierte una solicitud cooperativa de cancelacion en error de dominio."""
    if cancel_event and cancel_event.is_set():
        raise TranscriptionError("La transcripcion fue cancelada.", "transcription_cancelled", 409)


def _normalized_word(value: str) -> str:
    """Normaliza una palabra para comparar solapamientos y repeticiones."""
    return re.sub(r"[^\w]+", "", value, flags=re.UNICODE).casefold()


def _canonical_model_name(value: str) -> str:
    """Elimina prefijos conocidos para comparar modelos con nombres equivalentes."""
    name = value.strip().casefold()
    for prefix in ("faster-whisper-", "whisper-"):
        if name.startswith(prefix):
            name = name.removeprefix(prefix)
            break
    return re.sub(r"[^a-z0-9._-]+", "-", name).strip("-_")


def _merge_transcript(existing: str, incoming: str) -> str:
    """Une partes eliminando hasta 50 palabras repetidas por el solapamiento."""
    left = existing.strip()
    right = incoming.strip()
    if not left:
        return right
    if not right:
        return left
    left_words = left.split()
    right_words = right.split()
    maximum = min(50, len(left_words), len(right_words))
    for size in range(maximum, 2, -1):
        left_tail = [_normalized_word(word) for word in left_words[-size:]]
        right_head = [_normalized_word(word) for word in right_words[:size]]
        if left_tail == right_head:
            return f"{left} {' '.join(right_words[size:])}".strip()
    return f"{left}\n\n{right}"


def _has_pathological_repetition(value: str) -> bool:
    """Detecta bucles anormalmente repetitivos antes de aceptar texto remoto."""
    words = [_normalized_word(word) for word in value.split()]
    words = [word for word in words if word]
    if len(words) < 18:
        return False

    streak = 1
    for index in range(1, len(words)):
        streak = streak + 1 if words[index] == words[index - 1] else 1
        if streak >= 10:
            return True

    for phrase_size in range(1, min(9, len(words) // 6 + 1)):
        index = 0
        while index + phrase_size * 6 <= len(words):
            phrase = words[index:index + phrase_size]
            repeats = 1
            while words[index + repeats * phrase_size:index + (repeats + 1) * phrase_size] == phrase:
                repeats += 1
            repeated_words = repeats * phrase_size
            if repeats >= 6 and repeated_words >= max(18, round(len(words) * 0.3)):
                return True
            index += max(1, repeated_words if repeats > 1 else 1)
    return False


class TranscriberRegistry:
    """Descubre recursos y ejecuta los adaptadores local y remoto normalizados."""

    def __init__(self, project_root: Path, api_key_getter: Callable[[], str | None] | None = None) -> None:
        """Configura rutas predeterminadas y una fuente inyectable de API keys."""
        self.project_root = project_root.resolve()
        packaged_models = str(os.environ.get("WNOTEBOOK_MODELS_ROOT") or "").strip()
        self._include_default_with_configured_paths = bool(packaged_models)
        if packaged_models:
            expanded = Path(os.path.expandvars(packaged_models)).expanduser()
            self.default_models_dir = (
                expanded if expanded.is_absolute() else self.project_root / expanded
            ).resolve()
        else:
            self.default_models_dir = self.project_root / "models" / "faster-whisper"
        self.default_models_dir.mkdir(parents=True, exist_ok=True)
        self._model_roots: list[Path] = [self.default_models_dir]
        self._api_key_getter = api_key_getter

    def configure_model_paths(self, paths: list[str] | None) -> None:
        """Resuelve rutas ordenadas, descarta duplicados y conserva la prioridad."""
        requested = paths or []
        roots: list[Path] = []
        seen: set[str] = set()
        for value in requested[:16]:
            expanded = Path(os.path.expandvars(str(value))).expanduser()
            path = (expanded if expanded.is_absolute() else self.project_root / expanded).resolve()
            normalized = os.path.normcase(str(path))
            if normalized in seen:
                continue
            seen.add(normalized)
            roots.append(path)
        default_normalized = os.path.normcase(str(self.default_models_dir))
        if (
            roots
            and self._include_default_with_configured_paths
            and default_normalized not in seen
        ):
            roots.append(self.default_models_dir)
        self._model_roots = roots or [self.default_models_dir]

    @property
    def model_roots(self) -> tuple[Path, ...]:
        """Expone las carpetas resueltas como una secuencia inmutable."""
        return tuple(self._model_roots)

    @staticmethod
    def _looks_like_model(path: Path) -> bool:
        """Reconoce el conjunto minimo de archivos de un modelo CTranslate2."""
        return path.is_dir() and (path / "config.json").is_file() and (path / "model.bin").is_file()

    def _model_directories(self) -> list[tuple[Path, Path]]:
        """Enumera modelos validos por prioridad sin repetir ruta ni nombre canonico."""
        found: list[tuple[Path, Path]] = []
        seen: set[str] = set()
        for root in self._model_roots:
            if not root.is_dir():
                continue
            candidates: list[Path] = [root]
            try:
                first_level = [path for path in root.iterdir() if path.is_dir()][:256]
            except OSError:
                first_level = []
            candidates.extend(first_level)
            for directory in first_level:
                if self._looks_like_model(directory):
                    continue
                try:
                    candidates.extend(path for path in directory.iterdir() if path.is_dir())
                except OSError:
                    continue
            for candidate in candidates[:1024]:
                if not self._looks_like_model(candidate):
                    continue
                normalized = os.path.normcase(str(candidate.resolve()))
                if normalized in seen:
                    continue
                seen.add(normalized)
                found.append((root, candidate.resolve()))
        return found

    def list_local_models(self) -> list[dict[str, str]]:
        """Publica modelos locales con IDs estables derivados de su ruta normalizada."""
        models: list[dict[str, str]] = []
        seen_names: set[str] = set()
        for root, path in self._model_directories():
            canonical_name = _canonical_model_name(path.name)
            if not canonical_name or canonical_name in seen_names:
                continue
            seen_names.add(canonical_name)
            identifier = "mdl_" + hashlib.sha256(os.path.normcase(str(path)).encode("utf-8")).hexdigest()[:16]
            models.append(
                {
                    "id": identifier,
                    "name": path.name,
                    "canonicalName": canonical_name,
                    "path": str(path),
                    "root": str(root),
                }
            )
        return models

    def model_path_status(self) -> list[dict[str, Any]]:
        """Resume existencia y cantidad de modelos por carpeta configurada."""
        models = self.list_local_models()
        return [
            {
                "path": str(root),
                "exists": root.is_dir(),
                "modelCount": sum(1 for model in models if os.path.normcase(model["root"]) == os.path.normcase(str(root))),
            }
            for root in self._model_roots
        ]

    def find_whisper_cli(self) -> str | None:
        """Busca whisper-ctranslate2 en configuracion, entornos Python y PATH."""
        executable = "whisper-ctranslate2.exe" if os.name == "nt" else "whisper-ctranslate2"
        candidates: list[Path | str] = []
        configured = os.environ.get("WNOTEBOOK_WHISPER_CLI")
        if configured:
            candidates.append(Path(os.path.expandvars(configured)).expanduser())
        candidates.extend(
            [
                self.project_root / ".venv" / "Scripts" / executable,
                self.project_root / ".venv" / "bin" / executable,
                Path(sys.executable).parent / "Scripts" / executable,
                Path(sys.executable).parent / executable,
            ]
        )
        if os.name == "nt":
            local_app_data = Path(os.environ.get("LOCALAPPDATA", ""))
            roaming_app_data = Path(os.environ.get("APPDATA", ""))
            candidates.extend(sorted(local_app_data.glob(f"Programs/Python/Python*/Scripts/{executable}"), reverse=True))
            candidates.extend(sorted(roaming_app_data.glob(f"Python/Python*/Scripts/{executable}"), reverse=True))
        in_path = shutil.which(executable) or shutil.which("whisper-ctranslate2")
        if in_path:
            candidates.append(in_path)

        seen: set[str] = set()
        for candidate in candidates:
            candidate_text = str(candidate)
            normalized = os.path.normcase(os.path.abspath(candidate_text)) if os.path.sep in candidate_text else candidate_text
            if normalized in seen:
                continue
            seen.add(normalized)
            if Path(candidate_text).is_file():
                return str(Path(candidate_text).resolve())
            resolved = shutil.which(candidate_text)
            if resolved:
                return resolved
        return None

    def whisper_command(self) -> list[str] | None:
        """Construye un comando portable para el motor avanzado o usa su CLI."""
        packaged_python = str(os.environ.get("WNOTEBOOK_WHISPER_PYTHON") or "").strip()
        entry_point = self.project_root / "runtime" / "whisper_ctranslate2_entry.py"
        if packaged_python and Path(packaged_python).is_file() and entry_point.is_file():
            return [str(Path(packaged_python).resolve()), str(entry_point)]
        cli = self.find_whisper_cli()
        return [cli] if cli else None

    def find_ffmpeg(self) -> str | None:
        """Busca FFmpeg para preparar audio remoto y formatos locales."""
        configured = os.environ.get("WNOTEBOOK_FFMPEG")
        candidates = [
            Path(configured).expanduser() if configured else None,
            self.project_root / "tools" / "ffmpeg" / "bin" / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg"),
            shutil.which("ffmpeg"),
        ]
        for candidate in candidates:
            if candidate and Path(candidate).is_file():
                return str(Path(candidate).resolve())
        return None

    def find_ffprobe(self) -> str | None:
        """Busca ffprobe junto a FFmpeg o en PATH para medir duraciones."""
        ffmpeg = self.find_ffmpeg()
        if ffmpeg:
            sibling = Path(ffmpeg).with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
            if sibling.is_file():
                return str(sibling)
        resolved = shutil.which("ffprobe")
        return str(Path(resolved).resolve()) if resolved else None

    def _api_key(self) -> str | None:
        """Obtiene una credencial inyectada o, por compatibilidad, del entorno."""
        if self._api_key_getter:
            return self._api_key_getter()
        return os.environ.get("OPENAI_API_KEY", "").strip() or None

    def status(self) -> dict[str, Any]:
        """Resume ejecutables, modelos, rutas y servicios disponibles."""
        models = self.list_local_models()
        cli = self.whisper_command()
        return {
            "local": bool(cli and models),
            "localCli": bool(cli),
            "localModels": models,
            "modelPaths": self.model_path_status(),
            "openai": bool(self._api_key()),
            "ffmpeg": bool(self.find_ffmpeg()),
        }

    def transcribe(
        self,
        audio_path: Path,
        *,
        provider: str,
        model: str,
        language: str,
        device: str = "auto",
        compute_type: str = "int8",
        progress: ProgressCallback | None = None,
        cancel_event: Event | None = None,
    ) -> dict[str, Any]:
        """Valida proveedor y dirige la solicitud al adaptador correspondiente."""
        _ensure_not_cancelled(cancel_event)
        if provider in {"local", "faster-whisper"}:
            return self._transcribe_local(audio_path, model, language, device, compute_type, progress, cancel_event)
        if provider == "openai":
            return self._transcribe_openai(audio_path, model, language, progress, cancel_event)
        raise TranscriptionError("Selecciona Whisper local u OpenAI para transcribir.", "provider_required", 409)

    def _resolve_model_dir(self, model: str) -> Path:
        """Resuelve un modelo descubierto sin aceptar rutas arbitrarias del cliente."""
        models = self.list_local_models()
        by_identifier = next((entry for entry in models if entry["id"] == model), None)
        if by_identifier:
            return Path(by_identifier["path"])
        if not MODEL_PATTERN.fullmatch(model):
            raise TranscriptionError("El nombre del modelo local no es valido.", "invalid_model")
        folded = model.casefold()
        matches = [
            entry
            for entry in models
            if entry["name"].casefold() == folded
            or entry["name"].casefold().removeprefix("faster-whisper-") == folded
        ]
        if matches:
            return Path(matches[0]["path"])
        roots = ", ".join(str(path) for path in self._model_roots)
        raise TranscriptionError(f"No se encontro el modelo {model!r} en: {roots}.", "model_not_found", 409)

    def _run_process(
        self,
        command: list[str],
        *,
        cancel_event: Event | None,
        timeout_seconds: float,
        environment: dict[str, str] | None = None,
    ) -> tuple[int, str, str]:
        """Ejecuta sin shell, vigila cancelacion/timeout y captura salida UTF-8."""
        creation_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        started = time.monotonic()
        try:
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=environment,
                creationflags=creation_flags,
            )
        except OSError as error:
            raise TranscriptionError(f"No se pudo iniciar el proceso de audio: {error}", "process_start_failed") from error
        while True:
            try:
                stdout, stderr = process.communicate(timeout=0.3)
                return process.returncode, stdout, stderr
            except subprocess.TimeoutExpired:
                if cancel_event and cancel_event.is_set():
                    process.terminate()
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        process.kill()
                    raise TranscriptionError("La transcripcion fue cancelada.", "transcription_cancelled", 409)
                if time.monotonic() - started > timeout_seconds:
                    process.kill()
                    raise TranscriptionError("El proceso de transcripcion excedio el tiempo permitido.", "transcription_timeout")

    def _transcribe_local(
        self,
        audio_path: Path,
        model: str,
        language: str,
        device: str,
        compute_type: str,
        progress: ProgressCallback | None,
        cancel_event: Event | None,
        *,
        retried_on_cpu: bool = False,
    ) -> dict[str, Any]:
        """Ejecuta faster-whisper y reintenta en CPU int8 ante fallos CUDA conocidos."""
        cli_command = self.whisper_command()
        if not cli_command:
            raise TranscriptionError(
                "No se encontro whisper-ctranslate2. Instalalo o define WNOTEBOOK_WHISPER_CLI.",
                "local_cli_missing",
                409,
            )
        model_dir = self._resolve_model_dir(model)
        device = device if device in VALID_DEVICES else "auto"
        compute_type = compute_type if compute_type in VALID_COMPUTE_TYPES else "int8"
        _report(progress, "loading_model", 0.12, f"Cargando {model_dir.name}")

        with tempfile.TemporaryDirectory(prefix="wn-transcript-") as output_directory:
            command = [
                *cli_command,
                str(audio_path),
                "--output_format",
                "txt",
                "--output_dir",
                output_directory,
                "--model_directory",
                str(model_dir),
                "--compute_type",
                compute_type,
                "--device",
                device,
            ]
            if language and language != "auto":
                command.extend(["--language", language])
            environment = os.environ.copy()
            if device == "cpu":
                environment["CT2_FORCE_CPU"] = "1"
            _report(progress, "transcribing", 0.24, "Whisper local esta procesando el audio")
            return_code, stdout, stderr = self._run_process(
                command,
                cancel_event=cancel_event,
                timeout_seconds=4 * 60 * 60,
                environment=environment,
            )
            output_files = list(Path(output_directory).glob("*.txt"))
            if output_files:
                text = output_files[0].read_text(encoding="utf-8", errors="replace").strip()
                _report(progress, "finishing", 0.96, "Preparando la transcripcion")
                return {
                    "text": text,
                    "segments": [],
                    "language": language,
                    "provider": "faster-whisper",
                    "model": model_dir.name,
                    "device": device,
                    "computeType": compute_type,
                    "chunks": 1,
                }

            logs = f"{stdout}\n{stderr}".strip()
            lower_logs = logs.casefold()
            cuda_failure = any(
                token in lower_logs
                for token in (
                    "cudnn",
                    "cublas",
                    "cuda error",
                    "cuda runtime",
                    "cannot load symbol cudnn",
                )
            )
            if not retried_on_cpu and device != "cpu" and cuda_failure:
                _report(progress, "fallback", 0.18, "CUDA no esta disponible; reintentando con CPU")
                return self._transcribe_local(
                    audio_path,
                    model,
                    language,
                    "cpu",
                    "int8",
                    progress,
                    cancel_event,
                    retried_on_cpu=True,
                )
            diagnostic = logs[-1200:] if logs else f"Codigo de salida {return_code}."
            raise TranscriptionError(f"Whisper local no produjo una transcripcion. {diagnostic}", "local_cli_failed")

    def _probe_duration(self, audio_path: Path, cancel_event: Event | None) -> float:
        """Mide segundos con ffprobe y devuelve cero cuando no puede determinarlos."""
        ffprobe = self.find_ffprobe()
        if not ffprobe:
            return 0.0
        return_code, stdout, _ = self._run_process(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(audio_path),
            ],
            cancel_event=cancel_event,
            timeout_seconds=60,
        )
        if return_code != 0:
            return 0.0
        try:
            return max(0.0, float(stdout.strip()))
        except ValueError:
            return 0.0

    def _prepare_remote_parts(
        self,
        audio_path: Path,
        work_dir: Path,
        progress: ProgressCallback | None,
        cancel_event: Event | None,
        max_part_seconds: float = REMOTE_PART_SECONDS,
    ) -> list[tuple[Path, float, float]]:
        """Convierte y fragmenta una copia para respetar limites de bytes y duracion."""
        suffix = audio_path.suffix.casefold()
        duration = self._probe_duration(audio_path, cancel_event)
        if (
            audio_path.stat().st_size <= OPENAI_PART_BYTES
            and suffix in OPENAI_INPUT_SUFFIXES
            and (duration <= 0 or duration <= max_part_seconds)
        ):
            return [(audio_path, 0.0, duration)]

        ffmpeg = self.find_ffmpeg()
        if not ffmpeg:
            raise TranscriptionError(
                "El audio supera 25 MB o usa un formato que requiere conversion. Instala FFmpeg o define WNOTEBOOK_FFMPEG.",
                "ffmpeg_required",
                409,
            )
        _report(progress, "optimizing", 0.08, "Optimizando una copia temporal para voz")
        compressed = work_dir / "speech.webm"
        return_code, _, stderr = self._run_process(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(audio_path),
                "-vn",
                "-map_metadata",
                "-1",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "libopus",
                "-b:a",
                "32k",
                str(compressed),
            ],
            cancel_event=cancel_event,
            timeout_seconds=4 * 60 * 60,
        )
        if return_code != 0 or not compressed.is_file():
            raise TranscriptionError(f"FFmpeg no pudo preparar el audio. {stderr[-900:]}", "audio_conversion_failed")
        duration = self._probe_duration(compressed, cancel_event)
        if compressed.stat().st_size <= OPENAI_PART_BYTES and duration <= max_part_seconds:
            return [(compressed, 0.0, duration)]
        if duration <= 0:
            raise TranscriptionError("No se pudo medir el audio para dividirlo de forma segura.", "audio_duration_unknown")

        parts: list[tuple[Path, float, float]] = []
        start = 0.0
        index = 0
        while start < duration:
            _ensure_not_cancelled(cancel_event)
            end = min(duration, start + max_part_seconds)
            part = work_dir / f"part-{index:03d}.webm"
            _report(progress, "splitting", 0.14, f"Preparando parte {index + 1}")
            return_code, _, stderr = self._run_process(
                [
                    ffmpeg,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-ss",
                    f"{start:.3f}",
                    "-i",
                    str(compressed),
                    "-t",
                    f"{end - start:.3f}",
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-c:a",
                    "libopus",
                    "-b:a",
                    "32k",
                    str(part),
                ],
                cancel_event=cancel_event,
                timeout_seconds=30 * 60,
            )
            if return_code != 0 or not part.is_file() or part.stat().st_size > OPENAI_PART_BYTES:
                raise TranscriptionError(f"No se pudo crear una parte valida del audio. {stderr[-900:]}", "audio_split_failed")
            parts.append((part, start, end))
            if end >= duration:
                break
            start = max(start + 1.0, end - REMOTE_OVERLAP_SECONDS)
            index += 1
        return parts

    def _openai_request(
        self,
        audio_path: Path,
        *,
        model: str,
        language: str,
        prompt: str,
        api_key: str,
    ) -> dict[str, Any]:
        """Envia una parte multipart y traduce respuestas HTTP a errores de dominio."""
        boundary = f"----WhisperNotebook{uuid.uuid4().hex}"
        response_format = "verbose_json" if model == "whisper-1" else "diarized_json" if model == "gpt-4o-transcribe-diarize" else "json"
        fields: list[tuple[str, str]] = [("model", model), ("response_format", response_format)]
        if language and language != "auto":
            fields.append(("language", language))
        if prompt and model != "gpt-4o-transcribe-diarize":
            fields.append(("prompt", prompt[-1200:]))
        if model == "whisper-1":
            fields.append(("timestamp_granularities[]", "segment"))
        if model == "gpt-4o-transcribe-diarize":
            fields.append(("chunking_strategy", "auto"))

        chunks: list[bytes] = []
        for key, value in fields:
            chunks.extend(
                [
                    f"--{boundary}\r\n".encode(),
                    f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode(),
                    value.encode("utf-8"),
                    b"\r\n",
                ]
            )
        mime_type = mimetypes.guess_type(audio_path.name)[0] or "application/octet-stream"
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="file"; filename="{audio_path.name}"\r\n'.encode("utf-8"),
                f"Content-Type: {mime_type}\r\n\r\n".encode(),
                audio_path.read_bytes(),
                b"\r\n",
                f"--{boundary}--\r\n".encode(),
            ]
        )
        body = b"".join(chunks)
        base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        request = urllib.request.Request(
            f"{base_url}/audio/transcriptions",
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "Content-Length": str(len(body)),
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=60 * 60) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            try:
                message = json.loads(detail).get("error", {}).get("message", detail)
            except json.JSONDecodeError:
                message = detail
            if error.code == 413:
                message = "El proveedor rechazó una parte por tamaño aunque ya estaba optimizada. Intenta de nuevo o usa otro motor."
            raise TranscriptionError(f"OpenAI rechazo la transcripcion: {message}", "openai_error", error.code) from error
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            raise TranscriptionError(f"No se pudo completar la transcripcion remota: {error}", "openai_error") from error

    def _transcribe_openai(
        self,
        audio_path: Path,
        model: str,
        language: str,
        progress: ProgressCallback | None,
        cancel_event: Event | None,
    ) -> dict[str, Any]:
        """Transcribe partes, reintenta repeticiones sin contexto y recompone bordes."""
        api_key = self._api_key()
        if not api_key:
            raise TranscriptionError("Configura una API key de OpenAI en Ajustes.", "openai_key_missing", 409)
        if model not in OPENAI_MODELS:
            raise TranscriptionError("El modelo de OpenAI no esta permitido.", "invalid_model")

        with tempfile.TemporaryDirectory(prefix="wn-remote-") as directory:
            max_part_seconds = DIARIZED_PART_SECONDS if model == "gpt-4o-transcribe-diarize" else REMOTE_PART_SECONDS
            parts = self._prepare_remote_parts(
                audio_path,
                Path(directory),
                progress,
                cancel_event,
                max_part_seconds=max_part_seconds,
            )
            merged_text = ""
            merged_segments: list[dict[str, Any]] = []
            detected_language = language
            warnings: list[str] = []
            for index, (part, start, end) in enumerate(parts):
                _ensure_not_cancelled(cancel_event)
                ratio = index / max(1, len(parts))
                _report(
                    progress,
                    "uploading",
                    0.2 + ratio * 0.7,
                    f"Enviando parte {index + 1} de {len(parts)}",
                )
                payload = self._openai_request(
                    part,
                    model=model,
                    language=language,
                    prompt=merged_text[-1200:],
                    api_key=api_key,
                )
                text = str(payload.get("text") or "").strip()
                if _has_pathological_repetition(text):
                    _report(
                        progress,
                        "retrying",
                        0.2 + ratio * 0.7,
                        f"Reintentando parte {index + 1} por repetición anómala",
                    )
                    payload = self._openai_request(
                        part,
                        model=model,
                        language=language,
                        prompt="",
                        api_key=api_key,
                    )
                    text = str(payload.get("text") or "").strip()
                    warnings.append(f"La parte {index + 1} se reintentó por repetición anómala.")
                    if _has_pathological_repetition(text):
                        raise TranscriptionError(
                            f"El proveedor repitió texto de forma anómala en la parte {index + 1}; no se guardó una transcripción corrupta.",
                            "transcription_repetition_detected",
                        )
                if not text:
                    raise TranscriptionError(f"OpenAI devolvio vacia la parte {index + 1}.", "empty_transcription")
                merged_text = _merge_transcript(merged_text, text)
                detected_language = payload.get("language") or detected_language
                source_segments = payload.get("segments") if isinstance(payload.get("segments"), list) else []
                if source_segments:
                    for source in source_segments:
                        segment = dict(source) if isinstance(source, dict) else {"text": str(source)}
                        if isinstance(segment.get("start"), (int, float)):
                            segment["start"] = float(segment["start"]) + start
                        if isinstance(segment.get("end"), (int, float)):
                            segment["end"] = float(segment["end"]) + start
                        merged_segments.append(segment)
                else:
                    merged_segments.append(
                        {
                            "start": start,
                            "end": end if end > start else None,
                            "text": text,
                            "source": "remote-chunk",
                        }
                    )
                _report(
                    progress,
                    "transcribing",
                    0.2 + ((index + 1) / len(parts)) * 0.7,
                    f"Parte {index + 1} de {len(parts)} completada",
                )
        _report(progress, "merging", 0.96, "Uniendo la transcripcion")
        return {
            "text": merged_text,
            "segments": merged_segments,
            "language": detected_language,
            "provider": "openai",
            "model": model,
            "chunks": len(parts),
            "warnings": warnings,
        }

    def verify_openai_key(self) -> dict[str, Any]:
        """Consulta un endpoint ligero de OpenAI para validar la credencial vigente."""
        api_key = self._api_key()
        if not api_key:
            raise TranscriptionError("Configura una API key antes de comprobarla.", "openai_key_missing", 409)
        base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        request = urllib.request.Request(
            f"{base_url}/models",
            headers={"Authorization": f"Bearer {api_key}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                if response.status >= 400:
                    raise TranscriptionError("El proveedor rechazo la credencial.", "openai_key_invalid", response.status)
        except urllib.error.HTTPError as error:
            raise TranscriptionError("OpenAI rechazo la API key.", "openai_key_invalid", error.code) from error
        except (urllib.error.URLError, TimeoutError) as error:
            raise TranscriptionError(f"No se pudo contactar a OpenAI: {error}", "openai_unreachable", 503) from error
        return {"valid": True}
