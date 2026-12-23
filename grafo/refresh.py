"""Reconstrucción incremental guiada por hash de contenido."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from grafo.extract import extract_file
from grafo.link import resolve_graph
from grafo.lock import GraphLock
from grafo.paths import lock_path
from grafo.scan import snapshot
from grafo.semantic import apply_semantic, needs_semantic, run_semantic
from grafo.store import GRAPH_VERSION, load_graph, load_manifest, save_state


def _drop_path(graph: dict[str, Any], rel: str) -> None:
    graph["nodes"] = [node for node in graph["nodes"] if node.get("path") != rel]
    graph["edges"] = [edge for edge in graph["edges"] if edge.get("path") != rel]


def _drop_missing_targets(graph: dict[str, Any]) -> None:
    ids = {node["id"] for node in graph["nodes"]}
    kept: list[dict[str, Any]] = []
    for edge in graph["edges"]:
        target = str(edge.get("target") or "")
        if target.startswith(("file:", "symbol:", "heading:", "pdfpage:", "segment:", "concept:", "shortcut:")) and target not in ids:
            continue
        kept.append(edge)
    graph["edges"] = kept


def changed_files(root: Path, manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    current = snapshot(root)
    manifest = manifest or load_manifest(root)
    previous = manifest.get("files") or {}
    changed = [rel for rel, meta in current.items() if previous.get(rel, {}).get("sha256") != meta["sha256"]]
    deleted = [rel for rel in previous if rel not in current]
    return {"current": current, "changed": changed, "deleted": deleted}


def refresh(root: Path, semantic: bool | None = None, force: bool = False) -> dict[str, Any]:
    with GraphLock(lock_path(root)):
        return _refresh_locked(root, semantic=semantic, force=force)


def _refresh_locked(root: Path, semantic: bool | None, force: bool) -> dict[str, Any]:
    graph = load_graph(root)
    manifest = load_manifest(root)
    semantic_enabled = bool(manifest.get("semantic_enabled")) if semantic is None else bool(semantic or manifest.get("semantic_enabled"))
    if semantic:
        semantic_enabled = True
    diff = changed_files(root, manifest)
    current: dict[str, dict[str, Any]] = diff["current"]
    changed: list[str] = list(diff["changed"])
    deleted: list[str] = list(diff["deleted"])
    if force:
        changed = sorted(current)
        deleted = [rel for rel in (manifest.get("files") or {}) if rel not in current]
        graph = {"version": 1, "nodes": [], "edges": []}
        manifest["files"] = {}

    updated: list[str] = []
    for rel in deleted:
        _drop_path(graph, rel)
        manifest["files"].pop(rel, None)
        updated.append(rel)

    for rel in changed:
        _drop_path(graph, rel)
        meta = current[rel]
        kind = str(meta["kind"])
        nodes, edges = extract_file(root, rel, kind)
        extracted_text = "\n".join(str(node.get("text") or "") for node in nodes)
        semantic_status = "skipped"
        if semantic_enabled and needs_semantic(kind, rel):
            result = run_semantic(root, rel, kind, str(meta["sha256"]), extracted_text)
            apply_semantic(nodes, edges, rel, result)
            semantic_status = "done" if result.get("status") == "done" else "pending"
        else:
            for node in nodes:
                if node.get("semantic") == "pending" and not semantic_enabled:
                    semantic_status = "pending"
                elif node.get("semantic") == "skipped":
                    semantic_status = semantic_status if semantic_status == "pending" else "skipped"
        graph["nodes"].extend(nodes)
        graph["edges"].extend(edges)
        manifest["files"][rel] = {
            "sha256": meta["sha256"],
            "size": meta["size"],
            "kind": kind,
            "semantic": semantic_status,
        }
        updated.append(rel)

    # Archivos sin cambio cuyo hash coincide, pero que aún no tienen entrada.
    for rel, meta in current.items():
        if rel not in manifest["files"]:
            continue
        manifest["files"][rel]["size"] = meta["size"]

    if semantic and not force:
        # Si se pide semántica sobre un grafo ya estructural, procesar pendientes.
        for rel, meta in current.items():
            if rel in changed:
                continue
            entry = manifest["files"].get(rel) or {}
            if entry.get("semantic") == "done":
                continue
            if not needs_semantic(str(meta["kind"]), rel):
                continue
            _drop_path(graph, rel)
            nodes, edges = extract_file(root, rel, str(meta["kind"]))
            extracted_text = "\n".join(str(node.get("text") or "") for node in nodes)
            result = run_semantic(root, rel, str(meta["kind"]), str(meta["sha256"]), extracted_text)
            apply_semantic(nodes, edges, rel, result)
            graph["nodes"].extend(nodes)
            graph["edges"].extend(edges)
            entry.update(
                {
                    "sha256": meta["sha256"],
                    "size": meta["size"],
                    "kind": meta["kind"],
                    "semantic": "done" if result.get("status") == "done" else "pending",
                }
            )
            manifest["files"][rel] = entry
            if rel not in updated:
                updated.append(rel)

    resolve_graph(graph)
    _drop_missing_targets(graph)
    manifest["version"] = GRAPH_VERSION
    graph["version"] = GRAPH_VERSION
    manifest["semantic_enabled"] = semantic_enabled
    manifest["file_count"] = len(manifest["files"])
    save_state(root, graph, manifest)
    fresh = not changed and not deleted and not force
    return {
        "fresh": fresh and not updated,
        "updated": updated,
        "deleted": deleted,
        "changed": changed,
        "file_count": len(manifest["files"]),
        "node_count": len(graph["nodes"]),
        "edge_count": len(graph["edges"]),
        "semantic_enabled": semantic_enabled,
    }


def ensure_fresh(root: Path) -> dict[str, Any]:
    manifest = load_manifest(root)
    if not manifest.get("files") or manifest.get("version") != GRAPH_VERSION:
        report = refresh(root, semantic=False, force=True)
        report["fresh"] = False
        return report
    diff = changed_files(root, manifest)
    if not diff["changed"] and not diff["deleted"]:
        return {
            "fresh": True,
            "updated": [],
            "deleted": [],
            "changed": [],
            "file_count": len(manifest.get("files") or {}),
            "semantic_enabled": bool(manifest.get("semantic_enabled")),
        }
    return refresh(root, semantic=None)
