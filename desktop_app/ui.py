"""
Reusable Tkinter building blocks for Asempa Desktop:
tables, forms, CRUD screens, report screens and multi-part reports.
"""
import os
import sys
import csv
import json
import base64
import tempfile
import datetime
import urllib.parse
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import tkinter.font as tkfont
import calendar
import email.utils

import config
from api_client import rows, ApiError

MONEY_KEYS = ("amount", "total", "balance", "collected", "net_salary", "gross_salary",
              "total_cost", "refund_amount", "total_deductions", "price", "total_sales",
              "total_balance", "total_collected", "amount_paid", "sales")
SUM_KEYS = ("amount", "total", "balance", "collected", "net_salary", "gross_salary",
            "total_cost", "refund_amount", "total_deductions", "quantity", "qty", "amount_paid")


# ======================================================================
# small helpers
# ======================================================================
def today():
    return datetime.date.today().isoformat()


def month_start():
    return datetime.date.today().replace(day=1).isoformat()


def to_float(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def money(v):
    return "%s %s" % (config.CURRENCY, "{:,.2f}".format(to_float(v)))


def nice(key):
    return str(key).replace("_", " ").strip().title()


def cell(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, list):
        if v and all(not isinstance(x, (dict, list)) for x in v):
            return ", ".join(str(x) for x in v)
        return "[%d]" % len(v)
    if isinstance(v, dict):
        return "{...}"
    return str(v)


def pick_file(parent=None, images_only=False):
    """Choose a file and return it the way the website stores attachments:
    {"base64": "data:<type>;base64,...", "name", "type", "size"} - or None."""
    types = config.ATTACH_TYPES
    if images_only:
        types = dict((k, v) for k, v in types.items() if v.startswith("image/"))
    path = filedialog.askopenfilename(parent=parent, filetypes=[
        ("Allowed files", " ".join("*" + e for e in types)), ("All files", "*.*")])
    if not path:
        return None
    ext = os.path.splitext(path)[1].lower()
    if ext not in types:
        messagebox.showerror("File", "Please choose a %s file." % ", ".join(e[1:].upper() for e in types))
        return None
    size = os.path.getsize(path)
    if size > config.ATTACH_MAX_BYTES:
        messagebox.showerror("File", "File size must be less than %d MB" % (config.ATTACH_MAX_BYTES // 1048576))
        return None
    return _file_to_attachment(path, types[ext])


def _file_to_attachment(path, mime):
    with open(path, "rb") as fh:
        data = base64.b64encode(fh.read()).decode("ascii")
    return {"base64": "data:%s;base64,%s" % (mime, data), "name": os.path.basename(path),
            "type": mime, "size": os.path.getsize(path)}


def pick_files(parent=None, room=None, max_bytes=None):
    """Choose one or more files (PDF, images, ZIP, Word, Excel, design files...).
    Returns a list of {"base64", "name", "type", "size"}; files that break the rules are skipped.
    max_bytes: biggest file allowed (default: the POS limit, config.ATTACH_MAX_BYTES)."""
    types = config.ATTACH_TYPES
    max_bytes = max_bytes or config.ATTACH_MAX_BYTES
    paths = filedialog.askopenfilenames(parent=parent, title="Attach files", filetypes=[
        ("Allowed files", " ".join("*" + e for e in types)), ("All files", "*.*")])
    if not paths:
        return []
    room = config.ATTACH_MAX_FILES if room is None else room
    out, skipped = [], []
    for path in paths:
        ext = os.path.splitext(path)[1].lower()
        name = os.path.basename(path)
        if ext not in types:
            skipped.append("%s - this file type is not allowed" % name)
        elif os.path.getsize(path) > max_bytes:
            skipped.append("%s - larger than %d MB" % (name, max_bytes // 1048576))
        elif len(out) >= room:
            skipped.append("%s - only %d files per item" % (name, config.ATTACH_MAX_FILES))
        else:
            try:
                out.append(_file_to_attachment(path, types[ext]))
            except (IOError, OSError) as e:
                skipped.append("%s - could not read it (%s)" % (name, e))
    if skipped:
        messagebox.showwarning("Some files were skipped", "\n".join(skipped), parent=parent)
    return out


def item_files(item):
    """Every file of an order item: the "attachments" list, or the older single "attachment"."""
    if not isinstance(item, dict):
        return []
    out = []
    lst = item.get("attachments")
    if isinstance(lst, list):
        out = [a for a in lst if isinstance(a, dict) and (a.get("base64") or a.get("data") or a.get("url")
                                                         or a.get("has_data"))]
    if not out:
        a = item.get("attachment")
        if isinstance(a, dict) and (a.get("base64") or a.get("data") or a.get("url") or a.get("has_data")):
            out = [a]
    return out


def set_item_files(item, files):
    """Store files on an item the way the website does (all files + the first one for older pages)."""
    files = list(files or [])
    item["attachments"] = files
    item["attachment"] = files[0] if files else None
    return item


def files_text(item):
    """Short text for tables: the file name, or "3 files"."""
    fs = item_files(item)
    if not fs:
        return ""
    if len(fs) == 1:
        return fs[0].get("name") or "1 file"
    return "%d files" % len(fs)


def size_label(n):
    n = to_float(n, 0)
    if not n:
        return ""
    if n < 1024:
        return "%d B" % n
    if n < 1048576:
        return "%.0f KB" % (n / 1024.0)
    return "%.1f MB" % (n / 1048576.0)


class FilesDialog(tk.Toplevel):
    """Add / remove / open the files of one cart item. result = the new list (None = cancelled)."""

    def __init__(self, parent, title, files, editable=True, opener=None):
        tk.Toplevel.__init__(self, parent)
        self.title(title)
        self.transient(parent.winfo_toplevel())
        self.files = list(files or [])
        self.result = None
        self.opener = opener
        b = ttk.Frame(self, padding=12)
        b.pack(fill="both", expand=True)
        if editable:
            ttk.Label(b, text="PDF, images, ZIP, Word, Excel or design files - up to %d files, %d MB each"
                      % (config.ATTACH_MAX_FILES, config.ATTACH_MAX_BYTES // 1048576),
                      foreground="#64748b").pack(anchor="w", pady=(0, 6))
        self.lb = tk.Listbox(b, height=8, width=60, activestyle="none", font=("Segoe UI", 10))
        self.lb.pack(fill="both", expand=True)
        self.lb.bind("<Double-1>", lambda e: self._open())
        bb = ttk.Frame(b)
        bb.pack(fill="x", pady=(8, 0))
        if editable:
            ttk.Button(bb, text="Add files...", style="Accent.TButton", command=self._add).pack(side="left")
            ttk.Button(bb, text="Remove", command=self._remove).pack(side="left", padx=4)
        ttk.Button(bb, text="Open", command=self._open).pack(side="left", padx=(0 if editable else 0, 4))
        if editable:
            ttk.Button(bb, text="Done", style="Green.TButton", command=self._ok).pack(side="right")
            ttk.Button(bb, text="Cancel", command=self.destroy).pack(side="right", padx=6)
        else:
            ttk.Button(bb, text="Close", command=self.destroy).pack(side="right")
        self._show()
        self.grab_set()
        self.wait_window(self)

    def _show(self):
        self.lb.delete(0, "end")
        for f in self.files:
            self.lb.insert("end", "  %s   (%s)" % (f.get("name") or "file", size_label(f.get("size"))))
        if not self.files:
            self.lb.insert("end", "  No files yet")

    def _add(self):
        room = config.ATTACH_MAX_FILES - len(self.files)
        if room <= 0:
            messagebox.showinfo("Files", "An item can have at most %d files." % config.ATTACH_MAX_FILES, parent=self)
            return
        for f in pick_files(self, room):
            if not any(x.get("name") == f["name"] and x.get("size") == f["size"] for x in self.files):
                self.files.append(f)
        self._show()

    def _sel(self):
        s = self.lb.curselection()
        return s[0] if s and self.files and s[0] < len(self.files) else None

    def _remove(self):
        i = self._sel()
        if i is not None:
            del self.files[i]
            self._show()

    def _open(self):
        i = self._sel()
        if i is None:
            if not self.files:
                return
            i = 0
        (self.opener or open_attachment)(self.files[i], self)

    def _ok(self):
        self.result = self.files
        self.destroy()


def open_attachment(att, parent=None):
    """Open an attachment stored in an order (base64 / data / url) with the PC's default program."""
    if not isinstance(att, dict):
        messagebox.showinfo("Attachment", "No attachment available for this item", parent=parent)
        return
    src = att.get("base64") or att.get("data") or att.get("url") or ""
    if not src:
        messagebox.showinfo("Attachment", "Attachment data not available", parent=parent)
        return
    if src.startswith("http"):
        import webbrowser
        webbrowser.open(src)
        return
    raw = src.split(",", 1)[1] if src.startswith("data:") else src
    name = os.path.basename(att.get("name") or "attachment")
    path = os.path.join(tempfile.gettempdir(), "assempafie_" + name)
    with open(path, "wb") as fh:
        fh.write(base64.b64decode(raw))
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)
        elif sys.platform == "darwin":
            os.system('open "%s"' % path)
        else:
            os.system('xdg-open "%s"' % path)
    except Exception as e:
        messagebox.showerror("Attachment", "Saved to %s but could not open it: %s" % (path, e), parent=parent)


class F(object):
    """Form field definition."""

    def __init__(self, key, label=None, kind="entry", options=None, default="",
                 required=False, width=30):
        self.key = key
        self.label = label or nice(key)
        self.kind = kind            # entry|number|date|password|combo|readonly|text|check|file|image
        self.options = options      # list, or (path, field) for live options
        self.default = default
        self.required = required
        self.width = width

    def initial(self):
        d = self.default
        if d == "today":
            return today()
        if d == "month_start":
            return month_start()
        if d == "year":
            return str(datetime.date.today().year)
        if d == "month":
            return datetime.date.today().strftime("%Y-%m")
        return d


# ======================================================================
# scrollable frame
# ======================================================================
class ScrollFrame(ttk.Frame):
    def __init__(self, parent, **kw):
        ttk.Frame.__init__(self, parent, **kw)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        vs = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(
            scrollregion=self.canvas.bbox("all")))
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.canvas.configure(yscrollcommand=vs.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        ScrollFrame._install_wheel(self)

    # The mouse wheel scrolls the ScrollFrame that is under the pointer at that moment.
    # (It used to be switched on when the pointer entered a frame and off when it left; a screen
    # closed with the pointer still on it never "left", so every wheel turn afterwards tried to
    # scroll a frame that no longer existed and showed an error box.)
    _wheel_installed = False

    @classmethod
    def _install_wheel(cls, widget):
        if not cls._wheel_installed:
            widget.bind_all("<MouseWheel>", cls._on_wheel, add="+")
            cls._wheel_installed = True

    @staticmethod
    def _on_wheel(e):
        try:
            w = e.widget.winfo_containing(e.x_root, e.y_root)
        except (tk.TclError, KeyError, AttributeError):
            return
        while w is not None and not isinstance(w, ScrollFrame):
            w = getattr(w, "master", None)
        if w is None:
            return
        try:
            if w.canvas.winfo_exists():
                step = int(-1 * (e.delta / 120)) or (-1 if e.delta > 0 else 1)
                w.canvas.yview_scroll(step, "units")
        except tk.TclError:
            pass                    # the frame is closing


# ======================================================================
# form widget
# ======================================================================
class Form(ttk.Frame):
    """A vertical list of labelled inputs built from F() definitions."""

    def __init__(self, parent, app, fields, columns=1):
        ttk.Frame.__init__(self, parent)
        self.app = app
        self.fields = fields
        self.vars = {}
        self.widgets = {}
        for i, f in enumerate(fields):
            r, c = divmod(i, columns)
            box = ttk.Frame(self)
            box.grid(row=r, column=c, sticky="ew", padx=4, pady=2)
            self.columnconfigure(c, weight=1)
            ttk.Label(box, text=f.label + (" *" if f.required else "")).pack(anchor="w")
            if f.kind == "text":
                w = tk.Text(box, height=4, width=f.width, wrap="word", font=("Segoe UI", 10))
                w.pack(fill="x")
                self.widgets[f.key] = w
                continue
            if f.kind in ("file", "image"):
                v = tk.StringVar(value="")
                row = ttk.Frame(box)
                lbl = ttk.Label(row, text="No file chosen", foreground="#64748b")
                lbl.pack(side="left", fill="x", expand=True)
                ttk.Button(row, text="Choose...", command=lambda f=f, v=v, l=lbl: self._choose(f, v, l)).pack(side="right")
                row.pack(fill="x")
                self.vars[f.key] = v
                self.widgets[f.key] = lbl
                continue
            if f.kind == "check":
                v = tk.BooleanVar(value=bool(f.default))
                w = ttk.Checkbutton(box, variable=v)
            else:
                v = tk.StringVar(value=f.initial())
                if f.kind == "combo":
                    opts = f.options if isinstance(f.options, list) else []
                    w = ttk.Combobox(box, textvariable=v, values=opts, width=f.width - 3)
                    if isinstance(f.options, tuple):
                        self._load_options(f, w)
                elif f.kind == "readonly":
                    w = ttk.Entry(box, textvariable=v, width=f.width, state="readonly")
                elif f.kind == "date":
                    w = DateEntry(box, textvariable=v, width=max(f.width - 4, 10))
                else:
                    w = ttk.Entry(box, textvariable=v, width=f.width,
                                  show="•" if f.kind == "password" else "")
            w.pack(fill="x")
            self.vars[f.key] = v
            self.widgets[f.key] = w

    def _choose(self, f, var, label):
        att = pick_file(self, images_only=(f.kind == "image"))
        if att:
            var.set(att["base64"])
            label.config(text=att["name"], foreground="#16a34a")

    def _load_options(self, f, widget):
        path, key = f.options[0], f.options[1]

        def fetch():
            return rows(self.app.api.get(path))

        def ok(data):
            vals = []
            for r in data:
                if callable(key):
                    s = key(r)
                else:
                    s = r.get(key)
                if s not in (None, "") and s not in vals:
                    vals.append(str(s))
            widget["values"] = vals
        self.app.run_bg(fetch, ok, lambda e: None, msg="")

    def get(self):
        out = {}
        for f in self.fields:
            w = self.widgets[f.key]
            if f.kind == "text":
                out[f.key] = w.get("1.0", "end").strip()
            elif f.kind == "check":
                out[f.key] = bool(self.vars[f.key].get())
            else:
                out[f.key] = self.vars[f.key].get().strip()
        return out

    def set(self, data):
        for f in self.fields:
            v = data.get(f.key)
            if f.kind == "text":
                w = self.widgets[f.key]
                w.delete("1.0", "end")
                w.insert("1.0", "" if v is None else cell(v))
            elif f.kind == "check":
                self.vars[f.key].set(bool(v) and str(v).lower() not in ("no", "false", "0"))
            elif f.kind in ("file", "image"):
                self.vars[f.key].set(v or "")
                self.widgets[f.key].config(text="(file on record)" if v else "No file chosen")
            else:
                self.vars[f.key].set("" if v is None else cell(v))

    def clear(self):
        for f in self.fields:
            if f.kind == "text":
                self.widgets[f.key].delete("1.0", "end")
            elif f.kind == "check":
                self.vars[f.key].set(bool(f.default))
            elif f.kind in ("file", "image"):
                self.vars[f.key].set("")
                self.widgets[f.key].config(text="No file chosen")
            else:
                self.vars[f.key].set(f.initial())

    def validate(self):
        d = self.get()
        for f in self.fields:
            val = d.get(f.key)
            if f.required and (val is None or val == ""):
                return "%s is required" % f.label
            if f.kind == "number" and val not in ("", None) and to_float(val, None) is None:
                return "%s must be a number" % f.label
            if f.kind == "date" and val:
                try:
                    datetime.datetime.strptime(val, "%Y-%m-%d")
                except ValueError:
                    return "%s must be a date like 2026-12-31" % f.label
        return None


class FormDialog(tk.Toplevel):
    """Modal dialog with a Form. .result is a dict or None."""

    def __init__(self, parent, app, title, fields, data=None, ok_text="Save", columns=1):
        tk.Toplevel.__init__(self, parent)
        self.title(title)
        self.transient(parent.winfo_toplevel())
        self.resizable(True, False)
        self.result = None
        body = ttk.Frame(self, padding=12)
        body.pack(fill="both", expand=True)
        self.form = Form(body, app, fields, columns=columns)
        self.form.pack(fill="both", expand=True)
        if data:
            self.form.set(data)
        b = ttk.Frame(body)
        b.pack(fill="x", pady=(10, 0))
        ttk.Button(b, text=ok_text, style="Accent.TButton", command=self._ok).pack(side="right")
        ttk.Button(b, text="Cancel", command=self.destroy).pack(side="right", padx=6)
        self.bind("<Escape>", lambda e: self.destroy())
        self.grab_set()
        self.wait_window(self)

    def _ok(self):
        err = self.form.validate()
        if err:
            messagebox.showwarning("Check", err, parent=self)
            return
        self.result = self.form.get()
        self.destroy()


# ======================================================================
# table view
# ======================================================================
# ======================================================================
# Dates from the server come in several shapes:
#   "2026-12-09 10:00:00" (reports), "2026-12-09T10:00:00.123+00:00" (ISO) and
#   "Wed, 09 Dec 2026 10:00:00 GMT" (Flask's default for raw date-times, e.g. the job queues)
# ======================================================================
def parse_when(v):
    """Any server date -> datetime (local time, no timezone), or None."""
    if v is None or v == "":
        return None
    if isinstance(v, datetime.datetime):
        d = v
    elif isinstance(v, datetime.date):
        return datetime.datetime(v.year, v.month, v.day)
    else:
        s = str(v).strip()
        d = None
        if s[:1].isalpha():                                   # "Wed, 09 Dec 2026 10:00:00 GMT"
            try:
                d = email.utils.parsedate_to_datetime(s)
            except (TypeError, ValueError, IndexError):
                d = None
        if d is None:
            t = s.replace("T", " ").replace("Z", "+00:00")
            main, tz = t[:19], t[19:]
            for fmt, n in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
                try:
                    d = datetime.datetime.strptime(main[:n], fmt)
                    break
                except ValueError:
                    continue
            if d is None:
                return None
            tz = tz.split("+")[-1] if "+" in tz else (tz.rsplit("-", 1)[-1] if "-" in tz else "")
            sign = -1 if "-" in t[19:] and "+" not in t[19:] else 1
            if tz and ":" in tz:
                try:
                    hh, mm = tz.split(":")[:2]
                    off = datetime.timedelta(hours=int(hh), minutes=int(mm[:2])) * sign
                    d = d.replace(tzinfo=datetime.timezone(off))
                except ValueError:
                    pass
    if d.tzinfo is not None:
        try:
            d = d.astimezone().replace(tzinfo=None)               # show in this computer's time
        except (ValueError, OSError, OverflowError):
            d = d.replace(tzinfo=None)
    return d


def iso_date(v):
    """Any server date -> "YYYY-MM-DD" ("" if unknown)."""
    d = parse_when(v)
    return d.strftime("%Y-%m-%d") if d else ""


def show_when(v, fmt="%d %b %Y %H:%M"):
    d = parse_when(v)
    return d.strftime(fmt) if d else cell(v)


# ======================================================================
# Toast: a small notice that closes by itself (or with OK)
# ======================================================================
def toast(parent, title, text, kind="success", ms=5000):
    colors = {"success": ("#16a34a", "\u2714"), "info": ("#2563eb", "\u2139"), "warning": ("#d97706", "\u26a0")}
    color, icon = colors.get(kind, colors["info"])
    try:
        top = parent.winfo_toplevel()
        w = tk.Toplevel(top)
    except tk.TclError:
        return None
    w.withdraw()
    w.overrideredirect(True)
    w.configure(bg=color)
    body = tk.Frame(w, bg="white", padx=14, pady=10)
    body.pack(padx=(5, 1), pady=1, fill="both")
    head = tk.Frame(body, bg="white")
    head.pack(fill="x")
    tk.Label(head, text="%s  %s" % (icon, title), bg="white", fg=color,
             font=("Segoe UI", 11, "bold")).pack(side="left")
    tk.Label(body, text=text, bg="white", fg="#1e293b", font=("Segoe UI", 10), justify="left",
             wraplength=340).pack(anchor="w", pady=(4, 8))
    closed = []

    def close():
        if not closed:
            closed.append(1)
            try:
                w.destroy()
            except tk.TclError:
                pass
    tk.Button(body, text="OK", width=8, relief="flat", bg=color, fg="white", cursor="hand2",
              activebackground=color, command=close).pack(anchor="e")
    try:
        w.update_idletasks()
        x = int(top.winfo_rootx()) + int(top.winfo_width()) - int(w.winfo_reqwidth()) - 24
        y = int(top.winfo_rooty()) + int(top.winfo_height()) - int(w.winfo_reqheight()) - 48
        w.geometry("+%d+%d" % (max(x, 0), max(y, 0)))
    except (TypeError, ValueError, tk.TclError):
        pass
    w.deiconify()
    w.lift()
    try:
        w.attributes("-topmost", True)
    except tk.TclError:
        pass
    w.bind("<Escape>", lambda e: close())
    w.after(ms, close)
    return w


# ======================================================================
# Date picker: a date box with a pop-up month calendar (no extra packages)
# ======================================================================
class CalendarPopup(tk.Toplevel):
    def __init__(self, anchor, var, on_pick=None):
        tk.Toplevel.__init__(self, anchor)
        self.var, self.on_pick = var, on_pick
        self.withdraw()
        self.overrideredirect(True)
        self.configure(bg="#cbd5e1")
        try:
            d = datetime.datetime.strptime(var.get().strip()[:10], "%Y-%m-%d").date()
        except ValueError:
            d = None
        self.chosen = d
        base = d or datetime.date.today()
        self.year, self.month = base.year, base.month
        self.body = tk.Frame(self, bg="white", padx=6, pady=6)
        self.body.pack(padx=1, pady=1)
        self._draw()
        self.update_idletasks()
        try:     # open just under the date box, kept on screen
            x, y = int(anchor.winfo_rootx()), int(anchor.winfo_rooty()) + int(anchor.winfo_height())
            sw, sh = int(self.winfo_screenwidth()), int(self.winfo_screenheight())
            w, h = int(self.winfo_reqwidth()), int(self.winfo_reqheight())
            x = min(x, sw - w - 4)
            if y + h > sh - 40:
                y = int(anchor.winfo_rooty()) - h
            self.geometry("+%d+%d" % (max(x, 0), max(y, 0)))
        except (TypeError, ValueError, tk.TclError):
            pass
        self.deiconify()
        self.lift()
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<FocusOut>", self._focus_out)
        self.focus_force()
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.bind("<Button-1>", self._click_outside)

    def _click_outside(self, e):
        x, y = self.winfo_pointerxy()
        wx, wy = self.winfo_rootx(), self.winfo_rooty()
        if not (wx <= x <= wx + self.winfo_width() and wy <= y <= wy + self.winfo_height()):
            self.destroy()

    def _focus_out(self, e):
        try:
            if self.focus_get() is None:
                self.destroy()
        except (KeyError, tk.TclError):
            pass

    def _move(self, step):
        m = self.month + step
        self.year += (m - 1) // 12
        self.month = (m - 1) % 12 + 1
        self._draw()

    def _draw(self):
        for w in self.body.winfo_children():
            w.destroy()
        head = tk.Frame(self.body, bg="white")
        head.grid(row=0, column=0, columnspan=7, sticky="ew", pady=(0, 4))
        tk.Button(head, text="\u25c0", relief="flat", bg="white", cursor="hand2", command=lambda: self._move(-1),
                  width=3).pack(side="left")
        tk.Button(head, text="\u25b6", relief="flat", bg="white", cursor="hand2", command=lambda: self._move(1),
                  width=3).pack(side="right")
        tk.Label(head, text="%s %d" % (calendar.month_name[self.month], self.year), bg="white",
                 font=("Segoe UI", 10, "bold")).pack(side="left", expand=True)
        for i, dn in enumerate(["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]):
            tk.Label(self.body, text=dn, bg="white", fg="#dc2626" if i >= 5 else "#64748b",
                     font=("Segoe UI", 8, "bold"), width=3).grid(row=1, column=i)
        today = datetime.date.today()
        for r, week in enumerate(calendar.Calendar(0).monthdatescalendar(self.year, self.month)):
            for c, day in enumerate(week):
                other = day.month != self.month
                bg, fg = "white", ("#cbd5e1" if other else ("#dc2626" if c >= 5 else "#1e293b"))
                if day == today:
                    bg = "#dbeafe"
                if day == self.chosen:
                    bg, fg = "#2563eb", "white"
                tk.Button(self.body, text=str(day.day), width=3, relief="flat", bg=bg, fg=fg,
                          activebackground="#93c5fd", cursor="hand2", font=("Segoe UI", 9),
                          command=lambda d=day: self._pick(d)).grid(row=r + 2, column=c, padx=1, pady=1)
        foot = tk.Frame(self.body, bg="white")
        foot.grid(row=9, column=0, columnspan=7, sticky="ew", pady=(4, 0))
        tk.Button(foot, text="Today", relief="flat", bg="#f1f5f9", cursor="hand2",
                  command=lambda: self._pick(datetime.date.today())).pack(side="left")
        tk.Button(foot, text="Clear", relief="flat", bg="#f1f5f9", cursor="hand2",
                  command=lambda: self._pick(None)).pack(side="right")

    def _pick(self, d):
        self.var.set(d.isoformat() if d else "")
        cb = self.on_pick
        self.destroy()
        if cb:
            cb()


class DateEntry(ttk.Frame):
    """A date box (YYYY-MM-DD) with a calendar button. Click the box or the button to pick a date."""

    def __init__(self, parent, textvariable=None, width=12, on_change=None, **kw):
        ttk.Frame.__init__(self, parent)
        self.var = textvariable if textvariable is not None else tk.StringVar()
        self.on_change = on_change
        self.entry = ttk.Entry(self, textvariable=self.var, width=width, state="readonly", cursor="hand2")
        self.entry.pack(side="left", fill="x", expand=True)
        self.btn = ttk.Button(self, text="\U0001F4C5", width=3, command=self.open)
        self.btn.pack(side="left", padx=(2, 0))
        self.entry.bind("<Button-1>", lambda e: self.open())
        self.entry.bind("<Return>", lambda e: self.open())
        self.entry.bind("<space>", lambda e: self.open())
        self._popup = None

    def open(self):
        try:
            if self._popup is not None and self._popup.winfo_exists():
                self._popup.destroy()
                self._popup = None
                return
        except tk.TclError:
            pass
        self._popup = CalendarPopup(self, self.var, self._changed)

    def _changed(self):
        if self.on_change:
            self.on_change()

    def get(self):
        return self.var.get()

    def set(self, value):
        self.var.set(value or "")


class TableView(ttk.Frame):
    def __init__(self, parent, columns=None, height=16, on_select=None, on_double=None,
                 show_tools=True, title=None):
        ttk.Frame.__init__(self, parent)
        self.pref = list(columns or [])
        self.all_rows = []
        self.visible = []
        self.keys = []
        self.on_select = on_select
        self.on_double = on_double

        if show_tools:
            bar = ttk.Frame(self)
            bar.pack(fill="x", pady=(0, 4))
            if title:
                ttk.Label(bar, text=title, font=("Segoe UI", 10, "bold")).pack(side="left")
            ttk.Button(bar, text="Export CSV", command=self.export_csv).pack(side="right")
            self.filter_var = tk.StringVar()
            self.filter_var.trace_add("write", lambda *a: self._apply())
            ttk.Entry(bar, textvariable=self.filter_var, width=22).pack(side="right", padx=4)
            ttk.Label(bar, text="Search").pack(side="right")
            self.count_lbl = ttk.Label(bar, text="")
            self.count_lbl.pack(side="right", padx=10)
        else:
            self.filter_var = tk.StringVar()
            self.count_lbl = None

        box = ttk.Frame(self)
        box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(box, show="headings", height=height, selectmode="extended")
        vs = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        hs = ttk.Scrollbar(box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        self.total_lbl = ttk.Label(self, text="", font=("Segoe UI", 9, "bold"))
        self.total_lbl.pack(anchor="e")
        self.tree.bind("<<TreeviewSelect>>", self._sel)
        self.tree.bind("<Double-1>", self._dbl)
        self._setup_tags()

    _tag_fix_done = False

    def _setup_tags(self):
        """Row styles: a row dict with "_tag": "checked" is struck through (item done),
        "_tag": "vip" is highlighted."""
        if not TableView._tag_fix_done:
            TableView._tag_fix_done = True
            try:   # Tk 8.6.9 (Python 3.7.x on Windows) hides row colours unless this is removed
                st = ttk.Style()

                def keep(option):
                    return [e for e in st.map("Treeview", query_opt=option) if e[:2] != ("!disabled", "!selected")]
                st.map("Treeview", foreground=keep("foreground"), background=keep("background"))
            except Exception:
                pass
        try:
            strike = tkfont.nametofont("TkDefaultFont").copy()
            strike.configure(overstrike=1)
            self._strike_font = strike
            self.tree.tag_configure("checked", font=strike, foreground="#6b7280", background="#e8f5e9")
            self.tree.tag_configure("vip", background="#fff8e1")
            self.tree.tag_configure("vip_checked", font=strike, foreground="#6b7280", background="#e8f5e9")
        except Exception:
            self._strike_font = None

    def set_rows(self, data):
        self.all_rows = rows(data) if not isinstance(data, list) else \
            [r if isinstance(r, dict) else {"value": r} for r in data]
        keys = []
        for p in self.pref:
            if p not in keys:
                keys.append(p)
        if not self.pref:
            for r in self.all_rows[:200]:
                for k in r.keys():
                    if k not in keys:
                        keys.append(k)
        self.keys = keys
        self.tree["columns"] = keys
        for k in keys:
            self.tree.heading(k, text=nice(k), command=lambda c=k: self._sort(c))
            sample = [len(cell(r.get(k))) for r in self.all_rows[:60]]
            w = max([len(nice(k))] + sample) * 7 + 16
            self.tree.column(k, width=max(60, min(w, 280)), anchor="w", stretch=True)
        self._apply()

    def _apply(self):
        q = self.filter_var.get().strip().lower()
        if q:
            self.visible = [r for r in self.all_rows
                            if any(q in cell(v).lower() for v in r.values())]
        else:
            self.visible = list(self.all_rows)
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.visible):
            tag = r.get("_tag")
            self.tree.insert("", "end", iid=str(i), values=[cell(r.get(k)) for k in self.keys],
                             tags=(tag,) if tag else ())
        if self.count_lbl is not None:
            self.count_lbl.config(text="%d record(s)" % len(self.visible))
        parts = []
        for k in self.keys:
            if k.lower() in SUM_KEYS:
                vals = [to_float(r.get(k), None) for r in self.visible]
                vals = [v for v in vals if v is not None]
                if vals:
                    s = sum(vals)
                    parts.append("%s: %s" % (nice(k), money(s) if k.lower() in MONEY_KEYS else "{:,.2f}".format(s)))
        self.total_lbl.config(text="   ".join(["Totals"] + parts) if parts else "")

    def _sort(self, col):
        rev = getattr(self, "_rev", False)
        try:
            self.all_rows.sort(key=lambda r: (to_float(r.get(col), None) is None, to_float(r.get(col), 0)
                                              if to_float(r.get(col), None) is not None
                                              else cell(r.get(col)).lower()), reverse=rev)
        except TypeError:
            self.all_rows.sort(key=lambda r: cell(r.get(col)).lower(), reverse=rev)
        self._rev = not rev
        self._apply()

    def selected(self):
        sel = self.tree.selection()
        if not sel:
            return None
        i = int(sel[0])
        return self.visible[i] if i < len(self.visible) else None

    def selected_all(self):
        return [self.visible[int(i)] for i in self.tree.selection() if int(i) < len(self.visible)]

    def _sel(self, _e):
        if self.on_select:
            r = self.selected()
            if r is not None:
                self.on_select(r)

    def _dbl(self, _e):
        r = self.selected()
        if r is None:
            return
        if self.on_double:
            self.on_double(r)
        else:
            DetailWindow(self, r)

    def export_csv(self):
        if not self.visible:
            messagebox.showinfo("Export", "Nothing to export.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv",
                                            filetypes=[("CSV (Excel)", "*.csv")])
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow([nice(k) for k in self.keys])
            for r in self.visible:
                w.writerow([cell(r.get(k)) for k in self.keys])
        messagebox.showinfo("Export", "Saved to\n%s" % path)


class DetailWindow(tk.Toplevel):
    """Shows any record / JSON value, including nested lists as tables."""

    def __init__(self, parent, data, title="Details"):
        tk.Toplevel.__init__(self, parent)
        self.title(title)
        self.geometry("820x520")
        rv = ResultView(self)
        rv.pack(fill="both", expand=True, padx=8, pady=8)
        rv.show(data)
        ttk.Button(self, text="Close", command=self.destroy).pack(pady=(0, 8))


# ======================================================================
# result view - renders any JSON answer
# ======================================================================
class ResultView(ttk.Frame):
    def __init__(self, parent, columns=None):
        ttk.Frame.__init__(self, parent)
        self.columns = columns

    def clear(self):
        for c in self.winfo_children():
            c.destroy()

    def show(self, data):
        self.clear()
        if isinstance(data, list):
            if data and all(not isinstance(x, (dict, list)) for x in data):
                data = [{"value": x} for x in data]
            t = TableView(self, columns=self.columns)
            t.pack(fill="both", expand=True)
            t.set_rows(data)
            return
        if isinstance(data, dict):
            scalars = []
            nested = []
            for k, v in data.items():
                if isinstance(v, (list, dict)):
                    nested.append((k, v))
                else:
                    scalars.append((k, v))
            if not nested:
                self._kv(self, scalars)
                return
            nb = ttk.Notebook(self)
            nb.pack(fill="both", expand=True)
            if scalars:
                f = ttk.Frame(nb, padding=6)
                nb.add(f, text="Summary")
                self._kv(f, scalars)
            for k, v in nested:
                f = ttk.Frame(nb, padding=6)
                nb.add(f, text=nice(k))
                if isinstance(v, dict) and all(not isinstance(x, (dict, list)) for x in v.values()):
                    self._kv(f, list(v.items()))
                elif isinstance(v, dict) and all(isinstance(x, dict) for x in v.values()):
                    t = TableView(f)
                    t.pack(fill="both", expand=True)
                    t.set_rows([dict([("name", kk)] + list(vv.items())) for kk, vv in v.items()])
                else:
                    ResultView(f).show_into(v)
            return
        ttk.Label(self, text=cell(data) or "No data", font=("Segoe UI", 11)).pack(anchor="w", pady=10)

    def show_into(self, data):
        self.pack(fill="both", expand=True)
        self.show(data)

    def _kv(self, parent, pairs):
        t = TableView(parent, columns=["field", "value"], show_tools=False, height=12)
        t.pack(fill="both", expand=True)
        out = []
        for k, v in pairs:
            val = cell(v)
            if str(k).lower() in MONEY_KEYS and to_float(v, None) is not None:
                val = money(v)
            out.append({"field": nice(k), "value": val})
        t.set_rows(out)


# ======================================================================
# screens
# ======================================================================
class Screen(ttk.Frame):
    title = ""

    def __init__(self, parent, app):
        ttk.Frame.__init__(self, parent, padding=10)
        self.app = app
        self.api = app.api
        self._loaded = False

    def header(self, text=None, buttons=()):
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text=text or self.title, style="Big.TLabel").pack(side="left")
        for label, cmd in reversed(list(buttons)):
            ttk.Button(bar, text=label, command=cmd).pack(side="right", padx=(6, 0))
        return bar

    def on_show(self):
        if not self._loaded:
            self._loaded = True
            self.refresh()

    def refresh(self):
        pass

    def bg(self, func, ok=None, msg="Working...", err=None):
        self.app.run_bg(func, ok, err, msg=msg)


class CrudScreen(Screen):
    """
    spec keys: title, list, add, update, delete ({id} placeholder), fields,
    columns, id_key, extra (dict added to payloads), actions [(label, fn(screen,row))],
    search {path, fields}, update_path_has_id (True -> PUT path/{id}),
    filter_by (field, label) -> a drop-down above the list, e.g. ("roles", "Role").
    """

    def __init__(self, parent, app, spec):
        Screen.__init__(self, parent, app)
        self.spec = spec
        self.title = spec["title"]
        self.id_key = spec.get("id_key", "id")
        self.editing = None

        tools = [(label, (lambda f=fn: self.run_tool(f))) for label, fn in spec.get("tools", [])]
        self.header(buttons=tools + [("Refresh", self.refresh)])
        if spec.get("note"):
            ttk.Label(self, text=spec["note"], foreground="#555", wraplength=1000).pack(anchor="w", pady=(0, 4))
        if spec.get("search"):
            s = spec["search"]
            sb = ttk.LabelFrame(self, text="Search by date", padding=6)
            sb.pack(fill="x", pady=(0, 6))
            self.search_form = Form(sb, app, s["fields"], columns=len(s["fields"]))
            self.search_form.pack(side="left")
            ttk.Button(sb, text="Search", command=self.do_search).pack(side="left", padx=8, anchor="s")
            ttk.Button(sb, text="Show all", command=self.refresh).pack(side="left", anchor="s")

        self.all_rows = []
        self.filter_var = None
        if spec.get("filter_by"):
            key, label = spec["filter_by"]
            fb = ttk.Frame(self)
            fb.pack(fill="x", pady=(0, 6))
            ttk.Label(fb, text=label).pack(side="left")
            self.filter_var = tk.StringVar(value="All")
            self.filter_box = ttk.Combobox(fb, textvariable=self.filter_var, state="readonly", width=24, values=["All"])
            self.filter_box.pack(side="left", padx=6)
            self.filter_box.bind("<<ComboboxSelected>>", lambda e: self._apply_filter())
            self.filter_count = ttk.Label(fb, text="", foreground="#64748b")
            self.filter_count.pack(side="left", padx=6)

        body = ttk.PanedWindow(self, orient="horizontal")
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        body.add(left, weight=4)
        self.table = TableView(left, columns=spec.get("columns"), height=20,
                               on_select=self.on_row)
        self.table.pack(fill="both", expand=True)

        if spec.get("fields") and (spec.get("add") or spec.get("update")):
            right = ttk.LabelFrame(body, text="Details", padding=8)
            body.add(right, weight=1)
            sf = ScrollFrame(right)
            sf.pack(fill="both", expand=True)
            self.form = Form(sf.inner, app, spec["fields"])
            self.form.pack(fill="x")
            bf = ttk.Frame(right)
            bf.pack(fill="x", pady=(8, 0))
            if spec.get("add"):
                ttk.Button(bf, text="Add new", style="Accent.TButton", command=self.add).pack(fill="x", pady=2)
            if spec.get("update"):
                ttk.Button(bf, text="Save changes", command=self.update).pack(fill="x", pady=2)
            if spec.get("delete"):
                ttk.Button(bf, text="Delete", command=self.delete).pack(fill="x", pady=2)
            for label, fn in spec.get("actions", []):
                ttk.Button(bf, text=label, command=lambda f=fn: self.run_action(f)).pack(fill="x", pady=2)
            ttk.Button(bf, text="Clear form", command=self.clear).pack(fill="x", pady=2)
        else:
            self.form = None
            if spec.get("delete") or spec.get("actions"):
                bf = ttk.Frame(left)
                bf.pack(fill="x", pady=(6, 0))
                if spec.get("delete"):
                    ttk.Button(bf, text="Delete selected", command=self.delete).pack(side="left")
                for label, fn in spec.get("actions", []):
                    ttk.Button(bf, text=label, command=lambda f=fn: self.run_action(f)).pack(side="left", padx=4)

    # data
    def refresh(self):
        self.bg(lambda: self.api.get(self.spec["list"]), self._show,
                msg="Loading %s..." % self.title.lower())

    def _show(self, res):
        data = rows(res)
        try:
            data.sort(key=lambda r: -int(r.get(self.id_key) or 0))
        except (TypeError, ValueError):
            pass
        self.all_rows = data
        if self.filter_var is not None:
            key = self.spec["filter_by"][0]
            values = sorted({cell(r.get(key)) for r in data if cell(r.get(key))})
            self.filter_box["values"] = ["All"] + values
            if self.filter_var.get() not in self.filter_box["values"]:
                self.filter_var.set("All")
            self._apply_filter()
            return
        self.table.set_rows(data)

    def _apply_filter(self):
        key = self.spec["filter_by"][0]
        want = self.filter_var.get()
        data = self.all_rows if want in ("", "All") else [r for r in self.all_rows if cell(r.get(key)) == want]
        self.table.set_rows(data)
        self.filter_count.config(text="%d of %d" % (len(data), len(self.all_rows)))

    def do_search(self):
        err = self.search_form.validate()
        if err:
            messagebox.showwarning("Check", err)
            return
        s = self.spec["search"]
        payload = self.search_form.get()
        self.bg(lambda: self.api.post(s["path"], payload), self._show, msg="Searching...")

    def on_row(self, r):
        self.editing = r
        if self.form:
            self.form.set(r)

    def clear(self):
        self.editing = None
        if self.form:
            self.form.clear()
        self.table.tree.selection_remove(self.table.tree.selection())

    def _payload(self):
        d = dict(self.spec.get("extra", {}))
        d.update(self.form.get())
        fix = self.spec.get("payload")
        return fix(d) if fix else d

    def _after(self, msg):
        def ok(res):
            if isinstance(res, dict) and res.get("success") is False:
                messagebox.showerror("Error", res.get("error") or res.get("message") or "Failed")
                return
            self.app.set_status(msg)
            self.clear()
            self.refresh()
        return ok

    def add(self):
        err = self.form.validate()
        if err:
            messagebox.showwarning("Check", err)
            return
        p = self._payload()
        self.bg(lambda: self.api.post(self.spec["add"], p), self._after("Saved"), msg="Saving online...")

    def update(self):
        if not self.editing:
            messagebox.showinfo("Select", "Select a record in the list first.")
            return
        err = self.form.validate()
        if err:
            messagebox.showwarning("Check", err)
            return
        p = self._payload()
        rid = self.editing.get(self.id_key)
        p[self.spec.get("update_id_field", "id")] = rid
        path = self.spec["update"].replace("{id}", str(rid))
        method = self.spec.get("update_method", "PUT")
        self.bg(lambda: self.api.call(method, path, p), self._after("Updated"), msg="Updating online...")

    def delete(self):
        r = self.editing or self.table.selected()
        if not r:
            messagebox.showinfo("Select", "Select a record first.")
            return
        if not messagebox.askyesno("Delete", "Delete this record permanently?"):
            return
        path = self.spec["delete"].replace("{id}", str(r.get(self.id_key)))
        self.bg(lambda: self.api.delete(path), self._after("Deleted"), msg="Deleting...")

    def run_tool(self, fn):
        work = fn(self)
        if work is not None:
            self.bg(work, self._after("Done"), msg="Working...")

    def run_action(self, fn):
        r = self.editing or self.table.selected()
        if not r:
            messagebox.showinfo("Select", "Select a record first.")
            return
        work = fn(self, r)
        if work is None:
            return
        self.bg(work, self._after("Done"), msg="Working...")


class ReportScreen(Screen):
    """spec: title, path, method, params [F], build(values)->payload, auto, columns."""

    def __init__(self, parent, app, spec):
        Screen.__init__(self, parent, app)
        self.spec = spec
        self.title = spec["title"]
        self.header()
        if spec.get("note"):
            ttk.Label(self, text=spec["note"], foreground="#555").pack(anchor="w", pady=(0, 4))
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 6))
        self.form = Form(bar, app, spec.get("params", []), columns=max(1, len(spec.get("params", []))))
        self.form.pack(side="left")
        ttk.Button(bar, text="Run report", style="Accent.TButton", command=self.run).pack(
            side="left", padx=8, anchor="s")
        self.result = ResultView(self, columns=spec.get("columns"))
        self.result.pack(fill="both", expand=True)

    def on_show(self):
        if not self._loaded and self.spec.get("auto", True):
            self._loaded = True
            self.run()

    def refresh(self):
        self.run()

    def run(self):
        err = self.form.validate()
        if err:
            messagebox.showwarning("Check", err)
            return
        vals = self.form.get()
        build = self.spec.get("build")
        payload = build(vals) if build else vals
        method = self.spec.get("method", "POST")
        path = self.spec["path"]
        if callable(path):
            path = path(vals)
        if "{" in path:
            path = path.format(**vals)
            payload = None
        elif method == "GET" and payload:
            q = dict((k, v) for k, v in payload.items() if v not in ("", None))
            if q:
                path += "?" + urllib.parse.urlencode(q)
        post = self.spec.get("post")

        def work():
            res = self.api.call(method, path, payload if method != "GET" else None)
            return post(res) if post else res
        self.bg(work, self.result.show, msg="Running %s..." % self.title.lower())


class MultiReportScreen(Screen):
    """Runs several endpoints with the same dates and shows each in a tab."""

    def __init__(self, parent, app, spec):
        Screen.__init__(self, parent, app)
        self.spec = spec
        self.title = spec["title"]
        self.header()
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 6))
        self.form = Form(bar, app, spec["params"], columns=len(spec["params"]))
        self.form.pack(side="left")
        ttk.Button(bar, text="Run report", style="Accent.TButton", command=self.run).pack(
            side="left", padx=8, anchor="s")
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True)

    def on_show(self):
        if not self._loaded:
            self._loaded = True
            self.run()

    def refresh(self):
        self.run()

    def run(self):
        err = self.form.validate()
        if err:
            messagebox.showwarning("Check", err)
            return
        vals = self.form.get()
        parts = self.spec["parts"]

        def work():
            out = []
            for name, method, path, build in parts:
                if callable(path):
                    path = path(vals)
                    if not path:
                        continue
                try:
                    payload = build(vals) if build else vals
                    res = self.api.call(method, path, payload if method != "GET" else None)
                    out.append((name, res, None))
                except ApiError as e:
                    out.append((name, None, str(e)))
            return out
        self.bg(work, self._show, msg="Running %s..." % self.title.lower())

    def _show(self, parts):
        for t in self.nb.tabs():
            self.nb.forget(t)
        overview = []
        for name, res, err in parts:
            f = ttk.Frame(self.nb, padding=6)
            self.nb.add(f, text=name)
            if err:
                ttk.Label(f, text="Could not load: " + err, foreground="#dc2626").pack(anchor="w")
                overview.append({"section": name, "records": "-", "total": "error"})
                continue
            rv = ResultView(f)
            rv.pack(fill="both", expand=True)
            rv.show(res)
            data = rows(res)
            tot = None
            for key in ("amount", "total", "total_cost", "net_salary", "refund_amount"):
                vals = [to_float(r.get(key), None) for r in data if isinstance(r, dict)]
                vals = [v for v in vals if v is not None]
                if vals:
                    tot = sum(vals)
                    break
            overview.append({"section": name, "records": len(data),
                             "total": money(tot) if tot is not None else ""})
        if self.spec.get("overview", True):
            f = ttk.Frame(self.nb, padding=6)
            self.nb.insert(0, f, text="Overview")
            t = TableView(f, columns=["section", "records", "total"])
            t.pack(fill="both", expand=True)
            t.set_rows(overview)
            extra = self.spec.get("summary")
            if extra:
                ttk.Label(f, text=extra(parts), font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=8)
            self.nb.select(0)


class SearchPicker(ttk.Frame):
    """A box you type in to search (name, phone...) with a drop-down list of matches.
    Click a match, or use Up/Down and Enter. Works like a Combobox: picker["values"] = [...]."""

    def __init__(self, parent, textvariable, placeholder="Type to search…", max_rows=8, **kw):
        ttk.Frame.__init__(self, parent, **kw)
        self.var = textvariable
        self.values = []
        self.max_rows = max_rows
        self.popup = None
        self.lb = None
        self.entry = ttk.Entry(self, textvariable=self.var)
        self.entry.pack(side="left", fill="x", expand=True)
        b = ttk.Button(self, text="▾", width=2, command=self._toggle_all)
        b.pack(side="left")
        self.hint = ttk.Label(self, text="", foreground="#94a3b8")
        self.placeholder = placeholder
        self.entry.bind("<KeyRelease>", self._typed)
        self.entry.bind("<Down>", lambda e: self._move(1))
        self.entry.bind("<Up>", lambda e: self._move(-1))
        self.entry.bind("<Return>", lambda e: self._choose())
        self.entry.bind("<Escape>", lambda e: self._close())
        self.entry.bind("<FocusOut>", lambda e: self.after(200, self._close_if_unfocused))
        self.entry.bind("<FocusIn>", lambda e: self.entry.select_range(0, "end"))

    # Combobox-like access
    def __setitem__(self, key, value):
        if key == "values":
            self.values = list(value or [])
        else:
            ttk.Frame.__setitem__(self, key, value)

    def __getitem__(self, key):
        if key == "values":
            return tuple(self.values)
        return ttk.Frame.__getitem__(self, key)

    def matches(self, text):
        words = [w for w in (text or "").lower().split() if w]
        if not words:
            return list(self.values)
        return [v for v in self.values if all(w in v.lower() for w in words)]

    def _typed(self, e):
        if e.keysym in ("Up", "Down", "Return", "Escape", "Tab", "Shift_L", "Shift_R"):
            return
        self._show(self.matches(self.var.get()))

    def _toggle_all(self):
        if self.popup:
            self._close()
        else:
            self._show(list(self.values))
            self.entry.focus_set()

    def _show(self, items):
        if not items:
            self._close()
            return
        if not self.popup:
            self.popup = tk.Toplevel(self)
            self.popup.overrideredirect(True)
            try:
                self.popup.attributes("-topmost", True)
            except tk.TclError:
                pass
            self.lb = tk.Listbox(self.popup, activestyle="none", font=("Segoe UI", 10), relief="solid", bd=1,
                                 selectbackground="#1e40af", selectforeground="#ffffff", highlightthickness=0)
            self.lb.pack(fill="both", expand=True)
            self.lb.bind("<ButtonRelease-1>", lambda e: self._choose())
        self.lb.delete(0, "end")
        for v in items[:200]:
            self.lb.insert("end", v)
        self.lb.selection_clear(0, "end")
        self.lb.selection_set(0)
        rows = min(len(items), self.max_rows)
        self.lb.configure(height=rows)
        try:
            x = self.entry.winfo_rootx()
            y = self.entry.winfo_rooty() + self.entry.winfo_height()
            w = max(self.winfo_width(), 260)
            self.popup.geometry("%dx%d+%d+%d" % (w, rows * 22 + 4, x, y))
        except tk.TclError:
            pass

    def _move(self, d):
        if not self.popup:
            self._show(self.matches(self.var.get()))
            return "break"
        cur = self.lb.curselection()
        i = (cur[0] if cur else -1) + d
        i = max(0, min(i, self.lb.size() - 1))
        self.lb.selection_clear(0, "end")
        self.lb.selection_set(i)
        self.lb.see(i)
        return "break"

    def _choose(self):
        if self.popup and self.lb is not None:
            cur = self.lb.curselection()
            if cur:
                self.var.set(self.lb.get(cur[0]))
        self._close()
        self.entry.icursor("end")
        self.event_generate("<<Picked>>")
        return "break"

    def _close_if_unfocused(self):
        try:
            f = self.focus_get()
        except (tk.TclError, KeyError):
            f = None
        if f is not self.entry and f is not self.lb:
            self._close()

    def _close(self):
        if self.popup:
            try:
                self.popup.destroy()
            except tk.TclError:
                pass
        self.popup = None
        self.lb = None
