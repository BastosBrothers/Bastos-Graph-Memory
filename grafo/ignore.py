"""Reglas de exclusión: .gitignore y grafo/.grafoignore."""

from __future__ import annotations

import fnmatch
from pathlib import Path

from grafo.paths import PACKAGE_DIR

DEFAULT_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "dist",
    "build",
    ".next",
    ".nuxt",
    ".venv",
    "venv",
    "__pycache__",
    "grafo-out",
}


def _read_patterns(path: Path) -> list[str]:
    if not path.is_file():
        return []
    lines: list[str] = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        lines.append(line)
    return lines


def load_patterns(root: Path) -> list[str]:
    patterns = _read_patterns(PACKAGE_DIR / ".grafoignore")
    patterns.extend(_read_patterns(root / ".gitignore"))
    patterns.extend(_read_patterns(root / "grafo" / ".grafoignore"))
    return patterns


def _match_pattern(rel: str, name: str, pattern: str, is_dir: bool) -> bool:
    negated = pattern.startswith("!")
    if negated:
        pattern = pattern[1:]
    directory_only = pattern.endswith("/")
    if directory_only:
        pattern = pattern[:-1]
        if not is_dir and "/" not in rel:
            return False
    pattern = pattern.lstrip("/")
    candidates = {rel, name, rel.replace("\\", "/")}
    matched = False
    for item in candidates:
        if fnmatch.fnmatch(item, pattern) or fnmatch.fnmatch(item, f"**/{pattern}"):
            matched = True
            break
        if directory_only and (item == pattern or item.startswith(pattern + "/")):
            matched = True
            break
    if not matched:
        return False
    return not negated


def is_ignored(root: Path, path: Path, patterns: list[str], is_dir: bool) -> bool:
    try:
        rel = path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return True
    name = path.name
    if is_dir and name in DEFAULT_DIRS:
        return True
    if name in {".DS_Store", "Thumbs.db"}:
        return True
    ignored = False
    for pattern in patterns:
        negated = pattern.startswith("!")
        if _match_pattern(rel, name, pattern, is_dir):
            ignored = not negated
        elif negated and _match_pattern(rel, name, pattern[1:], is_dir):
            ignored = False
    return ignored
