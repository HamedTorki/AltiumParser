import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage


def _as_bool(value):
    return bool(value)


class EmailNotifier:
    def __init__(self, config):
        self.enabled = _as_bool(config.get("EMAIL_ALERTS_ENABLED"))
        self.host = config.get("SMTP_HOST", "")
        self.port = int(config.get("SMTP_PORT", 587))
        self.username = config.get("SMTP_USERNAME", "")
        self.password = config.get("SMTP_PASSWORD", "")
        self.use_tls = bool(config.get("SMTP_USE_TLS"))
        self.use_ssl = bool(config.get("SMTP_USE_SSL"))
        self.from_email = config.get("EMAIL_FROM", "")
        self.to_emails = list(config.get("EMAIL_TO", []))
        self.subject_prefix = config.get("EMAIL_SUBJECT_PREFIX", "[Altium Monitor]")
        self.diff_alerts_enabled = bool(config.get("EMAIL_DIFF_ALERTS_ENABLED"))
        self.diff_max_details = int(config.get("EMAIL_DIFF_MAX_DETAILS", 20))
        self.last_error_key = None

    def is_configured(self):
        return (
            self.enabled
            and bool(self.host)
            and bool(self.from_email)
            and bool(self.to_emails)
        )

    def send(self, subject, body):
        if not self.is_configured():
            return False

        message = EmailMessage()
        message["Subject"] = f"{self.subject_prefix} {subject}".strip()
        message["From"] = self.from_email
        message["To"] = ", ".join(self.to_emails)
        message.set_content(body)

        if self.use_ssl:
            with smtplib.SMTP_SSL(self.host, self.port, context=ssl.create_default_context()) as smtp:
                self._login_if_needed(smtp)
                smtp.send_message(message)
                return True

        with smtplib.SMTP(self.host, self.port) as smtp:
            if self.use_tls:
                smtp.starttls(context=ssl.create_default_context())
            self._login_if_needed(smtp)
            smtp.send_message(message)
            return True

    def _login_if_needed(self, smtp):
        if self.username:
            smtp.login(self.username, self.password)

    def send_monitor_error(self, error_text):
        error_key = error_text.strip()
        if error_key == self.last_error_key:
            return False

        body = "\n".join(
            [
                "The Altium component monitor reported an error.",
                "",
                f"Time: {datetime.now(timezone.utc).isoformat()}",
                "",
                "Error:",
                error_text,
            ]
        )
        sent = self.send("Monitor error", body)
        if sent:
            self.last_error_key = error_key
        return sent

    def clear_error_state(self):
        self.last_error_key = None

    def send_snapshot_diff(self, snapshot_id, created_at, diff):
        if not self.diff_alerts_enabled:
            return False

        summary = diff["summary"]
        if not any(summary.values()):
            return False

        lines = [
            "The Altium component monitor detected snapshot differences.",
            "",
            f"Time: {datetime.now(timezone.utc).isoformat()}",
            f"Snapshot ID: {snapshot_id}",
            f"Snapshot Created At: {created_at}",
            "",
            "Summary:",
            f"  Added: {summary['added']}",
            f"  Removed: {summary['removed']}",
            f"  Updated: {summary['updated']}",
            f"  Revision Changed: {summary['revisionChanged']}",
            "",
            "Details:",
        ]

        detail_count = 0
        detail_limit = max(0, self.diff_max_details)

        for component in diff["added"]:
            if detail_count >= detail_limit:
                break
            lines.append(f"  NEW: {self._summarize_component(component)}")
            detail_count += 1

        for component in diff["removed"]:
            if detail_count >= detail_limit:
                break
            lines.append(f"  REMOVED: {self._summarize_component(component)}")
            detail_count += 1

        for change in diff["revisionChanged"]:
            if detail_count >= detail_limit:
                break
            lines.extend(self._format_change(change, "REVISION"))
            detail_count += 1

        for change in diff["updated"]:
            if detail_count >= detail_limit:
                break
            lines.extend(self._format_change(change, "UPDATED"))
            detail_count += 1

        remaining = (
            summary["added"]
            + summary["removed"]
            + summary["updated"]
            + summary["revisionChanged"]
            - detail_count
        )
        if remaining > 0:
            lines.append("")
            lines.append(f"... and {remaining} more change item(s).")

        subject = (
            f"Snapshot {snapshot_id} changes "
            f"(A:{summary['added']} R:{summary['removed']} U:{summary['updated']} Rev:{summary['revisionChanged']})"
        )
        return self.send(subject, "\n".join(lines))

    def _summarize_component(self, component):
        folder_name = ((component.get("folder") or {}).get("name")) or "-"
        return f"{component.get('name') or '-'} [{component.get('id')}] folder={folder_name}"

    def _format_change(self, change, label):
        lines = [f"  {label}: {self._summarize_component(change['after'])}"]
        if change.get("family"):
            lines.append(f"    family: {change['family']}")
            lines.append(f"    previous revision: {change['before'].get('name')}")
            lines.append(f"    new revision: {change['after'].get('name')}")
        for field_change in change["field_changes"]:
            lines.append(
                f"    field {field_change['field']}: "
                f"{field_change['before']!r} -> {field_change['after']!r}"
            )
        for parameter_change in change["parameter_changes"]:
            before_value = None if parameter_change["before"] is None else parameter_change["before"]["value"]
            after_value = None if parameter_change["after"] is None else parameter_change["after"]["value"]
            lines.append(
                f"    param {parameter_change['name']} ({parameter_change['kind']}): "
                f"{before_value!r} -> {after_value!r}"
            )
        return lines
