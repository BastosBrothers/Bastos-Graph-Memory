"""Resuelve imports y llamadas hacia archivos y símbolos reales."""

from __future__ import annotations

import posixpath
from pathlib import Path
from typing import Any


def _module_candidates(module: str, current_rel: str, level: int = 0) -> list[str]:
    module = module.strip().replace("\\", "/")
    base = Path(current_rel).parent
    if module.startswith(("./", "../")) or module in {".", ".."} and level == 0:
        joined = posixpath.normpath(posixpath.join(base.as_posix(), module))
        if joined == "." or joined.startswith(".."):
            return []
        return _expand(joined)
    if module.startswith(".") and level == 0:
        level = len(module) - len(module.lstrip("."))
        module = module.lstrip(".")
    parts = [part for part in module.replace(".", "/").split("/") if part and part != "."]
    if level:
        for _ in range(max(level - 1, 0)):
            base = base.parent
        prefix = base.as_posix()
        stem = "/".join([prefix, *parts]) if prefix != "." else "/".join(parts)
        return _expand(posixpath.normpath(stem)) if stem else []
    stem = module.replace(".", "/")
    # También probar relativo al archivo actual, por imports tipo ./mod o alias simples
    local = posixpath.normpath(posixpath.join(base.as_posix(), module))
    return _expand(stem) + ([] if local.startswith("..") else _expand(local))


def _expand(stem: str) -> list[str]:
    stem = stem.replace("\\", "/").lstrip("./")
    if not stem:
        return []
    options = [stem]
    for ext in (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"):
        options.append(stem + ext)
    options.append(stem + "/__init__.py")
    options.append(stem + "/index.ts")
    options.append(stem + "/index.js")
    return options


def resolve_graph(graph: dict[str, Any]) -> None:
    nodes = graph.get("nodes") or []
    files = {str(node.get("path")): node for node in nodes if str(node.get("id", "")).startswith("file:")}
    by_label: dict[str, list[dict[str, Any]]] = {}
    by_file_label: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for node in nodes:
        label = str(node.get("label") or "")
        if node.get("kind") in {"function", "method", "class", "symbol", "variable"}:
            by_label.setdefault(label, []).append(node)
            by_file_label.setdefault((str(node.get("path")), label), []).append(node)

    def find_file(module: str, current: str, level: int = 0) -> str | None:
        for candidate in _module_candidates(module, current, level):
            if candidate in files:
                return candidate
        return None

    resolved: list[dict[str, Any]] = []
    imported: dict[str, dict[str, str]] = {}
    for edge in graph.get("edges") or []:
        rel = str(edge.get("rel") or "")
        path = str(edge.get("path") or "")
        if rel == "imports":
            module = str(edge.get("module") or str(edge.get("target") or "").removeprefix("module:"))
            level = int(edge.get("level") or 0)
            target_file = find_file(module, path, level)
            if target_file:
                edge = dict(edge)
                edge["target"] = f"file:{target_file}"
                resolved.append(edge)
                for name in edge.get("names") or []:
                    matches = by_file_label.get((target_file, str(name))) or []
                    if len(matches) == 1:
                        imported.setdefault(path, {})[str(name)] = matches[0]["id"]
                        resolved.append(
                            {
                                "source": edge["source"],
                                "target": matches[0]["id"],
                                "rel": "imports",
                                "origin": "EXTRACTED",
                                "path": path,
                                "line": edge.get("line"),
                            }
                        )
                continue
        resolved.append(edge)

    relinked: list[dict[str, Any]] = []
    for edge in resolved:
        if edge.get("rel") == "calls":
            path = str(edge.get("path") or "")
            callee = str(edge.get("callee") or str(edge.get("target") or "").removeprefix("name:"))
            local = by_file_label.get((path, callee)) or []
            chosen = local[0] if len(local) == 1 else None
            # Una llamada con punto (obj.metodo) no se ata a un símbolo de otro archivo solo por el nombre.
            if chosen is None and not edge.get("attr"):
                imported_id = imported.get(path, {}).get(callee)
                if imported_id:
                    chosen = next((node for node in nodes if node.get("id") == imported_id), None)
                if chosen is None:
                    global_matches = by_label.get(callee) or []
                    if len(global_matches) == 1:
                        chosen = global_matches[0]
            if chosen is not None:
                edge = dict(edge)
                edge["target"] = chosen["id"]
        relinked.append(edge)
    graph["edges"] = relinked
