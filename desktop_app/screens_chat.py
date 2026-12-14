"""
Live Chat - talk to everyone who uses the app (same chat as the website's chat bubble).

The desktop checks for new messages every few seconds (the website gets them live).
Messages written while offline wait in Offline Sync and are sent when back online.
"""
import base64
import datetime
import os
import tkinter as tk
from tkinter import ttk, messagebox

import attach_store
import config
from api_client import rows
from ui import Screen, TableView, pick_files, parse_when, size_label, cell, toast

CHAT = "/api/chat"
OPEN_POLL_MS = 4000          # open conversation: check every 4 s
PEOPLE_POLL_MS = 15000       # people list / unread counts: every 15 s
ALL_DEPTS = "All departments"


def chat_time(ts):
    """Server time is UTC without a zone mark -> this computer's time."""
    s = cell(ts)
    if s and "+" not in s[10:] and not s.endswith("Z"):
        s += "+00:00"
    d = parse_when(s)
    if not d:
        return ""
    if d.date() == datetime.date.today():
        return d.strftime("%H:%M")
    return d.strftime("%d %b %H:%M")


def full_name(u):
    return ("%s %s" % (u.get("firstname") or "", u.get("lastname") or "")).strip() or u.get("email") or "User"


class ChatScreen(Screen):
    title = "Live Chat"

    def __init__(self, parent, app):
        Screen.__init__(self, parent, app)
        self.me = self.api.user or {}
        self.people = []
        self.groups = []                 # my group chats (staff only)
        self.is_customer = (self.me.get("roles") or self.me.get("role") or "") == "customer"
        self.active = None               # person or group (group dicts carry "_group": True)
        self.messages = []
        self._sig = None
        self._pending_file = None
        self._loading = False
        self._timer = None
        self._ptimer = None
        self.header(text="Live Chat", buttons=[("Refresh", self.refresh)])

        pw = ttk.PanedWindow(self, orient="horizontal")
        pw.pack(fill="both", expand=True)

        # ---------------- people
        left = ttk.Frame(pw, padding=(0, 0, 6, 0))
        pw.add(left, weight=1)
        self.tab = tk.StringVar(value="staff")
        self.dept = tk.StringVar(value=ALL_DEPTS)
        if not self.is_customer:
            tabs = ttk.Frame(left)
            tabs.pack(fill="x", pady=(0, 4))
            self.tab_btns = {}
            for key, label in (("staff", "Staff"), ("customers", "Customers"), ("groups", "Groups")):
                b = ttk.Radiobutton(tabs, text=label, value=key, variable=self.tab, style="Toolbutton",
                                    command=self._tab_changed)
                b.pack(side="left", fill="x", expand=True, padx=1)
                self.tab_btns[key] = b
            self.dept_row = ttk.Frame(left)
            self.dept_row.pack(fill="x", pady=(0, 4))
            ttk.Label(self.dept_row, text="Department").pack(side="left")
            self.dept_box = ttk.Combobox(self.dept_row, textvariable=self.dept, state="readonly", width=22)
            self.dept_box.pack(side="left", fill="x", expand=True, padx=(6, 0))
            self.dept_box.bind("<<ComboboxSelected>>", lambda e: self._show_people())
            self.new_group_btn = ttk.Button(left, text="➕ New group", command=self.new_group)
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self._show_people())
        self.search_lbl = ttk.Label(left, text="Search people or role")
        self.search_lbl.pack(anchor="w")
        self.search_entry = ttk.Entry(left, textvariable=self.search)
        self.search_entry.pack(fill="x", pady=(0, 4))
        self.list = TableView(left, columns=["name", "status", "role", "unread"], show_tools=False, height=18)
        self.list.pack(fill="both", expand=True)
        self.list.on_select = self._pick
        try:
            self.list.tree.tag_configure("unread", background="#fee2e2")
            self.list.tree.tag_configure("online", foreground="#15803d")
        except tk.TclError:
            pass
        self.conn = ttk.Label(left, text="", foreground="#64748b")
        self.conn.pack(anchor="w", pady=(4, 0))

        # ---------------- conversation
        right = ttk.Frame(pw)
        pw.add(right, weight=3)
        top = ttk.Frame(right)
        top.pack(fill="x")
        self.who = ttk.Label(top, text="Select a person to start chatting", font=("Segoe UI", 12, "bold"))
        self.who.pack(side="left", anchor="w")
        self.leave_btn = ttk.Button(top, text="Leave group", command=self.leave_group)
        self.members_btn = ttk.Button(top, text="👥 Members", command=self.edit_group)
        ttk.Button(top, text="🎥 Video call", command=lambda: self.call(True)).pack(side="right")
        ttk.Button(top, text="📞 Voice call", command=lambda: self.call(False)).pack(side="right", padx=4)
        self.who_sub = ttk.Label(right, text="", foreground="#64748b")
        self.who_sub.pack(anchor="w", pady=(0, 4))
        box = ttk.Frame(right)
        box.pack(fill="both", expand=True)
        self.text = tk.Text(box, wrap="word", state="disabled", bg="#f1f5f9", relief="flat",
                            font=("Segoe UI", 10), padx=10, pady=8, cursor="arrow")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        self.text.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        t = self.text
        t.tag_configure("mine", justify="right", lmargin1=120, lmargin2=120, rmargin=6,
                        foreground="#1e3a8a", spacing1=6)
        t.tag_configure("theirs", justify="left", lmargin1=6, lmargin2=6, rmargin=120,
                        foreground="#0f172a", spacing1=6)
        t.tag_configure("meta", foreground="#64748b", font=("Segoe UI", 8))
        t.tag_configure("name", font=("Segoe UI", 9, "bold"))
        t.tag_configure("file", foreground="#2563eb", underline=True, font=("Segoe UI", 10))
        t.tag_configure("waiting", foreground="#b45309", font=("Segoe UI", 8, "italic"))
        t.tag_configure("empty", foreground="#94a3b8", justify="center", spacing1=30)
        t.tag_configure("note", foreground="#64748b", justify="center", font=("Segoe UI", 8, "italic"))

        self.pending_lbl = ttk.Label(right, text="", foreground="#4338ca")
        self.pending_lbl.pack(anchor="w")
        comp = ttk.Frame(right)
        comp.pack(fill="x", pady=(4, 0))
        self.draft = tk.Text(comp, height=3, wrap="word", font=("Segoe UI", 10))
        self.draft.pack(side="left", fill="x", expand=True)
        self.draft.bind("<Return>", self._enter)
        btns = ttk.Frame(comp)
        btns.pack(side="left", padx=(6, 0), fill="y")
        ttk.Button(btns, text="Send", style="Accent.TButton", command=self.send).pack(fill="x")
        ttk.Button(btns, text="Attach file", command=self.attach).pack(fill="x", pady=(4, 0))
        ttk.Label(right, text="Enter = send   ·   Shift+Enter = new line", foreground="#94a3b8").pack(anchor="w")

    def call(self, video):
        """Voice / video call with the selected person (opens the call window)."""
        if not self.active:
            messagebox.showinfo("Call", "Select the person you want to call first.")
            return
        mgr = getattr(self.app, "calls", None)
        if mgr is None:
            messagebox.showinfo("Call", "Calls are not available right now.")
            return
        if self.active.get("_group"):
            mgr.group_call(dict(self.active), video)
        else:
            mgr.call(dict(self.active), video)

    def call_info(self):
        """Tkinter (standard Python) has no microphone/camera, so calls happen in the web browser:
        this opens the website's chat with the selected person, ready to call."""
        url = (getattr(config, "WEBSITE_URL", "") or "").strip()
        if not self.active:
            messagebox.showinfo("Voice / video call", "Select the person you want to call first.")
            return
        who = full_name(self.active)
        if not url:
            messagebox.showinfo("Voice / video call", "Calls work in the website's chat (Chrome or Edge).")
            return
        link = "%s%schat=%s" % (url, "&" if "?" in url else "?", self.active.get("id"))
        import webbrowser
        webbrowser.open(link)
        toast(self.app, "Opening the call in your browser",
              "Sign in if asked, then press 📞 (voice) or 🎥 (video) to call %s.\n"
              "%s needs the website open to answer." % (who, who), kind="info")

    # ------------------------------------------------------------ loading
    def on_show(self):
        Screen.on_show(self)
        self._schedule_people(0)

    def refresh(self):
        self.load_people()
        if self.active:
            self.load_messages(force=True)

    def _visible(self):
        try:
            return bool(self.winfo_ismapped())
        except tk.TclError:
            return False

    def _schedule_people(self, ms=PEOPLE_POLL_MS):
        if self._ptimer:
            self.after_cancel(self._ptimer)
        self._ptimer = self.after(ms, self._people_tick)

    def _people_tick(self):
        if self._visible():
            self.load_people()
        self._schedule_people()

    def _schedule_open(self):
        if self._timer:
            self.after_cancel(self._timer)
        self._timer = self.after(OPEN_POLL_MS, self._open_tick)

    def _open_tick(self):
        if self.active and self._visible():
            self.load_messages()
        if self.active:
            self._schedule_open()

    def load_people(self):
        def fetch():
            people = self.api.get(CHAT + "/users/online")
            groups = []
            if not self.is_customer:
                try:
                    groups = self.api.get(CHAT + "/groups")
                except Exception:
                    groups = self.groups
            return people, groups

        def ok(res):
            people, groups = res
            self.people = rows(people) if not isinstance(people, list) else people
            self.groups = groups if isinstance(groups, list) else []
            if self.active:
                if self.active.get("_group"):
                    fresh = [g for g in self.groups if g.get("id") == self.active.get("id")]
                    if fresh:
                        self.active.update(fresh[0])
                        self._show_who()
                else:
                    fresh = [p for p in self.people if p.get("id") == self.active.get("id")]
                    if fresh:
                        self.active.update(fresh[0])
                        self._show_who()
            self._show_people()
            when = getattr(self.api, "last_cache_time", None)
            self.conn.config(text="Offline - showing the saved list" if when else
                             "Checking for new messages every few seconds")
            self.app.chat_unread(self._total_unread())
        self.bg(fetch, ok, msg="", err=lambda e: self.conn.config(text="Could not load people: %s" % e))

    def _total_unread(self):
        return (sum(int(p.get("unread") or 0) for p in self.people) +
                sum(int(g.get("unread") or 0) for g in self.groups))

    def _staff(self):
        return [p for p in self.people if not (p.get("is_customer") or (p.get("role") or "") == "customer")]

    def _tab_changed(self):
        self.search.set("")
        self._show_people()

    def _update_tabs(self):
        """Unread counts on the tab buttons; department box only on the Staff tab."""
        if self.is_customer:
            return
        staff = self._staff()
        n_staff = sum(int(p.get("unread") or 0) for p in staff)
        n_cust = sum(int(p.get("unread") or 0) for p in self.people) - n_staff
        n_grp = sum(int(g.get("unread") or 0) for g in self.groups)
        for key, label, n in (("staff", "Staff", n_staff), ("customers", "Customers", n_cust), ("groups", "Groups", n_grp)):
            self.tab_btns[key].config(text="%s (%d)" % (label, n) if n else label)
        depts = sorted({p.get("role") or "" for p in staff if p.get("role")})
        self.dept_box["values"] = [ALL_DEPTS] + [d.replace("_", " ") for d in depts]
        self._dept_keys = dict((d.replace("_", " "), d) for d in depts)
        tab = self.tab.get()
        for w in (self.dept_row, self.new_group_btn):
            w.pack_forget()
        if tab == "staff":
            self.dept_row.pack(fill="x", pady=(0, 4), before=self.search_lbl)
        elif tab == "groups":
            self.new_group_btn.pack(fill="x", pady=(0, 4), before=self.search_lbl)

    def _show_people(self):
        q = self.search.get().strip().lower()
        data = []
        self._update_tabs()
        tab = "staff" if self.is_customer else self.tab.get()
        if tab == "groups":
            for g in self.groups:
                if q and q not in (g.get("name") or "").lower():
                    continue
                unread = int(g.get("unread") or 0)
                data.append({"name": "👥 " + (g.get("name") or "Group"), "status": "%d members" % len(g.get("members") or []),
                             "role": "group", "unread": unread or "", "_p": dict(g, _group=True),
                             "_tag": "unread" if unread else ""})
            self._fill_list(data)
            return
        if self.is_customer:
            pool = self.people
        elif tab == "customers":
            pool = [p for p in self.people if p not in self._staff()]
        else:
            pool = self._staff()
            want = getattr(self, "_dept_keys", {}).get(self.dept.get())
            if want:
                pool = [p for p in pool if (p.get("role") or "") == want]
        for p in pool:
            name = full_name(p)
            role = (p.get("role") or "").replace("_", " ")
            if q and q not in name.lower() and q not in role.lower():
                continue
            unread = int(p.get("unread") or 0)
            data.append({"name": name, "status": "● Online" if p.get("online") else "Offline", "role": role,
                         "unread": unread or "", "_p": p,
                         "_tag": "unread" if unread else ("online" if p.get("online") else "")})
        self._fill_list(data)

    def _fill_list(self, data):
        keep = (bool(self.active.get("_group")), self.active.get("id")) if self.active else None
        self.list.set_rows(data)
        if keep is not None:
            for i, r in enumerate(self.list.visible):
                if (bool(r["_p"].get("_group")), r["_p"].get("id")) == keep:
                    try:
                        self.list.tree.selection_set(str(i))
                    except tk.TclError:
                        pass
                    break

    def _pick(self, r):
        p = (r or {}).get("_p")
        if not p or (self.active and p.get("id") == self.active.get("id")
                      and bool(p.get("_group")) == bool(self.active.get("_group"))):
            return
        self.active = dict(p)
        self.messages = []
        self._sig = None
        self._pending_file = None
        self.pending_lbl.config(text="")
        self._show_who()
        self._render(loading=True)
        self.load_messages(force=True)
        self._schedule_open()
        self.draft.focus_set()

    def _show_who(self):
        a = self.active or {}
        self.members_btn.pack_forget()
        self.leave_btn.pack_forget()
        if a.get("_group"):
            self.who.config(text="👥 " + (a.get("name") or "Group"))
            others = [full_name(m) for m in (a.get("members") or []) if m.get("id") != self.me.get("id")]
            self.who_sub.config(text="%d members  ·  %s" % (len(a.get("members") or []), ", ".join(others)))
            self.leave_btn.pack(side="right", padx=4)
            self.members_btn.pack(side="right", padx=4)
            return
        self.who.config(text=full_name(a))
        self.who_sub.config(text="%s  ·  %s" % ("● Online" if a.get("online") else "Offline",
                                                (a.get("role") or "").replace("_", " ")))

    def load_messages(self, force=False):
        if not self.active or (self._loading and not force):
            return
        other = self.active.get("id")
        is_group = bool(self.active.get("_group"))
        self._loading = True

        def ok(res):
            self._loading = False
            if not self.active or self.active.get("id") != other or bool(self.active.get("_group")) != is_group:
                return
            if is_group:
                msgs = res if isinstance(res, list) else rows(res)
                sig = repr([m.get("id") for m in msgs])
                if sig != self._sig or force:
                    self._sig = sig
                    self.messages = msgs
                    self._render()
                g = [x for x in self.groups if x.get("id") == other]
                if g and int(g[0].get("unread") or 0):
                    g[0]["unread"] = 0
                    self._show_people()
                    self.app.chat_unread(self._total_unread())
                    self.bg(lambda: self.api.put("%s/groups/%s/read" % (CHAT, other), {}), None, msg="",
                            err=lambda e: None)
                return
            msgs = res if isinstance(res, list) else rows(res)
            sig = repr([(m.get("id"), m.get("read")) for m in msgs])
            if sig != self._sig or force:
                self._sig = sig
                self.messages = msgs
                self._render()
            if any(m.get("sender_id") == other and not m.get("read") for m in msgs):
                self._mark_read(other)

        def err(e):
            self._loading = False
            if force:
                self._render(error=str(e))
        path = ("%s/groups/%s/messages" if is_group else "%s/messages/%s") % (CHAT, other)
        self.bg(lambda: self.api.get(path), ok, msg="", err=err)

    def _mark_read(self, other):
        for p in self.people:
            if p.get("id") == other:
                p["unread"] = 0
        self._show_people()
        self.app.chat_unread(self._total_unread())
        self.bg(lambda: self.api.put("%s/messages/read-all/%s" % (CHAT, other), {}), None, msg="",
                err=lambda e: None)

    # ------------------------------------------------------------ showing messages
    def _render(self, loading=False, error=None):
        t = self.text
        t.configure(state="normal")
        t.delete("1.0", "end")
        my_id = self.me.get("id")
        if loading:
            t.insert("end", "Loading the conversation...", "empty")
        elif error:
            t.insert("end", "Could not load the conversation:\n%s" % error, "empty")
        elif not self.messages:
            t.insert("end", "No messages yet. Say hello!", "empty")
        is_group = bool((self.active or {}).get("_group"))
        for m in self.messages:
            if m.get("system"):                      # "Ama added Kojo"
                t.insert("end", "\n%s\n" % (m.get("message") or ""), ("note",))
                continue
            mine = m.get("sender_id") == my_id
            side = "mine" if mine else "theirs"
            name = "You" if mine else (m.get("sender_name") or "Someone") if is_group else full_name(self.active or {})
            t.insert("end", "%s  " % name, (side, "name"))
            t.insert("end", chat_time(m.get("timestamp")), (side, "meta"))
            if mine and not is_group:
                t.insert("end", "   " + ("✓✓ read" if m.get("read") else "✓ sent"), (side, "meta"))
            t.insert("end", "\n", side)
            if m.get("message"):
                t.insert("end", m["message"] + "\n", side)
            if m.get("has_attachment") or m.get("is_attachment") or m.get("attachment_data"):
                tag = "file%s" % m.get("id")
                t.insert("end", "📎 %s  (%s)\n" % (m.get("attachment_name") or "file",
                                                  size_label(m.get("attachment_size"))), (side, "file", tag))
                t.tag_bind(tag, "<Button-1>", lambda e, msg=m: self.open_file(msg))
                t.tag_bind(tag, "<Enter>", lambda e: t.configure(cursor="hand2"))
                t.tag_bind(tag, "<Leave>", lambda e: t.configure(cursor="arrow"))
            if m.get("_waiting"):
                t.insert("end", "⏳ waiting to send (offline)\n", (side, "waiting"))
        t.configure(state="disabled")
        t.see("end")

    # ------------------------------------------------------------ sending
    def _enter(self, e):
        if e.state & 0x0001:          # Shift+Enter = new line
            return None
        self.send()
        return "break"

    def attach(self):
        files = pick_files(self, room=1)
        if files:
            self._pending_file = files[0]
            self.pending_lbl.config(text="📎 %s (%s) - will be sent with the next message.  [click to remove]"
                                    % (files[0]["name"], size_label(files[0]["size"])), cursor="hand2")
            self.pending_lbl.bind("<Button-1>", lambda e: self._clear_file())

    def _clear_file(self):
        self._pending_file = None
        self.pending_lbl.config(text="", cursor="")

    def send(self):
        if not self.active:
            messagebox.showinfo("Live Chat", "Select a person first.")
            return
        text = self.draft.get("1.0", "end").strip()
        f = self._pending_file
        if not text and not f:
            return
        is_group = bool(self.active.get("_group"))
        payload = {"message": text} if is_group else {"receiver_id": self.active.get("id"), "message": text}
        if f:
            payload.update({"attachment_data": f["base64"], "attachment_name": f["name"],
                            "attachment_type": f["type"], "attachment_size": f["size"]})
        other = self.active.get("id")

        def ok(res):
            self.draft.delete("1.0", "end")
            self._clear_file()
            if isinstance(res, dict) and res.get("queued"):
                self.messages.append({"id": res.get("id"), "sender_id": self.me.get("id"), "receiver_id": other,
                                      "message": text, "timestamp": datetime.datetime.utcnow().isoformat(),
                                      "attachment_name": f["name"] if f else None,
                                      "attachment_size": f["size"] if f else None, "_waiting": True})
                self._render()
                self.app.set_status("You are offline - the message will be sent when back online")
            else:
                self.load_messages(force=True)

        def err(e):
            messagebox.showerror("Live Chat", "Message not sent:\n%s" % e)
        path = ("%s/groups/%s/messages" % (CHAT, other)) if is_group else (CHAT + "/messages")
        self.bg(lambda: self.api.post(path, payload), ok, msg="Sending...", err=err)

    def open_file(self, m):
        group = bool((self.active or {}).get("_group"))

        def fetch():
            return self.api.get(("%s/group_messages/%s/attachment" if group else "%s/messages/%s/attachment")
                                % (CHAT, m.get("id")))

        def ok(a):
            if not isinstance(a, dict) or not a.get("data"):
                messagebox.showerror("Live Chat", "The file could not be found.")
                return
            folder = os.path.join(attach_store.base_folder(), "Chat files")
            os.makedirs(folder, exist_ok=True)
            name = attach_store._clean(a.get("name") or "file", 90)
            path = os.path.join(folder, "%s - %s" % (m.get("id"), name))
            raw = a["data"].split(",", 1)[1] if a["data"].startswith("data:") else a["data"]
            try:
                with open(path, "wb") as fh:
                    fh.write(base64.b64decode(raw))
                attach_store.open_path(path)
            except Exception as e:
                messagebox.showerror("Live Chat", "Could not open the file: %s" % e)
        self.bg(fetch, ok, msg="Opening file...")


    # ------------------------------------------------------------ groups
    def new_group(self):
        GroupDialog(self, self._staff(), on_save=self._create_group)

    def _create_group(self, name, ids):
        def ok(g):
            self.tab.set("groups")
            self.load_people()
            if isinstance(g, dict) and g.get("id"):
                self.after(600, lambda: self._pick({"_p": dict(g, _group=True)}))
        self.bg(lambda: self.api.post(CHAT + "/groups", {"name": name, "member_ids": ids}), ok, msg="Creating group...",
                err=lambda e: messagebox.showerror("Group", "Could not create the group:\n%s" % e))

    def edit_group(self):
        g = self.active or {}
        if not g.get("_group"):
            return
        current = [m.get("id") for m in (g.get("members") or []) if m.get("id") != self.me.get("id")]
        GroupDialog(self, self._staff(), name=g.get("name"), picked=current,
                    on_save=lambda name, ids: self._save_group(g, name, ids, current))

    def _save_group(self, g, name, ids, before):
        add = [i for i in ids if i not in before]
        remove = [i for i in before if i not in ids]

        def ok(res):
            if isinstance(res, dict) and res.get("id"):
                self.active = dict(res, _group=True)
                self._show_who()
            self.load_people()
            self.load_messages(force=True)
        self.bg(lambda: self.api.put("%s/groups/%s" % (CHAT, g.get("id")), {"name": name, "add": add, "remove": remove}),
                ok, msg="Saving...", err=lambda e: messagebox.showerror("Group", "Could not save:\n%s" % e))

    def leave_group(self):
        g = self.active or {}
        if not g.get("_group") or not messagebox.askyesno("Leave group", 'Leave the group "%s"?' % g.get("name")):
            return

        def ok(res):
            self.active = None
            self.messages = []
            self._render()
            self.who.config(text="Select a person to start chatting")
            self.who_sub.config(text="")
            self.members_btn.pack_forget()
            self.leave_btn.pack_forget()
            self.load_people()
        self.bg(lambda: self.api.post("%s/groups/%s/leave" % (CHAT, g.get("id")), {}), ok, msg="",
                err=lambda e: messagebox.showerror("Group", "Could not leave the group:\n%s" % e))


class GroupDialog(tk.Toplevel):
    """Create / edit a group: a name and the staff in it (filter by department)."""

    def __init__(self, parent, staff, on_save, name="", picked=None):
        tk.Toplevel.__init__(self, parent)
        self.title("Edit group" if name else "New group")
        self.transient(parent.winfo_toplevel())
        self.geometry("420x520")
        self.staff = sorted(staff, key=lambda p: full_name(p).lower())
        self.picked = set(picked or [])
        self.on_save = on_save
        body = ttk.Frame(self, padding=12)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Group name").pack(anchor="w")
        self.name = tk.StringVar(value=name or "")
        e = ttk.Entry(body, textvariable=self.name)
        e.pack(fill="x", pady=(0, 8))
        e.focus_set()
        row = ttk.Frame(body)
        row.pack(fill="x", pady=(0, 6))
        ttk.Label(row, text="Department").pack(side="left")
        depts = sorted({p.get("role") or "" for p in self.staff if p.get("role")})
        self.dept_keys = dict((d.replace("_", " "), d) for d in depts)
        self.dept = tk.StringVar(value=ALL_DEPTS)
        box = ttk.Combobox(row, textvariable=self.dept, state="readonly",
                           values=[ALL_DEPTS] + [d.replace("_", " ") for d in depts])
        box.pack(side="left", fill="x", expand=True, padx=(6, 0))
        box.bind("<<ComboboxSelected>>", lambda ev: self._fill())
        ttk.Label(body, text="Tick the people to include:").pack(anchor="w")
        wrap = ttk.Frame(body)
        wrap.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(wrap, highlightthickness=0, bg="#ffffff")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self.inner.bind("<Configure>", lambda ev: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.count = ttk.Label(body, text="", foreground="#64748b")
        self.count.pack(anchor="w", pady=(6, 0))
        btns = ttk.Frame(body)
        btns.pack(fill="x", pady=(8, 0))
        ttk.Button(btns, text="Save" if name else "Create group", style="Accent.TButton",
                   command=self._save).pack(side="right")
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="right", padx=6)
        self._fill()

    def _fill(self):
        for w in self.inner.winfo_children():
            w.destroy()
        want = self.dept_keys.get(self.dept.get())
        shown = 0
        for p in self.staff:
            if want and (p.get("role") or "") != want:
                continue
            var = tk.BooleanVar(value=p.get("id") in self.picked)
            ttk.Checkbutton(self.inner, text="%s   (%s)" % (full_name(p), (p.get("role") or "").replace("_", " ")),
                            variable=var, command=lambda pid=p.get("id"), v=var: self._toggle(pid, v)).pack(anchor="w", pady=1)
            shown += 1
        if not shown:
            ttk.Label(self.inner, text="No staff in this department", foreground="#94a3b8").pack(anchor="w")
        self._count()

    def _toggle(self, pid, var):
        if var.get():
            self.picked.add(pid)
        else:
            self.picked.discard(pid)
        self._count()

    def _count(self):
        n = len(self.picked)
        self.count.config(text="%d %s picked" % (n, "person" if n == 1 else "people"))

    def _save(self):
        name = self.name.get().strip()
        if not name:
            messagebox.showwarning("Group", "Give the group a name.", parent=self)
            return
        if not self.picked:
            messagebox.showwarning("Group", "Tick at least one person.", parent=self)
            return
        self.destroy()
        self.on_save(name, sorted(self.picked))


class ChatNotifier(object):
    """Runs while signed in: keeps the Live Chat unread count up to date and pops up a notice
    when someone writes to you (also keeps you shown as online to others)."""

    def __init__(self, app):
        self.app = app
        self.last = {}           # sender id -> unread count already announced
        self.first = True
        self.stopped = False
        self._tick()

    def stop(self):
        self.stopped = True

    def _tick(self):
        if self.stopped:
            return
        api = self.app.api
        if api.token and getattr(api, "online", True):
            def fetch():
                people = api.get(CHAT + "/users/online")
                try:
                    groups = api.get(CHAT + "/groups") if (api.user or {}).get("roles") != "customer" else []
                except Exception:
                    groups = []
                return people, groups
            self.app.run_bg(fetch, self._got, lambda e: None, msg="")
        self.app.after(PEOPLE_POLL_MS * 2, self._tick)

    def _got(self, res):
        people, groups = res if isinstance(res, tuple) else (res, [])
        people = people if isinstance(people, list) else rows(people)
        total = 0
        new_from = []
        for g in groups if isinstance(groups, list) else []:
            n = int(g.get("unread") or 0)
            total += n
            key = "g%s" % g.get("id")
            if n > self.last.get(key, 0):
                new_from.append("👥 " + (g.get("name") or "Group"))
            self.last[key] = n
        for p in people:
            n = int(p.get("unread") or 0)
            total += n
            if n > self.last.get(p.get("id"), 0):
                new_from.append(full_name(p))
            self.last[p.get("id")] = n
        self.app.chat_unread(total)
        if new_from and not self.first:
            scr = self.app.screens.get("chat")
            if not (scr is not None and scr.winfo_ismapped()):
                toast(self.app, "New message", "From %s\nOpen Live Chat in the menu to reply." %
                      ", ".join(new_from[:3]) + (" and others" if len(new_from) > 3 else ""), kind="info")
        self.first = False
