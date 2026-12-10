"""
Website pages that are reachable in asempa-front but are not in its sidebar menu:
daily income (day / date range), detailed report (day), today's orders, cancelled
orders, general ledger and accounts receivable (single day), refunds, event / hall
payments, chef list, to-do list, stock sheet, cocktail setup, hotel pages
(room types, rooms, guests, bookings, payments, reservations, housekeeping),
and the bulk purchase request ("add several items").
"""
import tkinter as tk
from tkinter import ttk, messagebox

import config
from api_client import rows
from ui import (Screen, CrudScreen, ReportScreen, MultiReportScreen, TableView, Form, FormDialog, F,
                to_float, money, cell, today)
import screens_admin as A

WAITERS = ("/user/get_users_waiter", lambda r: ("%s %s" % (r.get("firstname") or "", r.get("lastname") or "")).strip())
CASHIERS = ("/user/get_users_cashier", lambda r: ("%s %s" % (r.get("firstname") or "", r.get("lastname") or "")).strip())
ROOM_TYPES = ("/room/get_room_type", "type")
ROOMS = ("/room/get_all_rooms", "room_number")
COUNTRIES = ["Ghana", "Nigeria", "Togo", "Cote d'Ivoire", "Burkina Faso", "United Kingdom", "United States", "Other"]
ONE_DAY = [F("date", "Date", "date", default="today", required=True)]


def one(v):
    return {"date": v["date"], "datetwo": v["date"]}


def two_dates(v):
    return {"date": v["date"], "datetwo": v["datetwo"], "date_two": v["datetwo"]}


def _if(key, path):
    """Part that only runs when the filter `key` has a value."""
    return lambda v: path if v.get(key) else None


def _with(key, base):
    return lambda v: dict(base(v), waiter=v.get(key))


# ======================================================================
# bulk purchase request (purchase-request page: add several items, submit cart)
# ======================================================================
class BulkPurchaseDialog(tk.Toplevel):
    def __init__(self, screen):
        tk.Toplevel.__init__(self, screen)
        self.screen = screen
        self.title("New purchase request - several items")
        self.geometry("860x480")
        self.items = []
        top = ttk.LabelFrame(self, text="Item", padding=6)
        top.pack(fill="x", padx=6, pady=6)
        self.form = Form(top, screen.app, [
            F("item", "Item", "combo", A.ITEMS, required=True),
            F("quantity", "Quantity", "number", required=True),
            F("unit_price", "Unit price", "number", required=True),
            F("department", "Department", "combo", A.DEPTS),
            F("store", "Store", "combo", A.STORES)], columns=5)
        self.form.pack(fill="x")
        b = ttk.Frame(top)
        b.pack(fill="x", pady=(6, 0))
        ttk.Button(b, text="Add to list", style="Accent.TButton", command=self.add).pack(side="left")
        ttk.Button(b, text="Remove selected", command=self.remove).pack(side="left", padx=6)
        self.table = TableView(self, columns=["item", "quantity", "unit_price", "total_cost", "department", "store"],
                               show_tools=False)
        self.table.pack(fill="both", expand=True, padx=6)
        bb = ttk.Frame(self, padding=6)
        bb.pack(fill="x")
        ttk.Button(bb, text="Submit request", style="Green.TButton", command=self.submit).pack(side="right")
        ttk.Button(bb, text="Cancel", command=self.destroy).pack(side="right", padx=6)

    def add(self):
        err = self.form.validate()
        if err:
            messagebox.showwarning("Check", err, parent=self)
            return
        d = self.form.get()
        d["total_cost"] = "%.2f" % (to_float(d["quantity"]) * to_float(d["unit_price"]))
        self.items.append(d)
        self.table.set_rows(self.items)
        self.form.clear()

    def remove(self):
        r = self.table.selected()
        if r:
            self.items.remove(r)
            self.table.set_rows(self.items)

    def submit(self):
        if not self.items:
            messagebox.showwarning("Purchase", "No items in cart", parent=self)
            return
        items = list(self.items)

        def ok(res):
            messagebox.showinfo("Purchase", "Cart submitted successfully" +
                                (" (cart #%s)" % res.get("cart_id") if isinstance(res, dict) and res.get("cart_id")
                                 else ""), parent=self)
            self.destroy()
            self.screen.refresh()
        self.screen.bg(lambda: self.screen.api.post("/guest/add_purchase_bulk", items), ok, msg="Submitting...")


def _bulk(screen):
    BulkPurchaseDialog(screen)
    return None


A.PURCHASE_REQUEST["tools"] = [("New request - several items", _bulk)]


# ======================================================================
# reports
# ======================================================================
DAILY_INCOME = dict(
    title="Daily Income Report",
    params=[F("date", "Date", "date", default="today", required=True),
            F("staff", "Staff", "combo", WAITERS), F("cashier", "Cashier", "combo", CASHIERS),
            F("method", "Payment method", "combo", [""] + config.PAYMENT_METHODS),
            F("department", "Department", "combo", ["", "drink", "food"] + config.DEPARTMENT_LABELS)],
    parts=[("Income", "POST", "/guest/search_income_dates", one),
           ("Expenses", "POST", "/guest/search_expense_dates", one),
           ("By staff", "POST", _if("staff", "/guest/search_waiter_dates"), _with("staff", one)),
           ("By cashier", "POST", _if("cashier", "/guest/search_cashier_dates"), _with("cashier", one)),
           ("By method", "POST", _if("method", "/guest/search_method_dates"), _with("method", one)),
           ("By department", "POST", _if("department", "/guest/search_department_dates"), _with("department", one))])

DAILY_INCOME_RANGE = dict(
    title="Daily Income (dates between)",
    params=[F("date", "From", "date", default="month_start", required=True),
            F("datetwo", "To", "date", default="today", required=True),
            F("cashier", "Cashier", "combo", CASHIERS),
            F("method", "Payment method", "combo", [""] + config.PAYMENT_METHODS),
            F("department", "Department", "combo", [""] + config.DEPARTMENT_LABELS),
            F("category", "Category", "combo", A.CATS)],
    parts=[("Income", "POST", "/guest/search_income_dates_two", two_dates),
           ("Expenses", "POST", "/guest/search_expense_dates_two", two_dates),
           ("By cashier", "POST", _if("cashier", "/guest/search_cashier_dates_two"), _with("cashier", two_dates)),
           ("By method", "POST", _if("method", "/guest/search_method_dates_two"), _with("method", two_dates)),
           ("By department", "POST", _if("department", "/guest/search_department_dates_two"),
            _with("department", two_dates)),
           ("By category", "POST", _if("category", "/guest/search_category_dates_two"), _with("category", two_dates))])

CANCELED = dict(
    title="Cancelled Orders",
    params=[F("date", "From", "date", default="month_start", required=True),
            F("datetwo", "To", "date", default="today", required=True),
            F("staff", "Staff", "combo", WAITERS), F("cashier", "Cashier", "combo", CASHIERS),
            F("method", "Payment method", "combo", [""] + config.PAYMENT_METHODS),
            F("department", "Department", "combo", [""] + config.DEPARTMENT_LABELS),
            F("category", "Category", "combo", A.CATS)],
    parts=[("Cancelled orders", "POST", "/guest/search_canceled_dates_two", two_dates),
           ("By staff", "POST", _if("staff", "/guest/search_attendant_dates_two"), _with("staff", two_dates)),
           ("By cashier", "POST", _if("cashier", "/guest/search_cashier_dates_two"), _with("cashier", two_dates)),
           ("By method", "POST", _if("method", "/guest/search_method_dates_two"), _with("method", two_dates)),
           ("By department", "POST", _if("department", "/guest/search_department_dates_two"),
            _with("department", two_dates)),
           ("By category", "POST", _if("category", "/guest/search_category_dates_two"), _with("category", two_dates)),
           ("Expenses", "POST", "/guest/search_expense_dates_two", two_dates)])


def _day_parts(held, most):
    return [("Sales orders", "POST", held, one),
            ("Most ordered items", "POST", most, one),
            ("Top staff", "POST", "/guest/search_most_attendant", one),
            ("Income", "POST", "/guest/search_income_dates", one),
            ("Expenses", "POST", "/guest/search_expense_dates", one),
            ("Attendance", "POST", "/guest/search_attendance_date", one),
            ("Purchases", "POST", "/guest/search_purchase_date", one),
            ("Order items", "POST", "/guest/search_order_date", one),
            ("Received items", "POST", "/guest/search_received_dates", one),
            ("Returns", "POST", "/guest/search_return_date", one),
            ("Stock", "POST", "/guest/search_stock_dates", one),
            ("Stock usage", "POST", "/guest/search_stock_usuage", one),
            ("Chef", "POST", "/guest/get_chef_dates", one)]


DETAILED_DAY = dict(title="Detailed Report (one day)", params=ONE_DAY,
                    parts=_day_parts("/guest/search_held_order_dates", "/guest/search_most_item") +
                    [("Events", "POST", "/guest/search_event_date", one)])
TODAYS_ORDERS = dict(title="Today's Orders", params=ONE_DAY,
                     parts=_day_parts("/guest/search_held_order_dates_food", "/guest/search_most_item_food"))
TODAYS_ORDERS_DRINK = dict(title="Today's Orders (large format)", params=ONE_DAY,
                           parts=_day_parts("/guest/search_held_order_dates_drink", "/guest/search_most_item_drink"))
LEDGER_DAY = dict(title="General Ledger (one day)", params=ONE_DAY,
                  parts=[("Income", "POST", "/guest/search_income_dates", one),
                         ("Expenses", "POST", "/guest/search_expense_dates", one),
                         ("Purchases", "POST", "/guest/search_purchase_date", one)])
RECEIVABLE_DAY = dict(title="Accounts Receivable (one day)", params=ONE_DAY,
                      parts=[("Orders", "POST", "/guest/search_held_order_dates", one)])
STOCK_SHEET = dict(title="Stock Sheet", path="/guest/get_stock_items", method="GET", params=[])

# ======================================================================
# lists with add / edit / delete
# ======================================================================
REFUNDS = dict(
    title="Refunds", list="/guest/get_refund",
    search=dict(path="/guest/search_refund_dates", fields=[F("date", "Date", "date", default="today")]),
    columns=["id", "name", "amount", "refund_amount", "authorized_by", "reason", "created_date", "status"],
    actions=[("Approve refund", lambda s, r: (lambda: s.api.put("/guest/update_refund", {"id": r["id"]}))
              if messagebox.askyesno("Refund", "Approve refund #%s?" % r["id"]) else None)])

EVENT_PAYMENTS = dict(
    title="Event / Hall Payments", list="/guest/get_hall_payment", add="/guest/add_hall_payment",
    update="/guest/update_hall_payment",
    search=dict(path="/guest/search_event_date", fields=[F("date", "Date", "date", default="today")]),
    columns=["id", "name", "date", "start_time", "end_time", "amount", "balance", "customer_name",
             "customer_phone", "method", "note", "status"],
    fields=[F("name", "Event name", required=True), F("date", "Date", "date", default="today", required=True),
            F("start_time", "Start time (e.g. 09:00)"), F("end_time", "End time (e.g. 17:00)"),
            F("amount", "Amount", "number", required=True), F("balance", "Balance", "number", default="0"),
            F("method", "Method", "combo", config.PAYMENT_METHODS, default="Cash"),
            F("customer_name", "Paid by"), F("customer_phone", "Phone"), F("note")])

CHEF = dict(
    title="Chef List", list="/guest/get_chef_list", add="/guest/add_chef", delete="/guest/delete_chef/{id}",
    extra={"room_number": ""},
    search=dict(path="/guest/get_chef_dates", fields=[F("date", "Date", "date", default="today")]),
    columns=["id", "name", "date", "food"],
    fields=[F("name", "Name", "combo", A.EMP_NAMES, required=True), F("food", "Food prepared", required=True),
            F("date", "Date", "date", default="today")])

TODO = dict(
    title="To-do List", list="/employee/get_todo_list", add="/employee/add_todo", update="/employee/update_todo",
    delete="/employee/delete_todo/{id}",
    columns=["id", "name", "position", "description", "created_date", "created_by"],
    fields=[F("name", "Employee", "combo", A.EMP_NAMES, required=True),
            F("position", "Position", "combo", ["Receptionist", "Security", "Bar"]),
            F("description", "Task", "text", required=True)])


class CocktailSetupScreen(Screen):
    """Ingredients that make up an item (cocktail-setup page)."""
    title = "Cocktail Setup"

    def __init__(self, parent, app):
        Screen.__init__(self, parent, app)
        self.header()
        self.items = []
        self.ingredients = []
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Label(bar, text="Item").pack(side="left")
        self.item_var = tk.StringVar()
        self.item_cb = ttk.Combobox(bar, textvariable=self.item_var, width=40, state="readonly")
        self.item_cb.pack(side="left", padx=6)
        self.item_cb.bind("<<ComboboxSelected>>", lambda e: self.load())
        add = ttk.LabelFrame(self, text="Ingredient", padding=6)
        add.pack(fill="x")
        self.ing_var, self.qty_var, self.unit_var = tk.StringVar(), tk.StringVar(), tk.StringVar(value="pcs")
        self.ing_cb = ttk.Combobox(add, textvariable=self.ing_var, width=36, state="readonly")
        self.ing_cb.pack(side="left")
        ttk.Label(add, text="Qty").pack(side="left", padx=(8, 2))
        ttk.Entry(add, textvariable=self.qty_var, width=8).pack(side="left")
        ttk.Combobox(add, textvariable=self.unit_var, values=["shots", "ml", "pcs"], width=7,
                     state="readonly").pack(side="left", padx=6)
        ttk.Button(add, text="Add", command=self.add).pack(side="left")
        ttk.Button(add, text="Remove selected", command=self.remove).pack(side="left", padx=6)
        self.table = TableView(self, columns=["ingredient", "ingredient_item_id", "quantity", "unit"],
                               show_tools=False)
        self.table.pack(fill="both", expand=True, pady=6)
        ttk.Button(self, text="Save setup", style="Green.TButton", command=self.save).pack(anchor="e")

    def refresh(self):
        def ok(items):
            self.items = items
            labels = ["%s [#%s]" % (i.get("name"), i.get("id")) for i in items]
            self.item_cb["values"] = labels
            self.ing_cb["values"] = labels
        self.bg(self.api.items, ok, msg="Loading items...")

    def _id(self, label):
        return int(label.rsplit("[#", 1)[1].rstrip("]")) if "[#" in label else None

    def _show(self):
        names = dict((i.get("id"), i.get("name")) for i in self.items)
        self.table.set_rows([dict(g, ingredient=names.get(g.get("ingredient_item_id"), "")) for g in self.ingredients])

    def load(self):
        iid = self._id(self.item_var.get())
        if iid is None:
            return

        def ok(res):
            self.ingredients = [dict(r) for r in rows(res) if r.get("ingredient_item_id") is not None]
            self._show()
        self.bg(lambda: self.api.get("/guest/cocktail-setup/%s" % iid), ok, msg="Loading setup...")

    def add(self):
        iid = self._id(self.ing_var.get())
        if iid is None or to_float(self.qty_var.get(), 0) <= 0:
            messagebox.showwarning("Ingredient", "Choose an ingredient and a quantity")
            return
        self.ingredients.append({"ingredient_item_id": iid, "quantity": to_float(self.qty_var.get()),
                                 "unit": self.unit_var.get()})
        self._show()

    def remove(self):
        r = self.table.selected()
        if r:
            self.ingredients = [g for g in self.ingredients if g.get("ingredient_item_id") != r.get("ingredient_item_id")]
            self._show()

    def save(self):
        iid = self._id(self.item_var.get())
        if iid is None:
            messagebox.showwarning("Setup", "Please select a cocktail")
            return
        if not self.ingredients:
            messagebox.showwarning("Setup", "Add at least one ingredient")
            return
        data = [dict((k, v) for k, v in g.items() if k != "ingredient") for g in self.ingredients]
        self.bg(lambda: self.api.put("/guest/cocktail-setup/%s" % iid, {"cocktail_setup": data}),
                lambda _: messagebox.showinfo("Setup", "Setup saved"), msg="Saving...")


# ======================================================================
# hotel pages (all-rooms, room-types, all-guest, all-bookings, payment, all-reservations, house-keeping)
# ======================================================================
def _checkout(s, r):
    if not messagebox.askyesno("Check out", "Check out #%s now?" % r["id"]):
        return None
    return lambda: s.api.put("/guest/checkout/%s" % r["id"], {})


ROOM_TYPES_SPEC = dict(
    title="Room Types", list="/room/get_room_type", add="/room/add_room_type", update="/room/update_room_type",
    delete="/room/delete_room_type/{id}", extra={"image_two": "", "image_three": ""},
    columns=["id", "type", "base_occupancy", "kids_occupancy", "amenities", "description", "base_price"],
    fields=[F("type", "Type", required=True), F("base_occupancy", "Base occupancy", "number"),
            F("kids_occupancy", "Kids occupancy", "number"), F("extral_bed_price", "Extra bed price", "number"),
            F("amenities"), F("base_price", "Base price", "number", required=True), F("description"),
            F("image_one", "Picture", "image")])

ROOMS_SPEC = dict(
    title="Rooms", list="/room/get_all_rooms", add="/room/add_room", update="/room/update_room",
    delete="/room/delete_room/{id}",
    extra={"image_two": "", "image_three": "", "occupied_by": "", "ocupancy_state": ""},
    columns=["id", "room_type", "room_number", "floor", "reserved", "status", "occupied_state", "description"],
    fields=[F("room_type", "Room type", "combo", ROOM_TYPES, required=True),
            F("room_number", "Room number", required=True), F("floor"),
            F("status", "Status", "combo", ["clean", "dirty"]), F("duration"),
            F("reserved", "Reserved", "combo", ["no", "yes"], default="no"), F("session"),
            F("description"), F("image_one", "Picture", "image")])

GUESTS_SPEC = dict(
    title="Guests", list="/guest/get_all_guest", add="/guest/add_guest", update="/guest/update_guest",
    delete="/guest/delete_guest/{id}",
    extra={"id_type": "", "id_number": "", "id_upload": "", "photo": "", "password": ""},
    actions=[("Check out", _checkout)],
    columns=["id", "first_name", "last_name", "gender", "phone", "address", "email", "arrival_date",
             "checkout_date", "checkout_at"],
    fields=[F("first_name", "First name", required=True), F("last_name", "Last name", required=True),
            F("username"), F("email"), F("phone"), F("gender", "Gender", "combo", ["male", "female"]),
            F("dob", "Date of birth", "date"), F("country", "Country", "combo", COUNTRIES),
            F("region"), F("city"), F("address"), F("work"),
            F("arrival_date", "Arrival", "date", default="today"), F("checkout_date", "Check-out", "date"),
            F("remark")])

BOOKINGS_SPEC = dict(
    title="Bookings", list="/room/get_all_bookings", add="/guest/add_booking", update="/room/update_booking",
    delete="/room/delete_booking/{id}", extra={"guest_id": "", "day": ""},
    actions=[("Check out", _checkout)],
    columns=["id", "name", "room_type", "room_number", "arrival_date", "departure_date", "country", "adult",
             "children", "status"],
    fields=[F("name", "Guest name", "combo", ("/guest/get_all_guest", lambda r: ("%s %s" % (
        r.get("first_name") or "", r.get("last_name") or "")).strip()), required=True),
            F("room_type", "Room type", "combo", ROOM_TYPES, required=True),
            F("room_number", "Room number", "combo", ROOMS),
            F("adult", "Adults", "number", default="1"), F("children", "Children", "number", default="0"),
            F("arrival_date", "Arrival", "date", default="today"), F("departure_date", "Departure", "date"),
            F("purpose"), F("status", "Status", "combo", ["pending", "success", "cancelled"], default="pending"),
            F("country", "Country", "combo", COUNTRIES)])


def _refund(s, r):
    d = FormDialog(s, s.app, "Refund for %s" % (r.get("name") or ""), [
        F("refund_amount", "Refund amount", "number", required=True), F("reason", required=True),
        F("authorized_by", "Authorized by", default=s.api.full_name(), required=True),
        F("description")], ok_text="Refund").result
    if not d:
        return None
    d.update({"id": r["id"], "name": r.get("name"), "amount": r.get("amount")})
    return lambda: s.api.post("/guest/add_refund", d)


HOTEL_PAYMENTS = dict(
    title="Payments", list="/guest/get_payment", add="/guest/add_payment", update="/guest/update_payment",
    delete="/guest/delete_payment/{id}",
    extra={"balance": "0", "booking_id": "", "guest_id": "", "days": "", "room_number": ""},
    search=dict(path="/guest/searchdates", fields=[F("date", "Date", "date", default="today")]),
    actions=[("Refund", _refund)],
    columns=["id", "name", "amount", "balance", "discount", "method", "room_type", "checkin_date",
             "checkout_date", "created_date", "status"],
    fields=[F("name", "Guest name", required=True), F("room_type", "Room type", "combo", ROOM_TYPES),
            F("adult", "Adults", "number", default="1"), F("children", "Children", "number", default="0"),
            F("checkin_date", "Check-in", "date", default="today"), F("checkout_date", "Check-out", "date"),
            F("amount", "Amount", "number", required=True),
            F("discount", "Discount %", "combo", ["0", "10", "20", "30", "40", "50"], default="0"),
            F("method", "Method", "combo", ["cash", "visa", "cheque"], default="cash"),
            F("status", "Status", "combo", ["pending", "success", "cancelled"], default="success")])

RESERVATIONS = dict(
    title="Reservations", list="/guest/get_all_reserve", add="/guest/add_reservation",
    update="/guest/update_reservation", extra={"price": ""},
    actions=[("Cancel reservation", lambda s, r: (lambda: s.api.put("/guest/cancel_reservation/%s" % r["id"], {}))
              if messagebox.askyesno("Cancel", "Cancel reservation #%s?" % r["id"]) else None)],
    columns=["id", "name", "email", "phone", "children", "adult", "arrival", "departure", "room_type",
             "room_number", "price", "status", "created_date"],
    fields=[F("name", required=True), F("email"), F("phone", required=True),
            F("room_type", "Room type", "combo", ROOM_TYPES, required=True),
            F("room_number", "Room number", "combo", ROOMS),
            F("adult", "Adults", "number", default="1"), F("children", "Children", "number", default="0"),
            F("arrival", "Arrival", "date", default="today"), F("departure", "Departure", "date"),
            F("purpose"), F("country", "Country", "combo", COUNTRIES),
            F("status", "Status", "combo", ["pending", "success", "cancelled"], default="pending"),
            F("payment_status", "Payment status", "combo", ["pending", "paid"], default="pending")])


class HousekeepingScreen(Screen):
    title = "Housekeeping"

    def __init__(self, parent, app):
        Screen.__init__(self, parent, app)
        self.header(buttons=[("Add task type", self.add_task), ("Refresh", self.refresh)])
        sb = ttk.LabelFrame(self, text="Search rooms", padding=6)
        sb.pack(fill="x")
        self.search = Form(sb, app, [
            F("room_type", "Room type", "combo", ROOM_TYPES), F("room_number", "Room number"),
            F("status", "Housekeeping", "combo", ["", "clean", "dirty"]),
            F("occupancy_state", "Occupancy", "combo", ["", "available", "occupied", "inhouse", "vacant"])], columns=4)
        self.search.pack(side="left")
        ttk.Button(sb, text="Search", command=self.do_search).pack(side="left", padx=8, anchor="s")
        body = ttk.PanedWindow(self, orient="horizontal")
        body.pack(fill="both", expand=True, pady=6)
        self.table = TableView(body, columns=["id", "room_number", "room_type", "status", "occupied_state",
                                              "occupied_by", "assignee", "task"], on_select=self.pick)
        body.add(self.table, weight=3)
        right = ttk.LabelFrame(body, text="Update room", padding=8)
        body.add(right, weight=1)
        self.form = Form(right, app, [
            F("assignee", "Assignee", "combo", A.EMP_NAMES),
            F("status_r", "Housekeeping state", "combo", ["clean", "dirty"]),
            F("occupancy_state", "Occupancy state", "combo", ["available", "occupied"]),
            F("task", "Task", "combo", ["", "cleaning", "ironing", "laundry", "errand"])])
        self.form.pack(fill="x")
        ttk.Button(right, text="Save", style="Accent.TButton", command=self.save).pack(fill="x", pady=8)
        self.sel = None

    def refresh(self):
        self.bg(lambda: rows(self.api.get("/room/get_all_rooms")), self.table.set_rows, msg="Loading rooms...")

    def do_search(self):
        d = self.search.get()
        self.bg(lambda: rows(self.api.post("/room/search_house", d)), self.table.set_rows, msg="Searching...")

    def pick(self, r):
        self.sel = r
        self.form.set({"assignee": r.get("assignee"), "status_r": r.get("status"),
                       "occupancy_state": r.get("occupied_state"), "task": r.get("task")})

    def save(self):
        if not self.sel:
            messagebox.showinfo("Select", "Select a room first.")
            return
        d = self.form.get()
        row = {"id": self.sel["id"], " room_type": self.sel.get("room_type"), "room_type": self.sel.get("room_type"),
               "room_number": self.sel.get("room_number"), "occupancy_state": d["occupancy_state"],
               "task_get": d["task"], "task": d["task"], "assignee": d["assignee"], "status_r": d["status_r"]}
        self.bg(lambda: self.api.put("/room/update_house", [row]), lambda _: self.refresh(), msg="Saving...")

    def add_task(self):
        d = FormDialog(self, self.app, "New task type", [F("name", "Task name", required=True)]).result
        if d:
            self.bg(lambda: self.api.post("/room/add_task", d),
                    lambda _: messagebox.showinfo("Task", "Task added"), msg="Saving...")


# ======================================================================
# menu entries
# ======================================================================
MORE_MENU = [
    ("Reports (more)", "Daily Income", "daily_income", A.multi(DAILY_INCOME)),
    ("Reports (more)", "Daily Income - dates between", "daily_income_range", A.multi(DAILY_INCOME_RANGE)),
    ("Reports (more)", "Detailed Report (one day)", "detailed_day", A.multi(DETAILED_DAY)),
    ("Reports (more)", "Today's Orders", "todays_orders", A.multi(TODAYS_ORDERS)),
    ("Reports (more)", "Today's Orders (large format)", "todays_orders_drink", A.multi(TODAYS_ORDERS_DRINK)),
    ("Reports (more)", "Cancelled Orders", "canceled", A.multi(CANCELED)),
    ("Reports (more)", "General Ledger (one day)", "ledger_day", A.multi(LEDGER_DAY)),
    ("Reports (more)", "Accounts Receivable (one day)", "receivable_day", A.multi(RECEIVABLE_DAY)),
    ("Reports (more)", "Stock Sheet", "stock_sheet", A.report(STOCK_SHEET)),
    ("Finance (more)", "Refunds", "refunds", A.crud(REFUNDS)),
    ("Finance (more)", "Event / Hall Payments", "events", A.crud(EVENT_PAYMENTS)),
    ("Staff (more)", "To-do List", "todo", A.crud(TODO)),
    ("Staff (more)", "Chef List", "chef", A.crud(CHEF)),
    ("Staff (more)", "Cocktail Setup", "cocktail", CocktailSetupScreen),
    ("Hotel", "Room Types", "room_types", A.crud(ROOM_TYPES_SPEC)),
    ("Hotel", "Rooms", "rooms", A.crud(ROOMS_SPEC)),
    ("Hotel", "Guests", "guests", A.crud(GUESTS_SPEC)),
    ("Hotel", "Bookings", "bookings", A.crud(BOOKINGS_SPEC)),
    ("Hotel", "Payments", "hotel_payments", A.crud(HOTEL_PAYMENTS)),
    ("Hotel", "Reservations", "reservations", A.crud(RESERVATIONS)),
    ("Hotel", "Housekeeping", "housekeeping", HousekeepingScreen),
]


def signup(parent, app):
    """Customer self sign-up (login/signup page)."""
    d = FormDialog(parent, app, "Create a customer account", [
        F("firstname", "First name", required=True), F("lastname", "Last name", required=True),
        F("username", "Username", required=True), F("password", "Password", "password", required=True),
        F("phone", required=True), F("email"), F("address"), F("city")], ok_text="Create account",
        columns=2).result
    if not d:
        return
    d["about"] = ""

    def ok(_):
        messagebox.showinfo("Account", "Account created. You can now sign in.")
    app.run_bg(lambda: app.api.call("POST", "/user/register_quick_two", d, auth=False), ok,
               msg="Creating account...")
