---
name: bastos-graph-memory-workflow
description: >
  Guía de flujo económico en tokens de Bastos Graph Memory (BastosBrothers.sa):
  memoria entre sesiones, delegación proporcional sin subagentes innecesarios,
  TDD mínimo, estados deterministas en disco y revisión congelada por riesgo.
---

# Bastos Graph Memory — Flujo económico en tokens (BastosBrothers.sa)

Cada regla de este flujo existe para evitar desperdicio de tokens y retrabajo:

## 1. Memoria persistente entre sesiones (no re-explicar)
- Antes de pedir aclaraciones ya respondidas en el pasado, `py -3 -m grafo check` trae hasta 3 decisiones relevantes automáticamente.
- Para consultas específicas: `py -3 -m grafo recall "tema"` (máx. 6 resultados compactos).
- Cuando el usuario confirma una decisión de arquitectura, convención o restricción duradera, guárdala en una línea (<= 280 chars):
  `py -3 -m grafo remember "título" "decisión concreta" --kind decision --file ruta.py`

## 2. Delegación proporcional (inline por defecto)
Lanzar un subagente cuesta una sesión nueva y lecturas sin caché. **Trabaja inline por defecto.** Delega únicamente si se cumple una de estas 4 razones reales:
1. **Exploración grande:** necesita más de 3 lotes inline o >10k tokens de búsqueda; un explorador de solo lectura devuelve solo `ruta:línea`.
2. **Escritores paralelos independientes:** >=2 unidades de trabajo sin archivos compartidos y con cambios sustanciales (~100+ líneas cada una).
3. **Relevo de contexto:** sesión muy larga que entrega la siguiente unidad acotada a un trabajador fresco.
4. **Verificador independiente:** solo para cambios de **alto riesgo** (`risk=high`: datos, seguridad, contratos compartidos o concurrencia).

## 3. Tamaño de tarea y Test-First (TDD mínimo)
- **Tareas pequeñas (`scope=inline`):** comprendidas, riesgo acotado y reanudables desde el diff -> sin documento de plan ni subagentes.
- **Tareas grandes (`scope=large`):** solo si cruzan sesiones o tienen una especificación extensa; apunta al archivo de especificación (`--spec ruta.md`) en vez de parafrasearlo en cada turno.
- **TDD cuando existe test ejecutable:** escribe primero un test pequeño que falle por la regla solicitada (RED), implementa el cambio mínimo (GREEN) y conserva las pruebas de regresión de lo tocado.

## 4. Estados deterministas y revisión congelada (`flow`)
```text
py -3 -m grafo flow start "descripción" --risk low|medium|high --scope inline|large
py -3 -m grafo flow freeze archivo1.py archivo2.py
py -3 -m grafo flow complete --outcome ready --note "tests OK"
py -3 -m grafo flow status
```
- `low`: verificación estructural ligera (0 lentes extra).
- `medium`: 1 lente enfocado (`Risk`).
- `high`: 4 lentes (`Risk`, `Resilience`, `Readability`, `Reliability`) + verificador independiente.
- Si algún archivo congelado cambia en disco tras `freeze`, `flow` detecta el *drift* y exige recongelar antes de marcar `Ready`.

## 5. Seguridad y salud
- **Nunca** leas ni indexes `.env`, `~/.ssh`, `~/.aws`, `*.pem`, `*.key` ni `credentials.json` (bloqueados en `grafo/security.py`, `grafo/scan.py`, `grafo/documents.py` y `.claude/settings.json`).
- Ejecuta `py -3 -m grafo doctor --text` para validar en solo lectura Python, reglas, respaldo, MCP y seguridad.
