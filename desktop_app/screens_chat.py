"""
Team Chat - talk to everyone who uses the app (same chat as the website's chat bubble).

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
    title = "Team Chat"

    def __init__(self, parent, app):
        Screen.__init__(self, parent, app)
        self.me = self.api.user or {}
        self.people = []
        self.active = None
        self.messages = []
        self._sig = None
        self._pending_file = None
        self._loading = False
        self._timer = None
        self._ptimer = None
        self.header(text="Team Chat", buttons=[("Refresh", self.refresh)])

        pw = ttk.PanedWindow(self, orient="horizontal")
        pw.pack(fill="both", expand=True)

        # ---------------- people
        left = ttk.Frame(pw, padding=(0, 0, 6, 0))
        pw.add(left, weight=1)
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self._show_people())
        ttk.Label(left, text="Search people or role").pack(anchor="w")
        ttk.Entry(left, textvariable=self.search).pack(fill="x", pady=(0, 4))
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
        self.who = ttk.Label(right, text="Select a person to start chatting", font=("Segoe UI", 12, "bold"))
        self.who.pack(anchor="w")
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
        def ok(res):
            self.people = rows(res) if not isinstance(res, list) else res
            if self.active:
                fresh = [p for p in self.people if p.get("id") == self.active.get("id")]
                if fresh:
                    self.active.update(fresh[0])
                    self._show_who()
            self._show_people()
            when = getattr(self.api, "last_cache_time", None)
            self.conn.config(text="Offline - showing the saved list" if when else
                             "Checking for new messages every few seconds")
            self.app.chat_unread(sum(int(p.get("unread") or 0) for p in self.people))
        self.bg(lambda: self.api.get(CHAT + "/users/online"), ok, msg="", err=lambda e: self.conn.config(
            text="Could not load people: %s" % e))

    def _show_people(self):
        q = self.search.get().strip().lower()
        data = []
        for p in self.people:
            name = full_name(p)
            role = (p.get("role") or "").replace("_", " ")
            if q and q not in name.lower() and q not in role.lower():
                continue
            unread = int(p.get("unread") or 0)
            data.append({"name": name, "status": "● Online" if p.get("online") else "Offline", "role": role,
                         "unread": unread or "", "_p": p,
                         "_tag": "unread" if unread else ("online" if p.get("online") else "")})
        keep = self.active.get("id") if self.active else None
        self.list.set_rows(data)
        if keep is not None:
            for i, r in enumerate(self.list.visible):
                if r["_p"].get("id") == keep:
                    try:
                        self.list.tree.selection_set(str(i))
                    except tk.TclError:
                        pass
                    break

    def _pick(self, r):
        p = (r or {}).get("_p")
        if not p or (self.active and p.get("id") == self.active.get("id")):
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
        self.who.config(text=full_name(a))
        self.who_sub.config(text="%s  ·  %s" % ("● Online" if a.get("online") else "Offline",
                                                (a.get("role") or "").replace("_", " ")))

    def load_messages(self, force=False):
        if not self.active or (self._loading and not force):
            return
        other = self.active.get("id")
        self._loading = True

        def ok(res):
            self._loading = False
            if not self.active or self.active.get("id") != other:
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
        self.bg(lambda: self.api.get("%s/messages/%s" % (CHAT, other)), ok, msg="", err=err)

    def _mark_read(self, other):
        for p in self.people:
            if p.get("id") == other:
                p["unread"] = 0
        self._show_people()
        self.app.chat_unread(sum(int(p.get("unread") or 0) for p in self.people))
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
        for m in self.messages:
            mine = m.get("sender_id") == my_id
            side = "mine" if mine else "theirs"
            name = "You" if mine else full_name(self.active or {})
            t.insert("end", "%s  " % name, (side, "name"))
            t.insert("end", chat_time(m.get("timestamp")), (side, "meta"))
            if mine:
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
            messagebox.showinfo("Team Chat", "Select a person first.")
            return
        text = self.draft.get("1.0", "end").strip()
        f = self._pending_file
        if not text and not f:
            return
        payload = {"receiver_id": self.active.get("id"), "message": text}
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
            messagebox.showerror("Team Chat", "Message not sent:\n%s" % e)
        self.bg(lambda: self.api.post(CHAT + "/messages", payload), ok, msg="Sending...", err=err)

    def open_file(self, m):
        def fetch():
            return self.api.get("%s/messages/%s/attachment" % (CHAT, m.get("id")))

        def ok(a):
            if not isinstance(a, dict) or not a.get("data"):
                messagebox.showerror("Team Chat", "The file could not be found.")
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
                messagebox.showerror("Team Chat", "Could not open the file: %s" % e)
        self.bg(fetch, ok, msg="Opening file...")


class ChatNotifier(object):
    """Runs while signed in: keeps the Team Chat unread count up to date and pops up a notice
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
            self.app.run_bg(lambda: api.get(CHAT + "/users/online"), self._got, lambda e: None, msg="")
        self.app.after(PEOPLE_POLL_MS * 2, self._tick)

    def _got(self, res):
        people = res if isinstance(res, list) else rows(res)
        total = 0
        new_from = []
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
                toast(self.app, "New message", "From %s\nOpen Team Chat in the menu to reply." %
                      ", ".join(new_from[:3]) + (" and others" if len(new_from) > 3 else ""), kind="info")
        self.first = False
