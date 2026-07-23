# Whisper Notebook

Beta 3 de Whisper Notebook: captura o importa audio, transcribe mediante motores intercambiables y guarda cada nota como un archivo portátil `.wnf`.

## Ejecutar

En Windows:

```powershell
.\run.ps1
```

El host abre la aplicación en `http://127.0.0.1:8765`. La biblioteca, las carpetas de modelos y los sonidos se configuran desde Ajustes. Si el frontend se abre desde un paquete `.tapp` sin host, usa IndexedDB como biblioteca de respaldo.

Para recompilar al arrancar:

```powershell
.\run.ps1 -Rebuild
```

## Arquitectura y mapa del código

La guía [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) recorre los puntos de
entrada, el estado del frontend, la API local, los trabajos en segundo plano,
la persistencia, la seguridad y las piezas heredadas. Es el punto de partida
recomendado antes de modificar un flujo completo.

## Formato WNF

Un `.wnf` es un ZIP con extensión propia. La versión 1 contiene:

```text
manifest.json
metadata.json
audio/original.<ext>
transcript/transcript.txt
transcript/segments.json
```

El audio se guarda con método `STORE` porque MP3, M4A, Opus y formatos similares ya están comprimidos. El host crea WNF mediante streaming y ZIP64, lee manifiesto, metadatos y texto directamente del ZIP, y solo extrae el audio a `data/cache` cuando se solicita reproducción por primera vez.

La biblioteca mantiene `data/library/index.json` como índice regenerable. Las carpetas, asignaciones y papelera viven en `library-state.json`, de modo que organizar una nota no obliga a reempaquetar su WNF. Los `.wnf` siguen siendo la fuente de verdad y admiten paquetes de hasta 16 GiB.

El contrato completo está en [`docs/WNF-v1.md`](docs/WNF-v1.md).

## Motores de transcripción

La UI consume un catálogo de motores. Cada adaptador declara costo, privacidad, velocidad, diarización, soporte para audio largo, estrategia de fragmentación, hardware y plataformas. El contrato está en [`docs/PROVIDERS.md`](docs/PROVIDERS.md).

Beta 3 registra:

- `faster-whisper`: motor local CTranslate2, con CPU o CUDA.
- `whisper-cpp`: motor local ligero para modelos cuantizados GGML/GGUF.
- `openai`: motor remoto con preparación y fragmentación automática para cargas mayores de 25 MB.

La lista de carpetas de modelos es ordenada. Si un mismo modelo aparece en varias ubicaciones, se muestra una sola vez y la primera carpeta tiene prioridad.

## faster-whisper

La integración conserva la estrategia del prototipo de `carroña`:

1. Busca `whisper-ctranslate2` en `WNOTEBOOK_WHISPER_CLI`, `.venv`, la instalación activa de Python y `PATH`.
2. Busca modelos CTranslate2 en todas las carpetas configuradas.
3. Si CUDA, cuDNN o cuBLAS falla, reintenta una vez en CPU con `int8`.

En desarrollo, la dependencia opcional puede instalarse con:

```powershell
python -m pip install -r requirements-local.txt
```

Los modelos no se descargan automáticamente durante desarrollo. El instalador
de Windows sí permite elegir y descargar modelos verificados.

## whisper.cpp

Busca `whisper-cli` en `WNOTEBOOK_WHISPER_CPP`, `tools/whisper.cpp`, `runtime/bin` y `PATH`. Los modelos deben llamarse `ggml-*.bin` o `ggml-*.gguf` y vivir en alguna carpeta configurada. FFmpeg convierte temporalmente el audio a WAV mono de 16 kHz cuando es necesario.

## OpenAI

En Windows, la API key ingresada desde Ajustes se guarda en Credential Manager. El frontend solo conoce si existe una credencial; nunca puede volver a leerla. Para desarrollo también se admite:

```powershell
$env:OPENAI_API_KEY="tu-clave"
.\run.ps1
```

El proveedor usa `POST /v1/audio/transcriptions`. Expone `gpt-4o-mini-transcribe`, `gpt-4o-transcribe`, `gpt-4o-transcribe-diarize` y `whisper-1`.

La [guía oficial de Speech to text](https://developers.openai.com/api/docs/guides/speech-to-text) fija un máximo de 25 MB por carga. Para conservar margen frente al cuerpo multipart y a la interpretación decimal del límite, Whisper Notebook acepta como máximo 23 MiB por parte. El modelo de diarización solicita `diarized_json` y `chunking_strategy=auto`, sin enviar `prompt`; la interfaz lo marca como experimental.

Los archivos incompatibles, demasiado pesados o demasiado largos se convierten a una copia WebM/Opus mono. La aplicación crea partes de hasta 15 minutos, o 10 minutos para diarización, con un segundo de solapamiento y límites válidos recodificados. Si una respuesta cae en una repetición anómala de palabra o frase, esa parte se reintenta una vez sin contexto; una segunda respuesta corrupta se rechaza en vez de guardarse. El audio original nunca se reemplaza dentro del WNF.

## Biblioteca y avisos

La biblioteca permite crear carpetas, alternar entre lista y cuadrícula, mover notas y usar una papelera opcional. El historial de la campana conserva localmente los últimos avisos de éxito, información y error; puede desactivarse desde Ajustes.

Los M4A se publican como `audio/mp4`, se sirven con solicitudes HTTP Range y su duración se obtiene con `ffprobe` cuando el navegador o los metadatos originales no la informan.

## Utilidades de audio

La pestaña Utilidades convierte una copia a MP3, M4A, WebM/Opus, WAV o FLAC mediante FFmpeg. También puede abrir, de forma explícita y temporal, un receptor HTTP en la red local. La app muestra un enlace corto de sesión, un código de acceso y un QR generado localmente. Los audios recibidos se pueden previsualizar y enviar a Capturar para transcribirlos o cargar en Conversión.

El receptor sólo acepta extensiones de audio y guarda lo recibido en `data/inbox`; se cierra al pulsar Cerrar o al terminar el host. El acceso es temporal y exclusivo de la red local: no debe publicarse ese puerto en Internet.

## Empaquetar TAPP

```powershell
.\build.ps1
```

El resultado queda en `release/WhisperNotebook.tapp`. Su manifiesto usa `dist/index.html`, conforme al formato esperado por TAPP Launcher.

## Distribución de Windows

La Fase 2 incorpora un launcher WPF/WebView2 dedicado y un instalador para
usuarios no técnicos. El usuario abre un solo acceso directo; internamente el
launcher carga `WhisperNotebook.tapp`, inicia el backend en un puerto efímero y
usa runtimes portables de Python, FFmpeg y whisper.cpp. La instalación completa
puede añadir CTranslate2/faster-whisper y modelos descargados con verificación
SHA-256.

```powershell
powershell.exe -ExecutionPolicy Bypass -File packaging\windows\build.ps1
```

El instalador se genera en
`release/windows/WhisperNotebook-Setup-0.3.0-beta.3-win-x64.exe`. La arquitectura,
componentes, rutas y criterios de publicación están en
[`docs/DISTRIBUTION.md`](docs/DISTRIBUTION.md).

## Desarrollo y pruebas

```powershell
npm.cmd run build
npm.cmd test
python -m unittest discover -s tests/python -p "test_*.py"
npm.cmd run test:e2e
```

`npm.cmd run dev` sirve el frontend con Vite. Para usar la API durante desarrollo, ejecuta también `python runtime/server.py --no-open` en otro terminal.
