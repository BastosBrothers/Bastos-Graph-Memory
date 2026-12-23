---
name: bastos-graph-memory-debt
description: >
  Lista todos los comentarios `shortcut:` del repositorio como registro de deuda
  técnica usando Bastos Graph Memory (BastosBrothers.sa). Solo lectura.
---

# Bastos Graph Memory — Registro de deuda de atajos (BastosBrothers.sa)

Cada atajo deliberado se marca en el código con:

```text
shortcut: <límite conocido>, <cuándo mejorarlo>
```

**Bastos Graph Memory** indexa automáticamente estos comentarios al construir o refrescarse.

## Consulta

Ejecuta desde la raíz (o usa la herramienta MCP `debt`):

```text
py -3 -m grafo debt
py -3 -m grafo debt --text
py -3 -m grafo debt --marker TODO
```

## Salida esperada

Una fila por marcador, agrupada por archivo:

`<archivo>:<línea>, ceiling: <límite>. upgrade: <disparador>.`

Marca con `no-trigger` todo comentario sin disparador de mejora (son los atajos que se pudren en silencio).

Termina siempre con `<N> marcadores, <M> sin disparador.` o `Sin deuda de atajos.`

Solo lectura: no modifica código salvo que el usuario pida guardar el reporte.
