import json
import os
import sqlite3
from datetime import datetime, timezone


def ensure_parent_dir(db_path):
    parent = os.path.dirname(db_path)
    if parent:
        os.makedirs(parent, exist_ok=True)


def get_connection(db_path):
    ensure_parent_dir(db_path)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    return connection


def init_database(db_path):
    connection = get_connection(db_path)
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workspace_url TEXT NOT NULL,
            created_at TEXT NOT NULL,
            total_count INTEGER,
            fetched_count INTEGER NOT NULL
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS components (
            snapshot_id INTEGER NOT NULL,
            component_id TEXT NOT NULL,
            name TEXT,
            comment TEXT,
            description TEXT,
            folder_name TEXT,
            parameters_json TEXT NOT NULL,
            raw_json TEXT NOT NULL,
            PRIMARY KEY (snapshot_id, component_id),
            FOREIGN KEY (snapshot_id) REFERENCES snapshots(id)
        )
        """
    )
    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_components_component_id
        ON components(component_id)
        """
    )
    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_snapshots_created_at
        ON snapshots(created_at)
        """
    )
    connection.commit()
    connection.close()


def save_snapshot(db_path, result):
    init_database(db_path)
    connection = get_connection(db_path)
    created_at = datetime.now(timezone.utc).isoformat()
    components = result["components"]

    cursor = connection.cursor()
    cursor.execute(
        """
        INSERT INTO snapshots (workspace_url, created_at, total_count, fetched_count)
        VALUES (?, ?, ?, ?)
        """,
        (
            result["workspaceUrl"],
            created_at,
            result["totalCount"],
            result["fetchedComponentCount"],
        ),
    )
    snapshot_id = cursor.lastrowid

    rows = []
    for component in components:
        rows.append(
            (
                snapshot_id,
                component.get("id"),
                component.get("name"),
                component.get("comment"),
                component.get("description"),
                (component.get("folder") or {}).get("name"),
                json.dumps(
                    (component.get("details") or {}).get("parameters", []),
                    ensure_ascii=True,
                    sort_keys=True,
                ),
                json.dumps(component, ensure_ascii=True, sort_keys=True),
            )
        )

    cursor.executemany(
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
        rows,
    )
    connection.commit()
    connection.close()
    return snapshot_id, created_at


def prune_snapshots_older_than(db_path, cutoff_iso):
    connection = get_connection(db_path)
    rows = connection.execute(
        """
        SELECT id
        FROM snapshots
        WHERE created_at < ?
        ORDER BY created_at ASC
        """,
        (cutoff_iso,),
    ).fetchall()

    snapshot_ids = [row["id"] for row in rows]
    if not snapshot_ids:
        connection.close()
        return 0

    placeholders = ",".join("?" for _ in snapshot_ids)
    connection.execute(
        f"""
        DELETE FROM components
        WHERE snapshot_id IN ({placeholders})
        """,
        snapshot_ids,
    )
    connection.execute(
        f"""
        DELETE FROM snapshots
        WHERE id IN ({placeholders})
        """,
        snapshot_ids,
    )
    connection.commit()
    connection.close()
    return len(snapshot_ids)


def get_latest_snapshot(db_path):
    connection = get_connection(db_path)
    row = connection.execute(
        """
        SELECT id, workspace_url, created_at, total_count, fetched_count
        FROM snapshots
        ORDER BY id DESC
        LIMIT 1
        """
    ).fetchone()
    connection.close()
    return row


def get_snapshot_at_or_before(db_path, target_iso):
    connection = get_connection(db_path)
    row = connection.execute(
        """
        SELECT id, workspace_url, created_at, total_count, fetched_count
        FROM snapshots
        WHERE created_at <= ?
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (target_iso,),
    ).fetchone()
    connection.close()
    return row


def get_snapshot_at_or_after(db_path, target_iso):
    connection = get_connection(db_path)
    row = connection.execute(
        """
        SELECT id, workspace_url, created_at, total_count, fetched_count
        FROM snapshots
        WHERE created_at >= ?
        ORDER BY created_at ASC
        LIMIT 1
        """,
        (target_iso,),
    ).fetchone()
    connection.close()
    return row


def get_previous_snapshot_id(db_path, current_snapshot_id):
    connection = get_connection(db_path)
    row = connection.execute(
        """
        SELECT id
        FROM snapshots
        WHERE id < ?
        ORDER BY id DESC
        LIMIT 1
        """,
        (current_snapshot_id,),
    ).fetchone()
    connection.close()
    return row["id"] if row else None


def load_snapshot_components(db_path, snapshot_id):
    connection = get_connection(db_path)
    rows = connection.execute(
        """
        SELECT component_id, raw_json
        FROM components
        WHERE snapshot_id = ?
        """,
        (snapshot_id,),
    ).fetchall()
    connection.close()

    components = {}
    for row in rows:
        components[row["component_id"]] = json.loads(row["raw_json"])
    return components


def load_snapshot_raw_rows(db_path, snapshot_id, limit=10):
    connection = get_connection(db_path)
    rows = connection.execute(
        """
        SELECT component_id, name, raw_json
        FROM components
        WHERE snapshot_id = ?
        ORDER BY name ASC, component_id ASC
        LIMIT ?
        """,
        (snapshot_id, limit),
    ).fetchall()
    connection.close()

    raw_rows = []
    for row in rows:
        raw_rows.append(
            {
                "componentId": row["component_id"],
                "name": row["name"],
                "raw": json.loads(row["raw_json"]),
            }
        )
    return raw_rows
