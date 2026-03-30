from .monitor import MonitorService
from .nexar_client import NexarClient


def build_client(app):
    token = app.config["NEXAR_ACCESS_TOKEN"]
    if not token:
        raise ValueError("Set NEXAR_ACCESS_TOKEN before starting the service.")

    workspace_url = app.config["NEXAR_WORKSPACE_URL"]
    if not workspace_url:
        raise ValueError("Set NEXAR_WORKSPACE_URL before starting the service.")

    return NexarClient(
        access_token=token,
        verify_tls=app.config["VERIFY_TLS"],
        request_timeout=app.config["REQUEST_TIMEOUT"],
    )


def get_monitor_service(app):
    monitor = app.extensions.get("monitor_service")
    if monitor is None:
        client = build_client(app)
        monitor = MonitorService(client, app.config)
        app.extensions["monitor_service"] = monitor
    return monitor


def start_monitor_service(app):
    monitor = get_monitor_service(app)
    monitor.start()
    return monitor
