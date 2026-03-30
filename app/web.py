from flask import jsonify, request

from .service import build_diff_from_minutes_ago, build_latest_diff
from .storage import get_latest_snapshot, init_database


def register_routes(app):
    init_database(app.config["DATABASE_PATH"])

    @app.get("/health")
    def health():
        latest = get_latest_snapshot(app.config["DATABASE_PATH"])
        monitor = app.extensions.get("monitor_service")
        monitor_status = None if monitor is None else monitor.get_status()
        return jsonify(
            {
                "status": "ok",
                "workspaceUrl": app.config["NEXAR_WORKSPACE_URL"],
                "databasePath": app.config["DATABASE_PATH"],
                "latestSnapshotId": None if latest is None else latest["id"],
                "monitor": monitor_status,
            }
        )

    @app.get("/snapshots/latest")
    def latest_snapshot():
        latest = get_latest_snapshot(app.config["DATABASE_PATH"])
        if latest is None:
            return jsonify({"error": "No snapshots found yet."}), 404
        return jsonify(
            {
                "id": latest["id"],
                "createdAt": latest["created_at"],
                "workspaceUrl": latest["workspace_url"],
                "totalCount": latest["total_count"],
                "fetchedCount": latest["fetched_count"],
            }
        )

    @app.get("/diff")
    def diff():
        raw_minutes = request.args.get("minutes", "10")
        try:
            minutes = int(raw_minutes)
            if minutes < 0:
                raise ValueError
        except ValueError:
            return jsonify({"error": "Query parameter 'minutes' must be a non-negative integer."}), 400

        try:
            payload = build_diff_from_minutes_ago(app.config["DATABASE_PATH"], minutes)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 404
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500
        return jsonify(payload)

    @app.get("/diff/latest")
    def latest_diff():
        try:
            payload = build_latest_diff(app.config["DATABASE_PATH"])
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 404
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500
        return jsonify(payload)
