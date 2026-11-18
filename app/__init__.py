from flask import Flask

from .auth import init_auth
from .config import Config
from .ui import register_ui_routes
from .web import register_routes


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_object(config or Config)
    init_auth(app)
    register_ui_routes(app)
    register_routes(app)
    return app
