# Contribuir a Bastos Graph Memory (BastosBrothers.sa)

Gracias por contribuir a **Bastos Graph Memory**, un proyecto Open Source mantenido por **BastosBrothers.sa**.

## Reglas obligatorias antes de enviar un Pull Request

1. **Nombre único:** todo el proyecto se llama exclusivamente **Bastos Graph Memory** (**BastosBrothers.sa**). No uses ni menciones otro nombre de proyecto.
2. **Cero dependencias externas en el núcleo:** todo módulo core de `grafo/` debe funcionar con la biblioteca estándar de Python 3.12+.
3. **Orientado al ahorro de tokens:** toda función nueva debe acotar sus salidas JSON/texto y evitar hinchar las reglas base cargadas en cada turno.
4. **No eliminar reglas ni el respaldo:** respeta `reglas-respaldo.lock.md` y usa `py -3 -m grafo restore-rules` si falta alguna regla.
5. **Pruebas en verde:** ejecuta antes de abrir PR:

```bash
python3 -m unittest discover -s grafo/tests -v
python3 -m grafo doctor --text
```

---
**Bastos Graph Memory** — **BastosBrothers.sa** (Licencia MIT).
