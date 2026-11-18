from datetime import datetime, timezone

from flask import jsonify, request

from .service import (
    build_diff_from_days_ago_range,
    build_diff_from_minutes_ago,
    build_diff_from_time_range,
    build_latest_raw_response,
    build_latest_diff,
)
from .storage import get_latest_snapshot, init_database


def _parse_non_negative_int(raw_value, parameter_name):
    try:
        value = int(raw_value)
        if value < 0:
            raise ValueError
    except ValueError as exc:
        raise ValueError(
            f"Query parameter '{parameter_name}' must be a non-negative integer."
        ) from exc
    return value


def _parse_iso_datetime(raw_value, parameter_name):
    try:
        normalized = raw_value.strip()
        if normalized.endswith("Z"):
            normalized = normalized[:-1] + "+00:00"
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(
            f"Query parameter '{parameter_name}' must be a valid ISO-8601 datetime."
        ) from exc

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    else:
        parsed = parsed.astimezone(timezone.utc)
    return parsed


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

    @app.get("/snapshots/latest/raw")
    def latest_snapshot_raw():
        raw_limit = request.args.get("limit", "10")
        try:
            limit = _parse_non_negative_int(raw_limit, "limit")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        if limit == 0:
            limit = 10

        try:
            payload = build_latest_raw_response(app.config["DATABASE_PATH"], limit=limit)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 404
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500
        return jsonify(payload)

    @app.get("/diff")
    def diff():
        raw_minutes = request.args.get("minutes", "10")
        try:
            minutes = _parse_non_negative_int(raw_minutes, "minutes")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        try:
            payload = build_diff_from_minutes_ago(app.config["DATABASE_PATH"], minutes)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 404
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500
        return jsonify(payload)

    @app.get("/diff/range")
    def diff_range():
        raw_from_days_ago = request.args.get("fromDaysAgo")
        raw_to_days_ago = request.args.get("toDaysAgo")
        raw_from = request.args.get("from")
        raw_to = request.args.get("to")

        using_days_ago = raw_from_days_ago is not None or raw_to_days_ago is not None
        using_absolute_range = raw_from is not None or raw_to is not None

        if using_days_ago and using_absolute_range:
            return jsonify(
                {"error": "Use either 'fromDaysAgo'/'toDaysAgo' or 'from'/'to', not both."}
            ), 400

        if using_days_ago:
            if raw_from_days_ago is None or raw_to_days_ago is None:
                return jsonify(
                    {"error": "Query parameters 'fromDaysAgo' and 'toDaysAgo' are both required."}
                ), 400

            try:
                from_days_ago = _parse_non_negative_int(raw_from_days_ago, "fromDaysAgo")
                to_days_ago = _parse_non_negative_int(raw_to_days_ago, "toDaysAgo")
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400

            try:
                payload = build_diff_from_days_ago_range(
                    app.config["DATABASE_PATH"],
                    from_days_ago,
                    to_days_ago,
                )
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 404
            except Exception as exc:
                return jsonify({"error": str(exc)}), 500
            return jsonify(payload)

        if raw_from is None or raw_to is None:
            return jsonify(
                {
                    "error": (
                        "Provide either 'fromDaysAgo' and 'toDaysAgo', or 'from' and 'to' "
                        "as ISO-8601 datetimes."
                    )
                }
            ), 400

        try:
            from_time = _parse_iso_datetime(raw_from, "from")
            to_time = _parse_iso_datetime(raw_to, "to")
            if from_time > to_time:
                raise ValueError("Query parameter 'from' must be earlier than or equal to 'to'.")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        try:
            payload = build_diff_from_time_range(
                app.config["DATABASE_PATH"],
                from_time.isoformat(),
                to_time.isoformat(),
                requested_from=raw_from,
                requested_to=raw_to,
            )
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
