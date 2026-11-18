import os
from datetime import datetime, time, timezone
from functools import wraps

from flask import current_app, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from .env_store import read_env_file, update_env_file
from .runtime import get_monitor_service, refresh_monitor_service_client
from .service import (
    build_diff_from_days_ago_range,
    build_diff_from_minutes_ago,
    build_diff_from_time_range,
    build_latest_diff,
)


def _ui_login_enabled():
    config = current_app.config
    return bool(
        config.get("WEB_LOGIN_REQUIRED")
        and config.get("WEB_USERNAME")
        and config.get("WEB_PASSWORD")
    )


def _is_authenticated():
    return bool(session.get("ui_authenticated"))


def _password_matches(expected_password, submitted_password):
    if expected_password.startswith(("pbkdf2:", "scrypt:")):
        return check_password_hash(expected_password, submitted_password)
    return submitted_password == expected_password


def login_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not _ui_login_enabled():
            return view_func(*args, **kwargs)
        if _is_authenticated():
            return view_func(*args, **kwargs)
        return redirect(url_for("login", next=request.full_path if request.query_string else request.path))

    return wrapped


def _build_ui_payload(args):
    mode = args.get("mode", "latest")
    db_path = current_app.config["DATABASE_PATH"]

    if mode == "latest":
        payload = build_latest_diff(db_path)
    elif mode == "minutes":
        minutes = int(args.get("minutes", "10"))
        payload = build_diff_from_minutes_ago(db_path, minutes)
    elif mode == "days":
        from_days_ago = int(args.get("fromDaysAgo", "5"))
        to_days_ago = int(args.get("toDaysAgo", "2"))
        payload = build_diff_from_days_ago_range(db_path, from_days_ago, to_days_ago)
    elif mode == "range":
        from_value = args.get("from", "")
        to_value = args.get("to", "")
        if not from_value or not to_value:
            raise ValueError("Set both 'from' and 'to' to use absolute date range mode.")
        from_iso = _normalize_ui_datetime(from_value, boundary="start")
        to_iso = _normalize_ui_datetime(to_value, boundary="end")
        payload = build_diff_from_time_range(
            db_path,
            from_iso,
            to_iso,
            requested_from=from_value,
            requested_to=to_value,
        )
    else:
        raise ValueError("Unsupported UI mode.")

    return mode, payload


def _normalize_ui_datetime(raw_value, *, boundary):
    value = raw_value.strip()
    if not value:
        raise ValueError("Date value cannot be empty.")

    try:
        if len(value) == 10 and value[4] == "-" and value[7] == "-":
            parsed_date = datetime.strptime(value, "%Y-%m-%d").date()
            if boundary == "start":
                parsed = datetime.combine(parsed_date, time.min, tzinfo=timezone.utc)
            else:
                parsed = datetime.combine(parsed_date, time.max, tzinfo=timezone.utc)
            return parsed.isoformat()

        normalized = value.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        else:
            parsed = parsed.astimezone(timezone.utc)
        return parsed.isoformat()
    except ValueError as exc:
        raise ValueError(
            "Use YYYY-MM-DD or ISO-8601 datetime values in the absolute range fields."
        ) from exc


def _mask_secret(value):
    if not value:
        return ""
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]}"


def _settings_values():
    env_values = read_env_file(current_app.config["ENV_FILE_PATH"])
    return {
        "NEXAR_ACCESS_TOKEN": env_values.get("NEXAR_ACCESS_TOKEN", current_app.config.get("NEXAR_ACCESS_TOKEN", "")),
        "NEXAR_CLIENT_ID": env_values.get("NEXAR_CLIENT_ID", current_app.config.get("NEXAR_CLIENT_ID", "")),
        "NEXAR_CLIENT_SECRET": env_values.get(
            "NEXAR_CLIENT_SECRET",
            current_app.config.get("NEXAR_CLIENT_SECRET", ""),
        ),
        "ALTIUM_WORKSPACE_URL": env_values.get(
            "ALTIUM_WORKSPACE_URL",
            current_app.config.get("NEXAR_WORKSPACE_URL", ""),
        ),
    }


def register_ui_routes(app):
    @app.get("/")
    def index():
        return redirect(url_for("ui_dashboard"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if not _ui_login_enabled():
            return redirect(url_for("ui_dashboard"))

        error = None
        if request.method == "POST":
            username = request.form.get("username", "")
            password = request.form.get("password", "")
            expected_username = current_app.config["WEB_USERNAME"]
            expected_password = current_app.config["WEB_PASSWORD"]

            if username == expected_username and _password_matches(expected_password, password):
                session["ui_authenticated"] = True
                session["ui_username"] = username
                next_url = request.args.get("next") or url_for("ui_dashboard")
                return redirect(next_url)

            error = "Invalid username or password."

        return render_template(
            "login.html",
            error=error,
            login_enabled=True,
        )

    @app.get("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/ui/settings")
    @login_required
    def ui_settings():
        values = _settings_values()
        return render_template(
            "settings.html",
            user=session.get("ui_username"),
            login_enabled=_ui_login_enabled(),
            masked_values={key: _mask_secret(value) for key, value in values.items()},
        )

    @app.post("/ui/settings")
    @login_required
    def ui_save_settings():
        updates = {
            "NEXAR_ACCESS_TOKEN": request.form.get("NEXAR_ACCESS_TOKEN", "").strip(),
            "NEXAR_CLIENT_ID": request.form.get("NEXAR_CLIENT_ID", "").strip(),
            "NEXAR_CLIENT_SECRET": request.form.get("NEXAR_CLIENT_SECRET", "").strip(),
            "ALTIUM_WORKSPACE_URL": request.form.get("ALTIUM_WORKSPACE_URL", "").strip(),
        }

        non_empty_updates = {key: value for key, value in updates.items() if value}
        if not non_empty_updates:
            flash("No settings were changed.", "error")
            return redirect(url_for("ui_settings"))

        update_env_file(current_app.config["ENV_FILE_PATH"], non_empty_updates)
        for key, value in non_empty_updates.items():
            os.environ[key] = value
            current_app.config[key] = value
            if key == "ALTIUM_WORKSPACE_URL":
                os.environ["NEXAR_WORKSPACE_URL"] = value
                current_app.config["NEXAR_WORKSPACE_URL"] = value

        try:
            refresh_monitor_service_client(current_app)
        except Exception as exc:
            flash(f"Settings saved, but monitor client refresh failed: {exc}", "error")
            return redirect(url_for("ui_settings"))

        flash("Nexar settings saved successfully.", "success")
        return redirect(url_for("ui_settings"))

    @app.get("/ui")
    @login_required
    def ui_dashboard():
        payload = None
        error = None
        active_mode = request.args.get("mode", "latest")

        try:
            active_mode, payload = _build_ui_payload(request.args)
        except Exception as exc:
            error = str(exc)

        return render_template(
            "dashboard.html",
            active_mode=active_mode,
            payload=payload,
            error=error,
            user=session.get("ui_username"),
            login_enabled=_ui_login_enabled(),
        )

    @app.post("/ui/snapshot")
    @login_required
    def ui_take_snapshot():
        try:
            monitor = get_monitor_service(current_app)
            monitor.run_once()
            flash("Manual snapshot completed successfully.", "success")
        except Exception as exc:
            flash(f"Manual snapshot failed: {exc}", "error")

        return redirect(url_for("ui_dashboard"))
