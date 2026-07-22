# Arquitectura de Whisper Notebook

Estado: corresponde a Whisper Notebook `0.3.0-beta.3`.

Esta guía explica cómo se reparte la responsabilidad entre la interfaz web, el
host local y los formatos persistentes. Para el contrato exacto de archivos y
proveedores, consulta también [`WNF-v1.md`](WNF-v1.md) y
[`PROVIDERS.md`](PROVIDERS.md).

## Vista general

```mermaid
flowchart LR
    UI["index.html + src/main.js"] --> Storage["src/core/storage.js"]
    Storage -->|"host disponible"| API["runtime/server.py"]
    Storage -->|"sin host"| Browser["IndexedDB + localStorage"]
    API --> Library["runtime/wnf_library.py"]
    API --> Jobs["Colas de trabajos"]
    Jobs --> Providers["ProviderRegistry"]
    Providers --> Local["faster-whisper / whisper.cpp"]
    Providers --> Remote["OpenAI"]
    Library --> WNF["Paquetes .wnf"]
```

La interfaz consume un único contrato de biblioteca. `createLibrary()` intenta
conectarse al host durante un intervalo corto; si lo consigue devuelve
`HostLibrary`, y si no, devuelve `BrowserLibrary`. Gracias a esa frontera, la
mayor parte de `src/main.js` no necesita saber dónde se guardan las notas.

El modo host es el modo completo. Permite paquetes grandes, streaming, motores
de transcripción, FFmpeg, credenciales seguras, selector nativo de carpetas y
recepción LAN. El modo navegador conserva captura, edición, importación,
exportación y biblioteca local, pero no ejecuta procesos ni servicios remotos.

## Puntos de entrada

| Archivo | Responsabilidad |
| --- | --- |
| `run.ps1` | Compila cuando hace falta e inicia el host local. |
| `runtime/server.py` | Sirve `dist`, crea los servicios y expone `/api`. |
| `index.html` | Declara la estructura accesible de las cuatro pantallas. |
| `src/main.js` | Mantiene el estado de la SPA y coordina todos los flujos. |
| `src/styles.css` | Define tokens, layout, componentes y adaptación responsive. |
| `build.ps1` | Compila, prueba y crea el paquete TAPP. |

Vite usa `index.html` como entrada durante desarrollo y produce
`dist/index.html`. El manifiesto `tapp.json` apunta a esa salida compilada.

## Frontend

### Estado y DOM

`src/main.js` concentra dos mapas deliberadamente explícitos:

- `ui` contiene referencias a elementos de `index.html`. Un ID cambiado en el
  HTML debe actualizarse ahí.
- `state` contiene biblioteca, configuración, selección, borrador, recursos
  temporales y controladores de cancelación. No es persistencia permanente.

`bindEvents()` es el índice de interacciones. `initialize()` crea iconos,
conecta eventos, detecta el modo de almacenamiento, carga configuración y hace
el primer render. La clase `inert` del shell evita interacción antes de que esa
secuencia termine.

### Módulos de `src/core`

| Módulo | Contrato principal |
| --- | --- |
| `audio-recorder.js` | Encapsula `MediaRecorder`, pausas, duración y niveles Web Audio. |
| `sound-feedback.js` | Sintetiza señales breves respetando preferencia y volumen. |
| `storage.js` | Implementa el cliente HTTP y selecciona host o modo navegador. |
| `browser-library.js` | Guarda WNF en IndexedDB y organización en almacenamiento local. |
| `wnf.js` | Crea y valida WNF con JSZip cuando no existe host. |
| `utils.js` | IDs, nombres seguros, formatos, descargas y metadatos de audio. |

Los `Object URL` pertenecen a quien los crea. `main.js` los revoca al cambiar
de audio, cerrar un detalle o abandonar la página. Las URLs servidas por el host
no se revocan porque no reservan memoria de Blob en el navegador.

## Host local

`AppContext` en `runtime/server.py` es el contenedor de servicios de la
aplicación. Un único contexto vive durante todo el proceso y contiene:

| Servicio | Archivo | Responsabilidad |
| --- | --- | --- |
| Configuración | `config_store.py` | Validación y escritura atómica de `settings.json`. |
| Secretos | `secret_store.py` | Variables de entorno o Windows Credential Manager. |
| Biblioteca | `wnf_library.py` | WNF, índice, carpetas, papelera y caché de audio. |
| Proveedores | `provider_registry.py` | Catálogo, capacidades y enrutamiento de motores. |
| Adaptadores | `transcribers_v2.py` | CLI local, OpenAI, partes, reintentos y normalización. |
| Transcripción | `transcription_jobs.py` | Cola, progreso, cancelación y limpieza de entradas. |
| Conversión | `audio_utilities.py` | Trabajos FFmpeg y resultados descargables. |
| Paquetes | `package_sessions.py` | Subida por streaming y creación WNF en dos pasos. |
| Transferencia LAN | `lan_transfer.py` | Receptor temporal y bandeja `data/inbox`. |
| Medios | `media_tools.py` | Descubrimiento de FFmpeg/ffprobe y MIME. |

`make_handler()` crea una clase HTTP cerrada sobre `AppContext`. Las rutas de
lectura exigen loopback; todas las mutaciones también exigen el token efímero
`X-WN-Session`. La API key nunca se devuelve: la interfaz solo recibe si existe,
su origen y el tipo de almacenamiento.

## Flujos principales

### Guardar una nota

1. La grabadora o el selector produce un `Blob` y metadatos del borrador.
2. `buildDraftDescriptor()` separa el descriptor JSON del contenido binario.
3. En modo host se crea una sesión de paquete y el audio se sube por bloques.
4. `WnfLibrary` escribe un temporal ZIP64, usa `STORE` para audio y lo reemplaza
   atómicamente en la biblioteca.
5. El índice regenerable se actualiza; carpetas y papelera permanecen fuera del
   WNF para que organizar una nota no obligue a reempaquetarla.

En modo navegador, `createWnfPackage()` construye el Blob completo en memoria y
`BrowserLibrary` lo guarda en IndexedDB. Por esa diferencia existen límites más
conservadores en el navegador.

### Transcribir

1. `HostLibrary.transcribe()` sube el audio y crea un trabajo.
2. La UI sondea el estado aproximadamente cada 450 ms y puede abortarlo.
3. `TranscriptionJobManager` entrega el archivo a `ProviderRegistry` en un hilo.
4. El adaptador reporta etapas y revisa periódicamente el evento de cancelación.
5. El resultado normalizado vuelve como texto, segmentos, idioma, proveedor,
   modelo, número de partes y advertencias opcionales.

OpenAI recibe una copia temporal. Cuando el archivo o su duración lo requiere,
FFmpeg genera WebM/Opus mono y partes solapadas. Los bordes se deduplican al
unir texto. Una repetición patológica se reintenta una vez sin `prompt`; una
segunda respuesta anómala se rechaza.

### Papelera y carpetas

Las carpetas son asignaciones lógicas guardadas en `library-state.json`. La
papelera mueve físicamente el WNF a `.trash`, pero conserva su identidad. Borrar
una carpeta devuelve sus notas a "Sin carpeta". El borrado permanente elimina
paquete, índice, asignación y caché derivada.

### Conversión y recepción LAN

Los trabajos de conversión poseen su archivo de entrada y lo eliminan al
terminar, incluso si fallan o se cancelan. Sus salidas se conservan durante la
vida reciente del trabajo para permitir la descarga.

El receptor LAN es un servidor separado que solo se abre por acción explícita.
Cada inicio genera token y código nuevos, busca un puerto libre y acepta
extensiones de audio permitidas. Las cargas se escriben con sufijo temporal y
se publican mediante reemplazo atómico.

## Persistencia y temporales

| Ubicación | Contenido | Fuente de verdad |
| --- | --- | --- |
| `data/library/*.wnf` | Notas portátiles | Sí |
| `data/library/index.json` | Resúmenes para listado | No, se regenera |
| `data/library/library-state.json` | Carpetas y papelera | Sí para organización |
| `data/cache` | Extracciones, trabajos y exportaciones | No |
| `data/config/settings.json` | Preferencias saneadas | Sí |
| `data/inbox` | Audios recibidos por LAN | Sí hasta que se eliminan |
| IndexedDB | Paquetes del modo navegador | Sí en ese modo |

Las escrituras críticas usan un temporal, `flush`, `fsync` y `os.replace` cuando
la plataforma lo permite. Los gestores de trabajos eliminan siempre sus
entradas temporales en `finally` y limitan la cantidad de estados terminales.

## Añadir funcionalidad

### Nuevo proveedor

Implementa el resultado normalizado en el núcleo o en un adaptador nuevo,
regístralo en `ProviderRegistry.engines()`, enruta su ID en `transcribe()` y
añade pruebas de disponibilidad, progreso, cancelación y errores. Los secretos
deben pasar por `SecretStore`; no se agregan a configuración, trabajos o WNF.

### Nueva pantalla

Añade la sección con `data-screen` en `index.html`, su acceso con
`data-screen-target`, referencias en `ui`, estado mínimo en `state`, render y
eventos. Conserva `showScreen()` como único cambio de navegación y añade estilos
en una sección identificada de `styles.css`.

### Nuevo ajuste

Añade un valor predeterminado y saneamiento tanto en `ConfigStore` como en
`BrowserLibrary`, enlázalo en `applySettingsToUi()` y `saveSettings()`, y prueba
valores inválidos. Una preferencia no debe convertirse en una ruta o comando
ejecutable sin validación adicional en el host.

## Pruebas y validación

- `npm.cmd test` valida creación y lectura WNF en JavaScript.
- `python -B -m unittest discover -s tests/python -p "test_*.py" -v` cubre
  biblioteca, secretos, proveedores, partes remotas y regresiones de Beta 2/3.
- `npm.cmd run test:e2e` inicia un host aislado y recorre escritorio y móvil.
- `npm.cmd run build` verifica que Vite pueda resolver y compilar todo el frontend.

Las pruebas no deben usar la biblioteca personal. `global-setup.js` crea un
directorio de datos aislado, verifica que el host responda desde esa ubicación
y termina el árbol de procesos al finalizar. El puerto `8765` debe estar libre;
cierra una instancia normal de `run.ps1` antes de ejecutar E2E.

## Código heredado y generado

`Propose.html`, `Carroña/index3.html`, el proyecto WinForms bajo `Carroña/` y
`runtime/transcribers.py` son referencias históricas. No participan en
`run.ps1`, la compilación Vite ni el host vigente. `transcribers_v2.py` es la
implementación activa.

Los archivos `*.Designer.cs` y `*.resx` son generados por WinForms y no deben
documentarse manualmente porque el diseñador puede sobrescribirlos. `dist/`,
`release/`, cachés, modelos y resultados de pruebas también son artefactos
generados y están fuera de la documentación fuente.
