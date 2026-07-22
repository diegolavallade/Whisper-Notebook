# Whisper Notebook File v1

Estado: implementado por Whisper Notebook `0.3.0-beta.3`.

Implementaciones de referencia: `src/core/wnf.js` para el modo navegador y
`runtime/wnf_library.py` junto con `runtime/package_sessions.py` para el host.
El contexto general está en [`ARCHITECTURE.md`](ARCHITECTURE.md).

## Identidad

- Extensión: `.wnf`
- Tipo de medio: `application/vnd.whisper-notebook+zip`
- Contenedor: ZIP
- Codificación de texto: UTF-8
- Identificador: `wn_<tiempo-base36>_<12-hex>`, único y ordenable aproximadamente por creación

## Entradas obligatorias

```text
manifest.json
metadata.json
audio/original.<ext>
transcript/transcript.txt
transcript/segments.json
```

El audio debe conservar su formato original cuando sea posible. La entrada de audio se escribe con compresión ZIP `STORE`; el resto puede usar `DEFLATE`.

## manifest.json

```json
{
  "format": "whisper-notebook-file",
  "mimeType": "application/vnd.whisper-notebook+zip",
  "version": 1,
  "id": "wn_0m123abcd_001122aabbcc",
  "createdAt": "2026-07-14T12:00:00.000Z",
  "entries": {
    "metadata": "metadata.json",
    "audio": "audio/original.webm",
    "transcript": "transcript/transcript.txt",
    "segments": "transcript/segments.json"
  }
}
```

El lector debe rechazar una versión mayor que no conozca. Campos adicionales de una versión conocida deben ignorarse.

## metadata.json

Campos principales:

| Campo | Tipo | Uso |
| --- | --- | --- |
| `schemaVersion` | entero | Versión del esquema de metadatos |
| `id` | texto | Debe coincidir con `manifest.id` |
| `title` | texto | Título visible, máximo 120 caracteres |
| `createdAt` | fecha ISO 8601 | Creación de la nota |
| `updatedAt` | fecha ISO 8601 | Última modificación |
| `durationMs` | entero | Duración del audio |
| `language` | texto | Código de idioma o `auto` |
| `tags` | lista | Etiquetas opcionales |
| `source` | objeto | Tipo `recorded`/`imported` y nombre original |
| `audio` | objeto | Ruta, MIME, extensión y bytes originales |
| `transcription` | objeto | Proveedor, modelo, estado y número de palabras |

## Transcripción

`transcript/transcript.txt` contiene el texto plano editable. `transcript/segments.json` contiene una lista; puede estar vacía cuando el proveedor no entrega tiempos.

Un segmento puede incluir:

```json
{
  "start": 0.0,
  "end": 2.4,
  "text": "Texto del segmento.",
  "speaker": "A"
}
```

## Lectura y caché

La biblioteca puede leer `manifest.json`, `metadata.json` y la transcripción sin extraer el contenedor completo. El audio se extrae bajo demanda a una caché regenerable para permitir reproducción con solicitudes HTTP Range.

El host crea y actualiza paquetes mediante streaming con soporte ZIP64. No carga el audio completo en memoria y conserva su entrada con método `STORE`. El modo de respaldo puramente web mantiene límites menores porque depende de las capacidades del navegador.

`data/library/index.json` no forma parte del formato. Es un índice local regenerable y nunca sustituye al `.wnf` como fuente de verdad.

## Seguridad

El lector de referencia aplica estas reglas:

- máximo 16 GiB por paquete en el host nativo;
- máximo 64 entradas;
- máximo 18 GiB descomprimidos en el host nativo;
- sin entradas cifradas;
- sin rutas absolutas, `..` ni separadores inversos;
- máximo 1 MiB para cada manifiesto o archivo principal de metadatos;
- máximo 20 MiB para la transcripción y 30 MiB para los segmentos;
- validación cruzada del ID y de todas las rutas declaradas.

Estos topes son defensivos, no una recomendación de tamaño. El espacio disponible en disco puede imponer un límite menor. El respaldo IndexedDB conserva un máximo de 1 GiB por paquete para evitar bloquear o agotar la memoria del navegador.
