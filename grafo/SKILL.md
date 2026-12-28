---
name: bastos-graph-memory
description: Bastos Graph Memory (BastosBrothers.sa) — consulta el grafo local del proyecto antes de releer el repositorio entero. Relee el archivo original cuando hay que editarlo, citarlo o ver un PDF, una imagen o un video.
---

# Bastos Graph Memory — BastosBrothers.sa

Usa **Bastos Graph Memory** para orientarte. No sustituye la lectura del archivo cuando vas a cambiarlo o citarlo.

Todo el código de **Bastos Graph Memory** vive en `grafo/`. El índice generado queda en `grafo/out/` y no se versiona.

## Cuándo consultar

Antes de explorar el proyecto, ejecuta desde la raíz:

```text
py -3 -m grafo status
py -3 -m grafo query "lo que buscas"
py -3 -m grafo path "origen" "destino"
py -3 -m grafo impact "simbolo-o-archivo"
py -3 -m grafo calls "simbolo"
py -3 -m grafo dead
py -3 -m grafo routes
py -3 -m grafo outline "archivo"
py -3 -m grafo snippet "simbolo"
py -3 -m grafo architecture
py -3 -m grafo schema
py -3 -m grafo changes
py -3 -m grafo mode [lite|full|ultra|off]
py -3 -m grafo check "tarea" --target "simbolo-o-archivo"
py -3 -m grafo remember "título" "decisión" [--kind decision] [--file ruta]
py -3 -m grafo recall "consulta" [--limit 6]
py -3 -m grafo forget "ID-o-título"
py -3 -m grafo flow status|start|freeze|complete|reset
py -3 -m grafo review [--file "archivo"]
py -3 -m grafo audit
py -3 -m grafo debt [--marker "palabra"]
py -3 -m grafo doctor
py -3 -m grafo restore-rules
py -3 -m grafo update [--check]
py -3 -m grafo read "ruta/documento-o-imagen" [--no-embed]
py -3 -m grafo desktop
```

En Windows también sirve `grafo/grafo.cmd` y en macOS/Linux `grafo/grafo.sh`.
El servidor MCP se abre con `py -3 -m grafo mcp` y expone todas las herramientas anteriores.

## Modo de cambio mínimo completo

Antes de escribir o modificar código, ejecuta `py -3 -m grafo check` (o la herramienta MCP `check` de **Bastos Graph Memory**) y sigue `grafo/guides/SKILL.md`:
- reutiliza primero lo que el grafo ya encuentra en el repositorio;
- mide impacto y llamadores externos antes de editar;
- escribe el mínimo código completo sin recortar seguridad, validación, manejo de errores ni accesibilidad;
- documenta atajos deliberados con `shortcut: <límite>, <cuándo mejorar>` para que `grafo debt` los rastree.

Guías dedicadas: `grafo/guides/WORKFLOW.md`, `grafo/guides/REVIEW.md`, `grafo/guides/AUDIT.md` y `grafo/guides/DEBT.md`.

## Lector local de documentos e imágenes (0 tokens)

Antes de abrir un PDF, DOCX, PPTX, ODT, RTF o imagen con herramientas que gastan tokens:

```text
py -3 -m grafo read "ruta/al/archivo.pdf" --text
```

- Si el archivo **ya tiene metadata embebida** (o caché local por SHA-256), la devuelve al instante sin releer ni reanalizar el documento.
- Si no tiene metadata, la extrae localmente en Python (0 tokens), la embebe en la metadata del archivo cuando es seguro (PNG, JPEG y PDF con `pypdf`) y la guarda en `grafo/out/docmeta/`.
- **Ignora archivos complejos** como hojas de cálculo de Excel (`.xlsx`, `.xls`, `.xlsm`, `.xlsb`, `.ods`, `.numbers`) y bases de datos/binarios complejos.
- Solo abre el PDF o imagen original si `needs_full_read: true` o detectas que falta contexto visual/escaneado.

## Cuándo releer el original

Abre el archivo, la página del PDF, la imagen o el tramo de video cuando:

- vas a editarlo;
- necesitas citar una línea, un literal, un error o una clave de configuración;
- el grafo y el disco no coinciden;
- la consulta falla o el archivo no está indexado;
- `semantic` está en `pending` o el resumen contradice el original;
- hace falta ver la imagen, la página o el video, no solo su texto extraído;
- el usuario pide inspeccionar un archivo;
- `snippet` ya relee el original, y esa lectura es la fuente para citar.

## Construcción

```text
py -3 -m grafo build
py -3 -m grafo build --semantic
```

`build` arma el índice estructural, incluidas funciones, clases, métodos, llamadas, imports, rutas y comentarios `shortcut:`. `--semantic` interpreta solo los PDF, imágenes, audio, video y documentos cuyo hash cambió.

---
**Bastos Graph Memory** — Propiedad de **BastosBrothers.sa**.
