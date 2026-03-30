from app import create_app
from app.runtime import start_monitor_service


app = create_app()


if __name__ == "__main__":
    start_monitor_service(app)
    app.run(host=app.config["HOST"], port=app.config["PORT"])
