"""Aplicación de escritorio local de Bastos Graph Memory — BastosBrothers.sa."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from grafo import __author__, __project__, __version__
from grafo.analysis import architecture
from grafo.install import (
    AGENT_FILES,
    BACKUP_FILENAME,
    CURSOR_RULES_CONTENT,
    install_into,
    restore_rules,
)
from grafo.paths import PACKAGE_DIR, graph_path
from grafo.policy import debt_ledger
from grafo.refresh import ensure_fresh, refresh
from grafo.store import load_graph, load_manifest, save_json
from grafo.updater import read_installed_meta, run_update

REGISTRY_ENV = "BGM_PROJECTS_FILE"
DEFAULT_MAX_NODES = 320
MAX_BODY_BYTES = 1_000_000


def registry_path() -> Path:
    custom = os.environ.get(REGISTRY_ENV)
    if custom:
        return Path(custom).expanduser().resolve()
    return (Path.home() / ".bastos-graph-memory" / "projects.json").resolve()


def load_registered_paths(reg_path: Path | None = None) -> list[str]:
    path = reg_path or registry_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    raw = data.get("projects") if isinstance(data, dict) else []
    if not isinstance(raw, list):
        return []
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in raw:
        text = str(item or "").strip()
        if not text:
            continue
        key = os.path.normcase(os.path.normpath(text))
        if key not in seen:
            seen.add(key)
            cleaned.append(text)
    return cleaned


def save_registered_paths(paths: list[str], reg_path: Path | None = None) -> None:
    target = reg_path or registry_path()
    save_json(
        target,
        {
            "project": __project__,
            "vendor": __author__,
            "projects": paths,
        },
    )


def register_project(folder: Path, reg_path: Path | None = None) -> list[str]:
    resolved = folder.expanduser().resolve()
    if not resolved.is_dir():
        raise ValueError(f"La carpeta no existe: {resolved}")
    current = load_registered_paths(reg_path)
    key = os.path.normcase(str(resolved))
    if all(os.path.normcase(item) != key for item in current):
        current.append(str(resolved))
        save_registered_paths(current, reg_path)
    return current


def unregister_project(folder: str, reg_path: Path | None = None) -> list[str]:
    target_key = os.path.normcase(os.path.normpath(folder.strip()))
    current = load_registered_paths(reg_path)
    updated = [item for item in current if os.path.normcase(os.path.normpath(item)) != target_key]
    save_registered_paths(updated, reg_path)
    return updated


def inspect_project(folder: Path, source_root: Path | None = None) -> dict[str, Any]:
    resolved = folder.expanduser().resolve()
    exists = resolved.is_dir()
    if not exists:
        return {
            "name": resolved.name or str(resolved),
            "path": str(resolved),
            "exists": False,
            "installed": False,
            "is_source": False,
            "rules_ok": False,
            "missing_rules": [],
            "backup_ok": False,
            "graph_ready": False,
            "file_count": 0,
            "node_count": 0,
            "edge_count": 0,
            "version": "",
            "commit": "",
        }
    installed = (resolved / "grafo" / "__init__.py").is_file()
    missing_rules: list[str] = []
    for rel in AGENT_FILES:
        if not (resolved / rel).is_file():
            missing_rules.append(rel)
    for name in CURSOR_RULES_CONTENT:
        if not (resolved / ".cursor" / "rules" / name).is_file():
            missing_rules.append(f".cursor/rules/{name}")
    backup_ok = (resolved / BACKUP_FILENAME).is_file()
    rules_ok = installed and not missing_rules and backup_ok
    g_path = graph_path(resolved)
    graph_ready = g_path.is_file()
    file_count = 0
    node_count = 0
    edge_count = 0
    if graph_ready:
        manifest = load_manifest(resolved)
        graph = load_graph(resolved)
        file_count = len(manifest.get("files") or {})
        node_count = len(graph.get("nodes") or {})
        edge_count = len(graph.get("edges") or {})
    meta = read_installed_meta(resolved) if installed else {}
    is_source = source_root is not None and resolved == source_root.resolve()
    return {
        "name": resolved.name or str(resolved),
        "path": str(resolved),
        "exists": True,
        "installed": installed,
        "is_source": is_source,
        "rules_ok": rules_ok,
        "missing_rules": missing_rules,
        "backup_ok": backup_ok,
        "graph_ready": graph_ready,
        "file_count": file_count,
        "node_count": node_count,
        "edge_count": edge_count,
        "version": str(meta.get("version") or ""),
        "commit": str(meta.get("commit") or "")[:7],
    }


def graph_payload(
    folder: Path,
    *,
    max_nodes: int = DEFAULT_MAX_NODES,
    kinds: set[str] | None = None,
    query: str = "",
    auto_refresh: bool = True,
) -> dict[str, Any]:
    resolved = folder.expanduser().resolve()
    if not resolved.is_dir():
        raise ValueError(f"La carpeta no existe: {resolved}")
    if not (resolved / "grafo" / "__init__.py").is_file():
        raise ValueError("Bastos Graph Memory aún no está instalado en esta carpeta. Instálalo primero.")
    if auto_refresh:
        ensure_fresh(resolved)
    graph = load_graph(resolved)
    all_nodes = graph.get("nodes") or []
    all_edges = graph.get("edges") or []

    # Calcular grado de conexión para priorizar nodos relevantes si se recorta la vista.
    degree: dict[str, int] = {}
    for edge in all_edges:
        src = str(edge.get("source") or "")
        dst = str(edge.get("target") or "")
        degree[src] = degree.get(src, 0) + 1
        degree[dst] = degree.get(dst, 0) + 1

    needle = query.strip().lower()
    allowed_kinds = kinds or {"file", "function", "class", "method", "route", "shortcut", "skill", "rule"}
    filtered: list[dict[str, Any]] = []
    for node in all_nodes:
        kind = str(node.get("kind") or "")
        if kind not in allowed_kinds:
            continue
        if needle:
            hay = f"{node.get('label', '')} {node.get('path', '')} {kind}".lower()
            if needle not in hay:
                continue
        filtered.append(node)

    priority = {"file": 0, "route": 1, "shortcut": 2, "class": 3, "function": 4, "method": 5}
    filtered.sort(
        key=lambda n: (
            priority.get(str(n.get("kind") or ""), 6),
            -degree.get(str(n.get("id") or ""), 0),
            str(n.get("path") or ""),
            int(n.get("line") or 0),
        )
    )
    cap = max(20, min(int(max_nodes), 800))
    truncated = max(0, len(filtered) - cap)
    shown_nodes = filtered[:cap]
    shown_ids = {str(node["id"]) for node in shown_nodes}

    compact_nodes = [
        {
            "id": str(node.get("id") or ""),
            "kind": str(node.get("kind") or ""),
            "label": str(node.get("label") or ""),
            "path": str(node.get("path") or ""),
            "line": int(node.get("line") or 1),
            "degree": degree.get(str(node.get("id") or ""), 0),
            "ceiling": str(node.get("ceiling") or ""),
            "upgrade": str(node.get("upgrade") or ""),
            "no_trigger": bool(node.get("no_trigger")),
        }
        for node in shown_nodes
    ]
    compact_edges = [
        {
            "source": str(edge.get("source") or ""),
            "target": str(edge.get("target") or ""),
            "rel": str(edge.get("rel") or ""),
        }
        for edge in all_edges
        if str(edge.get("source") or "") in shown_ids and str(edge.get("target") or "") in shown_ids
    ][:2000]

    kind_counts: dict[str, int] = {}
    for node in all_nodes:
        k = str(node.get("kind") or "otro")
        kind_counts[k] = kind_counts.get(k, 0) + 1

    return {
        "project": __project__,
        "vendor": __author__,
        "path": str(resolved),
        "name": resolved.name or str(resolved),
        "nodes": compact_nodes,
        "edges": compact_edges,
        "truncated_nodes": truncated,
        "stats": {
            "total_nodes": len(all_nodes),
            "total_edges": len(all_edges),
            "shown_nodes": len(compact_nodes),
            "shown_edges": len(compact_edges),
            "by_kind": kind_counts,
        },
        "architecture": architecture(graph),
        "debt": debt_ledger(resolved, graph),
    }


def pick_folder_dialog() -> str | None:
    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception:
        return None
    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
    except Exception:
        pass
    selected = filedialog.askdirectory(title=f"{__project__} ({__author__}) — Selecciona una carpeta")
    root.destroy()
    return str(Path(selected).resolve()) if selected else None


def _load_ui_html(token: str) -> bytes:
    ui_path = PACKAGE_DIR / "desktop_ui.html"
    html = ui_path.read_text(encoding="utf-8")
    html = html.replace("__BGM_TOKEN__", token).replace("__BGM_VERSION__", __version__)
    return html.encode("utf-8")


def create_desktop_server(
    source_root: Path,
    *,
    port: int = 0,
    reg_path: Path | None = None,
) -> tuple[ThreadingHTTPServer, str]:
    src = source_root.resolve()
    token = secrets.token_urlsafe(24)
    html_bytes = _load_ui_html(token)
    if src.is_dir():
        register_project(src, reg_path)

    class DesktopHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or "0")
            if length < 0 or length > MAX_BODY_BYTES:
                raise ValueError("Cuerpo de petición demasiado grande.")
            if length == 0:
                return {}
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("El cuerpo JSON debe ser un objeto.")
            return data

        def _require_token(self) -> bool:
            received = self.headers.get("X-BGM-Token") or ""
            if secrets.compare_digest(received, token):
                return True
            self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "Token de sesión inválido."})
            return False

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path in {"/", "/index.html"}:
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(html_bytes)
                return
            try:
                if parsed.path == "/api/projects":
                    paths = load_registered_paths(reg_path)
                    items = [inspect_project(Path(p), source_root=src) for p in paths]
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "project": __project__,
                            "vendor": __author__,
                            "source_root": str(src),
                            "projects": items,
                        },
                    )
                    return
                if parsed.path == "/api/graph":
                    qs = parse_qs(parsed.query)
                    raw_path = (qs.get("path") or [""])[0].strip()
                    if not raw_path:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Falta parámetro path."})
                        return
                    max_nodes = int((qs.get("max_nodes") or [str(DEFAULT_MAX_NODES)])[0])
                    raw_kinds = (qs.get("kinds") or [""])[0].strip()
                    kinds = {k.strip() for k in raw_kinds.split(",") if k.strip()} if raw_kinds else None
                    query = (qs.get("q") or [""])[0]
                    payload = graph_payload(Path(raw_path), max_nodes=max_nodes, kinds=kinds, query=query)
                    payload["ok"] = True
                    self._send_json(HTTPStatus.OK, payload)
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Ruta no encontrada."})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})

        def do_POST(self) -> None:
            if not self._require_token():
                return
            parsed = urlparse(self.path)
            try:
                body = self._read_json()
                if parsed.path == "/api/pick-folder":
                    chosen = pick_folder_dialog()
                    if chosen:
                        register_project(Path(chosen), reg_path)
                    self._send_json(HTTPStatus.OK, {"ok": True, "path": chosen})
                    return
                if parsed.path == "/api/projects/add":
                    raw = str(body.get("path") or "").strip()
                    if not raw:
                        raise ValueError("Indica la ruta de una carpeta.")
                    target = Path(raw).expanduser().resolve()
                    register_project(target, reg_path)
                    self._send_json(HTTPStatus.OK, {"ok": True, "item": inspect_project(target, source_root=src)})
                    return
                if parsed.path == "/api/projects/remove":
                    raw = str(body.get("path") or "").strip()
                    unregister_project(raw, reg_path)
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return
                if parsed.path == "/api/projects/install":
                    raw = str(body.get("path") or "").strip()
                    target = Path(raw).expanduser().resolve()
                    register_project(target, reg_path)
                    if target == src:
                        result = restore_rules(target)
                        refresh(target, semantic=False, force=True)
                    else:
                        result = install_into(src, target, build_index=True)
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "result": result,
                            "item": inspect_project(target, source_root=src),
                        },
                    )
                    return
                if parsed.path == "/api/projects/restore-rules":
                    target = Path(str(body.get("path") or "")).expanduser().resolve()
                    result = restore_rules(target)
                    self._send_json(
                        HTTPStatus.OK,
                        {"ok": True, "result": result, "item": inspect_project(target, source_root=src)},
                    )
                    return
                if parsed.path == "/api/projects/rebuild":
                    target = Path(str(body.get("path") or "")).expanduser().resolve()
                    result = refresh(target, semantic=False, force=True)
                    self._send_json(
                        HTTPStatus.OK,
                        {"ok": True, "result": result, "item": inspect_project(target, source_root=src)},
                    )
                    return
                if parsed.path == "/api/projects/update":
                    target = Path(str(body.get("path") or "")).expanduser().resolve()
                    check_only = bool(body.get("check_only", False))
                    result = run_update(target, check_only=check_only)
                    self._send_json(
                        HTTPStatus.OK,
                        {"ok": True, "result": result, "item": inspect_project(target, source_root=src)},
                    )
                    return
                if parsed.path == "/api/shutdown":
                    self._send_json(HTTPStatus.OK, {"ok": True, "closing": True})
                    threading.Thread(target=self.server.shutdown, daemon=True).start()
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Ruta no encontrada."})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})

    server = ThreadingHTTPServer(("127.0.0.1", port), DesktopHandler)
    return server, token


def _find_app_browser() -> str | None:
    if os.name == "nt":
        candidates = (
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        )
        for path in candidates:
            if Path(path).is_file():
                return path
    for cmd in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
        found = shutil.which(cmd)
        if found:
            return found
    return None


def _open_desktop_window(url: str) -> str:
    browser = _find_app_browser()
    if browser:
        try:
            subprocess.Popen(
                [browser, f"--app={url}", "--window-size=1360,860"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return "app-window"
        except OSError:
            pass
    webbrowser.open(url)
    return "browser"


def launch_desktop(source_root: Path, *, port: int = 0, open_window: bool = True) -> int:
    server, _token = create_desktop_server(source_root, port=port)
    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/"
    mode = _open_desktop_window(url) if open_window else "headless"
    print(f"{__project__} ({__author__}) Desktop activo en {url} [{mode}] — Ctrl+C para salir.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
