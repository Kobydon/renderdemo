# application/settings/setup.py
"""
Configuration for offline-first Flask app.

- LOCAL SQLite : always used by the app (fast, works offline)
- REMOTE Postgres (Render) : only used by the background sync worker
"""

import os
from flask import Flask

# Import the ALREADY-INSTANTIATED extension objects from extensions.py
# DO NOT create new instances here — they already exist in extensions.py
from application.extensions.extensions import (
    db, migrate, ma, api, mail, cors, guard,
)


# ============================================================
# FLASK APP — created HERE, and only here
# ============================================================
app = Flask(__name__)


# ============================================================
# RECAPTCHA
# ============================================================
app.config['RECAPTCHA_PUBLIC_KEY']  = '6LccceQaAAAAAFVTwhHp1SNNwddLxhpybkazgKYw'
app.config['RECAPTCHA_PRIVATE_KEY'] = '6LccceQaAAAAALRTre2F1LYBWHpykc9Fgv5ATkcd'


# ============================================================
# MAIL
# ============================================================
app.config['MAIL_SERVER']    = 'smtp.gmail.com'
app.config['MAIL_PORT']      = 587
app.config['MAIL_USE_TLS']   = True
app.config['MAIL_USE_SSL']   = False
app.config['MAIL_USERNAME']  = 'afgghana@gmail.com'
app.config['MAIL_PASSWORD']  = 'kakd vhut ojpc bvoi'


# ============================================================
# SECRETS / JWT
# ============================================================
app.secret_key = os.environ.get('FLASK_SECRET_KEY', 'secrete key')
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', '0527')
app.config["JWT_ACCESS_LIFESPAN"]  = {"hours": 43}
app.config["JWT_REFRESH_LIFESPAN"] = {"days": 30}


# ============================================================
# DATABASE — LOCAL SQLite
# ============================================================
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
LOCAL_DB_PATH = os.path.join(BASE_DIR, '..', '..', 'instance', 'local.db')
os.makedirs(os.path.dirname(LOCAL_DB_PATH), exist_ok=True)

app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{LOCAL_DB_PATH}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
    "pool_pre_ping": True,
    "connect_args": {
        "check_same_thread": False,
        "timeout": 30,
    },
}


# ============================================================
# REMOTE Postgres URI — used ONLY by the sync worker
# ============================================================
REMOTE_DATABASE_URI = os.environ.get(
    'REMOTE_DATABASE_URI',
    'postgresql://asempa_user:6j6R8JI64zZvvtslzdiIZGn272wKIsRE'
    '@dpg-d8qnnjnlk1mc73atgki0-a.oregon-postgres.render.com/asempa',
)
app.config['REMOTE_DATABASE_URI'] = REMOTE_DATABASE_URI


# ============================================================
# SYNC SETTINGS
# ============================================================
app.config['SYNC_ENABLED']        = True
app.config['SYNC_INTERVAL_SEC']   = 60
app.config['SYNC_BATCH_SIZE']     = 200
app.config['SYNC_ONLINE_TIMEOUT'] = 3
app.config['SYNC_ONLINE_HOST']    = ('8.8.8.8', 53)
app.config['TESTING'] = False


# ============================================================
# INITIALISE EXTENSIONS AGAINST `app`
# ============================================================
db.init_app(app)
migrate.init_app(app, db)
ma.init_app(app)
api.init_app(app)
mail.init_app(app)
cors.init_app(app)
# guard.init_app(app, User) is done in app.py after User model is imported