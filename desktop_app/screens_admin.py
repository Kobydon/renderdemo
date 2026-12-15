"""
Admin / back-office screens of AssempaFie Graphics Desktop.
Mirrors the website sidebar: Dashboard, Users, SMS Center, Employees, Finance,
Payroll, Ledger, Reports, Inventory, Stock, Settings (accounts, tax, items, vendors).
"""
import datetime
import urllib.parse
import tkinter as tk
from tkinter import ttk, messagebox

import config
from api_client import rows
from ui import (Screen, CrudScreen, ReportScreen, MultiReportScreen, TableView, ResultView,
                Form, FormDialog, DetailWindow, F, to_float, money, nice, cell, today, month_start,
                DateEntry, show_when)

ITEMS = ("/guest/get_item_list", "name")
STORES = ("/guest/get_store_list", "name")
DEPTS = ("/guest/get_department_list", "name")
CATS = ("/guest/get_category_list", "name")
UNITS = ("/guest/get_unit_list", "name")
FAMS = ("/guest/get_family_list", "name")
VENDORS = ("/guest/get_vendor_list", "name")
EMP_NAMES = ("/employee/get_employees", lambda r: ("%s %s" % (r.get("first_name") or "", r.get("last_name") or "")).strip())
POSITIONS = ("/employee/get_employees", "position")
GROUPS = ("/guest/get_account_group_list", "name")

DATE_RANGE = [F("date", "From", "date", default="month_start", required=True),
              F("datetwo", "To", "date", default="today", required=True)]


def two(vals):
    return {"date": vals["date"], "datetwo": vals["datetwo"], "date_two": vals["datetwo"]}


# ======================================================================
# Dashboard
# ======================================================================
# The admin dashboard lives in screens_dashboard.py (same layout as the website's dashboard).
from screens_dashboard import DashboardScreen  # noqa: E402


# ======================================================================
# Users / profile / sessions
# ======================================================================
def _user_payload(d):
    d["role"] = d.get("roles", "")
    return d


USERS = dict(
    filter_by=("roles", "Role"),
    title="Users", list="/user/get_users", add="/user/register_quick", update="/user/update_user_profile",
    delete="/user/delete_user/{id}", payload=_user_payload,
    columns=["id", "firstname", "lastname", "username", "phone", "address", "country", "city", "roles",
             "created_date"],
    fields=[F("firstname", "First name", required=True), F("lastname", "Last name"),
            F("username", "Username", required=True),
            F("password", "Password (leave blank to keep)", "password"),
            F("roles", "Role", "combo", config.ALL_ROLES, required=True),
            F("phone"), F("email"), F("address"), F("city"), F("country"), F("about")],
    actions=[("🔑 Log in as this user", lambda s, r: _impersonate(s, r))])


def _impersonate(screen, r):
    """Admins: see the app exactly as this user does (recorded on the server)."""
    if not (screen.api.is_admin() or screen.api.has_role(*config.SUPPORT_ROLES)):
        messagebox.showinfo("Log in as user", "Only admins and support can log in as another user.")
        return None
    screen.app.impersonate(r)
    return None


class CompanySetupScreen(Screen):
    """Company / receipt setup (admin + support): the details printed on POS receipts and on the
    job stickers. Saved on the server and shared with the website; empty boxes use the defaults."""
    title = "Company / Receipt Setup"
    FIELDS = [("company_name", "Company name"), ("address", "Address / location"), ("phone", "Phone"),
              ("phone2", "Second phone (optional)"), ("email", "Email"), ("receipt_thank_you", "Thank-you line"),
              ("receipt_footer", "Receipt footer"), ("sticker_line", "Job sticker line (printing side)")]

    def __init__(self, parent, app):
        import company
        Screen.__init__(self, parent, app)
        self.company = company
        self.header(buttons=[("Reload", self.refresh)])
        ttk.Label(self, text="These details are printed on POS receipts (desktop and website) and on the job "
                             "stickers at the printing side. Leave a box empty to use the default shown beside it.",
                  foreground="#555", wraplength=900).pack(anchor="w", pady=(0, 8))
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        form = ttk.Frame(body)
        form.pack(side="left", fill="y", anchor="n")
        self.vars = {}
        for i, (key, label) in enumerate(self.FIELDS):
            ttk.Label(form, text=label).grid(row=i * 2, column=0, sticky="w", pady=(6, 0))
            v = tk.StringVar()
            v.trace_add("write", lambda *a: self._preview())
            ttk.Entry(form, textvariable=v, width=48).grid(row=i * 2 + 1, column=0, sticky="w")
            ttk.Label(form, text="Default: %s" % (company.DEFAULTS.get(key) or "(empty)"),
                      foreground="#94a3b8").grid(row=i * 2 + 1, column=1, sticky="w", padx=8)
            self.vars[key] = v
        ttk.Button(form, text="Save", style="Accent.TButton", command=self.save).grid(
            row=len(self.FIELDS) * 2, column=0, sticky="w", pady=12)
        prev = ttk.LabelFrame(body, text="Receipt preview", padding=10)
        prev.pack(side="left", fill="y", anchor="n", padx=20)
        self.prev = tk.Label(prev, text="", font=("Consolas", 10), justify="center", bg="white", padx=12, pady=10)
        self.prev.pack()

    def on_show(self):
        Screen.on_show(self)
        self.refresh()

    def refresh(self):
        def ok(_):
            saved = dict(self.company._saved)
            for k, v in self.vars.items():
                v.set(saved.get(k, ""))
            self._preview()
        self.bg(lambda: self.company.refresh(self.api), ok, msg="Loading company details...")

    def _values(self):
        return {k: v.get().strip() for k, v in self.vars.items()}

    def _preview(self):
        if not hasattr(self, "prev"):
            return
        backup = dict(self.company._saved)
        self.company.set_saved(self._values())
        i = self.company.info()
        self.company._saved = backup
        lines = [i["company_name"], i["address"], " / ".join(p for p in (i["phone"], i["phone2"]) if p)]
        if i["email"]:
            lines.append(i["email"])
        lines += ["- - - - - - - - - - - - - -", "... items and totals ...", "- - - - - - - - - - - - - -",
                  i["receipt_thank_you"], i["receipt_footer"], "", "Job sticker:", i["sticker_line"]]
        self.prev.config(text="\n".join(lines))

    def save(self):
        body = self._values()

        def ok(res):
            if isinstance(res, dict) and res.get("queued"):
                self.company.set_saved({k: v for k, v in body.items() if v})
                self.app.set_status("Saved offline - will be sent when back online")
            else:
                self.company.set_saved((res or {}).get("settings") if isinstance(res, dict) else body)
                messagebox.showinfo("Company setup", "Saved. Receipts and stickers will use these details.")
            self._preview()
        self.bg(lambda: self.api.put(self.company.PATH, body), ok, msg="Saving...",
                err=lambda e: messagebox.showerror("Company setup", "Could not save:\n%s" % e))


class ProfileScreen(Screen):
    title = "My Profile"

    def __init__(self, parent, app):
        Screen.__init__(self, parent, app)
        self.header()
        box = ttk.Frame(self)
        box.pack(anchor="w")
        self.form = Form(box, app, [F("firstname", "First name"), F("lastname", "Last name"),
                                    F("username", "Username"), F("phone"), F("email"),
                                    F("address"), F("city"), F("country"), F("about"),
                                    F("password", "New password (leave blank to keep)", "password")], columns=2)
        self.form.pack()
        ttk.Button(box, text="Save profile", style="Accent.TButton", command=self.save).pack(anchor="e", pady=8)

    def refresh(self):
        self.bg(self.api.refresh_user, self.form.set, msg="Loading profile...")

    def save(self):
        u = self.api.user or {}
        d = self.form.get()
        d["id"] = u.get("id")
        d["role"] = u.get("roles")          # keep the current role
        self.bg(lambda: self.api.put("/user/update_user_profile", d),
                lambda r: (self.api.refresh_user(), messagebox.showinfo("Profile", "Profile saved")),
                msg="Saving profile...")


class SessionsScreen(Screen):
    title = "Sessions"

    def __init__(self, parent, app):
        Screen.__init__(self, parent, app)
        btns = []
        if self.api.is_admin():          # only admins may open or close a session
            btns = [("Open new session", self.open), ("Close current session", self.close)]
        self.header(buttons=btns + [("Refresh", self.refresh)])
        self.cur = ttk.Label(self, text="", font=("Segoe UI", 11))
        self.cur.pack(anchor="w", pady=(0, 6))
        self.table = TableView(self, columns=["id", "status", "open_date", "open_by", "close_date", "close_by"])
        self.table.pack(fill="both", expand=True)
        self.current = None

    def refresh(self):
        def ok(data):
            data.sort(key=lambda r: -int(r.get("id") or 0))
            self.current = next((r for r in data if r.get("status") == "current"), None)
            if self.current:
                self.cur.config(text="Current session #%s opened %s by %s" % (
                    self.current["id"], self.current.get("open_date"), self.current.get("open_by")),
                    foreground="#16a34a")
            else:
                self.cur.config(text="No session is open.", foreground="#dc2626")
            self.table.set_rows(data)
        self.bg(lambda: rows(self.api.get("/guest/get_all_session")), ok, msg="Loading sessions...")

    def open(self):
        if not self.api.is_admin():
            messagebox.showinfo("Session", "Only an admin can open a session.")
            return
        if messagebox.askyesno("Open session", "Open a new session? Any current session will be ended."):
            self.bg(self.api.open_session, lambda _: self.refresh(), msg="Opening session...")

    def close(self):
        if not self.api.is_admin():
            messagebox.showinfo("Session", "Only an admin can close the session.")
            return
        if not self.current:
            messagebox.showinfo("Session", "No session is open.")
            return
        if messagebox.askyesno("Close session", "Close the current session?"):
            sid = self.current["id"]
            self.bg(lambda: self.api.close_session(sid), lambda _: self.refresh(), msg="Closing session...")


# ======================================================================
# SMS center
# ======================================================================
class BulkMessageScreen(Screen):
    title = "Bulk Message"

    def __init__(self, parent, app):
        Screen.__init__(self, parent, app)
        self.header()
        top = ttk.LabelFrame(self, text="New message", padding=8)
        top.pack(fill="x")
        self.form = Form(top, app, [
            F("recipient_type", "Send to", "combo", ["customers", "employees", "all"], default="customers"),
            F("message_type", "Type", "combo", ["sms", "email", "both"], default="sms"),
            F("schedule", "Send in (minutes, 0 = now)", "combo", ["0", "15", "30", "60", "120", "1440"], default="0"),
            F("subject", "Subject (email)"),
        ], columns=4)
        self.form.pack(fill="x")
        ttk.Label(top, text="Message").pack(anchor="w")
        self.msg = tk.Text(top, height=4, wrap="word", font=("Segoe UI", 10))
        self.msg.pack(fill="x")
        self.counter = ttk.Label(top, text="0 characters")
        self.counter.pack(anchor="w")
        self.msg.bind("<KeyRelease>", lambda e: self.counter.config(
            text="%d characters" % len(self.msg.get("1.0", "end").strip())))
        b = ttk.Frame(top)
        b.pack(fill="x", pady=(6, 0))
        ttk.Button(b, text="Send", style="Green.TButton", command=self.send).pack(side="right")
        ttk.Button(b, text="Preview recipients", command=self.preview).pack(side="right", padx=6)
        hist = ttk.Frame(self)
        hist.pack(fill="both", expand=True, pady=(8, 0))
        hb = ttk.Frame(hist)
        hb.pack(fill="x")
        ttk.Label(hb, text="History", font=("Segoe UI", 10, "bold")).pack(side="left")
        ttk.Button(hb, text="Refresh", command=self.refresh).pack(side="right")
        ttk.Button(hb, text="Delete", command=self.delete).pack(side="right", padx=4)
        ttk.Button(hb, text="Resend", command=self.resend).pack(side="right")
        self.table = TableView(hist, columns=["id", "subject", "message", "message_type", "recipient_type",
                                              "recipient_count", "sent_count", "failed_count", "status",
                                              "created_at"])
        self.table.pack(fill="both", expand=True)

    def refresh(self):
        self.bg(lambda: rows(self.api.get("/guest/bulk_message/history")), self.table.set_rows,
                msg="Loading history...")

    def _payload(self):
        d = self.form.get()
        d["schedule"] = int(to_float(d["schedule"], 0))
        d["message"] = self.msg.get("1.0", "end").strip()
        return d

    def preview(self):
        d = self._payload()
        self.bg(lambda: self.api.post("/guest/bulk_message/preview", d),
                lambda r: DetailWindow(self, r, "Recipients"), msg="Loading preview...")

    def send(self):
        d = self._payload()
        if not d["message"]:
            messagebox.showwarning("Message", "Type a message first.")
            return
        if not messagebox.askyesno("Send", "Send this %s to %s?" % (d["message_type"], d["recipient_type"])):
            return

        def ok(r):
            messagebox.showinfo("Sent", cell(r.get("message", "Message sent")) if isinstance(r, dict) else "Sent")
            self.msg.delete("1.0", "end")
            self.refresh()
        self.bg(lambda: self.api.post("/guest/bulk_message/send", d), ok, msg="Sending...")

    def resend(self):
        r = self.table.selected()
        if r and messagebox.askyesno("Resend", "Resend message #%s?" % r["id"]):
            self.bg(lambda: self.api.post("/guest/bulk_message/resend/%s" % r["id"], {}),
                    lambda _: self.refresh(), msg="Resending...")

    def delete(self):
        r = self.table.selected()
        if r and messagebox.askyesno("Delete", "Delete message #%s?" % r["id"]):
            self.bg(lambda: self.api.delete("/guest/bulk_message/delete/%s" % r["id"]),
                    lambda _: self.refresh(), msg="Deleting...")


def _coupon(screen, r):
    d = FormDialog(screen, screen.app, "Coupon for %s %s" % (r.get("firstname") or "", r.get("lastname") or ""),
                   [F("discount", "Discount value", "number", required=True)], ok_text="Apply").result
    if not d:
        return None
    return lambda: screen.api.post("/apply_coupon/%s" % r["id"], {"discount": to_float(d["discount"])})


CUSTOMERS = dict(
    title="Customers", list="/guest/get_customers", add="/guest/add_customer",
    update="/guest/update_customer", update_id_field="customer_id", delete="/guest/delete_customer/{id}",
    columns=["id", "customer_id", "firstname", "lastname", "company_name", "email", "phone", "created_date",
             "created_by"],
    actions=[("Apply coupon / discount", lambda s, r: _coupon(s, r))],
    fields=[F("firstname", "First name", required=True), F("lastname", "Last name"),
            F("phone", required=True), F("email"), F("dob", "Date of birth (YYYY-MM-DD)")])


# ======================================================================
# Employees
# ======================================================================
EMPLOYEES = dict(
    title="Employees", list="/employee/get_employees", add="/employee/add_employee",
    update="/employee/update_employee", delete="/delete_employee/{id}",
    extra={"id_upload": "", "photo": ""},
    columns=["id", "first_name", "last_name", "gender", "phone", "address", "email", "session",
             "employment_date", "position"],
    fields=[F("first_name", "First name", required=True), F("last_name", "Last name", required=True),
            F("position", "Position", "combo", POSITIONS, required=True), F("phone"), F("email"),
            F("gender", "Gender", "combo", ["male", "female"]), F("dob", "Date of birth", "date"),
            F("employment_date", "Employment date", "date", default="today"),
            F("id_type", "ID type", "combo", ["Ghana Card", "Passport", "Voter ID", "Driver's License"]),
            F("id_number", "ID number"), F("address"), F("city"),
            F("session", "Session", "combo", ["Day", "Night"]), F("remark", "Remark"),
            F("photo", "Photo", "image"), F("id_upload", "ID document", "file")])

ATTENDANCE = dict(
    title="Attendance", list="/employee/get_attendance_list", add="/employee/add_attendance",
    columns=["id", "name", "position", "attendance", "time_in", "time_out", "created_date"],
    search=dict(path="/guest/search_attendance_date", fields=[F("date", "Date", "date", default="today")]),
    actions=[("Sign out (record time out)",
              lambda s, r: (lambda: s.api.put("/employee/update_attendance", {"id": r["id"]})))],
    fields=[F("name", "Employee", "combo", EMP_NAMES, required=True),
            F("position", "Position", "combo", ["Receptionist", "Bar", "Security"]),
            F("attendance", "Attendance", "combo", ["Present", "Absent"], default="Present", required=True)])

DEPARTMENTS = dict(
    title="Departments", list="/guest/get_department_list", add="/guest/add_department",
    update="/guest/update_department", delete="/guest/delete_department/{id}",
    fields=[F("name", required=True), F("hod", "Head of department", "combo", EMP_NAMES), F("description")])


# ======================================================================
# Finance
# ======================================================================
BUDGET = dict(
    title="Budget", list="/guest/get_budget_list", add="/guest/add_budget", update="/guest/update_Budget",
    delete="/guest/delete_budget{id}",
    search=dict(path="/guest/search_budget_dates", fields=[F("date", "Period (YYYY or YYYY-MM)", default="month")]),
    columns=["id", "name", "type", "amount", "note", "created_date"],
    fields=[F("name", required=True), F("type", "Type", "combo", ["income", "expense"], required=True),
            F("amount", "Amount", "number", required=True), F("note")])

EXPENSES = dict(
    title="Expenses", list="/guest/get_expense_list", add="/guest/add_expense", update="/guest/update_expense",
    delete="/guest/delete_expense/{id}",
    search=dict(path="/guest/search_expense_dates", fields=[F("date", "Date / period (YYYY-MM-DD or YYYY-MM)", default="today")]),
    extra={"subcategory": ""},
    columns=["id", "name", "date", "user", "amount", "note"],
    fields=[F("name", "Name", required=True), F("date", "Date", "date", default="today", required=True),
            F("amount", "Amount", "number", required=True), F("note")])

INCOME = dict(
    title="Income", list="/guest/get_income_list", add="/guest/add_income", update="/guest/update_income",
    delete="/guest/delete_income/{id}",
    search=dict(path="/guest/search_income_dates", fields=[F("date", "Date / period", default="today")]),
    fields=[F("name", required=True), F("amount", "Amount", "number", required=True),
            F("date", "Date", "date", default="today", required=True), F("note")])

GOP = dict(
    title="GOP Deductions", list="/guest/get_gop_list", add="/guest/add_gop", update="/guest/update_gop",
    delete="/guest/delete_gop/{id}",
    search=dict(path="/guest/search_gop_dates", fields=[F("date", "Date / period", default="month")]),
    fields=[F("name", required=True), F("amount", "Amount", "number", required=True),
            F("date", "Date", "date", default="today", required=True), F("note")])


# ======================================================================
# Payroll
# ======================================================================
def parse_lines(text):
    out = []
    for line in text.replace(";", "\n").splitlines():
        if "=" in line:
            n, a = line.split("=", 1)
            if n.strip():
                out.append({"name": n.strip(), "amount": to_float(a.strip())})
    return out


def lines_text(items):
    if isinstance(items, str):
        import json
        try:
            items = json.loads(items)
        except ValueError:
            return items
    return "\n".join("%s = %s" % (i.get("name"), i.get("amount")) for i in (items or []) if isinstance(i, dict))


class SalaryTemplateScreen(Screen):
    title = "Salary Templates"

    def __init__(self, parent, app):
        Screen.__init__(self, parent, app)
        self.header(buttons=[("Refresh", self.refresh)])
        pw = ttk.PanedWindow(self, orient="horizontal")
        pw.pack(fill="both", expand=True)
        self.table = TableView(pw, columns=["id", "name", "position", "gross", "deductions_total", "net"],
                               on_select=self.pick)
        pw.add(self.table, weight=3)
        right = ttk.LabelFrame(pw, text="Template", padding=8)
        pw.add(right, weight=2)
        self.form = Form(right, app, [F("name", "Template name", required=True),
                                      F("position", "Role / position", "combo", config.ALL_ROLES, required=True)])
        self.form.pack(fill="x")
        ttk.Label(right, text="Earnings (one per line:  Basic = 1500)").pack(anchor="w", pady=(6, 0))
        self.earn = tk.Text(right, height=6, font=("Segoe UI", 10))
        self.earn.pack(fill="x")
        ttk.Label(right, text="Deductions (one per line:  SSNIT = 82.5)").pack(anchor="w", pady=(6, 0))
        self.ded = tk.Text(right, height=5, font=("Segoe UI", 10))
        self.ded.pack(fill="x")
        b = ttk.Frame(right)
        b.pack(fill="x", pady=8)
        ttk.Button(b, text="Add new", style="Accent.TButton", command=self.add).pack(fill="x", pady=2)
        ttk.Button(b, text="Save changes", command=self.update).pack(fill="x", pady=2)
        ttk.Button(b, text="Delete", command=self.delete).pack(fill="x", pady=2)
        ttk.Button(b, text="Clear", command=self.clear).pack(fill="x", pady=2)
        self.sel = None

    def refresh(self):
        def ok(data):
            for t in data:
                e, d = t.get("earnings") or [], t.get("deductions") or []
                g = sum(to_float(x.get("amount")) for x in e if isinstance(x, dict))
                dd = sum(to_float(x.get("amount")) for x in d if isinstance(x, dict))
                t["gross"], t["deductions_total"], t["net"] = "%.2f" % g, "%.2f" % dd, "%.2f" % (g - dd)
            self.table.set_rows(data)
        self.bg(lambda: rows(self.api.get("/employee/get_salary_templates")), ok, msg="Loading templates...")

    def pick(self, r):
        self.sel = r
        self.form.set(r)
        self.earn.delete("1.0", "end")
        self.earn.insert("1.0", lines_text(r.get("earnings")))
        self.ded.delete("1.0", "end")
        self.ded.insert("1.0", lines_text(r.get("deductions")))

    def clear(self):
        self.sel = None
        self.form.clear()
        self.earn.delete("1.0", "end")
        self.ded.delete("1.0", "end")

    def _payload(self):
        err = self.form.validate()
        if err:
            messagebox.showwarning("Check", err)
            return None
        d = self.form.get()
        d["earnings"] = parse_lines(self.earn.get("1.0", "end"))
        d["deductions"] = parse_lines(self.ded.get("1.0", "end"))
        if not d["earnings"]:
            messagebox.showwarning("Check", "Add at least one earning line, e.g.  Basic = 1500")
            return None
        return d

    def _ok(self, _):
        self.clear()
        self.refresh()

    def add(self):
        d = self._payload()
        if d:
            self.bg(lambda: self.api.post("/employee/create_salary_template", d), self._ok, msg="Saving...")

    def update(self):
        if not self.sel:
            messagebox.showinfo("Select", "Select a template first.")
            return
        d = self._payload()
        if d:
            tid = self.sel["id"]
            self.bg(lambda: self.api.put("/employee/update_salary_template/%s" % tid, d), self._ok, msg="Saving...")

    def delete(self):
        if self.sel and messagebox.askyesno("Delete", "Delete template %s?" % self.sel.get("name")):
            tid = self.sel["id"]
            self.bg(lambda: self.api.delete("/employee/delete_salary_template/%s" % tid), self._ok, msg="Deleting...")


class SalaryPaymentScreen(Screen):
    title = "Make Salary Payment"

    def __init__(self, parent, app):
        Screen.__init__(self, parent, app)
        self.header(buttons=[("Refresh", self.refresh)])
        box = ttk.LabelFrame(self, text="Pay all employees on a template", padding=8)
        box.pack(fill="x")
        self.form = Form(box, app, [
            F("template", "Salary template", "combo",
              ("/employee/get_salary_templates", lambda r: "%s (%s) [#%s]" % (r.get("name"), r.get("position"), r.get("id"))),
              required=True),
            F("session", "Pay period (e.g. 2026-12)", default="month", required=True),
            F("payment_method", "Method", "combo", config.SALARY_METHODS, default="cash")], columns=3)
        self.form.pack(side="left")
        ttk.Button(box, text="Pay now", style="Green.TButton", command=self.pay).pack(side="left", padx=8, anchor="s")
        ttk.Label(self, text="Payment history", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(8, 0))
        self.table = TableView(self, columns=["id", "employee_name", "position", "gross_salary", "total_deductions",
                                              "net_salary", "session", "payment_method", "created_at"])
        self.table.pack(fill="both", expand=True)

    def refresh(self):
        self.bg(lambda: rows(self.api.get("/employee/salary_payment_history")), self.table.set_rows,
                msg="Loading payments...")

    def pay(self):
        err = self.form.validate()
        if err:
            messagebox.showwarning("Check", err)
            return
        d = self.form.get()
        tid = d["template"].rsplit("[#", 1)[-1].rstrip("]")
        if not messagebox.askyesno("Pay", "Pay salaries for %s using %s?\nThis is also recorded as expenses."
                                   % (d["session"], d["template"])):
            return
        payload = {"template_id": tid, "session": d["session"], "payment_method": d["payment_method"]}
        self.bg(lambda: self.api.post("/employee/bulk_pay_salary", payload),
                lambda r: (messagebox.showinfo("Payroll", "%s\nEmployees paid: %s" % (
                    (r or {}).get("message", ""), (r or {}).get("employees_paid", 0))), self.refresh()),
                msg="Paying salaries...")


# ======================================================================
# Reports
# ======================================================================
SALES_REPORT = dict(
    title="Sales Report", path="/guest/held_cart_report",
    params=[F("date_from", "From", "date", default="today"), F("date_to", "To", "date", default="today"),
            F("department", "Department", "combo", [""] + config.DEPARTMENTS),
            F("status", "Status", "combo", ["", "paid", "partial", "pending", "confirmed"]),
            F("waiter", "Staff", "combo", ("/user/get_users", "username")),
            F("method", "Method", "combo", [""] + config.PAYMENT_METHODS)],
    build=lambda v: dict(v, cashier=""))

PRINT_OUT = dict(
    title="Print Out Report", path="/guest/held_cart_report",
    params=[F("date_from", "From", "date", default="today"), F("date_to", "To", "date", default="today"),
            F("department", "Department", "combo", ["digital_printing", "large_format", "dtf", "uvdtf", "label"],
              default="digital_printing"),
            F("status", "Status", "combo", ["", "paid", "partial", "pending", "confirmed"])],
    build=lambda v: dict(v, waiter="", cashier="", method=""))

PRINT_LOG = dict(
    title="Print Log", path="/guest/print_job_report",
    params=[F("date_from", "From", "date", default="today"), F("date_to", "To", "date", default="today"),
            F("printer"), F("computer"), F("user"), F("document")],
    build=lambda v: dict(v, ignore_test_pages=True))

BALANCE_SHEET = dict(
    title="Balance Sheet", path="/guest/balance_sheet",
    params=[F("from_date", "From", "date", default="month_start"), F("to_date", "To", "date", default="today")])

TAX_DASHBOARD = dict(title="Tax Dashboard", path="/guest/tax_report", method="GET",
                     params=[F("date_from", "From", "date", default="month_start"),
                             F("date_to", "To", "date", default="today"),
                             F("waiter", "Staff", "combo", ("/user/get_users", "username")),
                             F("status", "Status", "combo", ["", "paid", "pending", "partial"])])

MESSAGE_REPORT = dict(
    title="SMS Report", params=[], overview=False,
    parts=[("Bundle", "GET", "/guest/get_remaining_bundle", None),
           ("Messages sent", "GET", "/guest/get_messages_sent", None),
           ("Bundle history", "GET", "/guest/get_sms_bundle_history", None)])


def _budget_period(v):
    return {"date": v["period"], "year": v["period"][:4]}


BUDGET_REPORT = dict(
    title="Budget Report", params=[F("period", "Period (YYYY or YYYY-MM)", default="year", required=True)],
    parts=[("Income budget", "POST", "/guest/search_income_budget_dates", _budget_period),
           ("Expense budget", "POST", "/guest/search_expense_budget_dates", _budget_period)])

DETAILED_SUMMARY = dict(
    title="Detailed Summary", params=DATE_RANGE,
    parts=[("Sales orders", "POST", "/guest/search_held_order_dates_two", two),
           ("Most ordered items", "POST", "/guest/search_most_item_two", two),
           ("Top staff", "POST", "/guest/search_most_attendant_two", two),
           ("Income", "POST", "/guest/search_income_dates_two", two),
           ("Expenses", "POST", "/guest/search_expense_dates_two", two),
           ("Attendance", "POST", "/guest/search_attendance_dates_two", two),
           ("Purchases", "POST", "/guest/search_purchase_date_two", two),
           ("Order items", "POST", "/guest/search_order_dates_two", two),
           ("Received items", "POST", "/guest/search_recieve_date_two", two),
           ("Returns", "POST", "/guest/search_return_date_two", two),
           ("Stock", "POST", "/guest/search_stock_date_two", two),
           ("Stock usage", "POST", "/guest/search_stock_usage_two", two)])


def _profit(parts):
    tot = {}
    for name, res, err in parts:
        s = 0.0
        for r in rows(res):
            if isinstance(r, dict):
                s += to_float(r.get("amount", r.get("total")))
        tot[name] = s
    inc, exp, gop = tot.get("Income", 0), tot.get("Expenses", 0), tot.get("GOP deductions", 0)
    return "Income %s  -  Expenses %s  -  GOP %s  =  Net %s" % (money(inc), money(exp), money(gop),
                                                                money(inc - exp - gop))


FINANCIAL_OVERVIEW = dict(
    title="Financial Overview", params=DATE_RANGE, summary=_profit,
    parts=[("Income", "POST", "/guest/search_income_dates_two", two),
           ("Expenses", "POST", "/guest/search_expense_dates_two", two),
           ("GOP deductions", "GET", "/guest/get_gop_list", None)])

GENERAL_LEDGER = dict(
    title="General Ledger", params=DATE_RANGE,
    parts=[("Income", "POST", "/guest/search_income_dates_two", two),
           ("Expenses", "POST", "/guest/search_expense_dates_two", two),
           ("Purchases", "POST", "/guest/search_purchase_date_two", two)])

RECEIVABLE = dict(
    title="Accounts Receivable", params=DATE_RANGE,
    parts=[("Orders", "POST", "/guest/search_held_order_dates_two", two)])


# ======================================================================
# Inventory
# ======================================================================
def _purchase(d):
    q, p = to_float(d.get("quantity")), to_float(d.get("unit_price"))
    d["total_cost"] = "%.2f" % (q * p)
    d["unitPrice"] = d.get("unit_price")
    return d


def _ask_return(screen, r):
    d = FormDialog(screen, screen.app, "Return request for %s" % r.get("item", ""), [
        F("quantity", "Quantity to return", "number", default=r.get("quantity") or "", required=True),
        F("reason", "Reason", required=True)]).result
    if not d:
        return None
    payload = {"id": r["id"], "item": r.get("item"), "quantity": d["quantity"], "reason": d["reason"]}
    return lambda: screen.api.post("/guest/add_return_request", payload)


PURCHASE_REQUEST = dict(
    title="Purchase Request", list="/guest/get_purchase_list", add="/guest/add_purchase",
    update="/guest/update_purchase", delete="/guest/delete_purchase/{id}", payload=_purchase,
    columns=["id", "item", "quantity", "unit_price", "total_cost", "department", "store", "status",
             "requested_by", "approved_by", "created_date"],
    actions=[("Approve", lambda s, r: (lambda: s.api.put("/guest/approve_purchase", {"id": r["id"]}))
              if messagebox.askyesno("Approve", "Approve purchase #%s?" % r["id"]) else None)],
    fields=[F("item", "Item", "combo", ITEMS, required=True),
            F("quantity", "Quantity", "number", required=True),
            F("unit_price", "Unit price", "number", required=True),
            F("department", "Department", "combo", DEPTS), F("store", "Store", "combo", STORES)])

PURCHASE_ORDER = dict(
    title="Purchase Orders", list="/guest/get_order_list", delete="/guest/delete_purchase/{id}",
    columns=["id", "item", "quantity", "unit_price", "total_cost", "department", "store", "status",
             "approved_by", "created_date"],
    actions=[("Create return request", _ask_return)])

RECEIVED = dict(
    title="Received Items", list="/guest/get_received", add="/guest/add_received_item",
    update="/guest/update_received_item", delete="/guest/delete_received_item/{id}",
    search=dict(path="/guest/search_received_dates",
                fields=[F("date", "From", "date", default="month_start"), F("datetwo", "To", "date", default="today")]),
    fields=[F("name", "Item", "combo", ITEMS, required=True), F("quantity", "Quantity", "number", required=True),
            F("expired_date", "Expiry date", "date"), F("store", "Store", "combo", STORES),
            F("category", "Category", "combo", CATS)])

RETURNS = dict(
    title="Return Requests", list="/guest/get_return_request",
    actions=[("Approve return", lambda s, r: (lambda: s.api.put("/guest/approve_return_request",
                                                               {"id": r["id"], "item_id": r.get("item_id")}))
              if messagebox.askyesno("Approve", "Approve return #%s?" % r["id"]) else None)])

EXPIRY = dict(title="Expiring Items", path="/guest/get_expiry", method="GET", params=[])

VOUCHER = dict(title="Purchase Voucher", path="/guest/get_purchase_by_cart/{cart_id}", method="GET",
               params=[F("cart_id", "Purchase / cart number", required=True)], auto=False)

STOCK = dict(
    title="Manage Stock", list="/guest/get_stock_list", add="/guest/add_stock", update="/guest/update_stock",
    delete="/guest/delete_stock/{id}",
    fields=[F("name", "Item", "combo", ITEMS, required=True), F("quantity", "Quantity", "number", required=True),
            F("store", "Store", "combo", STORES, required=True), F("category", "Category", "combo", CATS)])

TRANSFER = dict(
    title="Transfer Stock", list="/guest/get_stock_transfer", add="/guest/add_stock_transfer",
    update="/guest/update_stock_transfer", delete="/guest/delete_stock_transfer/{id}",
    fields=[F("name", "Item", "combo", ITEMS, required=True), F("quantity", "Quantity", "number", required=True),
            F("department", "To department", "combo", DEPTS, required=True), F("description", "Note")])

TRANSFER_OUT = dict(
    title="Transfer Out", list="/guest/get_stock_transfer_outside", add="/guest/add_stock_transfer_outside",
    update="/guest/update_stock_transfer_outside", delete="/guest/delete_stock_transfer/{id}",
    fields=[F("name", "Item", "combo", ITEMS, required=True), F("quantity", "Quantity", "number", required=True),
            F("department", "To (branch / place)", required=True), F("description", "Note")])

STOCK_USAGE = dict(title="Stock Usage", path="/guest/search_stock_usage_two", params=DATE_RANGE, build=two)


# ======================================================================
# Settings
# ======================================================================
ACCOUNT_GROUPS = dict(
    title="Account Groups", list="/guest/get_account_group_list", add="/guest/add_account_group",
    update="/guest/update_account_group", delete="/guest/delete_account_group/{id}",
    fields=[F("name", required=True), F("subcategory", "Sub-category")])

ACCOUNTS = dict(
    title="Accounts", list="/guest/get_account_list", add="/guest/add_account", update="/guest/update_account",
    delete="/guest/delete_account/{id}",
    fields=[F("name", required=True), F("subcategory", "Group", "combo", GROUPS),
            F("amount", "Opening amount", "number", default="0")])

ITEMS_SPEC = dict(
    title="Items", list="/guest/get_item_list", add="/guest/add_item", update="/guest/update_item",
    delete="/guest/delete_item/{id}",
    payload=lambda d: dict(d, whole_price=d.get("whole_price") or d.get("price"), wholesale=d.get("wholesale") or "no"),
    columns=["id", "name", "category", "price", "whole_price", "quantity", "is_vip", "unit", "family"],
    fields=[F("name", required=True), F("price", "Price", "number", required=True),
            F("whole_price", "VIP / wholesale price", "number"),
            F("wholesale", "VIP / wholesale only item", "combo", ["no", "yes"], default="no"),
            F("unit", "Unit", "combo", UNITS),
            F("category", "Category", "combo", CATS), F("family", "Family / department", "combo", FAMS),
            F("description")])


def _simple(title, base):
    return dict(title=title, list="/guest/get_%s_list" % base, add="/guest/add_%s" % base,
                update="/guest/update_%s" % base, delete="/guest/delete_%s/{id}" % base,
                extra={"price": ""}, fields=[F("name", required=True), F("description")])


CATEGORIES = _simple("Item Categories", "category")
UNITS_SPEC = _simple("Item Units", "unit")
FAMILIES = _simple("Item Families", "family")

STORES_SPEC = dict(
    title="Stores", list="/guest/get_store_list", add="/guest/add_store", update="/guest/update_store",
    delete="/guest/delete_store/{id}",
    fields=[F("name", required=True), F("category", "Category", "combo", CATS), F("description")])

VENDORS_SPEC = dict(
    title="Vendors", list="/guest/get_vendor_list", add="/guest/add_vendor", update="/guest/update_vendor",
    delete="/guest/delete_vendor/{id}", fields=[F("name", required=True), F("phone"), F("address")])

TAX_RATES = dict(
    title="Tax Rates", list="/guest/tax_rates", add="/guest/tax_rates", update="/guest/tax_rates/{id}",
    delete="/guest/tax_rates/{id}",
    payload=lambda d: dict(d, rate=to_float(d.get("rate")), display_order=int(to_float(d.get("display_order"), 0))),
    columns=["id", "name", "short_code", "rate", "applies_to", "is_active", "display_order", "description"],
    fields=[F("name", required=True), F("short_code", "Short code"), F("rate", "Rate %", "number", required=True),
            F("applies_to", "Applies to", "combo", ["all"] + config.DEPARTMENTS, default="all"),
            F("display_order", "Display order", "number", default="0"), F("is_active", "Active", "check", default=True),
            F("description")])


class TaxConfigScreen(Screen):
    title = "Tax Settings"

    def __init__(self, parent, app):
        Screen.__init__(self, parent, app)
        self.header()
        box = ttk.LabelFrame(self, text="General tax settings", padding=8)
        box.pack(fill="x")
        self.form = Form(box, app, [
            F("tax_number", "Tax ID / TIN"),
            F("tax_inclusive", "Prices already include tax", "check"),
            F("show_tax_on_receipt", "Show tax on receipt", "check", default=True),
            F("rounding_mode", "Rounding", "combo", ["half_up", "floor", "ceil"], default="half_up"),
            F("rounding_places", "Decimal places", "number", default="2")], columns=5)
        self.form.pack(fill="x")
        ttk.Button(box, text="Save settings", style="Accent.TButton", command=self.save).pack(anchor="e", pady=6)
        rates = ttk.Frame(self)
        rates.pack(fill="both", expand=True, pady=(8, 0))
        self.rates = CrudScreen(rates, app, TAX_RATES)
        self.rates.pack(fill="both", expand=True)

    def refresh(self):
        def ok(r):
            if isinstance(r, dict):
                self.form.set(r.get("config") if isinstance(r.get("config"), dict) else r)
        self.bg(lambda: self.api.get("/guest/tax_config"), ok, msg="Loading tax settings...")
        self.rates.refresh()

    def save(self):
        d = self.form.get()
        d["rounding_places"] = int(to_float(d["rounding_places"], 2))
        self.bg(lambda: self.api.put("/guest/tax_config", d),
                lambda _: messagebox.showinfo("Tax", "Tax settings saved"), msg="Saving...")


# ======================================================================
# menu  (group, label, key, factory)
# ======================================================================
def crud(spec):
    return lambda p, a: CrudScreen(p, a, spec)


def report(spec):
    return lambda p, a: ReportScreen(p, a, spec)


def multi(spec):
    return lambda p, a: MultiReportScreen(p, a, spec)


class AuditLogScreen(Screen):
    """Everything users did on the website, the Android app and the desktop app (chat left out).
    Recorded by the server; admin, superadmin, auditor and support can open it."""
    title = "Audit Logs"
    VIEW_ROLES = ("admin", "superadmin", "auditor", "support")
    COLUMNS = ["time", "user", "role", "action", "record", "details", "from", "result"]

    def __init__(self, parent, app):
        Screen.__init__(self, parent, app)
        self.header(buttons=[("View details", self.view), ("Refresh", self.refresh)])
        self.page, self.per, self.total = 1, 100, 0
        self.users = {}
        f = ttk.Frame(self)
        f.pack(fill="x", pady=(0, 4))
        ttk.Label(f, text="From").pack(side="left")
        self.d_from = tk.StringVar(value=today())
        DateEntry(f, textvariable=self.d_from, width=11).pack(side="left", padx=(4, 8))
        ttk.Label(f, text="To").pack(side="left")
        self.d_to = tk.StringVar(value=today())
        DateEntry(f, textvariable=self.d_to, width=11).pack(side="left", padx=(4, 8))
        ttk.Label(f, text="User").pack(side="left")
        self.user_cb = ttk.Combobox(f, width=22, state="readonly", values=["All users"])
        self.user_cb.set("All users")
        self.user_cb.pack(side="left", padx=(4, 8))
        ttk.Label(f, text="Role").pack(side="left")
        self.role_cb = ttk.Combobox(f, width=14, state="readonly", values=["All"])
        self.role_cb.set("All")
        self.role_cb.pack(side="left", padx=(4, 8))
        f2 = ttk.Frame(self)
        f2.pack(fill="x", pady=(0, 6))
        ttk.Label(f2, text="From app").pack(side="left")
        self.src_cb = ttk.Combobox(f2, width=12, state="readonly", values=["All", "web", "desktop", "android app"])
        self.src_cb.set("All")
        self.src_cb.pack(side="left", padx=(4, 8))
        ttk.Label(f2, text="Result").pack(side="left")
        self.res_cb = ttk.Combobox(f2, width=10, state="readonly", values=["All", "Succeeded", "Failed"])
        self.res_cb.set("All")
        self.res_cb.pack(side="left", padx=(4, 8))
        ttk.Label(f2, text="Search").pack(side="left")
        self.q = ttk.Entry(f2, width=26)
        self.q.pack(side="left", padx=(4, 6))
        self.q.bind("<Return>", lambda e: self.search())
        ttk.Button(f2, text="Search", style="Accent.TButton", command=self.search).pack(side="left")
        ttk.Button(f2, text="Next ▶", command=lambda: self.go(1)).pack(side="right")
        ttk.Button(f2, text="◀ Prev", command=lambda: self.go(-1)).pack(side="right", padx=4)
        self.count = ttk.Label(f2, text="")
        self.count.pack(side="right", padx=8)
        for cb in (self.user_cb, self.role_cb, self.src_cb, self.res_cb):
            cb.bind("<<ComboboxSelected>>", lambda e: self.search())
        self.table = TableView(self, columns=self.COLUMNS, on_double=lambda r: self.view())
        self.table.pack(fill="both", expand=True)
        self.rows = []

    def allowed(self):
        return self.api.has_role(*self.VIEW_ROLES)

    def on_show(self):
        if not self._loaded:
            self._loaded = True
            if self.allowed():
                self.load_users()
            self.refresh()

    def load_users(self):
        def ok(res):
            users = [u for u in rows(res) if isinstance(u, dict)]
            self.users = {}
            for u in users:
                name = ("%s %s" % (u.get("firstname") or "", u.get("lastname") or "")).strip() or u.get("username")
                self.users["%s (%s)" % (name, u.get("username"))] = u.get("id")
            self.user_cb.configure(values=["All users"] + sorted(self.users, key=str.lower))
            self.role_cb.configure(values=["All"] + sorted({str(u.get("roles")) for u in users if u.get("roles")}))
        self.bg(lambda: self.api.get("/user/get_users"), ok, msg="Loading users...", err=lambda e: None)

    def search(self):
        self.page = 1
        self.refresh()

    def go(self, step):
        last = max(1, (self.total + self.per - 1) // self.per)
        new = min(last, max(1, self.page + step))
        if new != self.page:
            self.page = new
            self.refresh()

    def params(self):
        p = {"date_from": self.d_from.get(), "date_to": self.d_to.get(), "page": self.page, "per_page": self.per}
        if self.users.get(self.user_cb.get()):
            p["user_id"] = self.users[self.user_cb.get()]
        if self.role_cb.get() not in ("", "All"):
            p["role"] = self.role_cb.get()
        if self.src_cb.get() not in ("", "All"):
            p["source"] = self.src_cb.get()
        if self.res_cb.get() == "Failed":
            p["result"] = "failed"
        elif self.res_cb.get() == "Succeeded":
            p["result"] = "ok"
        if self.q.get().strip():
            p["q"] = self.q.get().strip()
        return p

    def refresh(self):
        if not self.allowed():
            self.count.config(text="Only admin, auditor or support can view the audit log.")
            self.table.set_rows([])
            return
        path = "/user/audit_logs?" + urllib.parse.urlencode(self.params())

        def ok(res):
            res = res if isinstance(res, dict) else {}
            self.total = int(res.get("total") or 0)
            self.rows = [r for r in (res.get("rows") or []) if isinstance(r, dict)]
            data = []
            for n, r in enumerate(self.rows):
                who = r.get("name") or r.get("username") or "(not signed in)"
                if r.get("impersonated_by"):
                    who += "  [by %s]" % r.get("impersonated_by")
                data.append({
                    "time": show_when(r.get("at")), "user": who, "role": r.get("role") or "",
                    "action": r.get("action") or r.get("path"), "record": r.get("record_id") or "",
                    "details": (r.get("details") or "")[:160],
                    "from": (r.get("source") or "") + (" (offline)" if r.get("queued_at") else ""),
                    "result": "OK" if r.get("ok") else "Failed (%s)" % r.get("status"), "_i": n})
            self.table.set_rows(data)
            start = (self.page - 1) * self.per + 1 if self.total else 0
            self.count.config(text="%d-%d of %d" % (start, start + len(data) - 1 if data else 0, self.total))
        self.bg(lambda: self.api.get(path), ok, msg="Loading audit log...")

    def view(self):
        sel = self.table.selected()
        if not sel:
            return
        i = sel.get("_i", -1)
        r = self.rows[i] if isinstance(i, int) and 0 <= i < len(self.rows) else None
        if r is None:
            return
        d = dict(r)
        d["at"] = show_when(r.get("at"))
        if r.get("queued_at"):
            d["note"] = "Made offline on the desktop at %s and sent when the internet came back." % r["queued_at"]
        DetailWindow(self, d, title="Audit entry #%s" % r.get("id"))


ADMIN_MENU = [
    ("", "Dashboard", "dashboard", DashboardScreen),
    ("User", "Users", "users", crud(USERS)),
    ("User", "Sessions", "sessions", SessionsScreen),
    ("User", "Audit Logs", "audit_logs", AuditLogScreen),
    ("SMS Center", "Bulk Message", "bulk", BulkMessageScreen),
    ("SMS Center", "SMS Report", "sms_report", multi(MESSAGE_REPORT)),
    ("SMS Center", "Customers", "customers", crud(CUSTOMERS)),
    ("Employee", "All Employees", "employees", crud(EMPLOYEES)),
    ("Employee", "Attendance", "attendance", crud(ATTENDANCE)),
    ("Employee", "Departments", "departments", crud(DEPARTMENTS)),
    ("Finance", "Budget", "budget", crud(BUDGET)),
    ("Finance", "Expenses", "expenses", crud(EXPENSES)),
    ("Finance", "Income", "income", crud(INCOME)),
    ("Payroll", "Salary Templates", "salary_templates", SalaryTemplateScreen),
    ("Payroll", "Make Payment", "salary_payment", SalaryPaymentScreen),
    ("Payroll", "GOP Deductions", "gop", crud(GOP)),
    ("Payroll", "Balance Sheet", "balance_sheet", report(BALANCE_SHEET)),
    ("General Ledger", "Financial Overview", "fin_overview", multi(FINANCIAL_OVERVIEW)),
    ("General Ledger", "General Ledger", "ledger", multi(GENERAL_LEDGER)),
    ("General Ledger", "Accounts Receivable", "receivable", multi(RECEIVABLE)),
    ("Reports", "Sales", "sales_report", lambda p, a: __import__("screens_salesreport").SalesReportScreen(p, a)),
    ("Reports", "Budget", "budget_report", multi(BUDGET_REPORT)),
    ("Reports", "Detailed Summary", "detailed", multi(DETAILED_SUMMARY)),
    ("Reports", "Print Out Report", "print_out", report(PRINT_OUT)),
    ("Reports", "Print Log", "print_log", report(PRINT_LOG)),
    ("Inventory", "Purchase Request", "purchase_request", crud(PURCHASE_REQUEST)),
    ("Inventory", "Purchase Order", "purchase_order", crud(PURCHASE_ORDER)),
    ("Inventory", "Received Items", "received", crud(RECEIVED)),
    ("Inventory", "Expiring Items", "expiry", report(EXPIRY)),
    ("Inventory", "Return Request", "returns", crud(RETURNS)),
    ("Inventory", "Purchase Voucher", "voucher", report(VOUCHER)),
    ("Stock", "Manage Stock", "stock", crud(STOCK)),
    ("Stock", "Transfer Stock", "transfer", crud(TRANSFER)),
    ("Stock", "Transfer Out", "transfer_out", crud(TRANSFER_OUT)),
    ("Stock", "Stock Usage", "stock_usage", report(STOCK_USAGE)),
    ("Settings", "Account Groups", "account_groups", crud(ACCOUNT_GROUPS)),
    ("Settings", "Accounts", "accounts", crud(ACCOUNTS)),
    ("Settings", "Tax Dashboard", "tax_dashboard", report(TAX_DASHBOARD)),
    ("Settings", "Tax Settings", "tax_settings", TaxConfigScreen),
    ("Settings", "Items", "items", crud(ITEMS_SPEC)),
    ("Settings", "Item Categories", "categories", crud(CATEGORIES)),
    ("Settings", "Item Units", "units", crud(UNITS_SPEC)),
    ("Settings", "Item Families", "families", crud(FAMILIES)),
    ("Settings", "Stores", "stores", crud(STORES_SPEC)),
    ("Settings", "Company / Receipt Setup", "company_setup", lambda p, a: CompanySetupScreen(p, a)),
    ("Settings", "Vendors", "vendors", crud(VENDORS_SPEC)),
]
