# Contribuir a Whisper Notebook

Gracias por ayudar a mejorar Whisper Notebook. El proyecto combina una interfaz web con un host local en Python.

## Preparar el proyecto

1. Instala Node.js 22 o posterior y Python 3.12 o posterior.
2. Ejecuta `npm ci`.
3. Inicia el host con `python runtime/server.py --no-open`.
4. Abre `http://127.0.0.1:8765/`.

Los motores locales, FFmpeg y las credenciales de proveedores son opcionales para trabajar en la interfaz y ejecutar las pruebas unitarias.

## Antes de proponer un cambio

Ejecuta:

```powershell
npm test
python -B -m unittest discover -s tests/python -p "test_*.py" -v
npm run build
```

Para `npm run test:e2e`, cierra primero cualquier instancia normal de la app:
el host aislado de Playwright necesita el puerto local `8765`.

No incluyas audios personales, notas `.wnf`, modelos, claves de API, archivos de `data/` ni resultados de compilacion. Para cambios de comportamiento, agrega una prueba de regresion cuando sea posible.

## Ramas y commits

- Parte de `main` y usa una rama corta por cambio.
- Mantén los commits enfocados y con mensajes descriptivos.
- Explica en el pull request qué cambia, por qué y cómo se verificó.
