"""Jinja2 template environment, shared by the route handlers."""

from starlette.templating import Jinja2Templates

from . import config

templates = Jinja2Templates(directory=str(config.TEMPLATES_DIR))
