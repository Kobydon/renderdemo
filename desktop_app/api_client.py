"""
HTTP client for the AssempaFie Graphics Flask API, with offline support.

Online  : every request goes to the online server (the online PostgreSQL database).
Offline : lists/reports come from the last saved copy on this PC, and changes are
          queued in the local outbox and sent automatically when the internet is back.

Duplicate protection
  1. A change is only queued when the server could NOT be reached at all,
     so it never arrived there.
  2. Each queued change has a unique id and is removed only after the server
     confirms it was saved.
  3. If the connection drops in the middle of sending (the server may or may not
     have saved it) the change is NOT resent automatically - it is marked
     "check needed" for a person to confirm in the Sync screen.
  4. The same change submitted twice within 10 seconds (double click) is ignored.
  5. Only one sync can run at a time.

Standard library only - works on Python 3.7 with nothing to install.
"""
import json
import datetime
import ssl
import time
import uuid
import socket
import threading
import http.client
import urllib.parse
import urllib.request
import urllib.error

import config
from local_store import LocalStore


class ApiError(Exception):
    def __init__(self, message, status=None):
        Exception.__init__(self, message)
        self.status = status


class AuthError(ApiError):
    pass


class NotSent(ApiError):
    """The server could not be reached - the request never arrived."""


class MaybeSent(ApiError):
    """The connection broke after sending - the server may have saved it."""


# POST endpoints that only READ data (reports / searches) - never queued
READ_POST_WORDS = ("search", "report", "balance_sheet", "preview", "load_held", "get_", "searchdates")
# Friendly names for the Sync screen
LABELS = [
    ("hold_and_pay", "Sale / payment"), ("hold_order", "Held order"), ("add_customer", "New customer"),
    ("update_customer", "Customer change"), ("add_expense", "Expense"), ("add_income", "Income"),
    ("add_session", "Open session"), ("close_session", "Close session"), ("add_item", "New item"),
    ("add_stock", "Stock"), ("add_purchase", "Purchase request"), ("add_attendance", "Attendance"),
    ("delete_", "Delete"), ("update_", "Update"), ("add_", "New record"),
]


def rows(res):
    """Turn any list-like API answer into a list of dicts."""
    if res is None:
        return []
    if isinstance(res, list):
        return [r if isinstance(r, dict) else {"value": r} for r in res]
    if isinstance(res, dict):
        for key in ("data", "orders", "items", "results", "history", "rates",
                    "payments", "messages", "packages", "records", "list"):
            v = res.get(key)
            if isinstance(v, list):
                return rows(v)
        for v in res.values():
            if isinstance(v, list) and (not v or isinstance(v[0], dict)):
                return rows(v)
        return [res]
    return [{"value": res}]


def is_read(method, path):
    if method == "GET":
        return True
    if method == "POST":
        p = path.lower()
        return any(w in p for w in READ_POST_WORDS)
    return False


def label_for(path):
    for key, label in LABELS:
        if key in path:
            return label
    return path


class ApiClient(object):
    def __init__(self, base_url=config.API_URL):
        self.base_url = base_url.rstrip("/")
        self.token = None
        self.user = None
        self.online = True             # last known connection state
        self.offline_login = False
        self.last_cache_time = None    # set when an answer came from the saved copy
        self.store = LocalStore()
        self._ssl = ssl.create_default_context()
        self._sync_lock = threading.Lock()
        self._local = threading.local()      # one kept-alive connection per thread (reads only)

    @property
    def base_url(self):
        return self._base

    @base_url.setter
    def base_url(self, v):
        self._base = v.rstrip("/")
        self._parts = urllib.parse.urlsplit(self._base)
        self._local = threading.local()

    # ------------------------------------------------------------ fast reads
    def _use_fast(self, method, path):
        if not is_read(method, path) or self._parts.scheme not in ("http", "https"):
            return False
        return not urllib.request.getproxies().get(self._parts.scheme)

    def _new_conn(self, timeout):
        p = self._parts
        if p.scheme == "https":
            return http.client.HTTPSConnection(p.hostname, p.port or 443, timeout=timeout, context=self._ssl)
        return http.client.HTTPConnection(p.hostname, p.port or 80, timeout=timeout)

    def _http_fast(self, method, path, body, headers, timeout):
        """Read request over a kept-alive connection (saves a new secure handshake every time).
        Only used for reading data, which is always safe to retry."""
        url_path = (self._parts.path or "") + path
        for attempt in (0, 1):
            conn = getattr(self._local, "conn", None)
            reused = conn is not None
            if conn is None:
                conn = self._new_conn(timeout)
                self._local.conn = conn
            conn.timeout = timeout
            if conn.sock is not None:
                conn.sock.settimeout(timeout)
            try:
                conn.request(method, url_path, body=body, headers=headers)
                resp = conn.getresponse()
                raw = resp.read()
            except (OSError, http.client.HTTPException) as e:
                try:
                    conn.close()
                except Exception:
                    pass
                self._local.conn = None
                if reused and attempt == 0 and not isinstance(e, socket.timeout):
                    continue                      # server closed an idle connection: retry once
                self.online = False
                raise NotSent("No internet connection (%s)" % e)
            if resp.getheader("Connection", "").lower() == "close":
                conn.close()
                self._local.conn = None
            return resp.status, raw.decode("utf-8")

    # ------------------------------------------------------------ raw HTTP
    def _http(self, method, path, data=None, auth=True, timeout=None, extra_headers=None):
        url = self.base_url + (path if path.startswith("/") else "/" + path)
        body = None
        # X-Client lets the server's audit log show the change came from the desktop app
        headers = {"Accept": "application/json", "X-Client": "desktop"}
        if extra_headers:
            headers.update(extra_headers)
        if data is not None or method in ("POST", "PUT", "PATCH"):
            body = json.dumps(data if data is not None else {}).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if auth and self.token:
            headers["Authorization"] = "Bearer " + self.token
        if self._use_fast(method, path):
            status, text = self._http_fast(method, path if path.startswith("/") else "/" + path, body,
                                           headers, timeout or config.REQUEST_TIMEOUT)
            self.online = True
            if status >= 400:
                msg = self._extract_error(text) or ("HTTP %s" % status)
                if status == 401:
                    raise AuthError(msg or "Not authorized", status)
                if status == 404 and not text.strip().startswith("{"):
                    msg = "This feature is not available on the server (%s)" % path
                raise ApiError(msg, status)
            try:
                return json.loads(text or "null")
            except ValueError:
                return text
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            resp = urllib.request.urlopen(req, timeout=timeout or config.REQUEST_TIMEOUT, context=self._ssl)
            raw = resp.read().decode("utf-8") or "null"
        except urllib.error.HTTPError as e:
            self.online = True
            text = ""
            try:
                text = e.read().decode("utf-8")
            except Exception:
                pass
            msg = self._extract_error(text) or ("HTTP %s" % e.code)
            if e.code == 401:
                raise AuthError(msg or "Not authorized", e.code)
            if e.code == 404 and not text.strip().startswith("{"):
                msg = "This feature is not available on the server (%s)" % path
            raise ApiError(msg, e.code)
        except urllib.error.URLError as e:
            # failed while connecting (DNS, no network, refused, connect timeout): never arrived
            self.online = False
            raise NotSent("No internet connection (%s)" % getattr(e, "reason", e))
        except (socket.timeout, ConnectionResetError, http.client.RemoteDisconnected,
                http.client.IncompleteRead, ConnectionAbortedError) as e:
            # connection broke after the request was sent: it may have been saved
            self.online = False
            raise MaybeSent("The connection was lost while waiting for the server (%s)" % e)
        except OSError as e:
            self.online = False
            raise NotSent("No internet connection (%s)" % e)
        self.online = True
        try:
            return json.loads(raw)
        except ValueError:
            return raw

    @staticmethod
    def _extract_error(text):
        if not text:
            return ""
        try:
            d = json.loads(text)
            if isinstance(d, dict):
                return str(d.get("error") or d.get("message") or d)
            return str(d)
        except ValueError:
            if "<html" in text.lower():
                return ""
            return text[:200]

    # ------------------------------------------------------------ public call
    def call(self, method, path, data=None, auth=True, timeout=None):
        self.last_cache_time = None
        if is_read(method, path):
            key = self.store.key(method, path, data if method != "GET" else None)
            try:
                res = self._http(method, path, data, auth, timeout)
                if not path.startswith("/guest/order_item_files"):   # files are kept in the job folder instead
                    self.store.cache_put(key, res)
                return res
            except (NotSent, MaybeSent):
                cached, when = self.store.cache_get(key)
                if when is None:
                    raise ApiError("You are offline and this information has not been saved on this "
                                   "computer yet. Open it once while online.")
                self.last_cache_time = when
                return cached
        # ---- a change
        if not self.online and self.token:
            return self._queue(method, path, data)
        try:
            return self._http(method, path, data, auth, timeout)
        except NotSent:
            if not self.token:
                raise
            return self._queue(method, path, data)
        except MaybeSent as e:
            op, _, _ = self.store.queue(method, path, data, label_for(path), self.username())
            self.store.set_status(op, "check", str(e))
            raise ApiError("The internet dropped while saving. It may or may not have reached the server.\n"
                           "It is listed in Sync as 'check needed' - check the record online, then "
                           "Resend or Discard it there. It will NOT be resent automatically.")

    def _queue(self, method, path, data):
        temp = "local:" + uuid.uuid4().hex[:10] if "add_" in path or "hold" in path else None
        op, temp, dup = self.store.queue(method, path, data, label_for(path), self.username(), temp)
        if "add_customer" in path and not dup:
            self._local_customer(temp, data or {})
        return {"success": True, "queued": True, "offline": True, "offline_id": op, "id": temp,
                "message": "Saved on this computer. It will be sent to the online database "
                           "automatically when the internet is back.",
                "customer": dict(data or {}, id=temp) if "add_customer" in path else None,
                "total": (data or {}).get("total"), "amount_paid": (data or {}).get("amount_paid"),
                "balance": "%.2f" % max(_f((data or {}).get("total")) - _f((data or {}).get("amount_paid")), 0),
                "order_number": "OFFLINE-" + op[:6].upper(), "status": "Waiting to sync"}

    def _local_customer(self, temp, data):
        key = self.store.key("GET", "/guest/get_customers")
        cached, _ = self.store.cache_get(key)
        lst = cached if isinstance(cached, list) else []
        lst.append(dict(data, id=temp, customer_id="(offline)"))
        self.store.cache_put(key, lst)

    def peek(self, path):
        """The copy saved on this computer, instantly (no network). None if never loaded."""
        data, _ = self.store.cache_get(self.store.key("GET", path))
        return data

    def get_many(self, paths):
        """Load several lists at the same time. Returns {path: data or ApiError}."""
        out = {}

        def one(p):
            try:
                out[p] = self.get(p)
            except Exception as e:
                out[p] = e
        threads = [threading.Thread(target=one, args=(p,), daemon=True) for p in paths]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return out

    def get(self, path, **kw):
        return self.call("GET", path, **kw)

    def post(self, path, data=None, **kw):
        return self.call("POST", path, data if data is not None else {}, **kw)

    def put(self, path, data=None, **kw):
        return self.call("PUT", path, data if data is not None else {}, **kw)

    def delete(self, path, **kw):
        return self.call("DELETE", path, **kw)

    # ------------------------------------------------------------ sync
    def waiting(self):
        return self.store.count_waiting()

    def sync(self):
        """Send queued changes in order. Returns (sent, failed, needs_login)."""
        if not self.token or self.offline_login:
            return 0, 0, bool(self.store.count_waiting())
        if not self._sync_lock.acquire(False):
            return 0, 0, False
        sent = failed = 0
        try:
            for snap in self.store.pending():
                op = self.store.get_op(snap["op_id"])     # fresh copy: ids may have been remapped
                if not op or op["status"] != "pending":
                    continue
                body = json.loads(op["body"]) if op["body"] else None
                self.store.set_status(op["op_id"], "sending")
                try:
                    when = op["created"] if "created" in op.keys() else None
                    res = self._http(op["method"], op["path"], body, extra_headers={
                        "X-Queued-At": datetime.datetime.fromtimestamp(when).strftime("%Y-%m-%d %H:%M:%S")}
                        if when else None)
                except AuthError:
                    self.store.set_status(op["op_id"], "pending")
                    return sent, failed, True
                except NotSent:
                    self.store.set_status(op["op_id"], "pending")
                    break                      # still offline - keep order, try later
                except MaybeSent as e:
                    self.store.set_status(op["op_id"], "check", str(e))
                    break
                except ApiError as e:
                    self.store.set_status(op["op_id"], "failed", str(e))
                    failed += 1
                    continue
                if isinstance(res, dict) and res.get("success") is False:
                    self.store.set_status(op["op_id"], "failed", str(res.get("error") or res.get("message")))
                    failed += 1
                    continue
                if op["temp_id"]:
                    real = None
                    if isinstance(res, dict):
                        real = res.get("id") or (res.get("customer") or {}).get("id")
                    if real:
                        self.store.map_id(op["temp_id"], real)
                self.store.remove(op["op_id"])
                sent += 1
        finally:
            self._sync_lock.release()
        return sent, failed, False

    def resend(self, op_id):
        self.store.set_status(op_id, "pending")

    def discard(self, op_id):
        self.store.remove(op_id)

    # ------------------------------------------------------------ auth
    def health(self):
        try:
            self._http("GET", "/api/health", auth=False, timeout=15)
            return True
        except ApiError:
            return False

    def username(self):
        return (self.user or {}).get("username") or ""

    def login(self, username, password):
        try:
            res = self._http("POST", "/user/get_signin_client",
                             {"username": username, "password": password}, auth=False)
        except (NotSent, MaybeSent):
            saved = self.store.check_login(username, password)
            if not saved and self.store.has_login(username):
                raise AuthError("Wrong username or password")
            if not saved:
                raise AuthError("No internet. Offline sign-in only works for users who have signed "
                                "in online on this computer before.")
            self.token, self.user = saved
            self.offline_login = True
            self._pw_offline = password     # kept in memory only, to sign in online later
            return self.user
        except AuthError:
            raise AuthError("Wrong username or password")
        except ApiError as e:
            if e.status in (500, 400):
                raise AuthError("Wrong username or password")
            raise
        if not isinstance(res, dict) or not res.get("id_token"):
            raise AuthError("Login failed")
        self.token = res["id_token"]
        self.offline_login = False
        self.refresh_user()
        self.store.save_login(username, password, self.token, self.user)
        self._pw_offline = None
        return self.user

    def relogin_online(self):
        """After an offline sign-in, get a real token once the internet is back."""
        pw = getattr(self, "_pw_offline", None)
        if not pw or not self.user:
            return False
        try:
            self.login(self.user.get("username"), pw)
            return not self.offline_login
        except ApiError:
            return False

    def impersonate(self, user_id):
        """Admins only: a sign-in token for another user (the server checks and records it).
        Needs the internet; never queued."""
        res = self._http("POST", "/user/impersonate/%s" % user_id, {})
        if not isinstance(res, dict) or not res.get("id_token"):
            raise ApiError((res or {}).get("error") if isinstance(res, dict) else "Could not log in as this user")
        return res

    def refresh_user(self):
        info = self.get("/user/get_info")
        self.user = info[0] if isinstance(info, list) and info else (self.user or {})
        return self.user

    def logout(self):
        try:
            if self.token and self.online and not self.offline_login:
                self._http("PUT", "/user/update_logout", {}, timeout=15)
        except Exception:
            pass
        self.token = None
        self.user = None
        self.offline_login = False

    def prefetch(self):
        """Save the main lists on this computer so selling works offline."""
        for p in ("/guest/get_item_list", "/guest/get_category_list", "/guest/get_customers",
                  "/guest/get_current_session", "/guest/held_orders", "/guest/get_department_list",
                  "/guest/get_store_list", "/guest/get_unit_list", "/guest/get_family_list"):
            try:
                self.get(p)
            except ApiError:
                pass

    def roles(self):
        r = (self.user or {}).get("roles") or ""
        return [x.strip().lower() for x in r.split(",") if x.strip()]

    def has_role(self, *names):
        mine = self.roles()
        return any(n in mine for n in names)

    def is_admin(self):
        return self.has_role(*config.ADMIN_ROLES)

    def full_name(self):
        u = self.user or {}
        n = ("%s %s" % (u.get("firstname") or "", u.get("lastname") or "")).strip()
        return n or u.get("username") or ""

    # ------------------------------------------------------------ POS helpers
    def items(self):
        return rows(self.get("/guest/get_item_list"))

    def categories(self):
        return rows(self.get("/guest/get_category_list"))

    def customers(self):
        return rows(self.get("/guest/get_customers"))

    def hold_and_pay(self, payload):
        return self.post("/guest/hold_and_pay", payload)

    def held_orders(self):
        return rows(self.get("/guest/held_orders"))

    def load_held_order(self, hold_id):
        return self.get("/guest/load_held_order/%s" % hold_id)

    def merge_orders(self, ids):
        return self.post("/guest/merge_orders", {"order_ids": ids})

    def current_session(self):
        return rows(self.get("/guest/get_current_session"))

    def open_session(self):
        return self.post("/guest/add_session", {})

    def close_session(self, sid):
        return self.put("/guest/close_session", {"id": sid})

    def add_customer(self, firstname, lastname, phone, email, dob=""):
        return self.post("/guest/add_customer", {
            "firstname": firstname, "lastname": lastname,
            "phone": phone, "email": email, "dob": dob})


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0
