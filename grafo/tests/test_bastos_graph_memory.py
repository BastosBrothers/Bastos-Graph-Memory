"""Pruebas unitarias de Bastos Graph Memory — BastosBrothers.sa."""

from __future__ import annotations

import io
import json
import os
import stat
import struct
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
import zlib
from contextlib import redirect_stdout
from pathlib import Path

from grafo import __author__, __project__
from grafo.cli import main as cli_main
from grafo.desktop import create_desktop_server, graph_payload, inspect_project, register_project, unregister_project
from grafo.doctor import run_doctor
from grafo.documents import read_document, read_embedded_metadata
from grafo.install import BACKUP_FILENAME, install_into, restore_rules
from grafo.link import _module_candidates
from grafo.mcp import call_tool
from grafo.memory import forget, recall, remember
from grafo.policy import audit_context, check_task, debt_ledger, execution_mode, review_context
from grafo.refresh import refresh
from grafo.security import is_sensitive_path
from grafo.store import load_graph
from grafo.updater import apply_archive, read_installed_meta
from grafo.workflow import flow_complete, flow_freeze, flow_reset, flow_start, flow_status


class BastosGraphMemoryTests(unittest.TestCase):
    def _make_sample_repo(self, root: Path) -> None:
        (root / "app.py").write_text(
            "def parse_date(raw: str) -> str:\n"
            "    # shortcut: solo ISO YYYY-MM-DD, ampliar si llegan fechas locales\n"
            "    return raw.strip()\n"
            "\n"
            "def unused_helper() -> int:\n"
            "    return 42\n",
            encoding="utf-8",
        )
        (root / "caller.py").write_text(
            "from app import parse_date\n"
            "\n"
            "def handle_request(raw: str) -> str:\n"
            "    return parse_date(raw)\n",
            encoding="utf-8",
        )
        (root / "other.py").write_text(
            "def parse_date(raw: str) -> str:\n"
            "    # shortcut: copia sin trigger\n"
            "    return raw\n",
            encoding="utf-8",
        )
        (root / "README.md").write_text(
            "# Docs\n"
            "# shortcut: esto es markdown y no debe entrar al ledger\n",
            encoding="utf-8",
        )

    def test_project_identity_and_vendor(self) -> None:
        self.assertEqual(__project__, "Bastos Graph Memory")
        self.assertEqual(__author__, "BastosBrothers.sa")

    def test_mode_persistence_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            default_info = execution_mode(root)
            self.assertEqual(default_info["mode"], "full")
            self.assertEqual(default_info["project"], "Bastos Graph Memory")
            self.assertEqual(default_info["vendor"], "BastosBrothers.sa")
            self.assertTrue(default_info["active"])

            ultra = execution_mode(root, level="ultra")
            self.assertEqual(ultra["mode"], "ultra")
            self.assertEqual(execution_mode(root)["mode"], "ultra")

            off = execution_mode(root, level="off")
            self.assertFalse(off["active"])

            with self.assertRaises(ValueError):
                execution_mode(root, level="invalid")

    def test_shortcuts_debt_check_review_and_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make_sample_repo(root)
            refresh(root, semantic=False, force=True)
            graph = load_graph(root)

            debt = debt_ledger(root, graph)
            self.assertEqual(debt["count"], 2)
            self.assertEqual(debt["no_trigger_count"], 1)
            self.assertEqual(debt["summary"], "2 marcadores, 1 sin disparador.")
            paths = {item["path"]: item for item in debt["items"]}
            self.assertNotIn("README.md", paths)
            self.assertEqual(paths["app.py"]["line"], 2)
            self.assertFalse(paths["app.py"]["no_trigger"])
            self.assertEqual(paths["other.py"]["line"], 2)
            self.assertTrue(paths["other.py"]["no_trigger"])

            pre = check_task(root, graph, "parse_date", target="parse_date")
            self.assertEqual(pre["mode"], "full")
            self.assertTrue(any(item["path"] == "app.py" for item in pre["reusable"]))
            self.assertIn("caller.py", pre["scope"]["touched_files"])
            self.assertTrue(len(pre["active_shortcuts"]) >= 1)

            rev = review_context(root, graph, files=["app.py"])
            self.assertEqual(rev["changed"], ["app.py"])
            self.assertTrue(
                any(item["caller_path"] == "caller.py" for item in rev["external_callers"]),
                "Debe detectar llamadores externos fuera del diff",
            )
            self.assertTrue(any(item["label"] == "unused_helper" for item in rev["dead_in_scope"]))
            self.assertEqual(len(rev["shortcuts_in_scope"]), 1)

            aud = audit_context(root, graph)
            self.assertEqual(aud["debt"]["count"], 2)
            self.assertTrue(any(item["name"] == "parse_date" for item in aud["duplicate_symbols"]))

    def test_cli_and_mcp_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make_sample_repo(root)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main(["--root", str(root), "mode", "lite"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["mode"], "lite")
            self.assertEqual(payload["vendor"], "BastosBrothers.sa")

            buf_text = io.StringIO()
            with redirect_stdout(buf_text):
                rc_debt = cli_main(["--root", str(root), "--text", "debt"])
            self.assertEqual(rc_debt, 0)
            self.assertIn("2 marcadores, 1 sin disparador.", buf_text.getvalue())

            prev_env = os.environ.get("GRAFO_ROOT")
            os.environ["GRAFO_ROOT"] = str(root)
            try:
                mcp_mode = call_tool("mode", {})
                self.assertEqual(mcp_mode["mode"], "lite")
                mcp_pre = call_tool("check", {"task": "parse_date", "target": "parse_date"})
                self.assertIn("caller.py", mcp_pre["scope"]["touched_files"])
                mcp_debt = call_tool("debt", {})
                self.assertEqual(mcp_debt["count"], 2)
            finally:
                if prev_env is None:
                    os.environ.pop("GRAFO_ROOT", None)
                else:
                    os.environ["GRAFO_ROOT"] = prev_env

    def test_persistent_memory_and_check_integration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.py").write_text("def login(u):\n    return bool(u)\n", encoding="utf-8")
            saved = remember(
                root,
                "Autenticación JWT",
                "Usar tokens cortos de 15m con refresh rotatorio.",
                kind="architecture",
                tags=["auth", "jwt"],
                files=["auth.py"],
            )
            self.assertEqual(saved["action"], "saved")
            self.assertEqual(saved["entry"]["id"], "M001")

            updated = remember(root, "Autenticación JWT", "Usar tokens de 10m con refresh rotatorio.")
            self.assertEqual(updated["action"], "updated")
            self.assertEqual(updated["total"], 1)

            rec = recall(root, "jwt auth")
            self.assertEqual(len(rec["matches"]), 1)
            self.assertIn("10m", rec["matches"][0]["decision"])

            refresh(root, semantic=False, force=True)
            chk = check_task(root, load_graph(root), "jwt login", target="login")
            self.assertEqual(len(chk["related_memories"]), 1)
            self.assertEqual(chk["related_memories"][0]["id"], "M001")

            fg = forget(root, "M001")
            self.assertEqual(fg["removed"], 1)
            self.assertEqual(recall(root)["total"], 0)

    def test_deterministic_workflow_freeze_and_drift_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f = root / "service.py"
            f.write_text("def calc(x):\n    return x * 2\n", encoding="utf-8")

            s0 = flow_status(root)
            self.assertEqual(s0["state"], "Idle")

            s1 = flow_start(root, "Ajustar cálculo", risk="high", scope="inline")
            self.assertEqual(s1["state"], "Working")
            self.assertTrue(s1["review_profile"]["independent_verifier"])

            s2 = flow_freeze(root, ["service.py"])
            self.assertEqual(s2["state"], "Checking")
            self.assertTrue(s2["candidate_intact"])

            # Modificar archivo tras congelar debe disparar detección de drift
            f.write_text("def calc(x):\n    return x * 3\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                flow_complete(root, outcome="ready")

            # Recongelar y cerrar en Ready
            flow_freeze(root, ["service.py"])
            s3 = flow_complete(root, outcome="ready", note="verificado")
            self.assertEqual(s3["state"], "Ready")
            self.assertEqual(flow_reset(root)["state"], "Idle")

    def test_security_denylist_snapshots_and_doctor(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        self.assertTrue(is_sensitive_path(".env"))
        self.assertTrue(is_sensitive_path(".env.production"))
        self.assertFalse(is_sensitive_path(".env.example"))
        self.assertTrue(is_sensitive_path("/home/u/.ssh/id_rsa"))
        self.assertTrue(is_sensitive_path("certs/private.pem"))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").write_text("API_KEY=secreto\n", encoding="utf-8")
            (root / "AGENTS.md").write_text("# Config previa\n", encoding="utf-8")
            (root / "app.py").write_text("def ok():\n    return True\n", encoding="utf-8")

            blocked = read_document(root, ".env")
            self.assertEqual(blocked["status"], "blocked")
            self.assertTrue(blocked["blocked"])
            self.assertEqual(blocked["tokens_used"], 0)

            inst = install_into(repo_root, root, build_index=True)
            self.assertIsNotNone(inst["snapshot"])
            self.assertTrue((root / inst["snapshot"] / "AGENTS.md").is_file())
            self.assertTrue((root / ".claude" / "settings.json").is_file())
            self.assertTrue((root / ".clinerules" / "bastos-graph-memory.md").is_file())
            self.assertTrue((root / ".kiro" / "steering" / "bastos-graph-memory.md").is_file())
            self.assertTrue((root / ".trae" / "rules" / "bastos-graph-memory.md").is_file())

            # .env nunca debe entrar al grafo
            indexed = {n.get("path") for n in load_graph(root)["nodes"]}
            self.assertNotIn(".env", indexed)

            doc = run_doctor(root)
            self.assertTrue(doc["healthy"])
            self.assertEqual(doc["issues"], [])

            backup = root / BACKUP_FILENAME
            if backup.exists():
                os.chmod(backup, stat.S_IREAD | stat.S_IWRITE)

    def test_relative_parent_imports_and_out_gitignore(self) -> None:
        candidates = _module_candidates("../../shared/date", "src/a/b/view.ts")
        self.assertIn("src/shared/date.ts", candidates)
        self.assertFalse(any(".." in item for item in candidates))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make_sample_repo(root)
            refresh(root, semantic=False, force=True)
            out_gi = root / "grafo" / "out" / ".gitignore"
            self.assertTrue(out_gi.is_file())
            self.assertEqual(out_gi.read_text(encoding="utf-8").strip(), "*")

    def test_install_restore_rules_and_readonly_backup(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            (target / "AGENTS.md").write_text("# Reglas propias del proyecto\n", encoding="utf-8")
            (target / ".mcp.json").write_text(
                json.dumps({"mcpServers": {"otro": {"command": "echo", "args": ["ok"]}}}),
                encoding="utf-8",
            )
            (target / ".gitignore").write_text("node_modules/\n", encoding="utf-8")
            (target / "main.py").write_text("def greet():\n    return 'hola'\n", encoding="utf-8")

            first = install_into(repo_root, target, build_index=True)
            self.assertTrue(first["copied_grafo"])
            self.assertTrue(first["index_built"])
            self.assertTrue(first["backup_updated"])
            self.assertIn("AGENTS.md", first["agent_files_updated"])
            self.assertIn(".mcp.json", first["mcp_files_updated"])
            self.assertTrue((target / "grafo" / "policy.py").is_file())
            self.assertTrue((target / ".cursor" / "rules" / "11-bastos-graph-memory-gobernanza.mdc").is_file())
            self.assertTrue((target / ".github" / "workflows" / "bastos-graph-memory-update.yml").is_file())

            backup = target / BACKUP_FILENAME
            self.assertTrue(backup.is_file())
            self.assertFalse(bool(backup.stat().st_mode & stat.S_IWRITE))

            agents_text = (target / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("# Reglas propias del proyecto", agents_text)
            self.assertIn("Bastos Graph Memory", agents_text)
            self.assertIn("BastosBrothers.sa", agents_text)
            self.assertIn("Python 3.12", agents_text)

            mcp_data = json.loads((target / ".mcp.json").read_text(encoding="utf-8"))
            self.assertIn("otro", mcp_data["mcpServers"])
            self.assertIn("bastos-graph-memory", mcp_data["mcpServers"])

            # Simular borrado de una regla y verificar reposición inmediata
            (target / ".cursor" / "rules" / "11-bastos-graph-memory-gobernanza.mdc").unlink()
            (target / "GEMINI.md").unlink()
            restored = restore_rules(target)
            self.assertIn(".cursor/rules/11-bastos-graph-memory-gobernanza.mdc", restored["restored"])
            self.assertIn("GEMINI.md", restored["restored"])
            self.assertTrue((target / ".cursor" / "rules" / "11-bastos-graph-memory-gobernanza.mdc").is_file())
            self.assertTrue((target / ".github" / "workflows" / "bastos-graph-memory-update.yml").is_file())
            self.assertTrue((target / "GEMINI.md").is_file())

            # Limpiar permiso solo lectura del backup temporal para que TemporaryDirectory borre en Windows
            os.chmod(backup, stat.S_IREAD | stat.S_IWRITE)

    def test_utf8_bom_python_extracts_symbols_and_routes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bom_app.py").write_bytes(
                b"\xef\xbb\xbf@app.post('/signup')\ndef signup():\n    return True\n"
            )
            refresh(root, semantic=False, force=True)
            graph = load_graph(root)
            kinds = {(n.get("kind"), n.get("label")) for n in graph["nodes"]}
            self.assertIn(("function", "signup"), kinds)
            self.assertIn(("route", "POST /signup"), kinds)

    def test_hotspot_check_and_review_stay_bounded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "core.py").write_text("def hot(x):\n    return x\n", encoding="utf-8")
            for i in range(40):
                (root / f"m{i}.py").write_text(
                    f"from core import hot\ndef f{i}():\n    return hot({i})\n",
                    encoding="utf-8",
                )
            refresh(root, semantic=False, force=True)
            graph = load_graph(root)
            pre = check_task(root, graph, "hot", target="hot")
            self.assertGreaterEqual(pre["scope"]["callers_total"], 40)
            self.assertLessEqual(len(pre["scope"]["callers"]), 20)
            self.assertLessEqual(len(pre["scope"]["touched_files"]), 20)
            rev = review_context(root, graph, files=["core.py"])
            self.assertGreaterEqual(rev["external_callers_total"], 40)
            self.assertLessEqual(len(rev["external_callers"]), 30)

    def test_updater_applies_archive_and_preserves_user_files(self) -> None:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("Bastos-Graph-Memory-main/grafo/__init__.py", '__project__ = "Bastos Graph Memory"\n')
            zf.writestr("Bastos-Graph-Memory-main/grafo/new_mod.py", "VALUE = 1\n")
            zf.writestr(
                "Bastos-Graph-Memory-main/.github/workflows/bastos-graph-memory-update.yml",
                "name: Bastos Graph Memory\n",
            )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "mi_app.py").write_text("x = 1\n", encoding="utf-8")
            res = apply_archive(root, buf.getvalue(), commit="abc123456789")
            self.assertTrue(res["updated"])
            self.assertTrue(res["workflow_updated"])
            self.assertTrue((root / "grafo" / "new_mod.py").is_file())
            self.assertTrue((root / "mi_app.py").is_file())
            self.assertEqual(read_installed_meta(root)["commit"], "abc123456789")
            os.chmod(root / BACKUP_FILENAME, stat.S_IREAD | stat.S_IWRITE)

    def test_updater_rejects_zip_slip(self) -> None:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("../escape.txt", "bad")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                apply_archive(Path(tmp), buf.getvalue(), commit="bad")

    def test_desktop_server_security_install_and_graph_view(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            reg_file = base / "projects.json"
            target = base / "mi_proyecto"
            target.mkdir()
            (target / "app.py").write_text("def saludar():\n    return 'hola'\n", encoding="utf-8")

            # Sin instalar: inspect marca installed=False y graph_payload no crea archivos
            before = inspect_project(target, source_root=repo_root)
            self.assertFalse(before["installed"])
            with self.assertRaises(ValueError):
                graph_payload(target)
            self.assertFalse((target / "grafo").exists())

            server, token = create_desktop_server(repo_root, port=0, reg_path=reg_file)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                # GET / sirve la interfaz de Bastos Graph Memory
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as resp:
                    html = resp.read().decode("utf-8")
                    self.assertIn("Bastos Graph Memory", html)
                    self.assertIn("BastosBrothers.sa", html)

                # POST sin token CSRF debe devolver 403
                bad_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/projects/add",
                    data=json.dumps({"path": str(target)}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_req, timeout=5)
                self.assertEqual(ctx.exception.code, 403)

                # POST con token válido instala Bastos Graph Memory en el proyecto seleccionado
                inst_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/projects/install",
                    data=json.dumps({"path": str(target)}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-BGM-Token": token},
                    method="POST",
                )
                with urllib.request.urlopen(inst_req, timeout=15) as resp:
                    inst_data = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(inst_data["ok"])
                    self.assertTrue(inst_data["item"]["installed"])
                    self.assertTrue(inst_data["item"]["rules_ok"])

                # GET /api/graph devuelve los nodos del proyecto recién instalado
                q = urllib.request.quote(str(target))
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/graph?path={q}", timeout=10) as resp:
                    gdata = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(gdata["ok"])
                    self.assertTrue(any(n["label"] == "saludar" for n in gdata["nodes"]))

                # Registro y eliminación de la lista (sin borrar archivos)
                register_project(target, reg_file)
                unregister_project(str(target), reg_file)
                self.assertTrue((target / "app.py").is_file())
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)
                backup = target / BACKUP_FILENAME
                if backup.exists():
                    os.chmod(backup, stat.S_IREAD | stat.S_IWRITE)

    def _make_minimal_png(self, width: int = 16, height: int = 12) -> bytes:
        def chunk(ctype: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)

        ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
        raw_rows = b"".join(b"\x00" + b"\x00\x00\x00" * width for _ in range(height))
        idat = zlib.compress(raw_rows)
        return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")

    def _make_minimal_jpeg(self, width: int = 24, height: int = 18) -> bytes:
        sof0 = struct.pack(">BHHB", 8, height, width, 1) + b"\x01\x11\x00"
        return b"\xff\xd8\xff\xc0" + struct.pack(">H", len(sof0) + 2) + sof0 + b"\xff\xd9"

    def _make_minimal_docx(self, path: Path, title: str, text: str) -> None:
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr(
                "docProps/core.xml",
                f'<?xml version="1.0" encoding="UTF-8"?>'
                f'<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                f'xmlns:dc="http://purl.org/dc/elements/1.1/">'
                f"<dc:title>{title}</dc:title><dc:creator>BastosBrothers.sa</dc:creator></cp:coreProperties>",
            )
            zf.writestr(
                "word/document.xml",
                f'<?xml version="1.0" encoding="UTF-8"?>'
                f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>",
            )

    def test_document_reader_ignores_excel_embeds_png_jpeg_and_caches_docx_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Excel y archivos complejos se ignoran completamente
            excel = root / "finanzas.xlsx"
            excel.write_bytes(b"PK\x03\x04fake-excel")
            res_xlsx = read_document(root, "finanzas.xlsx")
            self.assertEqual(res_xlsx["status"], "ignored")
            self.assertTrue(res_xlsx["ignored"])
            self.assertFalse(res_xlsx["needs_full_read"])
            self.assertEqual(res_xlsx["tokens_used"], 0)

            # 2. PNG: extrae dimensiones, embebe BGM_Metadata y en la 2a lectura no reanaliza
            png = root / "diagrama.png"
            png.write_bytes(self._make_minimal_png(32, 20))
            first_png = read_document(root, "diagrama.png", embed=True)
            self.assertEqual(first_png["source"], "analyzed")
            self.assertFalse(first_png["reused"])
            self.assertTrue(first_png["embedded"])
            self.assertEqual(first_png["dimensions"], "PNG 32x20")
            self.assertIsNotNone(read_embedded_metadata(png))

            second_png = read_document(root, "diagrama.png", embed=True)
            self.assertEqual(second_png["source"], "embedded_metadata")
            self.assertTrue(second_png["reused"])
            self.assertEqual(second_png["dimensions"], "PNG 32x20")

            # 3. JPEG: extrae dimensiones, embebe segmento COM y reutiliza metadata sin releer
            jpg = root / "foto.jpg"
            jpg.write_bytes(self._make_minimal_jpeg(40, 30))
            first_jpg = read_document(root, "foto.jpg", embed=True)
            self.assertTrue(first_jpg["embedded"])
            self.assertEqual(first_jpg["dimensions"], "JPEG 40x30")
            second_jpg = read_document(root, "foto.jpg", embed=True)
            self.assertEqual(second_jpg["source"], "embedded_metadata")
            self.assertTrue(second_jpg["reused"])

            # 4. DOCX: extrae texto y metadatos con stdlib (needs_full_read=False) y cachea por hash
            docx = root / "especificacion.docx"
            self._make_minimal_docx(
                docx,
                "Manual Bastos Graph Memory",
                "Arquitectura local de Bastos Graph Memory para ahorrar tokens sin leer binarios.",
            )
            first_docx = read_document(root, "especificacion.docx", embed=True)
            self.assertEqual(first_docx["title"], "Manual Bastos Graph Memory")
            self.assertFalse(first_docx["needs_full_read"])
            self.assertIn("ahorrar tokens", first_docx["summary"])
            second_docx = read_document(root, "especificacion.docx", embed=True)
            self.assertEqual(second_docx["source"], "cache")
            self.assertTrue(second_docx["reused"])

            # 5. PDF con texto legible vs PDF sin texto (escaneado -> needs_full_read=True)
            pdf_ok = root / "guia.pdf"
            pdf_ok.write_bytes(
                b"%PDF-1.4\n1 0 obj << /Type /Page >> endobj\n"
                b"2 0 obj << /Title (Guia Oficial) >> endobj\n"
                b"3 0 obj << >> stream\nBT (Documento oficial de Bastos Graph Memory con contexto completo para evitar gasto de tokens.) Tj ET\nendstream endobj\n%%EOF\n"
            )
            res_pdf_ok = read_document(root, "guia.pdf", embed=True)
            self.assertFalse(res_pdf_ok["needs_full_read"])
            self.assertIn("Documento oficial de Bastos Graph Memory", res_pdf_ok["summary"])

            pdf_scan = root / "escaneado.pdf"
            pdf_scan.write_bytes(b"%PDF-1.4\n1 0 obj << /Type /Page >> endobj\n%%EOF\n")
            res_pdf_scan = read_document(root, "escaneado.pdf", embed=True)
            self.assertTrue(res_pdf_scan["needs_full_read"])

            # 6. El grafo ignora Excel durante refresh e indexa DOCX con metadata
            refresh(root, semantic=False, force=True)
            graph = load_graph(root)
            indexed_paths = {n.get("path") for n in graph["nodes"]}
            self.assertNotIn("finanzas.xlsx", indexed_paths)
            self.assertIn("especificacion.docx", indexed_paths)

            # 7. CLI `read` y MCP `read_doc`
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main(["--root", str(root), "read", "diagrama.png"])
            self.assertEqual(rc, 0)
            cli_data = json.loads(buf.getvalue())
            self.assertEqual(cli_data["source"], "embedded_metadata")

            prev_env = os.environ.get("GRAFO_ROOT")
            os.environ["GRAFO_ROOT"] = str(root)
            try:
                mcp_res = call_tool("read_doc", {"path": "finanzas.xlsx"})
                self.assertTrue(mcp_res["ignored"])
            finally:
                if prev_env is None:
                    os.environ.pop("GRAFO_ROOT", None)
                else:
                    os.environ["GRAFO_ROOT"] = prev_env

    def test_persistent_memory_and_check_integration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.py").write_text("def login(u):\n    return bool(u)\n", encoding="utf-8")
            saved = remember(
                root,
                "Autenticación JWT",
                "Usar tokens cortos de 15m con refresh rotatorio.",
                kind="architecture",
                tags=["auth", "jwt"],
                files=["auth.py"],
            )
            self.assertEqual(saved["action"], "saved")
            self.assertEqual(saved["entry"]["id"], "M001")

            updated = remember(root, "Autenticación JWT", "Usar tokens de 10m con refresh rotatorio.")
            self.assertEqual(updated["action"], "updated")
            self.assertEqual(updated["total"], 1)

            rec = recall(root, "jwt auth")
            self.assertEqual(len(rec["matches"]), 1)
            self.assertIn("10m", rec["matches"][0]["decision"])

            refresh(root, semantic=False, force=True)
            chk = check_task(root, load_graph(root), "jwt login", target="login")
            self.assertEqual(len(chk["related_memories"]), 1)
            self.assertEqual(chk["related_memories"][0]["id"], "M001")

            fg = forget(root, "M001")
            self.assertEqual(fg["removed"], 1)
            self.assertEqual(recall(root)["total"], 0)

    def test_deterministic_workflow_freeze_and_drift_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f = root / "service.py"
            f.write_text("def calc(x):\n    return x * 2\n", encoding="utf-8")

            s0 = flow_status(root)
            self.assertEqual(s0["state"], "Idle")

            s1 = flow_start(root, "Ajustar cálculo", risk="high", scope="inline")
            self.assertEqual(s1["state"], "Working")
            self.assertTrue(s1["review_profile"]["independent_verifier"])

            s2 = flow_freeze(root, ["service.py"])
            self.assertEqual(s2["state"], "Checking")
            self.assertTrue(s2["candidate_intact"])

            # Modificar archivo tras congelar debe disparar detección de drift
            f.write_text("def calc(x):\n    return x * 3\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                flow_complete(root, outcome="ready")

            # Recongelar y cerrar en Ready
            flow_freeze(root, ["service.py"])
            s3 = flow_complete(root, outcome="ready", note="verificado")
            self.assertEqual(s3["state"], "Ready")
            self.assertEqual(flow_reset(root)["state"], "Idle")

    def test_security_denylist_snapshots_and_doctor(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        self.assertTrue(is_sensitive_path(".env"))
        self.assertTrue(is_sensitive_path(".env.production"))
        self.assertFalse(is_sensitive_path(".env.example"))
        self.assertTrue(is_sensitive_path("/home/u/.ssh/id_rsa"))
        self.assertTrue(is_sensitive_path("certs/private.pem"))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").write_text("API_KEY=secreto\n", encoding="utf-8")
            (root / "AGENTS.md").write_text("# Config previa\n", encoding="utf-8")
            (root / "app.py").write_text("def ok():\n    return True\n", encoding="utf-8")

            blocked = read_document(root, ".env")
            self.assertEqual(blocked["status"], "blocked")
            self.assertTrue(blocked["blocked"])
            self.assertEqual(blocked["tokens_used"], 0)

            inst = install_into(repo_root, root, build_index=True)
            self.assertIsNotNone(inst["snapshot"])
            self.assertTrue((root / inst["snapshot"] / "AGENTS.md").is_file())
            self.assertTrue((root / ".claude" / "settings.json").is_file())
            self.assertTrue((root / ".clinerules" / "bastos-graph-memory.md").is_file())
            self.assertTrue((root / ".kiro" / "steering" / "bastos-graph-memory.md").is_file())
            self.assertTrue((root / ".trae" / "rules" / "bastos-graph-memory.md").is_file())

            # .env nunca debe entrar al grafo
            indexed = {n.get("path") for n in load_graph(root)["nodes"]}
            self.assertNotIn(".env", indexed)

            doc = run_doctor(root)
            self.assertTrue(doc["healthy"])
            self.assertEqual(doc["issues"], [])

            backup = root / BACKUP_FILENAME
            if backup.exists():
                os.chmod(backup, stat.S_IREAD | stat.S_IWRITE)


if __name__ == "__main__":
    unittest.main()
