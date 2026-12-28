"""Índice estructural determinista, sin modelo."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import Any

from grafo.media import extract_media

Node = dict[str, Any]
Edge = dict[str, Any]

IMPORT_RE = re.compile(
    r"""(?:import\s+(?:.+?\s+from\s+)?|export\s+.+?\s+from\s+|require\s*\(\s*)['"]([^'"]+)['"]""",
    re.MULTILINE,
)
JS_SYMBOL_RE = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?(?:function|class|const|let|var|interface|type|enum)\s+([A-Za-z_$][\w$]*)",
    re.MULTILINE,
)
MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)
MD_LINK_RE = re.compile(r"\[([^\]]*)\]\(([^)]+)\)")
HTML_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
HTML_HREF_RE = re.compile(r"""(?:href|src)=["']([^"']+)["']""", re.IGNORECASE)
CSS_IMPORT_RE = re.compile(r"""@import\s+(?:url\()?['"]?([^'")\s]+)""", re.IGNORECASE)
SHORTCUT_COMMENT_RE = re.compile(
    r"(?:^|[ \t;)\]}])(?:#|//|/\*|--|<!--)\s*(shortcut):\s*(.+?)(?:\s*(?:\*/|-->))?\s*$",
    re.IGNORECASE | re.MULTILINE,
)
DOC_SUFFIXES = {".md", ".markdown", ".txt", ".rst", ".mdc"}
TEXT_LIMIT = 12_000


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def clip(text: str, limit: int = TEXT_LIMIT) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "\n…"


def file_node(rel: str, kind: str, label: str, text: str, **extra: Any) -> Node:
    node: Node = {
        "id": f"file:{rel}",
        "kind": "file",
        "file_kind": kind,
        "label": label,
        "path": rel,
        "line": 1,
        "text": clip(text),
        "semantic": extra.pop("semantic", "skipped"),
    }
    node.update(extra)
    return node


def edge(source: str, target: str, rel: str, origin: str, path: str, **extra: Any) -> Edge:
    item: Edge = {
        "source": source,
        "target": target,
        "rel": rel,
        "origin": origin,
        "path": path,
    }
    item.update(extra)
    return item


def _resolve_local(root: Path, current_rel: str, spec: str) -> str | None:
    spec = spec.strip().split("#", 1)[0].split("?", 1)[0]
    if not spec or spec.startswith(("http://", "https://", "mailto:", "data:")):
        return None
    base = (root / current_rel).parent
    candidate = (base / spec).resolve()
    options = [candidate]
    if candidate.suffix == "":
        options.extend(
            candidate.with_suffix(ext)
            for ext in (".ts", ".tsx", ".js", ".jsx", ".py", ".md", ".json", ".css", ".html")
        )
        options.append(candidate / "index.ts")
        options.append(candidate / "index.js")
        options.append(candidate / "__init__.py")
    root_resolved = root.resolve()
    for option in options:
        try:
            rel = option.resolve().relative_to(root_resolved).as_posix()
        except (OSError, ValueError):
            continue
        if option.exists():
            return rel
    return None


def extract_file(root: Path, rel: str, kind: str) -> tuple[list[Node], list[Edge]]:
    path = root / rel
    if kind in {"pdf", "image", "video", "audio", "doc"}:
        return extract_media(root, rel, kind)
    text = read_text(path)
    suffix = path.suffix.lower()
    nodes: list[Node] = []
    edges: list[Edge] = []
    label = path.name
    semantic = "pending" if suffix in {".md", ".markdown", ".txt", ".rst"} else "skipped"
    nodes.append(file_node(rel, "text", label, text, semantic=semantic, language=suffix.lstrip(".") or "text"))
    file_id = f"file:{rel}"

    if suffix == ".py":
        _extract_python(rel, text, nodes, edges, file_id)
    elif suffix in {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"}:
        _extract_js(rel, text, nodes, edges, file_id)
    elif suffix in {".md", ".markdown"}:
        _extract_markdown(root, rel, text, nodes, edges, file_id)
    elif suffix in {".html", ".htm"}:
        _extract_html(root, rel, text, nodes, edges, file_id)
    elif suffix in {".css", ".scss"}:
        _extract_css(root, rel, text, edges, file_id)
    elif suffix == ".json":
        _extract_json(rel, text, nodes, edges, file_id)
    else:
        _extract_links(root, rel, text, edges, file_id)
    if suffix not in DOC_SUFFIXES:
        _extract_shortcuts(rel, text, nodes, edges, file_id)
    return nodes, edges


def _add_symbol(
    nodes: list[Node],
    edges: list[Edge],
    rel: str,
    parent_id: str,
    name: str,
    line: int,
    kind: str,
    end_line: int | None = None,
) -> str:
    symbol_id = f"symbol:{rel}:{name}:{line}"
    nodes.append(
        {
            "id": symbol_id,
            "kind": kind,
            "label": name,
            "path": rel,
            "line": line,
            "end_line": end_line or line,
            "text": name,
            "semantic": "skipped",
        }
    )
    edges.append(edge(parent_id, symbol_id, "contains", "EXTRACTED", rel))
    return symbol_id


def _call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _route_from_decorator(decorator: ast.AST) -> tuple[str, str] | None:
    if not isinstance(decorator, ast.Call) or not decorator.args:
        return None
    method = _call_name(decorator.func)
    if method is None:
        return None
    method_l = method.lower()
    if method_l not in {"get", "post", "put", "patch", "delete", "route", "api_route"}:
        return None
    arg = decorator.args[0]
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        verb = "GET" if method_l in {"route", "api_route"} else method_l.upper()
        return verb, arg.value
    return None


def _extract_python(rel: str, text: str, nodes: list[Node], edges: list[Edge], file_id: str) -> None:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return
    symbols: list[tuple[int, int, str]] = []

    def remember(symbol_id: str, start: int, end: int) -> None:
        symbols.append((start, end, symbol_id))

    for item in tree.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbol_id = _add_symbol(nodes, edges, rel, file_id, item.name, item.lineno, "function", item.end_lineno)
            remember(symbol_id, item.lineno, item.end_lineno or item.lineno)
            for decorator in item.decorator_list:
                route = _route_from_decorator(decorator)
                if route:
                    verb, path = route
                    route_id = f"route:{rel}:{verb}:{path}:{item.lineno}"
                    nodes.append(
                        {
                            "id": route_id,
                            "kind": "route",
                            "label": f"{verb} {path}",
                            "path": rel,
                            "line": item.lineno,
                            "text": f"{verb} {path}",
                            "semantic": "skipped",
                        }
                    )
                    edges.append(edge(route_id, symbol_id, "handles", "EXTRACTED", rel, line=item.lineno))
        elif isinstance(item, ast.ClassDef):
            class_id = _add_symbol(nodes, edges, rel, file_id, item.name, item.lineno, "class", item.end_lineno)
            remember(class_id, item.lineno, item.end_lineno or item.lineno)
            for child in item.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    method_id = _add_symbol(nodes, edges, rel, class_id, child.name, child.lineno, "method", child.end_lineno)
                    remember(method_id, child.lineno, child.end_lineno or child.lineno)
        elif isinstance(item, ast.Assign):
            for target in item.targets:
                if isinstance(target, ast.Name):
                    _add_symbol(nodes, edges, rel, file_id, target.id, item.lineno, "variable", item.end_lineno)

    def owner(line: int) -> str:
        chosen = file_id
        best = -1
        for start, end, symbol_id in symbols:
            if start <= line <= end and start >= best:
                chosen = symbol_id
                best = start
        return chosen

    for item in ast.walk(tree):
        if isinstance(item, ast.Import):
            for alias in item.names:
                edges.append(
                    edge(
                        file_id,
                        f"module:{alias.name}",
                        "imports",
                        "EXTRACTED",
                        rel,
                        line=item.lineno,
                        module=alias.name,
                    )
                )
        elif isinstance(item, ast.ImportFrom):
            module = item.module or "."
            names = [alias.name for alias in item.names]
            edges.append(
                edge(
                    file_id,
                    f"module:{module}",
                    "imports",
                    "EXTRACTED",
                    rel,
                    line=item.lineno,
                    module=module,
                    names=names,
                    level=item.level,
                )
            )
        elif isinstance(item, ast.Call):
            name = _call_name(item.func)
            if not name:
                continue
            edges.append(
                edge(
                    owner(item.lineno),
                    f"name:{name}",
                    "calls",
                    "EXTRACTED",
                    rel,
                    line=item.lineno,
                    callee=name,
                    attr=isinstance(item.func, ast.Attribute),
                )
            )


JS_CALL_RE = re.compile(r"\b([A-Za-z_$][\w$]*)\s*\(")
JS_ROUTE_RE = re.compile(
    r"""\b(?:app|router|server)\.(get|post|put|patch|delete)\s*\(\s*['"]([^'"]+)['"]""",
    re.IGNORECASE,
)
JS_SKIP_CALLS = {
    "if",
    "for",
    "while",
    "switch",
    "catch",
    "function",
    "return",
    "typeof",
    "await",
    "new",
}


def _extract_js(rel: str, text: str, nodes: list[Node], edges: list[Edge], file_id: str) -> None:
    symbols: list[tuple[int, str]] = []
    for match in JS_SYMBOL_RE.finditer(text):
        line = text.count("\n", 0, match.start()) + 1
        kind = "class" if "class " in match.group(0) else "function"
        symbol_id = _add_symbol(nodes, edges, rel, file_id, match.group(1), line, kind)
        symbols.append((line, symbol_id))
    for match in IMPORT_RE.finditer(text):
        line = text.count("\n", 0, match.start()) + 1
        edges.append(
            edge(file_id, f"module:{match.group(1)}", "imports", "EXTRACTED", rel, line=line, module=match.group(1))
        )
    for match in JS_ROUTE_RE.finditer(text):
        line = text.count("\n", 0, match.start()) + 1
        verb = match.group(1).upper()
        path = match.group(2)
        route_id = f"route:{rel}:{verb}:{path}:{line}"
        nodes.append(
            {
                "id": route_id,
                "kind": "route",
                "label": f"{verb} {path}",
                "path": rel,
                "line": line,
                "text": f"{verb} {path}",
                "semantic": "skipped",
            }
        )
        edges.append(edge(file_id, route_id, "contains", "EXTRACTED", rel, line=line))
    for match in JS_CALL_RE.finditer(text):
        name = match.group(1)
        if name in JS_SKIP_CALLS:
            continue
        line = text.count("\n", 0, match.start()) + 1
        owner = file_id
        for start, symbol_id in symbols:
            if start <= line:
                owner = symbol_id
        attr = match.start() > 0 and text[match.start() - 1] == "."
        edges.append(edge(owner, f"name:{name}", "calls", "EXTRACTED", rel, line=line, callee=name, attr=attr))


def _extract_markdown(root: Path, rel: str, text: str, nodes: list[Node], edges: list[Edge], file_id: str) -> None:
    for match in MD_HEADING_RE.finditer(text):
        line = text.count("\n", 0, match.start()) + 1
        title = match.group(2).strip()
        heading_id = f"heading:{rel}:{line}"
        nodes.append(
            {
                "id": heading_id,
                "kind": "heading",
                "label": title,
                "path": rel,
                "line": line,
                "text": title,
                "level": len(match.group(1)),
                "semantic": "skipped",
            }
        )
        edges.append(edge(file_id, heading_id, "contains", "EXTRACTED", rel, line=line))
    for match in MD_LINK_RE.finditer(text):
        target = _resolve_local(root, rel, match.group(2))
        if target:
            edges.append(edge(file_id, f"file:{target}", "links", "EXTRACTED", rel))
        else:
            edges.append(edge(file_id, f"url:{match.group(2).strip()}", "links", "EXTRACTED", rel))
    lower = rel.replace("\\", "/").lower()
    if lower.endswith("/skill.md") or lower == "skill.md":
        nodes[0]["kind"] = "skill"
        nodes[0]["file_kind"] = "skill"
    if "/.cursor/rules/" in f"/{lower}" or lower.endswith(".mdc"):
        nodes[0]["kind"] = "rule"
        nodes[0]["file_kind"] = "rule"


def _extract_html(root: Path, rel: str, text: str, nodes: list[Node], edges: list[Edge], file_id: str) -> None:
    title = HTML_TITLE_RE.search(text)
    if title:
        nodes[0]["label"] = clip(title.group(1), 200)
    for match in HTML_HREF_RE.finditer(text):
        target = _resolve_local(root, rel, match.group(1))
        if target:
            edges.append(edge(file_id, f"file:{target}", "links", "EXTRACTED", rel))


def _extract_css(root: Path, rel: str, text: str, edges: list[Edge], file_id: str) -> None:
    for match in CSS_IMPORT_RE.finditer(text):
        target = _resolve_local(root, rel, match.group(1))
        if target:
            edges.append(edge(file_id, f"file:{target}", "imports", "EXTRACTED", rel))


def _extract_json(rel: str, text: str, nodes: list[Node], edges: list[Edge], file_id: str) -> None:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return
    if isinstance(data, dict):
        for key in list(data)[:80]:
            _add_symbol(nodes, edges, rel, file_id, str(key), 1, "key")


def _extract_links(root: Path, rel: str, text: str, edges: list[Edge], file_id: str) -> None:
    for match in MD_LINK_RE.finditer(text):
        target = _resolve_local(root, rel, match.group(2))
        if target:
            edges.append(edge(file_id, f"file:{target}", "links", "EXTRACTED", rel))


def _extract_shortcuts(rel: str, text: str, nodes: list[Node], edges: list[Edge], file_id: str) -> None:
    for match in SHORTCUT_COMMENT_RE.finditer(text):
        line = text.count("\n", 0, match.start()) + 1
        marker = match.group(1).lower()
        body = match.group(2).strip()
        if not body:
            continue
        if "," in body:
            ceiling, upgrade = [part.strip() for part in body.split(",", 1)]
        else:
            ceiling, upgrade = body, ""
        shortcut_id = f"shortcut:{rel}:{line}"
        nodes.append(
            {
                "id": shortcut_id,
                "kind": "shortcut",
                "label": f"{marker}: {clip(body, 160)}",
                "path": rel,
                "line": line,
                "text": body,
                "marker": marker,
                "ceiling": ceiling,
                "upgrade": upgrade,
                "no_trigger": not bool(upgrade),
                "semantic": "skipped",
            }
        )
        edges.append(edge(file_id, shortcut_id, "contains", "EXTRACTED", rel, line=line))
