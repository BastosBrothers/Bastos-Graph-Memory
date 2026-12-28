# Bastos Graph Memory — BastosBrothers.sa

CLI y servidor MCP de **Bastos Graph Memory** (desarrollado por **BastosBrothers.sa**) que indexan el proyecto por hash SHA-256 para que cualquier agente de IA consulte un grafo fresco, reduzca tokens y escriba únicamente el código mínimo completo que requiere cada tarea.

Todo el código, las guías, los lanzadores y el índice generado viven en `grafo/`.

## Requisitos

- Python 3.12 o superior (cero dependencias externas para el núcleo de **Bastos Graph Memory**; si el equipo no tiene Python 3.12+, el agente debe descargarlo e instalarlo automáticamente)
- Opcional multimedia: `py -3 -m pip install -r grafo/requirements.txt`
- Opcional semántico: `GRAFO_BACKEND` (`gemini`, `claude`, `openai`, `ollama`) o `GEMINI_API_KEY`, `ANTHROPIC_API_KEY` u `OPENAI_API_KEY`

## Comandos

```text
py -3 -m grafo build
py -3 -m grafo build --semantic
py -3 -m grafo status
py -3 -m grafo query "texto"
py -3 -m grafo path A B
py -3 -m grafo impact simbolo
py -3 -m grafo calls simbolo
py -3 -m grafo dead
py -3 -m grafo routes
py -3 -m grafo outline archivo
py -3 -m grafo snippet simbolo
py -3 -m grafo architecture
py -3 -m grafo schema
py -3 -m grafo changes
py -3 -m grafo mode [lite|full|ultra|off]
py -3 -m grafo check "tarea" [--target simbolo]
py -3 -m grafo remember "título" "decisión" [--kind decision]
py -3 -m grafo recall ["consulta"] [--limit 6]
py -3 -m grafo forget "ID-o-título"
py -3 -m grafo flow status|start|freeze|complete|reset
py -3 -m grafo review [--file ruta]
py -3 -m grafo audit
py -3 -m grafo debt [--marker palabra]
py -3 -m grafo doctor
py -3 -m grafo restore-rules
py -3 -m grafo update [--check]
py -3 -m grafo read "archivo" [--no-embed] [--force]
py -3 -m grafo install /ruta/al/proyecto
py -3 -m grafo desktop [--port 8765]
py -3 -m grafo mcp
```

En Windows también sirve `grafo/grafo.cmd` (prueba `py -3`, `python`, `python3`) y en macOS/Linux `grafo/grafo.sh` (`python3`, `python`). La salida por defecto es JSON; `--text` la vuelve legible.

Antes de cada consulta, **Bastos Graph Memory** compara hashes SHA-256 y reindexa solo lo que cambió. `grafo/out/` se regenera automáticamente con su propio `.gitignore` (`*`).

## Guías integradas para todos los agentes de IA

- `grafo/guides/SKILL.md`: modo de cambio mínimo completo (`lite`, `full`, `ultra`, `off`) con escalera de 6 peldaños conectada a **Bastos Graph Memory** (`check`).
- `grafo/guides/WORKFLOW.md`: memoria entre sesiones (`remember`/`recall`), delegación proporcional (inline por defecto), TDD mínimo, máquina de estados en disco (`flow`) y bloqueo de secretos (`deny-list`).
- `grafo/guides/REVIEW.md`: revisión de cambios con detección de llamadores externos fuera del diff (`review`).
- `grafo/guides/AUDIT.md`: auditoría priorizada del repositorio completo (`audit`).
- `grafo/guides/DEBT.md`: registro automático de comentarios `shortcut: <límite>, <cuándo mejorar>` (`debt`).

El nivel activo se guarda en `grafo/out/mode.json` (fuera de Git) y admite la variable de entorno `BGM_DEFAULT_MODE`.

## Lector local de documentos e imágenes (0 tokens)

`py -3 -m grafo read <archivo>` (y herramienta MCP `read_doc`) analiza PDF, DOCX, PPTX, ODT, ODP, RTF e imágenes localmente en Python sin gastar tokens:

- **Ignora archivos complejos** como Excel (`.xlsx`, `.xls`, `.xlsm`, `.xlsb`, `.ods`, `.numbers`), bases de datos y binarios complejos.
- **No relee si ya tiene metadata:** lee primero metadata embebida (`BGM_Metadata` en PNG/JPEG/PDF) y caché por SHA-256 (`grafo/out/docmeta/`).
- **Embebe metadata sin pérdida** en PNG (chunk `tEXt`), JPEG (segmento `COM`) y PDF (`/BGM_Metadata` si `pypdf` está instalado).
- Devuelve `needs_full_read` para que la IA solo abra el documento original si falta contexto (por ejemplo páginas escaneadas o imágenes sin OCR).

## App de escritorio (`desktop`)

Abre la interfaz visual local de **Bastos Graph Memory** (**BastosBrothers.sa**) con `py -3 -m grafo desktop` (o doble clic en `grafo/desktop.cmd` en Windows / `grafo/desktop.sh` en macOS y Linux):

- Permite seleccionar carpetas del equipo con el explorador nativo y ver qué proyectos tienen **Bastos Graph Memory** instalado.
- Instala, repone reglas, reindexa o actualiza cualquier proyecto en 1 clic sin modificar archivos antes de que lo pidas.
- Muestra el grafo interactivo de memoria (zoom, arrastre, filtros por tipo, búsqueda e inspector de llamadores/dependencias).
- Opera solo en `127.0.0.1` con token CSRF de sesión y cero dependencias externas.

## Instalar en otros proyectos

```text
py -3 -m grafo install C:\ruta\a\tu-proyecto
```

Copia `grafo/`, guarda un snapshot automático en `grafo/out/backups/` antes de tocar archivos existentes, instala las reglas de **Bastos Graph Memory** (**BastosBrothers.sa**) para 15+ agentes (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.windsurfrules`, Copilot, Cursor, `.clinerules/`, `.kiro/steering/`, `.trae/rules/`), configura el `deny-list` de seguridad en `.claude/settings.json`, crea el archivo de respaldo en solo lectura `reglas-respaldo.lock.md`, fusiona los archivos MCP, instala el workflow de actualización automática, actualiza `.gitignore` y construye el índice inicial.

## Actualización automática en proyectos externos

Cada proyecto con **Bastos Graph Memory** incluye un workflow semanal (`.github/workflows/bastos-graph-memory-update.yml`) que revisa si hay una versión más nueva en `BastosBrothers/Bastos-Graph-Memory` y abre un Pull Request automático con la actualización (sin tocar nunca código propio del proyecto ni sobrescribir otras configuraciones). También puede ejecutarse manualmente con `py -3 -m grafo update --check` o `py -3 -m grafo update`.

## Gobernanza y respaldo de reglas

- Todo el proyecto se llama exclusivamente **Bastos Graph Memory** (**BastosBrothers.sa**).
- El respaldo oficial no editable de reglas vive en `reglas-respaldo.lock.md` (solo lectura). Si alguna regla se borra, se repone de inmediato con `py -3 -m grafo restore-rules` (o herramienta MCP `restore_rules`).
- Si el equipo no tiene Python 3.12+, las reglas obligan a descargarlo e instalarlo automáticamente antes de operar.

## Pruebas

```text
py -3 -m unittest discover -s grafo/tests -v
```

---
© **BastosBrothers.sa** — **Bastos Graph Memory**
