"""Actualizador automático de Bastos Graph Memory — BastosBrothers.sa."""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from grafo import __author__, __project__, __version__
from grafo.install import AGENT_FILES, EXTRA_AGENT_RULES, restore_rules, write_readonly_backup
from grafo.security import snapshot_files

DEFAULT_REPO = "BastosBrothers/Bastos-Graph-Memory"
DEFAULT_BRANCH = "main"
VERSION_FILE = "version.json"
REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
BRANCH_RE = re.compile(r"^[A-Za-z0-9_./-]+$")


def _validate_repo(repo: str) -> str:
    clean = repo.strip()
    if not REPO_SLUG_RE.match(clean):
        raise ValueError(f"repositorio inválido: {repo!r} (usa el formato dueño/repositorio)")
    return clean


def _validate_branch(branch: str) -> str:
    clean = branch.strip()
    if not clean or ".." in clean or not BRANCH_RE.match(clean):
        raise ValueError(f"rama inválida: {branch!r}")
    return clean


def _version_path(root: Path) -> Path:
    return root / "grafo" / VERSION_FILE


def read_installed_meta(root: Path) -> dict[str, Any]:
    path = _version_path(root)
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {
        "project": __project__,
        "vendor": __author__,
        "version": __version__,
        "repo": DEFAULT_REPO,
        "branch": DEFAULT_BRANCH,
        "commit": "",
    }


def _http_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{__project__}/{__version__} ({__author__})",
    }
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token.strip()}"
    return headers


def fetch_latest_commit(repo: str = DEFAULT_REPO, branch: str = DEFAULT_BRANCH, timeout: int = 15) -> dict[str, Any]:
    clean_repo = _validate_repo(repo)
    clean_branch = _validate_branch(branch)
    url = f"https://api.github.com/repos/{clean_repo}/commits/{clean_branch}"
    req = urllib.request.Request(url, headers=_http_headers())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub respondió HTTP {exc.code} al consultar {clean_repo}@{clean_branch}") from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"No se pudo consultar {clean_repo}@{clean_branch}: {exc}") from exc
    sha = str(payload.get("sha") or "")
    commit_info = payload.get("commit") or {}
    message = str(commit_info.get("message") or "").splitlines()[0] if commit_info.get("message") else ""
    date = str(((commit_info.get("committer") or {}).get("date")) or "")
    if not sha:
        raise RuntimeError("Respuesta de GitHub sin SHA de commit.")
    return {
        "repo": clean_repo,
        "branch": clean_branch,
        "commit": sha,
        "short_commit": sha[:7],
        "date": date,
        "message": message,
    }


def download_archive(repo: str = DEFAULT_REPO, branch: str = DEFAULT_BRANCH, timeout: int = 30) -> bytes:
    clean_repo = _validate_repo(repo)
    clean_branch = _validate_branch(branch)
    url = f"https://codeload.github.com/{clean_repo}/zip/refs/heads/{clean_branch}"
    req = urllib.request.Request(url, headers=_http_headers())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub respondió HTTP {exc.code} al descargar el archivo de {clean_repo}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"No se pudo descargar {clean_repo}@{clean_branch}: {exc}") from exc


def _safe_extract_zip(archive_bytes: bytes, dest: Path) -> Path:
    dest_resolved = dest.resolve()
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as zf:
        for member in zf.infolist():
            member_path = (dest_resolved / member.filename).resolve()
            try:
                member_path.relative_to(dest_resolved)
            except ValueError as exc:
                raise RuntimeError(f"Ruta insegura en el archivo descargado: {member.filename}") from exc
            if member.is_dir():
                member_path.mkdir(parents=True, exist_ok=True)
            else:
                member_path.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member, "r") as src, member_path.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
    roots = [entry for entry in dest_resolved.iterdir() if entry.is_dir()]
    if len(roots) == 1 and (roots[0] / "grafo").is_dir():
        return roots[0]
    if (dest_resolved / "grafo").is_dir():
        return dest_resolved
    raise RuntimeError("El archivo descargado no contiene una carpeta grafo/ válida.")


def check_update(root: Path, repo: str | None = None, branch: str | None = None) -> dict[str, Any]:
    installed = read_installed_meta(root)
    use_repo = _validate_repo(repo or str(installed.get("repo") or DEFAULT_REPO))
    use_branch = _validate_branch(branch or str(installed.get("branch") or DEFAULT_BRANCH))
    remote = fetch_latest_commit(use_repo, use_branch)
    current_commit = str(installed.get("commit") or "")
    update_available = current_commit != remote["commit"]
    return {
        "project": __project__,
        "vendor": __author__,
        "repo": use_repo,
        "branch": use_branch,
        "installed_version": installed.get("version") or __version__,
        "installed_commit": current_commit or "desconocido",
        "latest_commit": remote["commit"],
        "latest_short": remote["short_commit"],
        "latest_date": remote["date"],
        "latest_message": remote["message"],
        "update_available": update_available,
    }


def apply_archive(
    root: Path,
    archive_bytes: bytes,
    *,
    repo: str = DEFAULT_REPO,
    branch: str = DEFAULT_BRANCH,
    commit: str = "",
) -> dict[str, Any]:
    target = root.resolve()
    snapshot = snapshot_files(
        target,
        [*AGENT_FILES, *EXTRA_AGENT_RULES, ".mcp.json", ".cursor/mcp.json", ".vscode/mcp.json", ".claude/settings.json"],
    )
    with tempfile.TemporaryDirectory() as tmp:
        extracted_root = _safe_extract_zip(archive_bytes, Path(tmp))
        src_grafo = extracted_root / "grafo"
        dst_grafo = target / "grafo"
        shutil.copytree(
            src_grafo,
            dst_grafo,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("out", "__pycache__", "*.pyc", "*.pyo", "tests"),
        )
        src_wf = extracted_root / ".github" / "workflows" / "bastos-graph-memory-update.yml"
        workflow_updated = False
        if src_wf.is_file():
            dst_wf = target / ".github" / "workflows" / "bastos-graph-memory-update.yml"
            dst_wf.parent.mkdir(parents=True, exist_ok=True)
            new_wf = src_wf.read_text(encoding="utf-8")
            if not dst_wf.is_file() or dst_wf.read_text(encoding="utf-8", errors="replace") != new_wf:
                dst_wf.write_text(new_wf, encoding="utf-8")
                workflow_updated = True

        src_rules = extracted_root / ".cursor" / "rules"
        if src_rules.is_dir():
            dst_rules = target / ".cursor" / "rules"
            dst_rules.mkdir(parents=True, exist_ok=True)
            for rule_file in src_rules.glob("*.mdc"):
                shutil.copy2(rule_file, dst_rules / rule_file.name)

    restored = restore_rules(target)
    write_readonly_backup(target, force=True)
    meta = {
        "project": __project__,
        "vendor": __author__,
        "version": __version__,
        "repo": _validate_repo(repo),
        "branch": _validate_branch(branch),
        "commit": commit,
    }
    _version_path(target).write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "project": __project__,
        "vendor": __author__,
        "updated": True,
        "snapshot": snapshot,
        "repo": meta["repo"],
        "branch": meta["branch"],
        "commit": commit,
        "workflow_updated": workflow_updated,
        "rules_restored": restored.get("restored") or [],
    }


def run_update(
    root: Path,
    *,
    check_only: bool = False,
    repo: str | None = None,
    branch: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    status = check_update(root, repo=repo, branch=branch)
    if check_only or (not status["update_available"] and not force):
        status["applied"] = False
        return status
    archive = download_archive(status["repo"], status["branch"])
    applied = apply_archive(
        root,
        archive,
        repo=status["repo"],
        branch=status["branch"],
        commit=status["latest_commit"],
    )
    status.update(applied)
    status["applied"] = True
    return status
