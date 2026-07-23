"""Regresiones de biblioteca, audio largo y reintentos introducidas en Beta 3."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from unittest.mock import patch

from runtime.media_tools import normalized_audio_mime
from runtime.server import create_server, process_is_running, write_ready_file
from runtime.transcribers_v2 import OPENAI_PART_BYTES, REMOTE_PART_SECONDS, TranscriberRegistry
from runtime.wnf_library import WnfLibrary


NOTE_ID = "wn_beta3test_abcdef123456"


def descriptor(**overrides):
    value = {
        "id": NOTE_ID,
        "title": "Nota organizada",
        "createdAt": "2026-07-21T12:00:00Z",
        "updatedAt": "2026-07-21T12:00:00Z",
        "audioName": "clase.m4a",
        "audioMimeType": "audio/x-m4a",
        "durationMs": 0,
        "transcript": "Contenido de la clase",
        "segments": [],
        "language": "es",
        "provider": "manual",
        "model": "manual",
        "sourceType": "imported",
    }
    value.update(overrides)
    return value


class Beta3Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_server_returns_the_real_ephemeral_port(self) -> None:
        server, port = create_server("127.0.0.1", 0, BaseHTTPRequestHandler)
        try:
            self.assertGreater(port, 0)
            self.assertEqual(server.server_address[1], port)
        finally:
            server.server_close()

    def test_ready_file_contains_the_bound_address(self) -> None:
        destination = self.root / "desktop" / "ready.json"
        write_ready_file(destination, "http://127.0.0.1:49152/", 49152)

        payload = json.loads(destination.read_text(encoding="utf-8"))
        self.assertEqual(payload["url"], "http://127.0.0.1:49152/")
        self.assertEqual(payload["port"], 49152)
        self.assertGreater(payload["pid"], 0)

    def test_parent_monitor_can_see_the_current_process(self) -> None:
        self.assertTrue(process_is_running(os.getpid()))
        self.assertFalse(process_is_running(-1))

    def test_m4a_uses_browser_compatible_mime_and_host_duration(self) -> None:
        audio = self.root / "clase.m4a"
        audio.write_bytes(b"audio")
        library = WnfLibrary(self.root)
        with patch("runtime.wnf_library.probe_media", return_value={"durationMs": 3_600_000, "codec": "aac", "format": "mov,mp4"}):
            library.save_note_from_audio(audio, descriptor())
        note = library.read_note(NOTE_ID)
        self.assertEqual(note["metadata"]["durationMs"], 3_600_000)
        self.assertEqual(note["metadata"]["audio"]["mimeType"], "audio/mp4")
        self.assertEqual(normalized_audio_mime("otra.m4a", "application/octet-stream"), "audio/mp4")

    def test_folders_and_trash_do_not_rewrite_note_identity(self) -> None:
        audio = self.root / "clase.m4a"
        audio.write_bytes(b"audio")
        library = WnfLibrary(self.root)
        with patch("runtime.wnf_library.probe_media", return_value={"durationMs": 1000, "codec": "aac", "format": "mov"}):
            library.save_note_from_audio(audio, descriptor())
        folder = library.create_folder("Seminarios")
        moved = library.assign_note(NOTE_ID, folder["id"])
        self.assertEqual(moved["folderId"], folder["id"])
        self.assertEqual([note["id"] for note in library.list_notes(folder["id"])], [NOTE_ID])
        self.assertEqual(library.list_notes(""), [])

        library.trash_note(NOTE_ID)
        self.assertEqual(library.list_notes(), [])
        self.assertEqual(library.list_trashed_notes()[0]["id"], NOTE_ID)
        restored = library.restore_note(NOTE_ID)
        self.assertEqual(restored["id"], NOTE_ID)
        self.assertEqual(restored["folderId"], folder["id"])

        library.delete_folder(folder["id"])
        self.assertEqual(library.list_notes()[0]["folderId"], "")

    def test_cache_lock_cannot_turn_a_completed_delete_into_an_error(self) -> None:
        audio = self.root / "clase.m4a"
        audio.write_bytes(b"audio")
        library = WnfLibrary(self.root)
        with patch("runtime.wnf_library.probe_media", return_value={"durationMs": 1000, "codec": "aac", "format": "mov"}):
            library.save_note_from_audio(audio, descriptor())
        cache = library.cache_dir / NOTE_ID
        cache.mkdir(parents=True)
        (cache / "audio-abierto.m4a").write_bytes(b"cache")

        library.trash_note(NOTE_ID)
        self.assertTrue(library.is_trashed(NOTE_ID))
        library.restore_note(NOTE_ID)
        with patch("runtime.wnf_library.shutil.rmtree", side_effect=PermissionError(32, "archivo en uso")):
            library.delete_note(NOTE_ID)
        self.assertEqual(library.list_notes(), [])

    def test_long_remote_audio_is_split_by_duration_even_when_small(self) -> None:
        self.assertLess(OPENAI_PART_BYTES, 25_000_000)
        audio = self.root / "long.wav"
        audio.write_bytes(b"small-file")
        work = self.root / "work"
        work.mkdir()
        registry = TranscriberRegistry(self.root)

        def produce(command, **_kwargs):
            Path(command[-1]).write_bytes(b"part")
            return 0, "", ""

        with patch.object(registry, "_probe_duration", return_value=REMOTE_PART_SECONDS * 2 + 20), patch.object(
            registry,
            "find_ffmpeg",
            return_value="ffmpeg",
        ), patch.object(registry, "_run_process", side_effect=produce):
            parts = registry._prepare_remote_parts(audio, work, None, None)
        self.assertEqual(len(parts), 3)
        self.assertTrue(all(end - start <= REMOTE_PART_SECONDS for _, start, end in parts))

    def test_remote_retries_a_pathological_part_without_propagating_prompt(self) -> None:
        audio = self.root / "audio.webm"
        audio.write_bytes(b"audio")
        registry = TranscriberRegistry(self.root, lambda: "sk-test-12345678901234567890")
        repeated = {"text": "eco " * 40, "language": "es"}
        recovered = {"text": "La segunda respuesta ya contiene una transcripción normal y útil.", "language": "es"}
        with patch.object(registry, "_prepare_remote_parts", return_value=[(audio, 0.0, 10.0)]), patch.object(
            registry,
            "_openai_request",
            side_effect=[repeated, recovered],
        ) as request:
            result = registry.transcribe(audio, provider="openai", model="gpt-4o-mini-transcribe", language="es")
        self.assertEqual(request.call_count, 2)
        self.assertEqual(result["text"], recovered["text"])
        self.assertEqual(len(result["warnings"]), 1)
        self.assertEqual(request.call_args_list[1].kwargs["prompt"], "")


if __name__ == "__main__":
    unittest.main()
