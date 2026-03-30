import json
import sqlite3
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from main import DATABASE_PATH, WORKSPACE_URL
from monitor_components import detect_revision_changes, diff_components, load_snapshot_components

HOST = "127.0.0.1"
PORT = 8000


def iso_now():
    return datetime.now(timezone.utc).isoformat()


def serialize_change(change):
    return {
        "family": change.get("family"),
        "before": change["before"],
        "after": change["after"],
        "field_changes": change["field_changes"],
        "parameter_changes": change["parameter_changes"],
    }


def get_latest_snapshot(connection):
    connection.row_factory = sqlite3.Row
    return connection.execute(
        """
        SELECT id, workspace_url, created_at, total_count, fetched_count
        FROM snapshots
        ORDER BY id DESC
        LIMIT 1
        """
    ).fetchone()


def get_snapshot_at_or_before(connection, target_iso):
    connection.row_factory = sqlite3.Row
    return connection.execute(
        """
        SELECT id, workspace_url, created_at, total_count, fetched_count
        FROM snapshots
        WHERE created_at <= ?
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (target_iso,),
    ).fetchone()


def build_diff_response(db_path, minutes_ago):
    connection = sqlite3.connect(db_path)
    latest = get_latest_snapshot(connection)
    if latest is None:
        connection.close()
        raise ValueError("No snapshots found in the database yet.")

    target_time = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    earlier = get_snapshot_at_or_before(connection, target_time.isoformat())
    connection.close()

    if earlier is None:
        raise ValueError(
            f"No snapshot found at or before {minutes_ago} minutes ago. Wait for more monitor runs."
        )

    previous_components = load_snapshot_components(db_path, earlier["id"])
    current_components = load_snapshot_components(db_path, latest["id"])
    added, removed, updated = diff_components(previous_components, current_components)
    added, removed, revision_changes = detect_revision_changes(added, removed)

    return {
        "generatedAt": iso_now(),
        "databasePath": db_path,
        "workspaceUrl": latest["workspace_url"] or WORKSPACE_URL,
        "minutesAgo": minutes_ago,
        "fromSnapshot": {
            "id": earlier["id"],
            "createdAt": earlier["created_at"],
            "totalCount": earlier["total_count"],
            "fetchedCount": earlier["fetched_count"],
        },
        "toSnapshot": {
            "id": latest["id"],
            "createdAt": latest["created_at"],
            "totalCount": latest["total_count"],
            "fetchedCount": latest["fetched_count"],
        },
        "summary": {
            "added": len(added),
            "removed": len(removed),
            "updated": len(updated),
            "revisionChanged": len(revision_changes),
        },
        "added": added,
        "removed": removed,
        "updated": [serialize_change(change) for change in updated],
        "revisionChanged": [serialize_change(change) for change in revision_changes],
    }


class DiffRequestHandler(BaseHTTPRequestHandler):
    def send_json(self, status_code, payload):
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self.send_json(
                200,
                {
                    "status": "ok",
                    "generatedAt": iso_now(),
                    "databasePath": DATABASE_PATH,
                },
            )
            return

        if parsed.path == "/diff":
            query = parse_qs(parsed.query)
            raw_minutes = query.get("minutes", ["10"])[0]
            try:
                minutes_ago = int(raw_minutes)
                if minutes_ago < 0:
                    raise ValueError
            except ValueError:
                self.send_json(
                    400,
                    {
                        "error": "Query parameter 'minutes' must be a non-negative integer."
                    },
                )
                return

            try:
                payload = build_diff_response(DATABASE_PATH, minutes_ago)
            except ValueError as exc:
                self.send_json(404, {"error": str(exc)})
                return
            except Exception as exc:
                self.send_json(500, {"error": str(exc)})
                return

            self.send_json(200, payload)
            return

        self.send_json(
            404,
            {
                "error": "Not found.",
                "routes": [
                    "/health",
                    "/diff?minutes=10",
                ],
            },
        )

    def log_message(self, format, *args):
        return


def main():
    server = ThreadingHTTPServer((HOST, PORT), DiffRequestHandler)
    print(f"Diff API listening on http://{HOST}:{PORT}")
    print("Examples:")
    print(f"  http://{HOST}:{PORT}/health")
    print(f"  http://{HOST}:{PORT}/diff?minutes=10")
    server.serve_forever()


if __name__ == "__main__":
    main()
