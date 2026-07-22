"""Adaptador Beta 1 conservado como referencia; el host usa transcribers_v2."""

from __future__ import annotations

import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any


MODEL_PATTERN = re.compile(r"^[a-zA-Z0-9._-]{1,100}$")
VALID_DEVICES = {"auto", "cpu", "cuda"}
VALID_COMPUTE_TYPES = {"int8", "float16", "float32"}
OPENAI_MODELS = {"gpt-4o-mini-transcribe", "gpt-4o-transcribe", "whisper-1"}


class TranscriptionError(Exception):
    """Version historica del error normalizado de transcripcion."""

    def __init__(self, message: str, code: str = "transcription_failed", status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


class TranscriberRegistry:
    """Implementacion previa con una sola carpeta local y sin cola de progreso."""

    def __init__(self, project_root: Path) -> None:
        """Fija la carpeta historica models/faster-whisper."""
        self.project_root = project_root.resolve()
        self.models_dir = self.project_root / "models" / "faster-whisper"
        self.models_dir.mkdir(parents=True, exist_ok=True)

    def list_local_models(self) -> list[str]:
        """Lista subdirectorios sin validar el contenido del modelo."""
        try:
            return sorted(path.name for path in self.models_dir.iterdir() if path.is_dir())
        except OSError:
            return []

    def find_whisper_cli(self) -> str | None:
        """Busca el ejecutable local en ubicaciones habituales y PATH."""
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

    def status(self) -> dict[str, Any]:
        """Devuelve las capacidades basicas del adaptador historico."""
        models = self.list_local_models()
        cli = self.find_whisper_cli()
        return {
            "local": bool(cli and models),
            "localCli": bool(cli),
            "localModels": models,
            "openai": bool(os.environ.get("OPENAI_API_KEY")),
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
    ) -> dict[str, Any]:
        """Enruta entre el CLI local antiguo y la API remota."""
        if provider == "local":
            return self._transcribe_local(audio_path, model, language, device, compute_type)
        if provider == "openai":
            return self._transcribe_openai(audio_path, model, language)
        raise TranscriptionError("Selecciona Whisper local u OpenAI para transcribir.", "provider_required", 409)

    def _resolve_model_dir(self, model: str) -> Path:
        """Resuelve un nombre simple exclusivamente bajo la carpeta de modelos."""
        if not MODEL_PATTERN.fullmatch(model):
            raise TranscriptionError("El nombre del modelo local no es válido.", "invalid_model")
        directories = [path for path in self.models_dir.iterdir() if path.is_dir()]
        exact = next((path for path in directories if path.name.casefold() == model.casefold()), None)
        if exact:
            return exact
        aliases = [path for path in directories if path.name.casefold().removeprefix("faster-whisper-") == model.casefold()]
        if len(aliases) == 1:
            return aliases[0]
        raise TranscriptionError(
            f"No se encontró el modelo {model!r} en {self.models_dir}.",
            "model_not_found",
            409,
        )

    def _transcribe_local(
        self,
        audio_path: Path,
        model: str,
        language: str,
        device: str,
        compute_type: str,
        *,
        retried_on_cpu: bool = False,
    ) -> dict[str, Any]:
        """Ejecuta whisper-ctranslate2 y aplica el fallback CPU original."""
        cli = self.find_whisper_cli()
        if not cli:
            raise TranscriptionError(
                "No se encontró whisper-ctranslate2. Instálalo en el entorno de Python o define WNOTEBOOK_WHISPER_CLI.",
                "local_cli_missing",
                409,
            )
        model_dir = self._resolve_model_dir(model)
        device = device if device in VALID_DEVICES else "auto"
        compute_type = compute_type if compute_type in VALID_COMPUTE_TYPES else "int8"

        with tempfile.TemporaryDirectory(prefix="wn-transcript-") as output_directory:
            command = [
                cli,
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
            creation_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            try:
                process = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=4 * 60 * 60,
                    env=environment,
                    creationflags=creation_flags,
                    check=False,
                )
            except subprocess.TimeoutExpired as error:
                raise TranscriptionError("La transcripción local excedió cuatro horas.", "transcription_timeout") from error
            except OSError as error:
                raise TranscriptionError(f"No se pudo iniciar Whisper local: {error}", "local_cli_failed") from error

            output_files = list(Path(output_directory).glob("*.txt"))
            if output_files:
                text = output_files[0].read_text(encoding="utf-8", errors="replace").strip()
                return {
                    "text": text,
                    "segments": [],
                    "language": language,
                    "provider": "local",
                    "model": model_dir.name,
                    "device": device,
                    "computeType": compute_type,
                }

            logs = f"{process.stdout}\n{process.stderr}".strip()
            lower_logs = logs.casefold()
            cuda_failure = any(token in lower_logs for token in ("cudnn", "cuda error", "cannot load symbol cudnn"))
            if not retried_on_cpu and device != "cpu" and cuda_failure:
                return self._transcribe_local(
                    audio_path,
                    model,
                    language,
                    "cpu",
                    "int8",
                    retried_on_cpu=True,
                )
            diagnostic = logs[-1200:] if logs else f"Código de salida {process.returncode}."
            raise TranscriptionError(f"Whisper local no produjo una transcripción. {diagnostic}", "local_cli_failed")

    def _transcribe_openai(self, audio_path: Path, model: str, language: str) -> dict[str, Any]:
        """Construye la solicitud multipart historica para un unico archivo."""
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise TranscriptionError("OPENAI_API_KEY no está configurada en el proceso local.", "openai_key_missing", 409)
        if model not in OPENAI_MODELS:
            raise TranscriptionError("El modelo de OpenAI no está permitido.", "invalid_model")

        boundary = f"----WhisperNotebook{uuid.uuid4().hex}"
        file_name = audio_path.name
        mime_type = mimetypes.guess_type(file_name)[0] or "application/octet-stream"
        fields = {"model": model, "response_format": "json"}
        if language and language != "auto":
            fields["language"] = language

        chunks: list[bytes] = []
        for key, value in fields.items():
            chunks.extend(
                [
                    f"--{boundary}\r\n".encode(),
                    f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode(),
                    str(value).encode("utf-8"),
                    b"\r\n",
                ]
            )
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="file"; filename="{file_name}"\r\n'.encode("utf-8"),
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
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            try:
                message = json.loads(detail).get("error", {}).get("message", detail)
            except json.JSONDecodeError:
                message = detail
            raise TranscriptionError(f"OpenAI rechazó la transcripción: {message}", "openai_error", error.code) from error
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            raise TranscriptionError(f"No se pudo completar la transcripción remota: {error}", "openai_error") from error

        text = str(payload.get("text") or "").strip()
        if not text:
            raise TranscriptionError("OpenAI devolvió una transcripción vacía.", "empty_transcription")
        return {
            "text": text,
            "segments": payload.get("segments") if isinstance(payload.get("segments"), list) else [],
            "language": payload.get("language") or language,
            "provider": "openai",
            "model": model,
        }
