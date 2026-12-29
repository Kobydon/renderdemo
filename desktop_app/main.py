"""
AssempaFie Graphics Desktop - Tkinter desktop version of the Asempa web app.

* Uses the ONLINE server and database whenever there is internet.
* Keeps working without internet: lists come from the copy saved on this computer
  and changes are queued, then synced automatically (no duplicates).
* Python 3.7+ and no extra packages.

Run:   python main.py
"""
import sys
import time
import queue
import threading
import datetime
import os
import traceback
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog

import config
from api_client import ApiClient, AuthError
import screens_sales as S
import screens_board as B
import screens_chat as CH
import calls as CALLS
import company
import calculator
import festive
import screens_admin as A
import screens_more as M


# ======================================================================
# menus per role (same landing rules as the website's sign-in page)
# ======================================================================
PRODUCTION = [
    (("digital_printing",), "Digital Printing Jobs", "q_digital",
     "/guest/get_helding_orders", "/guest/get_helding_ordersa", "full"),
    (("large_format", "bartender"), "Large Format Jobs", "q_large",
     "/guest/get_helding_orders_drinks", "/guest/get_helding_orders_processed_drinks", "basic"),
    (("dtf",), "DTF Jobs", "q_dtf",
     "/guest/get_helding_orders_dtf", "/guest/get_helding_orders_dtf_processed", "basic"),
    (("uvdtf",), "UV DTF Jobs", "q_uvdtf",
     "/guest/get_helding_orders_dtf_uv", "/guest/get_helding_orders_uvdtf_processed", "basic"),
    (("label",), "Label Jobs", "q_label",
     "/guest/get_helding_orders_label", "/guest/get_helding_orders_label_processed", "basic"),
]


_DEPT_OF = {"q_digital": "digital_printing", "q_large": "large_format", "q_dtf": "dtf",
            "q_uvdtf": "uvdtf", "q_label": "label"}


def _queue(title, inc, done, procs, key=None):
    return lambda p, a: S.DeptQueueScreen(p, a, title, inc, done, procs, dept=_DEPT_OF.get(key))


def build_menu(api):
    """Every role's menu, with Live Chat as its own line near the top (2nd, so the first
    screen after sign-in stays the same)."""
    # Live Chat is not a menu page any more: it opens from the round 💬 button at the
    # bottom right of every screen, like the website's chat bubble.
    return _role_menu(api)


def _role_menu(api):
    sales = [("Sales", "POS / Sell", "pos", S.PosScreen),
             ("Sales", "Pending Orders", "pending", S.PendingScreen),
             ("Sales", "Track Order", "track", S.TrackOrderScreen)]
    prod_all = [("Production", t, k, _queue(t, i, d, p, k)) for roles, t, k, i, d, p in PRODUCTION]
    dispatch = [("Production", "Dispatch & Delivery", "dispatch", S.DispatchScreen)]
    board = [("Production", "Production Board", "board", B.ProductionBoardScreen)]
    me = [("Account", "My Profile", "profile", A.ProfileScreen),
          ("Account", "Offline Sync", "sync", S.SyncScreen)]

    if api.has_role(*config.SUPPORT_ROLES) and not api.is_admin():
        # Support: the admin pages that have nothing to do with sales or money
        return [("", "Track Order", "track", S.TrackOrderScreen)] + board + [
                ("User", "Users", "users", A.crud(A.USERS)),
                ("User", "Audit Logs", "audit_logs", A.AuditLogScreen),
                ("SMS Center", "Bulk Message", "bulk", A.BulkMessageScreen),
                ("SMS Center", "SMS Report", "sms_report", A.multi(A.MESSAGE_REPORT)),
                ("SMS Center", "Customers", "customers", A.crud(dict(A.CUSTOMERS, actions=[]))),
                ("Employee", "All Employees", "employees", A.crud(A.EMPLOYEES)),
                ("Employee", "Attendance", "attendance", A.crud(A.ATTENDANCE)),
                ("Employee", "Departments", "departments", A.crud(A.DEPARTMENTS)),
                ("Staff", "To-do List", "todo", A.crud(M.TODO)),
                ("Settings", "Item Categories", "categories", A.crud(A.CATEGORIES)),
                ("Settings", "Item Units", "units", A.crud(A.UNITS_SPEC)),
                ("Settings", "Item Families", "families", A.crud(A.FAMILIES)),
                ("Settings", "Stores", "stores", A.crud(A.STORES_SPEC)),
                ("Settings", "Company / Receipt Setup", "company_setup", lambda p, a: A.CompanySetupScreen(p, a))] + me
    if api.is_admin():
        more = [m for m in M.MORE_MENU if m[0] != "Hotel"]      # Hotel pages hidden (code kept)
        return A.ADMIN_MENU[:1] + sales + prod_all + board + dispatch + A.ADMIN_MENU[1:] + more + me
    if api.has_role(*config.CUSTOMER_ROLES):
        return [("", "Shop", "shop", lambda p, a: S.PosScreen(p, a, customer_mode=True)),
                ("", "My Orders", "my_orders", lambda p, a: S.OrdersListScreen(
                    p, a, "My Orders", "/guest/get_helding_orders_customers",
                    ["id", "order_number", "total", "balance", "paid_status", "status", "delivery_status",
                     "created_at"])),
                ("", "My Payments", "my_payments", lambda p, a: S.OrdersListScreen(
                    p, a, "My Payments", "/guest/get_customer_payments", kind="payments")),
                ("", "Track Order", "track", S.TrackOrderScreen)] + me
    if api.has_role(*config.GIVER_ROLES):
        return dispatch + board + [("", "Track Order", "track", S.TrackOrderScreen)] + me     # board: view only
    mine = [("Production", t, k, _queue(t, i, d, p, k)) for roles, t, k, i, d, p in PRODUCTION
            if api.has_role(*roles)]
    if mine:
        return mine + board + [("", "Track Order", "track", S.TrackOrderScreen)] + me
    # waiters / sales / online / cashier and anyone else
    return sales + [("Sales", "Customers", "customers", A.crud(A.CUSTOMERS)),
                    ("Sales", "Sessions", "sessions", A.SessionsScreen)] + me


# ======================================================================
# error log - every unexpected error is written to errors.log in this folder
# ======================================================================
def log_error(where, err=None):
    text = "%s  %s\n%s\n" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), where,
                              traceback.format_exc() if err is None or err is True else
                              "".join(traceback.format_exception(type(err), err, err.__traceback__)))
    for folder in (os.path.dirname(os.path.abspath(__file__)), None):
        try:
            if folder is None:
                from local_store import data_dir
                folder = data_dir()
            with open(os.path.join(folder, "errors.log"), "a", encoding="utf-8") as fh:
                fh.write(text + "-" * 70 + "\n")
            return
        except Exception:
            continue


# ======================================================================
# application window
# ======================================================================
class App(tk.Tk):
    def __init__(self):
        tk.Tk.__init__(self)
        self.title(config.APP_TITLE)
        try:      # company logo as the window icon (works for run.bat and the installed .exe)
            here = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
            self.iconbitmap(os.path.join(here, "assempa.ico"))
        except Exception:
            pass
        self.geometry("1320x780")
        self.minsize(1050, 640)
        try:
            self.state("zoomed")
        except tk.TclError:
            pass
        self.api = ApiClient()
        self._err_last, self._err_at, self._err_open = "", 0.0, False
        self.report_callback_exception = self._report_error
        self._queue = queue.Queue()
        self._busy = 0
        self._asking_login = False
        self.chat_notifier = None
        self.calls = None
        self._admin_session = None       # set while an admin is logged in as another user
        self._setup_style()

        bar = tk.Frame(self, bg="#1f2937")
        bar.pack(side="bottom", fill="x")
        self.online_lbl = tk.Label(bar, text="● Checking...", fg="#eab308", bg="#1f2937",
                                   font=("Segoe UI", 9, "bold"))
        self.online_lbl.pack(side="left", padx=8, pady=3)
        self.sync_lbl = tk.Label(bar, text="", fg="#fbbf24", bg="#1f2937", font=("Segoe UI", 9, "bold"),
                                 cursor="hand2")
        self.sync_lbl.pack(side="left", padx=8)
        self.sync_lbl.bind("<Button-1>", lambda e: self.show_screen("sync"))
        self.status_lbl = tk.Label(bar, text="", fg="#e5e7eb", bg="#1f2937", font=("Segoe UI", 9))
        self.status_lbl.pack(side="left", padx=8)
        self.user_lbl = tk.Label(bar, text="", fg="#e5e7eb", bg="#1f2937", font=("Segoe UI", 9))
        self.user_lbl.pack(side="right", padx=8)

        self.container = ttk.Frame(self)
        self.container.pack(fill="both", expand=True)
        self.current = None
        self.after(100, self._poll_queue)
        self._health_loop()
        self.update_waiting()
        self.show_login()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    @property
    def screens(self):
        return getattr(self.current, "screens", {})

    def show_screen(self, key):
        if isinstance(self.current, Shell):
            return self.current.show(key)
        return None

    def _setup_style(self):
        s = ttk.Style(self)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure(".", font=("Segoe UI", 10))
        s.configure("Header.TLabel", font=("Segoe UI", 18, "bold"))
        s.configure("Big.TLabel", font=("Segoe UI", 14, "bold"))
        s.configure("Accent.TButton", font=("Segoe UI", 10, "bold"), foreground="white", background="#2563eb")
        s.map("Accent.TButton", background=[("active", "#1d4ed8")])
        s.configure("Green.TButton", font=("Segoe UI", 10, "bold"), foreground="white", background="#16a34a")
        s.map("Green.TButton", background=[("active", "#15803d")])
        s.configure("Treeview", rowheight=24)
        s.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))
        s.configure("Side.Treeview", rowheight=28, background="#111827", fieldbackground="#111827",
                    foreground="#e5e7eb", font=("Segoe UI", 10))
        s.map("Side.Treeview", background=[("selected", "#2563eb")], foreground=[("selected", "white")])

    # ------------------------------------------------------ background work
    def run_bg(self, func, on_ok=None, on_err=None, msg="Working..."):
        self._busy += 1
        if msg:
            self.set_status(msg)
            self.config(cursor="watch")

        def worker():
            try:
                res = func()
                self._queue.put((on_ok, res, None, on_err, self.api.last_cache_time))
            except Exception as e:
                self._queue.put((on_ok, None, e, on_err, None))
        threading.Thread(target=worker, daemon=True).start()

    def _poll_queue(self):
        try:
            while True:
                ok, res, err, on_err, cached = self._queue.get_nowait()
                if ok == "__health__":
                    self._set_online(res)
                    continue
                if ok == "__sync__":
                    self._sync_done(res)
                    continue
                self._busy = max(0, self._busy - 1)
                if self._busy == 0:
                    self.config(cursor="")
                    self.set_status("")
                if err is not None:
                    self.handle_error(err, on_err)
                    continue
                if cached:
                    self.set_status("Offline - showing data saved on this computer at %s"
                                    % datetime.datetime.fromtimestamp(cached).strftime("%d %b %H:%M"))
                if isinstance(res, dict) and res.get("queued"):
                    self.update_waiting()
                if ok:
                    try:
                        ok(res)
                    except tk.TclError as e:
                        log_error("showing loaded data", True)
                        if "invalid command name" not in str(e):     # not just a closed window
                            messagebox.showerror("Error", "Could not show the data: %s\n\n"
                                                 "Details were saved to errors.log" % e)
                    except Exception as e:
                        log_error("showing loaded data", True)
                        messagebox.showerror("Error", "%s\n\nDetails were saved to errors.log" % e)
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)

    def handle_error(self, err, on_err=None):
        log_error("loading data", err)
        self.update_waiting()
        if isinstance(err, AuthError) and self.api.token and not self.api.offline_login:
            self.ask_relogin()
            return
        if on_err:
            on_err(err)
        else:
            messagebox.showerror("Error", str(err))

    def set_status(self, text):
        self.status_lbl.config(text=text)

    def chat_unread(self, n):
        """Show the number of unread chat messages on the round chat button."""
        if isinstance(self.current, Shell):
            self.current.set_chat_badge(n)

    def chat_open(self):
        return isinstance(self.current, Shell) and self.current.chat_is_open()

    def _stop_chat(self):
        if self.chat_notifier:
            self.chat_notifier.stop()
            self.chat_notifier = None
        if self.calls:
            self.calls.stop()
            self.calls = None

    # ------------------------------------------------------ online + sync
    def _health_loop(self):
        api = self.api

        def worker():
            ok = api.health()
            self._queue.put(("__health__", ok, None, None, None))
            if ok and api.token:
                if api.offline_login:
                    api.relogin_online()
                if api.waiting():
                    self._queue.put(("__sync__", api.sync(), None, None, None))
        threading.Thread(target=worker, daemon=True).start()
        self.after(config.HEALTH_CHECK_EVERY * 1000, self._health_loop)

    def sync_now(self):
        api = self.api

        def worker():
            ok = api.health()
            self._queue.put(("__health__", ok, None, None, None))
            if not ok:
                self._queue.put(("__sync__", "offline", None, None, None))
                return
            if api.offline_login:
                api.relogin_online()
            self._queue.put(("__sync__", api.sync(), None, None, None))
        self.set_status("Syncing...")
        threading.Thread(target=worker, daemon=True).start()

    def _sync_done(self, res):
        self.set_status("")
        if res == "offline":
            messagebox.showinfo("Sync", "Still no internet. Changes stay safely on this computer.")
        else:
            sent, failed, needs_login = res
            if sent:
                self.set_status("%d change(s) sent to the online database" % sent)
                for s in self.screens.values():
                    if hasattr(s, "_loaded") and s._loaded and s.winfo_ismapped():
                        try:
                            s.refresh()
                        except Exception:
                            pass
            if failed:
                messagebox.showwarning("Sync", "%d change(s) were refused by the server. "
                                               "See Offline Sync for details." % failed)
            if needs_login:
                self.ask_relogin()
        self.update_waiting()
        sync = self.screens.get("sync")
        if sync is not None:
            sync.refresh()

    def update_waiting(self):
        n = self.api.waiting()
        checks = len([o for o in self.api.store.pending() if o["status"] in ("check", "failed")])
        if n:
            txt = "↻ %d change(s) waiting to sync" % n
            if checks:
                txt += " (%d need attention)" % checks
            self.sync_lbl.config(text=txt)
        else:
            self.sync_lbl.config(text="")

    def ask_relogin(self):
        if self._asking_login or not self.api.user:
            return
        self._asking_login = True
        pw = simpledialog.askstring("Sign in again", "Your online login has expired.\nEnter the password for "
                                    "%s to continue syncing:" % self.api.username(), show="•", parent=self)
        self._asking_login = False
        if not pw:
            return
        user = self.api.username()

        def err(e):
            messagebox.showerror("Sign in", str(e))
        self.run_bg(lambda: (self.api.login(user, pw), self.api.sync()),
                    lambda r: self._sync_done(r[1]), err, msg="Signing in...")

    def _set_online(self, ok):
        if ok:
            self.online_lbl.config(text="● Online database", fg="#22c55e")
        else:
            self.online_lbl.config(text="● Offline - working on this computer", fg="#ef4444")

    # ------------------------------------------------------------- screens
    def _switch(self, widget):
        if self.current is not None:
            self.current.destroy()
        self.current = widget
        widget.pack(fill="both", expand=True)

    def show_login(self):
        self._stop_chat()
        self.user_lbl.config(text="")
        self._switch(LoginFrame(self.container, self))

    def show_main(self):
        mode = " - OFFLINE sign-in" if self.api.offline_login else ""
        self.user_lbl.config(text="Signed in: %s  (%s)%s" % (self.api.full_name(),
                                                            (self.api.user or {}).get("roles") or "user", mode))
        self._switch(Shell(self.container, self))
        self._stop_chat()
        self.run_bg(lambda: company.refresh(self.api), None, lambda e: None, msg="")   # receipt details
        self.chat_notifier = CH.ChatNotifier(self)
        self.calls = CALLS.CallManager(self)        # voice / video calls (incoming + outgoing)
        if not self.api.offline_login:
            threading.Thread(target=self.api.prefetch, daemon=True).start()
            self.sync_now_quiet()

    def sync_now_quiet(self):
        if self.api.waiting():
            threading.Thread(target=lambda: self._queue.put(("__sync__", self.api.sync(), None, None, None)),
                             daemon=True).start()

    # ---------------- "log in as this user" (admins)
    def impersonate(self, row):
        name = ("%s %s" % (row.get("firstname") or "", row.get("lastname") or "")).strip() or row.get("username")
        if self._admin_session:
            messagebox.showinfo("Log in as user", "Return to your own account first.")
            return
        if (row.get("roles") or "") in ("admin", "superadmin"):
            messagebox.showinfo("Log in as user", "You cannot log in as another admin.")
            return
        if not messagebox.askyesno("Log in as user",
                                   "Log in as %s (%s)?\n\nYou will see the app exactly as they do, and anything "
                                   "you do will be saved under their name. This is recorded on the server.\n\n"
                                   "Use \"Return to my account\" at the top to come back." % (name, row.get("roles") or "user")):
            return
        if self.api.waiting():
            messagebox.showwarning("Log in as user", "Some changes are still waiting to sync. Sync them first "
                                                     "(Offline Sync), so they are saved under your own name.")
            return

        def ok(res):
            self._admin_session = (self.api.token, self.api.user, self.api.offline_login)
            self._stop_chat()
            self.api.token = res["id_token"]
            self.api.user = res.get("user") or {"id": row.get("id"), "firstname": row.get("firstname"),
                                                "lastname": row.get("lastname"), "roles": row.get("roles"),
                                                "username": row.get("username")}
            self.api.offline_login = False
            self.show_main()

        def err(e):
            messagebox.showerror("Log in as user", "Could not log in as %s:\n%s" % (name, e))
        self.run_bg(lambda: self.api.impersonate(row.get("id")), ok, err, msg="Logging in as %s..." % name)

    def _report_error(self, exc, val, tb):
        """An unexpected error in a button or window event: saved to errors.log and shown once.
        The same error again within 30 seconds (or while its box is open) is not shown or logged
        again, so one fault can never open dozens of boxes."""
        msg = str(val)
        now = time.time()
        if self._err_open or (msg == self._err_last and now - self._err_at < 30):
            return
        self._err_last, self._err_at = msg, now
        log_error("button / window event", val)
        self._err_open = True
        try:
            messagebox.showerror("Error", "%s\n\nDetails were saved to errors.log" % msg)
        finally:
            self._err_open = False
            self._err_at = time.time()

    def end_impersonation(self):
        if not self._admin_session:
            return

        def back(_=None):
            token, user, offline = self._admin_session
            self._admin_session = None
            self._stop_chat()
            self.api.token, self.api.user, self.api.offline_login = token, user, offline
            self.show_main()
        if self.api.waiting():           # their offline changes go out under their name first
            self.run_bg(self.api.sync, back, lambda e: back(), msg="Sending their changes...")
        else:
            back()

    def logout(self):
        if self._admin_session:          # logging out while "logged in as" = return to my account
            self.end_impersonation()
            return
        n = self.api.waiting()
        extra = "\n\n%d change(s) are still waiting to sync. They stay on this computer and will be sent " \
                "the next time someone signs in with internet." % n if n else ""
        if messagebox.askyesno("Logout", "Do you want to log out?" + extra):
            self.run_bg(self.api.logout, lambda _: self.show_login(), msg="Logging out...")

    def on_close(self):
        n = self.api.waiting()
        if n and not messagebox.askyesno("Exit", "%d change(s) have not been sent to the online database yet.\n"
                                                 "They are saved on this computer and will sync next time.\n\n"
                                                 "Exit now?" % n):
            return
        self._stop_chat()             # hangs up a call that is still open
        self.destroy()


class LoginFrame(ttk.Frame):
    def __init__(self, parent, app):
        ttk.Frame.__init__(self, parent)
        self.app = app
        box = ttk.Frame(self, padding=30)
        box.place(relx=0.5, rely=0.45, anchor="center")
        ttk.Label(box, text=config.COMPANY_NAME, style="Header.TLabel").grid(row=0, column=0, pady=(0, 4))
        ttk.Label(box, text="Sign in").grid(row=1, column=0, pady=(0, 18))
        ttk.Label(box, text="Username").grid(row=2, column=0, sticky="w")
        self.user = ttk.Entry(box, width=34)
        self.user.grid(row=3, column=0, pady=(0, 10), ipady=3)
        ttk.Label(box, text="Password").grid(row=4, column=0, sticky="w")
        self.pw = ttk.Entry(box, width=34, show="•")
        self.pw.grid(row=5, column=0, pady=(0, 14), ipady=3)
        self.btn = ttk.Button(box, text="Sign in", style="Accent.TButton", command=self.do_login)
        self.btn.grid(row=6, column=0, sticky="ew", ipady=4)
        self.msg = ttk.Label(box, text="", foreground="#dc2626", wraplength=300)
        self.msg.grid(row=7, column=0, pady=(10, 0))
        link = ttk.Label(box, text="New customer? Create an account", foreground="#2563eb", cursor="hand2")
        link.grid(row=8, column=0, pady=(14, 0))
        link.bind("<Button-1>", lambda e: M.signup(self, app))
        # celebration of the day on the left (Christmas, Easter, Eid, Ghana days...); hidden when too narrow
        self.xmas = festive.login_scene(self)
        if self.xmas is not None:
            self.bind("<Configure>", self._place_tree, add="+")
            self._place_tree()
        self.user.focus_set()
        self.user.bind("<Return>", lambda e: self.pw.focus_set())
        self.pw.bind("<Return>", lambda e: self.do_login())

    def _place_tree(self, event=None):
        try:
            if self.xmas is None or not self.xmas.winfo_exists():
                return
            wide = int(self.winfo_width()) >= 900 or int(self.winfo_width()) <= 1   # <=1: not drawn yet
        except (tk.TclError, TypeError, ValueError):
            wide = True
        if wide:
            self.xmas.place(relx=0.0, rely=0.5, x=36, anchor="w")
        else:
            self.xmas.place_forget()

    def do_login(self):
        u, p = self.user.get().strip(), self.pw.get()
        if not u or not p:
            self.msg.config(text="Enter username and password", foreground="#dc2626")
            return
        self.btn.state(["disabled"])
        self.msg.config(text="Connecting to the online server... (the first sign-in can take up to a minute)",
                        foreground="#2563eb")

        def err(e):
            self.btn.state(["!disabled"])
            self.msg.config(text=str(e), foreground="#dc2626")
        self.app.run_bg(lambda: self.app.api.login(u, p), lambda _: self.app.show_main(), err,
                        msg="Signing in...")


class Shell(ttk.Frame):
    """Sidebar menu + content area."""

    def __init__(self, parent, app):
        ttk.Frame.__init__(self, parent)
        self.app = app
        self.menu = build_menu(app.api)
        self.factories = dict((k, f) for g, l, k, f in self.menu)
        self.labels = dict((k, l) for g, l, k, f in self.menu)
        self.screens = {}
        self.current_key = None

        side = tk.Frame(self, bg="#111827", width=240)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Label(side, text=config.COMPANY_NAME, bg="#111827", fg="white", wraplength=220, justify="left",
                 font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=12, pady=(12, 2))
        tk.Label(side, text=app.api.full_name(), bg="#111827", fg="#9ca3af",
                 font=("Segoe UI", 9)).pack(anchor="w", padx=12, pady=(0, 8))
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self.fill())
        ttk.Entry(side, textvariable=self.search).pack(fill="x", padx=10, pady=(0, 6))
        self.tree = ttk.Treeview(side, show="tree", style="Side.Treeview", selectmode="browse")
        self.tree.pack(fill="both", expand=True, padx=4)
        self.tree.bind("<Button-1>", self._clicked)              # one click opens a screen / group
        self.tree.bind("<Double-1>", lambda e: "break")         # (no extra toggle on double-click)
        self.tree.bind("<Return>", self._picked)
        xmas = festive.sidebar_scene(side, "#111827")       # small celebration card (when there is one)
        if xmas is not None:
            xmas.pack(pady=(4, 0))
        tk.Button(side, text="Logout", command=app.logout, bg="#374151", fg="white", relief="flat",
                  activebackground="#4b5563").pack(fill="x", padx=10, pady=10)

        right = ttk.Frame(self)
        right.pack(side="left", fill="both", expand=True)
        if getattr(app, "_admin_session", None):      # admin is logged in as this user
            u = app.api.user or {}
            bar = tk.Frame(right, bg="#f59e0b")
            bar.pack(fill="x")
            tk.Label(bar, text="🔑  You are logged in as %s (%s). Everything you do is saved under their name."
                     % (app.api.full_name(), u.get("roles") or "user"), bg="#f59e0b", fg="#1f2937",
                     font=("Segoe UI", 10, "bold")).pack(side="left", padx=10, pady=5)
            tk.Button(bar, text="Return to my account", command=app.end_impersonation, bg="#1f2937", fg="white",
                      relief="flat", activebackground="#374151", activeforeground="white", cursor="hand2",
                      padx=10).pack(side="right", padx=8, pady=4)
        self._chat_banner(right)
        self._sms_alert(right)
        self.content = ttk.Frame(right)
        self.content.pack(fill="both", expand=True)
        self._chat_bubble(right)
        self._calc_bubble(right)
        self.fill()
        if self.menu:
            self.show(self.menu[0][2])

    # ---------------- SMS bundle finished (admin, accountant, HR, support)
    SMS_ALERT = ("Your SMS bundle is finished.  Customers are no longer receiving order, receipt or "
                 "\"ready for pickup\" messages. Top up now to restore SMS before it affects the server.")

    def _sms_alert(self, parent):
        api = self.app.api
        if not api.has_role("admin", "superadmin", "accountant", "hr", "support"):
            return
        bar = tk.Frame(parent, bg="#dc2626")
        tk.Label(bar, text="⚠  " + self.SMS_ALERT, bg="#dc2626", fg="white", font=("Segoe UI", 10, "bold"),
                 wraplength=900, justify="left").pack(side="left", padx=10, pady=6, fill="x", expand=True)
        tk.Button(bar, text="✕", command=lambda: bar.pack_forget(), bg="#dc2626", fg="white", relief="flat",
                  activebackground="#b91c1c", activeforeground="white", cursor="hand2",
                  font=("Segoe UI", 10, "bold")).pack(side="right", padx=6)

        def show(res):
            try:
                finished = float((res or {}).get("remaining", 1)) <= 0
            except (TypeError, ValueError, AttributeError):
                return
            try:
                if finished and not bar.winfo_ismapped():
                    bar.pack(fill="x", before=self.content)
                elif not finished:
                    bar.pack_forget()
            except tk.TclError:
                pass                    # the window is closing

        def check():
            try:
                if not bar.winfo_exists():
                    return
            except tk.TclError:
                return
            self.app.run_bg(lambda: api.get("/guest/get_remaining_bundle"), show, lambda e: None, msg="")
            bar.after(10 * 60 * 1000, check)           # every 10 minutes (each check shows it again)
        bar.after(1500, check)

    # ---------------- floating chat button + pop-up chat panel (like the website)
    def _chat_bubble(self, parent):
        self.chat_area = parent
        self.chat_panel = None
        self.chat_screen = None
        self.chat_fab = tk.Button(parent, text="💬", font=("Segoe UI Emoji", 18), bg="#2563eb", fg="white",
                                  activebackground="#1d4ed8", activeforeground="white", relief="flat", bd=0,
                                  cursor="hand2", command=self.toggle_chat)
        self.chat_fab.place(relx=1.0, rely=1.0, x=-24, y=-24, anchor="se", width=58, height=58)
        self.chat_badge = tk.Label(parent, text="", bg="#ef4444", fg="white", font=("Segoe UI", 8, "bold"), padx=5)
        self._tip = None
        self.chat_fab.bind("<Enter>", lambda e: self.chat_fab.config(bg="#1d4ed8"))
        self.chat_fab.bind("<Leave>", lambda e: self.chat_fab.config(bg="#2563eb"))

    # ---------------- floating calculator, left of the chat button; opens above it like the chat
    def _calc_bubble(self, parent):
        self.calc_panel = None
        self.calc_fab = tk.Button(parent, text="🧮 Calculator", font=("Segoe UI", 10, "bold"), bg="#0f766e",
                                  fg="white", activebackground="#115e59", activeforeground="white", relief="flat",
                                  bd=0, cursor="hand2", command=self.toggle_calc)
        self.calc_fab.place(relx=1.0, rely=1.0, x=-94, y=-31, anchor="se", width=124, height=44)
        self.calc_fab.bind("<Enter>", lambda e: self.calc_fab.config(bg="#115e59"))
        self.calc_fab.bind("<Leave>", lambda e: self.calc_fab.config(bg="#0f766e"))

    def calc_is_open(self):
        return bool(self.calc_panel and self.calc_panel.winfo_ismapped())

    def toggle_calc(self):
        if self.calc_is_open():
            self.close_calc()
        else:
            self.open_calc()

    def open_calc(self):
        if self.chat_is_open():
            self.close_chat()
        if self.calc_panel is None:
            self.calc_panel = calculator.CalculatorPanel(self.chat_area, on_close=self.close_calc)
        self.calc_panel.place(relx=1.0, rely=1.0, x=-24, y=-94, anchor="se", width=300, height=440)
        self.calc_panel.lift()
        self.calc_fab.config(text="✕ Close")
        self.calc_fab.lift()
        self.calc_panel.focus()

    def close_calc(self):
        if self.calc_panel is not None:
            self.calc_panel.place_forget()
        self.calc_fab.config(text="🧮 Calculator")

    def set_chat_badge(self, n):
        if n:
            self.chat_badge.config(text=str(n) if n < 100 else "99+")
            self.chat_badge.place(relx=1.0, rely=1.0, x=-20, y=-72, anchor="se")
            self.chat_badge.lift()
        else:
            self.chat_badge.place_forget()

    def chat_is_open(self):
        return bool(self.chat_panel and self.chat_panel.winfo_ismapped())

    def toggle_chat(self):
        if self.chat_is_open():
            self.close_chat()
        else:
            self.open_chat()

    def open_chat(self):
        if getattr(self, "calc_panel", None) is not None and self.calc_is_open():
            self.close_calc()
        if self.chat_panel is None:
            p = tk.Frame(self.chat_area, bg="#ffffff", highlightthickness=1, highlightbackground="#cbd5e1")
            head = tk.Frame(p, bg="#1e3a8a")
            head.pack(fill="x")
            tk.Label(head, text="💬  Live chat", bg="#1e3a8a", fg="white", font=("Segoe UI", 11, "bold")).pack(
                side="left", padx=10, pady=6)
            tk.Button(head, text="✕", command=self.close_chat, bg="#1e3a8a", fg="white", relief="flat", bd=0,
                      activebackground="#1e40af", activeforeground="white", cursor="hand2",
                      font=("Segoe UI", 11)).pack(side="right", padx=8)
            tk.Button(head, text="⟳", command=lambda: self.chat_screen.refresh(), bg="#1e3a8a", fg="white",
                      relief="flat", bd=0, activebackground="#1e40af", activeforeground="white", cursor="hand2",
                      font=("Segoe UI", 11)).pack(side="right")
            body = ttk.Frame(p, padding=6)
            body.pack(fill="both", expand=True)
            self.chat_screen = CH.ChatScreen(body, self.app)
            self.chat_screen.pack(fill="both", expand=True)
            self.chat_panel = p
        # a narrow panel above the button, like the website's chat
        try:
            w = min(420, int(self.chat_area.winfo_width()) - 48)
            h = max(380, min(640, int(self.chat_area.winfo_height()) - 110))
        except (tk.TclError, TypeError, ValueError):
            w, h = 420, 600
        self.chat_panel.place(relx=1.0, rely=1.0, x=-24, y=-94, anchor="se", width=w, height=h)
        self.chat_panel.lift()
        self.chat_fab.config(text="✕", font=("Segoe UI", 16, "bold"))
        self.chat_fab.lift()
        self.chat_badge.lift()
        try:
            self.chat_screen.on_show()
        except Exception:
            pass

    def close_chat(self):
        if self.chat_screen is not None:
            self.chat_screen.close_emojis()
        if self.chat_panel is not None:
            self.chat_panel.place_forget()
        self.chat_fab.config(text="💬", font=("Segoe UI Emoji", 18))

    # ---------------- "live chat is now active" banner (small, closes for good)
    def _banner_file(self):
        from local_store import data_dir
        user = (self.app.api.user or {}).get("username") or self.app.api.full_name() or "user"
        return os.path.join(data_dir(), "chat_banner_closed_%s" % "".join(
            c for c in str(user) if c.isalnum()))

    def _chat_banner(self, parent):
        try:
            if os.path.exists(self._banner_file()):
                return
        except Exception:
            pass
        bar = tk.Frame(parent, bg="#dbeafe")
        bar.pack(fill="x")
        msg = tk.Label(bar, text="💬  Live chat is now active - click the round 💬 button at the bottom right.",
                       bg="#dbeafe", fg="#1e40af", font=("Segoe UI", 9), cursor="hand2")
        msg.pack(side="left", padx=8, pady=2)
        msg.bind("<Button-1>", lambda e: self.open_chat())

        def close():
            bar.destroy()
            try:
                open(self._banner_file(), "w").close()
            except Exception:
                pass
        tk.Button(bar, text="✕", command=close, bg="#dbeafe", fg="#1e40af", relief="flat", bd=0,
                  activebackground="#bfdbfe", cursor="hand2").pack(side="right", padx=6)

    def set_label(self, key, text):
        try:
            if self.tree.exists(key):
                self.labels[key] = text
                g = [m[0] for m in self.menu if m[2] == key]
                self.tree.item(key, text=(("    " if g and g[0] else "") + text))
        except tk.TclError:
            pass

    def fill(self):
        q = self.search.get().strip().lower()
        self.tree.delete(*self.tree.get_children())
        groups = {}
        for g, label, key, f in self.menu:
            if q and q not in label.lower() and q not in g.lower():
                continue
            parent = ""
            if g:
                if g not in groups:
                    groups[g] = self.tree.insert("", "end", iid="grp:" + g, text=g, open=bool(q))
                parent = groups[g]
            self.tree.insert(parent, "end", iid=key, text=("    " if g else "") + self.labels.get(key, label))

    def _clicked(self, e):
        key = self.tree.identify_row(e.y)
        if not key:
            return "break"
        if key.startswith("grp:"):
            self.tree.item(key, open=not self.tree.item(key, "open"))
        else:
            self.tree.selection_set(key)
            self.tree.focus(key)
            self.show(key)
        return "break"

    def _picked(self, _e):
        sel = self.tree.selection()
        if not sel:
            return
        key = sel[0]
        if key.startswith("grp:"):
            self.tree.item(key, open=not self.tree.item(key, "open"))
            return
        self.show(key)

    def show(self, key):
        if key not in self.factories:
            return None
        if self.current_key and self.current_key in self.screens:
            self.screens[self.current_key].pack_forget()
        scr = self.screens.get(key)
        if scr is None:
            scr = self.factories[key](self.content, self.app)
            self.screens[key] = scr
        scr.pack(fill="both", expand=True)
        self.current_key = key
        self.app.title("%s - %s" % (config.APP_TITLE, self.labels.get(key, "")))
        if hasattr(scr, "on_show"):
            scr.on_show()
        return scr


if __name__ == "__main__":
    App().mainloop()
