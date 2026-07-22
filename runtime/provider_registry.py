"""Catalogo estable que desacopla la API de los motores de transcripcion."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
from pathlib import Path
from threading import Event
from typing import Any, Callable

from runtime.transcribers_v2 import (
    OPENAI_MODELS,
    ProgressCallback,
    TranscriberRegistry,
    TranscriptionError,
    _ensure_not_cancelled,
    _report,
)


def _capabilities(
    *,
    cost: str,
    privacy: str,
    speed: str,
    diarization: bool,
    long_audio: bool,
    chunking: str,
    hardware: str,
    platforms: list[str],
) -> dict[str, Any]:
    """Traduce capacidades internas a la forma camelCase consumida por la UI."""
    return {
        "cost": cost,
        "privacy": privacy,
        "speed": speed,
        "diarization": diarization,
        "longAudio": long_audio,
        "chunking": chunking,
        "hardware": hardware,
        "platforms": platforms,
    }


class ProviderRegistry:
    """Cataloga, detecta y enruta motores sin filtrar detalles a los trabajos."""

    def __init__(self, project_root: Path, api_key_getter: Callable[[], str | None] | None = None) -> None:
        """Inicializa el nucleo compartido y su proveedor seguro de API keys."""
        self.project_root = project_root.resolve()
        self.core = TranscriberRegistry(self.project_root, api_key_getter)

    def configure_model_paths(self, paths: list[str] | None) -> None:
        """Propaga al nucleo la prioridad configurada de carpetas de modelos."""
        self.core.configure_model_paths(paths)

    def find_ffmpeg(self) -> str | None:
        """Expone descubrimiento de FFmpeg a servicios que comparten el registro."""
        return self.core.find_ffmpeg()

    def _whisper_cpp_models(self) -> list[dict[str, str]]:
        """Descubre GGML/GGUF, elimina duplicados y crea IDs independientes de ruta."""
        models: list[dict[str, str]] = []
        seen: set[str] = set()
        seen_names: set[str] = set()
        for root in self.core.model_roots:
            if not root.is_dir():
                continue
            candidates: list[Path] = []
            try:
                candidates.extend(path for path in root.iterdir() if path.is_file())
                directories = [path for path in root.iterdir() if path.is_dir()][:256]
            except OSError:
                directories = []
            for directory in directories:
                try:
                    candidates.extend(path for path in directory.iterdir() if path.is_file())
                except OSError:
                    continue
            for path in candidates[:2048]:
                name = path.name.casefold()
                if not name.startswith("ggml-") or path.suffix.casefold() not in {".bin", ".gguf"}:
                    continue
                resolved = path.resolve()
                normalized = os.path.normcase(str(resolved))
                if normalized in seen:
                    continue
                canonical_name = path.stem.removeprefix("ggml-").casefold()
                if canonical_name in seen_names:
                    continue
                seen.add(normalized)
                seen_names.add(canonical_name)
                identifier = "wcpp_" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]
                models.append(
                    {
                        "id": identifier,
                        "name": path.stem.removeprefix("ggml-"),
                        "canonicalName": canonical_name,
                        "path": str(resolved),
                        "root": str(root),
                    }
                )
        return models

    def find_whisper_cpp(self) -> str | None:
        """Busca whisper-cli en configuracion, herramientas integradas y PATH."""
        executable_names = ["whisper-cli.exe", "main.exe"] if os.name == "nt" else ["whisper-cli", "main"]
        configured = os.environ.get("WNOTEBOOK_WHISPER_CPP")
        candidates: list[Path | str] = []
        if configured:
            candidates.append(Path(os.path.expandvars(configured)).expanduser())
        for executable in executable_names:
            candidates.extend(
                [
                    self.project_root / "tools" / "whisper.cpp" / executable,
                    self.project_root / "tools" / "whisper.cpp" / "bin" / executable,
                    self.project_root / "runtime" / "bin" / executable,
                ]
            )
            resolved = shutil.which(executable)
            if resolved:
                candidates.append(resolved)
        for candidate in candidates:
            if Path(candidate).is_file():
                return str(Path(candidate).resolve())
        return None

    def engines(self) -> list[dict[str, Any]]:
        """Construye descriptores de disponibilidad, modelos y capacidades de la UI."""
        faster_models = self.core.list_local_models()
        whisper_cpp_models = self._whisper_cpp_models()
        faster_cli = self.core.find_whisper_cli()
        whisper_cpp_cli = self.find_whisper_cpp()
        openai_ready = bool(self.core._api_key())
        openai_models = [
            {
                "id": model,
                "name": model,
                "label": f"{model} · diarización experimental" if model == "gpt-4o-transcribe-diarize" else model,
                "diarization": model == "gpt-4o-transcribe-diarize",
                "recommendedMaxPartMinutes": 10 if model == "gpt-4o-transcribe-diarize" else 15,
            }
            for model in sorted(OPENAI_MODELS)
        ]
        return [
            {
                "id": "faster-whisper",
                "label": "faster-whisper",
                "kind": "local",
                "available": bool(faster_cli and faster_models),
                "reason": None if faster_cli and faster_models else "Falta el ejecutable o un modelo CTranslate2",
                "models": faster_models,
                "capabilities": _capabilities(
                    cost="free",
                    privacy="local",
                    speed="hardware-dependent",
                    diarization=False,
                    long_audio=True,
                    chunking="engine",
                    hardware="CPU o CUDA",
                    platforms=["windows", "macos", "linux"],
                ),
            },
            {
                "id": "whisper-cpp",
                "label": "whisper.cpp",
                "kind": "local",
                "available": bool(whisper_cpp_cli and whisper_cpp_models),
                "reason": None if whisper_cpp_cli and whisper_cpp_models else "Falta whisper-cli o un modelo GGML/GGUF",
                "models": whisper_cpp_models,
                "capabilities": _capabilities(
                    cost="free",
                    privacy="local",
                    speed="efficient-cpu",
                    diarization=False,
                    long_audio=True,
                    chunking="engine",
                    hardware="CPU; modelos cuantizados recomendados",
                    platforms=["windows", "macos", "linux"],
                ),
            },
            {
                "id": "openai",
                "label": "OpenAI",
                "kind": "cloud",
                "available": openai_ready,
                "reason": None if openai_ready else "Falta una API key",
                "models": openai_models,
                "capabilities": _capabilities(
                    cost="paid",
                    privacy="cloud",
                    speed="fast",
                    diarization=True,
                    long_audio=True,
                    chunking="application",
                    hardware="Conexión a Internet",
                    platforms=["windows", "macos", "linux", "web"],
                ),
            },
        ]

    def status(self) -> dict[str, Any]:
        """Resume el catalogo y conserva campos de compatibilidad para el frontend."""
        engines = self.engines()
        faster = next(engine for engine in engines if engine["id"] == "faster-whisper")
        whisper_cpp = next(engine for engine in engines if engine["id"] == "whisper-cpp")
        openai = next(engine for engine in engines if engine["id"] == "openai")
        path_status = self.core.model_path_status()
        cpp_models = whisper_cpp["models"]
        for path in path_status:
            path["modelCount"] += sum(
                1
                for model in cpp_models
                if os.path.normcase(model["root"]) == os.path.normcase(path["path"])
            )
        return {
            "engines": engines,
            "local": bool(faster["available"] or whisper_cpp["available"]),
            "localCli": bool(self.core.find_whisper_cli() or self.find_whisper_cpp()),
            "localModels": faster["models"],
            "whisperCppModels": whisper_cpp["models"],
            "modelPaths": path_status,
            "openai": bool(openai["available"]),
            "ffmpeg": bool(self.core.find_ffmpeg()),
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
        """Normaliza el ID y delega en faster-whisper, OpenAI o whisper.cpp."""
        provider = "faster-whisper" if provider == "local" else provider
        if provider == "faster-whisper":
            return self.core.transcribe(
                audio_path,
                provider=provider,
                model=model,
                language=language,
                device=device,
                compute_type=compute_type,
                progress=progress,
                cancel_event=cancel_event,
            )
        if provider == "openai":
            return self.core.transcribe(
                audio_path,
                provider=provider,
                model=model,
                language=language,
                device=device,
                compute_type=compute_type,
                progress=progress,
                cancel_event=cancel_event,
            )
        if provider == "whisper-cpp":
            return self._transcribe_whisper_cpp(audio_path, model, language, progress, cancel_event)
        raise TranscriptionError("El motor de transcripción no está registrado.", "provider_required", 409)

    def _resolve_whisper_cpp_model(self, identifier: str) -> Path:
        """Resuelve solo modelos descubiertos, por ID estable o nombre canonico."""
        models = self._whisper_cpp_models()
        match = next(
            (
                model
                for model in models
                if model["id"] == identifier or model["name"].casefold() == identifier.casefold()
            ),
            None,
        )
        if not match:
            raise TranscriptionError("No se encontró el modelo cuantizado de whisper.cpp.", "model_not_found", 409)
        return Path(match["path"])

    def _transcribe_whisper_cpp(
        self,
        audio_path: Path,
        model: str,
        language: str,
        progress: ProgressCallback | None,
        cancel_event: Event | None,
    ) -> dict[str, Any]:
        """Prepara WAV si hace falta, ejecuta whisper-cli y normaliza su texto."""
        executable = self.find_whisper_cpp()
        if not executable:
            raise TranscriptionError("No se encontró whisper-cli.", "whisper_cpp_missing", 409)
        model_path = self._resolve_whisper_cpp_model(model)
        _ensure_not_cancelled(cancel_event)
        with tempfile.TemporaryDirectory(prefix="wn-whisper-cpp-") as directory:
            work_dir = Path(directory)
            prepared = audio_path
            ffmpeg = self.core.find_ffmpeg()
            if ffmpeg:
                prepared = work_dir / "input.wav"
                _report(progress, "optimizing", 0.08, "Preparando audio para whisper.cpp")
                code, _, stderr = self.core._run_process(
                    [
                        ffmpeg,
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-y",
                        "-i",
                        str(audio_path),
                        "-vn",
                        "-ac",
                        "1",
                        "-ar",
                        "16000",
                        "-c:a",
                        "pcm_s16le",
                        str(prepared),
                    ],
                    cancel_event=cancel_event,
                    timeout_seconds=4 * 60 * 60,
                )
                if code != 0:
                    raise TranscriptionError(f"FFmpeg no pudo preparar el audio. {stderr[-800:]}", "audio_conversion_failed")
            elif audio_path.suffix.casefold() != ".wav":
                raise TranscriptionError("whisper.cpp necesita WAV o FFmpeg para convertir el audio.", "ffmpeg_required", 409)

            output_base = work_dir / "transcript"
            command = [
                executable,
                "-m",
                str(model_path),
                "-f",
                str(prepared),
                "-otxt",
                "-of",
                str(output_base),
            ]
            if language and language != "auto":
                command.extend(["-l", language])
            threads = os.environ.get("WNOTEBOOK_WHISPER_CPP_THREADS", "").strip()
            if threads.isdigit() and 1 <= int(threads) <= 128:
                command.extend(["-t", threads])
            _report(progress, "loading_model", 0.14, f"Cargando {model_path.name}")
            _report(progress, "transcribing", 0.24, "whisper.cpp está procesando el audio")
            code, stdout, stderr = self.core._run_process(
                command,
                cancel_event=cancel_event,
                timeout_seconds=4 * 60 * 60,
            )
            output_path = output_base.with_suffix(".txt")
            if code != 0 or not output_path.is_file():
                diagnostic = f"{stdout}\n{stderr}".strip()[-1200:]
                raise TranscriptionError(f"whisper.cpp no produjo una transcripción. {diagnostic}", "whisper_cpp_failed")
            text = output_path.read_text(encoding="utf-8", errors="replace").strip()
            if not text:
                raise TranscriptionError("whisper.cpp devolvió una transcripción vacía.", "empty_transcription")
            _report(progress, "finishing", 0.96, "Preparando la transcripción")
            return {
                "text": text,
                "segments": [],
                "language": language,
                "provider": "whisper-cpp",
                "model": model_path.name,
                "chunks": 1,
            }

    def verify_openai_key(self) -> dict[str, Any]:
        """Delega una comprobacion minima de la credencial en el adaptador remoto."""
        return self.core.verify_openai_key()
