"""Lista de denegación de secretos y snapshots de respaldo — Bastos Graph Memory (BastosBrothers.sa)."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from grafo.paths import backups_dir
from grafo.store import ensure_out_dir

SAFE_ENV_NAMES = {".env.example", ".env.sample", ".env.template"}
DENIED_BASENAMES = {
    ".env",
    "id_rsa",
    "id_ed25519",
    "id_dsa",
    "id_ecdsa",
    "known_hosts",
    "authorized_keys",
    ".npmrc",
    ".pypirc",
    ".netrc",
    "credentials.json",
    "secrets.json",
    ".htpasswd",
}
DENIED_EXTENSIONS = {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".kdbx"}
DENIED_DIR_PARTS = {".ssh", ".aws", ".gnupg", ".kube"}

CLAUDE_DENY_RULES = [
    "Read(**/.env)",
    "Read(**/.env.*)",
    "Read(~/.ssh/**)",
    "Read(~/.aws/**)",
    "Read(**/*.pem)",
    "Read(**/*.key)",
    "Read(**/credentials.json)",
]


def sensitive_reason(path: Path | str) -> str:
    p = Path(path)
    name = p.name.lower()
    if name in SAFE_ENV_NAMES:
        return ""
    if name == ".env" or (name.startswith(".env.") and name not in SAFE_ENV_NAMES):
        return "archivo de variables de entorno/secretos (.env)"
    if name in DENIED_BASENAMES:
        return f"archivo sensible bloqueado ({p.name})"
    if name.startswith("service-account") and name.endswith(".json"):
        return "credencial de cuenta de servicio"
    if p.suffix.lower() in DENIED_EXTENSIONS:
        return f"llave o certificado privado ({p.suffix.lower()})"
    parts = {part.lower() for part in p.parts}
    blocked_dir = parts & DENIED_DIR_PARTS
    if blocked_dir:
        return f"directorio sensible bloqueado ({sorted(blocked_dir)[0]})"
    return ""


def is_sensitive_path(path: Path | str) -> bool:
    return bool(sensitive_reason(path))


def snapshot_files(root: Path, rel_paths: list[str]) -> str | None:
    src_root = root.resolve()
    existing = [rel for rel in rel_paths if (src_root / rel).is_file()]
    if not existing:
        return None
    ensure_out_dir(src_root)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    snap_dir = backups_dir(src_root) / stamp
    for rel in existing:
        src = src_root / rel
        dst = snap_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return snap_dir.relative_to(src_root).as_posix()


def merge_claude_denylist(root: Path, warnings: list[str]) -> bool:
    path = root / ".claude" / "settings.json"
    data: dict[str, Any] = {}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                warnings.append("Omitido .claude/settings.json: el JSON no es un objeto.")
                return False
            data = loaded
        except (OSError, json.JSONDecodeError) as exc:
            warnings.append(f"Omitido .claude/settings.json: JSON inválido ({exc}).")
            return False
    perms = data.setdefault("permissions", {})
    if not isinstance(perms, dict):
        warnings.append("Omitido .claude/settings.json: 'permissions' no es un objeto.")
        return False
    deny = perms.setdefault("deny", [])
    if not isinstance(deny, list):
        warnings.append("Omitido .claude/settings.json: 'permissions.deny' no es una lista.")
        return False
    changed = False
    for rule in CLAUDE_DENY_RULES:
        if rule not in deny:
            deny.append(rule)
            changed = True
    if not changed and path.is_file():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return True
