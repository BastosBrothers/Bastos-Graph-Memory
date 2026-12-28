"""Recorrido de archivos rastreables del proyecto."""

from __future__ import annotations

from pathlib import Path

from grafo.documents import DOC_EXT, IGNORED_COMPLEX_EXT
from grafo.hashes import file_sha256
from grafo.ignore import is_ignored, load_patterns
from grafo.paths import posix_rel
from grafo.security import is_sensitive_path

TEXT_EXT = {
    ".md",
    ".markdown",
    ".txt",
    ".json",
    ".html",
    ".htm",
    ".css",
    ".scss",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".py",
    ".yml",
    ".yaml",
    ".toml",
    ".ini",
    ".cfg",
    ".xml",
    ".svg",
    ".csv",
    ".rst",
}
PDF_EXT = {".pdf"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac"}
SKIP_EXT = {
    ".pyc",
    ".pyo",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".zip",
    ".7z",
    ".rar",
    ".gz",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
    ".eot",
    ".ico",
    ".map",
    ".bin",
    ".wasm",
} | IGNORED_COMPLEX_EXT


def classify(path: Path) -> str | None:
    ext = path.suffix.lower()
    if ext in SKIP_EXT:
        return None
    if ext in PDF_EXT:
        return "pdf"
    if ext in DOC_EXT:
        return "doc"
    if ext in IMAGE_EXT:
        return "image"
    if ext in VIDEO_EXT:
        return "video"
    if ext in AUDIO_EXT:
        return "audio"
    if ext in TEXT_EXT or ext == "":
        return "text"
    if path.stat().st_size <= 1_500_000:
        return "text"
    return None


def iter_files(root: Path) -> list[Path]:
    patterns = load_patterns(root)
    found: list[Path] = []

    def walk(directory: Path) -> None:
        try:
            entries = list(directory.iterdir())
        except OSError:
            return
        for entry in sorted(entries, key=lambda item: item.name.lower()):
            if entry.is_dir():
                if is_ignored(root, entry, patterns, is_dir=True):
                    continue
                walk(entry)
                continue
            if not entry.is_file():
                continue
            if is_ignored(root, entry, patterns, is_dir=False):
                continue
            if is_sensitive_path(entry):
                continue
            if classify(entry) is None:
                continue
            found.append(entry)

    walk(root)
    return found


def snapshot(root: Path) -> dict[str, dict[str, object]]:
    files: dict[str, dict[str, object]] = {}
    for path in iter_files(root):
        kind = classify(path)
        if kind is None:
            continue
        rel = posix_rel(root, path)
        stat = path.stat()
        files[rel] = {
            "sha256": file_sha256(path),
            "size": stat.st_size,
            "kind": kind,
        }
    return files
