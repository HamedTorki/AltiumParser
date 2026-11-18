import threading
import time
from datetime import datetime, timezone

from .service import build_diff_between_snapshots, take_snapshot
from .storage import get_previous_snapshot_id


def summarize_component(component):
    folder_name = ((component.get("folder") or {}).get("name")) or "-"
    return f"{component.get('name') or '-'} [{component.get('id')}] folder={folder_name}"


def log_change(change, label):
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
        print(f"  param {parameter_change['name']} ({parameter_change['kind']})")
        print(f"    value: {before_value!r} -> {after_value!r}")


class MonitorService:
    def __init__(self, client, config, notifier=None):
        self.client = client
        self.config = config
        self.notifier = notifier
        self._thread = None
        self._run_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._state = {
            "is_running": False,
            "last_started_at": None,
            "last_finished_at": None,
            "last_snapshot_id": None,
            "last_snapshot_created_at": None,
            "last_error": None,
        }

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self.run_forever, daemon=True, name="component-monitor")
        self._thread.start()

    def set_client(self, client):
        self.client = client

    def get_status(self):
        with self._state_lock:
            return dict(self._state)

    def _update_state(self, **changes):
        with self._state_lock:
            self._state.update(changes)

    def run_once(self):
        with self._run_lock:
            started_at = datetime.now(timezone.utc).isoformat()
            self._update_state(is_running=True, last_started_at=started_at, last_error=None)
            try:
                result, snapshot_id, created_at, pruned_snapshot_count = take_snapshot(
                    client=self.client,
                    db_path=self.config["DATABASE_PATH"],
                    workspace_url=self.config["NEXAR_WORKSPACE_URL"],
                    page_size=self.config["PAGE_SIZE"],
                    snapshot_retention_days=self.config["SNAPSHOT_RETENTION_DAYS"],
                )
                previous_snapshot_id = get_previous_snapshot_id(self.config["DATABASE_PATH"], snapshot_id)

                self._update_state(
                    last_snapshot_id=snapshot_id,
                    last_snapshot_created_at=created_at,
                )

                print()
                print(f"[{created_at}] Snapshot {snapshot_id}")
                if pruned_snapshot_count:
                    print(
                        f"Pruned {pruned_snapshot_count} snapshot(s) older than "
                        f"{self.config['SNAPSHOT_RETENTION_DAYS']} day(s)."
                    )
                if previous_snapshot_id is None:
                    print(
                        f"Initial baseline saved with {result['fetchedComponentCount']} components in "
                        f"{self.config['DATABASE_PATH']}."
                    )
                    return

                diff = build_diff_between_snapshots(
                    self.config["DATABASE_PATH"],
                    previous_snapshot_id,
                    snapshot_id,
                )
                summary = diff["summary"]
                print(
                    f"Added: {summary['added']} | Removed: {summary['removed']} | "
                    f"Updated: {summary['updated']} | Revision changed: {summary['revisionChanged']}"
                )

                if not any(summary.values()):
                    print("No component changes detected.")
                    return

                for component in diff["added"]:
                    print(f"NEW      {summarize_component(component)}")
                for component in diff["removed"]:
                    print(f"REMOVED  {summarize_component(component)}")
                for change in diff["revisionChanged"]:
                    log_change(change, "REVISION")
                for change in diff["updated"]:
                    log_change(change, "UPDATED ")

                if self.notifier is not None:
                    try:
                        self.notifier.send_snapshot_diff(snapshot_id, created_at, diff)
                    except Exception as notify_exc:
                        now = datetime.now(timezone.utc).isoformat()
                        print(f"[{now}] Email notifier error: {notify_exc}")
            except Exception as exc:
                self._update_state(last_error=str(exc))
                if self.notifier is not None:
                    try:
                        self.notifier.send_monitor_error(str(exc))
                    except Exception as notify_exc:
                        now = datetime.now(timezone.utc).isoformat()
                        print(f"[{now}] Email notifier error: {notify_exc}")
                raise
            finally:
                finished_at = datetime.now(timezone.utc).isoformat()
                self._update_state(is_running=False, last_finished_at=finished_at)
                if self.notifier is not None and self._state.get("last_error") is None:
                    self.notifier.clear_error_state()

    def run_forever(self):
        print("Background monitor started.")
        while True:
            try:
                self.run_once()
            except Exception as exc:
                now = datetime.now(timezone.utc).isoformat()
                print(f"[{now}] Monitor error: {exc}")

            next_check = datetime.now(timezone.utc).timestamp() + self.config["POLL_INTERVAL_SECONDS"]
            next_check_text = datetime.fromtimestamp(next_check, timezone.utc).isoformat()
            print(f"Next check at {next_check_text}")
            time.sleep(self.config["POLL_INTERVAL_SECONDS"])
