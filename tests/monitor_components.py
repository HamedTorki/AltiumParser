import json
import re
import sqlite3
import time
from datetime import datetime, timezone

from main import ACCESS_TOKEN, DATABASE_PATH, PAGE_SIZE, WORKSPACE_URL, get_all_library_components, save_snapshot

POLL_INTERVAL_SECONDS = 30
REVISION_PATTERN = re.compile(r"^(?P<family>.+)-(?P<revision>\d+)$")


def load_snapshot_components(db_path, snapshot_id):
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    rows = connection.execute(
        """
        SELECT
            component_id,
            name,
            comment,
            description,
            folder_name,
            parameters_json,
            raw_json
        FROM components
        WHERE snapshot_id = ?
        """,
        (snapshot_id,),
    ).fetchall()
    connection.close()

    components = {}
    for row in rows:
        component = json.loads(row["raw_json"])
        components[row["component_id"]] = component
    return components


def get_previous_snapshot_id(db_path, current_snapshot_id):
    connection = sqlite3.connect(db_path)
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
    return row[0] if row else None


def parameter_map(component):
    parameters = (component.get("details") or {}).get("parameters", [])
    mapped = {}
    for parameter in parameters:
        key = parameter.get("name")
        if key:
            mapped[key] = {
                "type": parameter.get("type"),
                "value": parameter.get("value"),
            }
    return mapped


def summarize_component(component):
    folder_name = ((component.get("folder") or {}).get("name")) or "-"
    return f"{component.get('name') or '-'} [{component.get('id')}] folder={folder_name}"


def get_component_family(component):
    name = component.get("name") or ""
    match = REVISION_PATTERN.match(name)
    return match.group("family") if match else None


def get_revision_number(component):
    name = component.get("name") or ""
    match = REVISION_PATTERN.match(name)
    return int(match.group("revision")) if match else None


def build_update_change(before, after, family=None):
    field_changes = []
    for field_name in ("name", "comment", "description"):
        before_value = before.get(field_name)
        after_value = after.get(field_name)
        if before_value != after_value:
            field_changes.append(
                {
                    "field": field_name,
                    "before": before_value,
                    "after": after_value,
                }
            )

    before_folder = ((before.get("folder") or {}).get("name"))
    after_folder = ((after.get("folder") or {}).get("name"))
    if before_folder != after_folder:
        field_changes.append(
            {
                "field": "folder.name",
                "before": before_folder,
                "after": after_folder,
            }
        )

    before_parameters = parameter_map(before)
    after_parameters = parameter_map(after)
    parameter_changes = []

    for parameter_name in sorted(set(before_parameters) | set(after_parameters)):
        before_parameter = before_parameters.get(parameter_name)
        after_parameter = after_parameters.get(parameter_name)
        if before_parameter != after_parameter:
            if before_parameter is None:
                change_kind = "added"
            elif after_parameter is None:
                change_kind = "removed"
            else:
                change_kind = "updated"

            parameter_changes.append(
                {
                    "kind": change_kind,
                    "name": parameter_name,
                    "before": before_parameter,
                    "after": after_parameter,
                }
            )

    return {
        "before": before,
        "after": after,
        "family": family,
        "field_changes": field_changes,
        "parameter_changes": parameter_changes,
    }


def diff_components(previous_components, current_components):
    previous_ids = set(previous_components)
    current_ids = set(current_components)

    added = [current_components[component_id] for component_id in sorted(current_ids - previous_ids)]
    removed = [previous_components[component_id] for component_id in sorted(previous_ids - current_ids)]

    updated = []
    for component_id in sorted(previous_ids & current_ids):
        before = previous_components[component_id]
        after = current_components[component_id]
        change = build_update_change(before, after)
        if change["field_changes"] or change["parameter_changes"]:
            updated.append(change)

    return added, removed, updated


def detect_revision_changes(added, removed):
    added_by_family = {}
    removed_by_family = {}

    for component in added:
        family = get_component_family(component)
        if family:
            added_by_family.setdefault(family, []).append(component)

    for component in removed:
        family = get_component_family(component)
        if family:
            removed_by_family.setdefault(family, []).append(component)

    revision_changes = []
    matched_added_ids = set()
    matched_removed_ids = set()

    for family in sorted(set(added_by_family) & set(removed_by_family)):
        family_added = sorted(
            added_by_family[family],
            key=lambda component: get_revision_number(component) or -1,
        )
        family_removed = sorted(
            removed_by_family[family],
            key=lambda component: get_revision_number(component) or -1,
        )

        pair_count = min(len(family_added), len(family_removed))
        for index in range(pair_count):
            before = family_removed[index]
            after = family_added[index]
            revision_changes.append(build_update_change(before, after, family=family))
            matched_added_ids.add(after["id"])
            matched_removed_ids.add(before["id"])

    remaining_added = [component for component in added if component["id"] not in matched_added_ids]
    remaining_removed = [component for component in removed if component["id"] not in matched_removed_ids]
    return remaining_added, remaining_removed, revision_changes


def print_update_change(change, label):
    print(f"{label} {summarize_component(change['after'])}")
    if change.get("family"):
        print(f"  family: {change['family']}")
        print(f"  previous revision: {change['before'].get('name')}")
        print(f"  new revision:      {change['after'].get('name')}")
    for field_change in change["field_changes"]:
        print(
            f"  field {field_change['field']}: "
            f"{field_change['before']!r} -> {field_change['after']!r}"
        )
    if change["parameter_changes"]:
        print(f"  parameters changed: {len(change['parameter_changes'])}")
    for parameter_change in change["parameter_changes"]:
        before_value = None if parameter_change["before"] is None else parameter_change["before"]["value"]
        after_value = None if parameter_change["after"] is None else parameter_change["after"]["value"]
        before_type = None if parameter_change["before"] is None else parameter_change["before"]["type"]
        after_type = None if parameter_change["after"] is None else parameter_change["after"]["type"]

        print(f"  param {parameter_change['name']} ({parameter_change['kind']})")
        print(f"    value: {before_value!r} -> {after_value!r}")
        if before_type != after_type:
            print(f"    type:  {before_type!r} -> {after_type!r}")


def print_changes(snapshot_id, created_at, added, removed, updated, revision_changes):
    print()
    print(f"[{created_at}] Snapshot {snapshot_id}")
    print(
        f"Added: {len(added)} | Removed: {len(removed)} | "
        f"Updated: {len(updated)} | Revision changed: {len(revision_changes)}"
    )

    if not added and not removed and not updated and not revision_changes:
        print("No component changes detected.")
        return

    for component in added:
        print(f"NEW     {summarize_component(component)}")

    for component in removed:
        print(f"REMOVED {summarize_component(component)}")

    for change in revision_changes:
        print_update_change(change, "REVISION")

    for change in updated:
        print_update_change(change, "UPDATED ")


def run_once():
    result = get_all_library_components(
        token=ACCESS_TOKEN,
        workspace_url=WORKSPACE_URL,
        page_size=PAGE_SIZE,
    )
    snapshot_id, created_at = save_snapshot(DATABASE_PATH, result)
    previous_snapshot_id = get_previous_snapshot_id(DATABASE_PATH, snapshot_id)

    if previous_snapshot_id is None:
        print()
        print(f"[{created_at}] Snapshot {snapshot_id}")
        print(
            f"Initial baseline saved with {result['fetchedComponentCount']} components in {DATABASE_PATH}."
        )
        return

    previous_components = load_snapshot_components(DATABASE_PATH, previous_snapshot_id)
    current_components = {component["id"]: component for component in result["components"]}
    added, removed, updated = diff_components(previous_components, current_components)
    added, removed, revision_changes = detect_revision_changes(added, removed)
    print_changes(snapshot_id, created_at, added, removed, updated, revision_changes)


def main():
    if not ACCESS_TOKEN or ACCESS_TOKEN == "PASTE_ACCESS_TOKEN_HERE":
        raise ValueError("Paste your ACCESS_TOKEN into main.py before running the monitor.")

    print("Monitoring Altium components every 30 seconds. Press Ctrl+C to stop.")
    print(f"Workspace: {WORKSPACE_URL}")
    print(f"Database: {DATABASE_PATH}")

    while True:
        run_once()
        next_check = datetime.now(timezone.utc).timestamp() + POLL_INTERVAL_SECONDS
        next_check_text = datetime.fromtimestamp(next_check, timezone.utc).isoformat()
        print(f"Next check at {next_check_text}")
        time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print()
        print("Monitoring stopped.")
