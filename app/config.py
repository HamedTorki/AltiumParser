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


class Config:
    HOST = os.getenv("HOST", "0.0.0.0")
    PORT = int(os.getenv("PORT", "8000"))

    NEXAR_ACCESS_TOKEN = os.getenv("NEXAR_ACCESS_TOKEN", "")
    NEXAR_WORKSPACE_URL = os.getenv("NEXAR_WORKSPACE_URL") or os.getenv("ALTIUM_WORKSPACE_URL", "")
    DATABASE_PATH = os.getenv("DATABASE_PATH", "data/altium_components.db")

    PAGE_SIZE = int(os.getenv("PAGE_SIZE", "100"))
    POLL_INTERVAL_SECONDS = int(os.getenv("POLL_INTERVAL_SECONDS", "30"))
    REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "30"))
    VERIFY_TLS = _as_bool(os.getenv("VERIFY_TLS"), default=False)
