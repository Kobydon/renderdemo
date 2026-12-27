"""
Sales side of AssempaFie Graphics Desktop (matches the website pages):
POS / checkout (item-list, item-list-vip, checkout), held orders, payment cart,
saved carts, production department queues (view-*-order), dispatch (givers-tab),
customer shop / checkout / my orders / my payments, track order, offline sync.
"""
import os
import sys
import json
import time
import uuid
import tempfile
import datetime
import urllib.parse
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog

import config
import company
import exporters
from api_client import rows
from local_store import data_dir
from ui import (Screen, TableView, ResultView, FormDialog, DetailWindow, F, pick_file, DateEntry,
                parse_when, iso_date, show_when, toast, pick_files, item_files, set_item_files, files_text,
                FilesDialog, size_label, SearchPicker,
                open_attachment, to_float, money, cell, today, month_start, ScrollFrame)
import attach_store


def is_measurement_product(name):
    n = (name or "").upper()
    return any(p.upper() in n for p in config.MEASUREMENT_PRODUCTS)


def customer_label(c):
    return "%s %s - %s  [#%s]" % (c.get("firstname") or "", c.get("lastname") or "",
                                  c.get("phone") or "", c.get("id"))


def parse_items(v):
    if isinstance(v, list):
        return v
    if isinstance(v, str) and v.strip():
        try:
            x = json.loads(v)
            return x if isinstance(x, list) else []
        except ValueError:
            return []
    return []


def measurement_of(it):
    """Size of a cart item from either the nested or the flat format (like view-order)."""
    m = it.get("measurement") if isinstance(it.get("measurement"), dict) else {}
    w = m.get("width") if m.get("width") is not None else it.get("measurementWidth")
    h = m.get("height") if m.get("height") is not None else it.get("measurementHeight")
    unit = m.get("unit") or it.get("measurementUnit") or "inches"
    area = m.get("area") if m.get("area") is not None else it.get("measurementArea")
    if not w or not h:
        return None
    if area is None:
        area = to_float(w) * to_float(h)
    return w, h, unit, area


def size_text(it):
    m = measurement_of(it)
    return "%g x %g %s" % (to_float(m[0]), to_float(m[1]), m[2]) if m else ""


def item_status_text(item):
    """Item status, same wording as the website's Givers page (getStatusText)."""
    c = (item or {}).get("confirmed")
    if c is True:
        return "Printed"
    if c is False:
        return "Processing"
    return {"cutting": "Cutting", "delivered": "Delivered", "in_delivery": "In Delivery",
            "ready for pickup": "Ready for Pickup"}.get(c, "N/A") if isinstance(c, str) else "N/A"


def item_rows(items, raw=False):
    out = []
    for it in parse_items(items):
        m = measurement_of(it)
        area = ("%g sq %s" % (to_float(m[3]), "in" if m[2] == "inches" else "ft")) if m else ""
        checks = [k.replace("is_checked_", "").replace("is_checked", "checked")
                  for k, v in it.items() if k.startswith("is_checked") and str(v) == "yes"]
        r = {"cart_item_id": it.get("cart_item_id"), "name": it.get("name"),
             "qty": it.get("qty"), "price": it.get("price"),
             "total": to_float(it.get("price")) * to_float(it.get("qty"), 1),
             "size": size_text(it), "area": area, "description": it.get("description"),
             "family": it.get("family"), "category": it.get("category"),
             "confirmed": "Yes" if it.get("confirmed") else "",
             "checked": ", ".join(checks), "printed_by": it.get("checked_by") or "",
             "work_done_by": it.get("checked_by") or "N/A", "status": item_status_text(it),
             "attachment": files_text(it)}
        if raw:
            r["_raw"] = it
        out.append(r)
    return out


def order_details(o):
    return {"order": dict((k, v) for k, v in o.items() if k != "items"), "items": item_rows(o.get("items"))}


def print_text(text, parent=None, name="asempa_print.txt", title="Receipt", wide=False):
    """Prints a receipt / bill / ticket as a page with the company logo on top."""
    html = exporters.receipt_html(text, title=title, wide=wide, company=company.name(),
                                  tagline=config.COMPANY_TAGLINE, contact=company.contact_line())
    try:
        exporters.print_html(html, os.path.splitext(name)[0] + ".html")
    except Exception as e:
        path = os.path.join(tempfile.gettempdir(), name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        messagebox.showerror("Print", "Could not print: %s\nSaved to %s" % (e, path), parent=parent)


class TextWindow(tk.Toplevel):
    """Shows printable text (receipt, bill, job ticket) with a Print button."""

    def __init__(self, parent, title, text, fname, html=None):
        tk.Toplevel.__init__(self, parent)
        self.title(title)
        self.geometry("420x580")
        self.text = text
        self.html = html          # printed page (when given), e.g. the website-style POS receipt
        self._logo = None
        png = os.path.join(os.path.dirname(os.path.abspath(__file__)), "asempa_small.png")
        if os.path.exists(png):
            try:
                self._logo = tk.PhotoImage(file=png)
                tk.Label(self, image=self._logo, bg="white").pack(pady=(8, 0))
            except Exception:
                self._logo = None
        t = tk.Text(self, font=("Consolas", 10), wrap="none")
        t.insert("1.0", text)
        t.config(state="disabled")
        t.pack(fill="both", expand=True, padx=8, pady=8)
        b = ttk.Frame(self)
        b.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(b, text="Print", style="Accent.TButton", command=lambda: self._print(fname, title)).pack(side="left")
        ttk.Button(b, text="Close", command=self.destroy).pack(side="right")


    def _print(self, fname, title):
        if self.html:
            try:
                exporters.print_html(self.html, os.path.splitext(fname)[0] + ".html")
                return
            except Exception as e:
                messagebox.showerror("Print", "Could not print: %s" % e, parent=self)
        print_text(self.text, self, fname, title=title)


def receipt_lines(items, header):
    lines = [company.name().center(38), ""] + header + ["-" * 38]
    for c in parse_items(items):
        lines.append((c.get("name") or "")[:38])
        if size_text(c):
            lines.append("   Size: %s" % size_text(c))
        if c.get("description"):
            lines.append("   %s" % str(c.get("description"))[:35])
        q, p = to_float(c.get("qty"), 1), to_float(c.get("price"))
        lines.append("   %g x %.2f = %12.2f" % (q, p, q * p))
    lines.append("-" * 38)
    return lines


# ======================================================================
# dialogs
# ======================================================================
class MeasureDialog(simpledialog.Dialog):
    def __init__(self, parent, product_name, base_price):
        self.product_name, self.base_price = product_name, base_price
        simpledialog.Dialog.__init__(self, parent, "Size for " + product_name)

    def body(self, m):
        ttk.Label(m, text="Price: %s per square foot" % money(self.base_price)).grid(
            row=0, column=0, columnspan=2, pady=(0, 6))
        self.w_var, self.h_var, self.u_var = tk.StringVar(), tk.StringVar(), tk.StringVar(value="inches")
        ttk.Label(m, text="Width").grid(row=1, column=0, sticky="w")
        self.w_e = ttk.Entry(m, textvariable=self.w_var)
        self.w_e.grid(row=1, column=1)
        ttk.Label(m, text="Height").grid(row=2, column=0, sticky="w")
        self.h_e = ttk.Entry(m, textvariable=self.h_var)
        self.h_e.grid(row=2, column=1)
        ttk.Label(m, text="Unit").grid(row=3, column=0, sticky="w")
        # same default as the website: inches
        self.u_cb = ttk.Combobox(m, textvariable=self.u_var, values=["inches", "feet"], state="readonly")
        self.u_cb.grid(row=3, column=1)
        self.preview = ttk.Label(m, text="", font=("Segoe UI", 11, "bold"))
        self.preview.grid(row=4, column=0, columnspan=2, pady=(8, 0))
        for v in (self.w_var, self.h_var, self.u_var):
            v.trace_add("write", lambda *a: self._update_preview())
        return self.w_e

    def _calc(self):
        w, h, unit = to_float(self.w_var.get(), 0), to_float(self.h_var.get(), 0), self.u_var.get() or "inches"
        # same formula as the website (cart.service.ts / item-list-category)
        price = (w * h * self.base_price) / 144.0 if unit == "inches" else w * h * self.base_price
        return w, h, unit, price

    def _update_preview(self):
        w, h, unit, price = self._calc()
        self.preview.config(text="%g x %g %s = %s" % (w, h, unit, money(price)) if w > 0 and h > 0 else "")

    def validate(self):
        w, h, _u, _p = self._calc()
        if w <= 0 or h <= 0:
            messagebox.showwarning("Size", "Enter a width and height greater than 0", parent=self)
            return False
        return True

    def apply(self):
        self.result = self._calc()


class PayDialog(tk.Toplevel):
    """Payment window like the website's payment modal: amount, Full / Half, method,
    balance or change shown live. .result = (amount, method) or None."""

    def __init__(self, parent, title, total_due, default_full=True, method="Cash"):
        tk.Toplevel.__init__(self, parent)
        self.title(title)
        self.transient(parent.winfo_toplevel())
        self.resizable(False, False)
        self.total_due = round(to_float(total_due), 2)
        self.result = None
        b = ttk.Frame(self, padding=14)
        b.pack(fill="both", expand=True)
        ttk.Label(b, text="Amount due: " + money(self.total_due), style="Big.TLabel").pack(anchor="w")
        row = ttk.Frame(b)
        row.pack(fill="x", pady=(10, 4))
        ttk.Label(row, text="Amount paid").pack(side="left")
        self.amt = tk.StringVar(value=("%.2f" % self.total_due) if default_full else "0")
        e = ttk.Entry(row, textvariable=self.amt, width=14, font=("Segoe UI", 12))
        e.pack(side="left", padx=8)
        ttk.Button(row, text="Full", command=lambda: self.amt.set("%.2f" % self.total_due)).pack(side="left")
        ttk.Button(row, text="Half", command=lambda: self.amt.set("%.2f" % round(self.total_due / 2.0, 2))).pack(
            side="left", padx=4)
        row2 = ttk.Frame(b)
        row2.pack(fill="x", pady=4)
        ttk.Label(row2, text="Method").pack(side="left")
        self.method = tk.StringVar(value=method)
        ttk.Combobox(row2, textvariable=self.method, values=config.PAYMENT_METHODS, state="readonly",
                     width=22).pack(side="left", padx=8)
        self.info = ttk.Label(b, text="", font=("Segoe UI", 11, "bold"))
        self.info.pack(anchor="w", pady=6)
        self.amt.trace_add("write", lambda *a: self._upd())
        self._upd()
        bb = ttk.Frame(b)
        bb.pack(fill="x", pady=(8, 0))
        ttk.Button(bb, text="Confirm payment", style="Green.TButton", command=self._ok).pack(side="right")
        ttk.Button(bb, text="Cancel", command=self.destroy).pack(side="right", padx=6)
        e.focus_set()
        e.select_range(0, "end")
        self.bind("<Return>", lambda ev: self._ok())
        self.grab_set()
        self.wait_window(self)

    def _upd(self):
        a = to_float(self.amt.get(), 0)
        if a > self.total_due:
            self.info.config(text="Change: " + money(a - self.total_due), foreground="#16a34a")
        elif a < self.total_due:
            self.info.config(text="Balance left: " + money(self.total_due - a), foreground="#dc2626")
        else:
            self.info.config(text="Paid in full", foreground="#16a34a")

    def _ok(self):
        a = to_float(self.amt.get(), -1)
        if a < 0:
            messagebox.showwarning("Amount", "Enter a valid amount", parent=self)
            return
        self.result = (round(a, 2), self.method.get() or "Cash")
        self.destroy()


class ItemDetailsDialog(tk.Toplevel):
    """Description + files for an item (customer shop 'Add to cart' modal)."""

    def __init__(self, parent, name):
        tk.Toplevel.__init__(self, parent)
        self.title("Add %s" % name)
        self.transient(parent.winfo_toplevel())
        self.result = None
        self.files = []
        b = ttk.Frame(self, padding=12)
        b.pack(fill="both", expand=True)
        ttk.Label(b, text="Description / instructions").pack(anchor="w")
        self.desc = tk.Text(b, height=4, width=46, wrap="word", font=("Segoe UI", 10))
        self.desc.pack(fill="x")
        r = ttk.Frame(b)
        r.pack(fill="x", pady=8)
        ttk.Button(r, text="Attach files (PDF, images, ZIP, Word...)", command=self._pick).pack(side="left")
        self.lbl = ttk.Label(r, text="No files", foreground="#64748b")
        self.lbl.pack(side="left", padx=8)
        ttk.Button(r, text="Remove all", command=self._clear).pack(side="right")
        bb = ttk.Frame(b)
        bb.pack(fill="x")
        ttk.Button(bb, text="Add to cart", style="Accent.TButton", command=self._ok).pack(side="right")
        ttk.Button(bb, text="Cancel", command=self.destroy).pack(side="right", padx=6)
        self.grab_set()
        self.wait_window(self)

    def _pick(self):
        for f in pick_files(self, config.ATTACH_MAX_FILES - len(self.files)):
            if not any(x["name"] == f["name"] and x["size"] == f["size"] for x in self.files):
                self.files.append(f)
        self._label()

    def _label(self):
        if not self.files:
            self.lbl.config(text="No files", foreground="#64748b")
        else:
            names = ", ".join(f["name"] for f in self.files)
            self.lbl.config(text="%d file%s: %s" % (len(self.files), "" if len(self.files) == 1 else "s",
                                                    names[:60] + ("..." if len(names) > 60 else "")),
                            foreground="#16a34a")

    def _clear(self):
        self.files = []
        self._label()

    def _ok(self):
        self.result = (self.desc.get("1.0", "end").strip(), list(self.files))
        self.destroy()


# ======================================================================
# saved carts (kept on this computer, like the website's "save cart for later")
# ======================================================================
def _saved_path():
    return os.path.join(data_dir(), "saved_carts.json")


def load_saved_carts():
    try:
        with open(_saved_path(), encoding="utf-8") as fh:
            return json.load(fh)
    except (IOError, OSError, ValueError):
        return []


def store_saved_carts(lst):
    with open(_saved_path(), "w", encoding="utf-8") as fh:
        json.dump(lst, fh)


# ======================================================================
# POS
# ======================================================================
class PosScreen(Screen):
    title = "POS / Sell"

    def __init__(self, parent, app, customer_mode=False):
        Screen.__init__(self, parent, app)
        self.customer_mode = customer_mode
        self.title = "Shop" if customer_mode else "POS / Sell"
        self.all_items = []
        self.cart = []
        self.customers = []
        self.cats = []
        self.session = None
        self.hold_id = None          # when editing a held order
        self.existing_balance = 0.0
        self.payment_cart = []
        self._shown_cache = False

        top = ttk.Frame(self)
        top.pack(fill="x", pady=(0, 6))
        ttk.Label(top, text=self.title, style="Big.TLabel").pack(side="left")
        self.session_lbl = ttk.Label(top, text="")
        self.session_lbl.pack(side="left", padx=14)
        ttk.Button(top, text="Refresh", command=self.refresh).pack(side="right")
        if not customer_mode:
            ttk.Button(top, text="Sales report", command=self.sales_report).pack(side="right", padx=3)
            ttk.Button(top, text="Saved carts", command=self.saved_dialog).pack(side="right", padx=3)
            self.pc_btn = ttk.Button(top, text="Payment cart (0)", command=self.payment_cart_dialog)
            self.pc_btn.pack(side="right", padx=3)
            ttk.Button(top, text="Held orders", command=self.held_dialog).pack(side="right", padx=3)
            if self.api.is_admin():      # only admins may open or close a session
                ttk.Button(top, text="Close session", command=self.close_session).pack(side="right", padx=3)
                ttk.Button(top, text="Open session", command=self.open_session).pack(side="right", padx=3)

        paned = ttk.PanedWindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True)

        # ---- products
        left = ttk.Frame(paned)
        paned.add(left, weight=3)
        row = ttk.Frame(left)
        row.pack(fill="x", pady=(0, 4))
        ttk.Label(row, text="Category").pack(side="left")
        self.cat_var = tk.StringVar(value="All")
        self.cat_cb = ttk.Combobox(row, textvariable=self.cat_var, state="readonly", width=22)
        self.cat_cb.pack(side="left", padx=6)
        self.cat_cb.bind("<<ComboboxSelected>>", lambda e: self.filter_items())
        self.vip_var = tk.StringVar(value="normal")
        if not customer_mode:
            ttk.Radiobutton(row, text="Normal prices", value="normal", variable=self.vip_var,
                            command=self.refresh).pack(side="left", padx=(10, 2))
            ttk.Radiobutton(row, text="VIP / wholesale", value="vip", variable=self.vip_var,
                            command=self.refresh).pack(side="left")
            ttk.Label(row, text="Order #").pack(side="left", padx=(16, 2))
            self.order_e = ttk.Entry(row, width=10)
            self.order_e.pack(side="left")
            self.order_e.bind("<Return>", lambda e: self.search_order())
            ttk.Button(row, text="Load", command=self.search_order).pack(side="left", padx=2)
        # (stock left is not shown to staff at the POS)
        self.items_table = TableView(left, columns=["name", "category", "price"], height=20,
                                     on_double=lambda r: self.add_item(r))
        self.items_table.pack(fill="both", expand=True)
        ttk.Button(left, text="Add to cart  →", style="Accent.TButton",
                   command=lambda: self.add_item(self.items_table.selected())).pack(fill="x", pady=(4, 0), ipady=3)

        # ---- cart
        right = ttk.Frame(paned)
        paned.add(right, weight=2)
        self.cart_title = ttk.Label(right, text="Cart", style="Big.TLabel")
        self.cart_title.pack(anchor="w")
        self.cart_table = TableView(right, columns=["name", "qty", "price", "total", "attachment"], height=9,
                                    show_tools=False)
        self.cart_table.pack(fill="both", expand=True)
        # like the website: click the Qty (or Price) of a cart line and type - it takes effect at once
        self.cart_table.tree.bind("<ButtonRelease-1>", self._cell_click, add="+")
        self._cell_editor = None
        ttk.Label(right, text="Click a quantity%s in the cart to change it." %
                  ("" if customer_mode else " or price"), foreground="#64748b").pack(anchor="w")
        btns = ttk.Frame(right)
        btns.pack(fill="x", pady=4)
        ttk.Button(btns, text="+", width=3, command=lambda: self.change_qty(1)).pack(side="left")
        ttk.Button(btns, text="−", width=3, command=lambda: self.change_qty(-1)).pack(side="left", padx=2)
        ttk.Button(btns, text="Qty", command=self.set_qty).pack(side="left", padx=2)
        if not customer_mode:
            ttk.Button(btns, text="Price", command=self.set_price).pack(side="left", padx=2)
        ttk.Button(btns, text="Files", command=self.set_file).pack(side="left", padx=2)
        ttk.Button(btns, text="Remove", command=self.remove_line).pack(side="left", padx=2)
        ttk.Button(btns, text="Clear", command=self.clear_cart).pack(side="right")

        form = ttk.Frame(right)
        form.pack(fill="x", pady=4)
        form.columnconfigure(1, weight=1)
        form.columnconfigure(3, weight=1)
        self.disc_var = tk.StringVar(value="0")
        if not customer_mode:
            ttk.Label(form, text="Customer").grid(row=0, column=0, sticky="w")
            self.cust_var = tk.StringVar(value="Walk-in")
            # type a name or phone number: matching customers drop down below
            self.cust_cb = SearchPicker(form, self.cust_var)
            self.cust_cb.grid(row=0, column=1, columnspan=2, sticky="ew", pady=2)
            ttk.Button(form, text="New", width=5, command=self.new_customer).grid(row=0, column=3, sticky="e")
            ttk.Label(form, text="Table/Ref").grid(row=1, column=0, sticky="w")
            self.table_e = ttk.Entry(form)
            self.table_e.grid(row=1, column=1, sticky="ew", pady=2)
            ttk.Label(form, text="Discount %").grid(row=1, column=2, sticky="w", padx=(8, 0))
            self.disc_var.trace_add("write", lambda *a: self.update_totals())
            ttk.Entry(form, textvariable=self.disc_var, width=8).grid(row=1, column=3, sticky="ew", pady=2)
        # description of the selected cart item - right next to the order note, applies as you type
        ttk.Label(form, text="Description").grid(row=2, column=0, sticky="w")
        self.desc_var = tk.StringVar()
        self.desc_e = ttk.Entry(form, textvariable=self.desc_var)
        self.desc_e.grid(row=2, column=1, columnspan=3, sticky="ew", pady=2)
        self._desc_line = None
        self.desc_var.trace_add("write", lambda *a: self._desc_typed())
        self.desc_hint = ttk.Label(form, text="Select an item in the cart to describe it", foreground="#94a3b8")
        self.desc_hint.grid(row=3, column=1, columnspan=3, sticky="w")
        self.cart_table.tree.bind("<<TreeviewSelect>>", lambda e: self._desc_load(), add="+")
        ttk.Label(form, text="Note").grid(row=4, column=0, sticky="w")
        self.note_e = ttk.Entry(form)
        self.note_e.grid(row=4, column=1, columnspan=3, sticky="ew", pady=2)

        self.total_lbl = ttk.Label(right, text="Total: " + money(0), style="Big.TLabel")
        self.total_lbl.pack(anchor="e", pady=(6, 0))
        self.bal_lbl = ttk.Label(right, text="")
        self.bal_lbl.pack(anchor="e")
        act = ttk.Frame(right)
        act.pack(fill="x", pady=(6, 0))
        if customer_mode:
            ttk.Button(act, text="CHECKOUT", style="Green.TButton", command=self.customer_checkout).pack(
                fill="x", ipady=6)
        else:
            # Only "Hold / part pay" at the POS (PAY and "Add to payment cart" switched off on request;
            # the code is kept - put the two buttons back here to switch them on again).
            ttk.Button(act, text="Hold / part pay", style="Green.TButton", command=lambda: self.checkout(False)).pack(
                side="left", fill="x", expand=True, ipady=6)
            # ttk.Button(act, text="Add to payment cart", command=self.add_to_payment_cart).pack(
            #     side="left", fill="x", expand=True, padx=4, ipady=6)
            # ttk.Button(act, text="PAY", style="Green.TButton", command=lambda: self.checkout(True)).pack(
            #     side="left", fill="x", expand=True, ipady=6)

    # ---------------------------------------------------------------- data
    def refresh(self):
        api = self.api
        cm = self.customer_mode
        vip = self.vip_var.get() == "vip"
        paths = ["/guest/get_item_list", "/guest/get_category_list"]
        if not cm:
            paths += ["/guest/get_customers", "/guest/get_current_session"]

        def pick(res):
            out = []
            for p in paths:
                v = res.get(p)
                if isinstance(v, Exception) or v is None:
                    v = api.peek(p) or []
                out.append(rows(v))
            while len(out) < 4:
                out.append([])
            return out

        def fetch():
            items, cats, custs, sess = pick(api.get_many(paths))
            if vip:
                # VIP / wholesale price list: every item of each category at its wholesale price
                vp = ["/guest/get_food_vip/%s" % c.get("id") for c in cats if c.get("id") is not None]
                got = api.get_many(vp)
                items = []
                for p in vp:
                    if not isinstance(got.get(p), Exception):
                        for it in rows(got.get(p)):
                            it = dict(it)
                            it["price"] = it.get("whole_price") or it.get("price")
                            items.append(it)
            return items, cats, custs, sess

        if not self._shown_cache:
            self._shown_cache = True
            cached = dict((p, api.peek(p)) for p in paths)
            if cached.get("/guest/get_item_list"):
                self.after(0, lambda: ok(pick(cached)))

        def ok(res):
            items, cats, custs, sess = res
            self.all_items = sorted(items, key=lambda x: (x.get("name") or "").lower())
            self.cats = cats
            names = sorted(set(c.get("name") for c in cats if c.get("name")))
            self.cat_cb["values"] = ["All"] + names
            if not cm:
                self.customers = custs
                self.cust_cb["values"] = ["Walk-in"] + [customer_label(c) for c in custs]
                self.session = sess[0] if sess else None
                if not self.api.is_admin():          # POS / online users: no session line
                    self.session_lbl.config(text="")
                elif self.session:
                    self.session_lbl.config(text="Session open since %s" % show_when(self.session.get("open_date")),
                                            foreground="#16a34a")
                else:
                    self.session_lbl.config(text="No open session - open one before selling",
                                            foreground="#dc2626")
            self.filter_items()
        self.bg(fetch, ok, msg="Loading items...")

    def filter_items(self):
        cat = self.cat_var.get()
        data = [it for it in self.all_items if cat in ("", "All") or (it.get("category") or "") == cat]
        self.items_table.set_rows([dict(r, price="%.2f" % to_float(r.get("price"))) for r in data])

    def _filter_customers(self, _e):
        q = self.cust_var.get().lower()
        self.cust_cb["values"] = ["Walk-in"] + [customer_label(c) for c in self.customers
                                                if q in customer_label(c).lower()]

    # ---------------------------------------------------------------- session
    def open_session(self):
        if not self.api.is_admin():
            messagebox.showinfo("Session", "Only an admin can open a session.")
            return
        if messagebox.askyesno("Session", "Open a new session? Any open session will be ended."):
            self.bg(self.api.open_session, lambda _: self.refresh(), msg="Opening session...")

    def close_session(self):
        if not self.api.is_admin():
            messagebox.showinfo("Session", "Only an admin can close the session.")
            return
        if not self.session:
            messagebox.showinfo("Session", "No session is open.")
            return
        if messagebox.askyesno("Session", "Close the current session?"):
            sid = self.session.get("id")
            self.bg(lambda: self.api.close_session(sid), lambda _: self.refresh(), msg="Closing session...")

    # ---------------------------------------------------------------- customers
    def new_customer(self):
        d = FormDialog(self, self.app, "New customer", [
            F("firstname", "First name", required=True), F("lastname", "Last name"),
            F("phone", "Phone", required=True), F("email", "Email"),
            F("dob", "Date of birth (YYYY-MM-DD)")]).result
        if not d:
            return

        def ok(res):
            c = (res or {}).get("customer") if isinstance(res, dict) else None
            if c:
                self.customers.append(c)
                self.cust_cb["values"] = ["Walk-in"] + [customer_label(x) for x in self.customers]
                self.cust_var.set(customer_label(c))
            messagebox.showinfo("Customer", "Customer added")
        self.bg(lambda: self.api.add_customer(d["firstname"], d["lastname"], d["phone"], d["email"], d["dob"]),
                ok, msg="Saving customer...")

    def _customer_id(self):
        if self.customer_mode:
            return None
        v = self.cust_var.get()
        if "[#" not in v:
            return None
        return v.rsplit("[#", 1)[1].rstrip("]")

    # ---------------------------------------------------------------- cart
    def add_item(self, prod):
        if not prod:
            return
        q = prod.get("quantity")
        if q not in (None, "") and to_float(q, 1) <= 0:
            messagebox.showwarning("Out of stock", "%s is out of stock." % prod.get("name"))
            return
        base = to_float(prod.get("price"))
        line = {"cart_item_id": uuid.uuid4().hex, "id": prod.get("id"), "name": prod.get("name") or "",
                "qty": 1, "price": base, "description": "", "family": prod.get("family") or "",
                "category": prod.get("category") or "", "is_vip": prod.get("is_vip") or "no",
                "is_measurement_product": False, "confirmed": None, "is_checked": "no", "checked_by": ""}
        measured = is_measurement_product(line["name"])
        if measured:
            m = MeasureDialog(self, line["name"], base).result
            if not m:
                return
            w, h, unit, price = m
            line.update({"price": round(price, 2), "total": round(price, 2), "is_measurement_product": True,
                         "measurement": {"width": w, "height": h, "unit": unit, "area": w * h}})
        if self.customer_mode:
            d = ItemDetailsDialog(self, line["name"]).result
            if d is None:
                return
            line["description"] = d[0]
            set_item_files(line, d[1])
        elif not measured:
            for c in self.cart:
                if c.get("id") == line["id"] and not c.get("is_measurement_product") \
                        and to_float(c.get("price")) == base:
                    c["qty"] = int(to_float(c.get("qty"), 1)) + 1
                    self.refresh_cart()
                    return
        self.cart.append(line)
        self.refresh_cart()

    def refresh_cart(self):
        data = []
        for c in self.cart:
            data.append({"name": "%s (%s)" % (c.get("name"), size_text(c)) if size_text(c) else c.get("name"),
                         "qty": c.get("qty"), "price": "%.2f" % to_float(c.get("price")),
                         "total": "%.2f" % (to_float(c.get("price")) * to_float(c.get("qty"), 1)),
                         "attachment": files_text(c)})
        self.cart_table.set_rows(data)
        self.update_totals()
        self.cart_title.config(text="Cart" if not self.hold_id else "Editing held order #%s" % self.hold_id)

    def subtotal(self):
        return sum(to_float(c.get("price")) * to_float(c.get("qty"), 1) for c in self.cart)

    def total(self):
        d = min(max(to_float(self.disc_var.get()), 0), 100)
        return round(self.subtotal() * (1 - d / 100.0), 2)

    def update_totals(self):
        self.total_lbl.config(text="Total: " + money(self.total()))
        if self.existing_balance > 0:
            self.bal_lbl.config(text="Outstanding balance on this order: " + money(self.existing_balance),
                                foreground="#dc2626")
        else:
            self.bal_lbl.config(text="")

    def _line(self):
        sel = self.cart_table.tree.selection()
        if not sel:
            return None
        i = int(sel[0])
        return i if i < len(self.cart) else None

    # ---- type the quantity / price straight into the cart
    def _cell_click(self, e):
        tree = self.cart_table.tree
        row = tree.identify_row(e.y)
        col = tree.identify_column(e.x)
        if not row or not col:
            return
        try:
            name = tree["columns"][int(col[1:]) - 1]
        except (ValueError, IndexError):
            return
        editable = ["qty"] + ([] if self.customer_mode else ["price"])
        if name not in editable:
            return
        i = int(row)
        if i >= len(self.cart):
            return
        box = tree.bbox(row, col)
        if not box:
            return
        self._close_editor(save=True)
        x, y, w, h = box
        var = tk.StringVar(value=str(int(to_float(self.cart[i].get("qty"), 1))) if name == "qty"
                           else "%.2f" % to_float(self.cart[i].get("price")))
        ent = ttk.Entry(tree, textvariable=var, justify="right")
        ent.place(x=x, y=y, width=max(w, 60), height=h)
        ent.focus_set()
        ent.select_range(0, "end")
        self._cell_editor = (ent, var, i, name, self.cart[i].get("cart_item_id"))
        var.trace_add("write", lambda *a: self._apply_cell(live=True))
        ent.bind("<Return>", lambda ev: self._close_editor(save=True))
        ent.bind("<KP_Enter>", lambda ev: self._close_editor(save=True))
        ent.bind("<Escape>", lambda ev: self._close_editor(save=False))
        ent.bind("<FocusOut>", lambda ev: self._close_editor(save=True))

    def _apply_cell(self, live=False):
        """Put the typed value into the cart line; totals update while typing."""
        if not self._cell_editor:
            return False
        ent, var, i, name, cid = self._cell_editor
        if i >= len(self.cart) or self.cart[i].get("cart_item_id") != cid:
            return False
        text = var.get().strip()
        try:
            v = float(text)
        except ValueError:
            return False
        if name == "qty":
            if v < 1 or v != int(v):
                return False
            self.cart[i]["qty"] = int(v)
        else:
            if v < 0:
                return False
            self.cart[i]["price"] = round(v, 2)
        line = self.cart[i]
        try:
            self.cart_table.tree.set(str(i), "qty", line.get("qty"))
            self.cart_table.tree.set(str(i), "price", "%.2f" % to_float(line.get("price")))
            self.cart_table.tree.set(str(i), "total", "%.2f" % (to_float(line.get("price")) *
                                                                 to_float(line.get("qty"), 1)))
        except tk.TclError:
            pass
        self.update_totals()
        return True

    def _close_editor(self, save=True):
        if not self._cell_editor:
            return
        ent, var, i, name, cid = self._cell_editor
        ok = self._apply_cell() if save else False
        self._cell_editor = None
        if save and not ok and var.get().strip():
            messagebox.showwarning("Cart", "Quantity must be a whole number of 1 or more." if name == "qty"
                                   else "Price must be a number of 0 or more.")
        try:
            ent.destroy()
        except tk.TclError:
            pass
        self.refresh_cart()
        if i < len(self.cart):
            try:
                self.cart_table.tree.selection_set(str(i))
            except tk.TclError:
                pass

    def change_qty(self, delta):
        i = self._line()
        if i is None:
            return
        self.cart[i]["qty"] = max(1, int(to_float(self.cart[i].get("qty"), 1)) + delta)
        self.refresh_cart()
        self.cart_table.tree.selection_set(str(i))

    def set_qty(self):
        i = self._line()
        if i is None:
            return
        q = simpledialog.askinteger("Quantity", "New quantity:", parent=self, minvalue=1,
                                    initialvalue=int(to_float(self.cart[i].get("qty"), 1)))
        if q:
            self.cart[i]["qty"] = q
            self.refresh_cart()

    def set_price(self):
        i = self._line()
        if i is None:
            return
        p = simpledialog.askfloat("Price", "New unit price:", parent=self, minvalue=0,
                                  initialvalue=to_float(self.cart[i].get("price")))
        if p is not None:
            self.cart[i]["price"] = round(p, 2)
            self.refresh_cart()

    # ---- item description box (beside the order note)
    def _desc_load(self):
        i = self._line()
        self._desc_line = None
        if i is None:
            self.desc_var.set("")
            self.desc_hint.config(text="Select an item in the cart to describe it")
            return
        self.desc_var.set(self.cart[i].get("description") or "")
        self._desc_line = (i, self.cart[i].get("cart_item_id"))
        self.desc_hint.config(text="Describing: %s" % self.cart[i].get("name"))

    def _desc_typed(self):
        if not self._desc_line:
            return
        i, cid = self._desc_line
        if i < len(self.cart) and self.cart[i].get("cart_item_id") == cid:
            self.cart[i]["description"] = self.desc_var.get()

    def set_desc(self):
        i = self._line()
        if i is None:
            return
        d = simpledialog.askstring("Description", "Description / instructions:", parent=self,
                                   initialvalue=self.cart[i].get("description", ""))
        if d is not None:
            self.cart[i]["description"] = d

    def set_file(self):
        """Add / remove the files of the selected cart line (works offline too:
        the files are sent with the order when it syncs)."""
        i = self._line()
        if i is None:
            return
        line = self.cart[i]
        files = FilesDialog(self, "Files for %s" % line.get("name"), item_files(line)).result
        if files is not None:
            set_item_files(line, files)
            self.refresh_cart()
            if files:
                self.app.set_status("%d file%s attached to %s" % (len(files), "" if len(files) == 1 else "s",
                                                                  line.get("name")))

    def remove_line(self):
        i = self._line()
        if i is None:
            return
        del self.cart[i]
        self.refresh_cart()

    def clear_cart(self, ask=True):
        if ask and self.cart and not messagebox.askyesno("Clear", "Clear the cart?"):
            return
        self.cart = []
        self.hold_id = None
        self.existing_balance = 0.0
        self.disc_var.set("0")
        self.note_e.delete(0, "end")
        if not self.customer_mode:
            self.table_e.delete(0, "end")
            self.cust_var.set("Walk-in")
        self.refresh_cart()

    def _strip(self, c):
        return dict((k, v) for k, v in c.items() if not k.startswith("_"))

    # ---------------------------------------------------------------- held orders
    def search_order(self):
        oid = self.order_e.get().strip()
        if oid:
            self.load_order(oid)
            self.order_e.delete(0, "end")

    def load_order(self, hold_id):
        if self.cart and not messagebox.askyesno("Load order", "Replace the current cart with order #%s?" % hold_id):
            return

        def ok(o):
            if not isinstance(o, dict) or o.get("error"):
                messagebox.showerror("Order", (o or {}).get("error", "Order not found")
                                     if isinstance(o, dict) else "Order not found")
                return
            self.cart = []
            for it in parse_items(o.get("items")):
                it = dict(it)
                it.setdefault("cart_item_id", uuid.uuid4().hex)
                self.cart.append(it)
            self.hold_id = o.get("id")
            self.existing_balance = to_float(o.get("balance"))
            self.note_e.delete(0, "end")
            self.note_e.insert(0, o.get("note") or "")
            self.table_e.delete(0, "end")
            self.table_e.insert(0, o.get("table") or "")
            for c in self.customers:
                if str(c.get("id")) == str(o.get("customer")):
                    self.cust_var.set(customer_label(c))
            self.refresh_cart()
            if self.existing_balance > 0:
                messagebox.showinfo("Balance due", "Order #%s has an outstanding balance of %s"
                                    % (self.hold_id, money(self.existing_balance)))
        self.bg(lambda: self.api.load_held_order(hold_id), ok, msg="Loading order...")

    def held_dialog(self):
        HeldOrdersDialog(self)

    # ---------------------------------------------------------------- pay
    def checkout(self, full):
        """full=True: PAY (amount defaults to the full total). False: hold with optional part payment."""
        if not self.cart:
            messagebox.showinfo("Cart", "The cart is empty.")
            return
        used = sum(int(to_float(f.get("size"))) for c in self.cart for f in item_files(c))
        if used > config.ATTACH_MAX_ORDER_BYTES:
            messagebox.showwarning("Files", "The files of this order add up to %.0f MB.\n"
                                   "All files of one order together can be at most %d MB - "
                                   "please remove some (Files button)." %
                                   (used / 1048576.0, config.ATTACH_MAX_ORDER_BYTES // 1048576))
            return
        total = self.total()
        due = self.existing_balance if (self.hold_id and self.existing_balance > 0) else total
        d = PayDialog(self, "Payment" if full else "Hold order (optional part payment)", due, default_full=full)
        if not d.result:
            return
        paid, method = d.result
        payload = {"id": self.hold_id,
                   "cartItems": [self._strip(c) for c in self.cart],
                   "total": total, "discount": to_float(self.disc_var.get()),
                   "amount_paid": min(paid, due), "customer": self._customer_id(),
                   "note": self.note_e.get().strip(), "table": self.table_e.get().strip(),
                   "method": method}
        if self.hold_id and self.existing_balance > 0:
            payload["is_balance_payment"] = True
        cart_copy = [dict(c) for c in self.cart]
        cust = self.cust_var.get()
        cid = self._customer_id()
        cust_rec = next((c for c in self.customers if str(c.get("id")) == str(cid)), None) if cid else None
        note, disc = payload["note"], payload["discount"]

        def ok(res):
            res = res if isinstance(res, dict) else {}
            if res.get("success") is False:
                messagebox.showerror("Error", res.get("error") or "Could not save order")
                return
            self.clear_cart(ask=False)
            pend = self.app.screens.get("pending")
            if pend is not None:
                pend.refresh()
            show_receipt(self, res, cart_copy, paid, method, cust, cust_rec, note, disc)
        self.bg(lambda: self.api.hold_and_pay(payload), ok, msg="Saving order online...")

    # ---------------------------------------------------------------- payment cart
    def add_to_payment_cart(self):
        if not self.cart:
            messagebox.showinfo("Cart", "Cart is empty")
            return
        total = self.total()
        cust = self.cust_var.get()
        self.payment_cart.append({
            "id": "PC_%d_%s" % (int(time.time() * 1000), uuid.uuid4().hex[:4]),
            "customer_label": cust.split("[#")[0].strip(), "customer": self._customer_id(),
            "cartItems": [self._strip(c) for c in self.cart], "total": total, "amount": total,
            "discount": to_float(self.disc_var.get()), "note": self.note_e.get().strip(),
            "table": self.table_e.get().strip(), "items": len(self.cart)})
        self.clear_cart(ask=False)
        self.pc_btn.config(text="Payment cart (%d)" % len(self.payment_cart))
        self.app.set_status("Order added to payment cart")

    def payment_cart_dialog(self):
        PaymentCartDialog(self)

    # ---------------------------------------------------------------- saved carts
    def save_cart_for_later(self):
        if not self.cart:
            messagebox.showwarning("Saved carts", "Cart is empty")
            return
        cid = self._customer_id()
        name, phone = "Walk-in Customer", ""
        for c in self.customers:
            if str(c.get("id")) == str(cid):
                name = ("%s %s" % (c.get("firstname") or "", c.get("lastname") or "")).strip()
                phone = c.get("phone") or ""
        if not cid:
            name = simpledialog.askstring("Save cart", "Enter customer name for this saved cart:", parent=self)
            if not name or not name.strip():
                messagebox.showwarning("Saved carts", "Customer name is required to save cart")
                return
            name = name.strip()
        lst = load_saved_carts()
        lst.append({"id": uuid.uuid4().hex[:8], "customer_name": name, "customer_phone": phone,
                    "customer": cid, "items": [self._strip(c) for c in self.cart],
                    "total": self.total(), "note": self.note_e.get().strip(),
                    "table": self.table_e.get().strip(), "discount": self.disc_var.get(),
                    "saved_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")})
        store_saved_carts(lst)
        self.clear_cart(ask=False)
        messagebox.showinfo("Saved carts", "Cart saved for %s" % name)

    def retrieve_saved(self, sc):
        if self.cart and not messagebox.askyesno("Saved carts", "Replace the current cart?"):
            return False
        self.clear_cart(ask=False)
        self.cart = [dict(c) for c in sc.get("items") or []]
        self.note_e.insert(0, sc.get("note") or "")
        self.table_e.insert(0, sc.get("table") or "")
        self.disc_var.set(sc.get("discount") or "0")
        for c in self.customers:
            if str(c.get("id")) == str(sc.get("customer")):
                self.cust_var.set(customer_label(c))
        self.refresh_cart()
        return True

    def saved_dialog(self):
        SavedCartsDialog(self)

    # ---------------------------------------------------------------- customer shop checkout
    def customer_checkout(self):
        if not self.cart:
            messagebox.showinfo("Cart", "Your cart is empty")
            return
        u = self.api.user or {}
        d = FormDialog(self, self.app, "Checkout - total %s" % money(self.total()), [
            F("customerName", "Full name", default=self.api.full_name(), required=True),
            F("customerEmail", "Email", default=u.get("email") or ""),
            F("customerPhone", "Phone", default=u.get("phone") or "", required=True),
            F("orderNote", "Order note", default=self.note_e.get()),
            F("payment", "Payment", "combo", ["momo", "visa"], default="momo", required=True),
            F("momoNetwork", "MoMo network", "combo", ["mtn", "vodafone", "airtel"]),
            F("momoNumber", "MoMo number"),
            F("cardName", "Name on card"), F("cardNumber", "Card number"),
            F("cardExpiry", "Card expiry (MM/YY)"), F("cardCvv", "CVV", "password")],
            ok_text="Place order", columns=2).result
        if not d:
            return
        if d["payment"] == "momo" and not (d["momoNetwork"] and d["momoNumber"]):
            messagebox.showwarning("Checkout", "Please fill in all required fields (MoMo network and number)")
            return
        if d["payment"] == "visa" and not (d["cardNumber"] and d["cardName"] and d["cardExpiry"] and d["cardCvv"]):
            messagebox.showwarning("Checkout", "Please fill in all required fields (card details)")
            return
        total = self.total()
        payload = {"id": None, "table": "", "total": total, "amount_paid": total,
                   "cartItems": [{"id": c.get("id"), "name": c.get("name"), "price": c.get("price"),
                                  "qty": c.get("qty") or 1, "description": c.get("description") or "",
                                  "attachment": (item_files(c) or [None])[0],
                                  "attachments": item_files(c), "family": c.get("family") or "",
                                  "category": c.get("category") or "", "is_vip": c.get("is_vip") or "no",
                                  "measurement": c.get("measurement"),
                                  "is_measurement_product": c.get("is_measurement_product", False),
                                  "cart_item_id": c.get("cart_item_id")} for c in self.cart],
                   "customer": d["customerName"], "customer_email": d["customerEmail"],
                   "customer_phone": d["customerPhone"], "note": d["orderNote"],
                   "payment_method": d["payment"]}
        if d["payment"] == "momo":
            payload.update({"momo_network": d["momoNetwork"], "momo_number": d["momoNumber"]})
        else:   # like the website, only the last 4 digits and the name leave this computer
            payload.update({"card_last4": d["cardNumber"][-4:], "card_name": d["cardName"]})

        def ok(res):
            self.clear_cart(ask=False)
            oid = res.get("id") if isinstance(res, dict) else ""
            messagebox.showinfo("Order placed", "Thank you! Your order %s has been placed."
                                % (("#%s" % oid) if oid else ""))
        self.bg(lambda: self.api.post("/guest/hold_order_customer", payload), ok, msg="Placing order...")

    def reorder(self, items):
        for it in parse_items(items):
            it = dict(it)
            it["cart_item_id"] = uuid.uuid4().hex
            self.cart.append(it)
        self.refresh_cart()

    # ---------------------------------------------------------------- sales report
    def sales_report(self):
        SalesReportDialog(self)


class SalesReportDialog(tk.Toplevel):
    """The POS sales report - laid out like the website's (Sales Report section on the POS page):
    quick dates, From/To, customer search, summary cards, daily breakdown, recent orders."""

    CARD = [("Total Sales", "#27ae60"), ("Total Orders", "#3498db"), ("Average Order", "#f39c12"),
            ("Unique Customers", "#9b59b6"), ("Total Balance", "#e74c3c"), ("Total Collected", "#27ae60")]

    def __init__(self, pos):
        tk.Toplevel.__init__(self, pos)
        self.pos = pos
        self.title("Sales Report")
        self.geometry("1100x720")
        self.configure(bg="#f4f6f9")
        self.data = None
        self.orders = []
        self.cust_id = ""
        self.mode = "today"

        head = tk.Frame(self, bg="#f4f6f9")
        head.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(head, text="📊 Sales Report", bg="#f4f6f9", fg="#2c3e50", font=("Segoe UI", 15, "bold")).pack(side="left")

        # ---- quick dates
        quick = tk.Frame(self, bg="#f4f6f9")
        quick.pack(fill="x", padx=12)
        self.quick_btns = {}
        for key, label in (("today", "📅 Today"), ("yesterday", "📅 Yesterday"), ("week", "📅 This Week"),
                           ("month", "📅 This Month")):
            b = tk.Button(quick, text=label, relief="solid", bd=1, padx=10, pady=3, cursor="hand2",
                          font=("Segoe UI", 9), command=lambda k=key: self.set_filter(k))
            b.pack(side="left", padx=(0, 6))
            self.quick_btns[key] = b

        # ---- custom range + actions
        rng = tk.Frame(self, bg="#f4f6f9")
        rng.pack(fill="x", padx=12, pady=6)
        self.f = tk.StringVar(value=today())
        self.t = tk.StringVar(value=today())
        for label, var in (("From:", self.f), ("To:", self.t)):
            tk.Label(rng, text=label, bg="#f4f6f9").pack(side="left")
            DateEntry(rng, textvariable=var, width=11).pack(side="left", padx=(3, 10))
        tk.Button(rng, text="🔍 Generate Report", bg="#28a745", fg="white", relief="flat", padx=10, pady=3,
                  cursor="hand2", command=lambda: self.run(custom=True)).pack(side="left", padx=(0, 6))
        tk.Button(rng, text="🖨 Print", bg="#007bff", fg="white", relief="flat", padx=10, pady=3, cursor="hand2",
                  command=self.print_it).pack(side="left")

        # ---- customer filter
        cf = tk.Frame(self, bg="#f4f6f9")
        cf.pack(fill="x", padx=12, pady=(0, 6))
        tk.Label(cf, text="👤 Filter by Customer", bg="#f4f6f9", font=("Segoe UI", 9, "bold")).pack(side="left")
        self.cust_var = tk.StringVar()
        self.picker = SearchPicker(cf, self.cust_var)
        self.picker.pack(side="left", padx=8)
        self.picker.configure(width=320)
        self.picker["values"] = [customer_label(c) for c in pos.customers]
        self.picker.bind("<<Picked>>", lambda e: self._pick_customer())
        self.clear_btn = tk.Button(cf, text="✕ Clear", bg="#dc3545", fg="white", relief="flat", padx=8,
                                   cursor="hand2", command=self.clear_customer)
        self.filter_lbl = tk.Label(cf, text="", bg="#17a2b8", fg="white", padx=8, font=("Segoe UI", 9))

        # ---- summary cards (2 rows like the website)
        cards = tk.Frame(self, bg="#f4f6f9")
        cards.pack(fill="x", padx=12, pady=(4, 6))
        self.card_vals = {}
        for i, (label, colour) in enumerate(self.CARD):
            card = tk.Frame(cards, bg="white", highlightthickness=1, highlightbackground="#e5e7eb")
            card.grid(row=i // 4, column=i % 4, sticky="ew", padx=(0, 8), pady=(0, 8))
            tk.Frame(card, bg=colour, width=5).pack(side="left", fill="y")
            inner = tk.Frame(card, bg="white", padx=12, pady=8)
            inner.pack(side="left", fill="both", expand=True)
            tk.Label(inner, text=label, bg="white", fg="#6b7280", font=("Segoe UI", 9)).pack(anchor="w")
            v = tk.Label(inner, text="-", bg="white", font=("Segoe UI", 15, "bold"),
                         fg=colour if label in ("Total Balance", "Total Collected") else "#111827")
            v.pack(anchor="w")
            self.card_vals[label] = v
        for c in range(4):
            cards.columnconfigure(c, weight=1)

        body = ttk.PanedWindow(self, orient="vertical")
        body.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        # ---- daily breakdown
        d = ttk.Frame(body)
        body.add(d, weight=1)
        dh = tk.Frame(d)
        dh.pack(fill="x")
        tk.Label(dh, text="📅 Daily Breakdown", font=("Segoe UI", 10, "bold")).pack(side="left")
        self.daily_total = tk.Label(dh, text="", font=("Segoe UI", 10, "bold"), fg="#27ae60")
        self.daily_total.pack(side="right")
        self.daily = TableView(d, columns=["date", "orders", "total_sales", "balance", "collected"],
                               show_tools=False, height=5)
        self.daily.pack(fill="both", expand=True)
        # ---- recent orders
        o = ttk.Frame(body)
        body.add(o, weight=2)
        oh = tk.Frame(o)
        oh.pack(fill="x", pady=(6, 0))
        tk.Label(oh, text="📋 Recent Orders", font=("Segoe UI", 10, "bold")).pack(side="left")
        ttk.Button(oh, text="Print bill", command=self.print_bill).pack(side="right")
        self.table = TableView(o, columns=["order", "customer", "total", "balance", "date", "payment_status",
                                           "attendant", "status"], show_tools=False, height=10)
        self.table.pack(fill="both", expand=True)
        self.table.on_double = lambda r: self.print_bill()
        try:
            for tree in (self.daily.tree, self.table.tree):
                tree.tag_configure("total", font=("Segoe UI", 9, "bold"), background="#f8f9fa")
                tree.tag_configure("owing", foreground="#b45309")
        except tk.TclError:
            pass
        self.set_filter("today")

    # ---------------------------------------------------------------- dates / filters
    def set_filter(self, key):
        d = datetime.date.today()
        frm, to = {"today": (d, d), "yesterday": (d - datetime.timedelta(1), d - datetime.timedelta(1)),
                   "week": (d - datetime.timedelta(7), d), "month": (d - datetime.timedelta(30), d)}[key]
        self.f.set(frm.isoformat())
        self.t.set(to.isoformat())
        self.mode = key
        self.run()

    def _mark_quick(self):
        for k, b in self.quick_btns.items():
            on = (k == self.mode)
            b.configure(bg="#007bff" if on else "white", fg="white" if on else "#007bff",
                        activebackground="#0069d9" if on else "#e7f1ff")

    def _pick_customer(self):
        v = self.cust_var.get()
        if "[#" in v:
            self.cust_id = v.rsplit("[#", 1)[1].rstrip("]")
            self.filter_lbl.config(text="👤 " + v.split(" - ")[0].strip() + "  ")
            self.clear_btn.pack(side="left", padx=4)
            self.filter_lbl.pack(side="left", padx=4)
            self.run()

    def clear_customer(self):
        self.cust_id = ""
        self.cust_var.set("")
        self.clear_btn.pack_forget()
        self.filter_lbl.pack_forget()
        self.run()

    # ---------------------------------------------------------------- loading
    def run(self, custom=False):
        if custom:
            self.mode = ""
        self._mark_quick()
        d = {"date_from": self.f.get(), "date_to": self.t.get()}
        if self.cust_id:
            d["customer"] = self.cust_id

        def ok(res):
            if not isinstance(res, dict) or res.get("success") is False:
                self.show({}, (res or {}).get("message") if isinstance(res, dict) else None)
                return
            self.show(res)
        self.pos.bg(lambda: self.pos.api.post("/guest/sales_report", d), ok, msg="Loading sales report...",
                    err=lambda e: messagebox.showerror("Sales report", "Failed to get sales report:\n%s" % e, parent=self))

    def show(self, res, message=None):
        self.data = res
        orders = res.get("data") or res.get("orders") or []
        orders = sorted([o for o in orders if isinstance(o, dict)],
                        key=lambda o: parse_when(o.get("created_at") or o.get("session") or o.get("date"))
                        or datetime.datetime.min, reverse=True)
        self.orders = orders
        sm = res.get("summary") or {}
        total = to_float(sm.get("total_sales"))
        count = int(to_float(sm.get("total_orders")))
        self.totals = {
            "Total Sales": money(total), "Total Orders": str(count), "Average Order": money(sm.get("average_order")),
            "Unique Customers": str(int(to_float(sm.get("unique_customers")))),
            "Total Balance": money(sm.get("total_balance")), "Total Collected": money(sm.get("total_collected"))}
        for k, v in self.totals.items():
            self.card_vals[k].config(text=v if res else "-")

        # daily breakdown (server's, else worked out from the orders like the website does)
        daily = res.get("daily_breakdown")
        if not isinstance(daily, dict) or not daily:
            daily = {}
            for o in orders:
                dt = parse_when(o.get("created_at"))
                key = dt.date().isoformat() if dt else "Unknown"
                x = daily.setdefault(key, {"total": 0, "balance": 0, "collected": 0, "count": 0})
                x["total"] += to_float(o.get("total"))
                x["balance"] += to_float(o.get("balance"))
                x["collected"] += to_float(o.get("total")) - to_float(o.get("balance"))
                x["count"] += 1
        rows_ = []
        for day in sorted(daily.keys(), reverse=True):
            x = daily[day] if isinstance(daily[day], dict) else {"total": daily[day], "count": 1}
            rows_.append({"date": day, "orders": int(to_float(x.get("count"))), "total_sales": money(x.get("total")),
                          "balance": money(x.get("balance")), "collected": money(x.get("collected"))})
        if rows_:
            rows_.append({"date": "Total", "orders": count, "total_sales": money(total),
                          "balance": money(sm.get("total_balance")), "collected": money(sm.get("total_collected")),
                          "_tag": "total"})
        self.daily.set_rows(rows_)
        self.daily_total.config(text="Total: %s" % money(total))

        data = []
        for o in orders:
            bal = to_float(o.get("balance"))
            data.append({"order": "#%s" % o.get("id"), "customer": o.get("customer") or "Walk-in",
                         "total": money(o.get("total")), "balance": money(bal) if bal > 0 else "Paid",
                         "date": show_when(o.get("created_at")), "payment_status": o.get("paid_status") or "",
                         "attendant": o.get("waiter") or "N/A", "status": o.get("status") or "",
                         "_id": o.get("id"), "_tag": "owing" if bal > 0 else ""})
        self.table.set_rows(data)
        if message:
            messagebox.showinfo("Sales report", message, parent=self)

    # ---------------------------------------------------------------- actions
    def print_bill(self):
        r = self.table.selected()
        if not r:
            messagebox.showinfo("Print bill", "Select an order first.", parent=self)
            return
        oid = r.get("_id")

        def ok(o):
            if not isinstance(o, dict) or o.get("error"):
                messagebox.showerror("Print Error", "Order #%s could not be found" % oid, parent=self)
                return
            header = ["BILL - Order #%s" % (o.get("order_number") or o.get("id")),
                      "Date:  %s" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                      "Customer: %s" % (r.get("customer") or "Walk-in")]
            lines = receipt_lines(o.get("items"), header)
            lines += ["TOTAL:           %14.2f" % to_float(o.get("total")),
                      "Paid:            %14.2f" % (to_float(o.get("total")) - to_float(o.get("balance"))),
                      "Balance due:     %14.2f" % to_float(o.get("balance")), "", "        Thank you!"]
            TextWindow(self, "Bill", "\n".join(lines), "asempa_bill.txt")
        self.pos.bg(lambda: self.pos.api.load_held_order(oid), ok, msg="Loading order...")

    def print_it(self):
        """Printed like the website's Print button."""
        if not self.data:
            messagebox.showwarning("Print", "No report to print", parent=self)
            return
        from html import escape as esc
        tt = getattr(self, "totals", {})
        rows_html = "".join(
            "<tr><td>#%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                esc(str(o.get("id"))), esc(o.get("customer") or "Walk-in"), esc(money(o.get("total"))),
                esc((parse_when(o.get("created_at")) or datetime.datetime.now()).strftime("%d/%m/%Y")),
                esc(o.get("paid_status") or "")) for o in self.orders)
        html = """<!DOCTYPE html><html><head><meta charset="UTF-8"><title>Sales Report</title>
<style>
body { font-family: Arial, sans-serif; padding: 20px; }
.header { text-align: center; margin-bottom: 30px; }
.shop-name { font-size: 24px; font-weight: bold; color: #2c3e50; }
.report-title { font-size: 18px; margin: 10px 0; color: #555; }
.summary { display: grid; grid-template-columns: repeat(4, 1fr); gap: 15px; margin: 20px 0; }
.summary-item { padding: 15px; background: #f5f5f5; border-radius: 8px; text-align: center; }
.summary-item .label { font-size: 12px; color: #666; text-transform: uppercase; }
.summary-item .value { font-size: 22px; font-weight: bold; color: #27ae60; }
table { width: 100%%; border-collapse: collapse; margin-top: 20px; }
th, td { padding: 10px; text-align: left; border-bottom: 1px solid #ddd; }
th { background: #2c3e50; color: white; }
.footer { text-align: center; margin-top: 30px; color: #666; font-size: 12px; }
</style></head><body onload="window.print()">
<div class="header"><div class="logo">%s</div><div class="shop-name">Assempahfie Graphics</div>
<div class="report-title">Sales Report</div><p>Date Range: %s to %s</p><p>Generated: %s</p></div>
<div class="summary">
<div class="summary-item"><div class="label">Total Sales</div><div class="value">%s</div></div>
<div class="summary-item"><div class="label">Total Orders</div><div class="value">%s</div></div>
<div class="summary-item"><div class="label">Average Order</div><div class="value">%s</div></div>
<div class="summary-item"><div class="label">Unique Customers</div><div class="value">%s</div></div>
</div>
<h3>Order Details</h3>
<table><thead><tr><th>Order #</th><th>Customer</th><th>Total</th><th>Date</th><th>Status</th></tr></thead>
<tbody>%s</tbody></table>
<div class="footer"><p>Generated by %s</p><p>&copy; %d Assempahfie Graphics - All Rights Reserved</p></div>
</body></html>""" % (exporters.logo_img(alt="Asempa Graphics"), esc(self.f.get()), esc(self.t.get()),
                     datetime.datetime.now().strftime("%d/%m/%Y, %H:%M:%S"),
                     esc(tt.get("Total Sales", "")), esc(tt.get("Total Orders", "")), esc(tt.get("Average Order", "")),
                     esc(tt.get("Unique Customers", "")), rows_html, esc(self.pos.api.full_name()),
                     datetime.date.today().year)
        html = html.replace("Assempahfie Graphics", esc(company.name()))
        exporters.print_html(html, "sales_report_pos.html")


def show_receipt(parent, res, cart, tendered, method, customer, customer_rec=None, note="", discount=0):
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    header = ["Order: %s" % (res.get("order_number") or res.get("id") or ""), "Date:  %s" % now,
              "Customer: %s" % customer.split("[#")[0].strip()]
    lines = receipt_lines(cart, header)
    total = to_float(res.get("total"))
    lines += ["Subtotal:        %14s" % res.get("subtotal", ""),
              "Discount:        %14s" % res.get("discount_amount", "0.00"),
              "TOTAL:           %14.2f" % total,
              "Paid (%-8s):  %14.2f" % (method[:8], to_float(res.get("amount_paid"))),
              "Balance:         %14s" % res.get("balance", "0.00")]
    if tendered > total > 0:
        lines.append("Change:          %14.2f" % (tendered - total))
    lines += ["", "Status: %s" % (res.get("status") or ""), "", "        Thank you!"]
    # printed page: the same layout as the website's receipt
    items = parse_items(cart)
    subtotal = sum(to_float(c.get("price")) * to_float(c.get("qty"), 1) for c in items)
    disc = to_float(discount)
    total_shown = total or round(subtotal * (1 - disc / 100.0), 2)
    paid = to_float(res.get("amount_paid"))
    bal = to_float(res.get("balance")) if res.get("balance") not in (None, "") else max(total_shown - paid, 0)
    for c in items:                       # sizes shown like the website (width x height unit)
        m = measurement_of(c)
        if m and not (c.get("width") and c.get("height")):
            c.update({"width": "%g" % to_float(m[0]), "height": "%g" % to_float(m[1]), "unit": m[2]})
    api = getattr(getattr(parent, "app", None), "api", None)
    html = exporters.pos_receipt_html({
        "order_number": res.get("order_number") or res.get("id") or "N/A",
        "date": datetime.datetime.now().strftime("%d/%m/%Y, %H:%M:%S"),
        "attendant": api.full_name() if api else "",
        "customer": customer_rec, "items": items, "subtotal": subtotal, "discount": disc,
        "discount_amount": subtotal * disc / 100.0 if disc > 0 else 0, "total": total_shown,
        "amount_paid": paid, "balance": bal, "method": method, "note": note,
        "change": (tendered - total_shown) if tendered > total_shown > 0 else 0})
    TextWindow(parent, "Receipt", "\n".join(lines), "asempa_receipt.txt", html=html)


class HeldOrdersDialog(tk.Toplevel):
    def __init__(self, pos):
        tk.Toplevel.__init__(self, pos)
        self.pos = pos
        self.title("Held orders")
        self.geometry("960x520")
        bar = ttk.Frame(self, padding=6)
        bar.pack(fill="x")
        ttk.Button(bar, text="Load into cart", style="Accent.TButton", command=self.load).pack(side="left")
        ttk.Button(bar, text="Print bill", command=self.bill).pack(side="left", padx=4)
        ttk.Button(bar, text="View items", command=self.view).pack(side="left")
        ttk.Button(bar, text="Merge selected (manager)", command=self.merge).pack(side="left", padx=4)
        ttk.Button(bar, text="Refresh", command=self.refresh).pack(side="right")
        self.table = TableView(self, columns=["id", "order_number", "customer", "table", "total", "balance",
                                              "paid_status", "status", "created_at"], on_double=lambda r: self.load())
        self.table.pack(fill="both", expand=True, padx=6, pady=6)
        self.refresh()

    def refresh(self):
        self.pos.bg(self.pos.api.held_orders, self.table.set_rows, msg="Loading held orders...")

    def load(self):
        r = self.table.selected()
        if r:
            self.destroy()
            self.pos.load_order(r["id"])

    def view(self):
        r = self.table.selected()
        if r:
            DetailWindow(self, order_details(r), "Order #%s" % r["id"])

    def bill(self):
        r = self.table.selected()
        if not r:
            return

        def ok(o):
            if not isinstance(o, dict) or o.get("error"):
                messagebox.showerror("Print Error", "Order #%s could not be found" % r["id"], parent=self)
                return
            header = ["BILL - Order #%s" % (o.get("order_number") or o.get("id")),
                      "Date:  %s" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                      "Customer: %s" % (r.get("customer") or "Walk-in")]
            lines = receipt_lines(o.get("items"), header)
            lines += ["TOTAL:           %14.2f" % to_float(o.get("total")),
                      "Paid:            %14.2f" % (to_float(o.get("total")) - to_float(o.get("balance"))),
                      "Balance due:     %14.2f" % to_float(o.get("balance")), "", "        Thank you!"]
            TextWindow(self, "Bill", "\n".join(lines), "asempa_bill.txt")
        self.pos.bg(lambda: self.pos.api.load_held_order(r["id"]), ok, msg="Loading order...")

    def merge(self):
        sel = self.table.selected_all()
        if len(sel) < 2:
            messagebox.showinfo("Merge", "Select two or more orders (hold Ctrl).", parent=self)
            return
        # the website only lets a manager select orders (find_manager)
        who = simpledialog.askstring("Manager approval", "Manager username:", parent=self)
        if not who:
            return
        ids = [r["id"] for r in sel]

        def approved(_res):
            if not messagebox.askyesno("Merge", "Merge orders %s into one?" % ", ".join(map(str, ids)), parent=self):
                return

            def ok(res):
                messagebox.showinfo("Merge", (res or {}).get("message", "Merged")
                                    if isinstance(res, dict) else "Merged", parent=self)
                self.refresh()
            self.pos.bg(lambda: self.pos.api.merge_orders(ids), ok, msg="Merging...")

        def denied(_e):
            messagebox.showerror("Manager approval", "Invalid username", parent=self)
        self.pos.bg(lambda: self.pos.api.post("/user/find_manager", {"username": who}), approved,
                    msg="Checking manager...", err=denied)


class PaymentCartDialog(tk.Toplevel):
    """Several orders paid together (website 'payment cart')."""

    def __init__(self, pos):
        tk.Toplevel.__init__(self, pos)
        self.pos = pos
        self.title("Payment cart")
        self.geometry("760x420")
        bar = ttk.Frame(self, padding=6)
        bar.pack(fill="x")
        ttk.Button(bar, text="Set amount", command=self.set_amount).pack(side="left")
        ttk.Button(bar, text="Remove", command=self.remove).pack(side="left", padx=4)
        ttk.Button(bar, text="Clear all", command=self.clear).pack(side="left")
        ttk.Button(bar, text="Pay all", style="Green.TButton", command=self.pay).pack(side="right")
        self.table = TableView(self, columns=["customer_label", "items", "total", "amount", "note"],
                               show_tools=False)
        self.table.pack(fill="both", expand=True, padx=6, pady=6)
        self.sum_lbl = ttk.Label(self, text="", style="Big.TLabel")
        self.sum_lbl.pack(anchor="e", padx=8, pady=(0, 8))
        self.show()

    def show(self):
        self.table.set_rows(self.pos.payment_cart)
        self.sum_lbl.config(text="To pay: " + money(sum(to_float(o["amount"]) for o in self.pos.payment_cart)))
        self.pos.pc_btn.config(text="Payment cart (%d)" % len(self.pos.payment_cart))

    def _sel(self):
        r = self.table.selected()
        if not r:
            messagebox.showinfo("Select", "Select an order.", parent=self)
        return r

    def set_amount(self):
        r = self._sel()
        if r:
            a = simpledialog.askfloat("Amount", "Amount to pay for this order:", parent=self, minvalue=0,
                                      initialvalue=to_float(r["amount"]))
            if a is not None:
                r["amount"] = round(a, 2)
                self.show()

    def remove(self):
        r = self._sel()
        if r:
            self.pos.payment_cart.remove(r)
            self.show()

    def clear(self):
        if messagebox.askyesno("Payment cart", "Remove all orders from the payment cart?", parent=self):
            self.pos.payment_cart[:] = []
            self.show()

    def pay(self):
        orders = list(self.pos.payment_cart)
        if not orders:
            messagebox.showwarning("Payment cart", "Payment cart is empty", parent=self)
            return
        if any(to_float(o["amount"]) <= 0 for o in orders):
            messagebox.showwarning("Payment cart", "Some orders have zero amount. Please set amounts for all orders.",
                                   parent=self)
            return
        want = round(sum(to_float(o["amount"]) for o in orders), 2)
        d = PayDialog(self, "Pay %d orders" % len(orders), want).result
        if not d:
            return
        paid, method = d
        # like the website: if a different total is entered, share it out in proportion
        amounts, left = [], paid
        for i, o in enumerate(orders):
            if i == len(orders) - 1:
                amounts.append(round(left, 2))
            else:
                a = round(paid * to_float(o["amount"]) / want, 2) if want else 0
                amounts.append(a)
                left -= a
        api = self.pos.api

        def work():
            out = []
            for o, a in zip(orders, amounts):
                p = {"id": None, "cartItems": o["cartItems"], "total": o["total"], "discount": o["discount"],
                     "amount_paid": min(a, o["total"]), "customer": o["customer"], "note": o["note"],
                     "table": o["table"], "method": method}
                try:
                    out.append((o, api.hold_and_pay(p), None))
                except Exception as e:
                    out.append((o, None, str(e)))
            return out

        def ok(results):
            done = [o for o, r, e in results if not e]
            for o in done:
                if o in self.pos.payment_cart:
                    self.pos.payment_cart.remove(o)
            msg = ["%s: %s" % (o["customer_label"], ("order #%s saved" % (r or {}).get("id", "")) if not e
                               else "FAILED - " + e) for o, r, e in results]
            messagebox.showinfo("Payment cart", "\n".join(msg), parent=self)
            self.show()
        self.pos.bg(work, ok, msg="Paying %d orders..." % len(orders))


class SavedCartsDialog(tk.Toplevel):
    def __init__(self, pos):
        tk.Toplevel.__init__(self, pos)
        self.pos = pos
        self.title("Saved carts")
        self.geometry("760x420")
        bar = ttk.Frame(self, padding=6)
        bar.pack(fill="x")
        ttk.Button(bar, text="Save current cart", style="Accent.TButton", command=self.save).pack(side="left")
        ttk.Button(bar, text="Retrieve", command=self.retrieve).pack(side="left", padx=4)
        ttk.Button(bar, text="Delete", command=self.delete).pack(side="left")
        ttk.Button(bar, text="Clear all", command=self.clear).pack(side="right")
        self.table = TableView(self, columns=["customer_name", "customer_phone", "total", "saved_at", "note"],
                               on_double=lambda r: self.retrieve())
        self.table.pack(fill="both", expand=True, padx=6, pady=6)
        self.show()

    def show(self):
        lst = load_saved_carts()
        for s in lst:
            s["items_count"] = len(s.get("items") or [])
        self.table.set_rows(lst)

    def save(self):
        self.pos.save_cart_for_later()
        self.show()

    def retrieve(self):
        r = self.table.selected()
        if r and self.pos.retrieve_saved(r):
            store_saved_carts([s for s in load_saved_carts() if s.get("id") != r.get("id")])
            self.destroy()

    def delete(self):
        r = self.table.selected()
        if r and messagebox.askyesno("Saved carts", "Delete this saved cart?", parent=self):
            store_saved_carts([s for s in load_saved_carts() if s.get("id") != r.get("id")])
            self.show()

    def clear(self):
        if messagebox.askyesno("Saved carts", "Delete all saved carts?", parent=self):
            store_saved_carts([])
            self.show()


# ======================================================================
# Pending (unpaid / part paid) orders
# ======================================================================
class PendingScreen(Screen):
    title = "Pending Orders"

    def __init__(self, parent, app):
        Screen.__init__(self, parent, app)
        self.header("Unpaid / part-paid orders", buttons=[
            ("View items", self.view), ("Edit in POS", self.edit), ("Pay balance", self.pay),
            ("Refresh", self.refresh)])
        self.table = TableView(self, columns=["id", "order_number", "customer", "table", "waiter", "total",
                                              "balance", "paid_status", "status", "delivery_status", "created_at"],
                               height=22, on_double=lambda r: self.view())
        self.table.pack(fill="both", expand=True)

    def refresh(self):
        self.bg(self.api.held_orders, self.table.set_rows, msg="Loading pending orders...")

    def _sel(self):
        r = self.table.selected()
        if not r:
            messagebox.showinfo("Select", "Select an order first.")
        return r

    def view(self):
        r = self._sel()
        if r:
            DetailWindow(self, order_details(r), "Order #%s" % r["id"])

    def edit(self):
        r = self._sel()
        if r:
            pos = self.app.show_screen("pos")
            if pos is not None:
                pos.load_order(r["id"])

    def pay(self):
        o = self._sel()
        if not o:
            return
        bal = to_float(o.get("balance"))
        if bal <= 0:
            messagebox.showinfo("Paid", "This order has no balance.")
            return
        d = PayDialog(self, "Pay balance on order #%s" % o["id"], bal).result
        if not d:
            return
        payload = {"id": o["id"], "cartItems": parse_items(o.get("items")), "total": o.get("total"),
                   "amount_paid": min(d[0], bal), "is_balance_payment": True, "method": d[1],
                   "customer": None, "note": o.get("note") or "", "table": o.get("table") or ""}

        def ok(res):
            messagebox.showinfo("Saved", "Payment saved. New balance: %s" % money((res or {}).get("balance")))
            self.refresh()
        self.bg(lambda: self.api.hold_and_pay(payload), ok, msg="Saving payment...")


# ======================================================================
# Production department queue (view-order, view-dtf-order, view-label-order, view-large-format-order)
# ======================================================================
# Production departments: which order fields belong to which department
# (same field names the website pages and the backend use).
DEPARTMENTS_INFO = {
    "digital_printing": {"sticker": "Digital Department", "status": ["digital_printing_status"]},
    "large_format": {"sticker": "Large Format Department", "status": ["large_format_status", "drink_status"]},
    "dtf": {"sticker": "DTF DEPARTMENT", "status": ["dtf_status"]},
    "uvdtf": {"sticker": "UV DTF DEPARTMENT", "status": ["uvdtf_status"]},
    "label": {"sticker": "Label Department", "status": ["label_status"]},
}

PROCESSED_SHOWN = 300   # processed orders drawn at once (newest first); search covers them all
STATUS_OPTIONS = [("all", "All Orders"), ("pending", "Pending"), ("confirmed", "Confirmed"),
                  ("completed", "Completed")]


def _esc(v):
    return (str(v if v is not None else "").replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _hhmm(ts):
    try:
        return datetime.datetime.fromtimestamp(float(ts)).strftime("%d %b %H:%M")
    except (TypeError, ValueError, OSError):
        return "earlier"


def _days_ago(n):
    return (datetime.date.today() - datetime.timedelta(days=n)).isoformat()


def _qty_total(items):
    return sum(int(to_float(it.get("qty"), 0)) for it in parse_items(items))


def _vip_first(items):
    items = list(parse_items(items))
    items.sort(key=lambda it: 0 if it.get("is_vip") == "yes" else 1)
    return items


def print_sticker(order, confirmed_by, processes, department):
    """60mm x 90mm order sticker, the same layout the website prints after confirming."""
    shown = " & ".join(processes) if processes else "No processes selected"
    img = exporters.logo_img()
    logo_html = ('<div class="logo-container">%s</div>' % img) if img else ""
    n_items = len(parse_items(order.get("items")))
    html = """<html><head><meta charset="UTF-8"><title>ORDER STICKER</title><style>
@media print { @page { size: 60mm 90mm; margin: 0; } body { margin: 0; } }
html, body { margin: 0; padding: 0; }
body { font-family: Arial, Helvetica, sans-serif; padding: 2mm; width: 60mm; height: 90mm; overflow: hidden;
  box-sizing: border-box; display: flex; flex-direction: column; align-items: center;
  justify-content: center; background: white; }
.sticker-container { text-align: center; width: 100%%; max-height: 86mm; overflow: hidden; padding: 4px;
  box-sizing: border-box; border: 2px dashed #333; border-radius: 8px; background: #fafafa;
  -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.logo-container { text-align: center; margin-bottom: 5px; }
.logo { max-width: 50px; height: auto; display: inline-block; }
.dept { font-size: 8px; font-weight: bold; color: #2c3e50; margin-bottom: 3px; }
.order-number { font-size: %(numsize)dpx; font-weight: 900; color: #1a1a1a; margin: 4px 0; letter-spacing: 1px;
  background: #f0f0f0; padding: 4px 6px; border-radius: 5px; display: inline-block; max-width: 100%%;
  box-sizing: border-box; white-space: nowrap; }
.label-order { font-size: 10px; color: #666; text-transform: uppercase; letter-spacing: 1px; margin-bottom: 2px; }
.divider { border: none; border-top: 1px dashed #ccc; margin: 6px 0; }
.info-row { font-size: 9px; color: #555; margin: 2px 0; }
.info-row .label { font-weight: bold; }
.footer-text { font-size: 8px; color: #999; margin-top: 5px; border-top: 1px dotted #ddd; padding-top: 5px; }
.confirmed-by { font-size: 10px; color: #27ae60; font-weight: bold; }
.sticker-badge { background: #27ae60; color: white; font-size: 8px; padding: 2px 8px; border-radius: 10px;
  display: inline-block; margin-top: 3px; }
.process-badge { background: #3498db; color: white; font-size: %(procsize)dpx; padding: 2px 8px; border-radius: 10px;
  display: inline-block; margin-top: 3px; font-weight: bold; }
.info-row, .confirmed-by { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style></head>
<body onload="window.print();">
<div class="sticker-container">
%(logo)s
<div class="dept">%(dept)s</div>
<div class="label-order">ORDER STICKER</div>
<div class="order-number">#%(num)s</div>
<div class="divider"></div>
<div class="info-row"><span class="label">Customer:</span> %(cust)s</div>
<div class="info-row"><span class="label">Attended by:</span> %(att)s</div>
<div class="info-row"><span class="label">Items:</span> %(n)d items</div>
<div class="info-row"><span class="label">Total:</span> &#8373;%(total)s</div>
<div class="info-row"><span class="label">Date:</span> %(date)s</div>
<div class="process-badge">&#128295; %(proc)s</div>
<div class="divider"></div>
<div class="confirmed-by">&#9989; Confirmed by: %(by)s</div>
<div class="sticker-badge">CONFIRMED</div>
<div class="footer-text">%(company)s</div>
</div></body></html>""" % {
        "logo": logo_html, "dept": _esc(department),
        "num": _esc(order.get("order_number") or order.get("id")),
        "cust": _esc(order.get("customer_name") or order.get("customer") or "Walk-in"),
        "att": _esc(order.get("waiter") or "Not Assigned"), "n": n_items,
        "numsize": _num_size(order.get("order_number") or order.get("id")),
        "procsize": 9 if len(shown) <= 60 else (8 if len(shown) <= 120 else 7),
        "total": "%.2f" % to_float(order.get("total")), "date": datetime.date.today().strftime("%d/%m/%Y"),
        "proc": _esc(shown), "by": _esc(confirmed_by), "company": _esc(company.info()["sticker_line"])}
    exporters.print_html(html, "asempa_order_sticker.html")


def _num_size(num):
    """Biggest font that keeps the order number on one line of a 60mm sticker."""
    n = len(str(num or "")) + 1
    for size, most in ((32, 9), (26, 11), (21, 14), (17, 17), (14, 21)):
        if n <= most:
            return size
    return 11


def _light_path(path):
    """Job lists without the file contents (much faster); files come when opened / saved."""
    if not path or "light=1" in path:          # (the givers lists support it too now)
        return path
    return path + ("&" if "?" in path else "?") + "light=1"


class DeptQueueScreen(Screen):
    """Incoming / processed jobs for one production department
    (view-order, view-drink-order, view-dtf-order, view-label-order pages)."""

    def __init__(self, parent, app, title, incoming, processed, processes="basic", dept=None):
        Screen.__init__(self, parent, app)
        self.title = title
        self.dept = dept
        self.info = DEPARTMENTS_INFO.get(dept) or {}
        self.incoming, self.processed = _light_path(incoming), _light_path(processed)
        attach_store.set_api(self.api)          # files are fetched from the server when needed
        self.process_list = config.PRINT_PROCESSES if processes in (True, "full") else \
            (config.PRINT_PROCESSES_BASIC if processes else [])
        self.customers = {}
        self._timer = None
        self._fetching = self._shown_cache = self._done_loaded = self._bound = False
        self._fetch_done = self._done_cache_shown = False
        self._done_time = 0          # when the processed list was last downloaded
        self._done_started = 0
        self._cust_time = 0
        self._sig_in = self._sig_done = None
        self._in_all = []
        self._done_all = []
        name = self.api.full_name() if hasattr(self.api, "full_name") else ""
        bar = self.header(text="%s  [%s]" % (title, name) if name and dept else None,
                          buttons=[("Refresh", self.refresh)])
        tk.Label(bar, text="●  App synced with printer", fg="#15803d", font=("Segoe UI", 9, "bold")).pack(
            side="left", padx=(14, 0))                          # small note beside the title, out of the way

        # search + status filter (top of the website page)
        fs = ttk.Frame(self)
        fs.pack(fill="x", pady=(0, 4))
        ttk.Label(fs, text="Search by order #, attendant, customer, or item").pack(side="left")
        self.search = tk.StringVar()
        self._search_job = None
        self.search.trace_add("write", lambda *a: self._search_later())
        ttk.Entry(fs, textvariable=self.search, width=30).pack(side="left", padx=4)
        self.status_var = tk.StringVar(value=STATUS_OPTIONS[0][1])
        sc = ttk.Combobox(fs, textvariable=self.status_var, values=[l for _v, l in STATUS_OPTIONS],
                          state="readonly", width=12)
        sc.pack(side="left", padx=4)
        sc.bind("<<ComboboxSelected>>", lambda e: self._apply_filters())
        ttk.Button(fs, text="Clear", command=self._clear_filters).pack(side="left")
        self.counts = ttk.Label(fs, text="", font=("Segoe UI", 10, "bold"))
        self.counts.pack(side="right")

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True)
        self.tabs = {}
        self.bars = {}
        self.btn = {}
        in_cols = ["order", "order_number", "vip", "attendant", "customer", "items", "accepted_by", "total"]
        if dept == "label":
            in_cols.append("status")
        in_cols.append("action")
        done_cols = ["order", "date", "attendant", "customer", "items", "total", "accepted_by", "status"]
        if not dept:          # dispatch keeps its own wider view
            in_cols = done_cols = ["id", "order_number", "waiter", "customer_name", "items_count", "total",
                                   "status", "paid_status", "delivery_status", "delivered_by", "note",
                                   "created_at"]
        in_items = ["item", "vip", "description", "measurements", "area", "qty", "price", "subtotal",
                    "status", "attachment"]
        done_items = ["item", "description", "measurements", "area", "qty", "price", "subtotal",
                      "status", "checked", "printed_by", "attachment"]
        if not dept:      # Givers: same item columns as the website's givers page
            in_items = done_items = ["name", "category", "description", "size", "area", "qty", "price",
                                     "total", "work_done_by", "status", "attachment"]
        for key, label in (("in", "Incoming Orders"), ("done", "Processed Orders")):
            f = ttk.Frame(self.nb, padding=4)
            self.nb.add(f, text=label)
            if key == "done":
                fb = ttk.Frame(f)
                fb.pack(fill="x", pady=(0, 4))
                self.d_from = tk.StringVar(value=_days_ago(7) if dept else "")
                self.d_to = tk.StringVar(value=today() if dept else "")
                ttk.Label(fb, text="From").pack(side="left")
                DateEntry(fb, textvariable=self.d_from, width=11, on_change=self._filter_done).pack(
                    side="left", padx=(2, 8))
                ttk.Label(fb, text="To").pack(side="left")
                DateEntry(fb, textvariable=self.d_to, width=11, on_change=self._filter_done).pack(
                    side="left", padx=(2, 8))
                ttk.Button(fb, text="Apply", command=self._filter_done).pack(side="left")
                ttk.Button(fb, text="Clear", command=lambda: self._set_dates("", "")).pack(side="left", padx=4)
                ttk.Separator(fb, orient="vertical").pack(side="left", fill="y", padx=6)
                for txt, fr, to in (("Today", 0, 0), ("Yesterday", 1, 1), ("This Week", 7, 0),
                                    ("This Month", 30, 0)):
                    ttk.Button(fb, text=txt, command=lambda a=fr, b=to: self._set_dates(
                        _days_ago(a), _days_ago(b))).pack(side="left", padx=1)
                self.done_info = ttk.Label(fb, text="", foreground="#64748b")
                self.done_info.pack(side="right")
            b = ttk.Frame(f)
            b.pack(fill="x", pady=(0, 4))         # buttons above the tables, so they are never cut off
            self.bars[key] = b
            pw = ttk.PanedWindow(f, orient="vertical")
            pw.pack(fill="both", expand=True)
            top = ttk.Frame(pw)
            pw.add(top, weight=3)
            orders = TableView(top, columns=in_cols if key == "in" else done_cols, height=9, show_tools=False,
                               on_double=(lambda r: self.row_action(r)) if (key == "in" and dept) else None)
            orders.pack(fill="both", expand=True)
            bot = ttk.LabelFrame(pw, text="Order details", padding=4)
            pw.add(bot, weight=2)
            self.note_lbl = getattr(self, "note_lbl", {})
            note = ttk.Label(bot, text="", foreground="#856404", font=("Segoe UI", 11, "bold"), wraplength=900)
            note.pack(anchor="w")
            self.note_lbl[key] = note
            items = TableView(bot, columns=in_items if key == "in" else done_items, height=5,
                              show_tools=False, on_double=lambda r, k=key: self.view_attachment(r, k))
            items.pack(fill="both", expand=True)
            orders.on_select = lambda r, k=key: self._show_items(k, r)
            items.on_select = lambda r, k=key: self._update_buttons(k)
            self.tabs[key] = (orders, items)
            if key == "in":
                self.btn["accept"] = ttk.Button(b, text="✔ Accept Job", style="Accent.TButton", command=self.accept)
                self.btn["accept"].pack(side="left")
                self.btn["confirm"] = ttk.Button(b, text="✔ Confirm Job", style="Green.TButton",
                                                 command=self.confirm)
                self.btn["confirm"].pack(side="left", padx=4)
                self.btn["check"] = ttk.Button(b, text="Check item", command=self.check_item)
                self.btn["check"].pack(side="left", padx=4)
                self.state_lbl = ttk.Label(b, text="", foreground="#666")
                self.state_lbl.pack(side="left", padx=8)
            elif dept:
                ttk.Button(b, text="Print sticker", style="Accent.TButton",
                           command=self.print_done_sticker).pack(side="left")
                ttk.Button(b, text="Ready for Delivery", style="Green.TButton",
                           command=lambda: self.pickup(self._order("done"))).pack(side="left", padx=4)
            ttk.Button(b, text="Open job folder", command=lambda k=key: self.open_folder(k)).pack(side="right")
            ttk.Button(b, text="View files", command=lambda k=key: self.view_attachment(
                self.tabs[k][1].selected(), k)).pack(side="right", padx=(0, 4))
            ttk.Button(b, text="Print job ticket", command=lambda k=key: self.print_order(k)).pack(
                side="right", padx=4)

    # ------------------------------------------------------------ helpers
    def _my_id(self):
        return str((self.api.user or {}).get("id") or "")

    def _working(self, o):
        if not self.dept:
            return o.get("working_on")
        v = o.get("working_on_" + self.dept)
        if v is None and self.dept == "uvdtf":
            v = o.get("working_on_uv_dtf")
        return v

    def _working_id(self, o):
        return str(o.get("working_on_id_" + self.dept) or "") if self.dept else ""

    def _dept_status(self, o):
        for k in self.info.get("status", []):
            if o.get(k) is not None:
                return o.get(k)
        return None

    def status_text(self, o):
        s = self._dept_status(o)
        if s == "yes":
            return "Pending"
        if s == "no":
            return "Confirmed"
        if o.get("status") == "completed" or o.get("order_status") == "completed":
            return "Completed"
        return o.get("status") or o.get("order_status") or "Unknown"

    @staticmethod
    def _full(r):
        return r.get("_o", r) if isinstance(r, dict) else r

    def _item_rows(self, o, key):
        if not self.dept:
            return item_rows(o.get("items"), raw=True)
        out = []
        for it in _vip_first(o.get("items")):
            m = measurement_of(it)
            files = item_files(it)
            checked = it.get("is_checked") == "yes"
            r = {"item": ("✓ " if checked else "") + cell(it.get("name")),
                 "vip": "VIP" if it.get("is_vip") == "yes" else "",
                 "description": it.get("description") or "No description",
                 "measurements": ("%s × %s %s" % (m[0], m[1], m[2])) if m else "—",
                 "area": ("%.2f sq %s" % (to_float(m[3]), m[2])) if m else "",
                 "qty": it.get("qty"), "price": money(it.get("price")),
                 "subtotal": money(to_float(it.get("price")) * to_float(it.get("qty"), 0)),
                 "attachment": ("%s %s" % (files[0].get("name") or "Attachment", _size(files[0].get("size"))))
                 if len(files) == 1 else ("%d files (double-click)" % len(files) if files else "None"),
                 "cart_item_id": it.get("cart_item_id"), "_checked": checked, "_raw": it,
                 "_tag": ("vip_checked" if it.get("is_vip") == "yes" else "checked") if checked
                 else ("vip" if it.get("is_vip") == "yes" else "")}
            if key == "in" or not self.dept:
                r["status"] = ("Checked by %s" % (it.get("checked_by") or "Unknown")) if checked else "Pending"
            else:
                c = it.get("confirmed")
                r["status"] = "Finishing" if c is True else ("Processing" if c is False else "N/A")
                r["checked"] = ("Checked by %s" % (it.get("checked_by") or "Unknown")) if checked else "Pending"
                r["printed_by"] = it.get("checked_by") or "Not Printed"
            out.append(r)
        return out

    def _show_items(self, key, o):
        o = self._full(o)
        orders, items = self.tabs[key]
        items.set_rows(self._item_rows(o, key) if o else [])
        note = (o or {}).get("note")
        self.note_lbl[key].config(text=("Note: %s" % note) if note else "")
        self._update_buttons(key)

    def _update_buttons(self, key="in"):
        if key != "in" or not self.btn or not self.dept:
            return
        o = self._full(self.tabs["in"][0].selected())
        it = self.tabs["in"][1].selected()
        can_accept = bool(o) and self._working(o) == "not_started"
        can_confirm = bool(o) and self._dept_status(o) != "no" and self._working_id(o) == self._my_id()
        can_check = bool(o) and bool(it) and not it.get("_checked") and self._working(o) != "not_started"
        _ = (can_accept, can_confirm, can_check)    # buttons stay clickable; they explain when not allowed
        if not o:
            txt = ""
        elif self._dept_status(o) == "no":
            txt = "✔ Done"
        elif self._working(o) in ("not_started", None, ""):
            txt = "Click \"Accept Job\" to start this order."
        elif self._working_id(o) != self._my_id():
            txt = "Accepted by %s (only they can confirm it)" % self._working(o)
        else:
            txt = "You are working on this order: check items, then click \"Confirm Job\"."
        self.state_lbl.config(text=txt)

    # ------------------------------------------------------------ loading
    def on_show(self):
        Screen.on_show(self)
        self._schedule()

    def _schedule(self):
        if self._timer:
            self.after_cancel(self._timer)
        self._timer = self.after(config.QUEUE_REFRESH_EVERY * 1000, self._auto)

    def _auto(self):
        if self.winfo_ismapped():
            self._load_in(quiet=True)
            if self._processed_open():
                self._load_done(quiet=True)     # only every PROCESSED_REFRESH_EVERY seconds
        self._schedule()

    def _set_customers(self, custs):
        self.customers = dict((str(c.get("id")), ("%s %s" % (c.get("firstname") or "",
                                                                c.get("lastname") or "")).strip())
                              for c in rows(custs))

    def _decorate(self, key, o):
        items = parse_items(o.get("items"))
        o["customer_name"] = self.customers.get(str(o.get("customer")), o.get("customer") or "Walk-in")
        o["items_count"] = len(items)
        o["order"] = "#%s" % o.get("id")
        o["vip"] = "⭐ VIP" if any(it.get("is_vip") == "yes" for it in items) else ""
        o["attendant"] = o.get("waiter") or "N/A"
        o["customer"] = o.get("customer") or "Walk-in"
        o["items"] = items
        o["items_qty"] = _qty_total(items)
        w = self._working(o)
        o["accepted_by"] = w if w and w != "not_started" else "Not Yet Accepted"
        o["date"] = show_when(o.get("created_at"), "%d/%m/%y")          # like the website: dd/MM/yy
        o["status_text"] = self.status_text(o) if key == "in" else "Completed"
        # worked out once here, so searching and sorting stay quick with thousands of orders
        when = parse_when(o.get("created_at"))
        o["_when"] = when.strftime("%Y-%m-%d %H:%M:%S") if when else ""      # no date: sorts last
        o["_day"] = iso_date(o.get("created_at") or o.get("date"))
        o["_search"] = " ".join([str(o.get("id", "")), str(o.get("order_number") or ""), str(o.get("waiter") or ""),
                                 str(o.get("customer_name") or "")]
                                + [str(it.get("name") or it.get("item_name") or "") for it in items]).lower()
        return o

    def _put(self, key, data):
        data = [self._decorate(key, o) for o in rows(data)]
        if key == "in":     # keep the files of jobs still to print on this computer (background)
            try:            # processed jobs' files download when opened
                attach_store.save_orders_in_background(data)
            except Exception:
                pass
        if key == "in":
            data.sort(key=lambda o: 0 if o.get("vip") else 1)    # VIP orders first, like the website
            self._waiting_new = 0
            if self.dept:       # printing departments: finish the current batch first
                data = self._hold_back_new(data)
            self._in_all = data
        else:
            self._done_all = data
        self._render(key)

    # ---- current batch: finish what is loaded before new orders show -------------------
    # The orders shown in Incoming Orders are the current batch (remembered on this computer, so
    # reopening the screen keeps it). While any of them has not been accepted (attended to) or
    # confirmed, new orders stay hidden and are counted beside the totals. Once every order in the
    # batch is accepted or confirmed, the next load shows everything waiting: the new batch.
    def _batch_file(self):
        return os.path.join(data_dir(), "print_batch_%s.json" % self.dept)

    def _hold_back_new(self, data):
        try:
            with open(self._batch_file(), encoding="utf-8") as f:
                batch = set(str(i) for i in json.load(f))
        except (OSError, ValueError, TypeError):
            batch = set()
        shown = [o for o in data if str(o.get("id")) in batch]          # confirmed ones have left the list
        not_attended = [o for o in shown if (self._working(o) or "not_started") == "not_started"]
        if not_attended:
            self._waiting_new = len(data) - len(shown)
            return shown
        try:                                                            # batch done: start a new one
            with open(self._batch_file(), "w", encoding="utf-8") as f:
                json.dump([str(o.get("id")) for o in data], f)
        except OSError:
            pass
        return data

    def _matches(self, o):
        q = self.search.get().strip().lower()
        if not q:
            return True
        if "_search" in o:
            return q in o["_search"]
        if q in str(o.get("id", "")).lower() or q in str(o.get("order_number") or "").lower():
            return True
        if q in str(o.get("waiter") or "").lower() or q in str(o.get("customer_name") or "").lower():
            return True
        return any(q in str(it.get("name") or it.get("item_name") or "").lower()
                   for it in parse_items(o.get("items")))

    def _render(self, key, force=False):
        if key == "in":
            want = dict((l, v) for v, l in STATUS_OPTIONS).get(self.status_var.get(), "all")
            data = [o for o in self._in_all if self._matches(o)
                    and (want == "all" or o["status_text"].lower() == want)]
        else:
            data = [o for o in self._date_filtered(self._done_all) if self._matches(o)]
            data.sort(key=lambda o: o.get("_when") or "", reverse=True)    # newest first (text, set in _decorate)
        total = len(data)
        if key == "done" and total > PROCESSED_SHOWN:
            data = data[:PROCESSED_SHOWN]             # drawing thousands of rows froze the screen
        view = [self._view_row(key, o) for o in data]
        if force:
            setattr(self, "_sig_" + key, None)        # redraw now; the next refresh compares again
        else:
            sig = repr([(o.get("id"), o.get("status"), o.get("accepted_by"), o.get("status_text"),
                         repr(o.get("items"))[:400]) for o in data])
            if getattr(self, "_sig_" + key, None) == sig:
                return                                # nothing changed: keep the user's place
            setattr(self, "_sig_" + key, sig)
        orders, items = self.tabs[key]
        keep = orders.selected()
        orders.set_rows(view)
        self._show_items(key, None)
        if keep:
            for i, o in enumerate(orders.visible):
                if o.get("id") == keep.get("id"):
                    orders.tree.selection_set(str(i))
                    self._show_items(key, o)
                    break
        idx, label = (0, "Incoming Orders") if key == "in" else (1, "Processed Orders")
        self.nb.tab(idx, text=("%s (%d)" % (label, total)) if total == len(data) else
                    "%s (%d, newest %d shown - search to find others)" % (label, total, len(data)))
        waiting = getattr(self, "_waiting_new", 0)
        self.counts.config(text="📥 Incoming: %d    ✅ Processed: %d%s" % (
            len(self.tabs["in"][0].all_rows), len(self.tabs["done"][0].all_rows),
            "    🕒 %d new waiting (shown when the current orders are accepted or confirmed)" % waiting
            if waiting else ""))

    def _view_row(self, key, o):
        if not self.dept:
            return o
        r = dict(o)
        r["items"] = "%d items" % o["items_qty"]
        its = parse_items(o.get("items"))
        done = len([1 for it in its if it.get("is_checked") == "yes"])
        if done and key == "in":
            r["items"] += " · %d/%d checked" % (done, len(its))
        if o.get("vip"):
            r["_tag"] = "vip"
        r["customer"] = o.get("customer_name") or "Walk-in"
        r["total"] = money(o.get("total"))
        r["status"] = o["status_text"]
        if key == "in":
            r["action"] = self._action_of(o)
        r["_o"] = o
        return r

    def _action_of(self, o):
        if self._dept_status(o) == "no":
            return "✔ Done"
        if self._working(o) == "not_started" or not self._working(o):
            return "Accept"
        if self._working_id(o) == self._my_id():
            return "Confirm"
        return ""

    def row_action(self, r):
        o = self._full(r)
        a = self._action_of(o) if o else ""
        if a == "Accept":
            self.accept()
        elif a == "Confirm":
            self.confirm()

    def _date_filtered(self, data):
        f, t = self.d_from.get().strip(), self.d_to.get().strip()
        if not f and not t:
            return data
        out = []
        for o in data:
            d = o["_day"] if "_day" in o else iso_date(o.get("created_at") or o.get("date"))
            if not d:
                continue
            if (not f or d >= f) and (not t or d <= t):
                out.append(o)
        return out

    def _set_dates(self, f, t):
        self.d_from.set(f)
        self.d_to.set(t)
        self._filter_done()

    def _filter_done(self):
        self._render("done", force=True)

    def _search_later(self):
        """Filter once typing pauses (300 ms), not on every letter: redrawing both job lists on
        each key press froze the screen when many jobs were loaded."""
        try:
            if self._search_job:
                self.after_cancel(self._search_job)
            self._search_job = self.after(300, self._apply_filters)
        except tk.TclError:
            pass                    # the screen is closing

    def _apply_filters(self):
        self._search_job = None
        self._render("in", force=True)
        self._render("done", force=True)

    def _clear_filters(self):
        self.search.set("")
        self.status_var.set(STATUS_OPTIONS[0][1])
        self._apply_filters()

    def _processed_open(self):
        try:
            return self.nb.index(self.nb.select()) == 1
        except Exception:
            return False

    def on_tab(self, _e=None):
        if self._processed_open():
            self._load_done(quiet=True, force=not self._done_loaded)

    def refresh(self, quiet=False):
        """Incoming and Processed load separately, so the (very large) processed list
        never holds up incoming jobs."""
        if not self._bound:
            self._bound = True
            try:
                self.nb.bind("<<NotebookTabChanged>>", self.on_tab)
            except Exception:
                pass
        self._load_in(quiet)
        if self._processed_open() or (not quiet and self._done_loaded):
            self._load_done(quiet, force=not quiet)

    # ---------------- incoming (small, refreshed every 30 seconds)
    def _load_in(self, quiet):
        api = self.api
        if self._fetching:
            return
        if not self._shown_cache:
            self._shown_cache = True
            if not self.customers:
                self._set_customers(api.peek("/guest/get_customers") or [])
            cached = api.peek(self.incoming)
            if cached is not None:
                self._put("in", cached)
        paths = [self.incoming]
        if not self.customers or time.time() - self._cust_time > 600:
            paths.append("/guest/get_customers")
        self._fetching = True

        def ok(res):
            self._fetching = False
            if not isinstance(res.get("/guest/get_customers", None), (Exception, type(None))):
                self._set_customers(res["/guest/get_customers"])
                self._cust_time = time.time()
                if self._done_all:                      # names for the processed list too
                    self._put("done", [dict(o) for o in self._done_all])
            v = res.get(self.incoming)
            if isinstance(v, Exception):
                if not quiet:
                    messagebox.showerror("Error", str(v))
            elif v is not None:
                self._put("in", v)

        def err(e):
            self._fetching = False
            if not quiet:
                messagebox.showerror("Error", str(e))
        self.bg(lambda: api.get_many(paths), ok, msg="" if quiet else "Loading orders...", err=err)

    # ---------------- processed (large: every job ever done, with its files)
    def _load_done(self, quiet=True, force=False):
        api = self.api
        if self._fetch_done:
            return
        if not self._done_cache_shown:          # show the copy saved on this computer at once
            self._done_cache_shown = True
            try:
                data, saved = api.store.cache_get(api.store.key("GET", self.processed))
            except Exception:
                data, saved = None, None
            if data is not None:
                self._put("done", data)
                self._done_loaded = True
                self._info("Showing the copy saved at %s - updating..." % _hhmm(saved))
        if not force and time.time() - self._done_time < config.PROCESSED_REFRESH_EVERY:
            return
        self._fetch_done = True
        self._done_started = time.time()
        self._tick_done()

        def ok(v):
            self._fetch_done = False
            self._done_time = time.time()
            self._done_loaded = True
            self._put("done", v)
            self._info("Updated %s  (%d processed jobs, took %ds)" % (
                datetime.datetime.now().strftime("%H:%M"), len(rows(v)), time.time() - self._done_started))

        def err(e):
            self._fetch_done = False
            self._done_time = time.time()          # don't retry straight away
            self._info("Could not update the processed jobs: %s" % e)
            if not quiet:
                messagebox.showerror("Error", "Could not load the processed jobs:\n%s" % e)
        self.bg(lambda: api.get(self.processed), ok, msg="", err=err)

    def _tick_done(self):
        if not self._fetch_done:
            return
        secs = int(time.time() - self._done_started)
        have = " (showing the saved copy meanwhile)" if self._done_all else ""
        self._info("Loading processed jobs... %ds%s - the server sends every job ever done, "
                   "so this can take a while" % (secs, have))
        self.after(1000, self._tick_done)

    def _info(self, text):
        lbl = getattr(self, "done_info", None)
        if lbl is not None:
            try:
                lbl.config(text=text)
            except tk.TclError:
                pass

    # ------------------------------------------------------------ actions
    def _order(self, key="in"):
        r = self._full(self.tabs[key][0].selected())
        if not r:
            messagebox.showinfo("Select", "Select an order first.")
        return r

    def _done(self, msg, then=None, processed_too=False):
        def ok(res):
            if isinstance(res, dict) and (res.get("success") is False or
                                          (res.get("error") and not res.get("queued"))):
                messagebox.showerror("Error", res.get("error") or "Failed")
                return
            self.app.set_status(msg)
            if then:
                then(res)
            self._load_in(quiet=False)
            if processed_too and (self._done_loaded or self._processed_open()):
                self._load_done(quiet=True, force=True)
        return ok

    def accept(self):
        o = self._order()
        if not o:
            return
        if self.dept and self._working(o) not in ("not_started", None, ""):
            messagebox.showinfo("Accept", "Order #%s is already accepted by %s." % (o["id"], self._working(o)))
            return
        if messagebox.askyesno("Accept", "Are you sure you want to accept Order #%s?" % o["id"]):
            self.bg(lambda: self.api.put("/guest/accept_order/%s" % o["id"], {}),
                    self._done("Order #%s accepted" % o["id"]), msg="Accepting...")

    def check_item(self):
        o = self._order()
        if not o:
            return
        it = self.tabs["in"][1].selected()
        if not it or not it.get("cart_item_id"):
            messagebox.showinfo("Select", "Select an item in the lower list.")
            return
        if it.get("_checked"):
            messagebox.showinfo("Check item", "This item is already checked.")
            return
        if self.dept and self._working(o) in ("not_started", None, ""):
            messagebox.showinfo("Check item", "Only the accepted user can check items. Accept the order first.")
            return
        path = "/guest/check_order_item/%s/%s" % (o["id"], urllib.parse.quote(str(it["cart_item_id"]), safe=""))
        self.bg(lambda: self.api.put(path, {}), self._done("Item checked"), msg="Updating item...")

    def _process_dialog(self, title, ok_text, default_name="", info=None):
        fields = [F("i%d" % i, lbl, "readonly", default=val) for i, (lbl, val) in enumerate(info or [])]
        fields += [F("confirmed_by", "Enter your full name", default=default_name, required=True)]
        fields += [F("p%d" % i, p, "check") for i, p in enumerate(self.process_list)]
        d = FormDialog(self, self.app, title, fields, ok_text=ok_text,
                       columns=2 if self.process_list else 1).result
        if not d:
            return None, None
        name = (d.get("confirmed_by") or "").strip()
        if not name:
            messagebox.showwarning("Required", "Please enter your full name")
            return None, None
        return name, [p for i, p in enumerate(self.process_list) if d.get("p%d" % i)]

    def confirm(self):
        o = self._order()
        if not o:
            return
        if self.dept and self._dept_status(o) == "no":
            messagebox.showinfo("Confirm", "Order #%s is already done." % o["id"])
            return
        if self.dept and self._working_id(o) != self._my_id():
            messagebox.showinfo("Confirm", "Only the user who accepted order #%s can confirm it." % o["id"])
            return
        info = [("Order #", o["id"]), ("Customer", o.get("customer_name")), ("Total", money(o.get("total"))),
                ("Items", len(parse_items(o.get("items"))))]
        if o.get("note"):
            info.append(("Note", o["note"]))
        name, procs = self._process_dialog("Confirm Order #%s" % o["id"], "Confirm", info=info)
        if not name:
            return
        payload = {"id": o["id"], "confirmed_by": name, "process": procs}
        dept_label = self.info.get("sticker") or self.title
        self.bg(lambda: self.api.put("/guest/confirm_order", payload),
                self._done("Order #%s confirmed by %s" % (o["id"], name),
                           then=lambda res: print_sticker(o, name, procs, dept_label), processed_too=True),
                msg="Confirming...")

    def print_done_sticker(self):
        o = self._order("done")
        if not o:
            return
        name, procs = self._process_dialog("Print sticker for order #%s" % o["id"], "Print")
        if name:
            print_sticker(o, name, procs, self.info.get("sticker") or self.title)

    def pickup(self, o=None):
        o = o or self._order()
        if o and messagebox.askyesno("Ready for Delivery",
                                     "Send pick-up notification for order #%s?" % o["id"]):
            ref = urllib.parse.quote(str(o["id"]), safe="")
            def ok(res):
                if isinstance(res, dict) and (res.get("success") is False or
                                              (res.get("error") and not res.get("queued"))):
                    messagebox.showerror("Error", res.get("error") or "Failed")
                    return
                # update this order on screen - no need to download the whole processed list again
                for it in parse_items(o.get("items")):
                    it["confirmed"] = "ready for pickup"
                    it["cutting_status"] = "ready for pickup"
                o["status"] = "ready for pickup"
                self._sig_done = None
                self._render("done", force=True)
                ref_txt = o.get("order_number") or o["id"]
                if isinstance(res, dict) and res.get("queued"):
                    msg = "Order #%s marked ready - it will be sent when back online" % o["id"]
                    toast(self, "Saved offline", "Order #%s is marked ready for pickup.\n"
                          "The customer will be notified when this computer is back online." % ref_txt,
                          kind="warning")
                else:
                    r = res if isinstance(res, dict) else {}
                    parts = []
                    if r.get("email_sent"):
                        parts.append("email sent")
                    if r.get("sms_sent"):
                        parts.append("SMS sent")
                    elif r.get("sms_scheduled"):
                        when = parse_when(r.get("sms_scheduled_for"))
                        parts.append("SMS will go out at %s" % when.strftime("%H:%M") if when
                                     else "SMS will go out in 40 minutes")
                    msg = "Order #%s is ready for pickup - %s" % (
                        o["id"], ", ".join(parts) if parts else "customer has no phone or email on record")
                    if parts:
                        toast(self, "Message sent", "Order #%s is ready for pickup.\n%s." % (
                            ref_txt, "\n".join(p[:1].upper() + p[1:] for p in parts)))
                    else:
                        toast(self, "Ready for pickup", "Order #%s is ready for pickup.\n"
                              "The customer has no phone or email on record, so no message was sent."
                              % ref_txt, kind="info")
                self.app.set_status(msg)
                self._load_in(quiet=True)
            self.bg(lambda: self.api.put("/guest/cutting_order/%s" % ref, {}), ok, msg="Sending...")

    def view_attachment(self, it, key="in"):
        """Open an item's file(s) from this computer (saved in the job folder)."""
        if not it:
            messagebox.showinfo("Files", "Select an item in the lower list.")
            return
        raw = it.get("_raw") or {}
        files = item_files(raw)
        if not files:
            messagebox.showwarning("Files", "No files for this item")
            return
        order = self._full(self.tabs[key][0].selected()) or {}

        def opener(f, parent=None):
            try:
                attach_store.open_file(order, raw, files.index(f), f)
            except Exception as e:
                messagebox.showerror("Files", "Could not open %s: %s" % (f.get("name"), e), parent=parent or self)
        if len(files) == 1:
            opener(files[0])
        else:
            FilesDialog(self, "Files for %s  (order %s)" % (raw.get("name") or "item",
                                                           order.get("order_number") or order.get("id") or ""),
                        files, editable=False, opener=opener)

    def open_folder(self, key="in"):
        """Open the folder where this order's files are kept (all orders if none is selected)."""
        order = self._full(self.tabs[key][0].selected())
        try:
            if order:
                attach_store.save_order(order)
            attach_store.open_order_folder(order)
        except Exception as e:
            messagebox.showerror("Files", "Could not open the folder: %s" % e)

    def print_order(self, key):
        o = self._order(key)
        if not o:
            return
        header = ["JOB TICKET - %s" % self.title, "Order: %s" % (o.get("order_number") or o.get("id")),
                  "Customer: %s" % o.get("customer_name"), "Attendant: %s" % (o.get("waiter") or ""),
                  "Date: %s" % show_when(o.get("created_at"))]
        lines = receipt_lines(o.get("items"), header)
        lines += ["TOTAL:           %14.2f" % to_float(o.get("total")),
                  "Note: %s" % (o.get("note") or ""), "Status: %s" % (o.get("status") or "")]
        TextWindow(self, "Job ticket", "\n".join(lines), "asempa_job_ticket.txt")


def _size(n):
    n = to_float(n, 0)
    if not n:
        return ""
    if n < 1024:
        return "(%d B)" % n
    if n < 1024 * 1024:
        return "(%.1f KB)" % (n / 1024.0)
    return "(%.1f MB)" % (n / 1048576.0)


# ======================================================================
# Dispatch / givers (givers-tab)
# ======================================================================
class DispatchScreen(DeptQueueScreen):
    def __init__(self, parent, app):
        DeptQueueScreen.__init__(self, parent, app, "Dispatch & Delivery",
                                 "/guest/get_helding_orders_givers",
                                 "/guest/get_helding_orders_givers_processed", processes=None)
        b = self.bars["in"]
        for w in b.winfo_children():
            w.destroy()
        ttk.Label(b, text="Scan / type order ID").pack(side="left")
        self.scan = ttk.Entry(b, width=14, font=("Segoe UI", 11))
        self.scan.pack(side="left", padx=4)
        self.scan.bind("<Return>", lambda e: self.find_order())
        ttk.Button(b, text="Find", command=self.find_order).pack(side="left")
        ttk.Button(b, text="Assign delivery", style="Accent.TButton", command=self.assign).pack(side="left", padx=(16, 4))
        ttk.Button(b, text="Mark delivered", style="Green.TButton", command=self.delivered).pack(side="left", padx=4)
        ttk.Button(b, text="Notify customer for pick-up", command=self.pickup).pack(side="left", padx=4)
        ttk.Button(b, text="Open job folder", command=lambda: self.open_folder("in")).pack(side="right")
        ttk.Button(b, text="View files", command=lambda: self.view_attachment(
            self.tabs["in"][1].selected(), "in")).pack(side="right", padx=(0, 4))
        ttk.Button(b, text="Print job ticket", command=lambda: self.print_order("in")).pack(side="right", padx=4)
        try:
            self.scan.focus_set()
        except Exception:
            pass

    @staticmethod
    def _match(o, ref):
        ref = str(ref).strip().lower()
        return str(o.get("id", "")).lower() == ref or str(o.get("order_number", "")).lower() == ref

    def find_order(self):
        ref = self.scan.get().strip()
        self.scan.delete(0, "end")
        if not ref:
            messagebox.showwarning("Find", "Please enter an Order ID")
            return
        for key in ("in", "done"):
            orders = self.tabs[key][0]
            for i, o in enumerate(orders.visible):
                if self._match(o, ref):
                    self.nb.select(0 if key == "in" else 1)
                    orders.tree.selection_set(str(i))
                    self.tabs[key][1].set_rows(item_rows(o.get("items"), raw=True))
                    self.assign(o)
                    return

        def ok(o):
            if not isinstance(o, dict) or o.get("error") or not o.get("id"):
                messagebox.showerror("Find", "Order %s not found" % ref)
                return
            o["customer_name"] = self.customers.get(str(o.get("customer")), o.get("customer") or "Walk-in")
            self.assign(o)
        self.bg(lambda: self.api.get("/guest/load_held_order_giver/%s" % urllib.parse.quote(ref, safe="")),
                ok, msg="Looking up order...")

    def assign(self, o=None):
        o = o or self._order()
        if not o:
            return
        d = FormDialog(self, self.app, "Delivery for order #%s" % o["id"], [
            F("delivered_by", "Delivered by (optional)", default=o.get("delivered_by") or ""),
            F("contact", "Contact (optional)", default=o.get("delivery_contact") or ""),
            F("address", "Address", default=o.get("delivery_address") or ""),
            F("note", "Note", default=o.get("delivery_note") or ""),
            F("status", "Status", "combo", ["in_delivery", "delivered"], default="in_delivery")]).result
        if not d:
            return
        d["id"] = o["id"]
        for k in ("delivered_by", "contact", "address", "note"):     # blank is fine: the server accepts ""
            d[k] = (d.get(k) or "").strip()
        self.bg(lambda: self.api.post("/guest/update_delivery_status", d),
                self._done("Delivery updated"), msg="Saving delivery...")

    def delivered(self):
        o = self._order()
        if not o or not messagebox.askyesno("Delivered", "Mark order #%s as delivered?" % o["id"]):
            return
        d = {"id": o["id"], "delivered_by": o.get("delivered_by") or "",
             "contact": o.get("delivery_contact") or "", "address": o.get("delivery_address") or "",
             "note": o.get("delivery_note") or "", "status": "delivered"}
        self.bg(lambda: self.api.post("/guest/update_delivery_status", d),
                self._done("Order #%s delivered" % o["id"]), msg="Saving...")


# ======================================================================
# Customer self-service (my-orders, my-payments) + tracking
# ======================================================================
class OrdersListScreen(Screen):
    """My Orders / My Payments with the website's filters."""

    def __init__(self, parent, app, title, path, columns=None, kind="orders"):
        Screen.__init__(self, parent, app)
        self.title, self.path, self.kind = title, path, kind
        self.data = []
        btns = [("View details", self.view), ("Refresh", self.refresh)]
        if kind == "orders":
            btns = [("Track", self.track), ("Re-order", self.reorder)] + btns
        self.header(buttons=btns)
        fb = ttk.Frame(self)
        fb.pack(fill="x", pady=(0, 6))
        self.status = tk.StringVar(value="all")
        ttk.Label(fb, text="Status").pack(side="left")
        st = ["all", "processing", "confirmed", "completed"] if kind == "orders" else \
            ["all", "completed", "pending", "processing"]
        cb = ttk.Combobox(fb, textvariable=self.status, values=st, state="readonly", width=12)
        cb.pack(side="left", padx=(2, 10))
        cb.bind("<<ComboboxSelected>>", lambda e: self.apply())
        self.type = tk.StringVar(value="all")
        if kind == "orders":
            ttk.Label(fb, text="Type").pack(side="left")
            tb = ttk.Combobox(fb, textvariable=self.type, state="readonly", width=16,
                              values=["all", "dtf", "digital_printing", "large_format", "label"])
            tb.pack(side="left", padx=(2, 10))
            tb.bind("<<ComboboxSelected>>", lambda e: self.apply())
        else:
            self.pstatus = tk.StringVar(value="all")
            ttk.Label(fb, text="Payment").pack(side="left")
            pb = ttk.Combobox(fb, textvariable=self.pstatus, state="readonly", width=12,
                              values=["all", "completed", "pending", "failed"])
            pb.pack(side="left", padx=(2, 10))
            pb.bind("<<ComboboxSelected>>", lambda e: self.apply())
        self.f, self.t = tk.StringVar(), tk.StringVar()
        ttk.Label(fb, text="From").pack(side="left")
        ttk.Entry(fb, textvariable=self.f, width=11).pack(side="left", padx=(2, 6))
        ttk.Label(fb, text="To").pack(side="left")
        ttk.Entry(fb, textvariable=self.t, width=11).pack(side="left", padx=(2, 6))
        for label, days in (("Today", 0), ("7 days", 6), ("30 days", 29)):
            ttk.Button(fb, text=label, command=lambda d=days: self._preset(d)).pack(side="left", padx=1)
        ttk.Button(fb, text="Apply", command=self.apply).pack(side="left", padx=4)
        ttk.Button(fb, text="Clear", command=self._clear).pack(side="left")
        self.table = TableView(self, columns=columns, height=20, on_double=lambda r: self.view())
        self.table.pack(fill="both", expand=True)

    def _preset(self, days):
        self.t.set(today())
        self.f.set((datetime.date.today() - datetime.timedelta(days=days)).isoformat())
        self.apply()

    def _clear(self):
        self.f.set("")
        self.t.set("")
        self.status.set("all")
        self.type.set("all")
        if self.kind != "orders":
            self.pstatus.set("all")
        self.apply()

    def refresh(self):
        def ok(data):
            self.data = data
            self.apply()
        self.bg(lambda: rows(self.api.get(self.path)), ok, msg="Loading...")

    def apply(self):
        out = []
        st, f, t = self.status.get(), self.f.get().strip(), self.t.get().strip()
        for r in self.data:
            text = " ".join(cell(r.get(k)) for k in ("status", "paid_status", "delivery_status")).lower()
            if st != "all" and st not in text:
                continue
            if self.kind == "orders" and self.type.get() != "all":
                fams = " ".join(cell(i.get("family")) for i in parse_items(r.get("items")))
                if self.type.get() not in fams:
                    continue
            if self.kind != "orders" and self.pstatus.get() != "all" and \
                    self.pstatus.get() not in cell(r.get("payment_status") or r.get("paid_status")).lower():
                continue
            d = iso_date(r.get("created_at") or r.get("date") or r.get("payment_date"))
            if (f and d < f) or (t and d > t):
                continue
            out.append(r)
        self.table.set_rows(out)

    def view(self):
        r = self.table.selected()
        if r:
            data = dict(r)
            if "items" in data:
                data["items"] = item_rows(data["items"])
            DetailWindow(self, data, "Order #%s" % r.get("id", ""))

    def track(self):
        r = self.table.selected()
        if r:
            t = self.app.show_screen("track")
            if t is not None:
                t.e.delete(0, "end")
                t.e.insert(0, str(r.get("id")))
                t.track()

    def reorder(self):
        r = self.table.selected()
        if r:
            shop = self.app.show_screen("shop")
            if shop is not None:
                shop.reorder(r.get("items"))
                messagebox.showinfo("Re-order", "Items added to your cart.")


TRACK_STEPS = [
    ("Processing", "Your order has been received and is being processed."),
    ("Printed", "Your order has been confirmed and sent for production."),
    ("Cutting", "Your graphics are being cut and prepared."),
    ("In Delivery", "Your order is on its way."),
    ("Ready for Pickup", "Your order is ready for collection."),
    ("Delivered", "Your order has been successfully completed."),
]
TRACK_COLOURS = {   # status -> (background, text) like the website's badges
    "processing": ("#fef3c7", "#92400e"), "printed": ("#dbeafe", "#1e40af"), "cutting": ("#ede9fe", "#5b21b6"),
    "in delivery": ("#e0f2fe", "#075985"), "ready for pickup": ("#dcfce7", "#166534"),
    "delivered": ("#d1fae5", "#065f46"), "in progress": ("#fef3c7", "#92400e"), "paid": ("#d1fae5", "#065f46"),
    "partially paid": ("#fef3c7", "#92400e"), "payment pending": ("#fee2e2", "#991b1b")}


def track_status(item):
    c = item.get("confirmed")
    return {True: "Printed", False: "Processing", "cutting": "Cutting", "delivered": "Delivered",
            "in_delivery": "In Delivery", "ready for pickup": "Ready for Pickup"}.get(c, "Processing") \
        if not isinstance(c, (list, dict)) else "Processing"


class TrackOrderScreen(Screen):
    """Order tracking - laid out like the website's tracking page."""
    title = "Track Order"
    BG = "#f4f6fb"

    def __init__(self, parent, app):
        Screen.__init__(self, parent, app)
        self.header()
        self.sf = ScrollFrame(self)
        self.sf.pack(fill="both", expand=True)
        try:
            self.sf.canvas.configure(bg=self.BG)
        except tk.TclError:
            pass
        self.page = tk.Frame(self.sf.inner, bg=self.BG)
        self.page.pack(fill="both", expand=True)
        self._search_section()
        self.results = tk.Frame(self.page, bg=self.BG)
        self.results.pack(fill="x", padx=24, pady=(0, 20))

    def refresh(self):
        pass

    # ---------------------------------------------------------------- building blocks
    def _card(self, parent, pady=(0, 14)):
        c = tk.Frame(parent, bg="white", highlightthickness=1, highlightbackground="#e5e7eb", padx=18, pady=14)
        c.pack(fill="x", pady=pady)
        return c

    def _badge(self, parent, text, **pack):
        bg, fg = TRACK_COLOURS.get(text.lower(), ("#f1f5f9", "#334155"))
        lb = tk.Label(parent, text="● " + text, bg=bg, fg=fg, font=("Segoe UI", 10, "bold"), padx=10, pady=4)
        lb.pack(**pack)
        return lb

    def _small(self, parent, text, **pack):
        lb = tk.Label(parent, text=text, bg=parent.cget("bg"), fg="#94a3b8", font=("Segoe UI", 8, "bold"))
        lb.pack(**pack)
        return lb

    def _search_section(self):
        c = self._card(self.page, pady=(16, 14))
        c.pack_configure(padx=24)
        tk.Label(c, text="ORDER TRACKING PORTAL", bg="white", fg="#2563eb", font=("Segoe UI", 9, "bold")).pack()
        tk.Label(c, text="Where Is Your Order?", bg="white", fg="#0f172a", font=("Segoe UI", 20, "bold")).pack()
        tk.Label(c, text="Enter the Order ID below to view the order status, production progress and payment "
                         "information.", bg="white", fg="#64748b", font=("Segoe UI", 10)).pack(pady=(2, 10))
        row = tk.Frame(c, bg="white")
        row.pack()
        tk.Label(row, text="#", bg="white", fg="#94a3b8", font=("Segoe UI", 14, "bold")).pack(side="left")
        self.e = ttk.Entry(row, width=28, font=("Segoe UI", 12))
        self.e.pack(side="left", padx=6, ipady=3)
        self.e.bind("<Return>", lambda e: self.track())
        tk.Button(row, text="Track My Order  →", bg="#2563eb", fg="white", activebackground="#1d4ed8",
                  activeforeground="white", relief="flat", padx=14, pady=4, cursor="hand2",
                  font=("Segoe UI", 10, "bold"), command=self.track).pack(side="left")
        tk.Label(c, text="ⓘ  The Order ID is on the order receipt.", bg="white", fg="#94a3b8",
                 font=("Segoe UI", 9)).pack(pady=(6, 0))
        self.msg = tk.Label(c, text="", bg="white", fg="#b91c1c", font=("Segoe UI", 10))
        self.msg.pack(pady=(6, 0))

    # ---------------------------------------------------------------- tracking
    def track(self):
        oid = self.e.get().strip()
        if not oid:
            self.msg.config(text="Please enter the Order ID.", fg="#b91c1c")
            return
        self.msg.config(text="Retrieving the order information...", fg="#64748b")
        for w in self.results.winfo_children():
            w.destroy()

        def ok(res):
            if not isinstance(res, dict) or res.get("error") or not res.get("id"):
                self.msg.config(text="Unable to find this order. Please check the Order ID and try again." +
                                ("\n%s" % res.get("error") if isinstance(res, dict) and res.get("error") else ""),
                                fg="#b91c1c")
                return
            self.msg.config(text="")
            self.show(res)

        def err(e):
            self.msg.config(text="Unable to find this order. Please check the Order ID and try again.\n%s" % e,
                            fg="#b91c1c")
        self.bg(lambda: self.api.get("/guest/track_order/%s" % urllib.parse.quote(oid, safe=""), auth=False),
                ok, msg="Tracking order...", err=err)

    def reset(self):
        self.e.delete(0, "end")
        self.msg.config(text="")
        for w in self.results.winfo_children():
            w.destroy()
        self.e.focus_set()

    @staticmethod
    def overall(items):
        if not items:
            return "Processing"
        st = [track_status(i) for i in items]
        for s in ("Delivered", "Ready for Pickup", "In Delivery", "Cutting", "Printed", "Processing"):
            if all(x == s for x in st):
                return s
        return "In Progress"

    @staticmethod
    def progress(items):
        if not items:
            return 0
        labels = [s[0] for s in TRACK_STEPS]
        total = sum(labels.index(track_status(i)) + 1 for i in items)
        return int(round(total * 100.0 / (len(items) * len(TRACK_STEPS))))

    def show(self, order):
        items = order.get("items") if isinstance(order.get("items"), list) else parse_items(order.get("items"))
        items = [i for i in items if isinstance(i, dict)]
        when = parse_when(order.get("created_at"))
        date_txt = when.strftime("%d %B %Y") if when else "Date unavailable"
        R = self.results

        # ---- overview
        c = self._card(R)
        top = tk.Frame(c, bg="white")
        top.pack(fill="x")
        left = tk.Frame(top, bg="white")
        left.pack(side="left")
        self._small(left, "ORDER REFERENCE", anchor="w")
        tk.Label(left, text="#AFG-%s" % order.get("id"), bg="white", fg="#0f172a",
                 font=("Segoe UI", 18, "bold")).pack(anchor="w")
        tk.Label(left, text="Placed on %s" % date_txt, bg="white", fg="#64748b").pack(anchor="w")
        right = tk.Frame(top, bg="white")
        right.pack(side="right")
        self._small(right, "CURRENT STATUS", anchor="e")
        self._badge(right, self.overall(items), anchor="e")
        ttk.Separator(c).pack(fill="x", pady=10)
        ph = tk.Frame(c, bg="white")
        ph.pack(fill="x")
        tk.Label(ph, text="Order Progress", bg="white", font=("Segoe UI", 11, "bold")).pack(side="left")
        pct = self.progress(items)
        tk.Label(ph, text="%d%%" % pct, bg="white", fg="#2563eb", font=("Segoe UI", 12, "bold")).pack(side="right")
        tk.Label(c, text="The order is moving through the production process.", bg="white", fg="#64748b").pack(anchor="w")
        bar = ttk.Progressbar(c, maximum=100, value=pct)
        bar.pack(fill="x", pady=(6, 2))
        foot = tk.Frame(c, bg="white")
        foot.pack(fill="x")
        tk.Label(foot, text="Order Received", bg="white", fg="#94a3b8", font=("Segoe UI", 8)).pack(side="left")
        tk.Label(foot, text="Completion", bg="white", fg="#94a3b8", font=("Segoe UI", 8)).pack(side="right")

        # ---- items
        head = tk.Frame(R, bg=self.BG)
        head.pack(fill="x", pady=(4, 6))
        hl = tk.Frame(head, bg=self.BG)
        hl.pack(side="left")
        self._small(hl, "PRODUCTION UPDATES", anchor="w")
        tk.Label(hl, text="Order Journey", bg=self.BG, font=("Segoe UI", 13, "bold")).pack(anchor="w")
        tk.Label(head, text="%d Item(s)" % len(items), bg="#e0e7ff", fg="#3730a3", padx=10, pady=3,
                 font=("Segoe UI", 9, "bold")).pack(side="right")
        labels = [s[0] for s in TRACK_STEPS]
        for n, it in enumerate(items, 1):
            st = track_status(it)
            idx = labels.index(st)
            ic = self._card(R, pady=(0, 10))
            ih = tk.Frame(ic, bg="white")
            ih.pack(fill="x")
            tk.Label(ih, text=str(n), bg="#1e3a8a", fg="white", width=3, font=("Segoe UI", 11, "bold")).pack(
                side="left", anchor="n", padx=(0, 10))
            det = tk.Frame(ih, bg="white")
            det.pack(side="left", fill="x", expand=True)
            name = it.get("name") or it.get("product_name") or it.get("product") or it.get("title") or \
                "Custom Graphics Product"
            tk.Label(det, text=name, bg="white", font=("Segoe UI", 11, "bold")).pack(anchor="w")
            tk.Label(det, text=it.get("description") or "No additional description provided.", bg="white",
                     fg="#64748b", wraplength=600, justify="left").pack(anchor="w")
            tk.Label(det, text="Quantity: %s" % (int(to_float(it.get("quantity") or it.get("qty"), 1)) or 1),
                     bg="white", fg="#334155").pack(anchor="w")
            self._badge(ih, st, side="right", anchor="n")
            # timeline (6 steps across)
            tl = tk.Frame(ic, bg="white")
            tl.pack(fill="x", pady=(12, 6))
            for j, (lab, desc) in enumerate(TRACK_STEPS):
                done, cur = idx >= j, idx == j
                col = tk.Frame(tl, bg="white")
                col.grid(row=0, column=j, sticky="nsew", padx=3)
                tl.columnconfigure(j, weight=1, uniform="steps")
                dot_bg = "#2563eb" if cur else ("#16a34a" if done else "#e5e7eb")
                tk.Label(col, text="✓" if done and not cur else str(j + 1), bg=dot_bg,
                         fg="white" if done else "#64748b", width=3, font=("Segoe UI", 10, "bold")).pack()
                tk.Frame(col, bg="#16a34a" if idx > j else "#e5e7eb", height=3).pack(fill="x", pady=4)
                tk.Label(col, text=lab, bg="white", fg="#0f172a" if done else "#94a3b8",
                         font=("Segoe UI", 9, "bold")).pack()
                tk.Label(col, text=desc, bg="white", fg="#64748b" if done else "#cbd5e1", wraplength=130,
                         justify="center", font=("Segoe UI", 8)).pack()
                if cur:
                    tk.Label(col, text="CURRENT STAGE", bg="white", fg="#2563eb", font=("Segoe UI", 7, "bold")).pack()
                elif done:
                    tk.Label(col, text="COMPLETED", bg="white", fg="#16a34a", font=("Segoe UI", 7, "bold")).pack()
            ttk.Separator(ic).pack(fill="x", pady=6)
            f = tk.Frame(ic, bg="white")
            f.pack(fill="x")
            fl = tk.Frame(f, bg="white")
            fl.pack(side="left")
            self._small(fl, "PRODUCT STATUS", anchor="w")
            tk.Label(fl, text=st, bg="white", font=("Segoe UI", 10, "bold")).pack(anchor="w")
            fr = tk.Frame(f, bg="white")
            fr.pack(side="right")
            self._small(fr, "ITEM AMOUNT", anchor="e")
            amt = it.get("subtotal")
            if amt in (None, ""):
                amt = it.get("price")
            tk.Label(fr, text="GHS %.2f" % to_float(amt), bg="white", font=("Segoe UI", 10, "bold")).pack(anchor="e")
        if not items:
            e = self._card(R)
            tk.Label(e, text="No products found", bg="white", font=("Segoe UI", 11, "bold")).pack()
            tk.Label(e, text="There are currently no items attached to this order.", bg="white", fg="#64748b").pack()

        # ---- payment summary + order information side by side
        grid = tk.Frame(R, bg=self.BG)
        grid.pack(fill="x", pady=(4, 0))
        total, bal = to_float(order.get("total")), to_float(order.get("balance"))
        paid = max(0.0, total - bal)
        ps = order.get("paid_status")
        pay_status = "Paid" if (ps is True or ps == "paid" or (bal <= 0 < total)) else \
            ("Partially Paid" if paid > 0 else "Payment Pending")
        for col, (title, over, lines, badge) in enumerate((
                ("Payment Summary", "FINANCIAL OVERVIEW",
                 [("Total Order Amount", "GHS %.2f" % total, "#0f172a"), ("Amount Paid", "GHS %.2f" % paid, "#16a34a"),
                  ("Outstanding Balance", "GHS %.2f" % bal, "#dc2626")], pay_status),
                ("Additional Details", "ORDER INFORMATION",
                 [("Order Number", "#AFG-%s" % order.get("id"), "#0f172a"), ("Order Date", date_txt, "#0f172a"),
                  ("Products", str(len(items)), "#0f172a"),
                  ("Order Type", "Digital Printing" if _truthy(order.get("contain_digital_printing")) else
                   "Large Format" if _truthy(order.get("contain_large_format")) else
                   "Label Printing" if _truthy(order.get("contain_label")) else
                   "DTF Printing" if _truthy(order.get("contain_dtf")) else "Graphics Services", "#0f172a")],
                 None))):
            card = tk.Frame(grid, bg="white", highlightthickness=1, highlightbackground="#e5e7eb", padx=18, pady=14)
            card.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 7, 7 if col == 0 else 0))
            grid.columnconfigure(col, weight=1, uniform="sum")
            self._small(card, over, anchor="w")
            tk.Label(card, text=title, bg="white", font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(0, 6))
            for lab, val, fg in lines:
                r = tk.Frame(card, bg="white")
                r.pack(fill="x", pady=2)
                tk.Label(r, text=lab, bg="white", fg="#64748b").pack(side="left")
                tk.Label(r, text=val, bg="white", fg=fg, font=("Segoe UI", 10, "bold")).pack(side="right")
            if badge:
                ttk.Separator(card).pack(fill="x", pady=6)
                r = tk.Frame(card, bg="white")
                r.pack(fill="x")
                tk.Label(r, text="Payment Status", bg="white", fg="#64748b").pack(side="left")
                self._badge(r, badge, side="right")

        if order.get("note"):
            n = self._card(R, pady=(14, 0))
            tk.Label(n, text="✦  Order Note", bg="white", font=("Segoe UI", 11, "bold")).pack(anchor="w")
            tk.Label(n, text=order.get("note"), bg="white", fg="#334155", wraplength=900, justify="left").pack(anchor="w")

        again = tk.Frame(R, bg=self.BG)
        again.pack(fill="x", pady=16)
        tk.Label(again, text="Want to track another order?", bg=self.BG, font=("Segoe UI", 11, "bold")).pack()
        tk.Button(again, text="Search Another Order  →", bg="#0f172a", fg="white", relief="flat", padx=14, pady=4,
                  cursor="hand2", command=self.reset).pack(pady=4)
        try:
            self.sf.canvas.yview_moveto(0)
        except tk.TclError:
            pass


def _truthy(v):
    return v not in (None, False, "", 0, "0", "no", "No", "false", "False")


# ======================================================================
# Offline sync
# ======================================================================
class SyncScreen(Screen):
    title = "Offline Sync"

    def __init__(self, parent, app):
        Screen.__init__(self, parent, app)
        self.header(buttons=[("Sync now", self.sync_now), ("View details", self.view),
                             ("Resend selected", self.resend), ("Discard selected", self.discard),
                             ("Refresh", self.refresh)])
        ttk.Label(self, wraplength=1000, foreground="#475569", text=(
            "Changes made without internet are kept on this computer and sent to the online database "
            "automatically, in order, as soon as the connection is back. 'check needed' means the internet "
            "dropped while sending, so the server may already have it: look it up online first. Use "
            "Resend only if it is NOT there, otherwise Discard it. This prevents duplicates.")).pack(
            anchor="w", pady=(0, 6))
        self.table = TableView(self, columns=["seq", "label", "status", "error", "created", "user", "method", "path"],
                               on_double=lambda r: self.view())
        self.table.pack(fill="both", expand=True)

    def refresh(self):
        data = []
        for op in self.api.store.pending():
            op = dict(op)
            op["created"] = datetime.datetime.fromtimestamp(op["created"]).strftime("%Y-%m-%d %H:%M:%S")
            op["status"] = {"check": "check needed"}.get(op["status"], op["status"])
            data.append(op)
        self.table.set_rows(data)

    def on_show(self):
        self.refresh()

    def sync_now(self):
        self.app.sync_now()

    def view(self):
        r = self.table.selected()
        if r:
            import json
            body = json.loads(r["body"]) if r.get("body") else {}
            if isinstance(body, dict) and "cartItems" in body:
                body = dict(body, cartItems=item_rows(body["cartItems"]))
            DetailWindow(self, body, r.get("label") or "Change")

    def resend(self):
        sel = self.table.selected_all()
        if not sel:
            return
        if any(r["status"] == "check needed" for r in sel) and not messagebox.askyesno(
                "Resend", "Only resend if you checked online and the record is NOT there.\n"
                          "Otherwise it will be saved twice. Resend now?"):
            return
        for r in sel:
            self.api.resend(r["op_id"])
        self.refresh()
        self.app.sync_now()

    def discard(self):
        sel = self.table.selected_all()
        if sel and messagebox.askyesno("Discard", "Remove %d change(s) from this computer?\n"
                                                  "They will NOT be sent to the online database." % len(sel)):
            for r in sel:
                self.api.discard(r["op_id"])
            self.refresh()
            self.app.update_waiting()
