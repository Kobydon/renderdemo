"""
Production board for the desktop app (same as the website's /production-board):
New -> In progress -> Printed -> Ready per printing department, with due dates, Rush flags and red
warnings for late jobs. Drag a card onto the next column (or press its -> button):
    New -> In progress = Accept job      In progress -> Printed = Confirm job
    Printed -> Ready   = Ready for delivery (the customer gets the usual SMS)
Departments see their own board; admin and support can pick a department or "All departments".
Givers see every department (view only). "Today" shows only orders created today.
Server: /guest/production_board (production_board.py). Moving a card needs the internet.
Python 3.7, standard library only.
"""
import datetime
import tkinter as tk
import urllib.parse
from tkinter import messagebox, ttk

from ui import Screen, DateEntry, parse_when, toast

STAGES = [("new", "🆕  New", "#64748b"), ("in_progress", "🛠  In progress", "#2563eb"),
          ("printed", "🖨  Printed", "#7c3aed"), ("ready", "✅  Ready", "#16a34a")]
NEXT = {"new": "in_progress", "in_progress": "printed", "printed": "ready"}
LABEL = {k: l.split("  ", 1)[1] for k, l, _ in STAGES}
PATH = "/guest/production_board"
PAGE = 40          # cards drawn per column at first; "Show more" draws the next 40
DAYS = [("Today", "today"), ("Last 7 days", "7"), ("Last 14 days", "14"), ("Last 45 days", "45"),
        ("Last 90 days", "90")]


def _span(mins):
    if mins < 60:
        return "%d min" % mins
    if mins < 48 * 60:
        return "%d h" % round(mins / 60.0)
    return "%d days" % round(mins / 1440.0)


def due_text(card):
    due = parse_when(card.get("due_at"))
    if not due:
        return ""
    now = datetime.datetime.utcnow()
    when = due.strftime("%d %b %H:%M")
    if card.get("stage") == "ready":
        return "Due " + when
    mins = int(round((due.replace(tzinfo=None) - now).total_seconds() / 60.0))
    if mins < 0:
        return "LATE by %s · was due %s" % (_span(-mins), when)
    return "Due in %s · %s" % (_span(mins), when)


class ProductionBoardScreen(Screen):
    title = "Production Board"
    REFRESH_MS = 60000

    def __init__(self, parent, app):
        Screen.__init__(self, parent, app)
        bar = self.header(buttons=[("Refresh", self.refresh)])
        self.dept = tk.StringVar(value="")
        self.dept_box = ttk.Combobox(bar, textvariable=self.dept, state="readonly", width=20)
        self.dept_box.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        self.days = tk.StringVar(value="Last 45 days")
        days = ttk.Combobox(bar, textvariable=self.days, state="readonly", width=13,
                            values=[label for label, _ in DAYS])
        days.pack(side="left", padx=(12, 4))
        days.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        self.search = tk.StringVar()
        self._search_job = None
        self.search.trace_add("write", lambda *a: self._search_later())
        ttk.Label(bar, text="🔍").pack(side="left", padx=(8, 2))
        ttk.Entry(bar, textvariable=self.search, width=22).pack(side="left")
        self.late_lbl = tk.Label(bar, text="", fg="#b91c1c", font=("Segoe UI", 10, "bold"))
        self.late_lbl.pack(side="left", padx=10)
        self.hint = ttk.Label(self, text="Drag a card onto the next column, or press its → button.  📌 = Rush,  "
                                         "🕒 = set a due date.", foreground="#64748b")
        self.hint.pack(anchor="w", pady=(0, 6))
        board = ttk.Frame(self)
        board.pack(fill="both", expand=True)
        self.cols = {}
        for i, (key, label, colour) in enumerate(STAGES):
            board.columnconfigure(i, weight=1, uniform="cols")
            col = tk.Frame(board, bg="#e2e8f0", padx=6, pady=6)
            col.grid(row=0, column=i, sticky="nsew", padx=4)
            head = tk.Label(col, text=label, bg=colour, fg="white", font=("Segoe UI", 10, "bold"), anchor="w",
                            padx=8, pady=4)
            head.pack(fill="x", pady=(0, 6))
            canvas = tk.Canvas(col, bg="#e2e8f0", highlightthickness=0, bd=0)
            sb = ttk.Scrollbar(col, orient="vertical", command=canvas.yview)
            inner = tk.Frame(canvas, bg="#e2e8f0")
            inner.bind("<Configure>", lambda e, c=canvas: c.configure(scrollregion=c.bbox("all")))
            win = canvas.create_window((0, 0), window=inner, anchor="nw")
            canvas.bind("<Configure>", lambda e, c=canvas, w=win: c.itemconfigure(w, width=e.width))
            canvas.configure(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y")
            canvas.pack(side="left", fill="both", expand=True)
            self.cols[key] = {"frame": col, "head": head, "inner": inner, "canvas": canvas, "label": label,
                              "colour": colour}
        board.rowconfigure(0, weight=1)
        self.data = {"columns": {k: [] for k, _, _ in STAGES}}
        self.can_move = False
        self._drag = None
        self._job = None
        self._shown = {}            # column -> how many cards are drawn
        self._sig = None            # what is on screen now, to skip redrawing the same board

    def _search_later(self):
        """Redraw once typing pauses, not on every letter."""
        try:
            if self._search_job:
                self.after_cancel(self._search_job)
            self._search_job = self.after(300, lambda: self._draw(force=True))
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ loading
    def on_show(self):
        Screen.on_show(self)
        self._schedule()

    def _schedule(self):
        try:
            if self._job:
                self.after_cancel(self._job)
            self._job = self.after(self.REFRESH_MS, self._auto)
        except tk.TclError:
            pass

    def _auto(self):
        try:
            if self.winfo_exists() and self.winfo_ismapped() and not self._drag:
                self.refresh(quiet=True)
        except tk.TclError:
            return
        self._schedule()

    def _dept_key(self):
        name = self.dept.get()
        for d in self.data.get("depts", []):
            if d["label"] == name:
                return d["key"]
        return "all" if name == "All departments" else ""

    def refresh(self, quiet=False):
        q = {"days": dict(DAYS).get(self.days.get(), "45")}
        if self._dept_key():
            q["dept"] = self._dept_key()
        path = PATH + "?" + urllib.parse.urlencode(q)
        if not quiet:
            self._shown = {}
            peek = getattr(self.api, "peek", None)
            saved = peek(path) if peek else None     # show the copy saved on this computer at once
            if isinstance(saved, dict) and "columns" in saved:
                self._apply(saved)

        def ok(res):
            if not isinstance(res, dict) or "columns" not in res:
                msg = res.get("error") if isinstance(res, dict) else None
                messagebox.showinfo("Production Board", msg or "Could not load the board.")
                return
            self._apply(res)

        def err(e):
            if not quiet:
                messagebox.showerror("Production Board", "Could not load the board:\n%s" % e)
        self.bg(lambda: self.api.get(path), ok, msg="" if quiet else "Loading the board...", err=err)

    def _apply(self, res):
        self.data = res
        self.can_move = bool(res.get("can_move"))
        self.hint.config(text="Drag a card onto the next column, or press its → button.  📌 = Rush,  🕒 = set a "
                              "due date." if self.can_move else
                              "👀 View only: see what each department is working on and what is coming to "
                              "Dispatch. The departments move the cards.")
        labels = [d["label"] for d in res.get("depts", [])]
        if res.get("can_all"):
            self.dept_box.configure(values=["All departments"] + labels)
            if not self.dept_box.winfo_ismapped():
                self.dept_box.pack(side="left", padx=(12, 0))
            cur = res.get("dept")
            self.dept.set("All departments" if cur == "all" else
                          next((d["label"] for d in res.get("depts", []) if d["key"] == cur), ""))
        elif labels:
            self.dept.set(labels[0])
        late = int(res.get("late") or 0)
        self.late_lbl.config(text="⚠ %d late" % late if late else "")
        self._draw()

    # ------------------------------------------------------------------ drawing
    def _visible(self, key):
        q = self.search.get().strip().lower()
        cards = self.data.get("columns", {}).get(key, []) or []
        if not q:
            return cards
        return [c for c in cards if q in " ".join([c.get("order_number") or "", c.get("customer") or "",
                                                     c.get("waiter") or ""] +
                                                    [i.get("name") or "" for i in c.get("items") or []]).lower()]

    def _draw(self, force=False):
        show_dept = self.data.get("dept") == "all"
        sig = repr((self.data.get("columns"), show_dept, self.can_move, self.search.get(),
                    sorted(self._shown.items()), datetime.datetime.utcnow().strftime("%Y%m%d%H%M")))
        if sig == self._sig and not force:
            return                                   # nothing changed: keep the cards on screen
        self._sig = sig
        for key, label, colour in STAGES:
            col = self.cols[key]
            for w in col["inner"].winfo_children():
                w.destroy()
            cards = self._visible(key)
            col["head"].config(text="%s   (%d)" % (label, len(cards)))
            if not cards:
                tk.Label(col["inner"], text="No jobs here", bg="#e2e8f0", fg="#94a3b8").pack(pady=16)
            limit = self._shown.get(key, PAGE)
            for c in cards[:limit]:
                self._card(col["inner"], c, show_dept)
            if len(cards) > limit:
                ttk.Button(col["inner"], text="Show %d more  (%d not shown)" % (min(PAGE, len(cards) - limit),
                                                                              len(cards) - limit),
                           command=lambda k=key, n=limit: self._more(k, n)).pack(fill="x", pady=6)

    def _more(self, key, shown):
        self._shown[key] = shown + PAGE
        self._draw(force=True)

    def _card(self, parent, c, show_dept):
        late, soon, rush = c.get("late"), c.get("due_soon"), c.get("rush")
        bg = "#fef2f2" if late else ("#fffbeb" if soon else "#ffffff")
        edge = "#dc2626" if late else ("#f59e0b" if (soon or rush) else "#cbd5e1")
        outer = tk.Frame(parent, bg=edge)
        outer.pack(fill="x", pady=4)
        f = tk.Frame(outer, bg=bg, padx=8, pady=6)
        f.pack(fill="both", expand=True, padx=(4, 0))
        top = tk.Frame(f, bg=bg)
        top.pack(fill="x")
        tk.Label(top, text=c.get("order_number") or "", bg=bg, font=("Segoe UI", 10, "bold")).pack(side="left")
        if show_dept:
            tk.Label(top, text=c.get("dept_label") or "", bg="#ede9fe", fg="#6d28d9", font=("Segoe UI", 8),
                     padx=4).pack(side="left", padx=4)
        if rush:
            tk.Label(top, text="📌 RUSH", bg="#fef3c7", fg="#b45309", font=("Segoe UI", 8, "bold"),
                     padx=4).pack(side="right")
        tk.Label(f, text=c.get("customer") or "", bg=bg, fg="#334155", font=("Segoe UI", 9, "bold"),
                 anchor="w").pack(fill="x")
        for it in (c.get("items") or [])[:6]:
            txt = "• %s × %s" % (it.get("qty"), it.get("name"))
            if isinstance(it.get("size"), str) and it.get("size"):     # older servers sent the raw measurement
                txt += "  ·  %s" % it.get("size")
            tk.Label(f, text=txt, bg=bg, anchor="w", justify="left", wraplength=220).pack(fill="x")
        due = due_text(c)
        if due:
            tk.Label(f, text="🕒 " + due, bg=bg, anchor="w", font=("Segoe UI", 9, "bold"),
                     fg="#b91c1c" if late else ("#b45309" if soon else "#334155")).pack(fill="x", pady=(2, 0))
        meta = []
        if c.get("accepted_by"):
            meta.append("👤 " + c["accepted_by"])
        if c.get("waiter"):
            meta.append("by " + c["waiter"])
        if meta:
            tk.Label(f, text="  ·  ".join(meta), bg=bg, fg="#94a3b8", font=("Segoe UI", 8), anchor="w").pack(fill="x")
        if self.can_move:
            row = tk.Frame(f, bg=bg)
            row.pack(fill="x", pady=(6, 0))
            ttk.Button(row, text="🕒", width=3, command=lambda: self.edit_due(c)).pack(side="left")
            ttk.Button(row, text="📌", width=3, command=lambda: self.toggle_rush(c)).pack(side="left", padx=2)
            nxt = NEXT.get(c.get("stage"))
            if nxt:
                ttk.Button(row, text="→ %s" % LABEL[nxt], style="Accent.TButton",
                           command=lambda: self.move(c, nxt)).pack(side="right")
            if nxt:                                   # drag the card onto the next column
                for w in [outer, f, top] + list(f.winfo_children()) + list(top.winfo_children()):
                    if isinstance(w, (tk.Label, tk.Frame)):
                        w.bind("<ButtonPress-1>", lambda e, card=c: self._drag_start(e, card))
                        w.bind("<B1-Motion>", self._drag_move)
                        w.bind("<ButtonRelease-1>", self._drag_end)
                        try:
                            w.configure(cursor="fleur")
                        except tk.TclError:
                            pass

    # ------------------------------------------------------------------ drag and drop
    def _column_at(self, x, y):
        w = self.winfo_containing(x, y)
        while w is not None:
            for key, col in self.cols.items():
                if w is col["frame"]:
                    return key
            w = getattr(w, "master", None)
        return None

    def _drag_start(self, e, card):
        self._drag = {"card": card, "target": None}

    def _drag_move(self, e):
        if not self._drag:
            return
        target = self._column_at(e.x_root, e.y_root)
        if target != self._drag["target"]:
            self._drag["target"] = target
            for key, col in self.cols.items():
                col["frame"].configure(bg="#c7d2fe" if key == target and key != self._drag["card"].get("stage")
                                       else "#e2e8f0")

    def _drag_end(self, e):
        d, self._drag = self._drag, None
        for col in self.cols.values():
            col["frame"].configure(bg="#e2e8f0")
        if not d:
            return
        target = self._column_at(e.x_root, e.y_root)
        if target and target != d["card"].get("stage"):
            self.move(d["card"], target)

    # ------------------------------------------------------------------ actions (need the internet)
    def _send(self, method, path, body, done, what):
        def work():
            return self.api._http(method, path, body, timeout=40)

        def ok(res):
            if isinstance(res, dict) and res.get("error"):
                messagebox.showwarning("Production Board", res["error"])
                return
            done(res)

        def err(e):
            messagebox.showerror("Production Board", "Could not %s - this needs the internet:\n%s" % (what, e))
        self.bg(work, ok, msg="Saving...", err=err)

    def move(self, card, to):
        if NEXT.get(card.get("stage")) != to:
            messagebox.showinfo("Production Board", "Jobs move forward one column at a time.")
            return
        if to == "ready" and not messagebox.askyesno(
                "Ready for delivery", "Mark %s ready for delivery?\n\nThe customer will get the usual "
                                      "\"order ready\" SMS." % card.get("order_number")):
            return

        def done(res):
            toast(self, "Production Board", "%s → %s" % (card.get("order_number"), LABEL[to]), ms=1800)
            self.refresh(quiet=True)
        self._send("POST", PATH + "/move", {"order_id": card.get("order_id"), "dept": card.get("dept"), "to": to},
                   done, "move the job")

    def toggle_rush(self, card):
        self._send("PUT", PATH + "/meta", {"order_id": card.get("order_id"), "dept": card.get("dept"),
                                           "rush": not card.get("rush")},
                   lambda res: self.refresh(quiet=True), "save")

    def edit_due(self, card):
        DueDialog(self, card, lambda due, rush: self._send(
            "PUT", PATH + "/meta", {"order_id": card.get("order_id"), "dept": card.get("dept"), "due_at": due,
                                    "rush": rush}, lambda res: self.refresh(quiet=True), "save the due date"))


class DueDialog(tk.Toplevel):
    """Due date, time and Rush for one job."""
    TIMES = ["%02d:%02d" % (h, m) for h in range(6, 23) for m in (0, 30)]

    def __init__(self, parent, card, on_save):
        tk.Toplevel.__init__(self, parent)
        self.title("Due date - %s" % card.get("order_number"))
        self.resizable(False, False)
        self.transient(parent.winfo_toplevel())
        self.configure(padx=14, pady=12)
        cur = parse_when(card.get("due_at"))
        ttk.Label(self, text="When must %s (%s) be ready?" % (card.get("order_number"), card.get("dept_label")),
                  font=("Segoe UI", 10, "bold")).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        ttk.Label(self, text="Date").grid(row=1, column=0, sticky="w")
        self.date = tk.StringVar(value=cur.strftime("%Y-%m-%d") if cur else datetime.date.today().isoformat())
        DateEntry(self, textvariable=self.date).grid(row=1, column=1, sticky="w", padx=6)
        ttk.Label(self, text="Time").grid(row=2, column=0, sticky="w", pady=4)
        self.time = tk.StringVar(value=cur.strftime("%H:%M") if cur else "16:00")
        ttk.Combobox(self, textvariable=self.time, values=self.TIMES, width=8).grid(row=2, column=1, sticky="w",
                                                                                  padx=6)
        self.rush = tk.BooleanVar(value=bool(card.get("rush")))
        ttk.Checkbutton(self, text="📌 Rush job", variable=self.rush).grid(row=3, column=0, columnspan=2, sticky="w",
                                                                          pady=(4, 8))
        row = ttk.Frame(self)
        row.grid(row=4, column=0, columnspan=3, sticky="e")
        ttk.Button(row, text="No due date", command=lambda: self._done(on_save, "")).pack(side="left", padx=2)
        ttk.Button(row, text="Cancel", command=self.destroy).pack(side="left", padx=2)
        ttk.Button(row, text="Save", style="Accent.TButton",
                   command=lambda: self._done(on_save, None)).pack(side="left", padx=2)
        self.bind("<Escape>", lambda e: self.destroy())
        self.grab_set()

    def _done(self, on_save, due):
        if due is None:
            try:
                due = datetime.datetime.strptime("%s %s" % (self.date.get().strip(), self.time.get().strip()),
                                                 "%Y-%m-%d %H:%M").strftime("%Y-%m-%dT%H:%M")
            except ValueError:
                messagebox.showwarning("Due date", "Please give a date like 2026-12-20 and a time like 16:00.",
                                       parent=self)
                return
        rush = bool(self.rush.get())
        self.destroy()
        on_save(due, rush)
