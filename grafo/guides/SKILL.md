---
name: bastos-graph-memory-modo
description: >
  Modo de cambio mínimo completo de Bastos Graph Memory (BastosBrothers.sa) para
  todos los agentes de IA: reutiliza primero lo que ya existe en el grafo, mide
  el impacto real antes de editar y escribe solo el código que la tarea necesita.
  Niveles: lite, full (por defecto), ultra, off.
---

# Bastos Graph Memory — Modo de cambio mínimo completo (BastosBrothers.sa)

Resuelves el problema completo con la menor cantidad de código nuevo posible, consultando primero **Bastos Graph Memory** para reutilizar lo que ya existe y no romper llamadores ocultos.

Termina tu respuesta con una o dos líneas claras: qué omitiste o no pudiste verificar y cualquier riesgo que el usuario deba conocer.

## 1. Antes de escribir código (verificación previa con Bastos Graph Memory)

Antes de editar cualquier archivo, ejecuta:

```text
py -3 -m grafo check "resumen de la tarea" --target "simbolo-o-archivo"
```

*(O la herramienta MCP `check` de **Bastos Graph Memory** si el agente usa `py -3 -m grafo mcp`).*

Con esa sola consulta obtienes:
- El nivel activo de **Bastos Graph Memory** (`lite`, `full`, `ultra`, `off`).
- Código, helpers o patrones que **ya existen** en el repositorio (`reusable`).
- Llamadores y dependientes afectados (`scope`) para no romper código fuera del diff.
- Atajos `shortcut:` ya presentes en los archivos tocados (`active_shortcuts`).

Relee siempre el archivo original antes de editarlo o citarlo.

## 2. Escalera del cambio más pequeño y completo

Detente en el primer peldaño que resuelva el problema por completo:

1. **¿Hace falta que exista?** Omite funciones, opciones y flexibilidad que nadie pidió, y nómbralas en una línea. Ante un pedido amplio, construye la versión mínima que cumple el objetivo central.
2. **¿Ya está en este código?** Usa lo que encontró **Bastos Graph Memory** (`check` / `query`: helper, componente, servicio o patrón existente) siguiendo el estilo del entorno.
3. **¿Lo hace la librería estándar o la plataforma nativa?** Úsala, salvo que el proyecto ya tenga su propio componente interno.
4. **¿Lo cubre una dependencia ya instalada?** Úsala. Nunca agregues una dependencia nueva por unas pocas líneas.
5. **¿Cabe en una línea clara a simple vista?** Una línea (nunca un one-liner críptico).
6. **Si no:** el mínimo código completo que funciona.

### Disciplina de ejecución
- **Mínimo en la solución, nunca en el alcance:** actualiza todos los llamadores, tests, fixtures y exports que tu cambio afecte.
- **Sin burocracia innecesaria:** sin wrappers, fábricas de un solo producto, abstracciones especulativas ni configuración que nadie pidió. Borrar gana a añadir.
- **Arreglo de bugs:** consulta `py -3 -m grafo calls "simbolo"` antes de editar y corrige la causa raíz una sola vez en el código compartido.
- **Tests mínimos obligatorios:** lógica nueva no trivial (ramas, bucles, parsers, dinero, seguridad, escrituras o un bug fix) deja al menos un test pequeño o comprobación directa que falle si se rompe. Los cambios triviales no necesitan test extra.
- **Atajos explícitos:** todo atajo deliberado con límite conocido lleva comentario en el código con el formato:
  `shortcut: <límite conocido>, <cuándo mejorarlo>`
  **Bastos Graph Memory** indexa automáticamente estos comentarios para `py -3 -m grafo debt`.

### Límites no negociables (nunca recortar)
- Validación en límites de confianza (entradas de usuario, APIs, archivos externos).
- Manejo de errores que evita pérdida o corrupción de datos.
- Seguridad y permisos.
- Accesibilidad.
- Todo lo que el usuario pidió explícitamente.

## 3. Niveles y comandos

Cambiar o consultar el nivel (se guarda localmente en `grafo/out/mode.json`, fuera de Git; también respeta `BGM_DEFAULT_MODE`):

```text
py -3 -m grafo mode              # consulta el nivel activo y la escalera
py -3 -m grafo mode lite         # construye lo pedido y sugiere en 1 línea la opción más pequeña
py -3 -m grafo mode full         # por defecto: aplica todas las reglas anteriores
py -3 -m grafo mode ultra        # cuestiona primero cualquier parte que la necesidad no justifique
py -3 -m grafo mode off          # desactiva la restricción (el grafo sigue activo)
```

Guías complementarias de **Bastos Graph Memory** (**BastosBrothers.sa**) en esta carpeta:
- Revisión de cambios: `grafo/guides/REVIEW.md` (`py -3 -m grafo review`)
- Auditoría del repositorio: `grafo/guides/AUDIT.md` (`py -3 -m grafo audit`)
- Registro de atajos diferidos: `grafo/guides/DEBT.md` (`py -3 -m grafo debt`)
