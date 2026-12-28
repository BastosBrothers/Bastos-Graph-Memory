"""Diagnóstico de salud de solo lectura — Bastos Graph Memory (BastosBrothers.sa)."""

from __future__ import annotations

import json
import shutil
import stat
import sys
from pathlib import Path
from typing import Any

from grafo import __author__, __project__, __version__
from grafo.install import (
    AGENT_FILES,
    BACKUP_FILENAME,
    CURSOR_RULES_CONTENT,
    EXTRA_AGENT_RULES,
)
from grafo.memory import recall
from grafo.paths import graph_path, manifest_path
from grafo.workflow import flow_status


def _check_json_file(path: Path, required_key: str) -> tuple[bool, str]:
    if not path.is_file():
        return False, "ausente"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return False, f"JSON inválido ({exc})"
    if not isinstance(data, dict) or required_key not in data:
        return False, f"falta clave '{required_key}'"
    return True, "ok"


def run_doctor(root: Path) -> dict[str, Any]:
    target = root.resolve()
    checks: list[dict[str, Any]] = []
    issues: list[str] = []
    warnings: list[str] = []

    py_ok = sys.version_info >= (3, 12)
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    checks.append({"name": "python", "ok": py_ok, "detail": py_ver})
    if not py_ok:
        issues.append(f"Python {py_ver} es menor que 3.12 (requerido).")

    missing_agent_files = [rel for rel in AGENT_FILES if not (target / rel).is_file()]
    missing_cursor = [
        f".cursor/rules/{name}"
        for name in CURSOR_RULES_CONTENT
        if not (target / ".cursor" / "rules" / name).is_file()
    ]
    missing_extra = [rel for rel in EXTRA_AGENT_RULES if not (target / rel).is_file()]
    all_missing_rules = missing_agent_files + missing_cursor
    checks.append(
        {
            "name": "rules",
            "ok": not all_missing_rules,
            "detail": "íntegras" if not all_missing_rules else f"faltan: {', '.join(all_missing_rules)}",
        }
    )
    if all_missing_rules:
        issues.append("Faltan reglas obligatorias; ejecuta `py -3 -m grafo restore-rules`.")
    if missing_extra:
        warnings.append("Adaptadores opcionales ausentes: " + ", ".join(missing_extra))

    backup = target / BACKUP_FILENAME
    backup_exists = backup.is_file()
    backup_ro = bool(backup_exists and not (backup.stat().st_mode & stat.S_IWRITE))
    checks.append(
        {
            "name": "rules_backup",
            "ok": backup_exists,
            "detail": "solo lectura" if backup_ro else ("presente (escribible)" if backup_exists else "ausente"),
        }
    )
    if not backup_exists:
        issues.append(f"Falta el respaldo {BACKUP_FILENAME}; ejecuta `py -3 -m grafo restore-rules`.")
    elif not backup_ro:
        warnings.append(f"{BACKUP_FILENAME} no tiene atributo de solo lectura.")

    mcp_bad: list[str] = []
    for rel, key in (
        (".mcp.json", "mcpServers"),
        (".cursor/mcp.json", "mcpServers"),
        (".vscode/mcp.json", "servers"),
    ):
        ok, msg = _check_json_file(target / rel, key)
        if not ok:
            mcp_bad.append(f"{rel}: {msg}")
    checks.append({"name": "mcp_configs", "ok": not mcp_bad, "detail": "ok" if not mcp_bad else "; ".join(mcp_bad)})
    if mcp_bad:
        warnings.append("Configs MCP incompletas: " + "; ".join(mcp_bad))

    deny_ok, deny_msg = _check_json_file(target / ".claude" / "settings.json", "permissions")
    checks.append({"name": "security_denylist", "ok": deny_ok, "detail": deny_msg})
    if not deny_ok:
        warnings.append("Deny-list .claude/settings.json no configurada aún.")

    opt_tools = {}
    for mod in ("pypdf", "PIL"):
        try:
            __import__(mod)
            opt_tools[mod] = True
        except ImportError:
            opt_tools[mod] = False
    opt_tools["tesseract"] = bool(shutil.which("tesseract"))
    checks.append({"name": "optional_extractors", "ok": True, "detail": opt_tools})

    g_ready = graph_path(target).is_file() and manifest_path(target).is_file()
    checks.append({"name": "graph_index", "ok": True, "detail": "listo" if g_ready else "pendiente de build"})

    mem = recall(target, limit=1)
    wf = flow_status(target)
    checks.append({"name": "memory_store", "ok": True, "detail": f"{mem['total']} decisiones"})
    checks.append({"name": "workflow_state", "ok": wf["candidate_intact"], "detail": wf["state"]})
    if not wf["candidate_intact"]:
        warnings.append("Candidato congelado con drift en disco: " + ", ".join(wf["drift_files"]))

    return {
        "project": __project__,
        "vendor": __author__,
        "version": __version__,
        "root": str(target),
        "healthy": not issues,
        "checks": checks,
        "issues": issues,
        "warnings": warnings,
    }
