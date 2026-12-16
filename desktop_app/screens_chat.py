"""
Live Chat - talk to everyone who uses the app (same chat as the website's chat bubble).

The desktop checks for new messages every few seconds (the website gets them live).
Messages written while offline wait in Offline Sync and are sent when back online.
Right-click a message (or click its ⋯) to Reply, Copy text, Forward, Edit or Delete it - like WhatsApp.
"Select messages..." copies, forwards or deletes several at once; 🧹 clears the whole chat (only for you).
🤖 AFG Assistant (top of the list) answers questions about using the system - online through the server, and from
his built-in guide (kevin_guide.py) when the computer is offline.
"""
import base64
import datetime
import os
import tkinter as tk
from tkinter import ttk, messagebox

import attach_store
import config
import json
import kevin_guide
from local_store import data_dir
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
        self._reply = None               # {"id", "name", "text"} while replying
        self._editing = None             # the message being edited
        self._kevin_busy = False         # waiting for the assistant's answer
        self._loading = False
        self._timer = None
        self._ptimer = None
        # One narrow column, like the website's chat panel:
        #   people list  ->  click someone  ->  conversation (with a back arrow)
        # ---------------- people list
        left = self.list_view = ttk.Frame(self)
        left.pack(fill="both", expand=True)
        self.tab = tk.StringVar(value="staff")
        self.dept = tk.StringVar(value=ALL_DEPTS)
        tk.Button(left, text="🤖  Ask AFG Assistant  ·  AI help", command=self.open_kevin, bg="#7c3aed",
                  fg="white", activebackground="#6d28d9", activeforeground="white", relief="flat", bd=0,
                  cursor="hand2", font=("Segoe UI", 10, "bold"), pady=6).pack(fill="x", pady=(0, 6))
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
            self.dept_box = ttk.Combobox(self.dept_row, textvariable=self.dept, state="readonly")
            self.dept_box.pack(fill="x")
            self.dept_box.bind("<<ComboboxSelected>>", lambda e: self._show_people())
            self.new_group_btn = ttk.Button(left, text="➕ New group", command=self.new_group)
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self._show_people())
        self.search_lbl = ttk.Label(left, text="🔍 Search people or role", foreground="#64748b")
        self.search_lbl.pack(anchor="w")
        self.search_entry = ttk.Entry(left, textvariable=self.search)
        self.search_entry.pack(fill="x", pady=(0, 4))
        self.conn = ttk.Label(left, text="", foreground="#64748b")
        self.conn.pack(side="bottom", anchor="w", pady=(4, 0))
        self.list = TableView(left, columns=["name", "status", "unread"], show_tools=False, height=12)
        self.list.pack(fill="both", expand=True)
        self.list.on_select = self._pick
        try:
            self.list.tree.tag_configure("unread", background="#fee2e2")
            self.list.tree.tag_configure("online", foreground="#15803d")
            self.list.tree.column("name", width=190, stretch=True)
            self.list.tree.column("status", width=80, stretch=False)
            self.list.tree.column("unread", width=50, stretch=False, anchor="center")
        except tk.TclError:
            pass

        # ---------------- conversation (shown instead of the list)
        right = self.conv_view = ttk.Frame(self)
        top = ttk.Frame(right)
        top.pack(fill="x")
        ttk.Button(top, text="←", width=3, command=self.back_to_list).pack(side="left")
        self.leave_btn = ttk.Button(top, text="⎋", width=3, command=self.leave_group)
        self.members_btn = ttk.Button(top, text="👥", width=3, command=self.edit_group)
        ttk.Button(top, text="🎥", width=3, command=lambda: self.call(True)).pack(side="right")
        ttk.Button(top, text="🧹", width=3, command=self.clear_chat).pack(side="right", padx=(0, 2))
        ttk.Button(top, text="📞", width=3, command=lambda: self.call(False)).pack(side="right", padx=2)
        self.who = ttk.Label(top, text="", font=("Segoe UI", 11, "bold"))
        self.who.pack(side="left", padx=(6, 0))
        self.who_sub = ttk.Label(right, text="", foreground="#64748b", font=("Segoe UI", 8))
        self.who_sub.pack(anchor="w", pady=(0, 4))
        # typing area first, at the bottom, so it is always visible
        comp = ttk.Frame(right)
        comp.pack(side="bottom", fill="x", pady=(4, 0))
        ttk.Button(comp, text="📎", width=3, command=self.attach).pack(side="left", anchor="s")
        self.emoji_btn = ttk.Button(comp, text="😊", width=3, command=self.toggle_emojis)
        self.emoji_btn.pack(side="left", anchor="s", padx=(2, 0))
        self.emoji_popup = None
        self.draft = tk.Text(comp, height=2, wrap="word", font=("Segoe UI", 10), relief="solid", bd=1)
        self.draft.pack(side="left", fill="x", expand=True, padx=4)
        self.draft.bind("<Return>", self._enter)
        ttk.Button(comp, text="Send", style="Accent.TButton", command=self.send).pack(side="left", anchor="s")
        self.draft.bind("<Escape>", lambda e: self.cancel_bar())
        # "Replying to ..." / "Editing message" bar, just above the typing box
        self.bar = tk.Frame(right, bg="#ede9fe", highlightthickness=0)
        self.bar_title = tk.Label(self.bar, text="", bg="#ede9fe", fg="#6d28d9", font=("Segoe UI", 8, "bold"),
                                  anchor="w")
        self.bar_title.pack(side="top", fill="x", padx=(8, 24), pady=(3, 0))
        self.bar_text = tk.Label(self.bar, text="", bg="#ede9fe", fg="#334155", font=("Segoe UI", 9), anchor="w",
                                 justify="left", wraplength=340)
        self.bar_text.pack(side="top", fill="x", padx=(8, 24), pady=(0, 4))
        tk.Button(self.bar, text="✕", command=self.cancel_bar, bg="#ede9fe", fg="#64748b", relief="flat", bd=0,
                  cursor="hand2", activebackground="#ddd6fe").place(relx=1.0, x=-4, y=4, anchor="ne")
        self.pending_lbl = ttk.Label(right, text="", foreground="#4338ca")
        self.pending_lbl.pack(side="bottom", anchor="w")
        box = ttk.Frame(right)
        box.pack(fill="both", expand=True)
        self.text = tk.Text(box, wrap="word", state="disabled", bg="#f1f5f9", relief="flat",
                            font=("Segoe UI", 10), padx=8, pady=6, cursor="arrow")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        self.text.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        t = self.text
        t.tag_configure("mine", justify="right", lmargin1=50, lmargin2=50, rmargin=4,
                        foreground="#1e3a8a", spacing1=6)
        t.tag_configure("theirs", justify="left", lmargin1=4, lmargin2=4, rmargin=50,
                        foreground="#0f172a", spacing1=6)
        t.tag_configure("meta", foreground="#64748b", font=("Segoe UI", 8))
        t.tag_configure("name", font=("Segoe UI", 9, "bold"))
        t.tag_configure("file", foreground="#2563eb", underline=True, font=("Segoe UI", 10))
        t.tag_configure("waiting", foreground="#b45309", font=("Segoe UI", 8, "italic"))
        t.tag_configure("empty", foreground="#94a3b8", justify="center", spacing1=30)
        t.tag_configure("note", foreground="#64748b", justify="center", font=("Segoe UI", 8, "italic"))
        t.tag_configure("quote", foreground="#6d28d9", background="#ede9fe", font=("Segoe UI", 9))
        t.tag_configure("deleted", foreground="#64748b", font=("Segoe UI", 10, "italic"))
        t.tag_configure("dots", foreground="#94a3b8", font=("Segoe UI", 10, "bold"))
        t.tag_configure("flash", background="#fef08a")
        t.tag_configure("fwd", foreground="#64748b", font=("Segoe UI", 8, "italic"))

    # ---------------- emojis (like WhatsApp: click to add, the picker stays open for more)
    def toggle_emojis(self):
        if self.emoji_popup is not None:
            self.close_emojis()
            return
        self.emoji_popup = EmojiPicker(self, self.emoji_btn, self._add_emoji)

    def close_emojis(self):
        if self.emoji_popup is not None:
            try:
                if self.emoji_popup.winfo_exists():
                    self.emoji_popup.close()
            except tk.TclError:
                pass
            self.emoji_popup = None

    def _add_emoji(self, e):
        try:
            self.draft.insert("insert", e)
            self.draft.focus_set()
        except tk.TclError:
            pass

    def back_to_list(self):
        """← : back to the people list (like the website)."""
        self.close_emojis()
        self.cancel_bar()
        self.active = None
        self.messages = []
        self._sig = None
        self._clear_file()
        self.conv_view.pack_forget()
        self.list_view.pack(fill="both", expand=True)
        try:
            self.list.tree.selection_remove(self.list.tree.selection())
        except tk.TclError:
            pass
        self.load_people()

    def _show_conversation(self):
        self.list_view.pack_forget()
        self.conv_view.pack(fill="both", expand=True)

    def call(self, video):
        """Voice / video call with the selected person (opens the call window)."""
        if (self.active or {}).get("_kevin"):
            messagebox.showinfo("AFG Assistant", "AFG Assistant is the system's AI helper - it can't take calls. Just type your question. 🙂")
            return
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
            data.append({"name": name + ("  · " + role if role else ""),
                         "status": "● Online" if p.get("online") else "Offline", "role": role,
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
        self.cancel_bar()
        self.active = dict(p)
        self._show_conversation()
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
        if a.get("_kevin"):
            self.who.config(text="🤖 AFG Assistant  (AI)")
            self.who_sub.config(text="Helps only with using the system")
            return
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
        if self.active.get("_kevin"):
            msgs = self._kevin_load()
            sig = repr([(m["id"], m["message"]) for m in msgs])
            if sig != self._sig or force:
                self._sig = sig
                self.messages = msgs
                self._render()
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
                sig = repr([(m.get("id"), m.get("message"), m.get("deleted")) for m in msgs])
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
            sig = repr([(m.get("id"), m.get("read"), m.get("message"), m.get("deleted")) for m in msgs])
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
        elif not self.messages and (self.active or {}).get("_kevin"):
            t.insert("end", "AFG Assistant\n", ("theirs", "name"))
            t.insert("end", "Hi %s! 👋 I'm AFG Assistant. Ask me how to do anything in the %s system, or ask me to look "
                            "something up - an order's status (\"status of order DP46278\") or your sales today. "
                            "I can read information but I never change anything.\n\nTry: %s\n"
                     % (self.me.get("firstname") or "there", config.COMPANY_NAME,
                        "  ·  ".join(kevin_guide.suggestions(self._my_role()))), ("theirs",))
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
            mt = "m%s" % m.get("id")                  # every part of this message carries this tag
            t.insert("end", "%s  " % name, (side, "name", mt))
            t.insert("end", chat_time(m.get("timestamp")), (side, "meta", mt))
            if m.get("edited"):
                t.insert("end", "  · edited", (side, "meta", mt))
            if mine and not is_group and not m.get("deleted") and not (self.active or {}).get("_kevin"):
                t.insert("end", "   " + ("✓✓ read" if m.get("read") else "✓ sent"), (side, "meta", mt))
            if not m.get("deleted") and not m.get("_waiting"):
                dots = "dots%s" % m.get("id")
                t.insert("end", "   ⋯", (side, "dots", mt, dots))
                t.tag_bind(dots, "<Button-1>", lambda e, msg=m: self._menu(e, msg))
                t.tag_bind(dots, "<Enter>", lambda e: t.configure(cursor="hand2"))
                t.tag_bind(dots, "<Leave>", lambda e: t.configure(cursor="arrow"))
            t.insert("end", "\n", (side, mt))
            q = m.get("reply")
            if q:
                qt = "q%s" % m.get("id")
                who = "You" if q.get("sender_id") == my_id else (q.get("sender_name") or "Message")
                t.insert("end", " ┃ %s: %s \n" % (who, q.get("text") or ""), (side, "quote", mt, qt))
                t.tag_bind(qt, "<Button-1>", lambda e, rid=q.get("id"): self._jump(rid))
                t.tag_bind(qt, "<Enter>", lambda e: t.configure(cursor="hand2"))
                t.tag_bind(qt, "<Leave>", lambda e: t.configure(cursor="arrow"))
            if m.get("forwarded") and not m.get("deleted"):
                t.insert("end", "↪ Forwarded\n", (side, "fwd", mt))
            if m.get("deleted"):
                t.insert("end", "🚫 This message was deleted\n", (side, "deleted", mt))
            if m.get("message"):
                t.insert("end", m["message"] + "\n", (side, mt))
            if not m.get("deleted") and not m.get("_waiting"):
                t.tag_bind(mt, "<Button-3>", lambda e, msg=m: self._menu(e, msg))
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
        if (self.active or {}).get("_kevin"):
            messagebox.showinfo("AFG Assistant", "AFG Assistant answers questions about the system; it can't open files.")
            return
        files = pick_files(self, room=1, max_bytes=config.CHAT_MAX_BYTES)       # 80 MB in chat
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
        if (self.active or {}).get("_kevin"):
            self._ask_kevin(text)
            return
        if self._editing:
            self._save_edit(text)
            return
        f = self._pending_file
        if not text and not f:
            return
        is_group = bool(self.active.get("_group"))
        payload = {"message": text} if is_group else {"receiver_id": self.active.get("id"), "message": text}
        if self._reply:
            payload["reply_to"] = self._reply["id"]
        if f:
            payload.update({"attachment_data": f["base64"], "attachment_name": f["name"],
                            "attachment_type": f["type"], "attachment_size": f["size"]})
        other = self.active.get("id")

        def ok(res):
            self.draft.delete("1.0", "end")
            self._clear_file()
            self.cancel_bar()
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

    # ------------------------------------------------------------ reply / copy / edit / delete
    def _menu(self, event, m):
        mine = m.get("sender_id") == self.me.get("id")
        menu = tk.Menu(self, tearoff=0)
        if (self.active or {}).get("_kevin"):
            menu.add_command(label="📋  Copy text", command=lambda: self.copy_text(m))
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()
            return "break"
        menu.add_command(label="↩  Reply", command=lambda: self.start_reply(m))
        if m.get("message"):
            menu.add_command(label="📋  Copy text", command=lambda: self.copy_text(m))
        menu.add_command(label="↪  Forward...", command=lambda: self.forward([m]))
        menu.add_command(label="☑  Select messages...", command=lambda: self.select_messages(m))
        if mine and m.get("message"):
            menu.add_command(label="✏  Edit", command=lambda: self.start_edit(m))
        menu.add_separator()
        menu.add_command(label="🗑  Delete...", command=lambda: self.ask_delete([m]))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    @staticmethod
    def _snippet(m):
        if m.get("deleted"):
            return "This message was deleted"
        text = " ".join((m.get("message") or "").split())
        if text:
            return text if len(text) <= 90 else text[:87] + "..."
        return "📎 " + (m.get("attachment_name") or "File") if (m.get("has_attachment") or m.get("is_attachment")) else ""

    def _show_bar(self, title, text):
        self.bar_title.config(text=title)
        self.bar_text.config(text=text)
        self.bar.pack(side="bottom", fill="x", before=self.pending_lbl)

    def cancel_bar(self):
        if self._editing:
            self.draft.delete("1.0", "end")
        self._reply = None
        self._editing = None
        try:
            self.bar.pack_forget()
        except tk.TclError:
            pass

    def start_reply(self, m):
        self._editing = None
        mine = m.get("sender_id") == self.me.get("id")
        name = "You" if mine else (m.get("sender_name") or full_name(self.active or {}))
        self._reply = {"id": m.get("id"), "name": name, "text": self._snippet(m)}
        self._show_bar("↩  Replying to %s" % name, self._reply["text"])
        self.draft.focus_set()

    def start_edit(self, m):
        self._reply = None
        self._clear_file()
        self._editing = m
        self.draft.delete("1.0", "end")
        self.draft.insert("1.0", m.get("message") or "")
        self._show_bar("✏  Editing message  (Esc to cancel)", self._snippet(m))
        self.draft.focus_set()

    def copy_text(self, m):
        try:
            self.clipboard_clear()
            self.clipboard_append(m.get("message") or "")
            toast(self, "Live Chat", "Message copied", ms=1500)
        except tk.TclError:
            pass

    def _msg_path(self, m):
        group = bool((self.active or {}).get("_group"))
        return ("%s/groups/messages/%s" if group else "%s/messages/%s") % (CHAT, m.get("id"))

    def _save_edit(self, text):
        m = self._editing
        if not text and not (m.get("has_attachment") or m.get("is_attachment")):
            messagebox.showinfo("Live Chat", "The message cannot be empty.")
            return
        if text == (m.get("message") or "").strip():
            self.cancel_bar()
            return

        def ok(res):
            self._editing = None
            self.cancel_bar()
            self.draft.delete("1.0", "end")
            if isinstance(res, dict) and res.get("queued"):
                self.app.set_status("You are offline - the change will be made when back online")
            self.load_messages(force=True)

        def err(e):
            messagebox.showerror("Live Chat", "Could not edit the message:\n%s" % e)
        path = self._msg_path(m)
        self.bg(lambda: self.api.put(path, {"message": text}), ok, msg="Saving...", err=err)

    def _kind(self):
        return "group" if (self.active or {}).get("_group") else "dm"

    def ask_delete(self, msgs):
        """Delete for me (any message) or for everyone (only when they are all mine)."""
        msgs = [m for m in msgs if m.get("id")]
        if not msgs:
            return
        everyone = all(m.get("sender_id") == self.me.get("id") and not m.get("deleted") for m in msgs)
        DeleteDialog(self, len(msgs), everyone, lambda how: self._delete(msgs, how))

    def _delete(self, msgs, how):
        ids = [m.get("id") for m in msgs]
        if any(self._editing and self._editing.get("id") == i for i in ids) or \
                any(self._reply and self._reply.get("id") == i for i in ids):
            self.cancel_bar()
        kind = self._kind()

        def work():
            if how == "me":
                return self.api.post(CHAT + "/hide", {"kind": kind, "ids": ids})
            last = None
            for m in msgs:
                last = self.api.delete(self._msg_path(m))
            return last

        def ok(res):
            if isinstance(res, dict) and res.get("queued"):
                self.app.set_status("You are offline - it will be done when back online")
            self.load_messages(force=True)

        def err(e):
            messagebox.showerror("Live Chat", "Could not delete:\n%s" % e)
        self.bg(work, ok, msg="Deleting...", err=err)

    def forward(self, msgs):
        msgs = [m for m in msgs if not m.get("deleted") and not m.get("_waiting")
                and (m.get("message") or m.get("has_attachment") or m.get("is_attachment"))]
        if not msgs:
            messagebox.showinfo("Live Chat", "Deleted messages cannot be forwarded.")
            return
        targets = [("g:%s" % g.get("id"), "👥 " + (g.get("name") or "Group"), "Group")
                   for g in (self.groups if not self.is_customer else [])]
        targets += [("u:%s" % p.get("id"), full_name(p), (p.get("role") or "").replace("_", " ").title())
                    for p in self.people]
        kind = self._kind()

        def send(keys):
            body = {"messages": [{"kind": kind, "id": m.get("id")} for m in msgs],
                    "to_users": [int(k[2:]) for k in keys if k.startswith("u:")],
                    "to_groups": [int(k[2:]) for k in keys if k.startswith("g:")]}

            def ok(res):
                n = (res or {}).get("chats", len(keys)) if isinstance(res, dict) else len(keys)
                if isinstance(res, dict) and res.get("queued"):
                    self.app.set_status("You are offline - the messages will be forwarded when back online")
                else:
                    toast(self, "Live Chat", "Forwarded to %s chat%s" % (n, "" if n == 1 else "s"), ms=2000)
                me_open = self.active or {}
                if ("g:%s" if me_open.get("_group") else "u:%s") % me_open.get("id") in keys:
                    self.load_messages(force=True)

            def err(e):
                messagebox.showerror("Live Chat", "Could not forward:\n%s" % e)
            self.bg(lambda: self.api.post(CHAT + "/forward", body), ok, msg="Forwarding...", err=err)
        ForwardDialog(self, len(msgs), targets, send)

    def select_messages(self, first=None):
        """Pick several messages, then copy, forward or delete them together."""
        msgs = [m for m in self.messages if not m.get("system") and not m.get("_waiting")]
        if not msgs:
            return
        my_id = self.me.get("id")
        group = bool((self.active or {}).get("_group"))

        def label(m):
            who = "You" if m.get("sender_id") == my_id else (
                m.get("sender_name") or ("" if group else full_name(self.active or {})) or "Them")
            return who, chat_time(m.get("timestamp")), self._snippet(m)
        SelectDialog(self, msgs, label, first, my_id)

    def copy_many(self, msgs):
        my_id = self.me.get("id")
        lines = []
        for m in msgs:
            if not m.get("message"):
                continue
            who = "You" if m.get("sender_id") == my_id else (m.get("sender_name") or full_name(self.active or {}))
            lines.append(("%s: %s" % (who, m["message"])) if len(msgs) > 1 else m["message"])
        if not lines:
            messagebox.showinfo("Live Chat", "Nothing to copy - files and deleted messages have no text.")
            return
        self.copy_text({"message": "\n".join(lines)})

    def clear_chat(self):
        if not self.active:
            return
        if self.active.get("_kevin"):
            if messagebox.askyesno("AFG Assistant", "Clear your conversation with AFG Assistant?"):
                self._kevin_save([])
                self.load_messages(force=True)
            return
        group = bool(self.active.get("_group"))
        name = self.active.get("name") if group else full_name(self.active)
        if not messagebox.askyesno("Clear chat", "Clear all messages in your chat with %s?\n\nThey are removed only "
                                   "for you; %s still sees them." % (name, "the group" if group else "the other person")):
            return
        body = {"kind": "group" if group else "dm", "chat_id": self.active.get("id")}

        def ok(res):
            self.cancel_bar()
            if isinstance(res, dict) and res.get("queued"):
                self.app.set_status("You are offline - the chat will be cleared when back online")
            else:
                toast(self, "Live Chat", "Chat cleared", ms=1800)
            self.load_messages(force=True)

        def err(e):
            messagebox.showerror("Live Chat", "Could not clear the chat:\n%s" % e)
        self.bg(lambda: self.api.post(CHAT + "/clear", body), ok, msg="Clearing...", err=err)

    def _jump(self, mid):
        """Click on a quote: scroll to the original message and highlight it briefly."""
        t = self.text
        tag = "m%s" % mid
        rng = t.tag_ranges(tag)
        if not rng:
            toast(self, "Live Chat", "That message is no longer in this chat", "info", 2500)
            return
        t.see(rng[0])
        t.tag_add("flash", rng[0], rng[-1])
        t.tag_raise("flash")
        self.after(1600, lambda: t.tag_remove("flash", "1.0", "end"))

    # ------------------------------------------------------------ AFG Assistant (AI help)
    def _my_role(self):
        return (self.me.get("roles") or self.me.get("role") or "").strip()

    def _kevin_file(self):
        return os.path.join(data_dir(), "kevin_chat_%s.json" % (self.me.get("id") or "me"))

    def _kevin_load(self):
        try:
            with open(self._kevin_file(), encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _kevin_save(self, msgs):
        try:
            with open(self._kevin_file(), "w", encoding="utf-8") as fh:
                json.dump(msgs[-60:], fh, ensure_ascii=False)
        except OSError:
            pass

    def open_kevin(self):
        self.cancel_bar()
        self.active = {"id": "kevin", "_kevin": True, "firstname": "AFG Assistant"}
        self._show_conversation()
        self.messages = []
        self._sig = None
        self._clear_file()
        self._show_who()
        self.load_messages(force=True)
        self.draft.focus_set()

    def _ask_kevin(self, text):
        if not text or self._kevin_busy:
            return
        msgs = self._kevin_load()
        me = self.me.get("id")
        now = datetime.datetime.now().isoformat(timespec="seconds")
        msgs.append({"id": len(msgs) + 1, "sender_id": me, "message": text, "timestamp": now})
        self._kevin_save(msgs)
        self.draft.delete("1.0", "end")
        self.load_messages(force=True)
        self._kevin_busy = True
        self.who_sub.config(text="typing...")
        history = [{"role": "user" if m["sender_id"] == me else "assistant", "content": m["message"]}
                   for m in msgs[-12:]]
        role, name = self._my_role(), full_name(self.me)

        def work():
            try:
                res = self.api._http("POST", CHAT + "/assistant", {"messages": history}, timeout=40)
                if isinstance(res, dict) and res.get("reply"):
                    return res["reply"]
            except Exception:
                pass
            reply, _ = kevin_guide.answer(text, role, name)          # offline: the built-in guide
            return reply + "\n\n(Offline answer from the assistant's built-in guide.)"

        def done(reply):
            self._kevin_busy = False
            cur = self._kevin_load()
            cur.append({"id": len(cur) + 1, "sender_id": "kevin", "message": reply,
                        "timestamp": datetime.datetime.now().isoformat(timespec="seconds")})
            self._kevin_save(cur)
            if (self.active or {}).get("_kevin"):
                self._show_who()
                self.load_messages(force=True)

        def failed(e):
            done(kevin_guide.answer(text, role, name)[0])
        self.bg(work, done, msg="", err=failed)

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
            self.members_btn.pack_forget()
            self.leave_btn.pack_forget()
            self.back_to_list()
        self.bg(lambda: self.api.post("%s/groups/%s/leave" % (CHAT, g.get("id")), {}), ok, msg="",
                err=lambda e: messagebox.showerror("Group", "Could not leave the group:\n%s" % e))


EMOJI_GROUPS = [
    ("😊", "Smileys", "😀 😃 😄 😁 😆 😅 😂 🤣 😊 😇 🙂 🙃 😉 😌 😍 🥰 😘 😗 😙 😚 😋 😛 😝 😜 🤪 🤨 🧐 🤓 😎 🤩 🥳 😏 "
                       "😒 😞 😔 😟 😕 🙁 😣 😖 😫 😩 🥺 😢 😭 😤 😠 😡 🤬 🤯 😳 🥵 🥶 😱 😨 😰 😥 😓 🤗 🤔 🤭 🤫 "
                       "🤥 😶 😐 😑 😬 🙄 😯 😦 😧 😮 😲 🥱 😴 🤤 😪 😵 🤐 🥴 🤢 🤮 🤧 😷 🤒 🤕"),
    ("👍", "Hands", "👍 👎 👌 ✌ 🤞 🤟 🤘 🤙 👈 👉 👆 👇 ☝ ✋ 🤚 🖐 🖖 👋 🤝 🙏 ✍ 💪 👏 🙌 👐 🤲"),
    ("❤", "Hearts", "❤ 🧡 💛 💚 💙 💜 🖤 🤍 🤎 💔 💕 💞 💓 💗 💖 💘 💝 💯 ✨ 🔥 ⭐ 🌟 🎉 🎊"),
    ("📎", "Work", "✅ ❌ ⚠ 📌 📎 📄 📁 🖨 💻 📱 ☎ 📞 📧 📦 🚚 ⏰ 📅 💰 💵 🧾 🏷 ✂ 🎨 🖌 📐"),
    ("☕", "Food & fun", "☕ 🍵 🍔 🍕 🍟 🍗 🍚 🍲 🍰 🎂 🍫 🍎 🍌 🍊 🥤 🍺 ⚽ 🏆 🎁 🎈 🙈 🙉 🙊 😺"),
]


def _recent_file():
    from local_store import data_dir
    return os.path.join(data_dir(), "recent_emojis.json")


def recent_emojis():
    try:
        import json
        with open(_recent_file(), encoding="utf-8") as fh:
            v = json.load(fh)
        return [e for e in v if isinstance(e, str)][:24]
    except Exception:
        return []


def remember_emoji(e):
    try:
        import json
        r = [e] + [x for x in recent_emojis() if x != e]
        with open(_recent_file(), "w", encoding="utf-8") as fh:
            json.dump(r[:24], fh)
    except Exception:
        pass


class DeleteDialog(tk.Toplevel):
    """Delete for everyone / Delete for me / Cancel (like WhatsApp)."""

    def __init__(self, parent, count, everyone, on_pick):
        tk.Toplevel.__init__(self, parent)
        self.title("Delete")
        self.resizable(False, False)
        self.transient(parent.winfo_toplevel())
        self.configure(bg="#ffffff", padx=16, pady=14)
        what = "this message" if count == 1 else "%d messages" % count
        tk.Label(self, text="Delete %s?" % what, bg="#ffffff", font=("Segoe UI", 11, "bold")).pack(pady=(0, 10))

        def pick(how):
            self.destroy()
            on_pick(how)
        if everyone:
            tk.Button(self, text="🗑  Delete for everyone", bg="#fef2f2", fg="#dc2626", relief="flat", padx=12, pady=6,
                      cursor="hand2", command=lambda: pick("everyone")).pack(fill="x", pady=2)
        tk.Button(self, text="🙈  Delete for me", bg="#f1f5f9", fg="#0f172a", relief="flat", padx=12, pady=6,
                  cursor="hand2", command=lambda: pick("me")).pack(fill="x", pady=2)
        tk.Button(self, text="Cancel", bg="#ffffff", fg="#64748b", relief="flat", padx=12, pady=4,
                  cursor="hand2", command=self.destroy).pack(fill="x", pady=(2, 0))
        if not everyone:
            tk.Label(self, text="Only your own messages can be deleted for everyone.", bg="#ffffff", fg="#94a3b8",
                     font=("Segoe UI", 8)).pack(pady=(6, 0))
        self.bind("<Escape>", lambda e: self.destroy())
        self.grab_set()


class ForwardDialog(tk.Toplevel):
    """Pick people and/or groups to forward to (click to tick, search to find)."""

    def __init__(self, parent, count, targets, on_send):
        tk.Toplevel.__init__(self, parent)
        self.title("Forward")
        self.geometry("340x460")
        self.transient(parent.winfo_toplevel())
        self.configure(padx=10, pady=10)
        self.targets = targets            # [(key, name, sub)]
        self.picked = set()
        self.on_send = on_send
        ttk.Label(self, text="↪  Forward %d message%s to..." % (count, "" if count == 1 else "s"),
                  font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.q = tk.StringVar()
        self.q.trace_add("write", lambda *a: self._fill())
        e = ttk.Entry(self, textvariable=self.q)
        e.pack(fill="x", pady=(6, 4))
        e.focus_set()
        box = ttk.Frame(self)
        box.pack(fill="both", expand=True)
        self.lb = tk.Listbox(box, selectmode="multiple", activestyle="none", font=("Segoe UI", 10),
                             selectbackground="#2563eb", relief="solid", bd=1, exportselection=False)
        sb = ttk.Scrollbar(box, orient="vertical", command=self.lb.yview)
        self.lb.configure(yscrollcommand=sb.set)
        self.lb.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.lb.bind("<<ListboxSelect>>", lambda e: self._changed())
        self.count = ttk.Label(self, text="", foreground="#64748b")
        self.count.pack(anchor="w", pady=(4, 0))
        self.btn = ttk.Button(self, text="Forward", style="Accent.TButton", command=self._send)
        self.btn.pack(fill="x", pady=(6, 0))
        self.shown = []
        self._fill()
        self.bind("<Escape>", lambda e: self.destroy())
        self.grab_set()

    def _fill(self):
        q = self.q.get().strip().lower()
        self.shown = [t for t in self.targets if not q or q in (t[1] + " " + t[2]).lower()]
        self.lb.delete(0, "end")
        for i, (key, name, sub) in enumerate(self.shown):
            self.lb.insert("end", "  %s   %s" % (name, "· " + sub if sub else ""))
            if key in self.picked:
                self.lb.selection_set(i)
        self._count()

    def _changed(self):
        sel = set(self.lb.curselection())
        for i, t in enumerate(self.shown):
            if i in sel:
                self.picked.add(t[0])
            else:
                self.picked.discard(t[0])
        self._count()

    def _count(self):
        n = len(self.picked)
        self.count.config(text="%d chat%s picked" % (n, "" if n == 1 else "s") if n else "Click names to pick them")
        self.btn.config(text="Forward to %d" % n if n else "Forward")

    def _send(self):
        if not self.picked:
            messagebox.showinfo("Forward", "Pick at least one person or group.", parent=self)
            return
        keys = list(self.picked)
        self.destroy()
        self.on_send(keys)


class SelectDialog(tk.Toplevel):
    """Tick several messages, then Copy / Forward / Delete them together."""

    def __init__(self, chat, msgs, label, first, my_id):
        tk.Toplevel.__init__(self, chat)
        self.chat, self.msgs, self.my_id = chat, msgs, my_id
        self.title("Select messages")
        self.geometry("420x480")
        self.transient(chat.winfo_toplevel())
        self.configure(padx=10, pady=10)
        ttk.Label(self, text="☑  Click messages to select them", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        box = ttk.Frame(self)
        box.pack(fill="both", expand=True, pady=6)
        self.lb = tk.Listbox(box, selectmode="multiple", activestyle="none", font=("Segoe UI", 10),
                             selectbackground="#2563eb", relief="solid", bd=1, exportselection=False)
        sb = ttk.Scrollbar(box, orient="vertical", command=self.lb.yview)
        self.lb.configure(yscrollcommand=sb.set)
        self.lb.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for i, m in enumerate(msgs):
            who, when, text = label(m)
            self.lb.insert("end", "  %s  %s:  %s" % (when, who, text))
            if first is not None and m.get("id") == first.get("id"):
                self.lb.selection_set(i)
                self.lb.see(i)
        self.lb.bind("<<ListboxSelect>>", lambda e: self._count())
        self.info = ttk.Label(self, text="", foreground="#64748b")
        self.info.pack(anchor="w")
        row = ttk.Frame(self)
        row.pack(fill="x", pady=(6, 0))
        ttk.Button(row, text="📋 Copy", command=self._copy).pack(side="left", expand=True, fill="x", padx=(0, 3))
        ttk.Button(row, text="↪ Forward", command=self._forward).pack(side="left", expand=True, fill="x", padx=3)
        ttk.Button(row, text="🗑 Delete", command=self._delete).pack(side="left", expand=True, fill="x", padx=(3, 0))
        self._count()
        self.bind("<Escape>", lambda e: self.destroy())

    def _picked(self):
        return [self.msgs[i] for i in self.lb.curselection()]

    def _count(self):
        n = len(self.lb.curselection())
        self.info.config(text="%d selected" % n)

    def _need(self):
        p = self._picked()
        if not p:
            messagebox.showinfo("Select messages", "Click one or more messages first.", parent=self)
        return p

    def _copy(self):
        p = self._need()
        if p:
            self.destroy()
            self.chat.copy_many(p)

    def _forward(self):
        p = self._need()
        if p:
            self.destroy()
            self.chat.forward(p)

    def _delete(self):
        p = self._need()
        if p:
            self.destroy()
            self.chat.ask_delete(p)


class EmojiPicker(tk.Toplevel):
    """Small pop-up above the 😊 button: category tabs + a grid of emojis. Click one to add it."""
    COLS = 8

    def __init__(self, parent, anchor, on_pick):
        tk.Toplevel.__init__(self, parent)
        self.on_pick = on_pick
        self.overrideredirect(True)
        self.configure(bg="#cbd5e1")
        try:
            self.attributes("-topmost", True)
        except tk.TclError:
            pass
        box = tk.Frame(self, bg="white")
        box.pack(fill="both", expand=True, padx=1, pady=1)
        tabs = tk.Frame(box, bg="white")
        tabs.pack(fill="x")
        self.tab_btns = []
        recent = recent_emojis()
        self.groups = ([("🕘", "Recent", " ".join(recent))] if recent else []) + EMOJI_GROUPS
        for i, (icon, name, _) in enumerate(self.groups):
            b = tk.Button(tabs, text=icon, font=("Segoe UI Emoji", 12), relief="flat", bd=0, bg="white",
                          activebackground="#e0e7ff", cursor="hand2", command=lambda i=i: self.show(i))
            b.pack(side="left", fill="x", expand=True, ipady=2)
            self.tab_btns.append(b)
        tk.Button(tabs, text="✕", relief="flat", bd=0, bg="white", fg="#64748b", cursor="hand2",
                  command=self.close).pack(side="right", padx=4)
        wrap = tk.Frame(box, bg="white")
        wrap.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(wrap, bg="white", highlightthickness=0, width=8 * 38, height=190)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.grid_frame = tk.Frame(self.canvas, bg="white")
        self.canvas.create_window((0, 0), window=self.grid_frame, anchor="nw")
        self.grid_frame.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(int(-e.delta / 120), "units"))
        self.bind("<Escape>", lambda e: self.close())
        self.show(0)
        try:
            self.update_idletasks()
            w, h = self.winfo_reqwidth(), self.winfo_reqheight()
            x = anchor.winfo_rootx()
            y = anchor.winfo_rooty() - h - 4
            self.geometry("+%d+%d" % (max(0, x), max(0, y)))
        except (tk.TclError, TypeError):
            pass

    def show(self, i):
        for j, b in enumerate(self.tab_btns):
            b.configure(bg="#e0e7ff" if j == i else "white")
        for w in self.grid_frame.winfo_children():
            w.destroy()
        emojis = [e for e in self.groups[i][2].split(" ") if e]
        for k, e in enumerate(emojis):
            b = tk.Button(self.grid_frame, text=e, font=("Segoe UI Emoji", 15), relief="flat", bd=0, bg="white",
                          activebackground="#f1f5f9", cursor="hand2", width=2, command=lambda e=e: self.pick(e))
            b.grid(row=k // self.COLS, column=k % self.COLS, padx=1, pady=1)
            b.bind("<MouseWheel>", lambda ev: self.canvas.yview_scroll(int(-ev.delta / 120), "units"))
        try:
            self.canvas.yview_moveto(0)
        except tk.TclError:
            pass

    def pick(self, e):
        remember_emoji(e)
        self.on_pick(e)

    def close(self):
        try:
            self.destroy()
        except tk.TclError:
            pass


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
            is_open = getattr(self.app, "chat_open", lambda: False)()
            if not is_open:
                toast(self.app, "New message", "From %s\nClick the 💬 button (bottom right) to reply." %
                      ", ".join(new_from[:3]) + (" and others" if len(new_from) > 3 else ""), kind="info")
        self.first = False
