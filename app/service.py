from datetime import datetime, timedelta, timezone

from .diffing import detect_revision_changes, diff_components
from .storage import (
    get_snapshot_at_or_after,
    get_latest_snapshot,
    get_previous_snapshot_id,
    get_snapshot_at_or_before,
    load_snapshot_raw_rows,
    load_snapshot_components,
    prune_snapshots_older_than,
    save_snapshot,
)


def take_snapshot(client, db_path, workspace_url, page_size, snapshot_retention_days=None):
    result = client.get_all_library_components(
        workspace_url=workspace_url,
        page_size=page_size,
    )
    snapshot_id, created_at = save_snapshot(db_path, result)

    pruned_snapshot_count = 0
    if snapshot_retention_days is not None and snapshot_retention_days >= 0:
        cutoff_time = datetime.now(timezone.utc) - timedelta(days=snapshot_retention_days)
        pruned_snapshot_count = prune_snapshots_older_than(db_path, cutoff_time.isoformat())

    return result, snapshot_id, created_at, pruned_snapshot_count


def serialize_change(change):
    return {
        "family": change.get("family"),
        "before": change["before"],
        "after": change["after"],
        "field_changes": change["field_changes"],
        "parameter_changes": change["parameter_changes"],
    }


def serialize_snapshot(snapshot):
    return {
        "id": snapshot["id"],
        "createdAt": snapshot["created_at"],
        "totalCount": snapshot["total_count"],
        "fetchedCount": snapshot["fetched_count"],
    }


def resolve_snapshot_for_time(db_path, target_iso, *, prefer="before"):
    if prefer == "before":
        primary = get_snapshot_at_or_before(db_path, target_iso)
        if primary is not None:
            return primary, "atOrBefore"
        fallback = get_snapshot_at_or_after(db_path, target_iso)
        if fallback is not None:
            return fallback, "atOrAfter"
    elif prefer == "after":
        primary = get_snapshot_at_or_after(db_path, target_iso)
        if primary is not None:
            return primary, "atOrAfter"
        fallback = get_snapshot_at_or_before(db_path, target_iso)
        if fallback is not None:
            return fallback, "atOrBefore"
    else:
        raise ValueError(f"Unsupported snapshot resolution preference: {prefer}")

    return None, None


def build_diff_between_snapshots(db_path, from_snapshot_id, to_snapshot_id):
    previous_components = load_snapshot_components(db_path, from_snapshot_id)
    current_components = load_snapshot_components(db_path, to_snapshot_id)
    added, removed, updated = diff_components(previous_components, current_components)
    added, removed, revision_changed = detect_revision_changes(added, removed)

    return {
        "summary": {
            "added": len(added),
            "removed": len(removed),
            "updated": len(updated),
            "revisionChanged": len(revision_changed),
        },
        "added": added,
        "removed": removed,
        "updated": [serialize_change(change) for change in updated],
        "revisionChanged": [serialize_change(change) for change in revision_changed],
    }


def build_diff_from_minutes_ago(db_path, minutes_ago):
    latest = get_latest_snapshot(db_path)
    if latest is None:
        raise ValueError("No snapshots found in the database yet.")

    target_time = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    earlier = get_snapshot_at_or_before(db_path, target_time.isoformat())
    if earlier is None:
        raise ValueError(
            f"No snapshot found at or before {minutes_ago} minutes ago. Wait for more monitor runs."
        )

    diff = build_diff_between_snapshots(db_path, earlier["id"], latest["id"])
    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "minutesAgo": minutes_ago,
        "fromSnapshot": serialize_snapshot(earlier),
        "toSnapshot": serialize_snapshot(latest),
        **diff,
    }


def build_diff_from_time_range(db_path, from_time_iso, to_time_iso, *, requested_from=None, requested_to=None):
    from_snapshot, from_resolution = resolve_snapshot_for_time(db_path, from_time_iso, prefer="before")
    if from_snapshot is None:
        raise ValueError(f"No snapshot found near {requested_from or from_time_iso}.")

    to_snapshot, to_resolution = resolve_snapshot_for_time(db_path, to_time_iso, prefer="before")
    if to_snapshot is None:
        raise ValueError(f"No snapshot found near {requested_to or to_time_iso}.")

    if from_snapshot["created_at"] > to_snapshot["created_at"]:
        raise ValueError("The requested 'from' time must be earlier than or equal to the requested 'to' time.")

    diff = build_diff_between_snapshots(db_path, from_snapshot["id"], to_snapshot["id"])
    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "requestedRange": {
            "from": requested_from or from_time_iso,
            "to": requested_to or to_time_iso,
        },
        "resolvedRange": {
            "from": {
                "match": from_resolution,
                "snapshot": serialize_snapshot(from_snapshot),
            },
            "to": {
                "match": to_resolution,
                "snapshot": serialize_snapshot(to_snapshot),
            },
        },
        "fromSnapshot": serialize_snapshot(from_snapshot),
        "toSnapshot": serialize_snapshot(to_snapshot),
        **diff,
    }


def build_diff_from_days_ago_range(db_path, from_days_ago, to_days_ago):
    now = datetime.now(timezone.utc)
    from_time = now - timedelta(days=from_days_ago)
    to_time = now - timedelta(days=to_days_ago)
    if from_time > to_time:
        raise ValueError("Query parameter 'fromDaysAgo' must be greater than or equal to 'toDaysAgo'.")

    return build_diff_from_time_range(
        db_path,
        from_time.isoformat(),
        to_time.isoformat(),
        requested_from=f"{from_days_ago} days ago",
        requested_to=f"{to_days_ago} days ago",
    )


def build_latest_diff(db_path):
    latest = get_latest_snapshot(db_path)
    if latest is None:
        raise ValueError("No snapshots found in the database yet.")

    previous_snapshot_id = get_previous_snapshot_id(db_path, latest["id"])
    if previous_snapshot_id is None:
        raise ValueError("Only one snapshot exists so far. Wait for the next monitor cycle.")

    previous_snapshot = resolve_snapshot_for_time(
        db_path,
        latest["created_at"],
        prefer="before",
    )[0]
    if previous_snapshot is None or previous_snapshot["id"] == latest["id"]:
        previous_snapshot = get_snapshot_at_or_before(
            db_path,
            (datetime.fromisoformat(latest["created_at"]) - timedelta(microseconds=1)).isoformat(),
        )
    if previous_snapshot is None:
        raise ValueError("Only one snapshot exists so far. Wait for the next monitor cycle.")

    diff = build_diff_between_snapshots(db_path, previous_snapshot_id, latest["id"])
    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "fromSnapshot": serialize_snapshot(previous_snapshot),
        "toSnapshot": serialize_snapshot(latest),
        **diff,
    }


def build_latest_raw_response(db_path, limit=10):
    latest = get_latest_snapshot(db_path)
    if latest is None:
        raise ValueError("No snapshots found in the database yet.")

    rows = load_snapshot_raw_rows(db_path, latest["id"], limit=limit)
    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "snapshot": serialize_snapshot(latest),
        "limit": limit,
        "rows": rows,
    }
