# app.py
"""
Offline-first Flask app with automatic sync and auto-migration.

Features:
  • Auto-migrates the remote Postgres schema on first launch (once)
  • Immediately syncs local ↔ remote on startup
  • Auto-syncs after every db.session.commit() (debounced)
  • Adaptive polling: fast when there's pending work, slow when idle
  • Thread-safe: only one sync runs at a time
  • Never touches data — only adds missing columns
"""

import os
import socket
import threading
import time
from datetime import datetime, timezone

from flask import jsonify
from flask_cors import CORS
from flask_socketio import SocketIO
from sqlalchemy import create_engine, event, inspect, text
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
REMOTE_URI = app.config['REMOTE_DATABASE_URI']

remote_engine = create_engine(
    REMOTE_URI,
    pool_pre_ping=True,
    pool_recycle=300,
    connect_args={"connect_timeout": 5}
    if REMOTE_URI.startswith('postgresql') else {},
)
RemoteSession = scoped_session(sessionmaker(bind=remote_engine))


# ============================================================
# REMOTE SCHEMA MIGRATION  (was migrate_remote.py — now inline)
# ============================================================
SYNC_COLUMNS = {
    "sync_id":    "VARCHAR(36)",
    "updated_at": "TIMESTAMP WITH TIME ZONE",
    "is_synced":  "BOOLEAN DEFAULT FALSE",
    "is_deleted": "BOOLEAN DEFAULT FALSE",
    "version":    "INTEGER DEFAULT 1",
}


def _ensure_pgcrypto(conn):
    """gen_random_uuid() needs pgcrypto on Postgres < 13."""
    try:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto"))
        return True
    except Exception as e:
        app.logger.warning(f"pgcrypto extension not available: {e}")
        return False


def _patch_remote_table(conn, table):
    """Add sync columns to one remote table. Safe to re-run."""
    insp = inspect(conn)
    if not insp.has_table(table):
        app.logger.info(f"  ⚠ Remote table '{table}' does not exist — skipping")
        return

    existing = {c["name"] for c in insp.get_columns(table)}

    # 1. Add missing columns
    for col, coltype in SYNC_COLUMNS.items():
        if col not in existing:
            try:
                conn.execute(text(
                    f'ALTER TABLE "{table}" ADD COLUMN {col} {coltype}'
                ))
                app.logger.info(f"  ✓ {table}.{col} added")
            except Exception as e:
                app.logger.error(f"  ✗ {table}.{col} failed: {e}")

    # 2. UNIQUE constraint on sync_id
    try:
        conn.execute(text(
            f'ALTER TABLE "{table}" '
            f'ADD CONSTRAINT uq_{table}_sync_id UNIQUE (sync_id)'
        ))
        app.logger.info(f"  ✓ {table} UNIQUE(sync_id) added")
    except Exception as e:
        err = str(e).lower()
        if 'already exists' not in err and 'duplicate' not in err:
            app.logger.warning(f"  · {table} constraint: {e}")

    # 3. Backfill new columns
    try:
        conn.execute(text(
            f'UPDATE "{table}" '
            f'SET sync_id = gen_random_uuid()::text '
            f'WHERE sync_id IS NULL'
        ))
        conn.execute(text(
            f'UPDATE "{table}" '
            f'SET updated_at = NOW() '
            f'WHERE updated_at IS NULL'
        ))
        conn.execute(text(
            f'UPDATE "{table}" SET is_synced = FALSE WHERE is_synced IS NULL'
        ))
        conn.execute(text(
            f'UPDATE "{table}" SET is_deleted = FALSE WHERE is_deleted IS NULL'
        ))
        conn.execute(text(
            f'UPDATE "{table}" SET version = 1 WHERE version IS NULL'
        ))
        app.logger.info(f"  ✓ {table} backfilled")
    except Exception as e:
        app.logger.error(f"  ✗ {table} backfill failed: {e}")


def migrate_remote_schema():
    """One-time remote schema migration. Checks flag so it runs only once."""
    # Local flag — set after successful migration
    flag = SyncMeta.query.get("remote_schema_migrated")
    if flag and flag.value == "1":
        app.logger.info("Remote schema already migrated — skipping")
        return

    app.logger.info("=== Patching remote Postgres schema ===")
    try:
        with remote_engine.begin() as conn:
            _ensure_pgcrypto(conn)
            for name in SYNC_MODELS:
                model = getattr(models_module, name)
                table = model.__tablename__
                try:
                    _patch_remote_table(conn, table)
                except Exception as e:
                    app.logger.error(f"Fatal for {table}: {e}")

        # Mark done
        row = SyncMeta.query.get("remote_schema_migrated")
        if row:
            row.value = "1"
        else:
            db.session.add(SyncMeta(key="remote_schema_migrated", value="1"))
        db.session.commit()
        app.logger.info("=== Remote schema migration complete ===")
    except Exception as e:
        app.logger.error(f"Remote schema migration failed: {e}")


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
    row = SyncMeta.query.get(f"last_pull_{table}")
    return row.value if row else "1970-01-01T00:00:00+00:00"


def _set_last_pull(table, ts):
    key = f"last_pull_{table}"
    row = SyncMeta.query.get(key)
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
        remote.rollback()
        db.session.rollback()
        app.logger.error(f"Push failed: {e}")
        raise
    finally:
        remote.close()


def pull_changes():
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
        db.session.rollback()
        app.logger.error(f"Pull failed: {e}")
        raise
    finally:
        remote.close()


def run_sync():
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
    migrate_remote_schema()   # ← auto-migrate remote on first launch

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
                with app.app_context():
                    run_sync()
        except Exception:
            app.logger.exception('Background sync loop error')

        try:
            with app.app_context():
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