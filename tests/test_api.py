import tempfile
import unittest
from pathlib import Path

from app import create_app
from app.storage import save_snapshot


def make_component(component_id, name, value, folder="Capacitors"):
    return {
        "id": component_id,
        "name": name,
        "comment": name,
        "description": f"Component {name}",
        "folder": {"name": folder},
        "details": {
            "parameters": [
                {
                    "type": "STRING",
                    "name": "Voltage",
                    "value": value,
                }
            ]
        },
    }


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-secret"
    AUTH_REQUIRED = False
    WEB_LOGIN_REQUIRED = False
    VERIFY_TLS = False
    REQUEST_TIMEOUT = 30
    NEXAR_WORKSPACE_URL = "https://example.365.altium.com/"
    NEXAR_ACCESS_TOKEN = "test-token"
    PAGE_SIZE = 100
    POLL_INTERVAL_SECONDS = 30
    SNAPSHOT_RETENTION_DAYS = 2
    ENV_FILE_PATH = ".env"
    DATABASE_PATH = ""


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp_dir.name) / "test.db")

        class LocalConfig(TestConfig):
            DATABASE_PATH = self.db_path

        self.app = create_app(LocalConfig)
        self.client = self.app.test_client()

        save_snapshot(
            self.db_path,
            {
                "workspaceUrl": TestConfig.NEXAR_WORKSPACE_URL,
                "pageSize": 100,
                "fetchedComponentCount": 1,
                "totalCount": 1,
                "components": [
                    make_component(
                        "grid:component/1",
                        "CMP-052-000587-1",
                        "3.3V",
                    )
                ],
            },
        )

        save_snapshot(
            self.db_path,
            {
                "workspaceUrl": TestConfig.NEXAR_WORKSPACE_URL,
                "pageSize": 100,
                "fetchedComponentCount": 1,
                "totalCount": 1,
                "components": [
                    make_component(
                        "grid:component/2",
                        "CMP-052-000587-2",
                        "5V",
                    )
                ],
            },
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_health_endpoint(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)

        payload = response.get_json()
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["workspaceUrl"], TestConfig.NEXAR_WORKSPACE_URL)
        self.assertIsNotNone(payload["latestSnapshotId"])

    def test_latest_raw_endpoint_returns_stored_nexar_rows(self):
        response = self.client.get("/snapshots/latest/raw?limit=1")
        self.assertEqual(response.status_code, 200)

        payload = response.get_json()
        self.assertEqual(payload["limit"], 1)
        self.assertEqual(len(payload["rows"]), 1)
        self.assertEqual(payload["rows"][0]["name"], "CMP-052-000587-2")
        self.assertEqual(payload["rows"][0]["raw"]["details"]["parameters"][0]["value"], "5V")

    def test_latest_diff_detects_revision_change(self):
        response = self.client.get("/diff/latest")
        self.assertEqual(response.status_code, 200)

        payload = response.get_json()
        self.assertEqual(payload["summary"]["revisionChanged"], 1)
        self.assertEqual(payload["summary"]["added"], 0)
        self.assertEqual(payload["summary"]["removed"], 0)
        self.assertEqual(payload["revisionChanged"][0]["family"], "CMP-052-000587")
        self.assertEqual(payload["revisionChanged"][0]["before"]["name"], "CMP-052-000587-1")
        self.assertEqual(payload["revisionChanged"][0]["after"]["name"], "CMP-052-000587-2")


if __name__ == "__main__":
    unittest.main()
