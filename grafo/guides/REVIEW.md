---
name: bastos-graph-memory-review
description: >
  Revisión de calidad de cambios de Bastos Graph Memory (BastosBrothers.sa):
  detecta bugs, riesgos de seguridad, problemas de carga, tests faltantes, lentitud
  y código sobrante, leyendo los llamadores externos fuera del diff.
---

# Bastos Graph Memory — Revisión de cambios (BastosBrothers.sa)

Revisa el cambio como el desarrollador senior al que llaman si falla en producción.
Orden de prioridad: **correcto, seguro, aguanta carga real, probado, rápido, mínimo**.
Solo informa hallazgos; no modifica código.

## 1. Entender primero con el grafo

Ejecuta desde la raíz (o llama a la herramienta MCP `review`):

```text
py -3 -m grafo review
py -3 -m grafo review --file ruta/a.py --file ruta/b.py
```

Luego:
- Relee el diff y los archivos originales modificados.
- Inspecciona **todos los `external_callers`** que devolvió el grafo (archivos que el diff no tocó pero llaman a símbolos cambiados).
- Identifica la carga esperada del proyecto (script individual vs. múltiples usuarios/procesos) y declara explícitamente qué carga asumiste.

## 2. Qué buscar (en orden)

1. **Bug:** resultado incorrecto, crash, casos borde (vacío, cero, último elemento, redondeo, zonas horarias), llamadores rotos fuera del diff, o corrección aplicada en un solo llamador mientras la función compartida sigue rota.
2. **Risk:** vulnerabilidades (inyección, secretos, validación faltante) o pérdida de datos (errores silenciados, escrituras sin orden/transacción).
3. **Scale:** condiciones de carrera check-then-write, N+1, memoria/listas que solo crecen, O(n^2), estado por proceso que debería compartirse.
4. **Missing test:** lógica arriesgada nueva sin un test concreto que falle al romperse.
5. **Speed:** cuellos de botella reales o trabajo repetido en bucles calientes.
6. **Lean:** código que no debería existir o debería ser más pequeño (`delete`, `reuse`, `stdlib/native`, `yagni`, `merge`, `split` por responsabilidad).

## 3. Verificar antes de reportar

- Cada hallazgo exige un caso concreto ("con esta entrada o situación ocurre este fallo"). Sin caso, no es hallazgo.
- Relee las líneas originales para confirmar que el llamador existe o el código realmente está sin uso.
- Un comentario `shortcut:` en `shortcuts_in_scope` que nombra su límite es una decisión consciente, no un hallazgo, salvo que la carga esperada ya cruce ese límite.
- Propón siempre la corrección más pequeña posible (preferiblemente borrando código).

## 4. Formato de salida

Empieza con **`Qué hace este cambio:`** en dos o tres frases (y la carga asumida).

Agrupa los hallazgos numerados en tres bloques (omite bloques vacíos):
- **Must fix:** bug, seguridad, pérdida de datos, falla bajo la carga esperada.
- **Should fix:** código arriesgado sin test, lentitud real, duplicación, función que mezcla tareas, código que sobra.
- **Nice to have:** pequeñas mejoras de velocidad o simplificaciones.

Cada hallazgo incluye las cuatro partes: **Qué es**, **Problema**, **Arreglo**, **Si se omite**.

Cierra siempre con `Verdict:`, `Lean:` (si aplica) y `Not checked:`.
