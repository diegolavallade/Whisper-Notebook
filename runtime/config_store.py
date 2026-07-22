"""Persistencia, valores predeterminados y validacion de ajustes del host."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any


DEFAULT_CONFIG: dict[str, Any] = {
    "provider": "manual",
    "language": "auto",
    "localModel": "tiny",
    "whisperCppModel": "",
    "localDevice": "auto",
    "computeType": "int8",
    "openaiModel": "gpt-4o-mini-transcribe",
    "openAfterSave": True,
    "confirmDelete": True,
    "trashEnabled": True,
    "libraryView": "list",
    "notificationHistoryEnabled": True,
    "soundsEnabled": True,
    "soundVolume": 0.45,
    "libraryPath": "",
    "modelPaths": [],
}

VALID_PROVIDERS = {"manual", "faster-whisper", "whisper-cpp", "openai"}
VALID_LANGUAGES = {"auto", "es", "en", "fr", "de", "it", "pt", "ru", "zh", "ja", "ko"}
VALID_DEVICES = {"auto", "cpu", "cuda"}
VALID_COMPUTE_TYPES = {"int8", "float16", "float32"}
VALID_OPENAI_MODELS = {
    "gpt-4o-mini-transcribe",
    "gpt-4o-transcribe",
    "gpt-4o-transcribe-diarize",
    "whisper-1",
}


class ConfigStore:
    """Guarda settings.json de forma atomica y devuelve siempre datos saneados."""

    def __init__(self, data_root: Path) -> None:
        """Ubica el archivo de configuracion bajo el directorio de datos."""
        self.directory = data_root / "config"
        self.path = self.directory / "settings.json"
        self.directory.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def load(self) -> dict[str, Any]:
        """Carga ajustes o recupera los predeterminados si el archivo no es valido."""
        with self._lock:
            if not self.path.exists():
                return dict(DEFAULT_CONFIG)
            try:
                value = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return dict(DEFAULT_CONFIG)
            return self._sanitize({**DEFAULT_CONFIG, **value})

    def save(self, value: dict[str, Any]) -> dict[str, Any]:
        """Mezcla, valida y reemplaza settings.json mediante un temporal sincronizado."""
        with self._lock:
            config = self._sanitize({**self.load(), **value})
            fd, temporary_name = tempfile.mkstemp(prefix="settings-", suffix=".tmp", dir=self.directory)
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                    json.dump(config, handle, ensure_ascii=False, indent=2)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary_name, self.path)
            finally:
                if os.path.exists(temporary_name):
                    os.unlink(temporary_name)
            return config

    @staticmethod
    def _sanitize(value: dict[str, Any]) -> dict[str, Any]:
        """Aplica listas permitidas, limites y compatibilidad con claves antiguas."""
        provider = str(value.get("provider", DEFAULT_CONFIG["provider"]))
        if provider == "local":
            provider = "faster-whisper"
        language = str(value.get("language", DEFAULT_CONFIG["language"]))
        local_device = str(value.get("localDevice", DEFAULT_CONFIG["localDevice"]))
        compute_type = str(value.get("computeType", DEFAULT_CONFIG["computeType"]))
        openai_model = str(value.get("openaiModel", DEFAULT_CONFIG["openaiModel"]))
        local_model = str(value.get("localModel", DEFAULT_CONFIG["localModel"]))
        whisper_cpp_model = str(value.get("whisperCppModel", DEFAULT_CONFIG["whisperCppModel"]))
        library_path = ConfigStore._sanitize_path(value.get("libraryPath", ""))
        model_paths = ConfigStore._sanitize_paths(value.get("modelPaths", []))
        try:
            sound_volume = float(value.get("soundVolume", DEFAULT_CONFIG["soundVolume"]))
        except (TypeError, ValueError):
            sound_volume = float(DEFAULT_CONFIG["soundVolume"])

        if not local_model or len(local_model) > 100 or any(char in local_model for char in ("/", "\\", "..")):
            local_model = str(DEFAULT_CONFIG["localModel"])
        if len(whisper_cpp_model) > 100 or any(char in whisper_cpp_model for char in ("/", "\\", "..")):
            whisper_cpp_model = ""

        return {
            "provider": provider if provider in VALID_PROVIDERS else DEFAULT_CONFIG["provider"],
            "language": language if language in VALID_LANGUAGES else DEFAULT_CONFIG["language"],
            "localModel": local_model,
            "whisperCppModel": whisper_cpp_model,
            "localDevice": local_device if local_device in VALID_DEVICES else DEFAULT_CONFIG["localDevice"],
            "computeType": compute_type if compute_type in VALID_COMPUTE_TYPES else DEFAULT_CONFIG["computeType"],
            "openaiModel": openai_model if openai_model in VALID_OPENAI_MODELS else DEFAULT_CONFIG["openaiModel"],
            "openAfterSave": bool(value.get("openAfterSave", DEFAULT_CONFIG["openAfterSave"])),
            "confirmDelete": bool(value.get("confirmDelete", DEFAULT_CONFIG["confirmDelete"])),
            "trashEnabled": bool(value.get("trashEnabled", DEFAULT_CONFIG["trashEnabled"])),
            "libraryView": "grid" if value.get("libraryView") == "grid" else "list",
            "notificationHistoryEnabled": bool(value.get("notificationHistoryEnabled", DEFAULT_CONFIG["notificationHistoryEnabled"])),
            "soundsEnabled": bool(value.get("soundsEnabled", DEFAULT_CONFIG["soundsEnabled"])),
            "soundVolume": min(1.0, max(0.0, sound_volume)),
            "libraryPath": library_path,
            "modelPaths": model_paths,
        }

    @staticmethod
    def _sanitize_path(value: Any) -> str:
        """Acepta una ruta como texto sin resolverla ni permitir bytes nulos."""
        path = str(value or "").strip()
        if not path or len(path) > 2048 or "\x00" in path:
            return ""
        return path

    @staticmethod
    def _sanitize_paths(value: Any) -> list[str]:
        """Normaliza una lista ordenada de hasta 16 rutas sin duplicados."""
        if not isinstance(value, list):
            return []
        paths: list[str] = []
        seen: set[str] = set()
        for item in value[:16]:
            path = ConfigStore._sanitize_path(item)
            normalized = os.path.normcase(os.path.abspath(os.path.expandvars(path))) if path else ""
            if not path or normalized in seen:
                continue
            seen.add(normalized)
            paths.append(path)
        return paths
