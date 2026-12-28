"""Rutas del proyecto y del grafo generado."""

from __future__ import annotations

import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent


def find_root(start: Path | None = None) -> Path:
    env = os.environ.get("GRAFO_ROOT")
    if env:
        return Path(env).resolve()
    current = (start or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / "grafo" / "__init__.py").is_file():
            return candidate
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists():
            return candidate
    return current


def out_dir(root: Path) -> Path:
    return root / "grafo" / "out"


def graph_path(root: Path) -> Path:
    return out_dir(root) / "graph.json"


def manifest_path(root: Path) -> Path:
    return out_dir(root) / "manifest.json"


def lock_path(root: Path) -> Path:
    return out_dir(root) / "build.lock"


def semantic_dir(root: Path) -> Path:
    return out_dir(root) / "semantic"


def docmeta_dir(root: Path) -> Path:
    return out_dir(root) / "docmeta"


def memory_path(root: Path) -> Path:
    return out_dir(root) / "memory.json"


def workflow_path(root: Path) -> Path:
    return out_dir(root) / "workflow.json"


def backups_dir(root: Path) -> Path:
    return out_dir(root) / "backups"


def mode_path(root: Path) -> Path:
    return out_dir(root) / "mode.json"


def posix_rel(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()
