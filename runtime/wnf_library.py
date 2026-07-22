"""Biblioteca WNF nativa: validacion ZIP, indices, organizacion y cache de audio."""

from __future__ import annotations

import json
import mimetypes
import os
import re
import shutil
import tempfile
import threading
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

from runtime.media_tools import normalized_audio_mime, probe_media


WNF_FORMAT = "whisper-notebook-file"
WNF_VERSION = 1
WNF_MIME = "application/vnd.whisper-notebook+zip"
MAX_PACKAGE_BYTES = 16 * 1024 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 18 * 1024 * 1024 * 1024
MAX_ENTRIES = 64
ID_PATTERN = re.compile(r"^wn_[a-z0-9]+_[a-f0-9]{12}$", re.IGNORECASE)


class WnfValidationError(Exception):
    """Error de paquete con codigo estable que la API puede devolver al cliente."""

    def __init__(self, message: str, code: str = "invalid_wnf") -> None:
        super().__init__(message)
        self.code = code


def _safe_member_name(name: str) -> bool:
    """Acepta unicamente rutas ZIP relativas con separadores POSIX y sin retroceso."""
    if not name or "\\" in name or name.startswith("/"):
        return False
    path = PurePosixPath(name)
    return not path.is_absolute() and all(part not in {"", ".", ".."} for part in path.parts)


def _read_member(archive: zipfile.ZipFile, name: str, maximum: int) -> bytes:
    """Lee una entrada obligatoria aplicando ruta segura y limite de bytes."""
    if not _safe_member_name(name):
        raise WnfValidationError(f"La entrada {name!r} no es segura.")
    try:
        info = archive.getinfo(name)
    except KeyError as error:
        raise WnfValidationError(f"Falta la entrada {name}.") from error
    if info.file_size > maximum:
        raise WnfValidationError(f"La entrada {name} supera el tamaño permitido.")
    with archive.open(info, "r") as source:
        content = source.read(maximum + 1)
    if len(content) > maximum:
        raise WnfValidationError(f"La entrada {name} supera el tamaño permitido.")
    return content


def _read_json_member(archive: zipfile.ZipFile, name: str, maximum: int) -> dict[str, Any] | list[Any]:
    """Decodifica una entrada JSON limitada y exige objeto o lista como raiz."""
    try:
        value = json.loads(_read_member(archive, name, maximum).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise WnfValidationError(f"La entrada {name} contiene JSON inválido.") from error
    if not isinstance(value, (dict, list)):
        raise WnfValidationError(f"La entrada {name} no tiene una estructura válida.")
    return value


class WnfLibrary:
    """Mantiene paquetes como fuente de verdad y metadatos derivados regenerables."""

    def __init__(self, data_root: Path, library_dir: Path | None = None) -> None:
        """Prepara biblioteca, papelera y cache, luego reconcilia el indice con disco."""
        self.data_root = data_root.resolve()
        self.project_root = self.data_root.parent
        self.library_dir = (library_dir or self.data_root / "library").resolve()
        self.cache_dir = self.data_root / "cache"
        self.index_path = self.library_dir / "index.json"
        self.state_path = self.library_dir / "library-state.json"
        self.trash_dir = self.library_dir / ".trash"
        self.library_dir.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.trash_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._index: dict[str, dict[str, Any]] = self._load_index()
        self._library_state = self._load_library_state()
        self.refresh_index()

    def _load_index(self) -> dict[str, dict[str, Any]]:
        """Carga el indice regenerable o devuelve uno vacio ante contenido invalido."""
        if not self.index_path.exists():
            return {}
        try:
            value = json.loads(self.index_path.read_text(encoding="utf-8"))
            notes = value.get("notes", {}) if isinstance(value, dict) else {}
            return notes if isinstance(notes, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _write_index(self) -> None:
        """Reemplaza index.json atomicamente despues de sincronizarlo a disco."""
        payload = {"version": 1, "notes": self._index}
        fd, temporary_name = tempfile.mkstemp(prefix="index-", suffix=".tmp", dir=self.library_dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, self.index_path)
        finally:
            if os.path.exists(temporary_name):
                os.unlink(temporary_name)

    def _load_library_state(self) -> dict[str, Any]:
        """Carga carpetas, asignaciones y papelera sin confiar en tipos externos."""
        try:
            value = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            value = {}
        folders: list[dict[str, str]] = []
        seen_ids: set[str] = set()
        seen_names: set[str] = set()
        for item in value.get("folders", []) if isinstance(value, dict) else []:
            if not isinstance(item, dict):
                continue
            folder_id = str(item.get("id") or "")
            name = str(item.get("name") or "").strip()[:80]
            if not re.fullmatch(r"fld_[a-f0-9]{12}", folder_id) or not name:
                continue
            if folder_id in seen_ids or name.casefold() in seen_names:
                continue
            seen_ids.add(folder_id)
            seen_names.add(name.casefold())
            folders.append(
                {
                    "id": folder_id,
                    "name": name,
                    "createdAt": str(item.get("createdAt") or datetime.now(timezone.utc).isoformat()),
                }
            )
        assignments = value.get("assignments", {}) if isinstance(value, dict) else {}
        trash = value.get("trash", {}) if isinstance(value, dict) else {}
        return {
            "version": 1,
            "folders": folders,
            "assignments": dict(assignments) if isinstance(assignments, dict) else {},
            "trash": dict(trash) if isinstance(trash, dict) else {},
        }

    def _write_library_state(self) -> None:
        """Persiste organizacion atomica separada del contenido de cada WNF."""
        fd, temporary_name = tempfile.mkstemp(prefix="library-state-", suffix=".tmp", dir=self.library_dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(self._library_state, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, self.state_path)
        finally:
            if os.path.exists(temporary_name):
                os.unlink(temporary_name)

    def refresh_index(self) -> None:
        """Reconstruye resumenes nuevos/cambiados y elimina referencias ausentes."""
        with self._lock:
            previous = self._index
            updated: dict[str, dict[str, Any]] = {}
            for path in self.library_dir.glob("*.wnf"):
                try:
                    stat = path.stat()
                    cached = previous.get(path.stem)
                    if (
                        cached
                        and cached.get("fileName") == path.name
                        and cached.get("fileSize") == stat.st_size
                        and cached.get("packageModifiedNs") == stat.st_mtime_ns
                    ):
                        updated[path.stem] = cached
                        continue
                    summary = self.inspect_package(path)["summary"]
                    updated[summary["id"]] = summary
                except (OSError, WnfValidationError, zipfile.BadZipFile):
                    continue
            if updated != previous:
                self._index = updated
                self._write_index()
            active_ids = set(updated)
            trashed_ids = {path.stem for path in self.trash_dir.glob("*.wnf") if ID_PATTERN.fullmatch(path.stem)}
            known_ids = active_ids | trashed_ids
            valid_folder_ids = {folder["id"] for folder in self._library_state["folders"]}
            assignments = {
                note_id: folder_id
                for note_id, folder_id in self._library_state["assignments"].items()
                if note_id in known_ids and folder_id in valid_folder_ids
            }
            trash = {
                note_id: timestamp
                for note_id, timestamp in self._library_state["trash"].items()
                if note_id in trashed_ids
            }
            if assignments != self._library_state["assignments"] or trash != self._library_state["trash"]:
                self._library_state["assignments"] = assignments
                self._library_state["trash"] = trash
                self._write_library_state()

    def inspect_package(self, path: Path) -> dict[str, Any]:
        """Valida estructura, limites e identidad cruzada y devuelve un resumen."""
        path = path.resolve()
        try:
            stat = path.stat()
        except OSError as error:
            raise WnfValidationError("No se pudo leer el archivo WNF.") from error
        if stat.st_size <= 0 or stat.st_size > MAX_PACKAGE_BYTES:
            raise WnfValidationError("El archivo WNF está vacío o supera 16 GB.", "file_too_large")
        if not zipfile.is_zipfile(path):
            raise WnfValidationError("El archivo WNF no contiene un ZIP válido.")

        with zipfile.ZipFile(path, "r") as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ENTRIES:
                raise WnfValidationError("El archivo WNF contiene demasiadas entradas.")
            total_size = 0
            for info in infos:
                if not _safe_member_name(info.filename):
                    raise WnfValidationError("El archivo WNF contiene una ruta insegura.")
                if info.flag_bits & 0x1:
                    raise WnfValidationError("Los archivos WNF cifrados no son compatibles.")
                total_size += info.file_size
                if total_size > MAX_UNCOMPRESSED_BYTES:
                    raise WnfValidationError("El contenido descomprimido del WNF es demasiado grande.")

            manifest = _read_json_member(archive, "manifest.json", 1024 * 1024)
            if not isinstance(manifest, dict):
                raise WnfValidationError("manifest.json debe ser un objeto.")
            if manifest.get("format") != WNF_FORMAT:
                raise WnfValidationError("El archivo no es una nota de Whisper Notebook.")
            if manifest.get("version") != WNF_VERSION:
                raise WnfValidationError("La versión del archivo WNF no es compatible.", "unsupported_version")

            note_id = manifest.get("id")
            if not isinstance(note_id, str) or not ID_PATTERN.fullmatch(note_id):
                raise WnfValidationError("El identificador de la nota no es válido.")
            entries = manifest.get("entries")
            if not isinstance(entries, dict):
                raise WnfValidationError("El manifiesto no declara sus entradas.")
            for key in ("metadata", "audio", "transcript", "segments"):
                if not _safe_member_name(entries.get(key, "")):
                    raise WnfValidationError(f"La entrada {key} no es válida.")

            metadata = _read_json_member(archive, entries["metadata"], 1024 * 1024)
            if not isinstance(metadata, dict) or metadata.get("id") != note_id:
                raise WnfValidationError("Los metadatos no corresponden al manifiesto.")
            transcript = _read_member(archive, entries["transcript"], 20 * 1024 * 1024).decode("utf-8")
            segments = _read_json_member(archive, entries["segments"], 30 * 1024 * 1024)
            if not isinstance(segments, list):
                raise WnfValidationError("segments.json debe contener una lista.")
            try:
                audio_info = archive.getinfo(entries["audio"])
            except KeyError as error:
                raise WnfValidationError("Falta el audio original.") from error
            if audio_info.file_size <= 0:
                raise WnfValidationError("El audio original está vacío.")

        title = str(metadata.get("title") or "Nota sin título")[:120]
        summary = dict(metadata)
        summary.update(
            {
                "id": note_id,
                "title": title,
                "fileName": f"{note_id}.wnf",
                "fileSize": stat.st_size,
                "packageModifiedNs": stat.st_mtime_ns,
                "transcriptPreview": " ".join(transcript.strip().split())[:180],
            }
        )
        return {
            "manifest": manifest,
            "metadata": metadata,
            "transcript": transcript,
            "segments": segments,
            "summary": summary,
        }

    def _organized_summary(self, value: dict[str, Any]) -> dict[str, Any]:
        """Combina un resumen WNF con carpeta y estado de papelera locales."""
        summary = dict(value)
        summary["folderId"] = str(self._library_state["assignments"].get(summary.get("id"), ""))
        return summary

    def list_notes(self, folder_id: str | None = None) -> list[dict[str, Any]]:
        """Lista notas activas, opcionalmente filtradas por asignacion de carpeta."""
        with self._lock:
            notes = [self._organized_summary(value) for value in self._index.values()]
            if folder_id is not None:
                notes = [note for note in notes if note.get("folderId", "") == folder_id]
            return sorted(
                notes,
                key=lambda value: str(value.get("updatedAt") or value.get("createdAt") or ""),
                reverse=True,
            )

    def list_trashed_notes(self) -> list[dict[str, Any]]:
        """Lista notas en papelera con la misma forma publica que la biblioteca."""
        with self._lock:
            notes: list[dict[str, Any]] = []
            for path in self.trash_dir.glob("*.wnf"):
                try:
                    summary = self._organized_summary(self.inspect_package(path)["summary"])
                    summary["trashedAt"] = str(self._library_state["trash"].get(summary["id"], ""))
                    notes.append(summary)
                except (OSError, WnfValidationError, zipfile.BadZipFile):
                    continue
            return sorted(notes, key=lambda value: str(value.get("trashedAt") or ""), reverse=True)

    def list_folders(self) -> list[dict[str, Any]]:
        """Devuelve carpetas estables con el conteo actual de notas activas."""
        with self._lock:
            counts: dict[str, int] = {}
            for note_id in self._index:
                folder_id = str(self._library_state["assignments"].get(note_id, ""))
                counts[folder_id] = counts.get(folder_id, 0) + 1
            return [
                {**folder, "noteCount": counts.get(folder["id"], 0)}
                for folder in self._library_state["folders"]
            ]

    def create_folder(self, name: str) -> dict[str, Any]:
        """Crea una carpeta logica de nombre saneado y unico."""
        with self._lock:
            clean_name = " ".join(str(name or "").strip().split())[:80]
            if not clean_name:
                raise ValueError("Escribe un nombre para la carpeta.")
            if any(folder["name"].casefold() == clean_name.casefold() for folder in self._library_state["folders"]):
                raise ValueError("Ya existe una carpeta con ese nombre.")
            folder = {
                "id": "fld_" + uuid.uuid4().hex[:12],
                "name": clean_name,
                "createdAt": datetime.now(timezone.utc).isoformat(),
            }
            self._library_state["folders"].append(folder)
            self._write_library_state()
            return {**folder, "noteCount": 0}

    def rename_folder(self, folder_id: str, name: str) -> dict[str, Any]:
        """Renombra una carpeta existente manteniendo su ID y asignaciones."""
        with self._lock:
            clean_name = " ".join(str(name or "").strip().split())[:80]
            folder = next((item for item in self._library_state["folders"] if item["id"] == folder_id), None)
            if not folder:
                raise FileNotFoundError(folder_id)
            if not clean_name:
                raise ValueError("Escribe un nombre para la carpeta.")
            if any(item["id"] != folder_id and item["name"].casefold() == clean_name.casefold() for item in self._library_state["folders"]):
                raise ValueError("Ya existe una carpeta con ese nombre.")
            folder["name"] = clean_name
            self._write_library_state()
            return {**folder, "noteCount": sum(1 for value in self._library_state["assignments"].values() if value == folder_id)}

    def delete_folder(self, folder_id: str) -> None:
        """Elimina la carpeta y devuelve sus notas a la raiz sin reempaquetarlas."""
        with self._lock:
            if not any(folder["id"] == folder_id for folder in self._library_state["folders"]):
                raise FileNotFoundError(folder_id)
            self._library_state["folders"] = [folder for folder in self._library_state["folders"] if folder["id"] != folder_id]
            self._library_state["assignments"] = {
                note_id: assigned
                for note_id, assigned in self._library_state["assignments"].items()
                if assigned != folder_id
            }
            self._write_library_state()

    def assign_note(self, note_id: str, folder_id: str) -> dict[str, Any]:
        """Asigna una nota activa a una carpeta valida o a la raiz."""
        with self._lock:
            self._path_for_id(note_id)
            folder_id = str(folder_id or "")
            if folder_id and not any(folder["id"] == folder_id for folder in self._library_state["folders"]):
                raise FileNotFoundError(folder_id)
            if folder_id:
                self._library_state["assignments"][note_id] = folder_id
            else:
                self._library_state["assignments"].pop(note_id, None)
            self._write_library_state()
            if note_id in self._index:
                return self._organized_summary(self._index[note_id])
            return self._organized_summary(self.inspect_package(self._path_for_id(note_id))["summary"])

    @staticmethod
    def _safe_audio_extension(file_name: str, mime_type: str) -> str:
        """Elige una extension corta y permitida a partir de nombre o MIME."""
        suffix = Path(file_name).suffix.casefold().lstrip(".")
        allowed = {"webm", "ogg", "wav", "mp3", "m4a", "mp4", "flac", "mpeg", "mpga"}
        if suffix in allowed:
            return suffix
        guessed = mimetypes.guess_extension(mime_type.split(";")[0].strip()) or ".webm"
        extension = guessed.lstrip(".").casefold()
        return extension if extension in allowed else "webm"

    def create_package(self, audio_path: Path, descriptor: dict[str, Any], output_path: Path) -> dict[str, Any]:
        """Escribe WNF v1 con ZIP64 y copia el audio como STORE mediante streaming."""
        audio_path = audio_path.resolve()
        try:
            audio_size = audio_path.stat().st_size
        except OSError as error:
            raise WnfValidationError("No se pudo leer el audio original.") from error
        if audio_size <= 0 or audio_size >= MAX_PACKAGE_BYTES:
            raise WnfValidationError("El audio está vacío o supera el límite de 16 GB.", "file_too_large")

        note_id = str(descriptor.get("id") or "")
        if not ID_PATTERN.fullmatch(note_id):
            raise WnfValidationError("El identificador de la nota no es válido.")
        now = datetime.now(timezone.utc).isoformat()
        created_at = str(descriptor.get("createdAt") or now)
        updated_at = str(descriptor.get("updatedAt") or now)
        title = str(descriptor.get("title") or "Nota sin título").strip()[:120] or "Nota sin título"
        transcript = str(descriptor.get("transcript") or "")
        if len(transcript.encode("utf-8")) > 20 * 1024 * 1024:
            raise WnfValidationError("La transcripción supera el tamaño permitido.")
        segments = descriptor.get("segments") if isinstance(descriptor.get("segments"), list) else []
        if len(json.dumps(segments, ensure_ascii=False).encode("utf-8")) > 30 * 1024 * 1024:
            raise WnfValidationError("Los segmentos superan el tamaño permitido.")
        original_name = Path(str(descriptor.get("audioName") or audio_path.name)).name[:255]
        mime_type = normalized_audio_mime(
            original_name,
            str(descriptor.get("audioMimeType") or mimetypes.guess_type(original_name)[0] or ""),
        )
        extension = self._safe_audio_extension(original_name, mime_type)
        audio_entry = f"audio/original.{extension}"
        try:
            duration_ms = max(0, round(float(descriptor.get("durationMs") or 0)))
        except (TypeError, ValueError):
            duration_ms = 0
        if duration_ms <= 0:
            duration_ms = int(probe_media(audio_path, self.project_root)["durationMs"])

        manifest = {
            "format": WNF_FORMAT,
            "mimeType": WNF_MIME,
            "version": WNF_VERSION,
            "id": note_id,
            "createdAt": created_at,
            "entries": {
                "metadata": "metadata.json",
                "audio": audio_entry,
                "transcript": "transcript/transcript.txt",
                "segments": "transcript/segments.json",
            },
        }
        metadata = {
            "schemaVersion": WNF_VERSION,
            "id": note_id,
            "title": title,
            "createdAt": created_at,
            "updatedAt": updated_at,
            "durationMs": duration_ms,
            "language": str(descriptor.get("language") or "auto"),
            "tags": [str(value) for value in (descriptor.get("tags") or [])[:32]],
            "source": {
                "type": "recorded" if descriptor.get("sourceType") == "recorded" else "imported",
                "originalName": original_name,
            },
            "audio": {
                "entry": audio_entry,
                "mimeType": mime_type.split(";")[0],
                "extension": extension,
                "bytes": audio_size,
            },
            "transcription": {
                "entry": manifest["entries"]["transcript"],
                "segmentsEntry": manifest["entries"]["segments"],
                "provider": str(descriptor.get("provider") or "manual"),
                "model": str(descriptor.get("model") or "manual"),
                "status": "complete" if transcript.strip() else "pending",
                "wordCount": len(transcript.split()),
            },
        }

        output_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
                archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
                archive.writestr("metadata.json", json.dumps(metadata, ensure_ascii=False, indent=2))
                archive.writestr(manifest["entries"]["transcript"], transcript)
                archive.writestr(
                    manifest["entries"]["segments"],
                    json.dumps(segments, ensure_ascii=False, indent=2),
                )
                archive.write(audio_path, audio_entry, compress_type=zipfile.ZIP_STORED)
        except (OSError, zipfile.LargeZipFile) as error:
            raise WnfValidationError(f"No se pudo crear el archivo WNF: {error}") from error
        return self.inspect_package(output_path)

    def save_note_from_audio(self, audio_path: Path, descriptor: dict[str, Any]) -> dict[str, Any]:
        """Construye en temporal, reemplaza el WNF de biblioteca y actualiza indices."""
        with self._lock:
            fd, temporary_name = tempfile.mkstemp(prefix="note-", suffix=".wnf.tmp", dir=self.library_dir)
            os.close(fd)
            temporary = Path(temporary_name)
            try:
                inspected = self.create_package(audio_path, descriptor, temporary)
                note_id = inspected["summary"]["id"]
                target = self.library_dir / f"{note_id}.wnf"
                os.replace(temporary, target)
                self._clear_note_cache(note_id)
                final = self.inspect_package(target)["summary"]
                self._index[note_id] = final
                folder_id = str(descriptor.get("folderId") or "")
                if folder_id and any(folder["id"] == folder_id for folder in self._library_state["folders"]):
                    self._library_state["assignments"][note_id] = folder_id
                    self._write_library_state()
                self._write_index()
                return self._organized_summary(final)
            finally:
                temporary.unlink(missing_ok=True)

    def export_note_from_audio(self, audio_path: Path, descriptor: dict[str, Any], output_path: Path) -> dict[str, Any]:
        """Construye un WNF fuera de la biblioteca sin modificar su indice."""
        with self._lock:
            return self.create_package(audio_path, descriptor, output_path)["summary"]

    def update_note(self, note_id: str, *, title: str, transcript: str) -> dict[str, Any]:
        """Reempaqueta campos editables conservando audio, segmentos e identidad."""
        with self._lock:
            package = self.inspect_package(self._path_for_id(note_id))
            audio_path, mime_type, original_name = self.extract_audio(note_id)
            metadata = package["metadata"]
            transcription = metadata.get("transcription") or {}
            descriptor = {
                "id": note_id,
                "title": title,
                "createdAt": metadata.get("createdAt"),
                "updatedAt": datetime.now(timezone.utc).isoformat(),
                "audioName": original_name,
                "audioMimeType": mime_type,
                "durationMs": metadata.get("durationMs", 0),
                "transcript": transcript,
                "segments": package["segments"],
                "language": metadata.get("language", "auto"),
                "provider": transcription.get("provider", "manual"),
                "model": transcription.get("model", "manual"),
                "sourceType": (metadata.get("source") or {}).get("type", "imported"),
                "tags": metadata.get("tags", []),
            }
            return self.save_note_from_audio(audio_path, descriptor)

    def migrate_to(self, target_directory: Path) -> "WnfLibrary":
        """Copia paquetes y estado a otra carpeta y devuelve la nueva biblioteca."""
        target_directory = target_directory.resolve()
        if target_directory == self.library_dir:
            return self
        target_directory.mkdir(parents=True, exist_ok=True)
        destination = WnfLibrary(self.data_root, target_directory)
        copied: list[Path] = []
        with self._lock:
            try:
                for source in self.library_dir.glob("*.wnf"):
                    target = target_directory / source.name
                    if target.exists():
                        raise WnfValidationError(f"Ya existe una nota llamada {source.name} en el destino.")
                    temporary = target.with_suffix(".wnf.migrating")
                    shutil.copy2(source, temporary)
                    destination.inspect_package(temporary)
                    os.replace(temporary, target)
                    copied.append(target)
                destination.refresh_index()
                destination._library_state = json.loads(json.dumps(self._library_state))
                destination._write_library_state()
                for source in self.trash_dir.glob("*.wnf"):
                    target = destination.trash_dir / source.name
                    if target.exists():
                        raise WnfValidationError(f"Ya existe una nota eliminada llamada {source.name} en el destino.")
                    temporary = target.with_suffix(".wnf.migrating")
                    shutil.copy2(source, temporary)
                    destination.inspect_package(temporary)
                    os.replace(temporary, target)
                    copied.append(target)
                for source in self.library_dir.glob("*.wnf"):
                    source.unlink()
                for source in self.trash_dir.glob("*.wnf"):
                    source.unlink()
                self._index = {}
                self._write_index()
                self._library_state = {"version": 1, "folders": [], "assignments": {}, "trash": {}}
                self._write_library_state()
                destination.refresh_index()
                return destination
            except Exception:
                for path in copied:
                    path.unlink(missing_ok=True)
                raise

    def _path_for_id(self, note_id: str) -> Path:
        """Resuelve un ID valido dentro de biblioteca activa o papelera."""
        if not ID_PATTERN.fullmatch(note_id):
            raise FileNotFoundError(note_id)
        path = self.library_dir / f"{note_id}.wnf"
        if path.is_file():
            return path
        trashed = self.trash_dir / f"{note_id}.wnf"
        if trashed.is_file():
            return trashed
        raise FileNotFoundError(note_id)

    def read_note(self, note_id: str) -> dict[str, Any]:
        """Lee metadatos, texto y segmentos sin extraer el audio."""
        with self._lock:
            package = self.inspect_package(self._path_for_id(note_id))
            return {
                "manifest": package["manifest"],
                "metadata": package["metadata"],
                "transcript": package["transcript"],
                "segments": package["segments"],
            }

    def package_path(self, note_id: str) -> Path:
        """Devuelve la ruta del contenedor despues de verificar que existe."""
        with self._lock:
            return self._path_for_id(note_id)

    def save_stream(self, source: BinaryIO, length: int) -> dict[str, Any]:
        """Importa un WNF por bloques, lo valida y lo publica con reemplazo atomico."""
        if length <= 0 or length > MAX_PACKAGE_BYTES:
            raise WnfValidationError("El archivo WNF está vacío o supera 16 GB.", "file_too_large")
        with self._lock:
            fd, temporary_name = tempfile.mkstemp(prefix="upload-", suffix=".wnf.tmp", dir=self.library_dir)
            temporary = Path(temporary_name)
            try:
                remaining = length
                with os.fdopen(fd, "wb") as handle:
                    while remaining:
                        chunk = source.read(min(1024 * 1024, remaining))
                        if not chunk:
                            raise WnfValidationError("La transferencia del archivo WNF quedó incompleta.")
                        handle.write(chunk)
                        remaining -= len(chunk)
                    handle.flush()
                    os.fsync(handle.fileno())

                inspected = self.inspect_package(temporary)
                note_id = inspected["summary"]["id"]
                target = self.library_dir / f"{note_id}.wnf"
                os.replace(temporary, target)
                self._clear_note_cache(note_id)
                final = self.inspect_package(target)["summary"]
                self._index[note_id] = final
                self._write_index()
                return dict(final)
            finally:
                if temporary.exists():
                    temporary.unlink(missing_ok=True)

    def is_trashed(self, note_id: str) -> bool:
        """Consulta la ubicacion logica y fisica de una nota en papelera."""
        return (self.trash_dir / f"{note_id}.wnf").is_file()

    def trash_note(self, note_id: str) -> dict[str, Any]:
        """Mueve el paquete a papelera y registra fecha sin cambiar su contenido."""
        with self._lock:
            source = self.library_dir / f"{note_id}.wnf"
            if not source.is_file():
                raise FileNotFoundError(note_id)
            target = self.trash_dir / source.name
            if target.exists():
                raise WnfValidationError("La papelera ya contiene esta nota.")
            os.replace(source, target)
            self._index.pop(note_id, None)
            self._library_state["trash"][note_id] = datetime.now(timezone.utc).isoformat()
            self._write_index()
            self._write_library_state()
            return {"trashed": True, "id": note_id}

    def restore_note(self, note_id: str) -> dict[str, Any]:
        """Devuelve el WNF a la biblioteca y elimina su marca de papelera."""
        with self._lock:
            source = self.trash_dir / f"{note_id}.wnf"
            if not source.is_file():
                raise FileNotFoundError(note_id)
            target = self.library_dir / source.name
            if target.exists():
                raise WnfValidationError("Ya existe una nota con el mismo identificador en la biblioteca.")
            os.replace(source, target)
            summary = self.inspect_package(target)["summary"]
            self._index[note_id] = summary
            self._library_state["trash"].pop(note_id, None)
            self._write_index()
            self._write_library_state()
            return self._organized_summary(summary)

    def delete_note(self, note_id: str) -> None:
        """Elimina paquete, organizacion, indice y cache de forma permanente."""
        with self._lock:
            path = self._path_for_id(note_id)
            path.unlink()
            self._index.pop(note_id, None)
            self._library_state["assignments"].pop(note_id, None)
            self._library_state["trash"].pop(note_id, None)
            self._clear_note_cache(note_id)
            self._write_index()
            self._write_library_state()

    def _clear_note_cache(self, note_id: str) -> None:
        """Borra extracciones derivadas; un bloqueo de Windows no invalida la nota."""
        directory = (self.cache_dir / note_id).resolve()
        if directory.parent == self.cache_dir and directory.exists():
            try:
                shutil.rmtree(directory)
            except OSError:
                # Windows can keep extracted audio open while a browser player
                # releases it. A stale cache is harmless and will be bypassed
                # because cache names include the package modification time.
                pass

    def extract_audio(self, note_id: str) -> tuple[Path, str, str]:
        """Extrae y cachea bajo demanda el audio validado para servirlo con Range."""
        with self._lock:
            package_path = self._path_for_id(note_id)
            package = self.inspect_package(package_path)
            audio_entry = package["manifest"]["entries"]["audio"]
            audio = package["metadata"].get("audio") or {}
            source = package["metadata"].get("source") or {}
            extension = str(audio.get("extension") or Path(audio_entry).suffix.lstrip(".") or "webm")
            extension = re.sub(r"[^a-zA-Z0-9]", "", extension)[:8] or "webm"
            original_name = Path(str(source.get("originalName") or f"audio.{extension}")).name
            mime_type = normalized_audio_mime(original_name, str(audio.get("mimeType") or ""))
            cache_directory = self.cache_dir / note_id
            cache_directory.mkdir(parents=True, exist_ok=True)
            target = cache_directory / f"audio-{package_path.stat().st_mtime_ns}.{extension}"
            if target.exists() and target.stat().st_size > 0:
                return target, mime_type, original_name

            temporary = target.with_suffix(target.suffix + ".tmp")
            try:
                with zipfile.ZipFile(package_path, "r") as archive, archive.open(audio_entry, "r") as source_file, temporary.open("wb") as output:
                    shutil.copyfileobj(source_file, output, length=1024 * 1024)
                    output.flush()
                    os.fsync(output.fileno())
                os.replace(temporary, target)
            finally:
                temporary.unlink(missing_ok=True)
            return target, mime_type, original_name

    def media_info(self, note_id: str) -> dict[str, Any]:
        """Combina metadatos WNF con el sondeo real del audio extraido."""
        with self._lock:
            audio_path, mime_type, original_name = self.extract_audio(note_id)
            details = probe_media(audio_path, self.project_root)
            duration_ms = int(details.get("durationMs") or 0)
            indexed = self._index.get(note_id)
            if indexed is not None and duration_ms > 0 and int(indexed.get("durationMs") or 0) <= 0:
                indexed["durationMs"] = duration_ms
                self._write_index()
            return {
                "durationMs": duration_ms,
                "mimeType": mime_type,
                "fileName": original_name,
                "codec": details.get("codec"),
                "format": details.get("format"),
            }
