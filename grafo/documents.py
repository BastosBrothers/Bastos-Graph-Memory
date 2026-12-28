"""Lector local de documentos e imágenes sin consumo de tokens — Bastos Graph Memory (BastosBrothers.sa)."""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import Counter
from pathlib import Path
from typing import Any

from grafo import __author__, __project__, __version__
from grafo.hashes import file_sha256
from grafo.paths import docmeta_dir
from grafo.security import sensitive_reason
from grafo.store import ensure_out_dir, save_json

TEXT_LIMIT = 12_000
SUMMARY_LIMIT = 1_600
MAX_XML_BYTES = 5_000_000
EMBED_MAX_BYTES = 8_000
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_CHUNK_KEY = b"BGM_Metadata"
JPEG_META_PREFIX = b"BGM_META:"
PDF_META_KEY = "/BGM_Metadata"

IGNORED_COMPLEX_EXT = {
    ".xlsx",
    ".xls",
    ".xlsm",
    ".xlsb",
    ".ods",
    ".numbers",
    ".accdb",
    ".mdb",
    ".sqlite",
    ".sqlite3",
    ".db",
    ".parquet",
    ".feather",
    ".psd",
    ".ai",
    ".indd",
    ".dwg",
    ".dxf",
    ".blend",
    ".fbx",
    ".obj",
}
DOC_EXT = {".docx", ".pptx", ".odt", ".odp", ".rtf"}
PDF_EXT = {".pdf"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}

WORD_RE = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9_-]{4,}")
STOPWORDS = {
    "para", "como", "pero", "este", "esta", "estos", "estas", "desde", "hasta",
    "entre", "sobre", "cuando", "donde", "todos", "todas", "tiene", "pueden",
    "puede", "solo", "cada", "mas", "sin", "con", "por", "que", "del", "los",
    "las", "una", "uno", "unos", "unas", "that", "this", "with", "from", "have",
    "were", "been", "will", "your", "into", "they", "them", "their", "then",
}


def is_ignored_complex(path: Path) -> bool:
    return path.suffix.lower() in IGNORED_COMPLEX_EXT


def _clip(text: str, limit: int = TEXT_LIMIT) -> str:
    clean = text.strip()
    if len(clean) <= limit:
        return clean
    return clean[:limit].rstrip() + "\n…"


def _top_keywords(text: str, limit: int = 12) -> list[str]:
    counts: Counter[str] = Counter()
    for match in WORD_RE.findall(text.lower()):
        if match in STOPWORDS or match.isdigit():
            continue
        counts[match] += 1
    return [word for word, _ in counts.most_common(limit)]


def _compact_summary(text: str, limit: int = SUMMARY_LIMIT) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    joined = "\n".join(lines)
    return _clip(joined, limit=limit)


def _cache_file(root: Path, digest: str) -> Path:
    return docmeta_dir(root) / f"{digest}.json"


def _load_cached(root: Path, digest: str) -> dict[str, Any] | None:
    path = _cache_file(root, digest)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _save_cached(root: Path, digest: str, payload: dict[str, Any]) -> None:
    ensure_out_dir(root)
    save_json(_cache_file(root, digest), payload)


def _encode_embed_payload(meta: dict[str, Any]) -> bytes:
    compact = {
        "project": __project__,
        "vendor": __author__,
        "version": __version__,
        "kind": meta.get("kind"),
        "title": meta.get("title") or "",
        "pages": meta.get("pages"),
        "dimensions": meta.get("dimensions") or "",
        "summary": _clip(str(meta.get("summary") or ""), 2_400),
        "keywords": (meta.get("keywords") or [])[:12],
        "extracted_chars": int(meta.get("extracted_chars") or 0),
        "needs_full_read": bool(meta.get("needs_full_read")),
        "context_reason": str(meta.get("context_reason") or ""),
    }
    raw = json.dumps(compact, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    if len(raw) <= EMBED_MAX_BYTES:
        return raw
    compact["summary"] = _clip(compact["summary"], 900)
    return json.dumps(compact, ensure_ascii=True, separators=(",", ":")).encode("utf-8")[:EMBED_MAX_BYTES]


def _read_png_embedded(path: Path) -> dict[str, Any] | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if not data.startswith(PNG_SIGNATURE):
        return None
    pos = 8
    total = len(data)
    while pos + 12 <= total:
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        ctype = data[pos + 4 : pos + 8]
        chunk_start = pos + 8
        chunk_end = chunk_start + length
        if chunk_end + 4 > total:
            break
        if ctype == b"tEXt":
            chunk_data = data[chunk_start:chunk_end]
            sep = chunk_data.find(b"\x00")
            if sep != -1 and chunk_data[:sep] == PNG_CHUNK_KEY:
                try:
                    parsed = json.loads(chunk_data[sep + 1 :].decode("utf-8"))
                    if isinstance(parsed, dict):
                        return parsed
                except (UnicodeDecodeError, json.JSONDecodeError):
                    return None
        pos = chunk_end + 4
        if ctype == b"IEND":
            break
    return None


def _write_png_embedded(path: Path, payload: bytes) -> bool:
    if not os.access(path, os.W_OK):
        return False
    try:
        data = path.read_bytes()
    except OSError:
        return False
    if not data.startswith(PNG_SIGNATURE):
        return False
    chunks: list[bytes] = [PNG_SIGNATURE]
    pos = 8
    total = len(data)
    inserted = False
    text_body = PNG_CHUNK_KEY + b"\x00" + payload
    new_chunk = (
        struct.pack(">I", len(text_body))
        + b"tEXt"
        + text_body
        + struct.pack(">I", zlib.crc32(b"tEXt" + text_body) & 0xFFFFFFFF)
    )
    while pos + 12 <= total:
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        ctype = data[pos + 4 : pos + 8]
        chunk_end = pos + 12 + length
        if chunk_end > total:
            return False
        if ctype == b"tEXt":
            chunk_data = data[pos + 8 : pos + 8 + length]
            if chunk_data.startswith(PNG_CHUNK_KEY + b"\x00"):
                pos = chunk_end
                continue
        if ctype == b"IEND" and not inserted:
            chunks.append(new_chunk)
            inserted = True
        chunks.append(data[pos:chunk_end])
        pos = chunk_end
        if ctype == b"IEND":
            break
    if not inserted:
        return False
    out_bytes = b"".join(chunks)
    tmp = path.with_suffix(path.suffix + ".bgm.tmp")
    try:
        tmp.write_bytes(out_bytes)
        tmp.replace(path)
        return True
    except OSError:
        tmp.unlink(missing_ok=True)
        return False


def _read_jpeg_embedded(path: Path) -> dict[str, Any] | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        return None
    pos = 2
    total = len(data)
    while pos + 4 <= total and data[pos] == 0xFF:
        marker = data[pos + 1]
        if marker in {0xD9, 0xDA}:
            break
        if marker == 0x00 or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        seg_len = struct.unpack(">H", data[pos + 2 : pos + 4])[0]
        if seg_len < 2 or pos + 2 + seg_len > total:
            break
        if marker == 0xFE:
            body = data[pos + 4 : pos + 2 + seg_len]
            if body.startswith(JPEG_META_PREFIX):
                try:
                    parsed = json.loads(body[len(JPEG_META_PREFIX) :].decode("utf-8"))
                    if isinstance(parsed, dict):
                        return parsed
                except (UnicodeDecodeError, json.JSONDecodeError):
                    return None
        pos += 2 + seg_len
    return None


def _write_jpeg_embedded(path: Path, payload: bytes) -> bool:
    if not os.access(path, os.W_OK):
        return False
    try:
        data = path.read_bytes()
    except OSError:
        return False
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        return False
    # Eliminar un comentario BGM previo si existe justo al inicio.
    pos = 2
    total = len(data)
    out = bytearray(b"\xff\xd8")
    body = JPEG_META_PREFIX + payload
    if len(body) + 2 > 65_530:
        return False
    out.extend(b"\xff\xfe" + struct.pack(">H", len(body) + 2) + body)
    while pos + 4 <= total and data[pos] == 0xFF:
        marker = data[pos + 1]
        if marker == 0xFE:
            seg_len = struct.unpack(">H", data[pos + 2 : pos + 4])[0]
            if seg_len >= 2 and pos + 2 + seg_len <= total:
                seg_body = data[pos + 4 : pos + 2 + seg_len]
                if seg_body.startswith(JPEG_META_PREFIX):
                    pos += 2 + seg_len
                    continue
        break
    out.extend(data[pos:])
    tmp = path.with_suffix(path.suffix + ".bgm.tmp")
    try:
        tmp.write_bytes(bytes(out))
        tmp.replace(path)
        return True
    except OSError:
        tmp.unlink(missing_ok=True)
        return False


def _read_pdf_embedded(path: Path) -> dict[str, Any] | None:
    try:
        import logging
        from pypdf import PdfReader

        logging.getLogger("pypdf").setLevel(logging.ERROR)
        reader = PdfReader(str(path), strict=False)
        raw_meta = reader.metadata or {}
        raw_val = raw_meta.get(PDF_META_KEY)
        if raw_val:
            parsed = json.loads(str(raw_val))
            if isinstance(parsed, dict):
                return parsed
    except Exception:
        pass
    # Fallback stdlib: buscar /BGM_Metadata (...) si está en texto plano dentro del PDF.
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    idx = raw.find(b"/BGM_Metadata")
    if idx == -1:
        return None
    chunk = raw[idx : idx + EMBED_MAX_BYTES + 128]
    start = chunk.find(b"{")
    end = chunk.rfind(b"}")
    if start == -1 or end == -1 or end <= start:
        return None
    candidate = chunk[start : end + 1].replace(b"\\(", b"(").replace(b"\\)", b")").replace(b"\\\\", b"\\")
    try:
        parsed = json.loads(candidate.decode("utf-8"))
        return parsed if isinstance(parsed, dict) else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def _write_pdf_embedded(path: Path, payload: bytes) -> tuple[bool, str]:
    if not os.access(path, os.W_OK):
        return False, "archivo de solo lectura"
    try:
        import logging
        from pypdf import PdfReader, PdfWriter

        logging.getLogger("pypdf").setLevel(logging.ERROR)
    except ImportError:
        return False, "sin pypdf (guardado en caché local grafo/out/docmeta)"
    tmp = path.with_suffix(path.suffix + ".bgm.tmp")
    try:
        reader = PdfReader(str(path), strict=False)
        if reader.is_encrypted:
            return False, "PDF cifrado"
        writer = PdfWriter()
        writer.append(reader)
        existing_meta = {str(k): str(v) for k, v in (reader.metadata or {}).items() if v is not None}
        existing_meta[PDF_META_KEY] = payload.decode("utf-8")
        writer.add_metadata(existing_meta)
        with tmp.open("wb") as handle:
            writer.write(handle)
        tmp.replace(path)
        return True, "embebido en metadata /BGM_Metadata del PDF"
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        return False, f"no se pudo embeber en PDF ({exc})"


def read_embedded_metadata(path: Path) -> dict[str, Any] | None:
    ext = path.suffix.lower()
    if ext == ".png":
        return _read_png_embedded(path)
    if ext in {".jpg", ".jpeg"}:
        return _read_jpeg_embedded(path)
    if ext == ".pdf":
        return _read_pdf_embedded(path)
    return None


def write_embedded_metadata(path: Path, meta: dict[str, Any]) -> tuple[bool, str]:
    ext = path.suffix.lower()
    payload = _encode_embed_payload(meta)
    if ext == ".png":
        ok = _write_png_embedded(path, payload)
        return ok, "embebido en chunk PNG tEXt BGM_Metadata" if ok else "no se pudo escribir chunk PNG"
    if ext in {".jpg", ".jpeg"}:
        ok = _write_jpeg_embedded(path, payload)
        return ok, "embebido en segmento JPEG COM" if ok else "no se pudo escribir segmento JPEG"
    if ext == ".pdf":
        return _write_pdf_embedded(path, payload)
    return False, f"formato {ext} usa caché local por SHA-256"


def _extract_pdf_stdlib(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    pages = len(re.findall(rb"/Type\s*/Page\b", raw))
    info_fields: dict[str, str] = {}
    for key in ("Title", "Author", "Subject", "Keywords", "Creator"):
        match = re.search(rf"/{key}\s*\(([^)]{{1,400}})\)".encode("ascii"), raw)
        if match:
            info_fields[key.lower()] = match.group(1).decode("latin-1", errors="replace").strip()

    chunks: list[str] = []

    def _pull_text_ops(stream_bytes: bytes) -> None:
        if b"BT" not in stream_bytes:
            return
        for block in re.findall(rb"BT(.*?)ET", stream_bytes, flags=re.DOTALL):
            parts = re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", block)
            line = "".join(
                p.decode("latin-1", errors="replace")
                .replace("\\(", "(")
                .replace("\\)", ")")
                .replace("\\\\", "\\")
                for p in parts
            ).strip()
            if line:
                chunks.append(line)

    _pull_text_ops(raw)
    for stream_match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, flags=re.DOTALL):
        body = stream_match.group(1)
        try:
            inflated = zlib.decompress(body)
        except zlib.error:
            continue
        _pull_text_ops(inflated)

    full_text = "\n".join(chunks).strip()
    scanned_or_incomplete = len(full_text) < 40
    reason = (
        "PDF sin texto legible por extractor stdlib (posible escaneo o fuentes comprimidas; instala pypdf o lee el PDF si falta contexto)"
        if scanned_or_incomplete
        else ""
    )
    meta_fallback = " ".join(v for k, v in info_fields.items() if k in {"title", "subject", "keywords"} and v)
    return {
        "kind": "pdf",
        "title": info_fields.get("title") or path.name,
        "author": info_fields.get("author") or "",
        "pages": max(pages, 1) if pages else 0,
        "scanned_pages": max(pages, 1) if scanned_or_incomplete and pages else 0,
        "text": _clip(full_text),
        "summary": _compact_summary(full_text or meta_fallback),
        "keywords": _top_keywords(full_text or meta_fallback),
        "extracted_chars": len(full_text),
        "needs_full_read": scanned_or_incomplete,
        "context_reason": reason,
        "extractor": "stdlib-pdf",
        "page_texts": [],
    }


def _extract_pdf_full(path: Path) -> dict[str, Any]:
    try:
        import logging
        from pypdf import PdfReader

        logging.getLogger("pypdf").setLevel(logging.ERROR)
    except ImportError:
        return _extract_pdf_stdlib(path)

    reader = PdfReader(str(path), strict=False)
    if reader.is_encrypted:
        return {
            "kind": "pdf",
            "title": path.name,
            "author": "",
            "pages": 0,
            "scanned_pages": 0,
            "text": "",
            "summary": "PDF cifrado; no se pudo extraer texto local.",
            "keywords": [],
            "extracted_chars": 0,
            "needs_full_read": True,
            "context_reason": "PDF cifrado",
            "extractor": "pypdf",
            "page_texts": [],
        }

    meta = reader.metadata or {}
    title = str(meta.get("/Title") or "").strip() or path.name
    author = str(meta.get("/Author") or "").strip()
    page_texts: list[dict[str, Any]] = []
    combined: list[str] = []
    scanned_pages = 0
    for idx, page in enumerate(reader.pages, start=1):
        try:
            txt = (page.extract_text() or "").strip()
        except Exception:
            txt = ""
        scanned = len(txt) < 15
        if scanned:
            scanned_pages += 1
        page_texts.append({"page": idx, "text": _clip(txt, 4_000), "scanned": scanned})
        if txt:
            combined.append(f"[p.{idx}] {txt}")
        else:
            combined.append(f"[p.{idx}] página sin texto (posible imagen escaneada)")

    full_text = "\n\n".join(combined)
    total_pages = len(reader.pages)
    needs_full = total_pages == 0 or scanned_pages > 0 or len(full_text.strip()) < 40
    reason = ""
    if scanned_pages > 0:
        reason = f"{scanned_pages} de {total_pages} página(s) parecen escaneadas o solo imagen; leer el PDF solo si falta contexto visual"
    elif len(full_text.strip()) < 40:
        reason = "texto extraído muy corto; leer el PDF solo si falta contexto"

    return {
        "kind": "pdf",
        "title": title,
        "author": author,
        "pages": total_pages,
        "scanned_pages": scanned_pages,
        "text": _clip(full_text),
        "summary": _compact_summary(full_text),
        "keywords": _top_keywords(full_text),
        "extracted_chars": len(full_text),
        "needs_full_read": needs_full,
        "context_reason": reason,
        "extractor": "pypdf",
        "page_texts": page_texts,
    }


def _image_dimensions_stdlib(path: Path) -> tuple[int, int, str]:
    data = path.read_bytes()
    ext = path.suffix.lower()
    if data.startswith(PNG_SIGNATURE) and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        return w, h, "PNG"
    if data[:6] in {b"GIF87a", b"GIF89a"} and len(data) >= 10:
        w, h = struct.unpack("<HH", data[6:10])
        return w, h, "GIF"
    if data[:2] == b"BM" and len(data) >= 26:
        w, h = struct.unpack("<ii", data[18:26])
        return abs(w), abs(h), "BMP"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) >= 30:
        if data[12:16] == b"VP8X":
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
            return w, h, "WEBP"
    if data[:2] == b"\xff\xd8":
        pos = 2
        total = len(data)
        while pos + 4 <= total and data[pos] == 0xFF:
            marker = data[pos + 1]
            if marker in {0xD9, 0xDA}:
                break
            seg_len = struct.unpack(">H", data[pos + 2 : pos + 4])[0]
            if marker in {0xC0, 0xC1, 0xC2} and pos + 9 <= total:
                h, w = struct.unpack(">HH", data[pos + 5 : pos + 9])
                return w, h, "JPEG"
            if seg_len < 2:
                break
            pos += 2 + seg_len
        return 0, 0, "JPEG"
    return 0, 0, ext.lstrip(".").upper() or "IMAGE"


def _local_ocr(path: Path) -> str:
    tesseract = shutil.which("tesseract")
    if not tesseract:
        return ""
    try:
        proc = subprocess.run(
            [tesseract, str(path), "stdout", "--psm", "6"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return ""


def _extract_image_full(path: Path) -> dict[str, Any]:
    width, height, fmt = _image_dimensions_stdlib(path)
    extra_meta: list[str] = []
    try:
        from PIL import Image

        with Image.open(path) as img:
            width, height = img.width, img.height
            fmt = img.format or fmt
            for k, v in (img.info or {}).items():
                if isinstance(v, str) and k != "BGM_Metadata" and len(v) < 400:
                    extra_meta.append(f"{k}: {v.strip()}")
    except Exception:
        pass

    ocr_text = _local_ocr(path)
    dims = f"{fmt} {width}x{height}" if width and height else fmt
    size_kb = round(path.stat().st_size / 1024, 1)
    parts = [f"Imagen {path.name} ({dims}, {size_kb} KB)"]
    if extra_meta:
        parts.append("Metadatos: " + "; ".join(extra_meta[:8]))
    if ocr_text:
        parts.append("Texto OCR local:\n" + _clip(ocr_text, 4_000))
    full_text = "\n".join(parts)
    has_rich_text = bool(ocr_text or extra_meta)
    return {
        "kind": "image",
        "title": path.name,
        "author": "",
        "pages": None,
        "dimensions": dims,
        "text": _clip(full_text),
        "summary": _compact_summary(full_text),
        "keywords": _top_keywords(ocr_text or path.stem),
        "extracted_chars": len(ocr_text),
        "needs_full_read": not has_rich_text,
        "context_reason": (
            ""
            if has_rich_text
            else "imagen sin OCR ni descripción embebida; abrir la imagen solo si se necesita detalle visual"
        ),
        "extractor": "tesseract+stdlib" if ocr_text else "stdlib-image",
    }


def _safe_read_zip_xml(zf: zipfile.ZipFile, name: str) -> str:
    info = zf.getinfo(name)
    if info.file_size > MAX_XML_BYTES:
        return ""
    return zf.read(name).decode("utf-8", errors="replace")


def _extract_office_doc(path: Path) -> dict[str, Any]:
    ext = path.suffix.lower()
    if ext == ".rtf":
        raw = path.read_text(encoding="latin-1", errors="replace")
        cleaned = re.sub(r"\\'[0-9a-fA-F]{2}", " ", raw)
        cleaned = re.sub(r"\\[a-zA-Z]+-?\d* ?", " ", cleaned)
        cleaned = re.sub(r"[{}]", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return {
            "kind": "doc",
            "title": path.name,
            "author": "",
            "pages": None,
            "text": _clip(cleaned),
            "summary": _compact_summary(cleaned),
            "keywords": _top_keywords(cleaned),
            "extracted_chars": len(cleaned),
            "needs_full_read": len(cleaned) < 20,
            "context_reason": "" if len(cleaned) >= 20 else "RTF sin texto legible",
            "extractor": "stdlib-rtf",
        }

    texts: list[str] = []
    title = path.name
    author = ""
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            if "docProps/core.xml" in names:
                core_xml = _safe_read_zip_xml(zf, "docProps/core.xml")
                if core_xml:
                    root_el = ET.fromstring(core_xml)
                    for el in root_el.iter():
                        tag = el.tag.rsplit("}", 1)[-1].lower()
                        val = (el.text or "").strip()
                        if tag == "title" and val:
                            title = val
                        elif tag == "creator" and val:
                            author = val
            if ext == ".docx" and "word/document.xml" in names:
                xml_str = _safe_read_zip_xml(zf, "word/document.xml")
                if xml_str:
                    root_el = ET.fromstring(xml_str)
                    for p in root_el.iter():
                        if p.tag.rsplit("}", 1)[-1] == "p":
                            line = "".join(t.text or "" for t in p.iter() if t.tag.rsplit("}", 1)[-1] == "t").strip()
                            if line:
                                texts.append(line)
            elif ext == ".pptx":
                slide_names = sorted(n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n))
                for idx, slide_name in enumerate(slide_names, start=1):
                    xml_str = _safe_read_zip_xml(zf, slide_name)
                    if not xml_str:
                        continue
                    root_el = ET.fromstring(xml_str)
                    slide_lines = [
                        (t.text or "").strip()
                        for t in root_el.iter()
                        if t.tag.rsplit("}", 1)[-1] == "t" and (t.text or "").strip()
                    ]
                    if slide_lines:
                        texts.append(f"[slide {idx}] " + " ".join(slide_lines))
            elif ext in {".odt", ".odp"} and "content.xml" in names:
                xml_str = _safe_read_zip_xml(zf, "content.xml")
                if xml_str:
                    root_el = ET.fromstring(xml_str)
                    for el in root_el.iter():
                        if el.tag.rsplit("}", 1)[-1] in {"p", "h"}:
                            line = "".join(el.itertext()).strip()
                            if line:
                                texts.append(line)
    except (zipfile.BadZipFile, ET.ParseError, OSError) as exc:
        return {
            "kind": "doc",
            "title": path.name,
            "author": "",
            "pages": None,
            "text": "",
            "summary": f"No se pudo leer documento ({exc})",
            "keywords": [],
            "extracted_chars": 0,
            "needs_full_read": True,
            "context_reason": f"error al leer archivo Office: {exc}",
            "extractor": "stdlib-office",
        }

    full_text = "\n".join(texts).strip()
    return {
        "kind": "doc",
        "title": title,
        "author": author,
        "pages": None,
        "text": _clip(full_text),
        "summary": _compact_summary(full_text),
        "keywords": _top_keywords(full_text),
        "extracted_chars": len(full_text),
        "needs_full_read": len(full_text) < 20,
        "context_reason": "" if len(full_text) >= 20 else "documento sin texto extraíble",
        "extractor": f"stdlib-{ext.lstrip('.')}",
    }


def _resolve_target(root: Path, rel_or_path: str) -> tuple[Path, str]:
    candidate = Path(rel_or_path)
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve()
    try:
        rel = resolved.relative_to(root.resolve()).as_posix()
    except ValueError:
        rel = str(resolved)
    return resolved, rel


def read_document(
    root: Path,
    rel_or_path: str,
    *,
    embed: bool = True,
    force: bool = False,
) -> dict[str, Any]:
    path, rel = _resolve_target(root, rel_or_path)
    if not path.is_file():
        raise ValueError(f"Archivo no encontrado: {rel_or_path}")

    ext = path.suffix.lower()
    sec_reason = sensitive_reason(path)
    if sec_reason:
        return {
            "project": __project__,
            "vendor": __author__,
            "path": rel,
            "status": "blocked",
            "blocked": True,
            "ignored": True,
            "reused": False,
            "source": "security_denylist",
            "tokens_used": 0,
            "needs_full_read": False,
            "reason": f"Bloqueado por seguridad: {sec_reason}.",
        }
    if is_ignored_complex(path):
        return {
            "project": __project__,
            "vendor": __author__,
            "path": rel,
            "status": "ignored",
            "ignored": True,
            "reused": False,
            "source": "ignored",
            "tokens_used": 0,
            "needs_full_read": False,
            "reason": f"Archivo complejo ignorado ({ext}); Bastos Graph Memory omite hojas de cálculo y binarios complejos.",
        }

    # 1. Si el archivo ya tiene metadata embebida, no se relee ni reanaliza.
    if not force:
        embedded = read_embedded_metadata(path)
        if embedded is not None:
            return {
                "project": __project__,
                "vendor": __author__,
                "path": rel,
                "status": "ok",
                "ignored": False,
                "reused": True,
                "source": "embedded_metadata",
                "embedded": True,
                "tokens_used": 0,
                **embedded,
            }

    digest = file_sha256(path)
    # 2. Si ya está en caché local por SHA-256, no se vuelve a analizar.
    if not force:
        cached = _load_cached(root, digest)
        if cached is not None:
            return {
                "project": __project__,
                "vendor": __author__,
                "path": rel,
                "status": "ok",
                "ignored": False,
                "reused": True,
                "source": "cache",
                "tokens_used": 0,
                **cached,
            }

    # 3. Análisis local en Python (0 tokens de IA).
    if ext in PDF_EXT:
        extracted = _extract_pdf_full(path)
    elif ext in IMAGE_EXT:
        extracted = _extract_image_full(path)
    elif ext in DOC_EXT:
        extracted = _extract_office_doc(path)
    else:
        raw_text = path.read_text(encoding="utf-8-sig", errors="replace")
        extracted = {
            "kind": "text",
            "title": path.name,
            "author": "",
            "pages": None,
            "text": _clip(raw_text),
            "summary": _compact_summary(raw_text),
            "keywords": _top_keywords(raw_text),
            "extracted_chars": len(raw_text),
            "needs_full_read": False,
            "context_reason": "",
            "extractor": "stdlib-text",
        }

    embedded_ok = False
    embed_note = "no solicitado"
    if embed:
        embedded_ok, embed_note = write_embedded_metadata(path, extracted)
        if embedded_ok:
            digest = file_sha256(path)

    record = {
        **extracted,
        "sha256": digest,
        "embedded": embedded_ok,
        "embed_note": embed_note,
    }
    # No guardar page_texts gigantes dentro de docmeta cache si ya está en text.
    cache_record = {k: v for k, v in record.items() if k != "page_texts"}
    _save_cached(root, digest, cache_record)

    return {
        "project": __project__,
        "vendor": __author__,
        "path": rel,
        "status": "ok",
        "ignored": False,
        "reused": False,
        "source": "analyzed",
        "tokens_used": 0,
        **cache_record,
    }
