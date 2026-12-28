"""Motor de disciplina, verificación previa, revisión, auditoría y deuda de Bastos Graph Memory — BastosBrothers.sa."""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Any

from grafo.analysis import architecture, calls, change_impact, dead_code, routes
from grafo.extract import DOC_SUFFIXES, read_text
from grafo.memory import recall
from grafo.paths import mode_path, posix_rel
from grafo.query import impact, query_graph
from grafo.scan import classify, iter_files
from grafo.store import ensure_out_dir, save_json
from grafo.workflow import flow_status

PROJECT_NAME = "Bastos Graph Memory"
VENDOR = "BastosBrothers.sa"
LEVELS = ("lite", "full", "ultra", "off")
LEVEL_BEHAVIOR = {
    "lite": "Construye lo pedido y nombra en una línea la alternativa más pequeña para que el usuario elija.",
    "full": "Modo por defecto de Bastos Graph Memory: mínimo cambio completo reutilizando primero lo que encuentra el grafo.",
    "ultra": "Además cuestiona la solicitud antes de escribir si alguna parte no se justifica.",
    "off": "Modo de restricción desactivado localmente; el grafo de Bastos Graph Memory sigue activo.",
}
LADDER = [
    "1. ¿Hace falta que exista? Omite opciones y flexibilidad no pedidas y nómbralas en una línea.",
    "2. ¿Ya está en este código? Revisa los candidatos de Bastos Graph Memory (`check`/`query`) y reutiliza el helper o patrón existente.",
    "3. ¿Lo hace la librería estándar o la plataforma nativa? Úsala, salvo que el proyecto ya tenga su propio componente.",
    "4. ¿Lo cubre una dependencia ya instalada? Úsala. Nunca instales una dependencia nueva por pocas líneas.",
    "5. ¿Cabe en una línea clara a simple vista? Una línea.",
    "6. Si no: el mínimo código completo que funciona + un test pequeño si hay lógica arriesgada + comentario `shortcut: <límite>, <cuándo mejorar>` si dejas un atajo.",
]
NEVER_CUT = [
    "validación en límites de confianza",
    "manejo de errores que evita pérdida de datos",
    "seguridad",
    "accesibilidad",
    "todo lo pedido explícitamente por el usuario",
]
REVIEW_ORDER = [
    {"priority": 1, "category": "Bug", "check": "Resultado erróneo, crash, casos borde y llamadores rotos fuera del diff."},
    {"priority": 2, "category": "Risk", "check": "Seguridad (inyección, secretos, validación faltante) y pérdida de datos."},
    {"priority": 3, "category": "Scale", "check": "Condiciones de carrera, N+1, listas/memoria sin tope, O(n^2), estado por proceso."},
    {"priority": 4, "category": "Missing test", "check": "Lógica arriesgada nueva (ramas, parsers, dinero, seguridad, escrituras) sin test."},
    {"priority": 5, "category": "Speed", "check": "Lentitud real o trabajo repetido en bucles calientes."},
    {"priority": 6, "category": "Lean", "check": "delete (código muerto), reuse, stdlib/native, yagni, merge, split por responsabilidad."},
]
DUPLICATE_SKIP = {"main", "cli", "run", "setup", "handler", "app", "init"}
OVERSIZED_MIN_LINES = 60


def _default_mode() -> str:
    env_mode = os.environ.get("BGM_DEFAULT_MODE", "full").strip().lower()
    return env_mode if env_mode in LEVELS else "full"


def _load_mode(root: Path) -> tuple[str, str]:
    path = mode_path(root)
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            mode = str(data.get("mode") or "").strip().lower()
            if mode in LEVELS:
                return mode, "local"
        except (OSError, json.JSONDecodeError):
            pass
    return _default_mode(), "default"


def execution_mode(root: Path, level: str | None = None) -> dict[str, Any]:
    if level is not None:
        normalized = level.strip().lower()
        if normalized not in LEVELS:
            raise ValueError(f"nivel inválido: {level!r}. Usa uno de: {', '.join(LEVELS)}")
        ensure_out_dir(root)
        save_json(mode_path(root), {"mode": normalized, "project": PROJECT_NAME, "vendor": VENDOR})
        mode, source = normalized, "local"
    else:
        mode, source = _load_mode(root)
    return {
        "project": PROJECT_NAME,
        "vendor": VENDOR,
        "mode": mode,
        "source": source,
        "active": mode != "off",
        "behavior": LEVEL_BEHAVIOR[mode],
        "ladder": LADDER,
        "never_cut": NEVER_CUT,
        "commands": [
            "mode [lite|full|ultra|off]",
            "check <tarea> [--target <simbolo>]",
            "remember / recall / forget",
            "flow status|start|freeze|complete|reset",
            "read <archivo>",
            "review [--file <ruta>...]",
            "audit",
            "debt [--marker <palabra>]",
            "doctor",
            "restore-rules",
        ],
    }


def _shortcuts_in_graph(graph: dict[str, Any], paths: set[str] | None = None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for node in graph.get("nodes") or []:
        if node.get("kind") != "shortcut":
            continue
        rel = str(node.get("path") or "")
        if paths is not None and rel not in paths:
            continue
        items.append(
            {
                "path": rel,
                "line": int(node.get("line") or 1),
                "marker": str(node.get("marker") or "shortcut"),
                "ceiling": str(node.get("ceiling") or ""),
                "upgrade": str(node.get("upgrade") or ""),
                "no_trigger": bool(node.get("no_trigger")),
                "text": str(node.get("text") or ""),
            }
        )
    items.sort(key=lambda item: (item["path"], item["line"]))
    return items


def debt_ledger(root: Path, graph: dict[str, Any], marker: str | None = None) -> dict[str, Any]:
    if not marker:
        items = _shortcuts_in_graph(graph)
        marker_label = "shortcut"
    else:
        clean_marker = marker.strip()
        if not clean_marker:
            raise ValueError("marker no puede estar vacío")
        pattern = re.compile(
            rf"(?:^|[ \t;)\]}}])(?:#|//|/\*|--|<!--)\s*{re.escape(clean_marker)}:\s*(.+?)(?:\s*(?:\*/|-->))?\s*$",
            re.IGNORECASE | re.MULTILINE,
        )
        items = []
        for path in iter_files(root):
            if classify(path) != "text" or path.suffix.lower() in DOC_SUFFIXES:
                continue
            rel = posix_rel(root, path)
            text = read_text(path)
            for match in pattern.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                body = match.group(1).strip()
                if not body:
                    continue
                if "," in body:
                    ceiling, upgrade = [part.strip() for part in body.split(",", 1)]
                else:
                    ceiling, upgrade = body, ""
                items.append(
                    {
                        "path": rel,
                        "line": line,
                        "marker": clean_marker.lower(),
                        "ceiling": ceiling,
                        "upgrade": upgrade,
                        "no_trigger": not bool(upgrade),
                        "text": body,
                    }
                )
        items.sort(key=lambda item: (item["path"], item["line"]))
        marker_label = clean_marker

    no_trigger_count = sum(1 for item in items if item["no_trigger"])
    summary = (
        "Sin deuda de atajos."
        if not items
        else f"{len(items)} marcadores, {no_trigger_count} sin disparador."
    )
    return {
        "project": PROJECT_NAME,
        "vendor": VENDOR,
        "marker": marker_label,
        "count": len(items),
        "no_trigger_count": no_trigger_count,
        "summary": summary,
        "items": items,
    }


def check_task(
    root: Path,
    graph: dict[str, Any],
    task: str,
    target: str | None = None,
    limit: int = 8,
) -> dict[str, Any]:
    mode_info = execution_mode(root)
    hits = query_graph(graph, task, limit=limit).get("hits") or []
    reusable = [
        {
            "path": hit.get("path"),
            "line": hit.get("line"),
            "kind": hit.get("kind"),
            "label": hit.get("label"),
            "score": hit.get("score"),
        }
        for hit in hits
    ]
    touched_files: set[str] = {str(hit["path"]) for hit in reusable if hit.get("path")}
    callers_list: list[dict[str, Any]] = []
    callees_list: list[dict[str, Any]] = []
    seen_callers: set[tuple[str, str]] = set()
    seen_callees: set[tuple[str, str]] = set()
    if target:
        calls_matches = calls(graph, target).get("matches") or []
        impact_matches = impact(graph, target).get("matches") or []
        for match in calls_matches + impact_matches:
            if match.get("path"):
                touched_files.add(str(match["path"]))
            for rel_item in (match.get("callers") or []) + (match.get("dependents") or []):
                rel_path = str(rel_item.get("path") or "")
                rel_label = str(rel_item.get("label") or "")
                if rel_path:
                    touched_files.add(rel_path)
                key = (rel_path, rel_label)
                if rel_path and key not in seen_callers:
                    seen_callers.add(key)
                    callers_list.append({"path": rel_path, "label": rel_label, "rel": rel_item.get("rel")})
            for rel_item in (match.get("callees") or []) + (match.get("uses") or []):
                rel_path = str(rel_item.get("path") or "")
                rel_label = str(rel_item.get("label") or "")
                key = (rel_path, rel_label)
                if rel_label and key not in seen_callees:
                    seen_callees.add(key)
                    callees_list.append({"path": rel_path, "label": rel_label, "rel": rel_item.get("rel")})

    sorted_touched = sorted(touched_files)
    active_shortcuts = _shortcuts_in_graph(graph, paths=touched_files) if touched_files else []
    mem_hits = recall(root, task, limit=3).get("matches") or []
    related_memories = [
        {"id": m.get("id"), "kind": m.get("kind"), "title": m.get("title"), "decision": m.get("decision")}
        for m in mem_hits
    ]
    wf = flow_status(root)
    return {
        "project": PROJECT_NAME,
        "vendor": VENDOR,
        "mode": mode_info["mode"],
        "active": mode_info["active"],
        "behavior": mode_info["behavior"],
        "task": task,
        "target": target,
        "reusable": reusable,
        "related_memories": related_memories,
        "workflow": {
            "state": wf.get("state"),
            "risk": wf.get("risk"),
            "next_valid": wf.get("next_valid"),
            "candidate_intact": wf.get("candidate_intact"),
        },
        "scope": {
            "callers_total": len(callers_list),
            "callers": callers_list[:20],
            "callees_total": len(callees_list),
            "callees": callees_list[:20],
            "touched_files_total": len(sorted_touched),
            "touched_files": sorted_touched[:20],
        },
        "active_shortcuts": active_shortcuts[:20],
        "ladder": LADDER,
        "never_cut": NEVER_CUT,
    }


def _normalize_rel(root: Path, raw: str) -> str:
    candidate = Path(raw)
    if candidate.is_absolute():
        try:
            return candidate.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            return raw.replace("\\", "/")
    return raw.replace("\\", "/").lstrip("./")


def _git_changed_files(root: Path) -> tuple[list[str], str]:
    try:
        proc = subprocess.run(
            ["git", "status", "--porcelain", "-uall"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return [], "unavailable"
    if proc.returncode != 0:
        return [], "unavailable"
    changed: list[str] = []
    for raw_line in proc.stdout.splitlines():
        if len(raw_line) < 4:
            continue
        entry = raw_line[3:].strip()
        if " -> " in entry:
            entry = entry.split(" -> ", 1)[1].strip()
        entry = entry.strip('"').replace("\\", "/")
        if entry:
            changed.append(entry)
    if changed:
        return sorted(set(changed)), "git_working_tree"
    try:
        last = subprocess.run(
            ["git", "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return [], "git_clean"
    if last.returncode == 0:
        files = sorted({line.strip().replace("\\", "/") for line in last.stdout.splitlines() if line.strip()})
        if files:
            return files, "git_last_commit"
    return [], "git_clean"


def review_context(
    root: Path,
    graph: dict[str, Any],
    files: list[str] | None = None,
    fallback_changed: list[str] | None = None,
) -> dict[str, Any]:
    if files:
        changed = sorted({_normalize_rel(root, item) for item in files if item.strip()})
        source = "explicit"
    else:
        changed, source = _git_changed_files(root)
        if not changed and fallback_changed:
            changed = sorted({_normalize_rel(root, item) for item in fallback_changed if item.strip()})
            source = "graph_updated"

    changed_set = set(changed)
    impact_report = change_impact(graph, changed) if changed else {"changed": [], "affected": [], "count": 0}
    external_callers: list[dict[str, Any]] = []
    seen_ext: set[tuple[str, str, str]] = set()
    for item in impact_report.get("affected") or []:
        for dep in item.get("dependents") or []:
            dep_path = str(dep.get("path") or "")
            dep_label = str(dep.get("label") or "")
            key = (dep_path, dep_label, str(item.get("label") or ""))
            if not dep_path or dep_path in changed_set or key in seen_ext:
                continue
            seen_ext.add(key)
            external_callers.append(
                {
                    "caller_path": dep_path,
                    "caller_label": dep_label,
                    "rel": dep.get("rel"),
                    "uses_symbol": item.get("label"),
                    "uses_path": item.get("path"),
                }
            )

    dead_in_scope = [
        item for item in (dead_code(graph).get("dead") or []) if str(item.get("path") or "") in changed_set
    ]
    shortcuts_in_scope = _shortcuts_in_graph(graph, paths=changed_set) if changed_set else []
    compact_affected = [
        {
            "path": item.get("path"),
            "label": item.get("label"),
            "risk": item.get("risk"),
            "dependent_count": len(item.get("dependents") or []),
        }
        for item in (impact_report.get("affected") or [])[:30]
    ]
    return {
        "project": PROJECT_NAME,
        "vendor": VENDOR,
        "mode": execution_mode(root)["mode"],
        "source": source,
        "changed": changed,
        "affected_count": impact_report.get("count", 0),
        "affected": compact_affected,
        "external_callers_total": len(external_callers),
        "external_callers": external_callers[:30],
        "dead_in_scope": dead_in_scope[:25],
        "shortcuts_in_scope": shortcuts_in_scope[:25],
        "checklist": REVIEW_ORDER,
        "never_cut": NEVER_CUT,
    }


def _duplicate_symbols(graph: dict[str, Any]) -> list[dict[str, Any]]:
    by_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for node in graph.get("nodes") or []:
        if node.get("kind") not in {"function", "method", "class"}:
            continue
        path = str(node.get("path") or "").replace("\\", "/")
        if path.startswith("Skills/"):
            continue
        name = str(node.get("label") or "")
        if not name or name.startswith(("__", "test_")) or name in DUPLICATE_SKIP:
            continue
        by_name[name].append({"path": path, "line": int(node.get("line") or 1), "kind": node.get("kind")})
    duplicates: list[dict[str, Any]] = []
    for name, locs in sorted(by_name.items()):
        distinct_files = {loc["path"] for loc in locs}
        if len(distinct_files) >= 2:
            duplicates.append({"name": name, "count": len(locs), "locations": locs[:10]})
    duplicates.sort(key=lambda item: (-item["count"], item["name"]))
    return duplicates[:20]


def _oversized_symbols(graph: dict[str, Any], min_lines: int = OVERSIZED_MIN_LINES) -> list[dict[str, Any]]:
    large: list[dict[str, Any]] = []
    for node in graph.get("nodes") or []:
        if node.get("kind") not in {"function", "method"}:
            continue
        path = str(node.get("path") or "").replace("\\", "/")
        if path.startswith("Skills/"):
            continue
        start = int(node.get("line") or 0)
        end = int(node.get("end_line") or start)
        span = end - start + 1
        if start > 0 and span >= min_lines:
            large.append(
                {
                    "label": node.get("label"),
                    "kind": node.get("kind"),
                    "path": path,
                    "line": start,
                    "end_line": end,
                    "lines": span,
                }
            )
    large.sort(key=lambda item: (-item["lines"], item["path"], item["line"]))
    return large[:15]


def audit_context(root: Path, graph: dict[str, Any]) -> dict[str, Any]:
    arch = architecture(graph)
    route_data = routes(graph)
    dead_data = dead_code(graph)
    debt_data = debt_ledger(root, graph)
    duplicates = _duplicate_symbols(graph)
    oversized = _oversized_symbols(graph)
    return {
        "project": PROJECT_NAME,
        "vendor": VENDOR,
        "mode": execution_mode(root)["mode"],
        "architecture": arch,
        "routes": route_data,
        "dead_code": dead_data,
        "debt": debt_data,
        "duplicate_symbols": duplicates,
        "oversized_symbols": oversized,
        "checklist": REVIEW_ORDER,
        "never_cut": NEVER_CUT,
    }
