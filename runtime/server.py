"""Host HTTP local que sirve la SPA y expone la API privada de Whisper Notebook."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import secrets as secrets_module
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from runtime import __version__
from runtime.audio_utilities import AudioUtilityJobManager
from runtime.config_store import ConfigStore
from runtime.lan_transfer import LanTransferManager
from runtime.package_sessions import PackageSessionManager, SESSION_PATTERN
from runtime.provider_registry import ProviderRegistry
from runtime.secret_store import SecretStore, SecretStoreError
from runtime.transcribers_v2 import TranscriptionError
from runtime.transcription_jobs import TranscriptionJobManager
from runtime.wnf_library import MAX_PACKAGE_BYTES, WNF_MIME, WnfLibrary, WnfValidationError


MAX_TRANSCRIPTION_BYTES = MAX_PACKAGE_BYTES
MAX_JSON_BYTES = 1024 * 1024
MAX_DESCRIPTOR_BYTES = 32 * 1024 * 1024
NOTE_ROUTE = re.compile(r"^/api/library/(?P<id>wn_[a-z0-9]+_[a-f0-9]{12})(?:/(?P<asset>file|audio|media))?$", re.IGNORECASE)
JOB_ROUTE = re.compile(r"^/api/transcription-jobs/(?P<id>job_[a-f0-9]{32})$", re.IGNORECASE)
PACKAGE_ROUTE = re.compile(r"^/api/package-sessions/(?P<id>pkg_[a-f0-9]{32})(?:/(?P<asset>audio|file))?$", re.IGNORECASE)
FOLDER_ROUTE = re.compile(r"^/api/library-folders/(?P<id>fld_[a-f0-9]{12})$", re.IGNORECASE)
AUDIO_JOB_ROUTE = re.compile(r"^/api/audio-jobs/(?P<id>aud_[a-f0-9]{32})(?:/(?P<asset>file))?$", re.IGNORECASE)
LAN_FILE_ROUTE = re.compile(r"^/api/lan-transfer/files/(?P<id>[a-f0-9]{32})(?:/(?P<asset>file))?$", re.IGNORECASE)


class AppContext:
    """Agrupa servicios de larga vida y configuracion compartida por los handlers."""

    def __init__(self, project_root: Path, static_dir: Path, data_root: Path | None = None) -> None:
        """Inicializa biblioteca, proveedores, colas, secretos y receptor LAN."""
        self.project_root = project_root.resolve()
        self.static_dir = static_dir.resolve()
        self.data_root = (data_root or self.project_root / "data").resolve()
        self.data_root.mkdir(parents=True, exist_ok=True)
        self.config = ConfigStore(self.data_root)
        self.secrets = SecretStore()
        config = self.config.load()
        self.library = WnfLibrary(self.data_root, self._library_path(config))
        self.transcribers = ProviderRegistry(self.project_root, self.secrets.get_openai_key)
        self.transcribers.configure_model_paths(config.get("modelPaths"))
        self.transcription_jobs = TranscriptionJobManager(
            self.transcribers,
            self.data_root / "cache" / "jobs",
        )
        self.audio_jobs = AudioUtilityJobManager(
            self.project_root,
            self.data_root / "cache" / "audio-utilities",
        )
        self.lan_transfer = LanTransferManager(self.data_root / "inbox")
        self.package_sessions = PackageSessionManager(
            self.data_root / "cache",
            lambda: self.library,
        )
        self.session_token = secrets_module.token_urlsafe(32)
        self._lock = threading.RLock()

    def _library_path(self, config: dict[str, Any]) -> Path:
        """Resuelve la biblioteca configurada respecto al directorio de datos."""
        configured = str(config.get("libraryPath") or "").strip()
        if not configured:
            return self.data_root / "library"
        expanded = Path(os.path.expandvars(configured)).expanduser()
        return (expanded if expanded.is_absolute() else self.data_root / expanded).resolve()

    @staticmethod
    def _validate_writable_directory(path: Path) -> None:
        """Comprueba escritura real creando y eliminando un archivo temporal."""
        path.mkdir(parents=True, exist_ok=True)
        fd, temporary_name = tempfile.mkstemp(prefix=".wn-write-test-", dir=path)
        os.close(fd)
        Path(temporary_name).unlink(missing_ok=True)

    def save_config(self, value: dict[str, Any]) -> dict[str, Any]:
        """Aplica ajustes, migra o cambia biblioteca y reconfigura modelos."""
        with self._lock:
            current = self.config.load()
            desired = ConfigStore._sanitize({**current, **value})
            target = self._library_path(desired)
            self._validate_writable_directory(target)
            if target != self.library.library_dir:
                if bool(value.get("moveLibrary")):
                    next_library = self.library.migrate_to(target)
                else:
                    next_library = WnfLibrary(self.data_root, target)
            else:
                next_library = self.library
            saved = self.config.save(desired)
            self.library = next_library
            self.transcribers.configure_model_paths(saved.get("modelPaths"))
            return saved

    def select_folder(self, initial_path: str = "") -> str:
        """Abre un dialogo nativo temporal y devuelve una carpeta existente."""
        try:
            import tkinter as tk
            from tkinter import filedialog
        except ImportError as error:
            raise ValueError("El selector nativo de carpetas no está disponible.") from error
        root = tk.Tk()
        try:
            root.withdraw()
            root.attributes("-topmost", True)
            initial = initial_path if initial_path and Path(initial_path).is_dir() else str(self.project_root)
            return str(filedialog.askdirectory(parent=root, initialdir=initial, mustexist=True) or "")
        finally:
            root.destroy()

    def status(self) -> dict[str, Any]:
        """Publica capacidades y rutas no secretas junto al token de esta sesion."""
        return {
            "app": "whisper-notebook",
            "version": __version__,
            "mode": "host",
            "dataPath": str(self.library.library_dir),
            "configPath": str(self.config.path),
            "maxPackageBytes": MAX_PACKAGE_BYTES,
            "sessionToken": self.session_token,
            "providers": self.transcribers.status(),
            "utilities": {"ffmpeg": bool(self.transcribers.find_ffmpeg())},
            "lanTransfer": self.lan_transfer.status(),
            "secrets": {"openai": self.secrets.status()},
        }


def make_handler(app: AppContext) -> type[SimpleHTTPRequestHandler]:
    """Crea la clase HTTP enlazada al contexto sin depender de variables globales."""

    class WhisperNotebookHandler(SimpleHTTPRequestHandler):
        """Sirve archivos estaticos y traduce endpoints API a servicios de dominio."""

        server_version = f"WhisperNotebook/{__version__}"

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            """Fija como raiz publica la compilacion frontend seleccionada."""
            super().__init__(*args, directory=str(app.static_dir), **kwargs)

        def log_message(self, format_string: str, *args: Any) -> None:
            """Etiqueta el log HTTP para distinguirlo de procesos de transcripcion."""
            sys.stdout.write(f"[host] {self.address_string()} - {format_string % args}\n")

        def end_headers(self) -> None:
            """Añade protecciones MIME/referrer y evita cachear datos de API."""
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store" if self.path.startswith("/api/") else "no-cache")
            super().end_headers()

        def do_OPTIONS(self) -> None:
            """Declara metodos admitidos exclusivamente para rutas API."""
            if not self.path.startswith("/api/"):
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Allow", "GET, POST, PUT, DELETE, OPTIONS")
            self.end_headers()

        def do_GET(self) -> None:
            """Despacha API local y delega el resto al servidor de archivos."""
            try:
                if urllib.parse.urlparse(self.path).path.startswith("/api/"):
                    self._require_local_host()
                if self._dispatch_get():
                    return
                super().do_GET()
            except Exception as error:  # noqa: BLE001 - translated at the HTTP boundary
                self._send_exception(error)

        def do_POST(self) -> None:
            """Crea paquetes, carpetas, trabajos, sesiones LAN o verificaciones."""
            try:
                self._require_session()
                if self.path == "/api/library":
                    length = self._content_length(MAX_PACKAGE_BYTES)
                    summary = app.library.save_stream(self.rfile, length)
                    self._send_json(summary, HTTPStatus.CREATED)
                    return
                if self.path == "/api/package-sessions":
                    payload = self._read_json(MAX_DESCRIPTOR_BYTES)
                    descriptor = payload.get("descriptor")
                    if not isinstance(descriptor, dict):
                        raise ValueError("Falta el descriptor de la nota.")
                    session = app.package_sessions.create(descriptor, str(payload.get("mode") or "save"))
                    self._send_json(session, HTTPStatus.CREATED)
                    return
                if self.path == "/api/library-folders":
                    payload = self._read_json(MAX_JSON_BYTES)
                    self._send_json(app.library.create_folder(str(payload.get("name") or "")), HTTPStatus.CREATED)
                    return
                if self.path == "/api/transcription-jobs":
                    self._handle_transcription_job()
                    return
                if self.path == "/api/audio-jobs":
                    self._handle_audio_job()
                    return
                if self.path == "/api/lan-transfer/start":
                    self._send_json(app.lan_transfer.start())
                    return
                if self.path == "/api/transcribe":
                    self._handle_transcription()
                    return
                if self.path == "/api/dialog/select-folder":
                    payload = self._read_json(MAX_JSON_BYTES)
                    selected = app.select_folder(str(payload.get("initialPath") or ""))
                    self._send_json({"path": selected})
                    return
                if self.path == "/api/secrets/openai/verify":
                    self._send_json(app.transcribers.verify_openai_key())
                    return
                self._send_json({"error": "Ruta no encontrada.", "code": "not_found"}, HTTPStatus.NOT_FOUND)
            except Exception as error:  # noqa: BLE001
                self._send_exception(error)

        def do_PUT(self) -> None:
            """Actualiza configuracion, secretos, carpetas, paquetes y notas."""
            try:
                self._require_session()
                path = urllib.parse.urlparse(self.path).path
                if path == "/api/config":
                    payload = self._read_json(MAX_JSON_BYTES)
                    self._send_json(app.save_config(payload))
                    return
                if path == "/api/secrets/openai":
                    payload = self._read_json(MAX_JSON_BYTES)
                    self._send_json(app.secrets.save_openai_key(str(payload.get("apiKey") or "")))
                    return
                folder_match = FOLDER_ROUTE.fullmatch(path)
                if folder_match:
                    payload = self._read_json(MAX_JSON_BYTES)
                    self._send_json(app.library.rename_folder(folder_match.group("id"), str(payload.get("name") or "")))
                    return
                package_match = PACKAGE_ROUTE.fullmatch(path)
                if package_match and package_match.group("asset") == "audio":
                    length = self._content_length(MAX_PACKAGE_BYTES)
                    raw_name = self.headers.get("X-WN-Filename", "audio.webm")
                    file_name = Path(urllib.parse.unquote(raw_name)).name
                    result = app.package_sessions.finalize_audio(
                        package_match.group("id"),
                        self.rfile,
                        length,
                        file_name=file_name,
                        mime_type=self.headers.get_content_type(),
                    )
                    self._send_json(result, HTTPStatus.CREATED)
                    return
                note_match = NOTE_ROUTE.fullmatch(path)
                if note_match and not note_match.group("asset"):
                    payload = self._read_json(MAX_DESCRIPTOR_BYTES)
                    if payload.get("action") == "restore":
                        self._send_json(app.library.restore_note(note_match.group("id")))
                        return
                    if "folderId" in payload and "title" not in payload and "transcript" not in payload:
                        self._send_json(app.library.assign_note(note_match.group("id"), str(payload.get("folderId") or "")))
                        return
                    summary = app.library.update_note(
                        note_match.group("id"),
                        title=str(payload.get("title") or ""),
                        transcript=str(payload.get("transcript") or ""),
                    )
                    if "folderId" in payload:
                        summary = app.library.assign_note(note_match.group("id"), str(payload.get("folderId") or ""))
                    self._send_json(summary)
                    return
                self._send_json({"error": "Ruta no encontrada.", "code": "not_found"}, HTTPStatus.NOT_FOUND)
            except Exception as error:  # noqa: BLE001
                self._send_exception(error)

        def do_DELETE(self) -> None:
            """Cancela trabajos o elimina/restaura recursos segun la ruta."""
            try:
                self._require_session()
                path = urllib.parse.urlparse(self.path).path
                if path == "/api/secrets/openai":
                    self._send_json(app.secrets.delete_openai_key())
                    return
                if path == "/api/lan-transfer":
                    self._send_json(app.lan_transfer.stop())
                    return
                lan_file_match = LAN_FILE_ROUTE.fullmatch(path)
                if lan_file_match and not lan_file_match.group("asset"):
                    app.lan_transfer.delete_file(lan_file_match.group("id"))
                    self._send_json({"deleted": True, "id": lan_file_match.group("id")})
                    return
                job_match = JOB_ROUTE.fullmatch(path)
                if job_match:
                    self._send_json(app.transcription_jobs.cancel(job_match.group("id")))
                    return
                audio_job_match = AUDIO_JOB_ROUTE.fullmatch(path)
                if audio_job_match and not audio_job_match.group("asset"):
                    self._send_json(app.audio_jobs.cancel(audio_job_match.group("id")))
                    return
                folder_match = FOLDER_ROUTE.fullmatch(path)
                if folder_match:
                    app.library.delete_folder(folder_match.group("id"))
                    self._send_json({"deleted": True, "id": folder_match.group("id")})
                    return
                match = NOTE_ROUTE.fullmatch(path)
                if not match or match.group("asset"):
                    self._send_json({"error": "Ruta no encontrada.", "code": "not_found"}, HTTPStatus.NOT_FOUND)
                    return
                note_id = match.group("id")
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                permanent = bool(query.get("permanent")) or app.library.is_trashed(note_id)
                if bool(app.config.load().get("trashEnabled", True)) and not permanent:
                    self._send_json(app.library.trash_note(note_id))
                else:
                    app.library.delete_note(note_id)
                    self._send_json({"deleted": True, "id": note_id, "permanent": True})
            except Exception as error:  # noqa: BLE001
                self._send_exception(error)

        def _dispatch_get(self) -> bool:
            """Resuelve lecturas JSON y streaming; indica si la ruta fue atendida."""
            path = urllib.parse.urlparse(self.path).path
            if path == "/api/status":
                self._send_json(app.status())
                return True
            if path == "/api/config":
                self._send_json(app.config.load())
                return True
            if path == "/api/secrets/openai":
                self._send_json(app.secrets.status())
                return True
            if path == "/api/library":
                query = urllib.parse.parse_qs(
                    urllib.parse.urlparse(self.path).query,
                    keep_blank_values=True,
                )
                if query.get("scope", [""])[0] == "trash":
                    self._send_json(app.library.list_trashed_notes())
                else:
                    folder = query.get("folder", [None])[0]
                    self._send_json(app.library.list_notes(folder))
                return True
            if path == "/api/library-folders":
                self._send_json(app.library.list_folders())
                return True
            if path == "/api/lan-transfer":
                self._send_json(app.lan_transfer.status())
                return True
            if path == "/api/lan-transfer/files":
                self._send_json(app.lan_transfer.list_files())
                return True

            job_match = JOB_ROUTE.fullmatch(path)
            if job_match:
                self._send_json(app.transcription_jobs.snapshot(job_match.group("id")))
                return True

            audio_job_match = AUDIO_JOB_ROUTE.fullmatch(path)
            if audio_job_match:
                if audio_job_match.group("asset") == "file":
                    output_path, file_name, mime_type = app.audio_jobs.file(audio_job_match.group("id"))
                    self._send_file(output_path, mime_type, file_name, allow_range=True, disposition="attachment")
                else:
                    self._send_json(app.audio_jobs.snapshot(audio_job_match.group("id")))
                return True

            lan_file_match = LAN_FILE_ROUTE.fullmatch(path)
            if lan_file_match and lan_file_match.group("asset") == "file":
                input_path, file_name, mime_type = app.lan_transfer.file(lan_file_match.group("id"))
                self._send_file(input_path, mime_type, file_name, allow_range=True, disposition="inline")
                return True

            package_match = PACKAGE_ROUTE.fullmatch(path)
            if package_match and package_match.group("asset") == "file":
                package_path, file_name = app.package_sessions.package_file(package_match.group("id"))
                self._send_file(package_path, WNF_MIME, file_name, allow_range=False, disposition="attachment")
                return True

            match = NOTE_ROUTE.fullmatch(path)
            if not match:
                return path.startswith("/api/") and self._send_not_found()
            note_id = match.group("id")
            asset = match.group("asset")
            if not asset:
                self._send_json(app.library.read_note(note_id))
                return True
            if asset == "file":
                package_path = app.library.package_path(note_id)
                disposition = "attachment" if urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("download") else "inline"
                self._send_file(package_path, WNF_MIME, package_path.name, allow_range=False, disposition=disposition)
                return True
            if asset == "media":
                self._send_json(app.library.media_info(note_id))
                return True
            audio_path, mime_type, original_name = app.library.extract_audio(note_id)
            disposition = "attachment" if urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("download") else "inline"
            self._send_file(audio_path, mime_type, original_name, allow_range=True, disposition=disposition)
            return True

        def _send_not_found(self) -> bool:
            """Envia el 404 JSON comun y devuelve True para cerrar el despacho."""
            self._send_json({"error": "Ruta no encontrada.", "code": "not_found"}, HTTPStatus.NOT_FOUND)
            return True

        def _require_local_host(self) -> None:
            """Rechaza encabezados Host que intenten usar la API fuera de loopback."""
            host_header = self.headers.get("Host", "")
            hostname = urllib.parse.urlsplit(f"//{host_header}").hostname
            if hostname not in {"127.0.0.1", "localhost", "::1"}:
                raise PermissionError("El host local rechazó el origen de la solicitud.")

        def _require_session(self) -> None:
            """Protege mutaciones con origen local y token comparado en tiempo constante."""
            self._require_local_host()
            origin = self.headers.get("Origin")
            if origin:
                origin_host = urllib.parse.urlsplit(origin).hostname
                if origin_host not in {"127.0.0.1", "localhost", "::1"}:
                    raise PermissionError("El origen de la solicitud no es válido.")
            received = self.headers.get("X-WN-Session", "")
            if not received or not secrets_module.compare_digest(received, app.session_token):
                raise PermissionError("La sesión local no es válida.")

        def _handle_transcription_job(self) -> None:
            """Recibe audio por bloques y transfiere su temporal a la cola asincrona."""
            length = self._content_length(MAX_TRANSCRIPTION_BYTES)
            provider = self.headers.get("X-WN-Provider", "manual")
            model = self.headers.get("X-WN-Model", "")
            language = self.headers.get("X-WN-Language", "auto")
            raw_name = self.headers.get("X-WN-Filename", "audio.webm")
            file_name = Path(urllib.parse.unquote(raw_name)).name
            extension = Path(file_name).suffix[:10] or mimetypes.guess_extension(self.headers.get_content_type()) or ".bin"
            config = app.config.load()
            fd, temporary_name = tempfile.mkstemp(
                prefix="job-audio-",
                suffix=extension,
                dir=app.transcription_jobs.jobs_dir,
            )
            temporary = Path(temporary_name)
            try:
                remaining = length
                with os.fdopen(fd, "wb") as output:
                    while remaining:
                        chunk = self.rfile.read(min(1024 * 1024, remaining))
                        if not chunk:
                            raise ValueError("La transferencia de audio quedó incompleta.")
                        output.write(chunk)
                        remaining -= len(chunk)
                    output.flush()
                    os.fsync(output.fileno())
                job = app.transcription_jobs.submit(
                    temporary,
                    provider=provider,
                    model=model,
                    language=language,
                    device=str(config.get("localDevice", "auto")),
                    compute_type=str(config.get("computeType", "int8")),
                )
                self._send_json(job, HTTPStatus.ACCEPTED)
            except Exception:
                temporary.unlink(missing_ok=True)
                raise

        def _handle_audio_job(self) -> None:
            """Recibe una entrada temporal y la entrega a la cola de conversion."""
            length = self._content_length(MAX_PACKAGE_BYTES)
            raw_name = self.headers.get("X-WN-Filename", "audio.bin")
            file_name = Path(urllib.parse.unquote(raw_name)).name
            output_format = self.headers.get("X-WN-Output-Format", "mp3")
            quality = self.headers.get("X-WN-Quality", "balanced")
            extension = Path(file_name).suffix[:10] or ".bin"
            jobs_dir = app.audio_jobs.jobs_dir
            fd, temporary_name = tempfile.mkstemp(prefix="utility-input-", suffix=extension, dir=jobs_dir)
            temporary = Path(temporary_name)
            try:
                remaining = length
                with os.fdopen(fd, "wb") as output:
                    while remaining:
                        chunk = self.rfile.read(min(1024 * 1024, remaining))
                        if not chunk:
                            raise ValueError("La transferencia de audio quedó incompleta.")
                        output.write(chunk)
                        remaining -= len(chunk)
                    output.flush()
                    os.fsync(output.fileno())
                job = app.audio_jobs.submit(
                    temporary,
                    file_name=file_name,
                    output_format=output_format,
                    quality=quality,
                )
                self._send_json(job, HTTPStatus.ACCEPTED)
            except Exception:
                temporary.unlink(missing_ok=True)
                raise

        def _handle_transcription(self) -> None:
            """Endpoint sincrono legado; conserva compatibilidad con clientes anteriores."""
            length = self._content_length(MAX_TRANSCRIPTION_BYTES)
            provider = self.headers.get("X-WN-Provider", "manual")
            model = self.headers.get("X-WN-Model", "")
            language = self.headers.get("X-WN-Language", "auto")
            raw_name = self.headers.get("X-WN-Filename", "audio.webm")
            file_name = Path(urllib.parse.unquote(raw_name)).name
            extension = Path(file_name).suffix[:10] or mimetypes.guess_extension(self.headers.get_content_type()) or ".bin"
            config = app.config.load()

            jobs_dir = app.data_root / "cache" / "jobs"
            jobs_dir.mkdir(parents=True, exist_ok=True)
            fd, temporary_name = tempfile.mkstemp(prefix="audio-", suffix=extension, dir=jobs_dir)
            temporary = Path(temporary_name)
            try:
                remaining = length
                with os.fdopen(fd, "wb") as output:
                    while remaining:
                        chunk = self.rfile.read(min(1024 * 1024, remaining))
                        if not chunk:
                            raise ValueError("La transferencia de audio quedó incompleta.")
                        output.write(chunk)
                        remaining -= len(chunk)
                result = app.transcribers.transcribe(
                    temporary,
                    provider=provider,
                    model=model,
                    language=language,
                    device=str(config.get("localDevice", "auto")),
                    compute_type=str(config.get("computeType", "int8")),
                )
                self._send_json(result)
            finally:
                temporary.unlink(missing_ok=True)

        def _content_length(self, maximum: int) -> int:
            """Exige Content-Length positivo dentro del limite del endpoint."""
            raw_length = self.headers.get("Content-Length")
            if not raw_length:
                raise ValueError("Falta Content-Length.")
            try:
                length = int(raw_length)
            except ValueError as error:
                raise ValueError("Content-Length no es válido.") from error
            if length <= 0 or length > maximum:
                raise WnfValidationError("El contenido está vacío o supera el tamaño permitido.", "file_too_large")
            return length

        def _read_json(self, maximum: int) -> dict[str, Any]:
            """Lee un cuerpo JSON limitado y exige un objeto como raiz."""
            length = self._content_length(maximum)
            try:
                value = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise ValueError("El cuerpo JSON no es válido.") from error
            if not isinstance(value, dict):
                raise ValueError("El cuerpo JSON debe ser un objeto.")
            return value

        def _send_json(self, value: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
            """Serializa una respuesta JSON UTF-8 compacta con longitud explicita."""
            payload = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _send_file(
            self,
            path: Path,
            content_type: str,
            download_name: str,
            *,
            allow_range: bool,
            disposition: str = "inline",
        ) -> None:
            """Sirve archivos por bloques y opcionalmente implementa un rango HTTP."""
            size = path.stat().st_size
            start = 0
            end = size - 1
            status = HTTPStatus.OK
            range_header = self.headers.get("Range") if allow_range else None
            if range_header:
                match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
                if not match:
                    self.send_error(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    return
                if not match.group(1):
                    suffix_length = int(match.group(2) or 0)
                    start = max(0, size - suffix_length)
                    end = size - 1
                else:
                    start = int(match.group(1))
                    if match.group(2):
                        end = min(int(match.group(2)), size - 1)
                if start < 0 or start >= size or end < start:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
                status = HTTPStatus.PARTIAL_CONTENT

            length = end - start + 1
            encoded_name = urllib.parse.quote(Path(download_name).name)
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("Content-Disposition", f"{disposition}; filename*=UTF-8''{encoded_name}")
            if allow_range:
                self.send_header("Accept-Ranges", "bytes")
            if status == HTTPStatus.PARTIAL_CONTENT:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            with path.open("rb") as source:
                source.seek(start)
                remaining = length
                while remaining:
                    chunk = source.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)

        def _send_exception(self, error: Exception) -> None:
            """Traduce excepciones de dominio a codigos HTTP sin filtrar detalles internos."""
            if isinstance(error, PermissionError):
                self._send_json({"error": str(error), "code": "forbidden"}, HTTPStatus.FORBIDDEN)
                return
            if isinstance(error, SecretStoreError):
                self._send_json({"error": str(error), "code": "secret_store_error"}, HTTPStatus.SERVICE_UNAVAILABLE)
                return
            if isinstance(error, WnfValidationError):
                self._send_json({"error": str(error), "code": error.code}, HTTPStatus.UNPROCESSABLE_ENTITY)
                return
            if isinstance(error, TranscriptionError):
                status = error.status if 400 <= error.status <= 599 else HTTPStatus.UNPROCESSABLE_ENTITY
                self._send_json({"error": str(error), "code": error.code}, status)
                return
            if isinstance(error, FileNotFoundError):
                self._send_json({"error": "La nota no existe.", "code": "not_found"}, HTTPStatus.NOT_FOUND)
                return
            if isinstance(error, (ValueError, KeyError)):
                self._send_json({"error": str(error), "code": "bad_request"}, HTTPStatus.BAD_REQUEST)
                return
            self.log_error("Error interno: %r", error)
            self._send_json({"error": "Error interno del host local.", "code": "internal_error"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    return WhisperNotebookHandler


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    """Servidor concurrente que libera el puerto y no retiene hilos al cerrar."""

    daemon_threads = True
    allow_reuse_address = True


def create_server(host: str, requested_port: int, handler: type[SimpleHTTPRequestHandler]) -> tuple[ThreadingHTTPServer, int]:
    """Prueba veinte puertos consecutivos y devuelve el primero disponible."""
    if requested_port == 0:
        server = ReusableThreadingHTTPServer((host, 0), handler)
        return server, int(server.server_address[1])
    for port in range(requested_port, requested_port + 20):
        try:
            return ReusableThreadingHTTPServer((host, port), handler), port
        except OSError:
            continue
    raise OSError(f"No hay un puerto disponible entre {requested_port} y {requested_port + 19}.")


def parse_args() -> argparse.Namespace:
    """Define opciones de red, frontend, datos y apertura automatica."""
    parser = argparse.ArgumentParser(description="Host local de Whisper Notebook")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--static", type=Path, default=None, help="Carpeta del frontend compilado")
    parser.add_argument("--data-root", type=Path, default=None, help="Carpeta de datos (útil para pruebas)")
    parser.add_argument("--parent-pid", type=int, default=None, help="Cerrar el host cuando termine el launcher")
    parser.add_argument("--ready-file", type=Path, default=None, help="Publicar los datos del host al iniciar")
    parser.add_argument("--no-open", action="store_true", help="No abrir el navegador automáticamente")
    return parser.parse_args()


def write_ready_file(path: Path, url: str, port: int) -> None:
    """Publica de forma atomica la direccion elegida por el host."""
    destination = path.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps({"url": url, "port": port, "pid": os.getpid()}),
        encoding="utf-8",
    )
    os.replace(temporary, destination)


def process_is_running(process_id: int) -> bool:
    """Comprueba un PID sin enviar señales incompatibles con Windows."""
    if process_id <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        synchronize = 0x00100000
        wait_timeout = 0x00000102
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel32.OpenProcess(synchronize, False, process_id)
        if not handle:
            return False
        try:
            return kernel32.WaitForSingleObject(handle, 0) == wait_timeout
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(process_id, 0)
        return True
    except OSError:
        return False


def monitor_parent(parent_pid: int, server: ThreadingHTTPServer) -> None:
    """Cierra el servidor si el proceso de escritorio deja de existir."""
    while True:
        if not process_is_running(parent_pid):
            server.shutdown()
            return
        time.sleep(1)


def main() -> int:
    """Valida la compilacion, inicia servicios y garantiza su cierre ordenado."""
    args = parse_args()
    project_root = Path(__file__).resolve().parent.parent
    static_dir = (args.static or project_root / "dist").resolve()
    if not (static_dir / "index.html").is_file():
        print(f"No se encontró {static_dir / 'index.html'}. Ejecuta npm.cmd run build.", file=sys.stderr)
        return 2

    app = AppContext(project_root, static_dir, args.data_root)
    handler = make_handler(app)
    server, port = create_server(args.host, args.port, handler)
    url = f"http://{args.host}:{port}/"
    if args.ready_file:
        write_ready_file(args.ready_file, url, port)
    print(f"Whisper Notebook {__version__}")
    print(f"Biblioteca: {app.data_root}")
    print(f"Abre: {url}")
    if args.parent_pid and args.parent_pid > 0:
        threading.Thread(
            target=monitor_parent,
            args=(args.parent_pid, server),
            name="parent-monitor",
            daemon=True,
        ).start()
    if not args.no_open:
        threading.Timer(0.7, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\nCerrando Whisper Notebook...")
    finally:
        app.transcription_jobs.close()
        app.audio_jobs.close()
        app.lan_transfer.close()
        server.server_close()
        if args.ready_file:
            try:
                args.ready_file.expanduser().resolve().unlink(missing_ok=True)
            except OSError:
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
