# app.py
"""
Offline-first Flask app with automatic sync.

Features:
  • Automatic push + pull on startup (1s after boot)
  • Automatic push + pull after every db.session.commit() (debounced 2s)
  • Adaptive polling: fast when local has pending work, slow when idle
  • Thread-safe — single lock prevents overlapping sync runs
  • All sync functions run in their own app_context → safe from any thread

NO remote schema migration here — run it once via Render's PSQL console.
"""

import os
import socket
import threading
import time
from datetime import datetime, timezone

from flask import jsonify
from flask_cors import CORS
from flask_socketio import SocketIO
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker, scoped_session

from application.extensions.extensions import *
from application.settings.setup import app
from application.database import *
from application.database.user.user_db import (
    db, User, SYNC_MODELS, SyncMeta,
)

# Blueprints
from application.user_view.user import user
from application.room_view.room import room
from application.guest_view.guest import guest
from application.employee_view.employee import employee
from application.chat.chat_routes import chat_bp

import application.database.user.user_db as models_module


# ============================================================
# REMOTE POSTGRES ENGINE
# ============================================================
REMOTE_URI = "postgresql://asempa_user:6j6R8JI64zZvvtslzdiIZGn272wKIsRE@dpg-d8qnnjnlk1mc73atgki0-a.oregon-postgres.render.com/asempa"

remote_engine = create_engine(
    REMOTE_URI,
    pool_pre_ping=True,
    pool_recycle=300,
    connect_args={"connect_timeout": 5},
)
RemoteSession = scoped_session(sessionmaker(bind=remote_engine))


# ============================================================
# SOCKET.IO STATE
# ============================================================
online_users = {}


def register_socket_handlers(socketio):
    @socketio.on('connect')
    def handle_connect():
        app.logger.info('Socket connected')

    @socketio.on('disconnect')
    def handle_disconnect():
        app.logger.info('Socket disconnected')


# ============================================================
# SYNC WORKER
# ============================================================
MODEL_MAP = {name: getattr(models_module, name) for name in SYNC_MODELS}

_sync_lock = threading.Lock()


def is_online():
    host, port = app.config['SYNC_ONLINE_HOST']
    try:
        socket.create_connection(
            (host, port),
            timeout=app.config['SYNC_ONLINE_TIMEOUT'],
        ).close()
        return True
    except OSError:
        return False


def _get_last_pull(table):
    row = db.session.get(SyncMeta, f"last_pull_{table}")
    return row.value if row else "1970-01-01T00:00:00+00:00"


def _set_last_pull(table, ts):
    key = f"last_pull_{table}"
    row = db.session.get(SyncMeta, key)
    if row:
        row.value = ts.isoformat()
    else:
        db.session.add(SyncMeta(key=key, value=ts.isoformat()))


def _has_pending_local():
    for name in SYNC_MODELS:
        model = MODEL_MAP[name]
        try:
            if model.query.filter_by(is_synced=False).first() is not None:
                return True
        except Exception:
            continue
    return False


def push_changes():
    with app.app_context():
        if not is_online():
            return
        remote = RemoteSession()
        try:
            for name in SYNC_MODELS:
                model = MODEL_MAP[name]
                table = model.__tablename__
                pending = (
                    model.query
                    .filter_by(is_synced=False)
                    .limit(app.config['SYNC_BATCH_SIZE'])
                    .all()
                )
                for row in pending:
                    data = {c.name: getattr(row, c.name)
                            for c in model.__table__.columns}
                    data.pop('id', None)

                    cols = ", ".join(data.keys())
                    placeholders = ", ".join(f":{k}" for k in data.keys())
                    update_set = ", ".join(
                        f"{k}=EXCLUDED.{k}" for k in data.keys() if k != "sync_id"
                    )
                    sql = text(f"""
                        INSERT INTO {table} ({cols}) VALUES ({placeholders})
                        ON CONFLICT (sync_id) DO UPDATE SET {update_set}
                    """)
                    remote.execute(sql, data)
                    row.is_synced = True

            remote.commit()
            db.session.commit()
            app.logger.info("Sync push complete")
        except Exception as e:
            try:
                remote.rollback()
            except Exception:
                pass
            try:
                db.session.rollback()
            except Exception:
                pass
            app.logger.error(f"Push failed: {e}")
            raise
        finally:
            remote.close()


def pull_changes():
    with app.app_context():
        if not is_online():
            return
        remote = RemoteSession()
        try:
            for name in SYNC_MODELS:
                model = MODEL_MAP[name]
                table = model.__tablename__
                last = _get_last_pull(table)

                sql = text(
                    f"SELECT * FROM {table} WHERE updated_at > :ts "
                    f"ORDER BY updated_at ASC LIMIT :lim"
                )
                rows = remote.execute(
                    sql, {"ts": last, "lim": app.config['SYNC_BATCH_SIZE']}
                ).fetchall()

                for r in rows:
                    data = dict(r._mapping)
                    local = model.query.filter_by(sync_id=data["sync_id"]).first()
                    if local:
                        remote_ts = data.get("updated_at")
                        if remote_ts and (not local.updated_at or remote_ts > local.updated_at):
                            for k, v in data.items():
                                if k != "id":
                                    setattr(local, k, v)
                            local.is_synced = True
                    else:
                        data.pop("id", None)
                        local = model(**data)
                        local.is_synced = True
                        db.session.add(local)

                if rows:
                    last_ts = max(r._mapping["updated_at"] for r in rows)
                    _set_last_pull(table, last_ts)

            db.session.commit()
            app.logger.info("Sync pull complete")
        except Exception as e:
            try:
                db.session.rollback()
            except Exception:
                pass
            app.logger.error(f"Pull failed: {e}")
            raise
        finally:
            remote.close()


def run_sync():
    with app.app_context():
        if not _sync_lock.acquire(blocking=False):
            return
        try:
            if not is_online():
                return
            push_changes()
            pull_changes()
        finally:
            _sync_lock.release()


def run_sync_async():
    threading.Thread(target=run_sync, daemon=True).start()


# ============================================================
# AUTO-SYNC ON COMMIT
# ============================================================
def _after_commit(session):
    if not app.config.get('SYNC_ENABLED', True):
        return
    now = time.time()
    last = getattr(app, '_last_autosync_trigger', 0)
    if now - last < 2:
        return
    app._last_autosync_trigger = now

    if is_online():
        run_sync_async()


@event.listens_for(db.session, 'after_commit')
def _after_commit_listener(session):
    try:
        _after_commit(session)
    except Exception:
        app.logger.exception("Auto-sync trigger failed")


# ============================================================
# APP INIT
# ============================================================
CORS(app, origins="*")

with app.app_context():
    db.create_all()

guard.init_app(app, User)


# ============================================================
# SOCKET.IO
# ============================================================
socketio = SocketIO(
    app,
    cors_allowed_origins="*",
    async_mode='threading',
    ping_timeout=60,
    ping_interval=25,
    max_http_buffer_size=1e6,
)
register_socket_handlers(socketio)
app.config['ONLINE_USERS'] = online_users


# ============================================================
# BLUEPRINTS
# ============================================================
app.register_blueprint(user,     url_prefix="/user")
app.register_blueprint(room,     url_prefix="/room")
app.register_blueprint(guest,    url_prefix="/guest")
app.register_blueprint(employee, url_prefix="/employee")
app.register_blueprint(chat_bp,  url_prefix='/api/chat')


# ============================================================
# HEALTH
# ============================================================
@app.route('/')
def index():
    return jsonify({
        'status': 'Chat server running',
        'online_users': len(online_users),
        'timestamp': datetime.now(timezone.utc).isoformat(),
    }), 200


@app.route('/api/health')
def health_check():
    return jsonify({
        'status': 'healthy',
        'online_users': len(online_users),
        'timestamp': datetime.now(timezone.utc).isoformat(),
    }), 200


# ============================================================
# SYNC ENDPOINTS
# ============================================================
@app.route('/sync/status')
def sync_status():
    pending = {}
    total_pending = 0
    for name in SYNC_MODELS:
        model = MODEL_MAP[name]
        try:
            count = model.query.filter_by(is_synced=False, is_deleted=False).count()
        except Exception:
            count = 0
        if count:
            pending[name] = count
            total_pending += count

    last_pulls = {}
    for row in SyncMeta.query.filter(SyncMeta.key.like('last_pull_%')).all():
        table = row.key.replace('last_pull_', '', 1)
        last_pulls[table] = row.value

    return jsonify({
        'online': is_online(),
        'sync_enabled': app.config.get('SYNC_ENABLED', True),
        'total_pending': total_pending,
        'pending_by_model': pending,
        'last_pull_by_table': last_pulls,
        'server_time': datetime.now(timezone.utc).isoformat(),
    }), 200


@app.route('/sync/run', methods=['POST'])
def sync_run_now():
    if not is_online():
        return jsonify({'ok': False, 'error': 'No internet connection'}), 503
    try:
        run_sync()
        return jsonify({'ok': True, 'message': 'Sync completed'}), 200
    except Exception as e:
        app.logger.exception('Manual sync failed')
        return jsonify({'ok': False, 'error': str(e)}), 500


@app.route('/sync/push', methods=['POST'])
def sync_push_now():
    if not is_online():
        return jsonify({'ok': False, 'error': 'No internet connection'}), 503
    try:
        push_changes()
        return jsonify({'ok': True, 'message': 'Push completed'}), 200
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)}), 500


@app.route('/sync/pull', methods=['POST'])
def sync_pull_now():
    if not is_online():
        return jsonify({'ok': False, 'error': 'No internet connection'}), 503
    try:
        pull_changes()
        return jsonify({'ok': True, 'message': 'Pull completed'}), 200
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)}), 500


# ============================================================
# BACKGROUND SYNC LOOP
# ============================================================
def sync_loop():
    app.logger.info("Sync loop starting — initial sync in 1s...")
    time.sleep(1)

    while True:
        try:
            if app.config.get('SYNC_ENABLED', True) and is_online():
                run_sync()
        except Exception:
            app.logger.exception('Background sync loop error')

        try:
            has_work = _has_pending_local()
        except Exception:
            has_work = False

        sleep_sec = (
            app.config.get('SYNC_FAST_INTERVAL_SEC', 5)
            if has_work
            else app.config.get('SYNC_INTERVAL_SEC', 60)
        )
        time.sleep(sleep_sec)


def _start_sync_thread():
    if app.debug and os.environ.get('WERKZEUG_RUN_MAIN') != 'true':
        return
    t = threading.Thread(target=sync_loop, name='sync-loop', daemon=True)
    t.start()
    app.logger.info('Background sync thread started')


# ============================================================
# RUN
# ============================================================
if __name__ == '__main__':
    _start_sync_thread()
    socketio.run(
        app,
        host='0.0.0.0',
        port=5000,
        debug=True,
        allow_unsafe_werkzeug=True,
    )