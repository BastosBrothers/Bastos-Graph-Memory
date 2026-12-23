---
name: bastos-graph-memory-audit
description: >
  Auditoría completa de un repositorio con Bastos Graph Memory (BastosBrothers.sa):
  mapa arquitectónico, rutas, código muerto, deuda de atajos, símbolos duplicados y
  funciones extensas, ordenado por prioridad. Solo informa; no cambia código.
---

# Bastos Graph Memory — Auditoría del repositorio (BastosBrothers.sa)

Audita el repositorio completo como el senior que acaba de heredarlo.
Orden de prioridad: **correcto, seguro, aguanta carga real, probado, rápido, mínimo**.
Informe de una sola pasada; no modifica archivos.

## 1. Mapa inicial con el grafo

Ejecuta desde la raíz (o llama a la herramienta MCP `audit`):

```text
py -3 -m grafo audit
```

En una sola llamada obtienes:
- `architecture`: archivos, lenguajes, rutas y puntos calientes (`hotspots`).
- `routes`: puntos de entrada HTTP indexados.
- `dead_code`: candidatos a código muerto.
- `debt`: atajos `shortcut:` acumulados y cuántos carecen de disparador (`no-trigger`).
- `duplicate_symbols`: funciones/clases repetidas en múltiples archivos (`reuse` / `merge`).
- `oversized_symbols`: funciones/métodos largos para revisar si mezclan trabajos (`split`).

Después relee los archivos clave (README, configuración de build/deploy, dependencias, entradas principales y flujos críticos). Declara qué carga esperada asumiste y qué áreas no leíste.

## 2. Qué buscar

Aplica las 6 categorías en orden estricto: **Bug**, **Risk**, **Scale**, **Missing test**, **Speed**, **Lean**.

## 3. Reglas de verificación

- Sin caso concreto no hay hallazgo.
- Antes de marcar código como muerto o duplicado, confirma con `py -3 -m grafo calls "simbolo"` y relee el original.
- Los `shortcut:` con límite vigente no son hallazgos, pero sí se reportan si su límite ya fue superado o si carecen de trigger (`no-trigger`).
- Máximo 20 hallazgos priorizados; si omitiste hallazgos menores, indica cuántos quedaron fuera.

## 4. Formato de salida

Empieza con **`Qué hace este repositorio:`** (2-3 frases y carga asumida). Agrupa en **Must fix**, **Should fix** y **Nice to have** con las 4 partes por hallazgo (**Qué es**, **Problema**, **Arreglo**, **Si se omite**). Cierra con `Verdict:`, `Lean:` y `Not checked:`.
