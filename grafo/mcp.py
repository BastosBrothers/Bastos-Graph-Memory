"""Servidor MCP mínimo por stdio de Bastos Graph Memory — BastosBrothers.sa."""

from __future__ import annotations

import json
import sys
from typing import Any

from grafo.analysis import architecture, calls, change_impact, dead_code, outline, routes, schema, snippet
from grafo.doctor import run_doctor
from grafo.documents import read_document
from grafo.install import restore_rules
from grafo.memory import forget, recall, remember
from grafo.paths import find_root
from grafo.policy import audit_context, check_task, debt_ledger, execution_mode, review_context
from grafo.query import impact, path_between, query_graph
from grafo.refresh import ensure_fresh, refresh
from grafo.store import load_graph, load_manifest
from grafo.updater import run_update
from grafo.workflow import flow_complete, flow_freeze, flow_reset, flow_start, flow_status

TOOLS = [
    {"name": "status", "description": "Estado y frescura del grafo"},
    {"name": "query", "description": "Busca en el grafo", "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    {"name": "path", "description": "Camino entre dos nodos", "inputSchema": {"type": "object", "properties": {"start": {"type": "string"}, "goal": {"type": "string"}}, "required": ["start", "goal"]}},
    {"name": "impact", "description": "Vecinos de un símbolo", "inputSchema": {"type": "object", "properties": {"symbol": {"type": "string"}}, "required": ["symbol"]}},
    {"name": "calls", "description": "Llamadores y llamados", "inputSchema": {"type": "object", "properties": {"symbol": {"type": "string"}}, "required": ["symbol"]}},
    {"name": "dead", "description": "Candidatos a código muerto"},
    {"name": "routes", "description": "Rutas HTTP indexadas"},
    {"name": "outline", "description": "Esquema de un archivo", "inputSchema": {"type": "object", "properties": {"file": {"type": "string"}}, "required": ["file"]}},
    {"name": "snippet", "description": "Relee el original alrededor de un símbolo", "inputSchema": {"type": "object", "properties": {"symbol": {"type": "string"}}, "required": ["symbol"]}},
    {"name": "architecture", "description": "Resumen de arquitectura"},
    {"name": "schema", "description": "Conteo de nodos y aristas"},
    {"name": "changes", "description": "Impacto de los archivos reindexados en esta consulta"},
    {
        "name": "mode",
        "description": "Consulta o cambia el nivel de Bastos Graph Memory (lite, full, ultra, off) y devuelve la escalera de decisión",
        "inputSchema": {
            "type": "object",
            "properties": {"level": {"type": "string", "enum": ["lite", "full", "ultra", "off"]}},
        },
    },
    {
        "name": "check",
        "description": "Verificación previa de Bastos Graph Memory antes de escribir código: busca código reutilizable, alcance de llamadores/impacto y atajos shortcut: activos",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task": {"type": "string"},
                "target": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["task"],
        },
    },
    {
        "name": "debt",
        "description": "Registro de deuda de comentarios shortcut: (o un marcador personalizado)",
        "inputSchema": {
            "type": "object",
            "properties": {"marker": {"type": "string"}},
        },
    },
    {
        "name": "review",
        "description": "Contexto de Bastos Graph Memory para revisión: cambios, llamadores externos fuera del diff, código muerto y atajos",
        "inputSchema": {
            "type": "object",
            "properties": {"files": {"type": "array", "items": {"type": "string"}}},
        },
    },
    {"name": "audit", "description": "Mapa completo de Bastos Graph Memory: arquitectura, rutas, código muerto, deuda, duplicados y funciones largas"},
    {"name": "restore_rules", "description": "Verifica y repone cualquier regla faltante o borrada de Bastos Graph Memory desde el respaldo oficial"},
    {"name": "update_check", "description": "Consulta si hay una nueva versión de Bastos Graph Memory en el repositorio oficial (solo lectura)"},
    {
        "name": "read_doc",
        "description": "Lector local en Python (0 tokens) para PDF, DOCX, PPTX, ODT, RTF e imágenes: reutiliza o embebe metadata, ignora Excel/archivos complejos e indica needs_full_read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "embed": {"type": "boolean"},
                "force": {"type": "boolean"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "remember",
        "description": "Guarda una decisión o convención compacta entre sesiones (máx. 280 chars) para no re-explicar contexto",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "decision": {"type": "string"},
                "kind": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "files": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["title", "decision"],
        },
    },
    {
        "name": "recall",
        "description": "Recupera decisiones guardadas entre sesiones por palabras clave (máx. 6 por defecto)",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}, "kind": {"type": "string"}},
        },
    },
    {
        "name": "forget",
        "description": "Elimina una decisión guardada por ID o título",
        "inputSchema": {
            "type": "object",
            "properties": {"identifier": {"type": "string"}},
            "required": ["identifier"],
        },
    },
    {
        "name": "flow",
        "description": "Máquina de estados determinista en disco (status, start, freeze, complete, reset) y profundidad de revisión por riesgo",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["status", "start", "freeze", "complete", "reset"]},
                "task": {"type": "string"},
                "risk": {"type": "string", "enum": ["low", "medium", "high"]},
                "scope": {"type": "string", "enum": ["inline", "large"]},
                "spec_file": {"type": "string"},
                "files": {"type": "array", "items": {"type": "string"}},
                "outcome": {"type": "string", "enum": ["ready", "needs_decision"]},
                "note": {"type": "string"},
            },
            "required": ["action"],
        },
    },
    {"name": "doctor", "description": "Diagnóstico de salud de solo lectura de Bastos Graph Memory (Python, reglas, respaldo, MCP, seguridad)"},
]


def _fresh_graph() -> tuple[Any, dict[str, Any], dict[str, Any]]:
    root = find_root()
    freshness = ensure_fresh(root)
    return root, freshness, load_graph(root)


def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "mode":
        level = arguments.get("level")
        return execution_mode(find_root(), level=None if level is None else str(level))
    if name == "restore_rules":
        return restore_rules(find_root())
    if name == "update_check":
        return run_update(find_root(), check_only=True)
    if name == "read_doc":
        return read_document(
            find_root(),
            str(arguments.get("path") or ""),
            embed=bool(arguments.get("embed", True)),
            force=bool(arguments.get("force", False)),
        )
    if name == "remember":
        return remember(
            find_root(),
            str(arguments.get("title") or ""),
            str(arguments.get("decision") or ""),
            kind=str(arguments.get("kind") or "decision"),
            tags=[str(x) for x in (arguments.get("tags") or [])] if isinstance(arguments.get("tags"), list) else None,
            files=[str(x) for x in (arguments.get("files") or [])] if isinstance(arguments.get("files"), list) else None,
        )
    if name == "recall":
        kind = arguments.get("kind")
        return recall(
            find_root(),
            str(arguments.get("query") or ""),
            limit=int(arguments.get("limit") or 6),
            kind=None if kind is None else str(kind),
        )
    if name == "forget":
        return forget(find_root(), str(arguments.get("identifier") or ""))
    if name == "flow":
        action = str(arguments.get("action") or "status").lower()
        root = find_root()
        if action == "status":
            return flow_status(root)
        if action == "start":
            return flow_start(
                root,
                str(arguments.get("task") or ""),
                risk=str(arguments.get("risk") or "low"),
                scope=str(arguments.get("scope") or "inline"),
                spec_file=str(arguments.get("spec_file") or ""),
            )
        if action == "freeze":
            raw_files = arguments.get("files")
            return flow_freeze(root, [str(x) for x in raw_files] if isinstance(raw_files, list) else [])
        if action == "complete":
            return flow_complete(
                root,
                outcome=str(arguments.get("outcome") or "ready"),
                note=str(arguments.get("note") or ""),
            )
        if action == "reset":
            return flow_reset(root)
        raise RuntimeError(f"acción flow desconocida: {action}")
    if name == "doctor":
        return run_doctor(find_root())
    root, freshness, graph = _fresh_graph()
    if name == "status":
        manifest = load_manifest(root)
        return {
            "fresh": freshness.get("fresh"),
            "updated": freshness.get("updated") or [],
            "file_count": len(manifest.get("files") or {}),
            "node_count": len(graph.get("nodes") or []),
            "edge_count": len(graph.get("edges") or []),
        }
    if name == "query":
        return query_graph(graph, str(arguments.get("text") or ""))
    if name == "path":
        return path_between(graph, str(arguments.get("start") or ""), str(arguments.get("goal") or ""))
    if name == "impact":
        return impact(graph, str(arguments.get("symbol") or ""))
    if name == "calls":
        return calls(graph, str(arguments.get("symbol") or ""))
    if name == "dead":
        return dead_code(graph)
    if name == "routes":
        return routes(graph)
    if name == "outline":
        return outline(graph, str(arguments.get("file") or ""))
    if name == "snippet":
        return snippet(root, graph, str(arguments.get("symbol") or ""))
    if name == "architecture":
        return architecture(graph)
    if name == "schema":
        return schema(graph)
    if name == "changes":
        return change_impact(graph, list(freshness.get("updated") or freshness.get("changed") or []))
    if name == "check":
        target = arguments.get("target")
        limit = int(arguments.get("limit") or 8)
        return check_task(root, graph, str(arguments.get("task") or ""), target=None if target is None else str(target), limit=limit)
    if name == "debt":
        marker = arguments.get("marker")
        return debt_ledger(root, graph, marker=None if marker is None else str(marker))
    if name == "review":
        raw_files = arguments.get("files")
        files = [str(item) for item in raw_files] if isinstance(raw_files, list) else None
        return review_context(
            root,
            graph,
            files=files,
            fallback_changed=list(freshness.get("updated") or freshness.get("changed") or []),
        )
    if name == "audit":
        return audit_context(root, graph)
    if name == "build":
        return refresh(root, semantic=bool(arguments.get("semantic")))
    raise RuntimeError(f"herramienta desconocida: {name}")


def _reply(message_id: Any, result: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": message_id, "result": result}, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def serve() -> int:
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        message = json.loads(line)
        method = message.get("method")
        message_id = message.get("id")
        if method == "initialize":
            _reply(
                message_id,
                {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "Bastos Graph Memory", "version": "1.3.0", "vendor": "BastosBrothers.sa"},
                },
            )
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            _reply(message_id, {"tools": TOOLS})
        elif method == "tools/call":
            params = message.get("params") or {}
            try:
                payload = call_tool(str(params.get("name") or ""), dict(params.get("arguments") or {}))
                _reply(message_id, {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]})
            except Exception as exc:
                _reply(message_id, {"content": [{"type": "text", "text": str(exc)}], "isError": True})
        elif message_id is not None:
            _reply(message_id, {})
    return 0
