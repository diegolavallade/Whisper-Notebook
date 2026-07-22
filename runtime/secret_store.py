from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from typing import Protocol


OPENAI_SECRET_NAME = "openai-api-key"


class SecretStoreError(RuntimeError):
    pass


class SecretBackend(Protocol):
    @property
    def available(self) -> bool: ...

    def read(self, name: str) -> str | None: ...

    def write(self, name: str, value: str) -> None: ...

    def delete(self, name: str) -> None: ...


class MemorySecretBackend:
    """Backend efimero usado exclusivamente por pruebas automatizadas."""

    def __init__(self) -> None:
        self._values: dict[str, str] = {}

    @property
    def available(self) -> bool:
        return True

    def read(self, name: str) -> str | None:
        return self._values.get(name)

    def write(self, name: str, value: str) -> None:
        self._values[name] = value

    def delete(self, name: str) -> None:
        self._values.pop(name, None)


class UnavailableSecretBackend:
    @property
    def available(self) -> bool:
        return False

    def read(self, name: str) -> str | None:
        return None

    def write(self, name: str, value: str) -> None:
        raise SecretStoreError("Este sistema no ofrece un almacen seguro de credenciales compatible.")

    def delete(self, name: str) -> None:
        return


if os.name == "nt":
    LPBYTE = ctypes.POINTER(wintypes.BYTE)

    class CREDENTIALW(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", wintypes.FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", LPBYTE),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]


class WindowsCredentialBackend:
    CRED_TYPE_GENERIC = 1
    CRED_PERSIST_LOCAL_MACHINE = 2
    ERROR_NOT_FOUND = 1168

    def __init__(self, namespace: str = "WhisperNotebook") -> None:
        self.namespace = namespace
        self._available = os.name == "nt"
        if not self._available:
            return
        self._advapi = ctypes.WinDLL("Advapi32.dll", use_last_error=True)
        self._advapi.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIALW), wintypes.DWORD]
        self._advapi.CredWriteW.restype = wintypes.BOOL
        self._advapi.CredReadW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.POINTER(ctypes.POINTER(CREDENTIALW)),
        ]
        self._advapi.CredReadW.restype = wintypes.BOOL
        self._advapi.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        self._advapi.CredDeleteW.restype = wintypes.BOOL
        self._advapi.CredFree.argtypes = [ctypes.c_void_p]
        self._advapi.CredFree.restype = None

    @property
    def available(self) -> bool:
        return self._available

    def _target(self, name: str) -> str:
        return f"{self.namespace}/{name}"

    def read(self, name: str) -> str | None:
        if not self.available:
            return None
        pointer = ctypes.POINTER(CREDENTIALW)()
        if not self._advapi.CredReadW(self._target(name), self.CRED_TYPE_GENERIC, 0, ctypes.byref(pointer)):
            error = ctypes.get_last_error()
            if error == self.ERROR_NOT_FOUND:
                return None
            raise SecretStoreError(f"Windows no pudo leer la credencial (error {error}).")
        try:
            credential = pointer.contents
            raw = ctypes.string_at(credential.CredentialBlob, credential.CredentialBlobSize)
            return raw.decode("utf-8")
        except (UnicodeDecodeError, ValueError) as error:
            raise SecretStoreError("La credencial guardada no se pudo descifrar.") from error
        finally:
            self._advapi.CredFree(pointer)

    def write(self, name: str, value: str) -> None:
        if not self.available:
            raise SecretStoreError("Windows Credential Manager no esta disponible.")
        raw = value.encode("utf-8")
        blob = (wintypes.BYTE * len(raw)).from_buffer_copy(raw)
        credential = CREDENTIALW()
        credential.Type = self.CRED_TYPE_GENERIC
        credential.TargetName = self._target(name)
        credential.Comment = "Whisper Notebook Beta 3"
        credential.CredentialBlobSize = len(raw)
        credential.CredentialBlob = ctypes.cast(blob, LPBYTE)
        credential.Persist = self.CRED_PERSIST_LOCAL_MACHINE
        credential.UserName = "OpenAI API"
        if not self._advapi.CredWriteW(ctypes.byref(credential), 0):
            error = ctypes.get_last_error()
            raise SecretStoreError(f"Windows no pudo guardar la credencial (error {error}).")

    def delete(self, name: str) -> None:
        if not self.available:
            return
        if not self._advapi.CredDeleteW(self._target(name), self.CRED_TYPE_GENERIC, 0):
            error = ctypes.get_last_error()
            if error != self.ERROR_NOT_FOUND:
                raise SecretStoreError(f"Windows no pudo eliminar la credencial (error {error}).")


class SecretStore:
    def __init__(self, backend: SecretBackend | None = None) -> None:
        requested = os.environ.get("WNOTEBOOK_SECRET_BACKEND", "").casefold()
        if backend is not None:
            self.backend = backend
        elif requested == "memory":
            self.backend = MemorySecretBackend()
        elif os.name == "nt":
            self.backend = WindowsCredentialBackend()
        else:
            self.backend = UnavailableSecretBackend()

    def get_openai_key(self) -> str | None:
        environment_key = os.environ.get("OPENAI_API_KEY", "").strip()
        return environment_key or self.backend.read(OPENAI_SECRET_NAME)

    def status(self) -> dict[str, object]:
        environment_key = bool(os.environ.get("OPENAI_API_KEY", "").strip())
        stored_key = bool(self.backend.read(OPENAI_SECRET_NAME))
        source = "environment" if environment_key else "system" if stored_key else "none"
        storage = (
            "windows-credential-manager"
            if isinstance(self.backend, WindowsCredentialBackend)
            else "memory"
            if isinstance(self.backend, MemorySecretBackend)
            else "unavailable"
        )
        return {
            "configured": environment_key or stored_key,
            "source": source,
            "storageAvailable": self.backend.available,
            "storage": storage,
        }

    def save_openai_key(self, value: str) -> dict[str, object]:
        key = str(value or "").strip()
        if len(key) < 20 or len(key) > 512 or any(character.isspace() for character in key):
            raise ValueError("La API key no tiene un formato valido.")
        self.backend.write(OPENAI_SECRET_NAME, key)
        return self.status()

    def delete_openai_key(self) -> dict[str, object]:
        self.backend.delete(OPENAI_SECRET_NAME)
        return self.status()
