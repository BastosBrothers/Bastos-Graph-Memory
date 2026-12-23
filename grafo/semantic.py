"""Pasada semántica opcional, cacheada por hash de archivo."""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from grafo.paths import semantic_dir

PROMPT = """Eres un indexador. Lee el material y devuelve SOLO un JSON con esta forma:
{"concepts":[{"name":"...", "summary":"...", "relations":["..."]}], "visible_text":"..."}
Incluye conceptos, decisiones y relaciones que un parser no ve.
No inventes hechos que no estén en el material.
"""


def detect_backend() -> str | None:
    forced = (os.environ.get("GRAFO_BACKEND") or "").strip().lower()
    if forced:
        return forced
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return "gemini"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "claude"
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    if os.environ.get("OLLAMA_HOST") or _ollama_alive():
        return "ollama"
    return None


def _ollama_alive() -> bool:
    host = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    try:
        with urllib.request.urlopen(host + "/api/tags", timeout=1.5) as response:
            return response.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def cache_path(root: Path, digest: str) -> Path:
    return semantic_dir(root) / f"{digest}.json"


def load_cache(root: Path, digest: str) -> dict[str, Any] | None:
    path = cache_path(root, digest)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def save_cache(root: Path, digest: str, data: dict[str, Any]) -> None:
    path = cache_path(root, digest)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def needs_semantic(kind: str, rel: str) -> bool:
    if kind in {"pdf", "image", "video", "audio"}:
        return True
    suffix = Path(rel).suffix.lower()
    return suffix in {".md", ".markdown", ".txt", ".rst"}


def run_semantic(
    root: Path,
    rel: str,
    kind: str,
    digest: str,
    extracted_text: str,
    force: bool = False,
) -> dict[str, Any]:
    backend = detect_backend()
    cached = None if force else load_cache(root, digest)
    if cached is not None and not (cached.get("status") == "pending" and backend and cached.get("reason") == "sin modelo configurado"):
        cached["cache"] = True
        return cached
    if backend is None:
        result = {
            "status": "pending",
            "backend": None,
            "concepts": [],
            "visible_text": "",
            "reason": "sin modelo configurado",
        }
        save_cache(root, digest, result)
        return result
    material = extracted_text.strip()
    image_b64 = None
    mime = None
    path = root / rel
    if kind == "image" or (kind == "pdf" and not material):
        if kind == "image":
            image_b64 = base64.b64encode(path.read_bytes()).decode("ascii")
            mime = _mime(path)
        material = material or f"Archivo {rel}. Describe la imagen y el texto visible."
    if kind in {"video", "audio"} and not material:
        result = {
            "status": "pending",
            "backend": backend,
            "concepts": [],
            "visible_text": "",
            "reason": "transcripción local pendiente",
        }
        save_cache(root, digest, result)
        return result
    if not material and kind != "image":
        result = {
            "status": "pending",
            "backend": backend,
            "concepts": [],
            "visible_text": "",
            "reason": "sin texto extraído",
        }
        save_cache(root, digest, result)
        return result
    try:
        parsed = _call_backend(backend, material[:20_000], image_b64, mime)
        result = {
            "status": "done",
            "backend": backend,
            "concepts": parsed.get("concepts") or [],
            "visible_text": parsed.get("visible_text") or "",
            "reason": "",
        }
    except Exception as exc:
        reason = str(exc)[:400]
        if image_b64 and "400" in reason:
            reason = "el modelo no aceptó la imagen; hay que releer el original"
        result = {
            "status": "pending",
            "backend": backend,
            "concepts": [],
            "visible_text": "",
            "reason": reason,
        }
    save_cache(root, digest, result)
    return result


def apply_semantic(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    rel: str,
    result: dict[str, Any],
) -> None:
    status = "done" if result.get("status") == "done" else "pending"
    visible = str(result.get("visible_text") or "").strip()
    for node in nodes:
        if node.get("path") == rel:
            node["semantic"] = status
            if visible and node.get("kind") in {"image", "pdf", "pdf_page", "file"}:
                existing = str(node.get("text") or "")
                if visible not in existing:
                    node["text"] = (existing + "\n" + visible).strip()
    file_id = f"file:{rel}"
    for index, concept in enumerate(result.get("concepts") or [], start=1):
        if not isinstance(concept, dict):
            continue
        name = str(concept.get("name") or "").strip()
        if not name:
            continue
        concept_id = f"concept:{rel}:{index}"
        summary = str(concept.get("summary") or name)
        nodes.append(
            {
                "id": concept_id,
                "kind": "concept",
                "label": name,
                "path": rel,
                "line": 1,
                "text": summary,
                "semantic": status,
                "origin": "INFERRED",
            }
        )
        edges.append(
            {
                "source": concept_id,
                "target": file_id,
                "rel": "mentions",
                "origin": "INFERRED",
                "path": rel,
            }
        )
        for relation in concept.get("relations") or []:
            rel_name = str(relation).strip()
            if not rel_name:
                continue
            edges.append(
                {
                    "source": concept_id,
                    "target": f"concept-name:{rel_name}",
                    "rel": "mentions",
                    "origin": "INFERRED",
                    "path": rel,
                }
            )


def _mime(path: Path) -> str:
    return {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".bmp": "image/bmp",
    }.get(path.suffix.lower(), "application/octet-stream")


def _call_backend(backend: str, material: str, image_b64: str | None, mime: str | None) -> dict[str, Any]:
    if backend == "gemini":
        return _gemini(material, image_b64, mime)
    if backend == "claude":
        return _claude(material, image_b64, mime)
    if backend == "openai":
        return _openai(material, image_b64, mime)
    if backend == "ollama":
        return _ollama(material, image_b64)
    raise RuntimeError(f"Backend desconocido: {backend}")


def _parse_model_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text.split("\n", 1)[-1]
        if text.endswith("```"):
            text = text[: -3]
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1:
        raise RuntimeError("el modelo no devolvió JSON")
    data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise RuntimeError("JSON semántico inválido")
    return data


def _post_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float = 60.0) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _gemini(material: str, image_b64: str | None, mime: str | None) -> dict[str, Any]:
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise RuntimeError("falta GEMINI_API_KEY")
    model = os.environ.get("GRAFO_GEMINI_MODEL", "gemini-2.0-flash")
    parts: list[dict[str, Any]] = [{"text": PROMPT + "\n\n" + material}]
    if image_b64 and mime:
        parts.append({"inline_data": {"mime_type": mime, "data": image_b64}})
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    data = _post_json(url, {"contents": [{"parts": parts}]}, {})
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    return _parse_model_json(text)


def _claude(material: str, image_b64: str | None, mime: str | None) -> dict[str, Any]:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise RuntimeError("falta ANTHROPIC_API_KEY")
    content: list[dict[str, Any]] = [{"type": "text", "text": PROMPT + "\n\n" + material}]
    if image_b64 and mime:
        content.append(
            {
                "type": "image",
                "source": {"type": "base64", "media_type": mime, "data": image_b64},
            }
        )
    model = os.environ.get("GRAFO_CLAUDE_MODEL", "claude-3-5-sonnet-latest")
    data = _post_json(
        "https://api.anthropic.com/v1/messages",
        {"model": model, "max_tokens": 1200, "messages": [{"role": "user", "content": content}]},
        {"x-api-key": key, "anthropic-version": "2023-06-01"},
    )
    text = data["content"][0]["text"]
    return _parse_model_json(text)


def _openai(material: str, image_b64: str | None, mime: str | None) -> dict[str, Any]:
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("falta OPENAI_API_KEY")
    content: list[dict[str, Any]] = [{"type": "text", "text": PROMPT + "\n\n" + material}]
    if image_b64 and mime:
        content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{image_b64}"}})
    model = os.environ.get("GRAFO_OPENAI_MODEL", "gpt-4o-mini")
    data = _post_json(
        "https://api.openai.com/v1/chat/completions",
        {"model": model, "messages": [{"role": "user", "content": content}], "temperature": 0},
        {"Authorization": f"Bearer {key}"},
    )
    text = data["choices"][0]["message"]["content"]
    return _parse_model_json(text)


def _ollama_model() -> str:
    configured = os.environ.get("GRAFO_OLLAMA_MODEL")
    if configured:
        return configured
    host = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    try:
        with urllib.request.urlopen(host + "/api/tags", timeout=2) as response:
            data = json.loads(response.read().decode("utf-8"))
        models = data.get("models") or []
        if models:
            return str(models[0].get("name") or "llama3.2")
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, KeyError):
        pass
    return "llama3.2"


def _ollama(material: str, image_b64: str | None) -> dict[str, Any]:
    host = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    model = _ollama_model()
    message: dict[str, Any] = {"role": "user", "content": PROMPT + "\n\n" + material}
    if image_b64:
        message["images"] = [image_b64]
    data = _post_json(host + "/api/chat", {"model": model, "messages": [message], "stream": False}, {}, timeout=120)
    text = data.get("message", {}).get("content") or ""
    return _parse_model_json(text)
