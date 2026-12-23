"""Consultas sobre el grafo ya fresco."""

from __future__ import annotations

import re
from collections import defaultdict, deque
from typing import Any

TOKEN_RE = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9_./:-]{2,}")


def _tokens(text: str) -> list[str]:
    return [token.lower() for token in TOKEN_RE.findall(text)]


def _index(graph: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    nodes = {node["id"]: node for node in graph.get("nodes") or []}
    outgoing: dict[str, list[dict[str, Any]]] = defaultdict(list)
    incoming: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for edge in graph.get("edges") or []:
        outgoing[str(edge.get("source"))].append(edge)
        incoming[str(edge.get("target"))].append(edge)
    return nodes, outgoing, incoming


def resolve_nodes(graph: dict[str, Any], needle: str) -> list[dict[str, Any]]:
    needle_l = needle.strip().lower()
    if not needle_l:
        return []
    nodes, _out, _in = _index(graph)
    exact: list[dict[str, Any]] = []
    partial: list[dict[str, Any]] = []
    for node in nodes.values():
        label = str(node.get("label") or "").lower()
        path = str(node.get("path") or "").lower()
        node_id = str(node.get("id") or "").lower()
        if needle_l in {label, path, node_id}:
            exact.append(node)
        elif needle_l in label or needle_l in path or needle_l in node_id:
            partial.append(node)
    return exact or partial


def query_graph(graph: dict[str, Any], text: str, limit: int = 12) -> dict[str, Any]:
    tokens = _tokens(text)
    nodes, outgoing, incoming = _index(graph)
    scored: list[tuple[int, dict[str, Any]]] = []
    for node in nodes.values():
        hay = " ".join(
            [
                str(node.get("label") or ""),
                str(node.get("path") or ""),
                str(node.get("text") or ""),
                str(node.get("kind") or ""),
            ]
        ).lower()
        score = 0
        for token in tokens:
            if token in hay:
                score += 3 if token in str(node.get("label") or "").lower() else 1
                if token in str(node.get("path") or "").lower():
                    score += 2
        if score:
            scored.append((score, node))
    scored.sort(key=lambda item: (-item[0], str(item[1].get("path") or ""), str(item[1].get("label") or "")))
    hits: list[dict[str, Any]] = []
    for score, node in scored[:limit]:
        neighbors = []
        for edge in (outgoing.get(node["id"], []) + incoming.get(node["id"], []))[:8]:
            other_id = edge["target"] if edge["source"] == node["id"] else edge["source"]
            other = nodes.get(other_id)
            neighbors.append(
                {
                    "rel": edge.get("rel"),
                    "origin": edge.get("origin"),
                    "id": other_id,
                    "label": None if other is None else other.get("label"),
                    "path": None if other is None else other.get("path"),
                }
            )
        hits.append(
            {
                "score": score,
                "id": node.get("id"),
                "kind": node.get("kind"),
                "label": node.get("label"),
                "path": node.get("path"),
                "line": node.get("line"),
                "page": node.get("page"),
                "semantic": node.get("semantic"),
                "text": str(node.get("text") or "")[:500],
                "neighbors": neighbors,
            }
        )
    pending = sorted(
        {
            str(node.get("path"))
            for node in nodes.values()
            if node.get("semantic") == "pending" and node.get("path")
        }
    )
    return {"query": text, "hits": hits, "semantic_pending": pending[:30]}


def path_between(graph: dict[str, Any], start: str, goal: str) -> dict[str, Any]:
    nodes, outgoing, incoming = _index(graph)
    starts = resolve_nodes(graph, start)
    goals = {node["id"] for node in resolve_nodes(graph, goal)}
    if not starts or not goals:
        return {"found": False, "start": start, "goal": goal, "path": [], "reason": "nodo no encontrado"}
    start_ids = [node["id"] for node in starts]
    queue: deque[str] = deque(start_ids)
    prev: dict[str, str | None] = {node_id: None for node_id in start_ids}
    found: str | None = None
    while queue:
        current = queue.popleft()
        if current in goals:
            found = current
            break
        neighbors = [edge["target"] for edge in outgoing.get(current, [])] + [edge["source"] for edge in incoming.get(current, [])]
        for neighbor in neighbors:
            if neighbor in prev or neighbor not in nodes:
                continue
            prev[neighbor] = current
            queue.append(neighbor)
    if found is None:
        return {"found": False, "start": start, "goal": goal, "path": [], "reason": "sin camino"}
    chain: list[str] = []
    cursor: str | None = found
    while cursor is not None:
        chain.append(cursor)
        cursor = prev.get(cursor)
    chain.reverse()
    return {
        "found": True,
        "start": start,
        "goal": goal,
        "path": [
            {
                "id": node_id,
                "label": nodes[node_id].get("label"),
                "path": nodes[node_id].get("path"),
                "kind": nodes[node_id].get("kind"),
            }
            for node_id in chain
            if node_id in nodes
        ],
    }


def impact(graph: dict[str, Any], symbol: str) -> dict[str, Any]:
    nodes, outgoing, incoming = _index(graph)
    matches = resolve_nodes(graph, symbol)
    results: list[dict[str, Any]] = []
    for node in matches[:12]:
        dependents = []
        for edge in incoming.get(node["id"], []):
            source = nodes.get(edge["source"])
            dependents.append(
                {
                    "rel": edge.get("rel"),
                    "origin": edge.get("origin"),
                    "id": edge.get("source"),
                    "label": None if source is None else source.get("label"),
                    "path": None if source is None else source.get("path"),
                }
            )
        uses = []
        for edge in outgoing.get(node["id"], []):
            target = nodes.get(edge["target"])
            uses.append(
                {
                    "rel": edge.get("rel"),
                    "origin": edge.get("origin"),
                    "id": edge.get("target"),
                    "label": None if target is None else target.get("label"),
                    "path": None if target is None else target.get("path"),
                }
            )
        results.append(
            {
                "id": node.get("id"),
                "label": node.get("label"),
                "path": node.get("path"),
                "kind": node.get("kind"),
                "dependents": dependents,
                "uses": uses,
            }
        )
    return {"symbol": symbol, "matches": results}
