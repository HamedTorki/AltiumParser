import tempfile
import unittest
from pathlib import Path

from app import create_app
from app.diffing import detect_revision_changes
from app.monitor import MonitorService
from app.storage import get_connection, init_database, prune_snapshots_older_than
from app.web import register_routes
from flask import Flask


class DummyClient:
    pass


class DummyMonitor:
    def __init__(self):
        self.run_once_called = False

    def run_once(self):
        self.run_once_called = True


def make_component(component_id, name, parameters=None):
    return {
        "id": component_id,
        "name": name,
        "comment": None,
        "description": None,
        "folder": {"name": "Library"},
        "details": {"parameters": parameters or []},
    }


class DiffingTests(unittest.TestCase):
    def test_revision_detection_prefers_nearest_revision_match(self):
        added = [make_component("new-3", "CMP-052-000587-3")]
        removed = [
            make_component("old-1", "CMP-052-000587-1"),
            make_component("old-2", "CMP-052-000587-2"),
        ]

        remaining_added, remaining_removed, revision_changed = detect_revision_changes(added, removed)

        self.assertEqual([], remaining_added)
        self.assertEqual(["old-1"], [component["id"] for component in remaining_removed])
        self.assertEqual(1, len(revision_changed))
        self.assertEqual("old-2", revision_changed[0]["before"]["id"])
        self.assertEqual("new-3", revision_changed[0]["after"]["id"])


class WebTests(unittest.TestCase):
    def test_health_reports_monitor_state(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = str(Path(temp_dir) / "components.db")
            init_database(db_path)

            app = Flask(__name__)
            app.config.update(
                DATABASE_PATH=db_path,
                NEXAR_WORKSPACE_URL="https://example.365.altium.com/",
            )
            app.extensions["monitor_service"] = MonitorService(DummyClient(), app.config)
            register_routes(app)

            response = app.test_client().get("/health")

            self.assertEqual(200, response.status_code)
            payload = response.get_json()
            self.assertEqual("ok", payload["status"])
            self.assertIn("monitor", payload)
            self.assertFalse(payload["monitor"]["is_running"])

    def test_diff_range_supports_days_ago_query(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = str(Path(temp_dir) / "components.db")
            init_database(db_path)
            connection = get_connection(db_path)
            connection.execute(
                """
                INSERT INTO snapshots (id, workspace_url, created_at, total_count, fetched_count)
                VALUES (?, ?, ?, ?, ?)
                """,
                (1, "https://example.365.altium.com/", "2026-03-25T12:00:00+00:00", 1, 1),
            )
            connection.execute(
                """
                INSERT INTO snapshots (id, workspace_url, created_at, total_count, fetched_count)
                VALUES (?, ?, ?, ?, ?)
                """,
                (2, "https://example.365.altium.com/", "2026-03-28T12:00:00+00:00", 1, 1),
            )
            connection.execute(
                """
                INSERT INTO components (
                    snapshot_id,
                    component_id,
                    name,
                    comment,
                    description,
                    folder_name,
                    parameters_json,
                    raw_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    1,
                    "cmp-1",
                    "CMP-052-000587-1",
                    None,
                    None,
                    "Library",
                    "[]",
                    '{"id":"cmp-1","name":"CMP-052-000587-1","comment":null,"description":null,"folder":{"name":"Library"},"details":{"parameters":[]}}',
                ),
            )
            connection.execute(
                """
                INSERT INTO components (
                    snapshot_id,
                    component_id,
                    name,
                    comment,
                    description,
                    folder_name,
                    parameters_json,
                    raw_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    2,
                    "cmp-2",
                    "CMP-052-000587-2",
                    None,
                    None,
                    "Library",
                    "[]",
                    '{"id":"cmp-2","name":"CMP-052-000587-2","comment":null,"description":null,"folder":{"name":"Library"},"details":{"parameters":[]}}',
                ),
            )
            connection.commit()
            connection.close()

            app = create_app()
            app.config.update(
                DATABASE_PATH=db_path,
                NEXAR_WORKSPACE_URL="https://example.365.altium.com/",
            )

            response = app.test_client().get("/diff/range?fromDaysAgo=5&toDaysAgo=2")

            self.assertEqual(200, response.status_code)
            payload = response.get_json()
            self.assertEqual("5 days ago", payload["requestedRange"]["from"])
            self.assertEqual("2 days ago", payload["requestedRange"]["to"])
            self.assertEqual(1, payload["summary"]["revisionChanged"])

    def test_diff_range_falls_forward_when_start_is_before_first_snapshot(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = str(Path(temp_dir) / "components.db")
            init_database(db_path)
            connection = get_connection(db_path)
            connection.execute(
                """
                INSERT INTO snapshots (id, workspace_url, created_at, total_count, fetched_count)
                VALUES (?, ?, ?, ?, ?)
                """,
                (1, "https://example.365.altium.com/", "2026-03-30T12:53:37.899762+00:00", 1, 1),
            )
            connection.execute(
                """
                INSERT INTO snapshots (id, workspace_url, created_at, total_count, fetched_count)
                VALUES (?, ?, ?, ?, ?)
                """,
                (2, "https://example.365.altium.com/", "2026-03-30T14:22:32.613252+00:00", 1, 1),
            )
            connection.execute(
                """
                INSERT INTO components (
                    snapshot_id,
                    component_id,
                    name,
                    comment,
                    description,
                    folder_name,
                    parameters_json,
                    raw_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    1,
                    "cmp-1",
                    "CMP-052-000565-1",
                    None,
                    None,
                    "Library",
                    "[]",
                    '{"id":"cmp-1","name":"CMP-052-000565-1","comment":null,"description":null,"folder":{"name":"Library"},"details":{"parameters":[]}}',
                ),
            )
            connection.execute(
                """
                INSERT INTO components (
                    snapshot_id,
                    component_id,
                    name,
                    comment,
                    description,
                    folder_name,
                    parameters_json,
                    raw_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    2,
                    "cmp-2",
                    "CMP-052-000565-2",
                    None,
                    None,
                    "Library",
                    "[]",
                    '{"id":"cmp-2","name":"CMP-052-000565-2","comment":null,"description":null,"folder":{"name":"Library"},"details":{"parameters":[]}}',
                ),
            )
            connection.commit()
            connection.close()

            app = create_app()
            app.config.update(
                DATABASE_PATH=db_path,
                NEXAR_WORKSPACE_URL="https://example.365.altium.com/",
            )

            response = app.test_client().get(
                "/diff/range?from=2026-03-25T00:00:00Z&to=2026-03-31T00:00:00Z"
            )

            self.assertEqual(200, response.status_code)
            payload = response.get_json()
            self.assertEqual("atOrAfter", payload["resolvedRange"]["from"]["match"])
            self.assertEqual("atOrBefore", payload["resolvedRange"]["to"]["match"])
            self.assertEqual(1, payload["summary"]["revisionChanged"])

    def test_auth_exempt_health_stays_public(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = str(Path(temp_dir) / "components.db")

            class AuthEnabledConfig:
                AUTH_REQUIRED = True
                AUTH_EXEMPT_PATHS = ["/health"]
                OIDC_JWKS_URL = "https://issuer.example.test/jwks"
                OIDC_ISSUER_URL = "https://issuer.example.test"
                OIDC_AUDIENCE = "altium-monitor"
                DATABASE_PATH = db_path
                NEXAR_WORKSPACE_URL = "https://example.365.altium.com/"
                OIDC_ALGORITHMS = ["RS256"]
                VERIFY_TLS = False
                REQUEST_TIMEOUT = 30

            app = create_app(AuthEnabledConfig)

            response = app.test_client().get("/health")

            self.assertEqual(200, response.status_code)

    def test_auth_protects_diff_latest_without_bearer_token(self):
        app = Flask(__name__)
        app.config.update(
            DATABASE_PATH=":memory:",
            NEXAR_WORKSPACE_URL="https://example.365.altium.com/",
            AUTH_REQUIRED=True,
            AUTH_EXEMPT_PATHS=["/health"],
            OIDC_JWKS_URL="https://issuer.example.test/jwks",
            OIDC_ISSUER_URL="https://issuer.example.test",
            OIDC_AUDIENCE="altium-monitor",
            OIDC_ALGORITHMS=["RS256"],
            VERIFY_TLS=False,
            REQUEST_TIMEOUT=30,
        )
        from app.auth import init_auth

        init_auth(app)
        register_routes(app)

        response = app.test_client().get("/diff/latest")

        self.assertEqual(401, response.status_code)
        payload = response.get_json()
        self.assertIn("Authorization header", payload["error"])

    def test_ui_redirects_to_login_when_web_login_required(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = str(Path(temp_dir) / "components.db")

            class LoginConfig:
                SECRET_KEY = "test-secret"
                DATABASE_PATH = db_path
                NEXAR_WORKSPACE_URL = "https://example.365.altium.com/"
                WEB_LOGIN_REQUIRED = True
                WEB_USERNAME = "admin"
                WEB_PASSWORD = "secret"
                AUTH_REQUIRED = False

            app = create_app(LoginConfig)

            response = app.test_client().get("/ui")

            self.assertEqual(302, response.status_code)
            self.assertIn("/login", response.headers["Location"])

    def test_ui_login_unlocks_dashboard(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = str(Path(temp_dir) / "components.db")

            class LoginConfig:
                SECRET_KEY = "test-secret"
                DATABASE_PATH = db_path
                NEXAR_WORKSPACE_URL = "https://example.365.altium.com/"
                WEB_LOGIN_REQUIRED = True
                WEB_USERNAME = "admin"
                WEB_PASSWORD = "secret"
                AUTH_REQUIRED = False

            app = create_app(LoginConfig)
            client = app.test_client()

            login_response = client.post(
                "/login",
                data={"username": "admin", "password": "secret"},
                follow_redirects=True,
            )

            self.assertEqual(200, login_response.status_code)
            self.assertIn(b"Change Dashboard", login_response.data)

    def test_ui_manual_snapshot_uses_monitor_service(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = str(Path(temp_dir) / "components.db")

            class LoginConfig:
                SECRET_KEY = "test-secret"
                DATABASE_PATH = db_path
                NEXAR_WORKSPACE_URL = "https://example.365.altium.com/"
                WEB_LOGIN_REQUIRED = True
                WEB_USERNAME = "admin"
                WEB_PASSWORD = "secret"
                AUTH_REQUIRED = False

            app = create_app(LoginConfig)
            dummy_monitor = DummyMonitor()
            app.extensions["monitor_service"] = dummy_monitor

            client = app.test_client()
            client.post("/login", data={"username": "admin", "password": "secret"})
            response = client.post("/ui/snapshot", follow_redirects=True)

            self.assertEqual(200, response.status_code)
            self.assertTrue(dummy_monitor.run_once_called)
            self.assertIn(b"Manual snapshot completed successfully.", response.data)

    def test_ui_settings_updates_env_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = str(Path(temp_dir) / "components.db")
            env_path = str(Path(temp_dir) / ".env")
            Path(env_path).write_text("NEXAR_ACCESS_TOKEN=old-token\n", encoding="utf-8")

            class LoginConfig:
                SECRET_KEY = "test-secret"
                DATABASE_PATH = db_path
                ENV_FILE_PATH = env_path
                NEXAR_WORKSPACE_URL = "https://example.365.altium.com/"
                WEB_LOGIN_REQUIRED = True
                WEB_USERNAME = "admin"
                WEB_PASSWORD = "secret"
                AUTH_REQUIRED = False
                NEXAR_ACCESS_TOKEN = "old-token"
                NEXAR_CLIENT_ID = ""
                NEXAR_CLIENT_SECRET = ""
                NEXAR_WORKSPACE_URL = "https://old-workspace.365.altium.com/"

            app = create_app(LoginConfig)
            dummy_monitor = DummyMonitor()
            app.extensions["monitor_service"] = dummy_monitor
            client = app.test_client()
            client.post("/login", data={"username": "admin", "password": "secret"})

            response = client.post(
                "/ui/settings",
                data={
                    "NEXAR_ACCESS_TOKEN": "new-token",
                    "NEXAR_CLIENT_ID": "client-id",
                    "NEXAR_CLIENT_SECRET": "client-secret",
                    "ALTIUM_WORKSPACE_URL": "https://new-workspace.365.altium.com/",
                },
                follow_redirects=True,
            )

            self.assertEqual(200, response.status_code)
            env_contents = Path(env_path).read_text(encoding="utf-8")
            self.assertIn("NEXAR_ACCESS_TOKEN=new-token", env_contents)
            self.assertIn("NEXAR_CLIENT_ID=client-id", env_contents)
            self.assertIn("NEXAR_CLIENT_SECRET=client-secret", env_contents)
            self.assertIn("ALTIUM_WORKSPACE_URL=https://new-workspace.365.altium.com/", env_contents)
            self.assertIn(b"Nexar settings saved successfully.", response.data)

    def test_ui_absolute_date_range_accepts_date_only_values(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = str(Path(temp_dir) / "components.db")
            init_database(db_path)
            connection = get_connection(db_path)
            connection.execute(
                """
                INSERT INTO snapshots (id, workspace_url, created_at, total_count, fetched_count)
                VALUES (?, ?, ?, ?, ?)
                """,
                (1, "https://example.365.altium.com/", "2026-03-29T10:00:00+00:00", 1, 1),
            )
            connection.execute(
                """
                INSERT INTO snapshots (id, workspace_url, created_at, total_count, fetched_count)
                VALUES (?, ?, ?, ?, ?)
                """,
                (2, "https://example.365.altium.com/", "2026-03-30T10:00:00+00:00", 1, 1),
            )
            connection.execute(
                """
                INSERT INTO components (
                    snapshot_id,
                    component_id,
                    name,
                    comment,
                    description,
                    folder_name,
                    parameters_json,
                    raw_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (1, "cmp-old", "CMP-052-000700-1", None, None, "Library", "[]", '{"id":"cmp-old","name":"CMP-052-000700-1","comment":null,"description":null,"folder":{"name":"Library"},"details":{"parameters":[]}}'),
            )
            connection.execute(
                """
                INSERT INTO components (
                    snapshot_id,
                    component_id,
                    name,
                    comment,
                    description,
                    folder_name,
                    parameters_json,
                    raw_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (2, "cmp-new", "CMP-052-000700-2", None, None, "Library", "[]", '{"id":"cmp-new","name":"CMP-052-000700-2","comment":null,"description":null,"folder":{"name":"Library"},"details":{"parameters":[]}}'),
            )
            connection.commit()
            connection.close()

            class LoginConfig:
                SECRET_KEY = "test-secret"
                DATABASE_PATH = db_path
                NEXAR_WORKSPACE_URL = "https://example.365.altium.com/"
                WEB_LOGIN_REQUIRED = False
                AUTH_REQUIRED = False

            app = create_app(LoginConfig)
            response = app.test_client().get("/ui?mode=range&from=2026-03-29&to=2026-03-30")

            self.assertEqual(200, response.status_code)
            self.assertIn(b"Resolved Range", response.data)
            self.assertIn(b"CMP-052-000700-1", response.data)
            self.assertIn(b"CMP-052-000700-2", response.data)


class StorageTests(unittest.TestCase):
    def test_prune_snapshots_older_than_removes_old_snapshots_and_components(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = str(Path(temp_dir) / "components.db")
            init_database(db_path)
            connection = get_connection(db_path)
            connection.execute(
                """
                INSERT INTO snapshots (id, workspace_url, created_at, total_count, fetched_count)
                VALUES (?, ?, ?, ?, ?)
                """,
                (1, "https://example.365.altium.com/", "2026-03-28T10:00:00+00:00", 1, 1),
            )
            connection.execute(
                """
                INSERT INTO snapshots (id, workspace_url, created_at, total_count, fetched_count)
                VALUES (?, ?, ?, ?, ?)
                """,
                (2, "https://example.365.altium.com/", "2026-03-30T10:00:00+00:00", 1, 1),
            )
            connection.execute(
                """
                INSERT INTO components (
                    snapshot_id,
                    component_id,
                    name,
                    comment,
                    description,
                    folder_name,
                    parameters_json,
                    raw_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (1, "cmp-old", "CMP-OLD-1", None, None, "Library", "[]", '{"id":"cmp-old"}'),
            )
            connection.execute(
                """
                INSERT INTO components (
                    snapshot_id,
                    component_id,
                    name,
                    comment,
                    description,
                    folder_name,
                    parameters_json,
                    raw_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (2, "cmp-new", "CMP-NEW-1", None, None, "Library", "[]", '{"id":"cmp-new"}'),
            )
            connection.commit()
            connection.close()

            deleted_count = prune_snapshots_older_than(db_path, "2026-03-29T00:00:00+00:00")

            self.assertEqual(1, deleted_count)
            connection = get_connection(db_path)
            remaining_snapshot_ids = [row["id"] for row in connection.execute("SELECT id FROM snapshots ORDER BY id")]
            remaining_component_ids = [
                row["component_id"] for row in connection.execute("SELECT component_id FROM components ORDER BY component_id")
            ]
            connection.close()

            self.assertEqual([2], remaining_snapshot_ids)
            self.assertEqual(["cmp-new"], remaining_component_ids)


if __name__ == "__main__":
    unittest.main()
