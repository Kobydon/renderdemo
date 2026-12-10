"""
Local SQLite storage for offline use (Python standard library only).

* cache  : last server answer for every list/report, so screens open offline
* outbox : changes made while offline, waiting to be sent to the online server
* idmap  : temporary offline ids -> real server ids (e.g. a customer created offline)
* creds  : salted hash of the password of users who signed in online on this PC,
           so they can sign in again while offline
"""
import os
import sys
import json
import time
import uuid
import hashlib
import sqlite3
import threading


def data_dir():
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.path.join(os.path.expanduser("~"), ".local", "share")
    d = os.path.join(base, "AssempaFieGraphicsDesktop")
    if not os.path.isdir(d):
        os.makedirs(d)
    return d


class LocalStore(object):
    def __init__(self, path=None):
        self.path = path or os.path.join(data_dir(), "offline.db")
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        with self.lock:
            self.db.executescript("""
            CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, data TEXT, updated REAL);
            CREATE TABLE IF NOT EXISTS outbox (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                op_id TEXT UNIQUE, method TEXT, path TEXT, body TEXT, label TEXT,
                temp_id TEXT, created REAL, status TEXT, error TEXT, user TEXT);
            CREATE TABLE IF NOT EXISTS idmap (temp TEXT PRIMARY KEY, real TEXT);
            CREATE TABLE IF NOT EXISTS creds (username TEXT PRIMARY KEY, salt TEXT, hash TEXT,
                token TEXT, user_json TEXT, updated REAL);
            """)
            self.db.commit()

    # ------------------------------------------------------------ cache
    @staticmethod
    def key(method, path, body=None):
        return "%s %s %s" % (method, path, json.dumps(body, sort_keys=True) if body else "")

    def cache_put(self, key, data):
        with self.lock:
            self.db.execute("REPLACE INTO cache VALUES (?,?,?)", (key, json.dumps(data), time.time()))
            self.db.commit()

    def cache_get(self, key):
        with self.lock:
            r = self.db.execute("SELECT data, updated FROM cache WHERE key=?", (key,)).fetchone()
        if not r:
            return None, None
        return json.loads(r[0]), r[1]

    # ------------------------------------------------------------ outbox
    def queue(self, method, path, body, label, user, temp_id=None):
        """Store a change. Refuses an identical change queued in the last 10 s (double click)."""
        body_txt = json.dumps(body, sort_keys=True) if body is not None else ""
        with self.lock:
            dup = self.db.execute(
                "SELECT op_id, temp_id FROM outbox WHERE method=? AND path=? AND body=? AND created>? "
                "AND status IN ('pending','sending')", (method, path, body_txt, time.time() - 10)).fetchone()
            if dup:
                return dup[0], dup[1], True
            op_id = uuid.uuid4().hex
            self.db.execute("INSERT INTO outbox (op_id, method, path, body, label, temp_id, created, status, "
                            "error, user) VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (op_id, method, path, body_txt, label, temp_id, time.time(), "pending", "", user))
            self.db.commit()
        return op_id, temp_id, False

    def pending(self):
        with self.lock:
            cur = self.db.execute("SELECT seq, op_id, method, path, body, label, temp_id, created, status, "
                                  "error, user FROM outbox ORDER BY seq")
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]

    def get_op(self, op_id):
        for op in self.pending():
            if op["op_id"] == op_id:
                return op
        return None

    def has_login(self, username):
        with self.lock:
            return self.db.execute("SELECT 1 FROM creds WHERE username=?",
                                   (username.lower(),)).fetchone() is not None

    def count_waiting(self):
        with self.lock:
            return self.db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0]

    def set_status(self, op_id, status, error=""):
        with self.lock:
            self.db.execute("UPDATE outbox SET status=?, error=? WHERE op_id=?", (status, error, op_id))
            self.db.commit()

    def remove(self, op_id):
        with self.lock:
            self.db.execute("DELETE FROM outbox WHERE op_id=?", (op_id,))
            self.db.commit()

    # ------------------------------------------------------------ id mapping
    def map_id(self, temp, real):
        with self.lock:
            self.db.execute("REPLACE INTO idmap VALUES (?,?)", (temp, str(real)))
            # rewrite every waiting change that still uses the temporary id
            for seq, path, body in self.db.execute("SELECT seq, path, body FROM outbox").fetchall():
                if temp in (path or "") or temp in (body or ""):
                    new_body = body.replace('"%s"' % temp, json.dumps(_num(real))).replace(temp, str(real))
                    self.db.execute("UPDATE outbox SET path=?, body=? WHERE seq=?",
                                    (path.replace(temp, str(real)), new_body, seq))
            self.db.commit()

    # ------------------------------------------------------------ credentials
    def save_login(self, username, password, token, user):
        salt = uuid.uuid4().hex
        h = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000).hex()
        with self.lock:
            self.db.execute("REPLACE INTO creds VALUES (?,?,?,?,?,?)",
                            (username.lower(), salt, h, token, json.dumps(user), time.time()))
            self.db.commit()

    def check_login(self, username, password):
        with self.lock:
            r = self.db.execute("SELECT salt, hash, token, user_json FROM creds WHERE username=?",
                                (username.lower(),)).fetchone()
        if not r:
            return None
        h = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), r[0].encode("utf-8"), 120000).hex()
        if h != r[1]:
            return None
        return r[2], json.loads(r[3])


def _num(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return str(v)
