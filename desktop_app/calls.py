"""
Voice and video calls inside the desktop app.

Standard Python has no microphone/camera, so the call itself runs in a small call window that
uses Microsoft Edge's engine (built into Windows 10/11) - opened as an app window, without an
address bar. The page comes from a tiny server inside this app (127.0.0.1 only), and every call
set-up message goes through the main server exactly like the website's calls, so desktop and
website users can call each other both ways.

Only Python's standard library is used.
"""
import json
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from tkinter import ttk, messagebox
from urllib.parse import urlencode

try:
    import winsound                      # Windows ring sound
except ImportError:                      # pragma: no cover
    winsound = None

from local_store import data_dir

SIGNAL = "/api/chat/signal"
UPDATES = "/api/chat/updates"
PORTS = range(47815, 47825)              # fixed ports, so "allow microphone/camera" is remembered
INCOMING_POLL_MS = 3000
RING_SECONDS = 45


def _here():
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


def _name(u):
    return (("%s %s" % ((u or {}).get("firstname") or "", (u or {}).get("lastname") or "")).strip()
            or (u or {}).get("name") or (u or {}).get("email") or "User")


def find_browser():
    """Edge (in every Windows 10/11), else Chrome. Returns the program path or None."""
    pf = [os.environ.get(k) for k in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
    names = [r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"]
    for n in names:
        for base in pf:
            if base:
                p = os.path.join(base, n)
                if os.path.exists(p):
                    return p
    return None


# =====================================================================
class CallSession(object):
    """One call: serves the call page, passes its messages to the server, watches the window."""

    def __init__(self, api, me, peer, video, mode, offer=None, ice=None, on_done=None, group=None, call_id=None,
                 inviter=None):
        self.api, self.me, self.peer, self.video, self.mode = api, me, peer, bool(video), mode
        self.offer, self.ice = offer, list(ice or [])
        # group calls: mode "group" (I start it) or "group_join" (I was invited)
        self.group = group            # {"id", "name", "members": [...]}
        self.call_id = call_id
        self.inviter = inviter
        self.on_done = on_done
        self.done = False
        self.end_sent = False
        self.proc = None
        self.server = self._start_server()
        self.url = "http://127.0.0.1:%d/call.html" % self.server.server_address[1]

    # ---------------- talking to the main server (never queued offline: a call is live or nothing)
    def send(self, kind, data=None, to=None):
        if kind == "end":
            if self.end_sent:
                return {"success": True}
            self.end_sent = True
        to = to or (self.peer or {}).get("id")
        if not to:
            return {"success": False, "error": "no one to send to"}
        try:
            return self.api._http("POST", SIGNAL, {"to": to, "kind": kind, "data": data or {}})
        except Exception as e:
            return {"success": False, "error": str(e)}

    def group_members(self):
        """Current members of the call's group (fresh from the server)."""
        try:
            for g in self.api._http("GET", "/api/chat/groups") or []:
                if g.get("id") == (self.group or {}).get("id"):
                    self.group["members"] = g.get("members") or []
                    self.group["name"] = g.get("name") or self.group.get("name")
        except Exception:
            pass
        return self.group.get("members") or []

    def poll_group(self):
        try:
            r = self.api._http("GET", UPDATES)
        except Exception:
            return []
        mine = []
        for s in (r or {}).get("signals") or []:
            d = s.get("data") or {}
            if d.get("call_id") == self.call_id:
                mine.append(s)
            elif s.get("kind") in ("offer", "invite"):          # someone else calls: busy
                try:
                    self.api._http("POST", SIGNAL, {"to": s.get("from"), "kind": "decline",
                                                    "data": {"busy": True, "call_id": d.get("call_id")}})
                except Exception:
                    pass
        return mine

    def poll(self):
        try:
            r = self.api._http("GET", "%s?%s" % (UPDATES, urlencode({"with": self.peer["id"]})))
        except Exception:
            return []
        mine = []
        for s in (r or {}).get("signals") or []:
            if s.get("from") == self.peer["id"]:
                mine.append(s)
            elif s.get("kind") == "offer":          # someone else calls while we're busy
                try:
                    self.api._http("POST", SIGNAL, {"to": s.get("from"), "kind": "decline", "data": {"busy": True}})
                except Exception:
                    pass
        return mine

    # ---------------- the little page server (only reachable from this computer)
    def _start_server(self):
        sess = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, obj, code=200):
                b = json.dumps(obj).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def _body(self):
                n = int(self.headers.get("Content-Length") or 0)
                try:
                    return json.loads(self.rfile.read(n) or b"{}")
                except ValueError:
                    return {}

            def do_GET(self):
                p = self.path.split("?")[0]
                if p == "/call.html":
                    with open(os.path.join(_here(), "call.html"), "rb") as fh:
                        b = fh.read()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                elif p == "/info":
                    me = {"id": sess.me.get("id"), "name": _name(sess.me)}
                    if sess.group is not None:
                        members = [m for m in sess.group_members() if m.get("id") != me["id"]]
                        self._json({"mode": sess.mode, "video": sess.video, "me": me, "call_id": sess.call_id,
                                    "inviter": sess.inviter,
                                    "group": {"id": sess.group.get("id"), "name": sess.group.get("name"),
                                              "members": [{"id": m.get("id"), "name": _name(m)} for m in members]}})
                    else:
                        self._json({"mode": sess.mode, "video": sess.video, "offer": sess.offer, "ice": sess.ice,
                                    "peer": {"id": sess.peer["id"], "name": _name(sess.peer)}, "me": me})
                elif p == "/poll":
                    if sess.done:
                        self._json({"signals": []})
                    else:
                        self._json({"signals": sess.poll_group() if sess.group is not None else sess.poll()})
                else:
                    self._json({"error": "not found"}, 404)

            def do_POST(self):
                p = self.path.split("?")[0]
                if p == "/signal":
                    b = self._body()
                    self._json(sess.send(b.get("kind"), b.get("data"), b.get("to")) or {})
                elif p == "/signal-end":            # window closed with the X
                    if sess.group is not None:
                        for m in sess.group.get("members") or []:
                            if m.get("id") != sess.me.get("id"):
                                sess.send("leave", {"call_id": sess.call_id}, m.get("id"))
                        sess.end_sent = True
                        self._json({"ok": True})
                    else:
                        self._json(sess.send("end"))
                elif p == "/ended":
                    self._json({"ok": True})
                    threading.Thread(target=sess.close, daemon=True).start()
                else:
                    self._json({"error": "not found"}, 404)

        for port in PORTS:
            try:
                srv = ThreadingHTTPServer(("127.0.0.1", port), H)
                break
            except OSError:
                continue
        else:
            srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv

    # ---------------- the call window
    def open_window(self):
        exe = find_browser()
        if not exe:
            import webbrowser
            webbrowser.open(self.url)
            return
        profile = os.path.join(data_dir(), "call_window")
        os.makedirs(profile, exist_ok=True)
        w, h = (760, 600) if self.video else (420, 560)
        if self.group is not None:
            w, h = (980, 680) if self.video else (520, 600)
        args = [exe, "--app=" + self.url, "--user-data-dir=" + profile, "--window-size=%d,%d" % (w, h),
                "--no-first-run", "--no-default-browser-check", "--disable-features=Translate",
                "--autoplay-policy=no-user-gesture-required"]
        flags = 0x08000000 if os.name == "nt" else 0          # no console window
        self.proc = subprocess.Popen(args, creationflags=flags)
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self):
        try:
            self.proc.wait()
        except Exception:
            pass
        time.sleep(0.5)
        if not self.done:                 # window closed with the X before the page said goodbye
            if self.group is not None:
                if not self.end_sent:
                    for m in self.group.get("members") or []:
                        if m.get("id") != self.me.get("id"):
                            self.send("leave", {"call_id": self.call_id}, m.get("id"))
            else:
                self.send("end")
            self.close()

    def close(self):
        if self.done:
            return
        self.done = True
        try:
            if self.proc and self.proc.poll() is None:
                time.sleep(1.0)           # let the page finish its "call ended" message
                if self.proc.poll() is None:
                    self.proc.terminate()
        except Exception:
            pass
        try:
            self.server.shutdown()
            self.server.server_close()
        except Exception:
            pass
        if self.on_done:
            self.on_done(self)


# =====================================================================
class CallManager(object):
    """Runs while signed in: starts calls and watches for incoming calls."""

    def __init__(self, app):
        self.app = app
        self.session = None
        self.dialog = None
        self.stopped = False
        self._buffer = {}              # caller id -> early call set-up messages (ice) before answering
        self._polling = False
        self.app.after(1500, self._tick)

    def stop(self):
        self.stopped = True
        self._close_dialog()
        if self.session:
            s = self.session
            s.send("end")
            threading.Thread(target=s.close, daemon=True).start()

    @property
    def busy(self):
        return self.session is not None and not self.session.done

    # ---------------- outgoing
    def call(self, peer, video):
        if self.busy:
            messagebox.showinfo("Call", "You are already on a call.")
            return
        if not peer or not peer.get("id"):
            return
        self._start(peer, video, "call")

    def group_call(self, group, video):
        """Start a group call (everyone in the group is invited; up to 10 people)."""
        if self.busy:
            messagebox.showinfo("Call", "You are already on a call.")
            return
        me = (self.app.api.user or {}).get("id")
        call_id = "g%s-%d-%s" % (group.get("id"), int(time.time() * 1000), me)
        self._start(None, video, "group", group={"id": group.get("id"), "name": group.get("name"),
                                                 "members": list(group.get("members") or [])}, call_id=call_id)

    def _start(self, peer, video, mode, offer=None, ice=None, group=None, call_id=None, inviter=None):
        try:
            self.session = CallSession(self.app.api, self.app.api.user or {}, peer, video, mode,
                                       offer=offer, ice=ice, on_done=self._session_done, group=group,
                                       call_id=call_id, inviter=inviter)
            self.session.open_window()
        except Exception as e:
            self.session = None
            messagebox.showerror("Call", "Could not start the call window:\n%s" % e)

    def _session_done(self, s):
        if self.session is s:
            self.session = None

    # ---------------- incoming
    def _tick(self):
        if self.stopped:
            return
        api = self.app.api
        if api.token and not self.busy and not self._polling and getattr(api, "online", True):
            self._polling = True
            self.app.run_bg(lambda: api._http("GET", UPDATES), self._got, self._failed, msg="")
        self.app.after(INCOMING_POLL_MS, self._tick)

    def _failed(self, e):
        self._polling = False

    def _got(self, r):
        self._polling = False
        if self.stopped:
            return
        signals = (r.get("signals") if isinstance(r, dict) else None) or []
        for s in signals:
            kind, frm = s.get("kind"), s.get("from")
            d = s.get("data") or {}
            if d.get("call_id"):                       # group call messages
                if kind == "invite":
                    if self.busy or self.dialog:
                        self._send_to(frm, "decline", {"busy": True, "call_id": d.get("call_id")})
                    else:
                        self._ring_group(s)
                elif kind == "offer":                 # for a group call we're not in
                    self._send_to(frm, "decline", {"busy": True, "call_id": d.get("call_id")})
                continue
            if kind == "offer":
                if self.busy or self.dialog:
                    self._send_to(frm, "decline", {"busy": True})
                else:
                    self._ring(s)
            elif kind == "ice":
                self._buffer.setdefault(frm, []).append((s.get("data") or {}).get("candidate"))
            elif kind in ("end", "decline") and self.dialog and self.dialog.caller == frm:
                self._close_dialog()
                self._missed(frm)

    def _send_to(self, to, kind, data=None):
        api = self.app.api
        self.app.run_bg(lambda: api._http("POST", SIGNAL, {"to": to, "kind": kind, "data": data or {}}),
                        None, lambda e: None, msg="")

    def _ring(self, s):
        d = s.get("data") or {}
        frm = s.get("from")
        self._buffer[frm] = []
        name = d.get("from_name") or "Someone"
        self.dialog = IncomingCallDialog(self.app, name, bool(d.get("video")),
                                         on_accept=lambda: self._accept(s), on_decline=lambda: self._decline(frm))
        self.dialog.caller = frm
        self.dialog.caller_name = name

    def _ring_group(self, s):
        d = s.get("data") or {}
        frm = s.get("from")
        title = "%s\n%s is starting a group call" % (d.get("group_name") or "Group", d.get("from_name") or "Someone")
        self.dialog = IncomingCallDialog(self.app, title, bool(d.get("video")),
                                         on_accept=lambda: self._join_group(s),
                                         on_decline=lambda: self._decline_group(s), group=True)
        self.dialog.caller = None            # group rings stop on their own after 45 s
        self.dialog.caller_name = d.get("from_name")

    def _join_group(self, s):
        d = s.get("data") or {}
        self._close_dialog()
        self._start(None, bool(d.get("video")), "group_join",
                    group={"id": d.get("group_id"), "name": d.get("group_name"), "members": []},
                    call_id=d.get("call_id"), inviter=s.get("from"))

    def _decline_group(self, s):
        self._close_dialog()
        self._send_to(s.get("from"), "decline", {"call_id": (s.get("data") or {}).get("call_id")})

    def _accept(self, s):
        d = s.get("data") or {}
        frm = s.get("from")
        self._close_dialog()
        ice = [c for c in self._buffer.pop(frm, []) if c]
        self._start({"id": frm, "name": d.get("from_name") or "Caller"}, bool(d.get("video")), "answer",
                    offer={"sdp": d.get("sdp")}, ice=ice)

    def _decline(self, frm):
        self._close_dialog()
        self._buffer.pop(frm, None)
        self._send_to(frm, "decline")

    def _missed(self, frm):
        try:
            from ui import toast
            toast(self.app, "Missed call", "You missed a call. Click the 💬 button to call back.", kind="info")
        except Exception:
            pass

    def _close_dialog(self):
        if self.dialog:
            try:
                self.dialog.stop()
            except Exception:
                pass
            self.dialog = None


# =====================================================================
class IncomingCallDialog(tk.Toplevel):
    """Rings and shows Accept / Decline."""

    def __init__(self, app, name, video, on_accept, on_decline, group=False):
        tk.Toplevel.__init__(self, app)
        self.app, self.on_accept, self.on_decline = app, on_accept, on_decline
        self.caller = None
        self.ringing = True
        self.title("Incoming call")
        self.configure(bg="#0f172a")
        self.resizable(False, False)
        self.attributes("-topmost", True)
        self.protocol("WM_DELETE_WINDOW", self._decline)
        w, h = 340, 220
        try:
            x = app.winfo_rootx() + max(0, (app.winfo_width() - w) // 2)
            y = app.winfo_rooty() + 80
            self.geometry("%dx%d+%d+%d" % (w, h, x, y))
        except tk.TclError:
            pass
        kind = ("👥 Group video call" if video else "👥 Group voice call") if group else \
            ("🎥 Incoming video call" if video else "📞 Incoming voice call")
        tk.Label(self, text=kind, bg="#0f172a", fg="#cbd5e1", font=("Segoe UI", 10)).pack(pady=(22, 4))
        tk.Label(self, text=name, bg="#0f172a", fg="#ffffff", font=("Segoe UI", 14 if group else 16, "bold"),
                 justify="center").pack()
        row = tk.Frame(self, bg="#0f172a")
        row.pack(pady=26)
        tk.Button(row, text="Join" if group else "Accept", command=self._accept, bg="#16a34a", fg="white", activebackground="#15803d",
                  relief="flat", font=("Segoe UI", 11, "bold"), width=10, cursor="hand2").pack(side="left", padx=10)
        tk.Button(row, text="Decline", command=self._decline, bg="#dc2626", fg="white", activebackground="#b91c1c",
                  relief="flat", font=("Segoe UI", 11, "bold"), width=10, cursor="hand2").pack(side="left", padx=10)
        try:
            self.lift()
            self.focus_force()
        except tk.TclError:
            pass
        self._started = time.time()
        self._ring()

    def _ring(self):
        if not self.ringing:
            return
        if time.time() - self._started > RING_SECONDS:
            self._decline()
            return
        try:
            if winsound:
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
            else:
                self.bell()
        except Exception:
            pass
        self.after(1500, self._ring)

    def stop(self):
        self.ringing = False
        try:
            self.destroy()
        except tk.TclError:
            pass

    def _accept(self):
        self.ringing = False
        self.on_accept()

    def _decline(self):
        self.ringing = False
        self.on_decline()
