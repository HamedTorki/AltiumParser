import tempfile
import unittest
from pathlib import Path

from app.diffing import detect_revision_changes
from app.monitor import MonitorService
from app.storage import init_database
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


if __name__ == "__main__":
    unittest.main()
