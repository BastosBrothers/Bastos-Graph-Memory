"""Memoria persistente compacta de decisiones entre sesiones — Bastos Graph Memory (BastosBrothers.sa)."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from grafo import __author__, __project__
from grafo.paths import memory_path
from grafo.store import ensure_out_dir, save_json

MAX_TITLE_CHARS = 100
MAX_DECISION_CHARS = 280
MAX_ENTRIES = 200
VALID_KINDS = ("decision", "convention", "bugfix", "architecture", "constraint")
TOKEN_RE = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9_./:-]{2,}")


def _clip(text: str, limit: int) -> str:
    clean = " ".join(text.strip().split())
    if len(clean) <= limit:
        return clean
    return clean[: max(limit - 1, 1)].rstrip() + "…"


def _load_store(root: Path) -> dict[str, Any]:
    path = memory_path(root)
    if not path.is_file():
        return {"project": __project__, "vendor": __author__, "next_id": 1, "entries": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("entries"), list):
            data.setdefault("next_id", len(data["entries"]) + 1)
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"project": __project__, "vendor": __author__, "next_id": 1, "entries": []}


def _save_store(root: Path, data: dict[str, Any]) -> None:
    ensure_out_dir(root)
    data["project"] = __project__
    data["vendor"] = __author__
    save_json(memory_path(root), data)


def remember(
    root: Path,
    title: str,
    decision: str,
    *,
    kind: str = "decision",
    tags: list[str] | None = None,
    files: list[str] | None = None,
) -> dict[str, Any]:
    clean_title = _clip(title, MAX_TITLE_CHARS)
    clean_decision = _clip(decision, MAX_DECISION_CHARS)
    if not clean_title or not clean_decision:
        raise ValueError("title y decision no pueden estar vacíos.")
    norm_kind = kind.strip().lower()
    if norm_kind not in VALID_KINDS:
        raise ValueError(f"kind inválido: {kind!r}. Usa uno de: {', '.join(VALID_KINDS)}")

    clean_tags = sorted({t.strip().lower() for t in (tags or []) if t.strip()})[:8]
    clean_files = sorted({f.strip().replace("\\", "/") for f in (files or []) if f.strip()})[:8]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    store = _load_store(root)
    entries: list[dict[str, Any]] = store["entries"]
    key = clean_title.lower()
    existing = next((item for item in entries if str(item.get("title") or "").lower() == key), None)
    if existing is not None:
        existing.update(
            {
                "decision": clean_decision,
                "kind": norm_kind,
                "tags": clean_tags or existing.get("tags") or [],
                "files": clean_files or existing.get("files") or [],
                "updated_at": now,
            }
        )
        action = "updated"
        entry = existing
    else:
        entry_id = f"M{int(store.get('next_id') or 1):03d}"
        store["next_id"] = int(store.get("next_id") or 1) + 1
        entry = {
            "id": entry_id,
            "kind": norm_kind,
            "title": clean_title,
            "decision": clean_decision,
            "tags": clean_tags,
            "files": clean_files,
            "created_at": now,
            "updated_at": now,
        }
        entries.append(entry)
        if len(entries) > MAX_ENTRIES:
            del entries[: len(entries) - MAX_ENTRIES]
        action = "saved"

    _save_store(root, store)
    return {
        "project": __project__,
        "vendor": __author__,
        "action": action,
        "entry": entry,
        "total": len(entries),
    }


def recall(
    root: Path,
    query: str = "",
    *,
    limit: int = 6,
    kind: str | None = None,
) -> dict[str, Any]:
    store = _load_store(root)
    entries: list[dict[str, Any]] = store.get("entries") or []
    if kind:
        norm_kind = kind.strip().lower()
        entries = [e for e in entries if str(e.get("kind") or "").lower() == norm_kind]

    cap = max(1, min(int(limit), 20))
    tokens = [tok.lower() for tok in TOKEN_RE.findall(query)]
    if not tokens:
        recent = list(reversed(entries))[:cap]
        return {
            "project": __project__,
            "vendor": __author__,
            "query": query,
            "total": len(entries),
            "matches": recent,
        }

    scored: list[tuple[int, dict[str, Any]]] = []
    for entry in entries:
        title_l = str(entry.get("title") or "").lower()
        tags_l = " ".join(entry.get("tags") or []).lower()
        files_l = " ".join(entry.get("files") or []).lower()
        body_l = f"{title_l} {str(entry.get('decision') or '').lower()} {tags_l} {files_l}"
        score = 0
        for tok in tokens:
            if tok in body_l:
                score += 1
                if tok in title_l or tok in tags_l:
                    score += 2
                if tok in files_l:
                    score += 2
        if score > 0:
            scored.append((score, entry))
    scored.sort(key=lambda item: (-item[0], str(item[1].get("updated_at") or "")), reverse=False)
    matches = [item[1] for item in scored[:cap]]
    return {
        "project": __project__,
        "vendor": __author__,
        "query": query,
        "total": len(entries),
        "matches": matches,
    }


def forget(root: Path, identifier: str) -> dict[str, Any]:
    needle = identifier.strip().lower()
    if not needle:
        raise ValueError("Indica el ID (ej. M001) o título exacto a olvidar.")
    store = _load_store(root)
    entries: list[dict[str, Any]] = store.get("entries") or []
    kept = [
        e
        for e in entries
        if str(e.get("id") or "").lower() != needle and str(e.get("title") or "").lower() != needle
    ]
    removed = len(entries) - len(kept)
    if removed:
        store["entries"] = kept
        _save_store(root, store)
    return {
        "project": __project__,
        "vendor": __author__,
        "removed": removed,
        "total": len(kept),
    }
