"""Máquina de estados determinista en disco y revisión congelada por riesgo — Bastos Graph Memory (BastosBrothers.sa)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from grafo import __author__, __project__
from grafo.hashes import file_sha256
from grafo.paths import workflow_path
from grafo.store import ensure_out_dir, save_json

STATES = ("Idle", "Working", "Checking", "Ready", "NeedsDecision")
RISK_TIERS = ("low", "medium", "high")
SCOPES = ("inline", "large")

NEXT_VALID: dict[str, list[str]] = {
    "Idle": ["start"],
    "Working": ["freeze", "needs_decision", "reset"],
    "Checking": ["complete", "needs_decision", "freeze", "reset"],
    "Ready": ["start", "reset"],
    "NeedsDecision": ["start", "freeze", "complete", "reset"],
}

RISK_PROFILE: dict[str, dict[str, Any]] = {
    "low": {
        "depth": "structural",
        "lenses": [],
        "independent_verifier": False,
        "delegation": "inline (sin subagentes)",
    },
    "medium": {
        "depth": "focused",
        "lenses": ["Risk"],
        "independent_verifier": False,
        "delegation": "inline salvo exploración >3 lotes/10k tokens",
    },
    "high": {
        "depth": "full_4r",
        "lenses": ["Risk", "Resilience", "Readability", "Reliability"],
        "independent_verifier": True,
        "delegation": "verificador independiente recomendado antes de cerrar",
    },
}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _default_state() -> dict[str, Any]:
    return {
        "project": __project__,
        "vendor": __author__,
        "state": "Idle",
        "task": "",
        "risk": "low",
        "scope": "inline",
        "spec_file": "",
        "review_profile": RISK_PROFILE["low"],
        "frozen": {},
        "note": "",
        "updated_at": "",
    }


def load_workflow(root: Path) -> dict[str, Any]:
    path = workflow_path(root)
    if not path.is_file():
        return _default_state()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("state") in STATES:
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return _default_state()


def _save_workflow(root: Path, data: dict[str, Any]) -> None:
    ensure_out_dir(root)
    data["project"] = __project__
    data["vendor"] = __author__
    data["updated_at"] = _now()
    save_json(workflow_path(root), data)


def flow_status(root: Path) -> dict[str, Any]:
    data = load_workflow(root)
    state = str(data.get("state") or "Idle")
    drift: list[str] = []
    frozen = data.get("frozen") or {}
    for rel, expected_sha in frozen.items():
        candidate = root / rel
        if not candidate.is_file() or file_sha256(candidate) != expected_sha:
            drift.append(rel)
    return {
        **data,
        "next_valid": NEXT_VALID.get(state, ["reset"]),
        "drift_files": drift,
        "candidate_intact": not drift,
    }


def flow_start(
    root: Path,
    task: str,
    *,
    risk: str = "low",
    scope: str = "inline",
    spec_file: str = "",
) -> dict[str, Any]:
    clean_task = " ".join(task.strip().split())[:240]
    if not clean_task:
        raise ValueError("La descripción de la tarea no puede estar vacía.")
    norm_risk = risk.strip().lower()
    if norm_risk not in RISK_TIERS:
        raise ValueError(f"risk inválido: {risk!r}. Usa: {', '.join(RISK_TIERS)}")
    norm_scope = scope.strip().lower()
    if norm_scope not in SCOPES:
        raise ValueError(f"scope inválido: {scope!r}. Usa: {', '.join(SCOPES)}")
    data = _default_state()
    data.update(
        {
            "state": "Working",
            "task": clean_task,
            "risk": norm_risk,
            "scope": norm_scope,
            "spec_file": spec_file.strip().replace("\\", "/"),
            "review_profile": RISK_PROFILE[norm_risk],
        }
    )
    _save_workflow(root, data)
    return flow_status(root)


def flow_freeze(root: Path, files: list[str]) -> dict[str, Any]:
    data = load_workflow(root)
    if data["state"] not in {"Working", "Checking", "NeedsDecision"}:
        raise ValueError(f"No se puede congelar desde el estado {data['state']}. Ejecuta primero flow start.")
    frozen: dict[str, str] = {}
    root_res = root.resolve()
    for raw in files:
        item = raw.strip()
        if not item:
            continue
        p = Path(item)
        if not p.is_absolute():
            p = root_res / p
        p = p.resolve()
        if not p.is_file():
            raise ValueError(f"Archivo a congelar no existe: {item}")
        try:
            rel = p.relative_to(root_res).as_posix()
        except ValueError:
            rel = item.replace("\\", "/")
        frozen[rel] = file_sha256(p)
    if not frozen:
        raise ValueError("Indica al menos un archivo para congelar antes de revisar.")
    data["state"] = "Checking"
    data["frozen"] = frozen
    _save_workflow(root, data)
    return flow_status(root)


def flow_complete(root: Path, *, outcome: str = "ready", note: str = "") -> dict[str, Any]:
    data = load_workflow(root)
    norm = outcome.strip().lower()
    if norm not in {"ready", "needs_decision"}:
        raise ValueError("outcome debe ser 'ready' o 'needs_decision'.")
    if norm == "ready":
        status = flow_status(root)
        if data["state"] != "Checking":
            raise ValueError(f"Para cerrar en Ready debes pasar primero por Checking (estado actual: {data['state']}).")
        if status["drift_files"]:
            raise ValueError(
                "El candidato congelado cambió en disco tras congelarse: "
                + ", ".join(status["drift_files"])
                + ". Vuelve a congelar y revisar."
            )
        data["state"] = "Ready"
    else:
        data["state"] = "NeedsDecision"
    data["note"] = " ".join(note.strip().split())[:240]
    _save_workflow(root, data)
    return flow_status(root)


def flow_reset(root: Path) -> dict[str, Any]:
    data = _default_state()
    _save_workflow(root, data)
    return flow_status(root)
