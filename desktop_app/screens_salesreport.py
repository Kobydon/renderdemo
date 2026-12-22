"""
Admin Sales Report - desktop version of held-cart-report.component (ts + html).

Same behaviour as the website:
* Quick range: Daily / Weekly (last 7 days) / Monthly (1st -> today) / Yearly (1 Jan -> today)
* Server filters: date from / to, attendant, status (department is always sent empty)
* Department (category) filter, Item filter, search and attendant "View orders" are applied on this PC
* Item filter: pick or type an item to see its own sales (quantity, value, orders, collected, balance)
* Stats, attendant performance and category breakdown are computed from the filtered orders
* Export: Excel (Sales Report, Summary, Categories sheets), Print, PDF
"""
import os
import datetime
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from xml.sax.saxutils import escape

import config
import exporters
from api_client import rows
from ui import Screen, TableView, to_float, money, cell, DateEntry, parse_when
from screens_sales import parse_items

DEPARTMENTS = [("all", "All Departments"), ("dtf", "DTF"), ("digital_printing", "Digital Printing"),
               ("large_format", "Large Format"), ("label", "Label"), ("uvdtf", "UV DTF")]
STATUS = [("all", "All Status"), ("paid", "Paid"), ("partial", "Partial"), ("pending", "Pending"),
          ("confirmed", "Confirmed")]
CATEGORY_LABELS = {"dtf": "DTF", "digital_printing": "Digital Printing", "large_format": "Large Format",
                   "label": "Label", "uvdtf": "UV DTF", "uv_dtf": "UV DTF", "food": "Food",
                   "restaurant": "Restaurant", "kitchen": "Kitchen", "bar": "Bar", "drink": "Drinks",
                   "drinks": "Drinks", "laundry": "Laundry", "uncategorized": "Uncategorized"}
ALIASES = {"drink": "bar", "drinks": "bar", "food": "restaurant", "uv_dtf": "uvdtf"}


# ---------------------------------------------------------------- same helpers as the component
def normalize(raw):
    if raw is None:
        return ""
    return "_".join(str(raw).strip().lower().split())


def item_category(it):
    if not it:
        return ""
    c = normalize(it.get("category"))
    if c:
        return c
    c = normalize(it.get("family"))
    if c:
        return c
    p = it.get("product") if isinstance(it.get("product"), dict) else None
    if p:
        c = normalize(p.get("category") or p.get("family"))
        if c:
            return c
    return "uncategorized"


def order_categories(o):
    out = []
    for it in parse_items(o.get("items")):
        c = item_category(it)
        if c and c not in out:
            out.append(c)
    return out


def matches_department(o, dept):
    if not dept or dept == "all":
        return True
    wanted = normalize(dept)
    cats = order_categories(o)
    return any(ALIASES.get(c, c) == wanted for c in cats)


def category_label(cat):
    key = normalize(cat)
    return CATEGORY_LABELS.get(key) or key.replace("_", " ")


def line_total(it):
    d = it.get("total") if it.get("total") is not None else it.get("line_total")
    v = to_float(d, None)
    if v is not None and v > 0:
        return v
    return to_float(it.get("price")) * to_float(it.get("qty"))


def total_items(o):
    return sum(to_float(i.get("qty")) for i in parse_items(o.get("items")))


# ---------------------------------------------------------------- item filter (report + dashboard)
ALL_ITEMS = "All Items"


def item_name(it):
    return " ".join(cell((it or {}).get("name") or (it or {}).get("item_name")).split())


def item_key(name):
    return " ".join(str(name or "").split()).lower()


def item_names(orders):
    """Every item sold in these orders, A to Z (the first spelling seen is shown)."""
    seen = {}
    for o in orders:
        for it in parse_items(o.get("items")):
            n = item_name(it)
            if n and item_key(n) not in seen:
                seen[item_key(n)] = n
    return sorted(seen.values(), key=lambda s: s.lower())


def filter_by_item(orders, name):
    """(orders that contain the item, its sales) - its collected / balance are shared by line value,
    like the category breakdown. (orders, None) when no item is picked."""
    if not name:
        return orders, None
    key = item_key(name)
    stat = {"name": name, "orders": 0, "quantity": 0.0, "revenue": 0.0, "collected": 0.0, "balance": 0.0}
    kept = []
    for o in orders:
        its = parse_items(o.get("items"))
        mine = [i for i in its if item_key(item_name(i)) == key]
        if not mine:
            continue
        kept.append(o)
        sum_lines = sum(line_total(i) for i in its)
        oc, ob = to_float(o.get("collected")), to_float(o.get("balance"))
        stat["orders"] += 1
        for it in mine:
            lt = line_total(it)
            share = lt / sum_lines if sum_lines > 0 else 1.0 / len(its)
            stat["quantity"] += to_float(it.get("qty"))
            stat["revenue"] += lt
            stat["collected"] += oc * share
            stat["balance"] += ob * share
    return kept, stat


class ItemFilter(object):
    """The "Item" box (type or pick) and the "Sales for <item>" line, used by the Sales report and
    the Dashboard. on_change() is called when the chosen item changes."""

    def __init__(self, filter_row, panel_parent, on_change, width=26):
        self.on_change = on_change
        self.selected = ""
        self.options = []
        box = ttk.Frame(filter_row)
        box.pack(side="left", padx=(0, 10))
        ttk.Label(box, text="Item").pack(anchor="w")
        self.var = tk.StringVar(value=ALL_ITEMS)
        self.cb = ttk.Combobox(box, textvariable=self.var, width=width, values=[ALL_ITEMS])
        self.cb.pack()
        self.cb.bind("<<ComboboxSelected>>", lambda e: self._resolve())
        self.cb.bind("<Return>", lambda e: self._resolve())
        self.cb.bind("<KeyRelease>", self._narrow)
        self.panel = tk.Frame(panel_parent, bg="#eef2ff", padx=10, pady=6)
        self.text = tk.Label(self.panel, text="", bg="#eef2ff", fg="#1e293b", font=("Segoe UI", 10),
                             justify="left", anchor="w")
        self.text.pack(side="left", fill="x", expand=True)
        ttk.Button(self.panel, text="Show all items", command=self.clear_and_apply).pack(side="right")

    def set_options(self, orders):
        self.options = item_names(orders)
        self.cb.config(values=[ALL_ITEMS] + self.options)
        if self.selected and item_key(self.selected) not in {item_key(n) for n in self.options}:
            self.clear()                     # not sold in the new period

    def _narrow(self, e):
        if e.keysym in ("Return", "Up", "Down", "Escape", "Tab"):
            return
        t = item_key(self.var.get())
        self.cb.config(values=[ALL_ITEMS] + [n for n in self.options if t in n.lower()])

    def _resolve(self):
        t = item_key(self.var.get())
        if not t or t == item_key(ALL_ITEMS):
            pick = ""
        else:
            exact = [n for n in self.options if item_key(n) == t]
            near = [n for n in self.options if t in n.lower()]
            pick = exact[0] if exact else (near[0] if len(near) == 1 else None)
            if pick is None:                  # several (or no) items match: let them choose
                self.cb.config(values=[ALL_ITEMS] + near)
                if near:
                    self.cb.event_generate("<Down>")
                return
        self.var.set(pick or ALL_ITEMS)
        self.cb.config(values=[ALL_ITEMS] + self.options)
        if pick != self.selected:
            self.selected = pick
            self.on_change()

    def clear(self):
        self.selected = ""
        self.var.set(ALL_ITEMS)
        self.cb.config(values=[ALL_ITEMS] + self.options)

    def clear_and_apply(self):
        self.clear()
        self.on_change()

    def apply(self, orders):
        """Filter the orders and show / hide the item's sales line."""
        kept, s = filter_by_item(orders, self.selected)
        if s:
            self.text.config(text="Sales for  %s:    Quantity sold %g    \u00b7    Sales value %s    \u00b7    "
                                  "Orders %d    \u00b7    Collected %s    \u00b7    Balance %s\n"
                                  "The cards below count the whole orders that include this item."
                                  % (s["name"], s["quantity"], money(s["revenue"]), s["orders"],
                                     money(s["collected"]), money(s["balance"])))
            self.panel.pack(fill="x", pady=(6, 0))
        else:
            self.panel.pack_forget()
        self.stat = s
        return kept


def fmt_date(s, with_time=True):
    d = parse_when(s)
    if not d:
        return cell(s)
    return d.strftime("%d/%m/%y %H:%M") if with_time else d.strftime("%d/%m/%Y")


def n2(v):
    return "{:,.2f}".format(to_float(v))


def _norm_name(name):
    """Compare names without caring about case or extra spaces."""
    return " ".join(str(name or "").split()).lower()


class SalesReportScreen(Screen):
    title = "Sales Report"

    def __init__(self, parent, app):
        Screen.__init__(self, parent, app)
        self.report = []
        self.summary = {}
        self.filtered = []
        self.waiters = []
        self.waiter_map = {}          # name shown in the list -> name exactly as the server stores it
        self.selected_attendant = ""
        self.preset = ""
        self.stats = {}
        self.cat_stats = []

        # ---------------- header (company info + title)
        head = tk.Frame(self, bg="#1e293b", padx=14, pady=10)
        head.pack(fill="x", pady=(0, 8))
        left = tk.Frame(head, bg="#1e293b")
        left.pack(side="left")
        tk.Label(left, text=config.COMPANY_NAME, bg="#1e293b", fg="white",
                 font=("Segoe UI", 16, "bold")).pack(anchor="w")
        tk.Label(left, text=config.COMPANY_TAGLINE, bg="#1e293b", fg="#cbd5e1",
                 font=("Segoe UI", 9)).pack(anchor="w")
        tk.Label(left, text=config.COMPANY_CONTACT, bg="#1e293b", fg="#cbd5e1",
                 font=("Segoe UI", 9)).pack(anchor="w")
        right = tk.Frame(head, bg="#1e293b")
        right.pack(side="right")
        tk.Label(right, text="Comprehensive Sales Report", bg="#1e293b", fg="white",
                 font=("Segoe UI", 13, "bold")).pack(anchor="e")
        self.gen_lbl = tk.Label(right, text="", bg="#1e293b", fg="#cbd5e1", font=("Segoe UI", 9))
        self.gen_lbl.pack(anchor="e")

        # ---------------- filters
        fl = ttk.LabelFrame(self, text="Filters", padding=8)
        fl.pack(fill="x")
        qr = ttk.Frame(fl)
        qr.pack(fill="x")
        ttk.Label(qr, text="Quick Range:").pack(side="left")
        self.range_btns = {}
        for key, label in (("daily", "Daily"), ("weekly", "Weekly"), ("monthly", "Monthly"), ("yearly", "Yearly")):
            b = ttk.Button(qr, text=label, command=lambda k=key: self.set_range(k))
            b.pack(side="left", padx=2)
            self.range_btns[key] = b
        self.hint = ttk.Label(qr, text="", foreground="#2563eb")
        self.hint.pack(side="left", padx=12)

        r1 = ttk.Frame(fl)
        r1.pack(fill="x", pady=(8, 0))
        today = datetime.date.today().isoformat()
        self.date_from, self.date_to = tk.StringVar(value=today), tk.StringVar(value=today)
        self.waiter, self.dept, self.status = tk.StringVar(value="All Attendants"), \
            tk.StringVar(value=DEPARTMENTS[0][1]), tk.StringVar(value=STATUS[0][1])
        for label, var in (("Date From", self.date_from), ("Date To", self.date_to)):
            box = ttk.Frame(r1)
            box.pack(side="left", padx=(0, 10))
            ttk.Label(box, text=label).pack(anchor="w")
            DateEntry(box, textvariable=var, width=11, on_change=self._manual_date).pack()
        box = ttk.Frame(r1)
        box.pack(side="left", padx=(0, 10))
        ttk.Label(box, text="Attendant").pack(anchor="w")
        self.waiter_cb = ttk.Combobox(box, textvariable=self.waiter, state="readonly", width=24,
                                      values=["All Attendants"])
        self.waiter_cb.pack()
        self.waiter_cb.bind("<<ComboboxSelected>>", lambda e: self.on_attendant())
        box = ttk.Frame(r1)
        box.pack(side="left", padx=(0, 10))
        ttk.Label(box, text="Department (Category)").pack(anchor="w")
        dcb = ttk.Combobox(box, textvariable=self.dept, state="readonly", width=20,
                           values=[l for v, l in DEPARTMENTS])
        dcb.pack()
        dcb.bind("<<ComboboxSelected>>", lambda e: self.apply_filters())
        self.item_filter = ItemFilter(r1, fl, self.apply_filters)       # Item box + "Sales for <item>" line
        box = ttk.Frame(r1)
        box.pack(side="left", padx=(0, 10))
        ttk.Label(box, text="Status").pack(anchor="w")
        ttk.Combobox(box, textvariable=self.status, state="readonly", width=14,
                     values=[l for v, l in STATUS]).pack()
        ttk.Button(r1, text="Generate Report", style="Accent.TButton", command=self.generate).pack(
            side="left", padx=(6, 4), anchor="s")
        ttk.Button(r1, text="Clear", command=self.clear_filters).pack(side="left", anchor="s")
        self.dept_hint = ttk.Label(fl, text="", foreground="#7c3aed")
        self.dept_hint.pack(anchor="w", pady=(4, 0))

        # ---------------- quick stats
        tiles = ttk.Frame(self)
        tiles.pack(fill="x", pady=8)
        self.tiles = {}
        for i, (key, label, color) in enumerate([
                ("sales", "Total Sales", "#1e293b"), ("collected", "Collected", "#16a34a"),
                ("balance", "Balance", "#d97706"), ("orders", "Total Orders", "#2563eb"),
                ("customers", "Unique Customers", "#7c3aed"), ("average", "Average Order", "#0f766e")]):
            f = tk.Frame(tiles, bg="#f1f5f9", padx=10, pady=6)
            f.grid(row=0, column=i, sticky="ew", padx=3)
            tiles.columnconfigure(i, weight=1)
            v = tk.Label(f, text="-", bg="#f1f5f9", fg=color, font=("Segoe UI", 14, "bold"))
            v.pack(anchor="w")
            tk.Label(f, text=label, bg="#f1f5f9", fg="#64748b", font=("Segoe UI", 8)).pack(anchor="w")
            self.tiles[key] = v

        # ---------------- search + export
        ab = ttk.Frame(self)
        ab.pack(fill="x", pady=(0, 6))
        ttk.Label(ab, text="Search orders").pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self.apply_filters())
        ttk.Entry(ab, textvariable=self.search, width=30).pack(side="left", padx=6)
        ttk.Button(ab, text="PDF", command=self.download_pdf).pack(side="right")
        ttk.Button(ab, text="Print", command=self.print_report).pack(side="right", padx=4)
        ttk.Button(ab, text="Excel", command=self.export_excel).pack(side="right")

        # ---------------- tabs: orders / attendants / categories
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True)

        of = ttk.Frame(self.nb, padding=4)
        self.nb.add(of, text="Orders")
        pw = ttk.PanedWindow(of, orient="vertical")
        pw.pack(fill="both", expand=True)
        top = ttk.Frame(pw)
        pw.add(top, weight=3)
        self.orders = TableView(top, columns=["order", "customer", "attendant", "items", "total", "collected",
                                              "balance", "payment_status", "job_status", "department", "date"],
                                show_tools=False, height=12, on_select=self.expand)
        self.orders.pack(fill="both", expand=True)
        self.totals_lbl = ttk.Label(top, text="", font=("Segoe UI", 10, "bold"))
        self.totals_lbl.pack(anchor="e", pady=2)
        bot = ttk.LabelFrame(pw, text="Order items (click an order)", padding=4)
        pw.add(bot, weight=2)
        self.items = TableView(bot, columns=["item", "description", "category", "qty", "price", "work_done_by",
                                             "total"], show_tools=False, height=6)
        self.items.pack(fill="both", expand=True)
        self.item_foot = ttk.Label(bot, text="")
        self.item_foot.pack(anchor="w")

        af = ttk.Frame(self.nb, padding=4)
        self.nb.add(af, text="Attendant Performance")
        self.att_head = ttk.Label(af, text="", font=("Segoe UI", 10, "bold"))
        self.att_head.pack(anchor="w", pady=(0, 4))
        abar = ttk.Frame(af)
        abar.pack(fill="x", pady=(0, 4))
        ttk.Button(abar, text="View Orders", style="Accent.TButton", command=self.view_attendant).pack(side="left")
        ttk.Button(abar, text="Reset filter", command=self.reset_attendant).pack(side="left", padx=4)
        self.att_filter_lbl = ttk.Label(abar, text="", foreground="#7c3aed")
        self.att_filter_lbl.pack(side="left", padx=8)
        self.att = TableView(af, columns=["attendant", "orders", "sales", "collected", "balance",
                                          "collection_rate", "performance"], show_tools=False,
                             on_double=lambda r: self.view_attendant())
        self.att.pack(fill="both", expand=True)

        # The website hides its Category Breakdown cards, so there is no tab for it here either.
        # The figures are still worked out for the Print / PDF / Excel exports, like the website.
        cf = ttk.Frame(self)               # never shown
        self.cats = TableView(cf, columns=["category", "lines", "quantity", "revenue", "collected", "balance"],
                              show_tools=False)

        self.footer = ttk.Label(self, text="", foreground="#64748b")
        self.footer.pack(anchor="w", pady=(6, 0))
        self._tick()

    # ---------------------------------------------------------------- setup
    def _tick(self):
        self.gen_lbl.config(text="Generated on: %s" % datetime.datetime.now().strftime("%d/%m/%Y, %H:%M:%S"))
        self.after(60000, self._tick)

    def refresh(self):
        def ok(ws):
            self.waiters = ws
            self._update_attendants()
        self.bg(lambda: rows(self.api.get("/user/get_users_waiter")), ok, msg="Loading attendants...",
                err=lambda e: None)
        self.generate()

    # ---------------------------------------------------------------- attendants
    def _update_attendants(self):
        """Attendant list = staff from /user/get_users_waiter (like the website) plus anyone who
        appears on the loaded orders, so the list still works offline."""
        m = {}
        for w in self.waiters or []:
            raw = "%s %s" % (w.get("firstname") or "", w.get("lastname") or "")   # same value the website sends
            if raw.strip():
                m.setdefault(_norm_name(raw), (raw.strip(), raw))
        for o in self.report:
            raw = o.get("waiter") or ""
            if raw.strip():
                m.setdefault(_norm_name(raw), (raw.strip(), raw))
        self.waiter_map = dict((show, raw) for show, raw in m.values())
        names = sorted(self.waiter_map, key=lambda n: n.lower())
        if any(not (o.get("waiter") or "").strip() for o in self.report):
            names.append("Unassigned")
        self.waiter_cb["values"] = ["All Attendants"] + names

    def _attendant_choice(self):
        w = self.waiter.get()
        return "" if w in ("", "All Attendants") else w

    def on_attendant(self):
        """Picking an attendant filters the orders already loaded straight away.
        Generate Report also sends it to the server."""
        self.selected_attendant = self._attendant_choice()
        self.apply_filters()
        if self.selected_attendant:
            self.app.set_status("Showing orders for %s" % self.selected_attendant)

    def _value(self, var, pairs):
        label = var.get()
        for v, l in pairs:
            if l == label:
                return v
        return ""

    # ---------------------------------------------------------------- dates
    def set_range(self, preset):
        self.preset = preset
        t = datetime.date.today()
        if preset == "daily":
            f = t
        elif preset == "weekly":
            f = t - datetime.timedelta(days=6)
        elif preset == "monthly":
            f = t.replace(day=1)
        else:
            f = t.replace(month=1, day=1)
        self.date_from.set(f.isoformat())
        self.date_to.set(t.isoformat())
        self._show_hint()

    def _manual_date(self):
        self.preset = ""
        self._show_hint()

    def _show_hint(self):
        for k, b in self.range_btns.items():
            try:
                b.state(["pressed"] if k == self.preset else ["!pressed"])
            except Exception:
                pass
        if self.preset:
            self.hint.config(text="Showing %s report: %s -> %s" % (
                self.preset.title(), self._nice(self.date_from.get()), self._nice(self.date_to.get())))
        else:
            self.hint.config(text="")

    @staticmethod
    def _nice(d):
        try:
            return datetime.datetime.strptime(d, "%Y-%m-%d").strftime("%d %b %Y")
        except ValueError:
            return d

    # ---------------------------------------------------------------- generate
    def generate(self):
        f, t = self.date_from.get().strip(), self.date_to.get().strip()
        if not f and not t:
            messagebox.showwarning("Warning", "Please select a date range")
            return
        w = self._attendant_choice()
        server_name = "" if w in ("", "Unassigned") else self.waiter_map.get(w, w)
        payload = {"date_from": f, "date_to": t,
                   "waiter": server_name, "cashier": "", "method": "",
                   "department": "",            # like the website: department is filtered on this PC
                   "status": self._value(self.status, STATUS),
                   "user_id": (self.api.user or {}).get("id")}

        def ok(res):
            if not isinstance(res, dict) or not res.get("success"):
                messagebox.showerror("Error", (res or {}).get("error", "Failed to generate report")
                                     if isinstance(res, dict) else "Failed to generate report")
                return
            self.report = rows(res.get("data") or [])
            for o in self.report:
                o["items"] = parse_items(o.get("items"))
            self.summary = res.get("summary") or {}
            self.selected_attendant = self._attendant_choice()
            self._update_attendants()
            self.item_filter.set_options(self.report)
            self.apply_filters()
            self.app.set_status("Report generated successfully! %d orders found" % self.stats.get("orders", 0))
        self.bg(lambda: self.api.post("/guest/held_cart_report", payload), ok, msg="Generating report...")

    # ---------------------------------------------------------------- filters
    def apply_filters(self):
        data = list(self.report)
        term = self.search.get().strip().lower()
        if term:
            def hit(o):
                if term in str(o.get("id", "")):
                    return True
                for k in ("waiter", "customer", "note"):
                    if term in cell(o.get(k)).lower():
                        return True
                return any(term in cell(i.get("name") or i.get("item_name")).lower()
                           for i in parse_items(o.get("items")))
            data = [o for o in data if hit(o)]
        if self.selected_attendant:
            want = _norm_name(self.selected_attendant)
            data = [o for o in data if _norm_name(o.get("waiter") or "Unassigned") == want]
        dept = self._value(self.dept, DEPARTMENTS)
        if dept and dept != "all":
            data = [o for o in data if matches_department(o, dept)]
        data = self.item_filter.apply(data)
        self.filtered = data
        self.dept_hint.config(text=("Filtering by category: %s" % category_label(dept))
                              if dept and dept != "all" else "")
        self._rebuild()

    def clear_filters(self):
        self.search.set("")
        self.selected_attendant = ""
        self.preset = ""
        self.dept.set(DEPARTMENTS[0][1])
        self.status.set(STATUS[0][1])
        self.waiter.set("All Attendants")
        self.item_filter.clear()
        self.item_filter.panel.pack_forget()
        today = datetime.date.today().isoformat()
        self.date_from.set(today)
        self.date_to.set(today)
        self._show_hint()
        self.filtered = list(self.report)
        self._rebuild()

    def view_attendant(self):
        r = self.att.selected()
        if not r:
            messagebox.showinfo("Attendant", "Select an attendant first.")
            return
        # like the website: show only this attendant's orders, and the Attendant list shows the name
        self.selected_attendant = r["attendant"]
        self.waiter.set(r["attendant"])
        self.apply_filters()
        self.nb.select(0)
        self.app.set_status("Showing orders for %s" % r["attendant"])

    def reset_attendant(self):
        self.selected_attendant = ""
        self.waiter.set("All Attendants")
        self.apply_filters()

    def _filter_category(self, r):
        key = r.get("_key")
        for v, l in DEPARTMENTS:
            if v == key:
                self.dept.set(l)
                self.apply_filters()
                self.nb.select(0)
                return
        messagebox.showinfo("Category", "The department filter only offers: %s"
                            % ", ".join(l for v, l in DEPARTMENTS[1:]))

    # ---------------------------------------------------------------- calculations
    def _rebuild(self):
        data = self.filtered
        n = len(data)
        sales = sum(to_float(o.get("total")) for o in data)
        coll = sum(to_float(o.get("collected")) for o in data)
        bal = sum(to_float(o.get("balance")) for o in data)
        items = sum(total_items(o) for o in data)
        custs = set(o.get("customer") for o in data if o.get("customer"))
        self.stats = {"sales": sales, "collected": coll, "balance": bal, "orders": n, "items": items,
                      "average": sales / n if n else 0, "customers": len(custs)}
        for k in ("sales", "collected", "balance", "average"):
            self.tiles[k].config(text=money(self.stats[k]))
        self.tiles["orders"].config(text=str(n))
        self.tiles["customers"].config(text=str(len(custs)))

        self.orders.set_rows([{
            "order": "#%s" % o.get("id"), "customer": o.get("customer") or "Walk-in",
            "attendant": o.get("waiter") or "N/A", "items": "%g" % total_items(o),
            "total": n2(o.get("total")), "collected": n2(o.get("collected")),
            "balance": n2(o.get("balance")) + (" !" if to_float(o.get("balance")) > 0 else ""),
            "payment_status": o.get("paid_status") or "N/A", "job_status": o.get("status") or "N/A",
            "department": ", ".join(category_label(c) for c in order_categories(o)),
            "date": fmt_date(o.get("created_at")), "_order": o} for o in data])
        self.totals_lbl.config(text="TOTALS   Items: %g    Sales: %s    Collected: %s    Balance: %s" % (
            items, money(sales), money(coll), money(bal)))
        self.items.set_rows([])
        self.item_foot.config(text="")

        # attendant performance
        amap = {}
        for o in data:
            name = o.get("waiter") or "Unassigned"
            a = amap.setdefault(name, {"sales": 0.0, "collected": 0.0, "balance": 0.0, "orders": 0})
            a["sales"] += to_float(o.get("total"))
            a["collected"] += to_float(o.get("collected"))
            a["balance"] += to_float(o.get("balance"))
            a["orders"] += 1
        att = []
        for name, a in amap.items():
            rate = min(a["collected"] / a["sales"] * 100, 100) if a["sales"] > 0 else 0
            perf = "Excellent" if rate >= 90 else ("Good" if rate >= 70 else "Needs improvement")
            att.append({"attendant": name, "orders": a["orders"], "sales": n2(a["sales"]),
                        "collected": n2(a["collected"]), "balance": n2(a["balance"]),
                        "collection_rate": "%.0f%%" % rate, "performance": perf, "_sales": a["sales"]})
        att.sort(key=lambda x: -x["_sales"])
        self.att_rows = att
        self.att.set_rows(att)
        self.att_head.config(text="Attendants: %d    Sales: %s    Collected: %s    Balance: %s" % (
            len(att), money(sales), money(coll), money(bal)))
        self.att_filter_lbl.config(text=("Filtered: %s" % self.selected_attendant) if self.selected_attendant else "")

        # category breakdown (collected / balance shared by each line's share of the order)
        cmap = {}
        for o in data:
            its = parse_items(o.get("items"))
            if not its:
                continue
            sum_lines = sum(line_total(i) for i in its)
            oc, ob = to_float(o.get("collected")), to_float(o.get("balance"))
            for it in its:
                key = item_category(it)
                if not key:
                    continue
                lt = line_total(it)
                share = lt / sum_lines if sum_lines > 0 else 1.0 / len(its)
                s = cmap.setdefault(key, {"count": 0, "quantity": 0.0, "revenue": 0.0, "collected": 0.0,
                                          "balance": 0.0})
                s["count"] += 1
                s["quantity"] += to_float(it.get("qty"))
                s["revenue"] += lt
                s["collected"] += oc * share
                s["balance"] += ob * share
        cats = sorted(cmap.items(), key=lambda kv: -kv[1]["revenue"])
        self.cat_stats = [dict(v, key=k, label=category_label(k)) for k, v in cats]
        self.cats.set_rows([{"category": c["label"], "lines": c["count"], "quantity": "%g" % c["quantity"],
                             "revenue": n2(c["revenue"]), "collected": n2(c["collected"]),
                             "balance": n2(c["balance"]), "_key": c["key"]} for c in self.cat_stats])

        u = self.api.user or {}
        self.footer.config(text="Generated by: %s %s" % (u.get("firstname") or "", u.get("lastname") or ""))

    def expand(self, r):
        o = r.get("_order") or {}
        self.items.set_rows([{
            "item": i.get("name") or i.get("item_name"), "description": i.get("description") or "N/A",
            "category": category_label(item_category(i)), "qty": i.get("qty"), "price": n2(i.get("price")),
            "work_done_by": i.get("checked_by") or "N/A",
            "total": n2(to_float(i.get("price")) * to_float(i.get("qty")))} for i in parse_items(o.get("items"))])
        self.item_foot.config(text="Order #%s    Total: %s    Balance: %s%s" % (
            o.get("id"), money(o.get("total")), money(o.get("balance")),
            ("    Note: %s" % o["note"]) if o.get("note") else ""))

    # ---------------------------------------------------------------- export
    def _period(self):
        def d(s):
            try:
                return datetime.datetime.strptime(s, "%Y-%m-%d").strftime("%d/%m/%Y")
            except ValueError:
                return s
        text = "%s - %s" % (d(self.date_from.get()), d(self.date_to.get()))
        if self.selected_attendant:
            text += "   |   Attendant: %s" % self.selected_attendant
        return text

    def export_excel(self):
        if not self.filtered:
            messagebox.showwarning("Warning", "No data to export")
            return
        path = filedialog.asksaveasfilename(defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
                                            initialfile="sales_report_%s.xlsx" % datetime.date.today().isoformat())
        if not path:
            return
        orders = [["Order #", "Customer", "Attendant", "Total", "Collected", "Balance", "Status", "Items",
                   "Categories", "Date", "Note"]]
        for o in self.filtered:
            orders.append([o.get("id"), o.get("customer") or "Walk-in", o.get("waiter") or "N/A",
                           to_float(o.get("total")), to_float(o.get("collected")), to_float(o.get("balance")),
                           o.get("paid_status") or o.get("status") or "N/A", total_items(o),
                           ", ".join(order_categories(o)), fmt_date(o.get("created_at")), o.get("note") or ""])
        s = self.stats
        summary = [["SALES REPORT SUMMARY"], [], ["Metric", "Value"], ["Total Sales", s["sales"]],
                   ["Total Collected", s["collected"]], ["Total Balance", s["balance"]],
                   ["Total Orders", s["orders"]], ["Total Items", s["items"]], ["Average Order", s["average"]],
                   ["Unique Customers", s["customers"]]]
        cats = [["CATEGORY BREAKDOWN"], [], ["Category", "Lines", "Quantity", "Revenue", "Collected", "Balance"]]
        for c in self.cat_stats:
            cats.append([c["label"], c["count"], c["quantity"], round(c["revenue"], 2), round(c["collected"], 2),
                         round(c["balance"], 2)])
        exporters.write_xlsx(path, [("Sales Report", orders), ("Summary", summary), ("Categories", cats)])
        if messagebox.askyesno("Excel", "Report exported to Excel.\nOpen it now?"):
            exporters.open_file(path)

    def _html(self):
        s = self.stats
        e = lambda v: escape(cell(v))
        rows_html = []
        for o in self.filtered:
            rows_html.append(
                "<tr><td><b>#%s</b></td><td>%s</td><td>%s</td><td>%g</td><td>%s</td><td>%s</td><td>%s</td>"
                "<td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                    e(o.get("id")), e(o.get("customer") or "Walk-in"), e(o.get("waiter") or "N/A"), total_items(o),
                    n2(o.get("total")), n2(o.get("collected")), n2(o.get("balance")),
                    e(o.get("paid_status") or "N/A"), e(o.get("status") or "N/A"),
                    e(", ".join(category_label(c) for c in order_categories(o))), e(fmt_date(o.get("created_at")))))
        chips = " ".join('<span class="chip">%s: GH&#8373;%s</span>' % (escape(c["label"]), n2(c["revenue"]))
                         for c in self.cat_stats)
        u = self.api.user or {}
        return """<html><head><meta charset="utf-8"><title>Sales Report</title><style>
body{font-family:'Segoe UI',Tahoma,sans-serif;padding:20px} h1{color:#2c3e50;margin:0} .c{text-align:center}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:15px;margin:20px 0}
.card{background:#f8f9fa;padding:15px;border-radius:8px;text-align:center;border-left:4px solid #3498db}
.v{font-size:22px;font-weight:bold}.l{font-size:12px;color:#7f8c8d;text-transform:uppercase}
table{width:100%%;border-collapse:collapse;font-size:12px}th{background:#2c3e50;color:#fff;padding:8px;text-align:left}
td{padding:6px 8px;border-bottom:1px solid #ecf0f1}.chip{display:inline-block;background:#eef2ff;padding:4px 10px;
border-radius:12px;margin:3px;font-size:12px}.logo{max-width:80px;height:auto;display:block;margin:0 auto 6px}.f{text-align:center;margin-top:30px;color:#7f8c8d;font-size:12px}
</style><script>window.onload=function(){window.print()}</script></head><body>
<div class="c">%s<h1>%s</h1><h3>Comprehensive Sales Report</h3><p>Period: %s</p></div>
<div class="grid"><div class="card"><div class="v">GH&#8373;%s</div><div class="l">Total Sales</div></div>
<div class="card"><div class="v">GH&#8373;%s</div><div class="l">Collected</div></div>
<div class="card" style="border-left-color:#f39c12"><div class="v" style="color:#f39c12">GH&#8373;%s</div><div class="l">Balance</div></div>
<div class="card"><div class="v" style="color:#3498db">%d</div><div class="l">Total Orders</div></div></div>
<h4>Category Breakdown</h4><div>%s</div><br>
<table><thead><tr><th>Order #</th><th>Customer</th><th>Attendant</th><th>Items</th><th>Total</th><th>Collected</th>
<th>Balance</th><th>Payment Status</th><th>Job Status</th><th>Department</th><th>Date</th></tr></thead><tbody>%s</tbody>
<tfoot><tr><td colspan="3"><b>TOTALS</b></td><td><b>%g</b></td><td><b>GH&#8373;%s</b></td><td><b>GH&#8373;%s</b></td>
<td><b>GH&#8373;%s</b></td><td colspan="4"></td></tr></tfoot></table>
<div class="f"><p>Generated by: <b>%s %s</b></p><p>Date: %s</p><p>Signature: __________________________</p></div>
</body></html>""" % (exporters.logo_img(), escape(config.COMPANY_NAME), self._period(), n2(s["sales"]), n2(s["collected"]),
                     n2(s["balance"]), s["orders"], chips, "".join(rows_html), s["items"], n2(s["sales"]),
                     n2(s["collected"]), n2(s["balance"]), escape(u.get("firstname") or ""),
                     escape(u.get("lastname") or ""), datetime.datetime.now().strftime("%d/%m/%Y, %H:%M:%S"))

    def print_report(self):
        if not self.filtered:
            messagebox.showwarning("Print", "No data to print")
            return
        exporters.print_html(self._html(), "sales_report_print.html")

    def download_pdf(self):
        if not self.filtered:
            messagebox.showerror("Error", "Report content not found")
            return
        path = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF", "*.pdf")],
                                            initialfile="sales_report_%s.pdf" % datetime.date.today().isoformat())
        if not path:
            return
        s = self.stats
        L = [config.COMPANY_NAME, "Comprehensive Sales Report", "Period: %s" % self._period(), "",
             "Total Sales: %s   Collected: %s   Balance: %s   Total Orders: %d" % (
                 money(s["sales"]), money(s["collected"]), money(s["balance"]), s["orders"]),
             "Category Breakdown: " + ", ".join("%s: %s" % (c["label"], money(c["revenue"])) for c in self.cat_stats),
             "", "%-8s %-20s %-18s %5s %11s %11s %11s %-9s %-10s %-22s %s" % (
                 "Order #", "Customer", "Attendant", "Items", "Total", "Collected", "Balance", "Payment",
                 "Job", "Department", "Date"), "-" * 150]
        for o in self.filtered:
            L.append("%-8s %-20s %-18s %5g %11s %11s %11s %-9s %-10s %-22s %s" % (
                "#%s" % o.get("id"), cell(o.get("customer") or "Walk-in")[:20], cell(o.get("waiter") or "N/A")[:18],
                total_items(o), n2(o.get("total")), n2(o.get("collected")), n2(o.get("balance")),
                cell(o.get("paid_status") or "N/A")[:9], cell(o.get("status") or "N/A")[:10],
                ", ".join(category_label(c) for c in order_categories(o))[:22], fmt_date(o.get("created_at"))))
        L += ["-" * 150, "TOTALS  Items: %g   Sales: %s   Collected: %s   Balance: %s" % (
            s["items"], money(s["sales"]), money(s["collected"]), money(s["balance"])), "",
              "Generated by: %s %s" % ((self.api.user or {}).get("firstname") or "",
                                       (self.api.user or {}).get("lastname") or ""),
              "Date: %s" % datetime.datetime.now().strftime("%d/%m/%Y, %H:%M:%S"), "",
              "Signature: __________________________"]
        exporters.write_pdf(path, L, title="Sales Report")
        if messagebox.askyesno("PDF", "PDF downloaded successfully.\nOpen it now?"):
            exporters.open_file(path)
