"""Persistencia del manifiesto y del grafo."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from grafo.paths import graph_path, manifest_path, out_dir

GRAPH_VERSION = 4


def empty_graph() -> dict[str, Any]:
    return {"version": GRAPH_VERSION, "nodes": [], "edges": []}


def empty_manifest() -> dict[str, Any]:
    return {
        "version": GRAPH_VERSION,
        "semantic_enabled": False,
        "files": {},
    }


def _read_json(path: Path, fallback: dict[str, Any]) -> dict[str, Any]:
    if not path.is_file():
        return fallback
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return fallback
    if not isinstance(data, dict):
        return fallback
    return data


def load_graph(root: Path) -> dict[str, Any]:
    data = _read_json(graph_path(root), empty_graph())
    data.setdefault("nodes", [])
    data.setdefault("edges", [])
    data.setdefault("version", GRAPH_VERSION)
    return data


def load_manifest(root: Path) -> dict[str, Any]:
    data = _read_json(manifest_path(root), empty_manifest())
    data.setdefault("files", {})
    data.setdefault("semantic_enabled", False)
    data.setdefault("version", GRAPH_VERSION)
    return data


def save_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def ensure_out_dir(root: Path) -> Path:
    target = out_dir(root)
    target.mkdir(parents=True, exist_ok=True)
    gitignore = target / ".gitignore"
    if not gitignore.exists():
        try:
            gitignore.write_text("*\n", encoding="utf-8")
        except OSError:
            pass
    return target


def save_state(root: Path, graph: dict[str, Any], manifest: dict[str, Any]) -> None:
    ensure_out_dir(root)
    save_json(graph_path(root), graph)
    save_json(manifest_path(root), manifest)
