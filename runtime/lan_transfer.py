"""Receptor HTTP temporal para ingresar audios desde la misma red local."""

from __future__ import annotations

import html
import json
import os
import re
import secrets
import socket
import threading
import urllib.parse
import uuid
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from runtime.media_tools import normalized_audio_mime
from runtime.wnf_library import MAX_PACKAGE_BYTES


ALLOWED_SUFFIXES = {".aac", ".flac", ".m4a", ".mp3", ".mp4", ".mpeg", ".mpga", ".ogg", ".opus", ".wav", ".webm"}
FILE_ID_PATTERN = re.compile(r"^[a-f0-9]{32}$")
SHORT_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _safe_name(value: str) -> str:
    """Reduce un nombre remoto a una extension de audio permitida y base segura."""
    name = Path(value).name[:180]
    stem = re.sub(r"[^a-zA-Z0-9._ -]+", "-", Path(name).stem).strip(" ._-")[:140] or "audio"
    suffix = Path(name).suffix.casefold()
    if suffix not in ALLOWED_SUFFIXES:
        raise ValueError("Selecciona un archivo de audio compatible.")
    return f"{stem}{suffix}"


def _local_ip() -> str:
    """Intenta descubrir la IP LAN sin enviar trafico de aplicacion a Internet."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("192.0.2.1", 80))
        address = str(sock.getsockname()[0])
        if address and not address.startswith("127."):
            return address
    except OSError:
        pass
    finally:
        sock.close()
    try:
        addresses = socket.gethostbyname_ex(socket.gethostname())[2]
        return next(address for address in addresses if not address.startswith("127."))
    except (OSError, StopIteration):
        return "127.0.0.1"


class _LanServer(ThreadingHTTPServer):
    """Servidor dedicado cuyas solicitudes no impiden que el proceso termine."""

    daemon_threads = True
    allow_reuse_address = True


class LanTransferManager:
    """Controla una sesion LAN, sus rutas secretas y la bandeja de recibidos."""

    def __init__(self, inbox_dir: Path) -> None:
        """Prepara la bandeja y el estado inicialmente inactivo del receptor."""
        self.inbox_dir = inbox_dir.resolve()
        self.inbox_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._server: _LanServer | None = None
        self._thread: threading.Thread | None = None
        self._token = ""
        self._short_code = ""
        self._port = 0
        self._started_at: str | None = None

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        """Construye un handler ligado a esta sesion sin publicar estado global."""
        manager = self

        class TransferHandler(BaseHTTPRequestHandler):
            """Sirve la pagina minima y recibe un unico archivo por PUT."""

            server_version = "WhisperNotebookTransfer/1"

            def log_message(self, _format: str, *_args: Any) -> None:
                """Silencia el log HTTP estandar para no imprimir rutas secretas."""
                return

            def end_headers(self) -> None:
                """Añade encabezados defensivos a todas las respuestas."""
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Cache-Control", "no-store")
                super().end_headers()

            def _authorized_prefix(self, suffix: str = "") -> str | None:
                """Acepta la ruta larga o el codigo corto de la sesion vigente."""
                requested = urllib.parse.urlparse(self.path).path
                for prefix in manager._access_paths():
                    if requested == f"{prefix}{suffix}":
                        return prefix
                return None

            def do_GET(self) -> None:
                """Entrega la pagina autocontenida solo a una ruta autorizada."""
                access_path = self._authorized_prefix()
                if not access_path:
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                page = manager._upload_page(access_path).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)

            def do_PUT(self) -> None:
                """Guarda la carga por bloques y la publica con reemplazo atomico."""
                if not self._authorized_prefix("/upload"):
                    self._json({"error": "Ruta no encontrada."}, HTTPStatus.NOT_FOUND)
                    return
                try:
                    raw_length = self.headers.get("Content-Length", "")
                    length = int(raw_length)
                    if length <= 0 or length > MAX_PACKAGE_BYTES:
                        raise ValueError("El archivo está vacío o supera 16 GB.")
                    query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                    file_name = _safe_name(query.get("name", [""])[0])
                    file_id = uuid.uuid4().hex
                    target = manager.inbox_dir / f"{file_id}__{file_name}"
                    temporary = target.with_suffix(target.suffix + ".uploading")
                    remaining = length
                    try:
                        with temporary.open("wb") as output:
                            while remaining:
                                chunk = self.rfile.read(min(1024 * 1024, remaining))
                                if not chunk:
                                    raise ValueError("La transferencia quedó incompleta.")
                                output.write(chunk)
                                remaining -= len(chunk)
                            output.flush()
                            os.fsync(output.fileno())
                        os.replace(temporary, target)
                    finally:
                        temporary.unlink(missing_ok=True)
                    self._json({"received": True, "file": manager._file_summary(target)}, HTTPStatus.CREATED)
                except (ValueError, OSError) as error:
                    self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)

            def _json(self, value: Any, status: HTTPStatus) -> None:
                """Envia una respuesta JSON UTF-8 con longitud explicita."""
                payload = json.dumps(value, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        return TransferHandler

    def _access_paths(self) -> tuple[str, str]:
        """Devuelve las dos rutas equivalentes y no adivinables de la sesion."""
        return (f"/t/{self._token}", f"/r/{self._short_code}")

    def _upload_page(self, access_path: str) -> str:
        """Genera el cliente de carga autocontenido apuntando a la ruta vigente."""
        upload_path = f"{access_path}/upload"
        return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Enviar a Whisper Notebook</title><style>
:root{{font-family:system-ui,sans-serif;color:#14171a;background:#eef7f3}}*{{box-sizing:border-box}}body{{margin:0;min-height:100vh;display:grid;place-items:center;padding:20px}}main{{width:min(520px,100%);padding:24px;border:2px solid #14171a;border-radius:8px;background:#fffef8;box-shadow:5px 5px 0 #14171a22}}h1{{font-size:24px;margin:0 0 8px}}p{{color:#566168}}label{{display:grid;place-items:center;min-height:180px;margin:20px 0;padding:18px;border:2px dashed #14171a;border-radius:8px;background:#f5fbfa;text-align:center;cursor:pointer}}input{{max-width:100%}}button{{width:100%;height:46px;border:2px solid #14171a;border-radius:6px;background:#1677ff;color:white;font-weight:800;cursor:pointer}}button:disabled{{opacity:.5}}progress{{width:100%;margin:16px 0}}#status{{min-height:24px;font-weight:700}}</style></head>
<body><main><h1>Enviar audio</h1><p>El archivo llegará a la bandeja de entrada de Whisper Notebook en este equipo.</p><label><input id="file" type="file" accept="audio/*,.m4a,.mp3,.wav,.ogg,.webm,.flac"><strong id="name">Seleccionar archivo de audio</strong></label><button id="send" disabled>Enviar</button><progress id="progress" max="100" value="0"></progress><div id="status" role="status"></div></main>
<script>const f=document.querySelector('#file'),b=document.querySelector('#send'),n=document.querySelector('#name'),p=document.querySelector('#progress'),s=document.querySelector('#status');f.onchange=()=>{{n.textContent=f.files[0]?.name||'Seleccionar archivo de audio';b.disabled=!f.files[0]}};b.onclick=()=>{{const file=f.files[0];if(!file)return;b.disabled=true;s.textContent='Enviando…';const x=new XMLHttpRequest();x.open('PUT','{html.escape(upload_path)}?name='+encodeURIComponent(file.name));x.upload.onprogress=e=>{{if(e.lengthComputable)p.value=e.loaded/e.total*100}};x.onload=()=>{{let r={{}};try{{r=JSON.parse(x.responseText)}}catch{{}}s.textContent=x.status<300?'Archivo recibido. Ya puedes cerrar esta página.':(r.error||'No se pudo enviar.');b.disabled=false}};x.onerror=()=>{{s.textContent='Se perdió la conexión.';b.disabled=false}};x.send(file)}};</script></body></html>"""

    def start(self, requested_port: int = 8766) -> dict[str, Any]:
        """Abre hasta veinte puertos candidatos y crea secretos nuevos por sesion."""
        with self._lock:
            if self._server:
                return self.status()
            self._token = secrets.token_urlsafe(18)
            code = "".join(secrets.choice(SHORT_CODE_ALPHABET) for _ in range(8))
            self._short_code = f"{code[:4]}-{code[4:]}"
            server: _LanServer | None = None
            for port in range(requested_port, requested_port + 20):
                try:
                    server = _LanServer(("0.0.0.0", port), self._handler())
                    self._port = port
                    break
                except OSError:
                    continue
            if not server:
                raise OSError("No se encontró un puerto libre para la transferencia local.")
            self._server = server
            self._started_at = datetime.now(timezone.utc).isoformat()
            self._thread = threading.Thread(target=server.serve_forever, name="wn-lan-transfer", daemon=True)
            self._thread.start()
            return self.status()

    def stop(self) -> dict[str, Any]:
        """Invalida rutas antes de apagar y cerrar el servidor HTTP."""
        with self._lock:
            server = self._server
            self._server = None
            self._thread = None
            self._started_at = None
            self._token = ""
            self._short_code = ""
            self._port = 0
        if server:
            server.shutdown()
            server.server_close()
        return self.status()

    def status(self) -> dict[str, Any]:
        """Construye el estado publico incluyendo URLs solo mientras esta activo."""
        with self._lock:
            active = self._server is not None
            local_ip = _local_ip() if active else None
            return {
                "active": active,
                "localIp": local_ip,
                "port": self._port if active else None,
                "url": f"http://{local_ip}:{self._port}/t/{self._token}" if active else None,
                "shortUrl": f"http://{local_ip}:{self._port}/r/{self._short_code}" if active else None,
                "accessCode": self._short_code if active else None,
                "startedAt": self._started_at,
                "files": self.list_files(),
            }

    def _file_summary(self, path: Path) -> dict[str, Any]:
        """Convierte el nombre interno ID__nombre en metadatos para la interfaz."""
        file_id, separator, original_name = path.name.partition("__")
        if not separator or not FILE_ID_PATTERN.fullmatch(file_id):
            raise FileNotFoundError(path.name)
        stat = path.stat()
        return {
            "id": file_id,
            "name": original_name,
            "bytes": stat.st_size,
            "receivedAt": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
            "mimeType": normalized_audio_mime(original_name),
        }

    def list_files(self) -> list[dict[str, Any]]:
        """Lista recibidos completos, omite temporales y ordena del mas nuevo."""
        files: list[dict[str, Any]] = []
        for path in self.inbox_dir.iterdir():
            if not path.is_file() or ".uploading" in path.name:
                continue
            try:
                files.append(self._file_summary(path))
            except (OSError, FileNotFoundError):
                continue
        return sorted(files, key=lambda value: str(value["receivedAt"]), reverse=True)

    def file(self, file_id: str) -> tuple[Path, str, str]:
        """Resuelve un ID validado a ruta, nombre original y MIME canonico."""
        if not FILE_ID_PATTERN.fullmatch(file_id):
            raise FileNotFoundError(file_id)
        match = next(self.inbox_dir.glob(f"{file_id}__*"), None)
        if not match or not match.is_file():
            raise FileNotFoundError(file_id)
        summary = self._file_summary(match)
        return match, str(summary["name"]), str(summary["mimeType"])

    def delete_file(self, file_id: str) -> None:
        """Elimina permanentemente un recibido previamente validado."""
        path, _, _ = self.file(file_id)
        path.unlink()

    def close(self) -> None:
        """Alias de cierre utilizado durante la terminacion del host."""
        self.stop()
