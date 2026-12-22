"""
Admin dashboard - same as the website's pages/dashboard (dashboard.component.ts / .html):

* Held-cart-report driven: Date From / To, Attendant, Department (Category), Status, Generate,
  Clear and Excel.  Department is filtered on this PC by item.category, like the website.
* Item: pick or type an item to see its own sales (quantity, value, orders, collected, balance).
* Stat cards: Total Sales (orders), Collected (% collected), Balance (Outstanding),
  SMS Bundle Remaining (of size, % used).
* SMS Bundle Status: size / remaining / used, usage bar, Top Up, Redeem, Refresh, Quick Redeem.
* Monthly Sales Trend (GHS) line chart.
* Attendant cards (click to view their orders) and the "Orders by <attendant>" panel.
"""
import datetime
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import config
import exporters
from api_client import rows
from ui import Screen, TableView, FormDialog, F, to_float, money, cell, DateEntry, parse_when
from screens_sales import parse_items
from screens_salesreport import (order_categories, matches_department, category_label, item_category,
                                 line_total, total_items, n2, fmt_date, _norm_name, ItemFilter)

# Department options on the website dashboard (they map to item.category)
DASH_DEPARTMENTS = [("all", "All Departments"), ("dtf", "DTF"), ("digital_printing", "Digital Printing"),
                    ("large_format", "Large Format"), ("label", "Label"), ("uvdtf", "UV DTF"),
                    ("food", "Food"), ("restaurant", "Restaurant"), ("bar", "Bar"), ("drink", "Drinks"),
                    ("laundry", "Laundry")]
DASH_STATUS = [("all", "All Status"), ("paid", "Paid"), ("partial", "Partial"), ("pending", "Pending"),
               ("confirmed", "Confirmed")]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# Same fallback packages as the website, so Top Up still shows choices if the list can't load
FALLBACK_PACKAGES = [
    {"id": "starter", "name": "Starter Pack", "units": 170000, "amount": 15000, "badge": "Small teams"},
    {"id": "growth", "name": "Growth Pack", "units": 500000, "amount": 25000, "badge": "Best value"},
    {"id": "pro", "name": "Pro Pack", "units": 700000, "amount": 38000, "badge": "Most popular"},
    {"id": "enterprise", "name": "Enterprise", "units": 1200000, "amount": 108000, "badge": "Max volume"},
]


def _label_of(value, pairs):
    for v, l in pairs:
        if v == value:
            return l
    return pairs[0][1]


def _value_of(label, pairs):
    for v, l in pairs:
        if l == label:
            return v
    return ""


def _parse_dt(s):
    return parse_when(s)


def _px(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


class DashboardScreen(Screen):
    title = "Dashboard"

    def __init__(self, parent, app):
        Screen.__init__(self, parent, app)
        self.report = []            # reportData
        self.filtered = []          # filteredData
        self.summary = {}
        self.users = []             # users with role "online" (the website's attendant list)
        self.waiter_map = {}
        self.selected_attendant = ""
        self.bundle = {"size": 0, "remaining": 0}
        self.monthly = dict((m, 0.0) for m in MONTHS)
        self.today_income = self.today_balance = 0.0
        self.stats = {}
        self._users_loaded = False

        bar = self.header("Dashboard - " + config.COMPANY_NAME)
        self.meta = ttk.Label(bar, text="", foreground="#64748b")
        self.meta.pack(side="right")

        # ---------------- filters
        fl = ttk.LabelFrame(self, text="Filters", padding=8)
        fl.pack(fill="x")
        r = ttk.Frame(fl)
        r.pack(fill="x")
        today = datetime.date.today().isoformat()
        self.date_from, self.date_to = tk.StringVar(value=today), tk.StringVar(value=today)
        self.waiter = tk.StringVar(value="All Attendants")
        self.dept = tk.StringVar(value=DASH_DEPARTMENTS[0][1])
        self.status = tk.StringVar(value=DASH_STATUS[0][1])
        for label, var in (("Date From", self.date_from), ("Date To", self.date_to)):
            box = ttk.Frame(r)
            box.pack(side="left", padx=(0, 10))
            ttk.Label(box, text=label).pack(anchor="w")
            DateEntry(box, textvariable=var, width=11, on_change=self._meta).pack()
        box = ttk.Frame(r)
        box.pack(side="left", padx=(0, 10))
        ttk.Label(box, text="Attendant").pack(anchor="w")
        self.waiter_cb = ttk.Combobox(box, textvariable=self.waiter, state="readonly", width=22,
                                      values=["All Attendants"])
        self.waiter_cb.pack()
        self.waiter_cb.bind("<<ComboboxSelected>>", lambda e: self.on_attendant())
        box = ttk.Frame(r)
        box.pack(side="left", padx=(0, 10))
        ttk.Label(box, text="Department (Category)").pack(anchor="w")
        dcb = ttk.Combobox(box, textvariable=self.dept, state="readonly", width=18,
                           values=[l for v, l in DASH_DEPARTMENTS])
        dcb.pack()
        dcb.bind("<<ComboboxSelected>>", lambda e: self.apply_filters())
        self.item_filter = ItemFilter(r, fl, self.apply_filters, width=22)  # Item box + "Sales for <item>" line
        box = ttk.Frame(r)
        box.pack(side="left", padx=(0, 10))
        ttk.Label(box, text="Status").pack(anchor="w")
        ttk.Combobox(box, textvariable=self.status, state="readonly", width=12,
                     values=[l for v, l in DASH_STATUS]).pack()
        ttk.Button(r, text="Generate", style="Accent.TButton", command=self.generate).pack(
            side="left", padx=(4, 4), anchor="s")
        ttk.Button(r, text="Clear", command=self.clear_filters).pack(side="left", anchor="s")
        ttk.Button(r, text="Excel", command=self.export_excel).pack(side="left", padx=4, anchor="s")
        hint = ttk.Frame(fl)
        hint.pack(fill="x")
        self.dept_hint = ttk.Label(hint, text="", foreground="#7c3aed")
        self.dept_hint.pack(side="left", pady=(4, 0))
        self.dept_clear = ttk.Button(hint, text="Clear", command=lambda: self._set_dept("all"))

        # ---------------- stat cards
        tiles = ttk.Frame(self)
        tiles.pack(fill="x", pady=8)
        self.tiles = {}
        for i, (key, label, color) in enumerate([("sales", "Total Sales", "#2563eb"),
                                                 ("collected", "Collected", "#16a34a"),
                                                 ("balance", "Balance", "#d97706"),
                                                 ("sms", "SMS Bundle Remaining", "#7c3aed")]):
            f = tk.Frame(tiles, bg="#f1f5f9", padx=12, pady=8)
            f.grid(row=0, column=i, sticky="ew", padx=3)
            tiles.columnconfigure(i, weight=1)
            tk.Label(f, text=label, bg="#f1f5f9", fg="#64748b", font=("Segoe UI", 9)).pack(anchor="w")
            v = tk.Label(f, text="-", bg="#f1f5f9", fg=color, font=("Segoe UI", 15, "bold"))
            v.pack(anchor="w")
            sub = tk.Label(f, text="", bg="#f1f5f9", fg="#64748b", font=("Segoe UI", 8))
            sub.pack(anchor="w")
            self.tiles[key] = (v, sub)

        body = ttk.PanedWindow(self, orient="vertical")
        body.pack(fill="both", expand=True)

        # ---------------- chart + SMS bundle
        top = ttk.PanedWindow(body, orient="horizontal")
        body.add(top, weight=2)
        cf = ttk.LabelFrame(top, text="Monthly Sales Trend (GHS)  -  Source: Held Cart Report", padding=4)
        top.add(cf, weight=3)
        self.chart = tk.Canvas(cf, height=190, bg="white", highlightthickness=0)
        self.chart.pack(fill="both", expand=True)
        self.chart.bind("<Configure>", lambda e: self.draw_chart())

        sf = ttk.LabelFrame(top, text="SMS Bundle Status", padding=6)
        top.add(sf, weight=2)
        sb = ttk.Frame(sf)
        sb.pack(fill="x")
        ttk.Button(sb, text="Top Up", style="Accent.TButton", command=self.topup).pack(side="left")
        ttk.Button(sb, text="Redeem", style="Green.TButton", command=self.redeem).pack(side="left", padx=4)
        ttk.Button(sb, text="Refresh", command=self.load_bundle).pack(side="left")
        grid = ttk.Frame(sf)
        grid.pack(fill="x", pady=6)
        self.bundle_lbls = {}
        for i, (key, label, color) in enumerate([("size", "Total Bundle Size", "#1e293b"),
                                                 ("remaining", "Remaining", "#16a34a"),
                                                 ("used", "Used", "#dc2626")]):
            ttk.Label(grid, text=label, foreground="#64748b").grid(row=0, column=i, sticky="w", padx=(0, 14))
            v = tk.Label(grid, text="-", fg=color, font=("Segoe UI", 12, "bold"))
            v.grid(row=1, column=i, sticky="w", padx=(0, 14))
            self.bundle_lbls[key] = v
        self.used_pct = ttk.Label(grid, text="", foreground="#64748b")
        self.used_pct.grid(row=2, column=2, sticky="w")
        self.bar = tk.Canvas(sf, height=14, bg="#e5e7eb", highlightthickness=0)
        self.bar.pack(fill="x")
        self.bar.bind("<Configure>", lambda e: self.draw_bundle_bar())
        qr = ttk.Frame(sf)
        qr.pack(fill="x", pady=(8, 0))
        ttk.Label(qr, text="Quick Redeem").pack(side="left")
        self.quick_code = tk.StringVar()
        qe = ttk.Entry(qr, textvariable=self.quick_code, width=24)
        qe.pack(side="left", padx=4)
        qe.bind("<Return>", lambda e: self.quick_redeem())
        ttk.Button(qr, text="Redeem", command=self.quick_redeem).pack(side="left")

        # ---------------- attendants + their orders
        self.nb = ttk.Notebook(body)
        body.add(self.nb, weight=3)
        af = ttk.Frame(self.nb, padding=4)
        self.nb.add(af, text="Attendants")
        ah = ttk.Frame(af)
        ah.pack(fill="x", pady=(0, 4))
        self.att_head = ttk.Label(ah, text="Attendants", font=("Segoe UI", 10, "bold"))
        self.att_head.pack(side="left")
        ttk.Label(ah, text="   Click an attendant to view their orders", foreground="#64748b").pack(side="left")
        ttk.Button(ah, text="View Orders", style="Accent.TButton", command=self.view_attendant).pack(side="right")
        self.att = TableView(af, columns=["attendant", "orders", "total_sales", "collected", "balance",
                                          "collection_rate"], show_tools=False, height=7,
                             on_double=lambda r: self.view_attendant())
        self.att.pack(fill="both", expand=True)
        try:      # green / yellow / red like the website's badges
            self.att.tree.tag_configure("good", background="#dcfce7")
            self.att.tree.tag_configure("mid", background="#fef9c3")
            self.att.tree.tag_configure("low", background="#fee2e2")
        except Exception:
            pass
        self.att_empty = ttk.Label(af, text="", foreground="#64748b")
        self.att_empty.pack(anchor="w")

        of = ttk.Frame(self.nb, padding=4)
        self.nb.add(of, text="Orders")
        oh = ttk.Frame(of)
        oh.pack(fill="x", pady=(0, 4))
        self.orders_head = ttk.Label(oh, text="All orders", font=("Segoe UI", 10, "bold"))
        self.orders_head.pack(side="left")
        self.close_btn = ttk.Button(oh, text="Close (show all)", command=self.reset_attendant)
        self.close_btn.pack(side="right")
        opw = ttk.PanedWindow(of, orient="horizontal")
        opw.pack(fill="both", expand=True)
        ol = ttk.Frame(opw)
        opw.add(ol, weight=3)
        self.orders = TableView(ol, columns=["order", "status", "customer", "department", "total", "collected",
                                             "balance", "items", "date"], show_tools=False, height=8,
                                on_select=self._show_items)
        self.orders.pack(fill="both", expand=True)
        orr = ttk.LabelFrame(opw, text="Items (select an order)", padding=4)
        opw.add(orr, weight=2)
        self.items = TableView(orr, columns=["item", "category", "qty"], show_tools=False, height=8)
        self.items.pack(fill="both", expand=True)
        self._tick()

    # ------------------------------------------------------------------ setup
    def _tick(self):
        self._meta()
        self.after(60000, self._tick)

    def _meta(self):
        def d(s):
            try:
                return datetime.datetime.strptime(s, "%Y-%m-%d").strftime("%d %b %Y")
            except ValueError:
                return s
        self.meta.config(text="%s  ->  %s     %s" % (d(self.date_from.get()), d(self.date_to.get()),
                                                    datetime.datetime.now().strftime("%d/%m/%Y, %H:%M:%S")))

    def refresh(self):
        if not self._users_loaded:
            self._users_loaded = True

            def ok(users):
                # like the website: the attendant list is users whose role is "online"
                self.users = [u for u in users if cell(u.get("roles")).strip() == "online"]
                self._update_attendants()
            self.bg(lambda: rows(self.api.get("/user/get_users")), ok, msg="Loading attendants...",
                    err=lambda e: None)
        self.load_bundle()
        self.generate()

    # ------------------------------------------------------------------ attendants list
    def _update_attendants(self):
        m = {}
        for u in self.users:
            raw = "%s %s" % (u.get("firstname") or "", u.get("lastname") or "")   # value the website sends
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
        self.selected_attendant = self._attendant_choice()
        self.apply_filters()
        if self.selected_attendant:
            self.nb.select(1)
            self.app.set_status("Showing orders for %s" % self.selected_attendant)

    # ------------------------------------------------------------------ report
    def generate(self):
        f, t = self.date_from.get().strip(), self.date_to.get().strip()
        if not f and not t:
            messagebox.showwarning("Warning", "Please select a date range")
            return
        w = self._attendant_choice()
        status = _value_of(self.status.get(), DASH_STATUS)
        payload = {"date_from": f, "date_to": t,
                   "waiter": "" if w in ("", "Unassigned") else self.waiter_map.get(w, w),
                   "cashier": "", "method": "", "department": "",     # department: filtered on this PC
                   "status": "" if status == "all" else status,
                   "user_id": None}          # the website's value (its user is a list, so this is always null)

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
            self._process_monthly()
            self._today_totals()
            self._update_attendants()
            self.item_filter.set_options(self.report)
            self.apply_filters()
            self._meta()
            self.app.set_status("Report generated! %d orders found" % len(self.filtered))
        self.bg(lambda: self.api.post("/guest/held_cart_report", payload), ok, msg="Generating report...")

    def _process_monthly(self):
        self.monthly = dict((m, 0.0) for m in MONTHS)
        for o in self.report:
            d = _parse_dt(o.get("created_at"))
            if d:
                self.monthly[MONTHS[d.month - 1]] += to_float(o.get("total"))
        self.draw_chart()

    def _today_totals(self):
        t = datetime.date.today()
        inc = bal = 0.0
        for o in self.report:
            d = _parse_dt(o.get("created_at"))
            if d and d.date() == t:
                inc += to_float(o.get("total"))
                bal += to_float(o.get("balance"))
        self.today_income, self.today_balance = inc, bal

    # ------------------------------------------------------------------ filters
    def apply_filters(self):
        data = list(self.report)
        if self.selected_attendant:
            want = _norm_name(self.selected_attendant)
            data = [o for o in data if _norm_name(o.get("waiter") or "Unassigned") == want]
        dept = _value_of(self.dept.get(), DASH_DEPARTMENTS)
        if dept and dept != "all":
            data = [o for o in data if matches_department(o, dept)]
        data = self.item_filter.apply(data)
        self.filtered = data
        if dept and dept != "all":
            self.dept_hint.config(text="Filtering by category: %s" % category_label(dept))
            self.dept_clear.pack(side="left", padx=6)
        else:
            self.dept_hint.config(text="")
            self.dept_clear.pack_forget()
        self._rebuild()

    def _set_dept(self, value):
        self.dept.set(_label_of(value, DASH_DEPARTMENTS))
        self.apply_filters()

    def clear_filters(self):
        self.selected_attendant = ""
        self.waiter.set("All Attendants")
        self.dept.set(DASH_DEPARTMENTS[0][1])
        self.status.set(DASH_STATUS[0][1])
        self.item_filter.clear()
        today = datetime.date.today().isoformat()
        self.date_from.set(today)
        self.date_to.set(today)
        self._meta()
        self.apply_filters()
        self.app.set_status("Filters cleared")

    def view_attendant(self):
        r = self.att.selected()
        if not r:
            messagebox.showinfo("Attendant", "Select an attendant first.")
            return
        self.selected_attendant = r["attendant"]
        self.waiter.set(r["attendant"])
        self.apply_filters()
        self.nb.select(1)
        self.app.set_status("Showing orders for %s" % r["attendant"])

    def reset_attendant(self):
        self.selected_attendant = ""
        self.waiter.set("All Attendants")
        self.apply_filters()

    # ------------------------------------------------------------------ display
    def _rebuild(self):
        data = self.filtered
        sales = sum(to_float(o.get("total")) for o in data)
        coll = sum(to_float(o.get("collected")) for o in data)
        bal = sum(to_float(o.get("balance")) for o in data)
        n = len(data)
        self.stats = {"sales": sales, "collected": coll, "balance": bal, "orders": n,
                      "items": sum(total_items(o) for o in data), "average": sales / n if n else 0,
                      "customers": len(set(o.get("customer") for o in data if o.get("customer")))}
        rate = min(coll / sales * 100, 100) if sales else 0
        self.tiles["sales"][0].config(text=money(sales))
        self.tiles["sales"][1].config(text="%d orders" % n)
        self.tiles["collected"][0].config(text=money(coll))
        self.tiles["collected"][1].config(text="%.0f%% collected" % rate)
        self.tiles["balance"][0].config(text=money(bal))
        self.tiles["balance"][1].config(text="Outstanding")

        # attendants (from the filtered orders), highest sales first
        m = {}
        for o in data:
            name = o.get("waiter") or "Unassigned"
            a = m.setdefault(name, {"orders": 0, "sales": 0.0, "collected": 0.0, "balance": 0.0})
            a["orders"] += 1
            a["sales"] += to_float(o.get("total"))
            a["collected"] += to_float(o.get("collected"))
            a["balance"] += to_float(o.get("balance"))
        att = []
        for name, a in sorted(m.items(), key=lambda kv: -kv[1]["sales"]):
            r = min(a["collected"] / a["sales"] * 100, 100) if a["sales"] else 0
            att.append({"attendant": name, "orders": a["orders"], "total_sales": n2(a["sales"]),
                        "collected": n2(a["collected"]), "balance": n2(a["balance"]),
                        "collection_rate": "%.0f%%" % r,
                        "_tag": "good" if r >= 90 else ("mid" if r >= 50 else "low")})
        self.att.set_rows(att)
        self.att_head.config(text="Attendants  (%d attendants)" % len(att))
        self.att_empty.config(text="" if att else "No attendants found. Generate a report to view data.")

        # orders panel
        orows = []
        for o in data:
            orows.append({"order": "#%s" % o.get("id"), "status": o.get("paid_status") or o.get("status") or "N/A",
                          "customer": o.get("customer") or "Walk-in",
                          "department": ", ".join(category_label(c) for c in order_categories(o)),
                          "total": n2(o.get("total")), "collected": n2(o.get("collected")),
                          "balance": n2(o.get("balance")), "items": "%g items" % total_items(o),
                          "date": fmt_date(o.get("created_at")), "_o": o})
        self.orders.set_rows(orows)
        self.items.set_rows([])
        if self.selected_attendant:
            self.orders_head.config(text="Orders by %s   -   %d order%s  .  Total: %s  .  Balance: %s" % (
                self.selected_attendant, n, "" if n == 1 else "s", money(sales), money(bal)))
            self.nb.tab(1, text="Orders by %s (%d)" % (self.selected_attendant, n))
        else:
            self.orders_head.config(text="All orders   -   %d order%s  .  Total: %s  .  Balance: %s" % (
                n, "" if n == 1 else "s", money(sales), money(bal)))
            self.nb.tab(1, text="Orders (%d)" % n)

    def _show_items(self, r):
        o = (r or {}).get("_o") or {}
        self.items.set_rows([{"item": it.get("name") or it.get("item_name"),
                              "category": category_label(item_category(it)), "qty": "x%s" % cell(it.get("qty"))}
                             for it in parse_items(o.get("items"))])

    def draw_chart(self):
        c = self.chart
        c.delete("all")
        w, h = max(_px(c.winfo_width()), 300), max(_px(c.winfo_height()), 150)
        vals = [self.monthly[m] for m in MONTHS]
        top = max(vals) or 1.0
        left, right, up, down = 64, 14, 14, 26
        pw, ph = w - left - right, h - up - down
        for i in range(5):                                   # y axis with GH₵ labels
            y = up + ph * i / 4.0
            c.create_line(left, y, w - right, y, fill="#eef2f7")
            c.create_text(left - 6, y, text="GH₵{:,.0f}".format(top * (4 - i) / 4.0), anchor="e",
                          font=("Segoe UI", 7), fill="#64748b")
        pts = []
        for i, v in enumerate(vals):
            x = left + pw * i / 11.0
            y = up + ph * (1 - v / top)
            pts.append((x, y))
            c.create_text(x, h - 10, text=MONTHS[i], font=("Segoe UI", 8), fill="#475569")
        poly = [left, up + ph] + [p for xy in pts for p in xy] + [left + pw, up + ph]
        c.create_polygon(poly, fill="#dcfce7", outline="")
        c.create_line([p for xy in pts for p in xy], fill="#28a745", width=3, smooth=True)
        for (x, y), v in zip(pts, vals):
            c.create_oval(x - 4, y - 4, x + 4, y + 4, fill="#28a745", outline="white")
            if v:
                c.create_text(x, y - 10, text="{:,.0f}".format(v), font=("Segoe UI", 7), fill="#166534")
        if not any(vals):
            c.create_text(w / 2, h / 2, text="No sales in this period", fill="#94a3b8")

    # ------------------------------------------------------------------ SMS bundle
    def load_bundle(self):
        def ok(b):
            if isinstance(b, dict):
                self.bundle = {"size": to_float(b.get("size")), "remaining": to_float(b.get("remaining"))}
            self._show_bundle()
        self.bg(lambda: self.api.get("/guest/get_remaining_bundle"), ok, msg="", err=lambda e: None)

    def _show_bundle(self):
        size, rem = self.bundle.get("size", 0), self.bundle.get("remaining", 0)
        used = max(size - rem, 0)
        pct = (used / size * 100) if size else 0
        self.bundle_lbls["size"].config(text="{:,.0f}".format(size))
        self.bundle_lbls["remaining"].config(text="{:,.0f}".format(rem))
        self.bundle_lbls["used"].config(text="{:,.0f}".format(used))
        self.used_pct.config(text="%.1f%% consumed" % pct)
        self.tiles["sms"][0].config(text="{:,.0f}".format(rem), fg="#dc2626" if rem == 0 else "#7c3aed")
        self.tiles["sms"][1].config(text="of {:,.0f} total ({:.1f}% used)".format(size, pct))
        self._pct = pct
        self.draw_bundle_bar()

    def draw_bundle_bar(self):
        pct = getattr(self, "_pct", 0)
        b = self.bar
        b.delete("all")
        w = max(_px(b.winfo_width()), 100)
        color = "#dc2626" if pct >= 90 else ("#eab308" if pct >= 60 else "#16a34a")
        b.create_rectangle(0, 0, w * min(pct, 100) / 100.0, 14, fill=color, outline="")

    def topup(self):
        def fetch():
            res = self.api.get("/guest/get_sms_bundle_packages")
            return rows(res)

        def show(pk):
            pk = pk or FALLBACK_PACKAGES
            labels = ["%s - %s SMS - %s%s [#%s]" % (
                p.get("name", ""), "{:,.0f}".format(to_float(p.get("units") or p.get("size"))),
                money(p.get("amount") if p.get("amount") is not None else p.get("price")),
                ("  (%s)" % p["badge"]) if p.get("badge") else "", p.get("id")) for p in pk]
            d = FormDialog(self, self.app, "Top Up SMS Bundle", [
                F("package", "Package", "combo", labels, required=True),
                F("payment_method", "Payment method", "combo", config.TOPUP_METHODS, default="cash")],
                ok_text="Top Up").result
            if not d:
                return
            pid = d["package"].rsplit("[#", 1)[-1].rstrip("]")
            self.bg(lambda: self.api.post("/guest/sms_bundle_topup", {"package_id": pid,
                                                                       "payment_method": d["payment_method"]}),
                    self._bundle_done("Top up"), msg="Topping up...")
        self.bg(fetch, show, msg="Loading packages...", err=lambda e: show(FALLBACK_PACKAGES))

    def _bundle_done(self, title):
        def ok(r):
            msg = (r.get("message") or r.get("error")) if isinstance(r, dict) else r
            messagebox.showinfo(title, cell(msg or "Done"))
            self.quick_code.set("")
            self.load_bundle()
        return ok

    def redeem(self):
        d = FormDialog(self, self.app, "Redeem SMS Bundle", [F("code", "Redeem code (e.g. AFG-XXXX-YYYY)",
                                                               required=True)], ok_text="Redeem").result
        if d:
            self._redeem(d["code"])

    def quick_redeem(self):
        self._redeem(self.quick_code.get())

    def _redeem(self, code):
        code = (code or "").strip()
        if not code:
            messagebox.showwarning("Warning", "Please enter a redeem code")
            return
        self.bg(lambda: self.api.post("/guest/sms_bundle_redeem", {"code": code}), self._bundle_done("Redeem"),
                msg="Redeeming...")

    # ------------------------------------------------------------------ Excel
    def export_excel(self):
        if not self.filtered:
            messagebox.showwarning("Warning", "No data to export")
            return
        path = filedialog.asksaveasfilename(defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
                                            initialfile="dashboard_report_%s.xlsx" % datetime.date.today())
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
        summary = [["SALES REPORT SUMMARY (HELD CART)"], [], ["Metric", "Value"],
                   ["Total Sales", s["sales"]], ["Total Collected", s["collected"]],
                   ["Total Balance", s["balance"]], ["Today Income", self.today_income],
                   ["Today Balance", self.today_balance], ["Total Orders", s["orders"]],
                   ["Total Items", s["items"]], ["Average Order", s["average"]],
                   ["Unique Customers", s["customers"]]]
        cats = {}
        for o in self.filtered:
            its = parse_items(o.get("items"))
            tot = sum(line_total(i) for i in its)
            for it in its:
                k = item_category(it)
                lt = line_total(it)
                share = lt / tot if tot > 0 else 1.0 / len(its)
                c = cats.setdefault(k, [category_label(k), 0, 0.0, 0.0, 0.0, 0.0])
                c[1] += 1
                c[2] += to_float(it.get("qty"))
                c[3] += lt
                c[4] += to_float(o.get("collected")) * share
                c[5] += to_float(o.get("balance")) * share
        cat_rows = [["CATEGORY BREAKDOWN"], [], ["Category", "Lines", "Quantity", "Revenue", "Collected", "Balance"]]
        for c in sorted(cats.values(), key=lambda c: -c[3]):
            cat_rows.append([c[0], c[1], c[2], round(c[3], 2), round(c[4], 2), round(c[5], 2)])
        exporters.write_xlsx(path, [("Sales Report", orders), ("Summary", summary), ("Categories", cat_rows)])
        if messagebox.askyesno("Excel", "Report exported to Excel.\nOpen it now?"):
            exporters.open_file(path)
