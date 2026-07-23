# Distribución de escritorio para Windows

## Objetivo

La distribución usa un enfoque híbrido:

- El usuario descarga un único `WhisperNotebook-Setup-<version>-win-x64.exe`.
- Después de instalar, abre un único `WhisperNotebook.exe` o su acceso directo.
- La interfaz continúa empaquetada como `WhisperNotebook.tapp`, por lo que puede
  actualizarse como una unidad.
- El launcher dedicado controla WebView2, extrae el TAPP en una caché por hash,
  inicia el backend Python en un puerto local efímero y lo cierra con la ventana.
- Python, FFmpeg y whisper.cpp viven como recursos internos; el usuario no
  necesita instalarlos ni ejecutar PowerShell.

El TAPP no contiene el backend, los modelos ni los datos. Intentar concentrar
esas piezas en el ZIP de la interfaz haría más lentas las actualizaciones y
obligaría a reempaquetar archivos grandes que tienen ciclos de vida distintos.

## Estructura instalada

La ubicación predeterminada es:

```text
%LOCALAPPDATA%\Programs\Whisper Notebook\
  WhisperNotebook.exe
  THIRD-PARTY-NOTICES.txt
  resources\
    app\WhisperNotebook.tapp
    backend\runtime\...
    backend\tools\ffmpeg\bin\...
    backend\tools\whisper.cpp\...
    python\...
    advanced-python\...       # solo si se selecciona
    dependencies.json
    model-catalog.json
```

Los datos mutables se mantienen fuera de la instalación:

```text
%LOCALAPPDATA%\WhisperNotebook\
  data\
  models\
  cache\
  logs\
  webview2\
```

Una actualización puede reemplazar el programa sin tocar biblioteca,
configuración, credenciales ni modelos. El desinstalador tampoco borra esa
carpeta para evitar pérdida accidental de notas.

## Componentes del asistente

La instalación recomendada incluye:

- Launcher .NET 8 autocontenido.
- Python 3.12 embebido para el host local.
- FFmpeg y ffprobe.
- whisper.cpp para CPU x64.
- Descarga verificada del modelo Base cuantizado, salvo que se desmarque.
- Bootstrapper Evergreen de WebView2, ejecutado solo si falta el runtime.

La instalación completa agrega:

- Un segundo Python embebido con `whisper-ctranslate2`, faster-whisper,
  CTranslate2 y sus dependencias bloqueadas por versión y hash.
- Descarga verificada del modelo CTranslate2 Base.

Tiny y Small cuantizados están disponibles como selecciones manuales. Los
modelos se descargan desde revisiones fijas de Hugging Face y permanecen en la
carpeta de datos al desinstalar. CUDA no se instala automáticamente: sus
bibliotecas y controladores dependen de la GPU; el motor conserva el fallback
a CPU `int8`.

## Seguridad y reproducibilidad

`packaging/windows/dependencies.json` fija URL, tamaño y SHA-256 de Python,
FFmpeg, whisper.cpp y WebView2. `requirements-advanced.txt` bloquea cada wheel
del motor avanzado con su hash. `model-catalog.json` registra revisiones,
tamaños y hashes de los modelos.

FFmpeg Builds y el bootstrapper Evergreen usan URLs mutables. Si el proveedor
publica un archivo nuevo, el build falla por hash en vez de aceptar contenido
distinto silenciosamente. El manifiesto debe actualizarse de forma deliberada.

El backend escucha únicamente en `127.0.0.1`, el sistema operativo elige un
puerto libre y Python publica la dirección mediante un archivo atómico. El
launcher espera tanto esa señal como `/api/status`; no existe una carrera de
reserva de puerto. Si el launcher desaparece, el backend detecta el proceso
padre con APIs nativas de Windows y se cierra.

## Construir

Requisitos de la máquina de build:

- Windows x64.
- Node.js y npm.
- .NET SDK 8 o posterior.
- Python con pip.
- Inno Setup 7 para generar el instalador.

Desde la raíz:

```powershell
powershell.exe -ExecutionPolicy Bypass -File packaging\windows\build.ps1
```

Salidas:

```text
release\windows\WhisperNotebook-<version>-win-x64-portable.zip
release\windows\WhisperNotebook-Setup-<version>-win-x64.exe
```

Opciones útiles:

```powershell
# Solo stage y ZIP portable
packaging\windows\build.ps1 -SkipInstaller

# Solo instalador, sin ZIP portable
packaging\windows\build.ps1 -SkipPortable

# Build sin red usando la caché verificada
packaging\windows\build.ps1 -SkipDownloads

# Excluir el motor CTranslate2
packaging\windows\build.ps1 -WithoutAdvancedEngine
```

Los directorios `artifacts/` y `release/` son salidas de build y no se
versionan.

## Criterios antes de publicar

El instalador ya puede construirse y ejecutarse, pero una prerelease pública
debe completar:

1. Firmar `WhisperNotebook.exe` y el instalador con un certificado de firma de
   código para reducir advertencias de SmartScreen.
2. Incorporar el icono definitivo de la aplicación y del instalador.
3. Probar instalación recomendada, completa, actualización y desinstalación en
   máquinas limpias de Windows 10 y Windows 11.
4. Confirmar la licencia del proyecto y revisar los avisos de terceros.
5. Publicar hashes SHA-256 junto a cada artefacto de GitHub Releases.
