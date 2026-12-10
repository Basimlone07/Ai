"""
Automated Test Suite for BASIM'S AI Production Readiness Verification.
Tests all backend modules, REST endpoints, SSE streams, cancellation,
regeneration safety, SQLite concurrency, message deletion, and credential sanitization.
"""

import os
import sys
import json
import unittest
import sqlite3
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, MagicMock
from concurrent.futures import ThreadPoolExecutor

# Ensure project path is in sys.path
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

import database
import storage_report
import ai_service
import provider_service
import app as flask_app_module


class TestBasimsAI(unittest.TestCase):
    def test_retention_preview_is_read_only(self):
        from datetime import datetime, timezone
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "retention.db")
            database.init_db(path)
            with database.get_db_connection(path) as conn:
                for identifier, date in (("old", "2026-01-01T00:00:00Z"),
                                         ("recent", "2026-12-09T00:00:00Z"),
                                         ("invalid", "unknown")):
                    conn.execute("INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                                 (identifier, "Synthetic", date, date))
                conn.execute("INSERT INTO messages VALUES (?, ?, ?, ?, ?)",
                             ("message", "old", "user", "Synthetic", "2026-01-01"))
                conn.commit()
            before = Path(path).read_bytes()
            report = storage_report.retention_report(path, now=datetime(2026, 12, 10, tzinfo=timezone.utc))
            self.assertEqual(report["inactive_conversations"], 1)
            self.assertEqual(report["unrecognized_dates"], 1)
            self.assertEqual((report["conversations"], report["messages"], report["deleted"]), (3, 1, 0))
            self.assertEqual(Path(path).read_bytes(), before)
            self.assertNotIn("Synthetic", json.dumps(report))

    def test_retention_rejects_invalid_window_and_missing_database(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "missing.db")
            for days in (0, -1, True, 36501):
                with self.assertRaises(ValueError):
                    storage_report.retention_report(path, days)
            with self.assertRaises(FileNotFoundError):
                storage_report.retention_report(path)
            self.assertFalse(os.path.exists(path))

    @classmethod
    def setUpClass(cls):
        cls.test_db_dir = tempfile.TemporaryDirectory(prefix="basims-ai-tests-")
        cls.test_db_path = os.path.join(cls.test_db_dir.name, "test_basims_ai.db")
        os.environ["DATABASE_PATH"] = cls.test_db_path
        os.environ["NVIDIA_API_KEY"] = "nvidia-test-key"
        flask_app_module.app.config["TESTING"] = True
        flask_app_module.app.config["ALLOW_UNAUTHENTICATED_TESTS"] = True
        cls.client = flask_app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.test_db_dir.cleanup()

    def setUp(self):
        flask_app_module.request_limits = flask_app_module.RequestLimits()
        database.init_db(self.test_db_path)

    def test_regeneration_save_failure_rolls_back_both_modes(self):
        for streaming in (False, True):
            with self.subTest(streaming=streaming):
                conv = database.create_conversation("Synthetic rollback")
                database.add_message(conv["id"], "user", "test")
                old = database.add_message(conv["id"], "assistant", "saved answer")
                with database.get_db_connection() as conn:
                    conn.execute("CREATE TRIGGER reject_replacement BEFORE INSERT ON messages WHEN NEW.role = 'assistant' BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END")
                    conn.commit()
                try:
                    with patch("provider_service.get_provider") as factory:
                        factory.return_value.generate.return_value = "replacement"
                        factory.return_value.stream.return_value = iter(["replacement"])
                        response = self.client.post("/api/chat/regenerate", json={"conversation_id": conv["id"], "stream": streaming})
                        body = response.get_data(as_text=True)
                        self.assertIn('error', body)
                        response.close()
                    self.assertEqual(database.get_message(old["id"])["content"], "saved answer")
                    self.assertEqual(len(database.get_messages(conv["id"])), 2)
                finally:
                    with database.get_db_connection() as conn:
                        conn.execute("DROP TRIGGER reject_replacement")
                        conn.commit()

    def test_atomic_replacement_rolls_back_after_insert(self):
        conv = database.create_conversation("Synthetic rollback after insert")
        old = database.add_message(conv["id"], "assistant", "saved answer")
        with database.get_db_connection() as conn:
            conn.execute("CREATE TRIGGER reject_touch BEFORE UPDATE ON conversations BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END")
            conn.commit()
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                database.replace_assistant_message(conv["id"], old["id"], "replacement")
            self.assertEqual(database.get_messages(conv["id"]), [old])
        finally:
            with database.get_db_connection() as conn:
                conn.execute("DROP TRIGGER reject_touch")
                conn.commit()

    def test_upstream_exception_chain_not_logged(self):
        def failure(*args):
            try:
                raise RuntimeError("SYNTHETIC_PRIVATE_UPSTREAM_BODY")
            except RuntimeError as cause:
                raise ai_service.AIServiceError("Provider unavailable") from cause
        conv = database.create_conversation("Synthetic log test")
        database.add_message(conv["id"], "user", "test")
        database.add_message(conv["id"], "assistant", "saved")
        for url, payload in (("/api/chat", {"message": "test", "stream": False}),
                             ("/api/chat/regenerate", {"conversation_id": conv["id"], "stream": False})):
            with patch("provider_service.get_provider") as factory:
                factory.return_value.generate.side_effect = failure
                with self.assertLogs("basims_ai", level="WARNING") as logs:
                    response = self.client.post(url, json=payload)
                self.assertEqual(response.status_code, 502)
                self.assertNotIn("SYNTHETIC_PRIVATE_UPSTREAM_BODY", " ".join(logs.output))
                self.assertTrue(all(record.exc_info is None for record in logs.records))

    def test_request_limits_cover_all_ai_routes(self):
        from rate_limit import RequestLimits
        with patch.object(flask_app_module, "request_limits", RequestLimits(ai_limit=1)):
            with patch("provider_service.get_provider") as provider:
                self.client.post("/api/chat", json={})
                for path in ("/api/chat", "/api/chat/regenerate", "/api/test-connection"):
                    response = self.client.post(path, json={})
                    self.assertEqual(response.status_code, 429)
                    self.assertIn("Retry-After", response.headers)
                provider.assert_not_called()

    def test_request_limits_expire_and_are_thread_safe(self):
        from rate_limit import RequestLimits
        clock = MagicMock(return_value=0.0)
        limits = RequestLimits(login_limit=3, ai_limit=3, clock=clock)
        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(lambda _: limits.check("ai"), range(30)))
        self.assertEqual(outcomes.count(0), 3)
        self.assertEqual(len(limits.events["ai"]), 3)
        clock.return_value = 60.0
        self.assertEqual(limits.check("ai"), 0)

    def test_production_database_requires_explicit_absolute_path(self):
        with patch.dict(os.environ, {"RENDER": "true"}):
            for path in ("", "relative.db"):
                with self.subTest(path=path), patch.dict(os.environ, {"DATABASE_PATH": path}):
                    with self.assertRaises(RuntimeError):
                        database.get_database_path()

    def test_missing_database_is_not_created_by_requests(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "missing.db")
            with self.assertRaises(sqlite3.OperationalError):
                with database.get_db_connection(path):
                    pass
            self.assertFalse(Path(path).exists())

    def test_production_initialization_requires_opt_in_and_preserves_history(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "new.db")
            with patch.dict(os.environ, {"RENDER": "true", "DATABASE_PATH": path, "ALLOW_DATABASE_CREATE": "false"}):
                with self.assertRaises(RuntimeError):
                    database.init_db()
                self.assertFalse(Path(path).exists())
                with patch.dict(os.environ, {"ALLOW_DATABASE_CREATE": "true"}):
                    database.init_db()
                conv = database.create_conversation("Synthetic preservation test")
                message = database.add_message(conv["id"], "user", "Synthetic test message")
                database.init_db()
                self.assertEqual(database.get_message(message["id"])["content"], "Synthetic test message")

    def test_initialization_does_not_overwrite_invalid_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "existing.db"
            original = b"not a SQLite database"
            path.write_bytes(original)
            with self.assertRaises(sqlite3.DatabaseError):
                database.init_db(str(path))
            self.assertEqual(path.read_bytes(), original)

    def test_public_api_mutations_require_csrf(self):
        app = flask_app_module.app
        with patch.dict(app.config, {"ALLOW_UNAUTHENTICATED_TESTS": False}):
            client = app.test_client()
            routes = [rule for rule in app.url_map.iter_rules() if rule.rule.startswith("/api/")]
            self.assertTrue(routes)
            self.assertEqual(client.get("/").status_code, 200)
            self.assertEqual(client.get("/api/conversations").status_code, 200)
            for rule in routes:
                url = rule.rule.replace("<conv_id>", "test-id").replace("<msg_id>", "test-id")
                for method in rule.methods - {"GET", "HEAD", "OPTIONS"}:
                    with self.subTest(url=url, method=method, access="missing-csrf"):
                        self.assertEqual(client.open(url, method=method, json={}).status_code, 403)

    # 1. Flask app starts and health check works
    def test_01_health_check(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "healthy")
        self.assertEqual(data["database"], "connected")
        self.assertTrue(data["ai_gateway_configured"])

    def test_public_visitors_have_isolated_history_and_legacy_rows_stay_hidden(self):
        import re
        legacy = database.create_conversation("Legacy private")
        database.add_message(legacy["id"], "user", "Private fixture")
        with patch.dict(flask_app_module.app.config, {"ALLOW_UNAUTHENTICATED_TESTS": False}):
            a = flask_app_module.app.test_client()
            b = flask_app_module.app.test_client()
            page = a.get("/")
            self.assertEqual(page.status_code, 200)
            self.assertEqual(a.get("/login").status_code, 302)
            csrf_a = re.search(r'data-csrf-token="([^"]+)"', page.get_data(as_text=True)).group(1)
            csrf_b = re.search(r'data-csrf-token="([^"]+)"', b.get("/").get_data(as_text=True)).group(1)
            self.assertEqual(a.post("/api/conversations", json={"title": "blocked"}).status_code, 403)
            created = a.post("/api/conversations", json={"title": "A"}, headers={"X-CSRF-Token": csrf_a})
            self.assertEqual(created.status_code, 201)
            conv_id = created.get_json()["conversation"]["id"]
            self.assertEqual([c["id"] for c in a.get("/api/conversations").get_json()["conversations"]], [conv_id])
            self.assertEqual(b.get("/api/conversations").get_json()["conversations"], [])
            self.assertEqual(b.get(f"/api/conversations/{conv_id}").status_code, 404)
            self.assertEqual(b.get(f"/api/conversations/{legacy['id']}").status_code, 404)
            headers_b = {"X-CSRF-Token": csrf_b}
            self.assertEqual(b.patch(f"/api/conversations/{conv_id}", json={"title": "stolen"}, headers=headers_b).status_code, 404)
            self.assertEqual(b.delete(f"/api/conversations/{conv_id}", headers=headers_b).status_code, 404)
            self.assertEqual(b.post("/api/chat", json={"conversation_id": conv_id, "message": "hi"}, headers=headers_b).status_code, 404)
            self.assertEqual(b.post("/api/chat/regenerate", json={"conversation_id": conv_id}, headers=headers_b).status_code, 404)
            self.assertIsNotNone(database.get_conversation(legacy["id"]))
            self.assertEqual(a.get(f"/api/conversations/{conv_id}").status_code, 200)

    def test_public_chat_stream_and_message_access_end_with_session(self):
        import re
        with patch.dict(flask_app_module.app.config, {"ALLOW_UNAUTHENTICATED_TESTS": False}):
            a = flask_app_module.app.test_client()
            b = flask_app_module.app.test_client()
            csrf_a = re.search(r'data-csrf-token="([^"]+)"', a.get("/").get_data(as_text=True)).group(1)
            csrf_b = re.search(r'data-csrf-token="([^"]+)"', b.get("/").get_data(as_text=True)).group(1)
            headers_a = {"X-CSRF-Token": csrf_a}
            created = a.post("/api/conversations", json={"title": "A"}, headers=headers_a).get_json()["conversation"]
            conv_id = created["id"]
            with patch("provider_service.get_provider") as provider:
                provider.return_value.generate.return_value = "reply"
                provider.return_value.stream.return_value = iter(["streamed ", "reply"])
                answer = a.post("/api/chat", json={"conversation_id": conv_id, "message": "hi", "stream": False}, headers=headers_a)
                self.assertEqual(answer.status_code, 200)
                msg_id = answer.get_json()["message"]["id"]
                stream = a.post("/api/chat", json={"conversation_id": conv_id, "message": "again", "stream": True}, headers=headers_a)
                self.assertEqual(stream.status_code, 200)
                self.assertIn('"type": "done"', stream.get_data(as_text=True))
                stream.close()
            self.assertEqual(b.delete(f"/api/messages/{msg_id}", headers={"X-CSRF-Token": csrf_b}).status_code, 404)
            self.assertEqual(b.get(f"/api/conversations/{conv_id}").status_code, 404)
            with a.session_transaction() as visitor_session:
                visitor_session.clear()  # Simulate session expiry or cleared browser cookies.
            self.assertEqual(a.get(f"/api/conversations/{conv_id}").status_code, 404)
            self.assertIsNotNone(database.get_conversation(conv_id))

    def test_public_config_does_not_return_system_prompt(self):
        response = self.client.get("/api/config")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("system_prompt", response.get_json()["config"])

    def test_session_secret_rejects_placeholders_in_production(self):
        with self.assertRaises(RuntimeError):
            flask_app_module._resolve_session_secret("generate_a_random_secret_key_here", production=True)
        with self.assertRaises(RuntimeError):
            flask_app_module._resolve_session_secret("short", production=True)
        self.assertEqual(
            flask_app_module._resolve_session_secret("a" * 32, production=True),
            "a" * 32,
        )

    # 2. Database initializes correctly
    def test_02_database_initialization(self):
        with database.get_db_connection(self.test_db_path) as conn:
            mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
            self.assertEqual(mode.lower(), "wal")

    # 3 & 4. Conversation creation and history retention
    def test_03_conversation_lifecycle(self):
        # Create
        res = self.client.post("/api/conversations", json={"title": "Test Chat Lifecycle"})
        self.assertEqual(res.status_code, 201)
        conv = res.get_json()["conversation"]
        conv_id = conv["id"]

        # Rename
        res_rename = self.client.patch(f"/api/conversations/{conv_id}", json={"title": "Renamed Lifecycle Chat"})
        self.assertEqual(res_rename.status_code, 200)
        self.assertEqual(res_rename.get_json()["title"], "Renamed Lifecycle Chat")

        # Add Messages
        m1 = database.add_message(conv_id, "user", "Hello assistant", db_path=self.test_db_path)
        m2 = database.add_message(conv_id, "assistant", "Hello human", db_path=self.test_db_path)

        # Get details
        res_get = self.client.get(f"/api/conversations/{conv_id}")
        self.assertEqual(res_get.status_code, 200)
        conv_details = res_get.get_json()["conversation"]
        self.assertEqual(conv_details["message_count"], 2)
        self.assertEqual(conv_details["messages"][0]["id"], m1["id"])
        self.assertEqual(conv_details["messages"][1]["id"], m2["id"])

        # Delete conversation
        res_del = self.client.delete(f"/api/conversations/{conv_id}")
        self.assertEqual(res_del.status_code, 200)
        self.assertIsNone(database.get_conversation(conv_id, db_path=self.test_db_path))

    # 5 & 6. Individual message deletion
    def test_04_individual_message_deletion(self):
        conv = database.create_conversation("Msg Delete Test", db_path=self.test_db_path)
        m1 = database.add_message(conv["id"], "user", "Keep this", db_path=self.test_db_path)
        m2 = database.add_message(conv["id"], "assistant", "Delete this", db_path=self.test_db_path)

        # Delete message 2
        res = self.client.delete(f"/api/messages/{m2['id']}")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data["success"])

        # Verify m2 is gone, m1 is still there
        self.assertIsNone(database.get_message(m2["id"], db_path=self.test_db_path))
        self.assertIsNotNone(database.get_message(m1["id"], db_path=self.test_db_path))

        # Attempting to delete non-existent message returns 404
        res_404 = self.client.delete("/api/messages/non-existent-id")
        self.assertEqual(res_404.status_code, 404)

        database.delete_conversation(conv["id"], db_path=self.test_db_path)

    # 7. NVIDIA connection test (mocked)
    @patch("provider_service.get_provider")
    def test_05_test_connection_endpoint(self, mock_generate):
        mock_generate.return_value.generate.return_value = "pong"
        res = self.client.post("/api/test-connection", json={})
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.get_json()["success"])
        mock_generate.assert_called_once()
        mock_generate.assert_called_once_with("nvidia")

    # 8. Streaming chat completion (mocked generator)
    @patch("provider_service.get_provider")
    def test_06_chat_streaming(self, mock_stream):
        mock_stream.return_value.stream.return_value = iter(["Hello", " world", "!"])

        conv = database.create_conversation("Stream Test", db_path=self.test_db_path)
        res = self.client.post("/api/chat", json={
            "conversation_id": conv["id"],
            "message": "Hi",
            "stream": True,
        })
        self.assertEqual(res.status_code, 200)
        self.assertIn("text/event-stream", res.content_type)
        response_text = res.get_data(as_text=True)
        self.assertIn('"type": "start"', response_text)
        self.assertIn('"type": "chunk"', response_text)
        self.assertIn('"type": "done"', response_text)
        self.assertIn("Hello world!", response_text)

        database.delete_conversation(conv["id"], db_path=self.test_db_path)

    # 9. Regeneration works for the latest assistant response
    @patch("provider_service.get_provider")
    def test_07_regeneration_success(self, mock_stream):
        mock_stream.return_value.stream.return_value = iter(["Regenerated", " reply"])

        conv = database.create_conversation("Regen Success Test", db_path=self.test_db_path)
        u_msg = database.add_message(conv["id"], "user", "Original prompt", db_path=self.test_db_path)
        old_a_msg = database.add_message(conv["id"], "assistant", "Old reply", db_path=self.test_db_path)

        res = self.client.post("/api/chat/regenerate", json={
            "conversation_id": conv["id"],
            "stream": True,
        })
        self.assertEqual(res.status_code, 200)
        response_text = res.get_data(as_text=True)
        self.assertIn('"type": "done"', response_text)
        self.assertIn("Regenerated reply", response_text)

        # Check DB: old reply was replaced by new reply
        messages = database.get_messages(conv["id"], db_path=self.test_db_path)
        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[0]["content"], "Original prompt")
        self.assertEqual(messages[1]["content"], "Regenerated reply")
        self.assertNotEqual(messages[1]["id"], old_a_msg["id"])

        database.delete_conversation(conv["id"], db_path=self.test_db_path)

    # 10. Failed regeneration preserves the previous response
    @patch("provider_service.get_provider")
    def test_08_regeneration_failure_preserves_old_response(self, mock_stream):
        mock_stream.return_value.stream.side_effect = ai_service.AIServiceError("NVIDIA NIM rate limit reached")

        conv = database.create_conversation("Regen Fail Test", db_path=self.test_db_path)
        u_msg = database.add_message(conv["id"], "user", "Prompt to regenerate", db_path=self.test_db_path)
        old_a_msg = database.add_message(conv["id"], "assistant", "Valuable old response", db_path=self.test_db_path)

        res = self.client.post("/api/chat/regenerate", json={
            "conversation_id": conv["id"],
            "stream": True,
        })
        self.assertEqual(res.status_code, 200)
        response_text = res.get_data(as_text=True)
        self.assertIn('"type": "error"', response_text)

        # Crucial check: old response MUST NOT be deleted!
        messages = database.get_messages(conv["id"], db_path=self.test_db_path)
        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[1]["id"], old_a_msg["id"])
        self.assertEqual(messages[1]["content"], "Valuable old response")

        database.delete_conversation(conv["id"], db_path=self.test_db_path)

    # 14. SQLite concurrency test with multiple concurrent threads
    def test_12_sqlite_concurrency(self):
        conv = database.create_conversation("Concurrency Conv", db_path=self.test_db_path)

        def worker_task(worker_id):
            for i in range(15):
                database.add_message(conv["id"], "user", f"Worker {worker_id} Msg {i}", db_path=self.test_db_path)
            return True

        with ThreadPoolExecutor(max_workers=6) as executor:
            futures = [executor.submit(worker_task, i) for i in range(6)]
            results = [f.result() for f in futures]

        self.assertTrue(all(results))
        messages = database.get_messages(conv["id"], db_path=self.test_db_path)
        self.assertEqual(len(messages), 6 * 15)

        database.delete_conversation(conv["id"], db_path=self.test_db_path)

    def test_13_settings_are_environment_only_and_credentials_are_not_returned(self):
        config = self.client.get("/api/config").get_json()["config"]
        self.assertNotIn("api_key", config)
        self.assertNotIn("api_key_masked", config)
        self.assertEqual(config["model"], os.getenv("NVIDIA_MODEL", ai_service.DEFAULT_NVIDIA_MODEL))

        response = self.client.post("/api/config", json={"api_key": "must-not-be-stored"})
        self.assertEqual(response.status_code, 405)

    def test_14_legacy_database_copy_never_overwrites_existing_destination(self):
        with tempfile.TemporaryDirectory(prefix="basims-ai-migration-") as temp_dir:
            source = os.path.join(temp_dir, "legacy.db")
            destination = os.path.join(temp_dir, "disk", "basims_ai.db")
            database.init_db(source)
            legacy = database.create_conversation("Legacy history", db_path=source)
            os.makedirs(os.path.dirname(destination))
            database.init_db(destination)
            current = database.create_conversation("Already on disk", db_path=destination)

            with patch.object(database, "DEFAULT_DB_PATH", source), patch.dict(os.environ, {
                "DATABASE_PATH": destination,
                "MIGRATE_LEGACY_DATABASE": "true",
            }):
                self.assertFalse(database.migrate_legacy_database())

            ids = {item["id"] for item in database.get_conversations(destination)}
            self.assertEqual(ids, {current["id"]})
            self.assertNotIn(legacy["id"], ids)

    def test_15_legacy_database_copy_preserves_history_when_destination_is_absent(self):
        with tempfile.TemporaryDirectory(prefix="basims-ai-migration-") as temp_dir:
            source = os.path.join(temp_dir, "legacy.db")
            destination = os.path.join(temp_dir, "disk", "basims_ai.db")
            database.init_db(source)
            legacy = database.create_conversation("Legacy history", db_path=source)
            database.add_message(legacy["id"], "user", "keep this history", db_path=source)

            with patch.object(database, "DEFAULT_DB_PATH", source), patch.dict(os.environ, {
                "DATABASE_PATH": destination,
                "MIGRATE_LEGACY_DATABASE": "true",
            }):
                self.assertTrue(database.migrate_legacy_database())

            copied = database.get_conversation(legacy["id"], db_path=destination)
            self.assertEqual(copied["messages"][0]["content"], "keep this history")

    def test_16_legacy_database_migration_closes_connections(self):
        with tempfile.TemporaryDirectory(prefix="basims-ai-migration-close-") as temp_dir:
            source = os.path.join(temp_dir, "legacy.db")
            destination = os.path.join(temp_dir, "disk", "basims_ai.db")
            Path(source).touch()
            source_connection = MagicMock()
            target_connection = MagicMock()

            with patch.object(database, "DEFAULT_DB_PATH", source), patch.dict(os.environ, {
                "DATABASE_PATH": destination,
                "MIGRATE_LEGACY_DATABASE": "true",
            }), patch("database.sqlite3.connect", side_effect=[source_connection, target_connection]):
                self.assertTrue(database.migrate_legacy_database())

            source_connection.close.assert_called_once_with()
            target_connection.close.assert_called_once_with()

    @patch("provider_service.get_provider")
    def test_17_sse_preserves_utf8_and_emits_final_text(self, mock_stream):
        mock_stream.return_value.stream.return_value = iter(["Hello ", "🌍 café", " — done"])
        conv = database.create_conversation("UTF-8 stream", db_path=self.test_db_path)
        response = self.client.post("/api/chat", json={
            "conversation_id": conv["id"], "message": "Unicode", "stream": True
        })
        events = [json.loads(line[6:]) for line in response.get_data(as_text=True).splitlines() if line.startswith("data: ")]
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(events[-1]["full_text"], "Hello 🌍 café — done")

    @patch("provider_service.get_provider")
    def test_chat_disconnect_after_done_does_not_duplicate_reply(self, mock_provider):
        mock_provider.return_value.stream.return_value = iter(["complete reply"])
        conv = database.create_conversation("Completed stream", db_path=self.test_db_path)
        response = self.client.post("/api/chat", json={
            "conversation_id": conv["id"], "message": "prompt", "stream": True
        }, buffered=False)
        events = []
        for event in response.response:
            events.append(json.loads(event.decode().removeprefix("data: ").strip()))
            if events[-1]["type"] == "done":
                break
        response.close()
        response.close()  # A repeated close must not save another message.
        messages = database.get_messages(conv["id"], db_path=self.test_db_path)
        self.assertEqual([event["type"] for event in events], ["start", "chunk", "done"])
        self.assertEqual([message["role"] for message in messages], ["user", "assistant"])
        self.assertEqual(messages[-1]["content"], "complete reply")

    @patch("provider_service.get_provider")
    def test_chat_disconnect_before_completion_saves_partial_once(self, mock_provider):
        def source():
            yield "partial reply"
            yield "unused tail"

        mock_provider.return_value.stream.return_value = source()
        conv = database.create_conversation("Interrupted stream", db_path=self.test_db_path)
        response = self.client.post("/api/chat", json={
            "conversation_id": conv["id"], "message": "prompt", "stream": True
        }, buffered=False)
        next(response.response)  # start
        next(response.response)  # first chunk
        response.close()
        response.close()
        messages = database.get_messages(conv["id"], db_path=self.test_db_path)
        self.assertEqual([message["role"] for message in messages], ["user", "assistant"])
        self.assertIn("partial reply", messages[-1]["content"])
        self.assertIn("Generation stopped", messages[-1]["content"])

    @patch("provider_service.get_provider")
    def test_chat_completed_save_failure_does_not_save_partial_reply(self, mock_provider):
        mock_provider.return_value.stream.return_value = iter(["unsaved reply"])
        conv = database.create_conversation("Save failure", db_path=self.test_db_path)
        with database.get_db_connection() as conn:
            conn.execute("CREATE TRIGGER reject_chat_reply BEFORE INSERT ON messages WHEN NEW.role = 'assistant' BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END")
            conn.commit()
        try:
            response = self.client.post("/api/chat", json={
                "conversation_id": conv["id"], "message": "prompt", "stream": True
            }, buffered=False)
            events = [json.loads(event.decode().removeprefix("data: ").strip()) for event in response.response]
            response.close()
            self.assertEqual(events[-1]["type"], "error")
            messages = database.get_messages(conv["id"], db_path=self.test_db_path)
            self.assertEqual([message["role"] for message in messages], ["user"])
        finally:
            with database.get_db_connection() as conn:
                conn.execute("DROP TRIGGER reject_chat_reply")
                conn.commit()

    @patch("provider_service.get_provider")
    def test_18_cancelled_regeneration_preserves_saved_reply(self, mock_stream):
        mock_stream.return_value.stream.return_value = iter(["partial replacement", "tail"])
        conv = database.create_conversation("Cancel regeneration", db_path=self.test_db_path)
        database.add_message(conv["id"], "user", "prompt", db_path=self.test_db_path)
        old_reply = database.add_message(conv["id"], "assistant", "saved answer", db_path=self.test_db_path)

        response = self.client.post("/api/chat/regenerate", json={
            "conversation_id": conv["id"], "stream": True
        }, buffered=False)
        next(response.response)  # start event
        next(response.response)  # first chunk
        response.close()  # client cancellation closes the stream before its final event

        messages = database.get_messages(conv["id"], db_path=self.test_db_path)
        self.assertIn(old_reply["id"], [message["id"] for message in messages])
        self.assertFalse(any(message["content"] == "partial replacementtail" for message in messages))

    def test_30_sse_timing_logs_and_closes_source_on_disconnect(self):
        conv = database.create_conversation("SSE timing test", db_path=self.test_db_path)
        source_closed = []

        def source():
            try:
                yield "private generated text"
                yield "tail"
            finally:
                source_closed.append(True)

        with patch("provider_service.get_provider") as mock_provider, \
             self.assertLogs("basims_ai", level="INFO") as captured:
            mock_provider.return_value.stream.return_value = source()
            response = self.client.post("/api/chat", json={
                "conversation_id": conv["id"],
                "message": "private prompt text",
                "stream": True,
            }, buffered=False)
            next(response.response)
            next(response.response)
            response.close()
        self.assertEqual(source_closed, [True])
        logs = "\n".join(captured.output)
        self.assertIn("Flask SSE event emitted", logs)
        self.assertIn("elapsed_ms=", logs)
        self.assertIn("cancelled", logs)
        self.assertNotIn("private prompt text", logs)
        self.assertNotIn("private generated text", logs)


class TestProviderAdapters(unittest.TestCase):
    def setUp(self):
        flask_app_module.request_limits = flask_app_module.RequestLimits()
        self.temp_dir = tempfile.TemporaryDirectory(prefix="basims-provider-tests-")
        self.db_path = os.path.join(self.temp_dir.name, "provider-tests.sqlite3")
        os.environ["DATABASE_PATH"] = self.db_path
        database.init_db(self.db_path)
        self.client = flask_app_module.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def _mock_client(self, response=None, stream=None):
        client = MagicMock()
        client.chat.completions.create.return_value = response
        if stream is not None:
            client.chat.completions.create.return_value = stream
        return client

    def test_provider_selection_and_safe_status(self):
        self.assertEqual(provider_service.normalize_provider("nvidia"), "nvidia")
        with self.assertRaises(ValueError):
            provider_service.normalize_provider("unknown")
        with self.assertRaises(ValueError):
            provider_service.normalize_provider(["nvidia"])
        with patch.dict(os.environ, {"NVIDIA_API_KEY": "secret-test", "NVIDIA_MODEL": "catalog/model"}):
            status = provider_service.provider_status()
        self.assertTrue(status["providers"]["nvidia"]["configured"])
        self.assertEqual(status["providers"]["nvidia"]["model"], "catalog/model")
        self.assertNotIn("secret-test", json.dumps(status))

    def test_nvidia_initialization_uses_official_sdk_options(self):
        factory = MagicMock()
        client = MagicMock()
        factory.return_value = client
        provider = provider_service.NvidiaNimProvider(api_key="test-secret", model="catalog/model", client_factory=factory)
        factory.assert_not_called()
        self.assertIs(provider.client, client)
        factory.assert_called_once_with(api_key="test-secret", base_url=provider_service.NVIDIA_BASE_URL,
                                        timeout=provider_service.NVIDIA_TIMEOUT_SECONDS, max_retries=0)
        provider.close()
        client.close.assert_called_once()

    def test_missing_nvidia_key_and_invalid_configuration(self):
        with self.assertRaises(ai_service.AIConfigurationError):
            provider_service.NvidiaNimProvider(api_key="", model="catalog/model", client_factory=MagicMock())
        with self.assertRaises(ai_service.AIConfigurationError):
            provider_service.NvidiaNimProvider(api_key="secret", model="bad model", client_factory=MagicMock())

    @patch.dict(os.environ, {"SYSTEM_PROMPT": "system"})
    def test_nvidia_non_streaming_normalizes_text_and_closes_client(self):
        client = self._mock_client(SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="NIM response"))]))
        provider = provider_service.NvidiaNimProvider(api_key="secret", model="catalog/model", client_factory=lambda **kwargs: client)
        self.assertEqual(provider.generate([{"role": "user", "content": "hello"}]), "NIM response")
        call = client.chat.completions.create.call_args.kwargs
        self.assertEqual(call["model"], "catalog/model")
        self.assertEqual(call["messages"][0], {"role": "system", "content": "system"})
        self.assertFalse(call["stream"])
        client.close.assert_called_once()

    @patch.dict(os.environ, {"SYSTEM_PROMPT": "system"})
    def test_nvidia_streaming_normalizes_deltas_and_closes(self):
        stream = [SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="hé"))]),
                  SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="llo"))])]
        client = self._mock_client(stream=stream)
        provider = provider_service.NvidiaNimProvider(api_key="secret", model="catalog/model", client_factory=lambda **kwargs: client)
        self.assertEqual(list(provider.stream([{"role": "user", "content": "hello"}])), ["hé", "llo"])
        self.assertTrue(client.chat.completions.create.call_args.kwargs["stream"])
        client.close.assert_called_once()

    @patch.dict(os.environ, {"SYSTEM_PROMPT": "system"})
    def test_nvidia_stream_cancellation_closes_stream_and_client(self):
        class CloseableStream:
            closed = False
            def __iter__(self):
                yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="first"))])
                yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="second"))])
            def close(self): self.closed = True
        stream = CloseableStream()
        client = self._mock_client(stream=stream)
        provider = provider_service.NvidiaNimProvider(api_key="secret", model="catalog/model", client_factory=lambda **kwargs: client)
        iterator = provider.stream([{"role": "user", "content": "hello"}])
        self.assertEqual(next(iterator), "first")
        iterator.close()
        self.assertTrue(stream.closed)
        client.close.assert_called_once()

    @patch.dict(os.environ, {"SYSTEM_PROMPT": "system"})
    def test_nvidia_error_is_provider_specific_and_sanitized(self):
        client = MagicMock()
        error = RuntimeError("Authorization: Bearer secret-token and private upstream body")
        error.status_code = 401
        client.chat.completions.create.side_effect = error
        provider = provider_service.NvidiaNimProvider(api_key="secret", model="catalog/model", client_factory=lambda **kwargs: client)
        with self.assertRaises(ai_service.AIConfigurationError) as raised:
            provider.generate([{"role": "user", "content": "hello"}])
        self.assertIn("NVIDIA", str(raised.exception))
        self.assertNotIn("secret-token", str(raised.exception))
        self.assertNotIn("private upstream body", str(raised.exception))
        client.close.assert_called_once()

    def test_provider_api_status_and_invalid_selection_before_database_write(self):
        response = self.client.get("/api/config")
        self.assertEqual(response.status_code, 200)
        self.assertIn("providers", response.get_json())
        response = self.client.post("/api/chat", json={"provider": "unknown", "message": "hello", "stream": False})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(database.get_conversations(self.db_path), [])

    def test_missing_nvidia_key_is_reported_before_writing_history(self):
        with patch.dict(os.environ, {"NVIDIA_API_KEY": ""}):
            response = self.client.post("/api/chat", json={
                "provider": "nvidia", "message": "hello", "stream": True
            })
        self.assertEqual(response.status_code, 503)
        self.assertTrue(response.get_json()["is_config_error"])
        self.assertEqual(database.get_conversations(self.db_path), [])

    @patch.dict(os.environ, {"SYSTEM_PROMPT": "system"})
    def test_nvidia_chat_sse_keeps_existing_event_contract(self):
        stream = [SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="NIM text"))])]
        sdk_client = self._mock_client(stream=stream)
        adapter = provider_service.NvidiaNimProvider(api_key="secret", model="catalog/model", client_factory=lambda **kwargs: sdk_client)
        with patch("provider_service.get_provider", return_value=adapter):
            response = self.client.post("/api/chat", json={"provider": "nvidia", "message": "hello", "stream": True}, buffered=True)
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        events = [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]
        self.assertEqual([event["type"] for event in events], ["start", "chunk", "done"])
        self.assertEqual(events[1]["delta"], "NIM text")
        sdk_client.close.assert_called_once()

    @patch.dict(os.environ, {"SYSTEM_PROMPT": "system"})
    def test_nvidia_non_streaming_chat_persists_once(self):
        sdk_client = self._mock_client(SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="NVIDIA response"))]
        ))
        adapter = provider_service.NvidiaNimProvider(
            api_key="secret", model=provider_service.DEFAULT_NVIDIA_MODEL,
            client_factory=lambda **kwargs: sdk_client,
        )
        with patch("provider_service.get_provider", return_value=adapter):
            response = self.client.post("/api/chat", json={
                "message": "hello once", "stream": False,
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["message"]["content"], "NVIDIA response")
        conversations = database.get_conversations(self.db_path)
        self.assertEqual(len(conversations), 1)
        messages = database.get_messages(conversations[0]["id"], db_path=self.db_path)
        self.assertEqual([message["role"] for message in messages], ["user", "assistant"])
        self.assertEqual(messages[0]["content"], "hello once")
        self.assertEqual(sdk_client.chat.completions.create.call_count, 1)
        self.assertEqual(sdk_client.chat.completions.create.call_args.kwargs["model"], provider_service.DEFAULT_NVIDIA_MODEL)
        sdk_client.close.assert_called_once()

    def test_nvidia_only_frontend_and_duplicate_guard_remain(self):
        js = Path(os.path.join(PROJECT_DIR, "static", "js", "app.js")).read_text()
        html = Path(os.path.join(PROJECT_DIR, "templates", "index.html")).read_text()
        self.assertIn("if (!text || state.isGenerating) return;", js)
        self.assertIn("NVIDIA NIM", html)
        self.assertNotIn("providerSelect", html)
        self.assertNotIn("selectedProvider", js)
        self.assertNotIn("gemini", js.lower())
        self.assertIn('const safeConversationId = escapeHtml(String(conv.id || \'\'));', js)


if __name__ == "__main__":
    unittest.main()
