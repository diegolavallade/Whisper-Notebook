# Motores de transcripción

Estado: contrato implementado por Whisper Notebook `0.3.0-beta.3`.

El catálogo vive en `runtime/provider_registry.py`, los adaptadores activos en
`runtime/transcribers_v2.py` y su ejecución asíncrona en
`runtime/transcription_jobs.py`. Consulta [`ARCHITECTURE.md`](ARCHITECTURE.md)
para ver el flujo completo desde la interfaz.

Whisper Notebook separa la interfaz, la cola de trabajos y los motores de transcripción. La UI consulta un catálogo y no contiene lógica específica para invocar proveedores.

## Catálogo

Cada motor publica un objeto con esta forma:

```json
{
  "id": "faster-whisper",
  "label": "faster-whisper",
  "kind": "local",
  "available": true,
  "reason": null,
  "models": [],
  "capabilities": {
    "cost": "free",
    "privacy": "local",
    "speed": "hardware-dependent",
    "diarization": false,
    "longAudio": true,
    "chunking": "engine",
    "hardware": "CPU o CUDA",
    "platforms": ["windows", "macos", "linux"]
  }
}
```

Los identificadores de motor y modelo son datos persistentes. No deben depender de la posición de una opción en la interfaz. `available` describe el estado actual del equipo; `reason` explica qué requisito falta.

## Contrato interno

Un adaptador debe proporcionar:

```python
def transcribe(
    audio_path: Path,
    *,
    provider: str,
    model: str,
    language: str,
    device: str = "auto",
    compute_type: str = "int8",
    progress: ProgressCallback | None = None,
    cancel_event: Event | None = None,
) -> dict:
    ...
```

El resultado normalizado contiene `text`, `segments`, `language`, `provider`, `model` y `chunks`. Cada segmento puede incluir `start`, `end`, `text` y `speaker`. El adaptador debe comprobar `cancel_event`, emitir progreso por etapas y eliminar todos sus temporales.

Los errores esperados usan `TranscriptionError` con un código estable y un estado HTTP apropiado. La clave u otra credencial nunca forma parte del catálogo, los trabajos, los archivos WNF ni las respuestas de error.

## Motores de Beta 3

| ID | Ejecución | Modelos | Audio largo | Diarización |
| --- | --- | --- | --- | --- |
| `faster-whisper` | Local, CTranslate2 | Carpetas configuradas | Gestionado por el motor | No |
| `whisper-cpp` | Local, `whisper-cli` | GGML/GGUF cuantizados | Gestionado por el motor | No |
| `openai` | API remota | Modelos declarados por la app | Conversión y fragmentación en la app | Según modelo |

Las carpetas de modelos forman una lista ordenada. La primera coincidencia tiene prioridad y cada modelo conserva una ruta estable. `whisper.cpp` acepta archivos llamados `ggml-*.bin` o `ggml-*.gguf`; `faster-whisper` detecta directorios CTranslate2 válidos.

OpenAI recibe una copia preparada para subida. El audio original permanece intacto. La app deja cada parte por debajo de 23 MiB, limita su duración a 15 minutos o 10 minutos para diarización y recodifica cada corte a WebM/Opus mono. Las partes tienen un segundo de solapamiento y el resultado se recompone sin repetir el borde.

`gpt-4o-transcribe-diarize` se presenta como experimental: su disponibilidad no implica que la separación de hablantes vaya a ser fiable para toda grabación. Si una parte contiene una repetición patológica, el adaptador la reintenta una vez sin `prompt`; si vuelve a fallar, devuelve `transcription_repetition_detected` y evita persistir texto corrupto.

## Añadir un proveedor

1. Crear un adaptador que produzca el resultado normalizado y traduzca sus errores.
2. Registrar su descriptor y capacidades en `ProviderRegistry.engines()`.
3. Enrutar su ID desde `ProviderRegistry.transcribe()`.
4. Guardar secretos en el almacén seguro del host, nunca en la configuración ni en el navegador.
5. Añadir pruebas de disponibilidad, cancelación, progreso, audio largo y normalización de segmentos.

Proveedores futuros como Gemini, Google Speech-to-Text, AssemblyAI, Deepgram o un servidor propio pueden seguir este contrato. Un adaptador `apple-native` tendría que vivir en un host para macOS/iOS y llamar al Speech framework del sistema; no se plantea extraer ni redistribuir modelos propietarios de Apple.

## API del host

- `GET /api/status` publica `providers.engines`.
- `POST /api/transcription-jobs` crea un trabajo y recibe el audio.
- `GET /api/transcription-jobs/{id}` devuelve estado, etapa, progreso y resultado.
- `DELETE /api/transcription-jobs/{id}` solicita cancelación.

Los estados terminales son `completed`, `failed` y `cancelled`. El audio temporal de un trabajo se elimina siempre al terminar.
