"""Regresiones de proveedores, secretos y empaquetado introducidas en Beta 2."""

from __future__ import annotations

import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from runtime.config_store import ConfigStore
from runtime.provider_registry import ProviderRegistry
from runtime.secret_store import MemorySecretBackend, SecretStore
from runtime.transcribers_v2 import TranscriberRegistry, _has_pathological_repetition
from runtime.wnf_library import WnfLibrary


NOTE_ID = "wn_beta2test_123456abcdef"


class Beta2Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_secure_secret_backend_never_exposes_value_in_status(self) -> None:
        store = SecretStore(MemorySecretBackend())
        status = store.save_openai_key("sk-test-12345678901234567890")
        self.assertEqual(
            status,
            {"configured": True, "source": "system", "storageAvailable": True, "storage": "memory"},
        )
        self.assertNotIn("sk-test", str(status))
        self.assertEqual(store.get_openai_key(), "sk-test-12345678901234567890")
        self.assertFalse(store.delete_openai_key()["configured"])

    def test_config_keeps_ordered_model_paths_and_sound_preferences(self) -> None:
        first = self.root / "models-a"
        second = self.root / "models-b"
        config = ConfigStore(self.root).save(
            {
                "modelPaths": [str(first), str(second), str(first)],
                "soundsEnabled": False,
                "soundVolume": 4,
                "libraryPath": str(self.root / "library-custom"),
            }
        )
        self.assertEqual(config["modelPaths"], [str(first), str(second)])
        self.assertFalse(config["soundsEnabled"])
        self.assertEqual(config["soundVolume"], 1.0)

    def test_model_roots_are_ordered_and_duplicate_names_resolve_to_first(self) -> None:
        roots = [self.root / "first", self.root / "second"]
        for root in roots:
            model = root / "faster-whisper-small"
            model.mkdir(parents=True)
            (model / "config.json").write_text("{}", encoding="utf-8")
            (model / "model.bin").write_bytes(b"model")
        registry = TranscriberRegistry(self.root)
        registry.configure_model_paths([str(path) for path in roots])
        models = registry.list_local_models()
        self.assertEqual(len(models), 1)
        self.assertTrue(os.path.samefile(models[0]["root"], roots[0]))
        self.assertTrue(
            os.path.samefile(
                registry._resolve_model_dir("small"),
                roots[0] / "faster-whisper-small",
            )
        )

    def test_packaged_model_root_remains_available_after_custom_paths(self) -> None:
        packaged = self.root / "packaged-models"
        custom = self.root / "custom-models"
        with patch.dict(os.environ, {"WNOTEBOOK_MODELS_ROOT": str(packaged)}):
            registry = TranscriberRegistry(self.root)
            registry.configure_model_paths([str(custom)])

        self.assertEqual(registry.model_roots, (custom.resolve(), packaged.resolve()))
        self.assertTrue(packaged.is_dir())

    def test_faster_whisper_result_uses_stable_provider_id(self) -> None:
        model = self.root / "models" / "faster-whisper-small"
        model.mkdir(parents=True)
        (model / "config.json").write_text("{}", encoding="utf-8")
        (model / "model.bin").write_bytes(b"model")
        audio = self.root / "audio.wav"
        audio.write_bytes(b"RIFF")
        registry = TranscriberRegistry(self.root)
        registry.configure_model_paths([str(model.parent)])

        def complete(command, **_kwargs):
            output_dir = Path(command[command.index("--output_dir") + 1])
            (output_dir / "audio.txt").write_text("Texto", encoding="utf-8")
            return 0, "", ""

        with patch.object(registry, "find_whisper_cli", return_value="whisper-ctranslate2"), patch.object(
            registry,
            "_run_process",
            side_effect=complete,
        ):
            result = registry.transcribe(
                audio,
                provider="faster-whisper",
                model="small",
                language="es",
            )
        self.assertEqual(result["provider"], "faster-whisper")

    def test_provider_catalog_declares_capabilities_and_discovers_cpp_models(self) -> None:
        root = self.root / "models"
        root.mkdir()
        (root / "ggml-tiny-q5_1.bin").write_bytes(b"quantized")
        registry = ProviderRegistry(self.root, lambda: None)
        registry.configure_model_paths([str(root)])
        engines = {engine["id"]: engine for engine in registry.engines()}
        self.assertEqual(set(engines), {"faster-whisper", "whisper-cpp", "openai"})
        self.assertEqual(engines["whisper-cpp"]["models"][0]["name"], "tiny-q5_1")
        for engine in engines.values():
            self.assertEqual(
                set(engine["capabilities"]),
                {"cost", "privacy", "speed", "diarization", "longAudio", "chunking", "hardware", "platforms"},
            )

    def test_remote_chunks_are_merged_without_repeating_overlap(self) -> None:
        audio = self.root / "audio.webm"
        audio.write_bytes(b"audio")
        registry = TranscriberRegistry(self.root, lambda: "sk-test-12345678901234567890")
        parts = [(audio, 0.0, 10.0), (audio, 9.0, 20.0)]
        responses = [
            {"text": "Hola mundo esto es prueba", "language": "es"},
            {"text": "esto es prueba de Beta dos", "language": "es"},
        ]
        with patch.object(registry, "_prepare_remote_parts", return_value=parts), patch.object(
            registry,
            "_openai_request",
            side_effect=responses,
        ):
            result = registry.transcribe(
                audio,
                provider="openai",
                model="gpt-4o-mini-transcribe",
                language="es",
            )
        self.assertEqual(result["text"], "Hola mundo esto es prueba de Beta dos")
        self.assertEqual(result["chunks"], 2)
        self.assertEqual(len(result["segments"]), 2)

    def test_pathological_transcript_repetition_is_detected(self) -> None:
        self.assertTrue(_has_pathological_repetition("eco " * 40))
        self.assertTrue(_has_pathological_repetition(("esto es un bucle " * 12).strip()))
        self.assertFalse(
            _has_pathological_repetition(
                "Esta es una transcripción normal con ideas distintas y una extensión suficiente para validar el detector sin falsos positivos en una clase."
            )
        )

    def test_diarization_request_uses_supported_openai_parameters(self) -> None:
        audio = self.root / "meeting.wav"
        audio.write_bytes(b"RIFF")
        registry = TranscriberRegistry(self.root, lambda: "sk-test-12345678901234567890")
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b'{"text":"Hola","segments":[]}'
        with patch("runtime.transcribers_v2.urllib.request.urlopen", return_value=response) as urlopen:
            registry._openai_request(
                audio,
                model="gpt-4o-transcribe-diarize",
                language="es",
                prompt="Este texto no debe enviarse",
                api_key="sk-test-12345678901234567890",
            )
        request_body = urlopen.call_args.args[0].data
        self.assertIn(b'diarized_json', request_body)
        self.assertIn(b'name="chunking_strategy"', request_body)
        self.assertIn(b'auto', request_body)
        self.assertNotIn(b'name="prompt"', request_body)

    def test_host_creates_and_updates_wnf_without_compressing_audio(self) -> None:
        audio = self.root / "source.wav"
        audio.write_bytes(b"RIFF" + b"\x00" * 2048)
        library = WnfLibrary(self.root)
        descriptor = {
            "id": NOTE_ID,
            "title": "Beta 2",
            "createdAt": "2026-07-15T12:00:00Z",
            "updatedAt": "2026-07-15T12:00:00Z",
            "audioName": "source.wav",
            "audioMimeType": "audio/wav",
            "durationMs": 1000,
            "transcript": "Texto inicial",
            "segments": [],
            "language": "es",
            "provider": "manual",
            "model": "manual",
            "sourceType": "imported",
        }
        library.save_note_from_audio(audio, descriptor)
        package_path = library.package_path(NOTE_ID)
        with zipfile.ZipFile(package_path) as archive:
            self.assertEqual(archive.getinfo("audio/original.wav").compress_type, zipfile.ZIP_STORED)
        library.update_note(NOTE_ID, title="Beta 2 actualizada", transcript="Texto actualizado")
        note = library.read_note(NOTE_ID)
        self.assertEqual(note["metadata"]["title"], "Beta 2 actualizada")
        self.assertEqual(note["transcript"], "Texto actualizado")
        extracted, _, _ = library.extract_audio(NOTE_ID)
        self.assertEqual(extracted.read_bytes(), audio.read_bytes())


if __name__ == "__main__":
    unittest.main()
