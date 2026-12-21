"""
Celebrations through the year for the desktop app (the website shows the same ones):
Christmas (tree + Father Christmas), Easter, Ramadan, Eid, Ghana Month / Independence Day and the
national days, Farmers' Day and New Year.
Which one shows is decided by festive_calendar.theme_for(); the drawings are in festive_scenes.py.

- Sign-in screen: a big animated card on the left with the greeting.
- Main window: a small card at the bottom of the sidebar.
Nothing shows on days without a celebration. The ✕ in its corner hides it on this computer until the
celebration is over (remembered in festive_hidden.txt in the app's data folder).
Python 3.7, standard library only.
"""
import datetime
import math
import os
import random
import tkinter as tk

import christmas
import festive_calendar
from festive_scenes import SCENES


def _mix(colour, other, f):
    """Blend two #rrggbb colours (f = share of `other`)."""
    a = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(other[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[k] + (b[k] - a[k]) * f) for k in range(3))


class SceneCanvas(tk.Canvas):
    """One celebration scene, drawn and animated on a canvas.

    box = (x, y, size): where the 200 x 270 drawing goes and how tall it is.
    card = (x0, y0, x1, y1): the sky-coloured card behind it (None = the whole canvas).
    text = (x, y, wrap, title size): where the greeting goes (None = no greeting).
    lane = (x0, x1, bottom, width): where the dove / tractor rides.
    """

    def __init__(self, parent, theme, width, height, bg, box, card=None, text=None, lane=None, bits=20,
                 text_colours=None):
        tk.Canvas.__init__(self, parent, width=width, height=height, bg=bg, highlightthickness=0, bd=0)
        self.W, self.H = width, height
        self.theme = theme
        self.sc = SCENES[theme["theme"]]
        self.ox, self.oy, size = box
        self.k = size / 270.0
        self.tick = 0
        self.anim = []          # [item, kind, phase, colour, base_x, base_y, last_dx, last_dy]
        self.waves = []         # [item, original points, left x, width]
        self.bits = []
        self._sky(card or (0, 0, width, height))
        for shape in self.sc["shapes"]:
            self._shape(shape, self.P, self.k)
        if text:
            self._greeting(text, text_colours or self.sc["ink"])
        self.rider = None
        if lane and self.sc.get("rider"):
            x0, x1, bottom, w = lane
            self.rider = {"x": float(x0), "x0": x0, "x1": x1 - w, "top": bottom - w * 0.5, "k": w / 160.0,
                          "dir": 1, "pause": 0, "bob": 0}
            self._draw_rider()
        self._particles(bits)
        self._job = self.after(110, self._animate)

    # ------------------------------------------------------------------ drawing
    def P(self, x, y):
        return self.ox + x * self.k, self.oy + y * self.k

    def _sky(self, card):
        x0, y0, x1, y1 = card
        top, bottom = self.sc["sky"]
        steps = 20
        for i in range(steps):
            ya = y0 + (y1 - y0) * i / float(steps)
            yb = y0 + (y1 - y0) * (i + 1) / float(steps) + 1
            self.create_rectangle(x0, ya, x1, min(yb, y1), fill=_mix(top, bottom, i / float(steps - 1)), outline="")

    def _shape(self, s, P, k, tags=()):
        kind, p, fill = s["k"], s.get("p"), s.get("f")
        if kind == "group":
            for c in s["ch"]:
                item = self._shape(dict(c, k="poly", p=self._as_poly(c)) if c["k"] == "rect" else c, P, k, tags)
                if s.get("a") == "wave" and item:
                    self.waves.append([item, list(self.coords(item)), None, None])
            allx = [x for w in self.waves for x in w[1][0::2]]
            if allx:
                for w in self.waves:
                    w[2], w[3] = min(allx), max(allx) - min(allx) or 1
            return None
        if kind == "rect":
            item = self.create_rectangle(*P(p[0], p[1]), *P(p[2], p[3]), fill=fill, outline="", tags=tags)
        elif kind == "oval":
            item = self.create_oval(*P(p[0], p[1]), *P(p[2], p[3]), fill=fill, outline="", tags=tags)
        elif kind == "poly":
            pts = [c for i in range(0, len(p), 2) for c in P(p[i], p[i + 1])]
            item = self.create_polygon(pts, fill=fill, outline="", tags=tags)
        elif kind == "line":
            pts = [c for i in range(0, len(p), 2) for c in P(p[i], p[i + 1])]
            item = self.create_line(pts, fill=fill, width=max(1, s.get("w", 2) * k), capstyle="round",
                                    joinstyle="round", tags=tags)
        elif kind == "text":
            text = str(datetime.date.today().year) if s["t"] == "YEAR" else s["t"]
            item = self.create_text(*P(p[0], p[1] - s.get("fs", 12) * 0.35), text=text, fill=fill,
                                    font=("Georgia", max(7, int(s.get("fs", 12) * k)), "bold" if s.get("b") else ""),
                                    tags=tags)
        else:
            return None
        if s.get("a") or s.get("pose"):
            self.anim.append([item, s.get("a") or "pose" + s["pose"], s.get("d", 0), fill, 0, 0])
        return item

    @staticmethod
    def _as_poly(c):
        """A rectangle as a polygon with many points along the top and bottom (so it can wave)."""
        x0, y0, x1, y1 = c["p"]
        n = 12
        top = [(x0 + (x1 - x0) * i / n, y0) for i in range(n + 1)]
        bottom = [(x0 + (x1 - x0) * i / n, y1) for i in range(n, -1, -1)]
        return [v for pt in top + bottom for v in pt]

    def _greeting(self, text, ink):
        x, y, wrap, size = text
        flag = "\U0001F1EC\U0001F1ED"                  # Windows Tk can't draw flag emoji: leave it out
        title = self.create_text(x, y, text=self.theme["title"].replace(flag, "").strip(), fill=ink[0],
                                 width=wrap, justify="center", font=("Georgia", size, "bold"), anchor="n")
        try:
            below = self.bbox(title)[3] + 3            # right under the title, however many lines it took
        except (TypeError, IndexError, tk.TclError):
            below = y + size * 1.6
        self.create_text(x, below, text=self.theme["sub"].replace(flag, "").strip(), fill=ink[1], width=wrap,
                         justify="center", font=("Segoe UI", max(8, int(size * 0.58)), "bold"), anchor="n")

    def _particles(self, n):
        rnd = random.Random()
        chars, colours = self.sc["particles"], self.sc["colours"]
        for i in range(n):
            x, y = rnd.uniform(0, self.W), rnd.uniform(-self.H, self.H)
            size = rnd.randint(7, 12) if self.W > 240 else rnd.randint(5, 8)
            item = self.create_text(x, y, text=chars[i % len(chars)], fill=colours[i % len(colours)],
                                    font=("Segoe UI Symbol", size))
            self.bits.append([item, rnd.uniform(0.6, 1.6), rnd.uniform(-0.4, 0.4), rnd.uniform(0, 6.28)])

    # ------------------------------------------------------------------ rider (dove / tractor)
    def _rp(self, u, v):
        R = self.rider
        if R["dir"] < 0:
            u = 160 - u
        return R["x"] + u * R["k"], R["top"] + v * R["k"]

    def _draw_rider(self):
        """(Re)draw the rider; called again, mirrored, each time it turns round."""
        old = set(self.find_withtag("rider"))
        self.delete("rider")
        self.anim = [a for a in self.anim if a[0] not in old]
        for s in self.sc["rider"]:
            self._shape(s, self._rp, self.rider["k"], tags=("rider",))

    def _ride(self):
        R = self.rider
        if not R:
            return
        if R["pause"] > 0:
            R["pause"] -= 1
            if R["pause"] == 0:
                R["dir"] = -R["dir"]
                self._draw_rider()
            return
        off = 0 if self.tick % 6 < 3 else -2
        dy = off - R["bob"]
        step = max(1.0, 4.4 * R["k"]) * R["dir"]
        nx = min(max(R["x"] + step, R["x0"]), R["x1"])
        self.move("rider", nx - R["x"], dy)
        R["bob"], R["top"], R["x"] = off, R["top"] + dy, nx
        if nx in (R["x0"], R["x1"]):
            R["pause"] = 12

    # ------------------------------------------------------------------ animation loop
    def _animate(self):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        self.tick += 1
        t = self.tick
        try:
            for a in self.anim:
                item, kind, d, colour = a[0], a[1], a[2], a[3]
                if kind == "twinkle":
                    self.itemconfigure(item, state="normal" if (t + d) % 22 < 14 else "hidden")
                elif kind == "glow" and colour:
                    self.itemconfigure(item, fill=colour if (t + d) % 16 < 8 else _mix(colour, "#ffffff", .35))
                elif kind == "flicker" and colour:
                    self.itemconfigure(item, fill=colour if (t + d) % 4 < 2 else "#fde047")
                elif kind in ("bob", "sway"):
                    amp, speed = (4.0, 5.0) if kind == "bob" else (1.6, 4.0)
                    off = round(amp * math.sin((t + d) / speed))
                    if kind == "bob":
                        self.move(item, 0, off - a[5])
                        a[5] = off
                    else:
                        self.move(item, off - a[4], 0)
                        a[4] = off
                elif kind in ("poseA", "poseB"):
                    first = (t // 3) % 2 == 0
                    show = first if kind[-1] == "A" else not first
                    self.itemconfigure(item, state="normal" if show else "hidden")
            for item, pts, left, width in self.waves:            # the flag waves
                if left is None or not pts:
                    continue
                new = []
                for i in range(0, len(pts), 2):
                    x, y = pts[i], pts[i + 1]
                    reach = (x - left) / width
                    new += [x, y + 4.0 * self.k * reach * math.sin(reach * 5.5 - t * 0.35)]
                self.coords(item, *new)
            for b in self.bits:
                b[3] += 0.08
                self.move(b[0], b[2] + math.sin(b[3]) * 0.5, b[1])
                c = self.coords(b[0])
                if len(c) >= 2 and c[1] > self.H + 10:
                    self.coords(b[0], random.uniform(0, self.W), -10)
            self._ride()
        except tk.TclError:
            return
        self._job = self.after(110, self._animate)


# ---------------------------------------------------------------------- what the app calls
def today():
    return festive_calendar.theme_for(datetime.date.today())


def _hide_file():
    try:
        from local_store import data_dir
        return os.path.join(data_dir(), "festive_hidden.txt")
    except Exception:
        return None


def _hide_key(t):
    """The whole season (Easter's wording changes during it); Ghana days and the two Eids are months
    apart, so those also carry the month. Same rule as the website."""
    d = datetime.date.today()
    key = "%s|%d" % (t["theme"], d.year)
    return key + ("|%d" % d.month if t["theme"] in ("ghana", "eid") else "")


def is_hidden(t):
    path = _hide_file()
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip() == _hide_key(t)
    except (OSError, TypeError):
        return False


def hide(t):
    path = _hide_file()
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(_hide_key(t))
    except (OSError, TypeError):
        pass                    # could not save: hidden until the app is closed


def _add_close(scene, t):
    """A small ✕ in the card's top-right corner: hides it until the celebration is over."""
    def close(e=None):
        hide(t)
        try:
            scene.destroy()     # its animation stops by itself
        except tk.TclError:
            pass
    x = tk.Label(scene, text="✕", bg="#0f172a", fg="white", cursor="hand2", font=("Segoe UI", 9, "bold"),
                 padx=5, pady=0)
    x.place(relx=1.0, x=-4, y=4, anchor="ne")
    x.bind("<Button-1>", close)
    x.bind("<Enter>", lambda e: x.config(bg="#dc2626"))
    x.bind("<Leave>", lambda e: x.config(bg="#0f172a"))
    return scene


def login_scene(parent):
    """Big animated card for the sign-in screen (None on days with no celebration)."""
    t = today()
    if not t or is_hidden(t):
        return None
    return _add_close(_login_scene(parent, t), t)


def _login_scene(parent, t):
    if t["theme"] == "christmas":
        return christmas.ChristmasTree(parent, width=290, height=490, bg="#0f2b4a", size=300, tree_y=30,
                                       greeting=True, snow=45, sky=("#0b1f38", "#1d4e7e"), santa=(8, 282, 478, 120))
    return SceneCanvas(parent, t, width=290, height=490, bg="#ffffff", box=(34, 14, 300),
                       text=(145, 322, 270, 17), lane=(8, 282, 478, 120), bits=30)


def sidebar_scene(parent, bg):
    """Small animated card for the bottom of the sidebar (None on days with no celebration)."""
    t = today()
    if not t or is_hidden(t):
        return None
    return _add_close(_sidebar_scene(parent, bg, t), t)


def _sidebar_scene(parent, bg, t):
    if t["theme"] == "christmas":
        return christmas.ChristmasTree(parent, width=232, height=130, bg=bg, size=110, tree_x=2, snow=14,
                                       santa=(86, 230, 124, 62))
    sc = SCENES[t["theme"]]
    return SceneCanvas(parent, t, width=232, height=130, bg=bg, box=(6, 8, 114), card=(2, 4, 94, 126),
                       text=(162, 10, 128, 10), text_colours=("#ffffff", "#cbd5e1"),
                       lane=(98, 230, 126, 58) if sc.get("rider") else None, bits=10)
