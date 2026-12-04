# application/extensions/extensions.py
"""
Extension objects — instantiated WITHOUT app.
They are initialized later via `init_app(app)` in setup.py.
"""

from flask import (
    Flask, render_template, request, url_for,
    flash, redirect, g, Response, jsonify,
)
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from sqlalchemy import DateTime
from sqlalchemy.sql import func
from flask_marshmallow import Marshmallow
from flask_restful import (
    Api, Resource, marshal, reqparse, abort, fields, marshal_with,
)
from flask_cors import CORS, cross_origin
import flask_praetorian
from flask_mail import Mail, Message
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from datetime import datetime
import base64
import tempfile


# ============================================================
# INSTANCES — no `app` passed here
# ============================================================
db      = SQLAlchemy()
migrate = Migrate()
ma      = Marshmallow()
api     = Api()
mail    = Mail()
cors    = CORS()
guard   = flask_praetorian.Praetorian()


__all__ = [
    "Flask", "render_template", "request", "url_for",
    "flash", "redirect", "g", "Response", "jsonify",
    "SQLAlchemy", "Migrate", "DateTime", "func",
    "Marshmallow", "Api", "Resource", "marshal",
    "reqparse", "abort", "fields", "marshal_with",
    "CORS", "cross_origin", "flask_praetorian", "Mail", "Message",
    "wraps", "generate_password_hash", "check_password_hash",
    "secure_filename", "datetime", "base64", "tempfile",
    "db", "migrate", "ma", "api", "mail", "cors", "guard",
]