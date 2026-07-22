"""Descubrimiento de FFmpeg/ffprobe y normalizacion de metadatos de audio."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any


AUDIO_MIME_BY_SUFFIX = {
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".mp4": "audio/mp4",
    ".mpeg": "audio/mpeg",
    ".mpga": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".wav": "audio/wav",
    ".webm": "audio/webm",
}


def find_ffmpeg(project_root: Path | None = None) -> str | None:
    """Busca FFmpeg en variable de entorno, herramientas del proyecto y PATH."""
    configured = os.environ.get("WNOTEBOOK_FFMPEG", "").strip()
    executable = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    candidates: list[Path | str | None] = [Path(configured).expanduser() if configured else None]
    if project_root:
        candidates.append(project_root / "tools" / "ffmpeg" / "bin" / executable)
    candidates.append(shutil.which("ffmpeg"))
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(Path(candidate).resolve())
    return None


def find_ffprobe(project_root: Path | None = None) -> str | None:
    """Busca ffprobe explicitamente, junto a FFmpeg o finalmente en PATH."""
    configured = os.environ.get("WNOTEBOOK_FFPROBE", "").strip()
    if configured and Path(configured).expanduser().is_file():
        return str(Path(configured).expanduser().resolve())
    ffmpeg = find_ffmpeg(project_root)
    if ffmpeg:
        sibling = Path(ffmpeg).with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
        if sibling.is_file():
            return str(sibling.resolve())
    resolved = shutil.which("ffprobe")
    return str(Path(resolved).resolve()) if resolved else None


def normalized_audio_mime(file_name: str, mime_type: str = "") -> str:
    """Reconcilia MIME declarado y extension para producir un tipo reproducible."""
    suffix = Path(file_name).suffix.casefold()
    canonical = AUDIO_MIME_BY_SUFFIX.get(suffix)
    supplied = str(mime_type or "").split(";", 1)[0].strip().casefold()
    if canonical and supplied in {"", "application/octet-stream", "audio/m4a", "audio/x-m4a"}:
        return canonical
    return supplied if supplied.startswith("audio/") or supplied == "video/mp4" else canonical or "application/octet-stream"


def probe_media(path: Path, project_root: Path | None = None) -> dict[str, Any]:
    """Consulta duracion, codec y formato; devuelve valores vacios si no puede leer."""
    ffprobe = find_ffprobe(project_root)
    if not ffprobe or not path.is_file():
        return {"durationMs": 0, "codec": None, "format": None}
    try:
        completed = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration,format_name:stream=codec_name,codec_type",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=45,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        payload = json.loads(completed.stdout or "{}") if completed.returncode == 0 else {}
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        payload = {}
    try:
        duration_ms = max(0, round(float((payload.get("format") or {}).get("duration") or 0) * 1000))
    except (TypeError, ValueError):
        duration_ms = 0
    audio_stream = next(
        (stream for stream in payload.get("streams", []) if stream.get("codec_type") == "audio"),
        {},
    )
    return {
        "durationMs": duration_ms,
        "codec": audio_stream.get("codec_name"),
        "format": (payload.get("format") or {}).get("format_name"),
    }
