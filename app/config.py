import os
from pathlib import Path


def _load_dotenv(dotenv_path=".env"):
    env_file = Path(dotenv_path)
    if not env_file.exists():
        return

    for line in env_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue

        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()


def _as_bool(value, default=False):
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_csv(value, default=""):
    raw = value if value is not None else default
    return [item.strip() for item in raw.split(",") if item.strip()]


def _load_email_list(file_path):
    if not file_path:
        return []

    path = Path(file_path)
    if not path.exists():
        return []

    emails = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        emails.extend(item.strip() for item in stripped.split(",") if item.strip())
    return emails


class Config:
    ENV_FILE_PATH = os.getenv("ENV_FILE_PATH", ".env")
    SECRET_KEY = os.getenv("SECRET_KEY", "change-me-in-production")
    HOST = os.getenv("HOST", "0.0.0.0")
    PORT = int(os.getenv("PORT", "8000"))

    NEXAR_ACCESS_TOKEN = os.getenv("NEXAR_ACCESS_TOKEN", "")
    NEXAR_CLIENT_ID = os.getenv("NEXAR_CLIENT_ID", "")
    NEXAR_CLIENT_SECRET = os.getenv("NEXAR_CLIENT_SECRET", "")
    NEXAR_WORKSPACE_URL = os.getenv("NEXAR_WORKSPACE_URL") or os.getenv("ALTIUM_WORKSPACE_URL", "")
    DATABASE_PATH = os.getenv("DATABASE_PATH", "data/altium_components.db")

    PAGE_SIZE = int(os.getenv("PAGE_SIZE", "100"))
    POLL_INTERVAL_SECONDS = int(os.getenv("POLL_INTERVAL_SECONDS", "7200"))
    SNAPSHOT_RETENTION_DAYS = int(os.getenv("SNAPSHOT_RETENTION_DAYS", "2"))
    REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "30"))
    VERIFY_TLS = _as_bool(os.getenv("VERIFY_TLS"), default=False)

    AUTH_REQUIRED = _as_bool(os.getenv("AUTH_REQUIRED"), default=False)
    AUTH_EXEMPT_PATHS = _as_csv(
        os.getenv("AUTH_EXEMPT_PATHS"),
        default="/health,/,/login,/logout,/ui,/static/",
    )
    OIDC_ISSUER_URL = os.getenv("OIDC_ISSUER_URL", "").rstrip("/")
    OIDC_JWKS_URL = os.getenv("OIDC_JWKS_URL", "")
    OIDC_AUDIENCE = os.getenv("OIDC_AUDIENCE", "")
    OIDC_ALGORITHMS = _as_csv(os.getenv("OIDC_ALGORITHMS"), default="RS256")

    WEB_LOGIN_REQUIRED = _as_bool(os.getenv("WEB_LOGIN_REQUIRED"), default=False)
    WEB_USERNAME = os.getenv("WEB_USERNAME", "")
    WEB_PASSWORD = os.getenv("WEB_PASSWORD", "")

    EMAIL_ALERTS_ENABLED = _as_bool(os.getenv("EMAIL_ALERTS_ENABLED"), default=False)
    SMTP_HOST = os.getenv("SMTP_HOST", "")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USERNAME = os.getenv("SMTP_USERNAME", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    SMTP_USE_TLS = _as_bool(os.getenv("SMTP_USE_TLS"), default=True)
    SMTP_USE_SSL = _as_bool(os.getenv("SMTP_USE_SSL"), default=False)
    EMAIL_FROM = os.getenv("EMAIL_FROM", "")
    EMAIL_TO_FILE = os.getenv("EMAIL_TO_FILE", "email_recipients.txt")
    EMAIL_TO = _load_email_list(os.getenv("EMAIL_TO_FILE", "email_recipients.txt")) or _as_csv(
        os.getenv("EMAIL_TO"),
        default="",
    )
    EMAIL_SUBJECT_PREFIX = os.getenv("EMAIL_SUBJECT_PREFIX", "[Altium Monitor]")
    EMAIL_DIFF_ALERTS_ENABLED = _as_bool(os.getenv("EMAIL_DIFF_ALERTS_ENABLED"), default=False)
    EMAIL_DIFF_MAX_DETAILS = int(os.getenv("EMAIL_DIFF_MAX_DETAILS", "20"))
