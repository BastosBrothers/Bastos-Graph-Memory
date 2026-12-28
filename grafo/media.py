"""Extracción local de PDF, imágenes, audio y video."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from grafo.documents import read_document

Node = dict[str, Any]
Edge = dict[str, Any]
TEXT_LIMIT = 12_000


def clip(text: str, limit: int = TEXT_LIMIT) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "\n…"


def extract_media(root: Path, rel: str, kind: str) -> tuple[list[Node], list[Edge]]:
    if kind in {"pdf", "image", "doc"}:
        return _extract_document(root, rel, kind)
    return _extract_av(root, rel, kind)


def _extract_document(root: Path, rel: str, kind: str) -> tuple[list[Node], list[Edge]]:
    path = root / rel
    info = read_document(root, rel, embed=False)
    if info.get("ignored"):
        return [], []
    text = str(info.get("text") or info.get("summary") or "")
    needs_full = bool(info.get("needs_full_read"))
    node = _file_node(
        rel,
        kind,
        str(info.get("title") or path.name),
        text,
        pages=info.get("pages"),
        dimensions=info.get("dimensions") or "",
        keywords=info.get("keywords") or [],
        needs_full_read=needs_full,
        context_reason=str(info.get("context_reason") or ""),
        metadata_source=str(info.get("source") or "analyzed"),
        extract_status="ok",
        semantic="skipped" if not needs_full else "pending",
    )
    return [node], []


def _file_node(rel: str, kind: str, label: str, text: str, **extra: Any) -> Node:
    node: Node = {
        "id": f"file:{rel}",
        "kind": kind,
        "file_kind": kind,
        "label": label,
        "path": rel,
        "line": 1,
        "text": clip(text),
        "semantic": "pending",
    }
    node.update(extra)
    return node


def _contains(parent: str, child: str, rel: str) -> Edge:
    return {"source": parent, "target": child, "rel": "contains", "origin": "EXTRACTED", "path": rel}


def _extract_av(root: Path, rel: str, kind: str) -> tuple[list[Node], list[Edge]]:
    path = root / rel
    transcript, status = transcribe_local(path)
    nodes: list[Node] = []
    edges: list[Edge] = []
    file_id = f"file:{rel}"
    nodes.append(
        _file_node(
            rel,
            kind,
            path.name,
            transcript or f"{kind} indexado; transcripción {status}",
            extract_status=status,
            transcript_status=status,
        )
    )
    if transcript:
        segments = _split_segments(transcript)
        for index, segment in enumerate(segments, start=1):
            segment_id = f"segment:{rel}:{index}"
            nodes.append(
                {
                    "id": segment_id,
                    "kind": "transcript_segment",
                    "label": f"{path.name} #{index}",
                    "path": rel,
                    "line": index,
                    "text": segment,
                    "semantic": "pending",
                }
            )
            edges.append(_contains(file_id, segment_id, rel))
    return nodes, edges


def _split_segments(text: str, size: int = 400) -> list[str]:
    words = text.split()
    if not words:
        return []
    segments: list[str] = []
    current: list[str] = []
    length = 0
    for word in words:
        current.append(word)
        length += len(word) + 1
        if length >= size:
            segments.append(" ".join(current))
            current = []
            length = 0
    if current:
        segments.append(" ".join(current))
    return segments


def transcribe_local(path: Path) -> tuple[str, str]:
    audio = path
    tmp_dir: tempfile.TemporaryDirectory[str] | None = None
    try:
        if path.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}:
            extracted = _extract_audio(path)
            if extracted is not None:
                tmp_dir, audio = extracted
            else:
                audio = path
        text = _run_whisper(audio)
        if text:
            return text, "ok"
        return "", "pending-whisper"
    except Exception:
        return "", "pending-whisper"
    finally:
        if tmp_dir is not None:
            tmp_dir.cleanup()


def _extract_audio(path: Path) -> tuple[tempfile.TemporaryDirectory[str], Path] | None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    tmp = tempfile.TemporaryDirectory(prefix="grafo-audio-")
    out = Path(tmp.name) / "audio.wav"
    try:
        subprocess.run(
            [ffmpeg, "-y", "-i", str(path), "-ac", "1", "-ar", "16000", str(out)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        tmp.cleanup()
        return None
    return tmp, out


def _run_whisper(path: Path) -> str:
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except ImportError:
        WhisperModel = None  # type: ignore
    if WhisperModel is not None:
        try:
            model = WhisperModel("small", device="cpu", compute_type="int8")
            segments, _info = model.transcribe(str(path))
            return " ".join(segment.text.strip() for segment in segments if segment.text).strip()
        except Exception:
            return _decode_and_transcribe(path)
    try:
        import whisper  # type: ignore
    except ImportError:
        whisper = None
    if whisper is not None:
        try:
            model = whisper.load_model("small")
            result = model.transcribe(str(path))
            return str(result.get("text") or "").strip()
        except Exception:
            return ""
    return ""


def _decode_and_transcribe(path: Path) -> str:
    """Fallback si la versión de PyAV no acepta los argumentos de faster-whisper."""
    try:
        import av
        import numpy as np
        from faster_whisper import WhisperModel
    except ImportError:
        return ""
    try:
        container = av.open(str(path))
        stream = next(item for item in container.streams if item.type == "audio")
        chunks: list[object] = []
        resampler = av.audio.resampler.AudioResampler(format="s16", layout="mono", rate=16000)
        for frame in container.decode(stream):
            converted = resampler.resample(frame)
            frames = converted if isinstance(converted, list) else [converted]
            for item in frames:
                if item is None:
                    continue
                chunks.append(item.to_ndarray())
        container.close()
        if not chunks:
            return ""
        audio = np.concatenate(chunks, axis=1).reshape(-1).astype("float32") / 32768.0
        model = WhisperModel("small", device="cpu", compute_type="int8")
        segments, _info = model.transcribe(audio)
        return " ".join(segment.text.strip() for segment in segments if segment.text).strip()
    except Exception:
        return ""
