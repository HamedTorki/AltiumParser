import tempfile
import unittest
from pathlib import Path

from app import create_app
from app.diffing import detect_revision_changes
from app.monitor import MonitorService
from app.storage import get_connection, init_database
from app.web import register_routes
from flask import Flask


class DummyClient:
    pass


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


if __name__ == "__main__":
    unittest.main()
