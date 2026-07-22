"""Pruebas unitarias del formato, limites y persistencia de la biblioteca WNF."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from runtime.config_store import ConfigStore
from runtime.wnf_library import WnfLibrary, WnfValidationError


NOTE_ID = "wn_0m123abcd_001122aabbcc"


def make_package(*, unsafe: bool = False) -> bytes:
    manifest = {
        "format": "whisper-notebook-file",
        "mimeType": "application/vnd.whisper-notebook+zip",
        "version": 1,
        "id": NOTE_ID,
        "createdAt": "2026-07-14T12:00:00.000Z",
        "entries": {
            "metadata": "metadata.json",
            "audio": "audio/original.wav",
            "transcript": "transcript/transcript.txt",
            "segments": "transcript/segments.json",
        },
    }
    metadata = {
        "schemaVersion": 1,
        "id": NOTE_ID,
        "title": "Nota de prueba",
        "createdAt": "2026-07-14T12:00:00.000Z",
        "updatedAt": "2026-07-14T12:01:00.000Z",
        "durationMs": 1000,
        "language": "es",
        "source": {"type": "imported", "originalName": "audio.wav"},
        "audio": {"entry": "audio/original.wav", "mimeType": "audio/wav", "extension": "wav", "bytes": 8},
        "transcription": {"provider": "manual", "model": "manual", "status": "complete", "wordCount": 3},
    }
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        archive.writestr("metadata.json", json.dumps(metadata))
        archive.writestr("transcript/transcript.txt", "Texto de prueba")
        archive.writestr("transcript/segments.json", "[]")
        archive.writestr("audio/original.wav", b"RIFF1234", compress_type=zipfile.ZIP_STORED)
        if unsafe:
            archive.writestr("../escape.txt", "no")
    return stream.getvalue()


class WnfLibraryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.library = WnfLibrary(self.root)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_save_read_extract_and_delete(self) -> None:
        package = make_package()
        summary = self.library.save_stream(io.BytesIO(package), len(package))
        self.assertEqual(summary["id"], NOTE_ID)
        self.assertEqual(len(self.library.list_notes()), 1)

        note = self.library.read_note(NOTE_ID)
        self.assertEqual(note["transcript"], "Texto de prueba")
        audio_path, mime_type, original_name = self.library.extract_audio(NOTE_ID)
        self.assertEqual(audio_path.read_bytes(), b"RIFF1234")
        self.assertEqual(mime_type, "audio/wav")
        self.assertEqual(original_name, "audio.wav")

        self.library.delete_note(NOTE_ID)
        self.assertEqual(self.library.list_notes(), [])

    def test_rejects_unsafe_zip_member(self) -> None:
        package = make_package(unsafe=True)
        with self.assertRaises(WnfValidationError):
            self.library.save_stream(io.BytesIO(package), len(package))

    def test_config_is_sanitized(self) -> None:
        config = ConfigStore(self.root).save({"provider": "otro", "localDevice": "dml", "openAfterSave": 0})
        self.assertEqual(config["provider"], "manual")
        self.assertEqual(config["localDevice"], "auto")
        self.assertFalse(config["openAfterSave"])


if __name__ == "__main__":
    unittest.main()
