"""
Animated Christmas tree for the desktop app (same design as the website):
twinkling lights, a pulsing star, moving golden garlands and falling snow.

- Sign-in screen: a big tree on a night-sky card on the left.
- Main window: a small tree at the bottom of the sidebar.
Father Christmas on his sleigh glides back and forth beside the tree.
Shows from 1 December to 6 January.
Python 3.7, standard library only.
"""
import datetime
import math
import random
import tkinter as tk

LIGHTS = [(100, 52, "#ff3b3b"), (86, 70, "#ffd93b"), (116, 74, "#3bb4ff"), (78, 98, "#ff7ae0"),
          (102, 92, "#7dff6b"), (126, 104, "#ff3b3b"), (70, 126, "#3bb4ff"), (94, 120, "#ffd93b"),
          (118, 128, "#ff7ae0"), (140, 132, "#7dff6b"), (60, 160, "#ffd93b"), (84, 154, "#ff3b3b"),
          (108, 160, "#3bb4ff"), (132, 156, "#ffd93b"), (152, 168, "#ff3b3b"), (50, 186, "#7dff6b"),
          (76, 182, "#ff7ae0"), (100, 188, "#ffd93b"), (126, 184, "#7dff6b"), (148, 190, "#3bb4ff")]
BAUBLES = [(92, 80, "#e11d48"), (110, 112, "#f59e0b"), (80, 140, "#2563eb"),
           (124, 146, "#e11d48"), (64, 176, "#f59e0b"), (138, 178, "#9333ea")]
STAR = [(100, 4), (106.5, 19), (122, 19), (109.5, 28.5), (114, 44), (100, 35), (86, 44), (90.5, 28.5),
        (78, 19), (93.5, 19)]
# tiers drawn back to front: (apex, left, right, base sag, colour, shade)
TIERS = [((100, 100), (24, 212), (176, 212), 226, "#1f9d57", "#0b6b3a"),
         ((100, 62), (38, 160), (162, 160), 172, "#2fbf71", "#0e7a43"),
         ((100, 30), (54, 110), (146, 110), 120, "#27a862", "#0b6b3a")]
GARLANDS = [((70, 86), (100, 104), (132, 84)), ((56, 136), (100, 160), (148, 132)),
            ((42, 190), (100, 214), (160, 186))]

# Father Christmas on his sleigh with a reindeer, drawn facing right in a 160 x 80 box (same as the website).
# Each entry: (kind, points or box, options). Mirrored when he rides back to the left.
SANTA = [
    ("line", [(118, 38), (112, 22), (106, 16)], {"fill": "#8b5a2b", "width": 2.2}),
    ("line", [(112, 22), (114, 12)], {"fill": "#8b5a2b", "width": 2.2}),
    ("line", [(150, 24), (148, 10), (142, 4)], {"fill": "#8b5a2b", "width": 2.2}),
    ("line", [(148, 10), (154, 4)], {"fill": "#8b5a2b", "width": 2.2}),
    ("legsA", [((114, 48), (108, 66)), ((136, 48), (142, 66))], {"fill": "#6b4423", "width": 3}),
    ("legsB", [((120, 48), (124, 66)), ((130, 48), (126, 66))], {"fill": "#6b4423", "width": 3}),
    ("oval", (107, 33, 143, 51), {"fill": "#a0673a"}),
    ("poly", [(136, 38), (146, 24), (152, 28), (142, 44)], {"fill": "#a0673a"}),
    ("oval", (141, 20.5, 157, 31.5), {"fill": "#a0673a"}),
    ("nose", (154, 24, 160, 30), {"fill": "#ef4444"}),
    ("oval", (146.8, 22.8, 149.2, 25.2), {"fill": "#111111"}),
    ("line", [(106, 40), (102, 36), (104, 32)], {"fill": "#a0673a", "width": 3}),
    ("rect", (118, 36, 132, 40), {"fill": "#dc2626"}),
    ("line", [(70, 32), (92, 37), (118, 38)], {"fill": "#7c2d12", "width": 1.4}),
    ("oval", (12, 20, 36, 48), {"fill": "#a16207"}),
    ("rect", (16, 16, 25, 25), {"fill": "#22c55e"}),
    ("rect", (25, 13, 33, 23), {"fill": "#3b82f6"}),
    ("oval", (35, 24, 61, 52), {"fill": "#dc2626"}),
    ("rect", (35, 40, 61, 44), {"fill": "#111827"}),
    ("rect", (45, 39, 51, 45), {"fill": "#facc15"}),
    ("line", [(58, 33), (70, 32)], {"fill": "#dc2626", "width": 5}),
    ("oval", (68, 29, 74, 35), {"fill": "#111827"}),
    ("oval", (42.5, 12.5, 57.5, 27.5), {"fill": "#f9d5b5"}),
    ("oval", (41.5, 21, 58.5, 35), {"fill": "#ffffff"}),
    ("oval", (47, 17.5, 48.5, 19.5), {"fill": "#111111"}),
    ("oval", (51.5, 17.5, 53, 19.5), {"fill": "#111111"}),
    ("oval", (48.6, 19.6, 51.4, 22.4), {"fill": "#f87171"}),
    ("poly", [(41, 15), (59, 15), (66, 5)], {"fill": "#dc2626"}),
    ("rect", (40, 13, 60, 17), {"fill": "#ffffff"}),
    ("oval", (64, 2, 70, 8), {"fill": "#ffffff"}),
    ("poly", [(12, 46), (74, 46), (80, 34), (88, 36), (84, 60), (60, 65), (22, 64), (13, 58)], {"fill": "#b91c1c"}),
    ("line", [(14, 48), (74, 48)], {"fill": "#facc15", "width": 2}),
    ("line", [(24, 63), (24, 72)], {"fill": "#94a3b8", "width": 2.5}),
    ("line", [(72, 62), (72, 72)], {"fill": "#94a3b8", "width": 2.5}),
    ("line", [(6, 70), (9, 73), (14, 74), (86, 74), (92, 72), (96, 66)], {"fill": "#cbd5e1", "width": 3}),
]



def in_season(d=None):
    d = d or datetime.date.today()
    return d.month == 12 or (d.month == 1 and d.day <= 6)


def should_show():
    return in_season()


def _dim(colour, factor):
    """Darker version of a #rrggbb colour (for the 'off' moment of a twinkling light)."""
    r, g, b = int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16)
    return "#%02x%02x%02x" % (int(r * factor), int(g * factor), int(b * factor))


def _curve(p0, p1, p2, steps=14):
    """Points along a quadratic curve (for garlands and the snowy edges)."""
    pts = []
    for i in range(steps + 1):
        t = i / float(steps)
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
        pts.append((x, y))
    return pts


class ChristmasTree(tk.Canvas):
    """The tree drawn on a canvas. `size` is the tree height in pixels."""

    def __init__(self, parent, width, height, bg, size, tree_x=None, tree_y=None, greeting=False,
                 snow=30, sky=None, santa=None):
        tk.Canvas.__init__(self, parent, width=width, height=height, bg=bg, highlightthickness=0, bd=0)
        self.W, self.H = width, height
        self.s = size / 270.0
        self.ox = (width - 200 * self.s) / 2.0 if tree_x is None else tree_x
        self.oy = (height - size - (40 if greeting else 0)) / 2.0 if tree_y is None else tree_y
        self.tick = 0
        self.lights, self.flakes, self.garlands = [], [], []
        if sky:
            self._sky(sky)
        self._draw(greeting)
        # santa = (left x, right x, bottom y, width in px): the lane he rides along
        self.santa = None
        if santa:
            x0, x1, bottom, w = santa
            self.santa = {"x": float(x0), "x0": x0, "x1": x1 - w, "base": bottom - w * 0.5,
                          "top": bottom - w * 0.5, "k": w / 160.0, "dir": 1, "pause": 0, "bob": 0}
            self._draw_santa()
        self._snow(snow)
        self._job = self.after(120, self._animate)

    # ------------------------------------------------------------------ drawing
    def P(self, x, y):
        return self.ox + x * self.s, self.oy + y * self.s

    def _flat(self, pts):
        out = []
        for x, y in pts:
            out.extend(self.P(x, y))
        return out

    def _sky(self, colours):
        top, bottom = colours
        steps = 24
        t = [int(top[i:i + 2], 16) for i in (1, 3, 5)]
        b = [int(bottom[i:i + 2], 16) for i in (1, 3, 5)]
        for i in range(steps):
            f = i / float(steps - 1)
            c = "#%02x%02x%02x" % tuple(int(t[k] + (b[k] - t[k]) * f) for k in range(3))
            y0 = self.H * i / float(steps)
            self.create_rectangle(0, y0, self.W, y0 + self.H / float(steps) + 1, fill=c, outline="")
        rnd = random.Random(7)
        for _ in range(int(self.W * self.H / 2500)):             # a few still stars in the sky
            x, y = rnd.uniform(0, self.W), rnd.uniform(0, self.H * 0.55)
            self.create_oval(x, y, x + 1.6, y + 1.6, fill="#e2e8f0", outline="")

    def _draw(self, greeting):
        s = self.s
        # ground snow, trunk, presents
        self.create_oval(*self.P(8, 238), *self.P(192, 262), fill="#e8f1fb", outline="")
        self.create_rectangle(*self.P(88, 208), *self.P(112, 242), fill="#7a4a24", outline="")
        for x0, y0, x1, y1, box, ribbon in ((34, 226, 64, 250, "#e11d48", "#fde047"),
                                            (132, 230, 166, 250, "#2563eb", "#f8fafc")):
            self.create_rectangle(*self.P(x0, y0), *self.P(x1, y1), fill=box, outline="")
            mx = (x0 + x1) / 2.0
            self.create_rectangle(*self.P(mx - 3, y0), *self.P(mx + 3, y1), fill=ribbon, outline="")
            my = (y0 + y1) / 2.0
            self.create_rectangle(*self.P(x0, my - 3), *self.P(x1, my + 3), fill=ribbon, outline="")
        # tiers with a darker right side and a snowy wavy edge
        for apex, left, right, sag, colour, shade in TIERS:
            base = _curve(right, (100, sag), left)
            self.create_polygon(self._flat([apex] + [left] + base[::-1][1:-1] + [right]), fill=colour, outline="")
            self.create_polygon(self._flat([apex, (100, sag - 4), right]), fill=shade, outline="")
            edge = []
            n = 10
            for i in range(n + 1):
                t = i / float(n)
                x = left[0] + (right[0] - left[0]) * t
                y = left[1] + (sag - left[1]) * 4 * t * (1 - t) * 0.5 + (right[1] - left[1]) * t
                edge.append((x, y - (6 if i % 2 else 0)))
            lower = _curve(right, (100, sag + 2), left)
            self.create_polygon(self._flat(edge + lower), fill="#f1f7ff", outline="", smooth=True)
        # golden garlands (dashed, the dashes move)
        for g in GARLANDS:
            pid = self.create_line(self._flat(_curve(*g)), fill="#facc15", width=max(1, int(2.4 * s)),
                                   dash=(2, 4), smooth=True, capstyle="round")
            self.garlands.append(pid)
        # baubles
        r = 6.5 * s
        for x, y, c in BAUBLES:
            cx, cy = self.P(x, y)
            self.create_oval(cx - r, cy - r, cx + r, cy + r, fill=c, outline="")
            self.create_oval(cx - r * .55, cy - r * .55, cx - r * .05, cy - r * .05, fill="#ffffff", outline="")
        # lights, each with a soft halo
        lr = max(1.6, 3.2 * s)
        for i, (x, y, c) in enumerate(LIGHTS):
            cx, cy = self.P(x, y)
            halo = self.create_oval(cx - lr * 1.9, cy - lr * 1.9, cx + lr * 1.9, cy + lr * 1.9, fill="",
                                    outline=_dim(c, .8), width=1)
            dot = self.create_oval(cx - lr, cy - lr, cx + lr, cy + lr, fill=c, outline="")
            self.lights.append((dot, halo, c, i))
        # star with a glow behind it
        cx, cy = self.P(100, 26)
        gr = 22 * s
        self.star_glow = self.create_oval(cx - gr, cy - gr, cx + gr, cy + gr, fill="", outline="#fde68a",
                                          width=max(1, int(2 * s)))
        self.star = self.create_polygon(self._flat(STAR), fill="#ffd21f", outline="#f59e0b", width=max(1, int(s)))
        if greeting:
            gx, gy = self.P(100, 278)
            self.greet = self.create_text(gx, gy, text="Merry Christmas", fill="#fca5a5",
                                          font=("Georgia", max(12, int(16 * s)), "bold"))
            self.create_text(gx, gy + 24 * s + 6, text="& a Happy New Year!", fill="#bbf7d0",
                             font=("Georgia", max(9, int(12 * s)), "italic"))

    def _snow(self, n):
        rnd = random.Random()
        for _ in range(n):
            x, y = rnd.uniform(0, self.W), rnd.uniform(-self.H, self.H)
            size = rnd.randint(7, 13) if self.W > 200 else rnd.randint(5, 8)
            fid = self.create_text(x, y, text="❄", fill="#ffffff", font=("Segoe UI Symbol", size))
            self.flakes.append([fid, rnd.uniform(0.6, 1.8), rnd.uniform(-0.4, 0.4), rnd.uniform(0, 6.28)])

    # ------------------------------------------------------------------ animation
    def _animate(self):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        self.tick += 1
        t = self.tick
        try:
            for dot, halo, c, i in self.lights:            # twinkle: each light has its own rhythm
                on = (t + i * 3) % 20 < 13
                self.itemconfigure(dot, fill=c if on else _dim(c, .35))
                self.itemconfigure(halo, state="normal" if on else "hidden")
            bright = t % 16 < 8                            # star pulse
            self.itemconfigure(self.star, fill="#fff3a6" if bright else "#ffd21f")
            self.itemconfigure(self.star_glow, state="normal" if bright else "hidden")
            for i, g in enumerate(self.garlands):          # garlands seem to run
                self.itemconfigure(g, dashoffset=(t * (1 if i % 2 else -1)) % 6)
            for f in self.flakes:                          # snow falls and drifts
                fid, speed, drift, phase = f
                f[3] = phase + 0.08
                self.move(fid, drift + math.sin(f[3]) * 0.5, speed)
                c = self.coords(fid)
                if len(c) >= 2 and c[1] > self.H + 10:
                    self.coords(fid, random.uniform(0, self.W), -10)
            self._ride()
        except tk.TclError:
            return
        self._job = self.after(110, self._animate)

    # ------------------------------------------------------------------ Father Christmas
    def _sp(self, u, v):
        """A point of the 160 x 80 sleigh drawing on the canvas (mirrored when riding left)."""
        S = self.santa
        if S["dir"] < 0:
            u = 160 - u
        return S["x"] + u * S["k"], S["top"] + v * S["k"]

    def _draw_santa(self):
        S, k = self.santa, self.santa["k"]
        self.delete("santa")
        for kind, pts, opt in SANTA:
            fill = opt.get("fill")
            w = max(1, opt.get("width", 1) * k)
            if kind == "line":
                xy = [c for p in pts for c in self._sp(*p)]
                self.create_line(xy, fill=fill, width=w, capstyle="round", tags=("santa",))
            elif kind in ("legsA", "legsB"):
                for a, b in pts:
                    self.create_line(*self._sp(*a), *self._sp(*b), fill=fill, width=w, capstyle="round",
                                     tags=("santa", kind))
            elif kind == "poly":
                xy = [c for p in pts for c in self._sp(*p)]
                self.create_polygon(xy, fill=fill, outline="", tags=("santa",))
            else:                                   # oval / rect / nose: a box (x0, y0, x1, y1)
                ax, ay = self._sp(pts[0], pts[1])
                bx, by = self._sp(pts[2], pts[3])
                box = (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))
                tags = ("santa", "nose") if kind == "nose" else ("santa",)
                if kind == "rect":
                    self.create_rectangle(*box, fill=fill, outline="", tags=tags)
                else:
                    self.create_oval(*box, fill=fill, outline="", tags=tags)
        self.itemconfigure("legsB", state="hidden")

    def _ride(self):
        S = self.santa
        if not S:
            return
        t = self.tick
        if t % 3 == 0:                              # reindeer gallops, nose glows
            a = (t // 3) % 2 == 0
            self.itemconfigure("legsA", state="normal" if a else "hidden")
            self.itemconfigure("legsB", state="hidden" if a else "normal")
            self.itemconfigure("nose", fill="#ef4444" if a else "#fca5a5")
        off = 0 if t % 6 < 3 else -2                # bumpy ride (always back to the same line)
        dy = off - S["bob"]
        if S["pause"] > 0:                          # short rest at each end, then turn round
            S["pause"] -= 1
            if S["pause"] == 0:
                S["dir"] = -S["dir"]
                self._draw_santa()
            return
        step = max(1.0, 2.2 * S["k"] * 2) * S["dir"]
        nx = min(max(S["x"] + step, S["x0"]), S["x1"])
        self.move("santa", nx - S["x"], dy)
        S["bob"] = off
        S["top"] = S["base"] + off
        S["x"] = nx
        if nx in (S["x0"], S["x1"]):
            S["pause"] = 12


def login_tree(parent):
    """Big tree on a night-sky card, for the sign-in screen (or None out of season)."""
    if not should_show():
        return None
    return ChristmasTree(parent, width=290, height=490, bg="#0f2b4a", size=300, tree_y=30, greeting=True,
                         snow=45, sky=("#0b1f38", "#1d4e7e"), santa=(8, 282, 478, 120))


def sidebar_tree(parent, bg):
    """Small tree for the bottom of the sidebar (or None out of season)."""
    if not should_show():
        return None
    return ChristmasTree(parent, width=232, height=130, bg=bg, size=110, tree_x=2, snow=14,
                         santa=(86, 230, 124, 62))
