"""CLI único de Bastos Graph Memory — BastosBrothers.sa."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from grafo.analysis import architecture, calls, change_impact, dead_code, outline, routes, schema, snippet
from grafo.desktop import launch_desktop
from grafo.doctor import run_doctor
from grafo.documents import read_document
from grafo.install import install_into, restore_rules
from grafo.mcp import serve
from grafo.memory import VALID_KINDS, forget, recall, remember
from grafo.paths import find_root
from grafo.policy import LEVELS, audit_context, check_task, debt_ledger, execution_mode, review_context
from grafo.query import impact, path_between, query_graph
from grafo.refresh import ensure_fresh, refresh
from grafo.semantic import detect_backend
from grafo.store import load_graph, load_manifest
from grafo.updater import run_update
from grafo.workflow import RISK_TIERS, SCOPES, flow_complete, flow_freeze, flow_reset, flow_start, flow_status


def _print(data: dict[str, Any], as_text: bool) -> None:
    if not as_text:
        json.dump(data, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
        return
    sys.stdout.write(_as_text(data) + "\n")


def _as_text(data: dict[str, Any]) -> str:
    lines = [f"fresh: {data.get('fresh')}"]
    updated = data.get("updated") or []
    if updated:
        lines.append("updated: " + ", ".join(updated))
    if "hits" in data:
        lines.append(f"hits: {len(data['hits'])}")
        for hit in data["hits"]:
            lines.append(f"- {hit.get('path')}:{hit.get('line')} {hit.get('kind')} {hit.get('label')}")
        pending = data.get("semantic_pending") or []
        if pending:
            lines.append("semantic pending: " + ", ".join(pending[:8]))
    elif isinstance(data.get("path"), list) and "found" in data:
        lines.append("found: " + str(data.get("found")))
        for step in data.get("path") or []:
            lines.append(f"- {step.get('path')} {step.get('label')}")
    elif "matches" in data and data.get("command") == "calls":
        lines.append(f"matches: {len(data['matches'])}")
        for match in data["matches"]:
            lines.append(f"- {match.get('path')} {match.get('label')}")
            for caller in match.get("callers") or []:
                lines.append(f"  caller: {caller.get('path')} {caller.get('label')}")
            for callee in match.get("callees") or []:
                lines.append(f"  callee: {callee.get('path')} {callee.get('label')}")
    elif "matches" in data:
        lines.append(f"matches: {len(data['matches'])}")
        for match in data["matches"]:
            lines.append(f"- {match.get('path')} {match.get('label')} deps={len(match.get('dependents') or [])}")
    elif "dead" in data:
        lines.append(f"dead: {data.get('count')}")
        for item in data.get("dead") or []:
            lines.append(f"- {item.get('path')}:{item.get('line')} {item.get('kind')} {item.get('label')}")
    elif "routes" in data and isinstance(data.get("routes"), list):
        lines.append(f"routes: {data.get('count')}")
        for item in data.get("routes") or []:
            lines.append(f"- {item.get('path')}:{item.get('line')} {item.get('label')}")
    elif data.get("command") == "mode":
        lines = [
            f"project: {data.get('project')} ({data.get('vendor')})",
            f"mode: {data.get('mode')} (active={data.get('active')}, source={data.get('source')})",
            f"behavior: {data.get('behavior')}",
        ]
        for step in data.get("ladder") or []:
            lines.append(f"  {step}")
    elif data.get("command") == "restore-rules":
        lines = [
            f"project: {data.get('project')} ({data.get('vendor')})",
            f"restored ({data.get('count')}): {', '.join(data.get('restored') or []) or 'ninguna (todo íntegro)'}",
            f"backup: {data.get('backup')}",
        ]
    elif data.get("command") == "update":
        lines = [
            f"project: {data.get('project')} ({data.get('vendor')})",
            f"repo: {data.get('repo')}@{data.get('branch')}",
            f"installed_commit: {data.get('installed_commit')} | latest_commit: {data.get('latest_short')}",
            f"update_available: {data.get('update_available')} | applied: {data.get('applied')}",
        ]
        if data.get("latest_message"):
            lines.append(f"latest_message: {data.get('latest_message')}")
    elif data.get("command") == "read":
        lines = [
            f"project: {data.get('project')} ({data.get('vendor')})",
            f"path: {data.get('path')} | status: {data.get('status')} | source: {data.get('source')} | reused: {data.get('reused')} | tokens: 0",
        ]
        if data.get("ignored"):
            lines.append(f"reason: {data.get('reason')}")
        else:
            lines.append(
                f"kind: {data.get('kind')} | embedded: {data.get('embedded')} | needs_full_read: {data.get('needs_full_read')}"
            )
            if data.get("dimensions"):
                lines.append(f"dimensions: {data.get('dimensions')}")
            if data.get("pages") is not None:
                lines.append(f"pages: {data.get('pages')}")
            if data.get("keywords"):
                lines.append("keywords: " + ", ".join(data["keywords"]))
            if data.get("context_reason"):
                lines.append(f"context_reason: {data.get('context_reason')}")
            if data.get("summary"):
                lines.append("--- resumen ---")
                lines.append(str(data.get("summary")))
    elif data.get("command") == "remember":
        entry = data.get("entry") or {}
        lines = [f"{data.get('action')}: [{entry.get('id')}] ({entry.get('kind')}) {entry.get('title')} — {entry.get('decision')} (total={data.get('total')})"]
    elif data.get("command") == "recall":
        matches = data.get("matches") or []
        lines = [f"memories: {len(matches)}/{data.get('total')}"]
        for m in matches:
            lines.append(f"- [{m.get('id')}] ({m.get('kind')}) {m.get('title')}: {m.get('decision')}")
    elif data.get("command") == "forget":
        lines = [f"removed: {data.get('removed')} | remaining: {data.get('total')}"]
    elif data.get("command") == "flow":
        lines = [
            f"state: {data.get('state')} | risk: {data.get('risk')} | scope: {data.get('scope')}",
            f"task: {data.get('task') or '-'}",
            f"next_valid: {', '.join(data.get('next_valid') or [])} | candidate_intact: {data.get('candidate_intact')}",
        ]
        if data.get("drift_files"):
            lines.append("drift: " + ", ".join(data["drift_files"]))
    elif data.get("command") == "doctor":
        lines = [f"project: {data.get('project')} ({data.get('vendor')}) | healthy: {data.get('healthy')}"]
        for chk in data.get("checks") or []:
            mark = "OK" if chk.get("ok") else "FAIL"
            lines.append(f"- [{mark}] {chk.get('name')}: {chk.get('detail')}")
        for warn in data.get("warnings") or []:
            lines.append(f"warning: {warn}")
        for issue in data.get("issues") or []:
            lines.append(f"issue: {issue}")
    elif data.get("command") == "check":
        lines.append(f"mode: {data.get('mode')} | task: {data.get('task')}")
        reusable = data.get("reusable") or []
        lines.append(f"reusable: {len(reusable)}")
        for item in reusable:
            lines.append(f"- {item.get('path')}:{item.get('line')} {item.get('kind')} {item.get('label')}")
        touched = (data.get("scope") or {}).get("touched_files") or []
        if touched:
            lines.append("touched_files: " + ", ".join(touched[:12]))
        shortcuts = data.get("active_shortcuts") or []
        if shortcuts:
            lines.append(f"active_shortcuts: {len(shortcuts)}")
            for item in shortcuts:
                tag = " [no-trigger]" if item.get("no_trigger") else ""
                lines.append(f"- {item.get('path')}:{item.get('line')} {item.get('text')}{tag}")
    elif data.get("command") == "debt":
        lines.append(f"summary: {data.get('summary')}")
        for item in data.get("items") or []:
            tag = " [no-trigger]" if item.get("no_trigger") else ""
            upgrade = item.get("upgrade") or "-"
            lines.append(f"- {item.get('path')}:{item.get('line')} ceiling={item.get('ceiling')} | upgrade={upgrade}{tag}")
    elif data.get("command") == "review":
        lines.append(f"mode: {data.get('mode')} | source: {data.get('source')}")
        lines.append(f"changed: {', '.join(data.get('changed') or []) or '-'}")
        ext = data.get("external_callers") or []
        lines.append(f"external_callers: {len(ext)}")
        for item in ext:
            lines.append(
                f"- {item.get('caller_path')} ({item.get('caller_label')}) -> {item.get('uses_path')}:{item.get('uses_symbol')}"
            )
        dead_scope = data.get("dead_in_scope") or []
        if dead_scope:
            lines.append(f"dead_in_scope: {len(dead_scope)}")
        sc_scope = data.get("shortcuts_in_scope") or []
        if sc_scope:
            lines.append(f"shortcuts_in_scope: {len(sc_scope)}")
    elif data.get("command") == "audit":
        arch = data.get("architecture") or {}
        debt = data.get("debt") or {}
        lines.append(
            f"files: {arch.get('files')} | routes: {(data.get('routes') or {}).get('count')} | "
            f"dead: {(data.get('dead_code') or {}).get('count')} | debt: {debt.get('summary')}"
        )
        dups = data.get("duplicate_symbols") or []
        if dups:
            lines.append(f"duplicate_symbols: {len(dups)}")
            for item in dups[:8]:
                locs = ", ".join(f"{loc['path']}:{loc['line']}" for loc in item.get("locations") or [])
                lines.append(f"- {item.get('name')} ({item.get('count')}): {locs}")
        oversized = data.get("oversized_symbols") or []
        if oversized:
            lines.append(f"oversized_symbols: {len(oversized)}")
            for item in oversized[:8]:
                lines.append(f"- {item.get('path')}:{item.get('line')} {item.get('label')} ({item.get('lines')} lines)")
    elif data.get("command") == "install":
        lines = [
            f"installed_to: {data.get('installed_to')}",
            f"rules: {', '.join(data.get('rules_installed') or []) or '-'}",
            f"agents: {', '.join(data.get('agent_files_updated') or []) or '-'}",
            f"mcp: {', '.join(data.get('mcp_files_updated') or []) or '-'}",
            f"gitignore_updated: {data.get('gitignore_updated')} | index_built: {data.get('index_built')}",
        ]
        for warn in data.get("warnings") or []:
            lines.append(f"warning: {warn}")
    elif "items" in data:
        lines.append(f"items: {len(data['items'])}")
        for item in data["items"]:
            lines.append(f"- {item.get('line')} {item.get('kind')} {item.get('label')}")
    elif "text" in data:
        lines.append(f"found: {data.get('found')}")
        lines.append(f"path: {data.get('path')}:{data.get('line')}")
        lines.append(str(data.get("text") or ""))
    elif "hotspots" in data:
        lines.append(f"files: {data.get('files')}")
        lines.append(f"routes: {data.get('routes')}")
        lines.append(f"dead: {data.get('dead_candidates')}")
        for item in data.get("hotspots") or []:
            lines.append(f"- {item.get('path')} {item.get('label')} callers={item.get('callers')}")
    elif "nodes" in data and isinstance(data.get("nodes"), dict):
        lines.append(f"nodes: {data.get('node_count')}")
        lines.append(f"edges: {data.get('edge_count')}")
    elif "affected" in data:
        lines.append(f"changed: {', '.join(data.get('changed') or []) or '-'}")
        lines.append(f"affected: {data.get('count')}")
        for item in data.get("affected") or []:
            lines.append(f"- {item.get('path')} {item.get('label')} risk={item.get('risk')}")
    else:
        for key in ("file_count", "node_count", "edge_count", "semantic_enabled", "backend"):
            if key in data:
                lines.append(f"{key}: {data[key]}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    top_shared = argparse.ArgumentParser(add_help=False)
    top_shared.add_argument("--root", type=Path, default=None, help="Raíz del proyecto")
    top_shared.add_argument("--text", action="store_true", help="Salida legible en lugar de JSON")

    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--root", type=Path, default=argparse.SUPPRESS, help="Raíz del proyecto")
    shared.add_argument("--text", action="store_true", default=argparse.SUPPRESS, help="Salida legible en lugar de JSON")

    parser = argparse.ArgumentParser(prog="grafo", description="Bastos Graph Memory — BastosBrothers.sa.", parents=[top_shared])
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="Reconstruye el grafo", parents=[shared])
    build.add_argument("--semantic", action="store_true", help="Pasada semántica de lo cambiado")
    build.add_argument("--force", action="store_true", help="Reindexa todo")

    sub.add_parser("status", help="Estado y frescura", parents=[shared])
    query = sub.add_parser("query", help="Busca en el grafo", parents=[shared])
    query.add_argument("query_text")
    query.add_argument("--limit", type=int, default=12)
    path = sub.add_parser("path", help="Camino entre dos nodos", parents=[shared])
    path.add_argument("start")
    path.add_argument("goal")
    impact_cmd = sub.add_parser("impact", help="Impacto de un símbolo o archivo", parents=[shared])
    impact_cmd.add_argument("symbol")
    calls_cmd = sub.add_parser("calls", help="Llamadores y llamados de un símbolo", parents=[shared])
    calls_cmd.add_argument("symbol")
    sub.add_parser("dead", help="Candidatos a código muerto", parents=[shared])
    sub.add_parser("routes", help="Rutas HTTP indexadas", parents=[shared])
    outline_cmd = sub.add_parser("outline", help="Esquema de un archivo", parents=[shared])
    outline_cmd.add_argument("file")
    snippet_cmd = sub.add_parser("snippet", help="Relee el original alrededor de un símbolo", parents=[shared])
    snippet_cmd.add_argument("symbol")
    sub.add_parser("architecture", help="Resumen de arquitectura", parents=[shared])
    sub.add_parser("schema", help="Conteo de nodos y aristas", parents=[shared])
    sub.add_parser("changes", help="Impacto de los archivos que acaban de cambiar", parents=[shared])
    mode_cmd = sub.add_parser("mode", help="Consulta o cambia el nivel de Bastos Graph Memory (lite|full|ultra|off)", parents=[shared])
    mode_cmd.add_argument("level", nargs="?", choices=LEVELS, default=None)
    chk_cmd = sub.add_parser("check", help="Verificación previa de Bastos Graph Memory: reutilización, alcance y atajos antes de escribir código", parents=[shared])
    chk_cmd.add_argument("task")
    chk_cmd.add_argument("--target", default=None, help="Símbolo o archivo objetivo para medir impacto")
    chk_cmd.add_argument("--limit", type=int, default=8)
    debt_cmd = sub.add_parser("debt", help="Registro de deuda de comentarios shortcut:", parents=[shared])
    debt_cmd.add_argument("--marker", default=None, help="Palabra marcadora alternativa (ej. TODO)")
    rev_cmd = sub.add_parser("review", help="Contexto de Bastos Graph Memory para revisión de cambios", parents=[shared])
    rev_cmd.add_argument("--file", dest="files", action="append", default=None, help="Archivo a revisar (repetible)")
    sub.add_parser("audit", help="Mapa completo de Bastos Graph Memory para auditar el repositorio", parents=[shared])
    sub.add_parser("restore-rules", help="Verifica y repone cualquier regla borrada desde el respaldo oficial", parents=[shared])
    upd_cmd = sub.add_parser("update", help="Comprueba o aplica actualizaciones de Bastos Graph Memory desde el repositorio oficial", parents=[shared])
    upd_cmd.add_argument("--check", action="store_true", help="Solo verificar si hay una versión nueva sin modificar archivos")
    upd_cmd.add_argument("--force", action="store_true", help="Forzar reinstalación aunque el commit coincida")
    upd_cmd.add_argument("--repo", default=None, help="Repositorio origen (dueño/repo)")
    upd_cmd.add_argument("--branch", default=None, help="Rama origen (por defecto main)")
    inst_cmd = sub.add_parser("install", help="Instala Bastos Graph Memory en otro proyecto sin sobrescribir archivos existentes", parents=[shared])
    inst_cmd.add_argument("target", type=Path, help="Ruta de la carpeta del proyecto destino")
    inst_cmd.add_argument("--no-build", action="store_true", help="No construir el índice inicial al instalar")
    desk_cmd = sub.add_parser("desktop", help="Abre la app de escritorio local para visualizar grafos y gestionar proyectos", parents=[shared])
    desk_cmd.add_argument("--port", type=int, default=0, help="Puerto local en 127.0.0.1 (0 elige uno libre)")
    desk_cmd.add_argument("--no-open", action="store_true", help="Inicia el servidor local sin abrir la ventana")
    read_cmd = sub.add_parser("read", help="Lee un documento o imagen localmente en Python (0 tokens) reutilizando o embebiendo metadata", parents=[shared])
    read_cmd.add_argument("file", help="Ruta al documento (PDF, DOCX, PPTX, ODT, RTF) o imagen")
    read_cmd.add_argument("--no-embed", action="store_true", help="No escribir metadata embebida dentro del archivo; usar solo caché local")
    read_cmd.add_argument("--force", action="store_true", help="Forzar reanálisis ignorando metadata/caché previa")
    rem_cmd = sub.add_parser("remember", help="Guarda una decisión o convención compacta entre sesiones", parents=[shared])
    rem_cmd.add_argument("title", help="Título corto de la decisión")
    rem_cmd.add_argument("decision", help="Resumen compacto de la decisión (máx. 280 chars)")
    rem_cmd.add_argument("--kind", choices=VALID_KINDS, default="decision")
    rem_cmd.add_argument("--tag", dest="tags", action="append", default=None)
    rem_cmd.add_argument("--file", dest="files", action="append", default=None)
    rec_cmd = sub.add_parser("recall", help="Recupera decisiones guardadas entre sesiones", parents=[shared])
    rec_cmd.add_argument("query_text", nargs="?", default="")
    rec_cmd.add_argument("--limit", type=int, default=6)
    rec_cmd.add_argument("--kind", choices=VALID_KINDS, default=None)
    fgt_cmd = sub.add_parser("forget", help="Elimina una decisión guardada por ID o título", parents=[shared])
    fgt_cmd.add_argument("identifier")
    flow_cmd = sub.add_parser("flow", help="Máquina de estados determinista en disco y congelado de revisión por riesgo", parents=[shared])
    flow_cmd.add_argument("action", choices=("status", "start", "freeze", "complete", "reset"))
    flow_cmd.add_argument("items", nargs="*", help="Tarea (para start) o archivos (para freeze)")
    flow_cmd.add_argument("--risk", choices=RISK_TIERS, default="low")
    flow_cmd.add_argument("--scope", choices=SCOPES, default="inline")
    flow_cmd.add_argument("--spec", default="")
    flow_cmd.add_argument("--outcome", choices=("ready", "needs_decision"), default="ready")
    flow_cmd.add_argument("--note", default="")
    sub.add_parser("doctor", help="Diagnóstico de salud de solo lectura de Bastos Graph Memory", parents=[shared])
    sub.add_parser("mcp", help="Servidor MCP por stdin/stdout", parents=[shared])
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = build_parser()
    args = parser.parse_args(argv)
    root = (args.root or find_root()).resolve()
    try:
        if args.command == "build":
            report = refresh(root, semantic=args.semantic, force=args.force)
            report["command"] = "build"
            report["backend"] = detect_backend()
            _print(report, args.text)
            return 0
        if args.command == "mcp":
            return serve()
        if args.command == "desktop":
            return launch_desktop(root, port=args.port, open_window=not args.no_open)
        if args.command == "read":
            report = read_document(
                root,
                args.file,
                embed=not args.no_embed,
                force=args.force,
            )
            report["command"] = "read"
            _print(report, args.text)
            return 0
        if args.command == "remember":
            report = remember(root, args.title, args.decision, kind=args.kind, tags=args.tags, files=args.files)
            report["command"] = "remember"
            _print(report, args.text)
            return 0
        if args.command == "recall":
            report = recall(root, args.query_text, limit=args.limit, kind=args.kind)
            report["command"] = "recall"
            _print(report, args.text)
            return 0
        if args.command == "forget":
            report = forget(root, args.identifier)
            report["command"] = "forget"
            _print(report, args.text)
            return 0
        if args.command == "flow":
            if args.action == "status":
                report = flow_status(root)
            elif args.action == "start":
                report = flow_start(root, " ".join(args.items), risk=args.risk, scope=args.scope, spec_file=args.spec)
            elif args.action == "freeze":
                report = flow_freeze(root, list(args.items))
            elif args.action == "complete":
                report = flow_complete(root, outcome=args.outcome, note=args.note)
            else:
                report = flow_reset(root)
            report["command"] = "flow"
            _print(report, args.text)
            return 0
        if args.command == "doctor":
            report = run_doctor(root)
            report["command"] = "doctor"
            _print(report, args.text)
            return 0 if report.get("healthy") else 2
        if args.command == "mode":
            report = execution_mode(root, level=args.level)
            report["command"] = "mode"
            _print(report, args.text)
            return 0
        if args.command == "restore-rules":
            report = restore_rules(root)
            report["command"] = "restore-rules"
            _print(report, args.text)
            return 0
        if args.command == "update":
            report = run_update(
                root,
                check_only=args.check,
                repo=args.repo,
                branch=args.branch,
                force=args.force,
            )
            report["command"] = "update"
            _print(report, args.text)
            return 0
        if args.command == "install":
            report = install_into(
                root,
                args.target,
                build_index=not args.no_build,
            )
            report["command"] = "install"
            _print(report, args.text)
            return 0
        freshness = ensure_fresh(root)
        graph = load_graph(root)
        manifest = load_manifest(root)
        if args.command == "status":
            pending = sorted(
                rel
                for rel, meta in (manifest.get("files") or {}).items()
                if meta.get("semantic") == "pending"
            )
            report = {
                "command": "status",
                "fresh": freshness.get("fresh"),
                "updated": freshness.get("updated") or [],
                "file_count": len(manifest.get("files") or {}),
                "node_count": len(graph.get("nodes") or []),
                "edge_count": len(graph.get("edges") or []),
                "semantic_enabled": bool(manifest.get("semantic_enabled")),
                "semantic_pending": pending,
                "backend": detect_backend(),
            }
            _print(report, args.text)
            return 0
        if args.command == "query":
            report = query_graph(graph, args.query_text, limit=args.limit)
            report.update({"command": "query", "fresh": freshness.get("fresh"), "updated": freshness.get("updated") or []})
            _print(report, args.text)
            return 0
        if args.command == "path":
            report = path_between(graph, args.start, args.goal)
            report.update({"command": "path", "fresh": freshness.get("fresh"), "updated": freshness.get("updated") or []})
            _print(report, args.text)
            return 0 if report.get("found") else 2
        if args.command == "impact":
            report = impact(graph, args.symbol)
            report.update({"command": "impact", "fresh": freshness.get("fresh"), "updated": freshness.get("updated") or []})
            _print(report, args.text)
            return 0
        if args.command == "calls":
            report = calls(graph, args.symbol)
        elif args.command == "dead":
            report = dead_code(graph)
        elif args.command == "routes":
            report = routes(graph)
        elif args.command == "outline":
            report = outline(graph, args.file)
        elif args.command == "snippet":
            report = snippet(root, graph, args.symbol)
        elif args.command == "architecture":
            report = architecture(graph)
        elif args.command == "schema":
            report = schema(graph)
        elif args.command == "changes":
            report = change_impact(graph, list(freshness.get("updated") or freshness.get("changed") or []))
        elif args.command == "check":
            report = check_task(root, graph, args.task, target=args.target, limit=args.limit)
        elif args.command == "debt":
            report = debt_ledger(root, graph, marker=args.marker)
        elif args.command == "review":
            report = review_context(
                root,
                graph,
                files=args.files,
                fallback_changed=list(freshness.get("updated") or freshness.get("changed") or []),
            )
        elif args.command == "audit":
            report = audit_context(root, graph)
        else:
            parser.error("comando desconocido")
            return 1
        report.update({"command": args.command, "fresh": freshness.get("fresh"), "updated": freshness.get("updated") or []})
        _print(report, args.text)
        return 0
    except Exception as exc:
        _print({"ok": False, "error": str(exc), "fresh": False}, args.text)
        return 1
    parser.error("comando desconocido")
    return 1
