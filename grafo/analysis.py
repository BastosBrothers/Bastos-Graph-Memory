"""Consultas de código: llamadas, rutas, muertos, esquema, impacto y fragmento."""

from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from grafo.query import _index, resolve_nodes

ENTRY_NAMES = {
    "main",
    "cli",
    "handler",
    "app",
    "run",
    "setup",
    "migrate",
}
SYMBOL_KINDS = {"function", "method", "class", "symbol"}


def calls(graph: dict[str, Any], symbol: str) -> dict[str, Any]:
    nodes, outgoing, incoming = _index(graph)
    matches = resolve_nodes(graph, symbol)
    results = []
    for node in matches[:8]:
        callers = []
        callees = []
        for edge in incoming.get(node["id"], []):
            if edge.get("rel") != "calls":
                continue
            source = nodes.get(edge["source"])
            callers.append(_brief(source, edge))
        for edge in outgoing.get(node["id"], []):
            if edge.get("rel") != "calls":
                continue
            target = nodes.get(edge["target"])
            callees.append(_brief(target, edge, fallback=str(edge.get("callee") or edge.get("target"))))
        results.append(
            {
                "id": node.get("id"),
                "label": node.get("label"),
                "path": node.get("path"),
                "line": node.get("line"),
                "callers": callers,
                "callees": callees,
            }
        )
    return {"symbol": symbol, "matches": results}


def routes(graph: dict[str, Any]) -> dict[str, Any]:
    items = [
        {
            "label": node.get("label"),
            "path": node.get("path"),
            "line": node.get("line"),
        }
        for node in graph.get("nodes") or []
        if node.get("kind") == "route"
    ]
    items.sort(key=lambda item: (str(item.get("path")), int(item.get("line") or 0)))
    return {"routes": items, "count": len(items)}


def dead_code(graph: dict[str, Any]) -> dict[str, Any]:
    _nodes, outgoing, incoming = _index(graph)
    handled = {
        edge.get("target")
        for edge in graph.get("edges") or []
        if edge.get("rel") == "handles"
    }
    candidates = []
    for node in graph.get("nodes") or []:
        if node.get("kind") not in {"function", "method"}:
            continue
        name = str(node.get("label") or "")
        path = str(node.get("path") or "").replace("\\", "/")
        if path.startswith("Skills/"):
            continue
        if name in ENTRY_NAMES or name.startswith("test_") or name.startswith("__") or node.get("id") in handled:
            continue
        callers = [edge for edge in incoming.get(node["id"], []) if edge.get("rel") == "calls"]
        if callers:
            continue
        candidates.append(
            {
                "label": name,
                "kind": node.get("kind"),
                "path": node.get("path"),
                "line": node.get("line"),
                "calls_out": sum(1 for edge in outgoing.get(node["id"], []) if edge.get("rel") == "calls"),
            }
        )
    candidates.sort(key=lambda item: (str(item.get("path")), int(item.get("line") or 0)))
    return {
        "dead": candidates,
        "count": len(candidates),
        "note": "Candidatos del código del proyecto, sin Skills/, y sin llamadores indexados. Un punto de entrada, un callback o una llamada dinámica puede seguir vivo.",
    }


def outline(graph: dict[str, Any], file_path: str) -> dict[str, Any]:
    needle = file_path.replace("\\", "/").lower()
    items = []
    for node in graph.get("nodes") or []:
        path = str(node.get("path") or "").replace("\\", "/")
        if path.lower() != needle and not path.lower().endswith("/" + needle) and Path(path).name.lower() != needle:
            continue
        if node.get("kind") in SYMBOL_KINDS | {"route", "heading", "pdf_page", "transcript_segment", "shortcut"}:
            items.append(
                {
                    "kind": node.get("kind"),
                    "label": node.get("label"),
                    "path": node.get("path"),
                    "line": node.get("line"),
                }
            )
    items.sort(key=lambda item: int(item.get("line") or 0))
    return {"file": file_path, "items": items}


def snippet(root: Path, graph: dict[str, Any], symbol: str, radius: int = 8) -> dict[str, Any]:
    matches = resolve_nodes(graph, symbol)
    if not matches:
        return {"found": False, "symbol": symbol, "text": ""}
    node = matches[0]
    rel = str(node.get("path") or "")
    path = root / rel
    if not path.is_file():
        return {"found": False, "symbol": symbol, "path": rel, "reason": "archivo ausente"}
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    start = max(int(node.get("line") or 1) - 1, 0)
    end = min(int(node.get("end_line") or start + 1) + radius, len(lines))
    excerpt = "\n".join(f"{index + 1}: {lines[index]}" for index in range(start, end))
    return {
        "found": True,
        "symbol": symbol,
        "path": rel,
        "line": node.get("line"),
        "kind": node.get("kind"),
        "text": excerpt,
        "reread": True,
    }


def schema(graph: dict[str, Any]) -> dict[str, Any]:
    kinds = Counter(str(node.get("kind")) for node in graph.get("nodes") or [])
    rels = Counter(str(edge.get("rel")) for edge in graph.get("edges") or [])
    return {
        "nodes": dict(kinds),
        "edges": dict(rels),
        "node_count": sum(kinds.values()),
        "edge_count": sum(rels.values()),
    }


def architecture(graph: dict[str, Any]) -> dict[str, Any]:
    files = [node for node in graph.get("nodes") or [] if str(node.get("id", "")).startswith("file:")]
    languages = Counter(str(node.get("language") or node.get("file_kind") or "otro") for node in files)
    imports = Counter()
    for edge in graph.get("edges") or []:
        if edge.get("rel") == "imports":
            imports[str(edge.get("target"))] += 1
    hotspots = []
    incoming = defaultdict(int)
    for edge in graph.get("edges") or []:
        target = str(edge.get("target") or "")
        if edge.get("rel") == "calls" and target.startswith("symbol:"):
            incoming[target] += 1
    nodes = {node["id"]: node for node in graph.get("nodes") or []}
    for node_id, count in sorted(incoming.items(), key=lambda item: -item[1]):
        node = nodes.get(node_id)
        if not node:
            continue
        path = str(node.get("path") or "").replace("\\", "/")
        if path.startswith("Skills/"):
            continue
        hotspots.append({"label": node.get("label"), "path": node.get("path"), "callers": count})
        if len(hotspots) >= 12:
            break
    return {
        "files": len(files),
        "languages": dict(languages),
        "routes": routes(graph)["count"],
        "hotspots": hotspots,
        "dead_candidates": dead_code(graph)["count"],
        "note": "Los puntos calientes omiten Skills/, para mostrar el código del proyecto.",
    }


def change_impact(graph: dict[str, Any], changed: list[str]) -> dict[str, Any]:
    nodes, outgoing, incoming = _index(graph)
    affected = []
    seen: set[str] = set()
    for node in graph.get("nodes") or []:
        if node.get("path") not in changed:
            continue
        if node.get("kind") not in SYMBOL_KINDS and not str(node.get("id", "")).startswith("file:"):
            continue
        dependents = []
        for edge in incoming.get(node["id"], []):
            source = nodes.get(edge.get("source"))
            if source and source.get("path") not in changed:
                dependents.append(_brief(source, edge))
        item = {
            "id": node.get("id"),
            "label": node.get("label"),
            "path": node.get("path"),
            "kind": node.get("kind"),
            "dependents": dependents,
            "risk": "alto" if len(dependents) >= 4 else "medio" if dependents else "bajo",
        }
        if node["id"] not in seen:
            affected.append(item)
            seen.add(node["id"])
    return {"changed": changed, "affected": affected[:80], "count": len(affected)}


def _brief(node: dict[str, Any] | None, edge: dict[str, Any], fallback: str | None = None) -> dict[str, Any]:
    return {
        "rel": edge.get("rel"),
        "line": edge.get("line"),
        "id": None if node is None else node.get("id"),
        "label": fallback if node is None else node.get("label"),
        "path": None if node is None else node.get("path"),
    }
