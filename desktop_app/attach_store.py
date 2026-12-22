"""
Keeps every order's files on this computer, so the printing staff can open them
straight away (also offline):

    Documents\\AssempaFie Jobs\\<order number> - <customer>\\<item> - <file name>

Files of INCOMING jobs are written in a background thread whenever the queues load. A file that is
already there (same size) is not written again, an order already saved is not queued again, and
files bigger than config.AUTO_SAVE_MAX_BYTES are left to download when opened. The worker pauses
between files: unpacking a big file holds Python up, and the window must keep responding.
"""
import base64
import os
import queue
import re
import sys
import threading
import time

import config

_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_jobs = queue.Queue()
_worker = None
_lock = threading.Lock()
_listeners = []          # called (on the worker thread) after each order is saved
_api = None              # set by the job screens: used to fetch files the light lists leave out
_fetched = {}            # (order id, item key, item name) -> that item's files (with data)
_saved = set()           # order signatures already saved (not queued again)
_queued = set()          # order signatures waiting in the queue


def set_api(api):
    global _api
    _api = api


def _fetch(f):
    """The job lists only carry file names (fast). Get this file's contents from the server."""
    if _api is None or not f.get("order_id"):
        return None
    k = (f.get("order_id"), f.get("item_key") or "", f.get("item_name") or "")
    files = _fetched.get(k)
    if files is None:
        from urllib.parse import urlencode
        q = {"key": k[1]} if k[1] else {"name": k[2]}
        res = _api.get("/guest/order_item_files/%s?%s" % (k[0], urlencode(q)))
        files = (res or {}).get("attachments") if isinstance(res, dict) else None
        if not isinstance(files, list):
            return None
        if len(_fetched) > 3:            # these hold whole files: keep only the latest few
            _fetched.clear()
        _fetched[k] = files
    try:
        full = files[int(f.get("index") or 0)]
    except (IndexError, ValueError, TypeError):
        return None
    return full if isinstance(full, dict) else None


def base_folder():
    home = os.path.expanduser("~")
    docs = os.path.join(home, "Documents")
    root = os.path.join(docs if os.path.isdir(docs) else home, config.JOB_FILES_FOLDER)
    try:
        os.makedirs(root, exist_ok=True)
    except OSError:
        from local_store import data_dir
        root = os.path.join(data_dir(), "job_files")
        os.makedirs(root, exist_ok=True)
    return root


def _clean(text, limit=60):
    text = _BAD.sub("_", str(text or "")).strip(" .")
    return (text[:limit].rstrip(" .")) or "file"


def order_folder(order):
    ref = order.get("order_number") or order.get("id") or "order"
    cust = order.get("customer_name") or order.get("customer") or ""
    name = _clean(ref) + ((" - " + _clean(cust, 40)) if cust and str(cust) != str(ref) else "")
    return os.path.join(base_folder(), name)


def _files_of(item):
    from ui import item_files
    return item_files(item)


def file_path(order, item, index, f):
    """Where a file of an item is kept. Same order/item/file always gives the same path."""
    item_name = _clean(item.get("name") or item.get("item_name") or "item", 40)
    fname = _clean(f.get("name") or "attachment-%d" % (index + 1), 80)
    stem, ext = os.path.splitext(fname)
    tag = str(item.get("cart_item_id") or "")[-4:]
    label = "%s%s - %s" % (item_name, (" " + tag) if tag else "", stem)
    return os.path.join(order_folder(order), label[:120] + ext)


def _decode(f):
    src = f.get("base64") or f.get("data") or ""
    if not src and f.get("has_data"):
        full = _fetch(f)
        src = (full or {}).get("base64") or (full or {}).get("data") or ""
    if not src or src.startswith("http"):
        return None
    raw = src.split(",", 1)[1] if src.startswith("data:") else src
    try:
        return base64.b64decode(raw)
    except (ValueError, TypeError):
        return None


def _size_of(f):
    try:
        return int(f.get("size") or 0)
    except (ValueError, TypeError):
        return 0


def save_file(order, item, index, f, background=False):
    """Write one file (if it is not there yet). Returns its path, or None for web links.
    In the background, files bigger than AUTO_SAVE_MAX_BYTES are skipped (None)."""
    path = file_path(order, item, index, f)
    want = _size_of(f)
    if os.path.exists(path) and (not want or os.path.getsize(path) == want):
        return path
    if background and want > getattr(config, "AUTO_SAVE_MAX_BYTES", 30 * 1024 * 1024):
        return None
    data = _decode(f)
    if data is None:
        return None
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)
    return path


def save_order(order, background=False):
    """Write every file of one order. Returns the number of files written or already there."""
    from screens_sales import parse_items
    n = 0
    for it in parse_items(order.get("items")):
        for i, f in enumerate(_files_of(it)):
            try:
                had = os.path.exists(file_path(order, it, i, f))
                if save_file(order, it, i, f, background):
                    n += 1
                if background and not had:
                    time.sleep(0.25)        # let the window catch up after unpacking a file
            except (IOError, OSError) as e:
                _log("could not save %s: %s" % (f.get("name"), e))
    return n


def _signature(order):
    """Same order with the same files = same signature (a new file makes a new one)."""
    from screens_sales import parse_items
    names = []
    for it in parse_items(order.get("items")):
        for f in _files_of(it):
            names.append("%s:%s" % (f.get("name"), f.get("size")))
    return "%s|%s" % (order.get("id"), ";".join(names))


def _log(msg):
    try:
        with open(os.path.join(base_folder(), "_download_log.txt"), "a", encoding="utf-8") as fh:
            fh.write(msg + "\n")
    except (IOError, OSError):
        pass


def _run():
    while True:
        orders = _jobs.get()
        for o in orders:
            sig = o.pop("_afg_sig", None)
            try:
                if save_order(o, background=True):
                    for cb in list(_listeners):
                        try:
                            cb(o)
                        except Exception:
                            pass
                with _lock:
                    _saved.add(sig)
            except Exception as e:          # never stop the worker
                _log("order %s: %s" % (o.get("order_number") or o.get("id"), e))
            finally:
                with _lock:
                    _queued.discard(sig)


def save_orders_in_background(orders):
    """Queue orders whose files should be on this computer (non-blocking)."""
    global _worker
    from screens_sales import parse_items
    have = []
    with _lock:
        for o in orders or []:
            if not any(_files_of(it) for it in parse_items(o.get("items"))):
                continue
            sig = _signature(o)
            if sig in _saved or sig in _queued:          # already saved, or waiting: skip
                continue
            _queued.add(sig)
            have.append(dict(o, _afg_sig=sig))
        if not have:
            return 0
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_run, daemon=True, name="job-files")
            _worker.start()
    _jobs.put(have)
    return len(have)


def open_path(path):
    if sys.platform.startswith("win"):
        os.startfile(path)
    elif sys.platform == "darwin":
        os.system('open "%s"' % path)
    else:
        os.system('xdg-open "%s"' % path)


def open_file(order, item, index, f):
    """Open a file from this computer (saving it first if it is not there yet)."""
    src = f.get("url") or f.get("base64") or f.get("data") or ""
    if src.startswith("http"):
        import webbrowser
        webbrowser.open(src)
        return None
    path = save_file(order, item, index, f)
    if path:
        open_path(path)
    return path


def open_order_folder(order):
    folder = order_folder(order) if order else base_folder()
    os.makedirs(folder, exist_ok=True)
    open_path(folder)
    return folder
