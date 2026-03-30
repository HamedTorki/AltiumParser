from flask import Flask

from .config import Config
from .web import register_routes


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_object(config or Config)
    register_routes(app)
    return app
