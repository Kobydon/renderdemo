"""
Floating calculator for the desktop app (a "Calculator" button beside the chat button;
clicking it opens a small calculator above it, like the chat panel).

The maths is done by a small parser (no eval), with shop-calculator rules:
  200 - 10%  -> 180      (percent of the number before it, for + and -)
  50 * 10%   -> 5        (10% = 0.1 for * and /)
Python 3.7, standard library only.
"""
import re
import tkinter as tk
from tkinter import ttk

_TOKEN = re.compile(r"\s*(\d+\.?\d*|\.\d+|[-+*/()%])")


class CalcError(ValueError):
    pass


def _tokens(text):
    text = (text or "").replace("×", "*").replace("÷", "/").replace("−", "-").replace(",", "")
    out, pos = [], 0
    text = text.strip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m:
            raise CalcError("Unexpected '%s'" % text[pos].strip())
        out.append(m.group(1))
        pos = m.end()
        while pos < len(text) and text[pos].isspace():
            pos += 1
    return out


class _Parser(object):
    def __init__(self, toks):
        self.t, self.i = toks, 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self):
        tok = self.peek()
        self.i += 1
        return tok

    def expr(self):
        val, _ = self.term()
        while self.peek() in ("+", "-"):
            op = self.take()
            rhs, pct = self.term()
            if pct is not None:          # 200 - 10%  -> 200 - 20
                rhs = val * pct / 100.0
            val = val + rhs if op == "+" else val - rhs
        return val

    def term(self):
        val, pct = self.factor()
        while self.peek() in ("*", "/"):
            op = self.take()
            rhs, _ = self.factor()
            if op == "*":
                val *= rhs
            else:
                if rhs == 0:
                    raise CalcError("Cannot divide by 0")
                val /= rhs
            pct = None
        return val, pct

    def factor(self):
        tok = self.peek()
        if tok == "-":
            self.take()
            v, p = self.factor()
            return -v, (-p if p is not None else None)
        if tok == "+":
            self.take()
            return self.factor()
        if tok == "(":
            self.take()
            v = self.expr()
            if self.take() != ")":
                raise CalcError("Missing )")
        elif tok is not None and tok not in "+-*/()%":
            self.take()
            v = float(tok)
        else:
            raise CalcError("Incomplete")
        if self.peek() == "%":
            self.take()
            return v / 100.0, v
        return v, None


def evaluate(text):
    """Work out a calculator expression. Raises CalcError when it can't."""
    toks = _tokens(text)
    if not toks:
        raise CalcError("Empty")
    p = _Parser(toks)
    v = p.expr()
    if p.peek() is not None:
        raise CalcError("Unexpected '%s'" % p.peek())
    return v


def fmt(v):
    """Show a result nicely: whole numbers without .0, others up to 10 places, thousands separated."""
    if abs(v) >= 1e15:
        return "%g" % v
    s = ("%.10f" % v).rstrip("0").rstrip(".")
    if s in ("-0", ""):
        s = "0"
    neg = s.startswith("-")
    whole, _, dec = s.lstrip("-").partition(".")
    whole = "{:,}".format(int(whole))
    return ("-" if neg else "") + whole + ("." + dec if dec else "")


class CalculatorPanel(tk.Frame):
    """The calculator itself: a typing box, the live answer, buttons and the last few sums."""
    KEYS = [["C", "⌫", "%", "÷"],
            ["7", "8", "9", "×"],
            ["4", "5", "6", "−"],
            ["1", "2", "3", "+"],
            ["±", "0", ".", "="]]

    def __init__(self, parent, on_close=None):
        tk.Frame.__init__(self, parent, bg="#ffffff", highlightthickness=1, highlightbackground="#cbd5e1")
        self.on_close = on_close
        self.history = []
        head = tk.Frame(self, bg="#0f766e")
        head.pack(fill="x")
        tk.Label(head, text="🧮  Calculator", bg="#0f766e", fg="white", font=("Segoe UI", 11, "bold")).pack(
            side="left", padx=10, pady=6)
        tk.Button(head, text="✕", command=self.close, bg="#0f766e", fg="white", relief="flat", bd=0,
                  activebackground="#115e59", activeforeground="white", cursor="hand2",
                  font=("Segoe UI", 11)).pack(side="right", padx=8)
        body = tk.Frame(self, bg="#ffffff", padx=10, pady=8)
        body.pack(fill="both", expand=True)
        self.hist_lbl = tk.Label(body, text="", bg="#ffffff", fg="#94a3b8", anchor="e", justify="right",
                                 font=("Segoe UI", 9))
        self.hist_lbl.pack(fill="x")
        self.var = tk.StringVar()
        self.entry = tk.Entry(body, textvariable=self.var, font=("Segoe UI", 18), justify="right", relief="flat",
                              bg="#f1f5f9", highlightthickness=1, highlightbackground="#e2e8f0",
                              highlightcolor="#0f766e")
        self.entry.pack(fill="x", ipady=6)
        self.result = tk.Label(body, text="0", bg="#ffffff", fg="#0f172a", anchor="e",
                               font=("Segoe UI", 14, "bold"))
        self.result.pack(fill="x", pady=(4, 6))
        grid = tk.Frame(body, bg="#ffffff")
        grid.pack(fill="both", expand=True)
        for r, row in enumerate(self.KEYS):
            grid.rowconfigure(r, weight=1)
            for c, key in enumerate(row):
                grid.columnconfigure(c, weight=1, uniform="calc")
                if key == "=":
                    bg, fg, abg = "#0f766e", "white", "#115e59"
                elif key in ("÷", "×", "−", "+", "%"):
                    bg, fg, abg = "#e0f2f1", "#0f766e", "#ccfbf1"
                elif key in ("C", "⌫", "±"):
                    bg, fg, abg = "#f1f5f9", "#b91c1c" if key == "C" else "#334155", "#e2e8f0"
                else:
                    bg, fg, abg = "#f8fafc", "#0f172a", "#e2e8f0"
                tk.Button(grid, text=key, bg=bg, fg=fg, activebackground=abg, relief="flat", bd=0,
                          cursor="hand2", font=("Segoe UI", 13, "bold"),
                          command=lambda k=key: self.press(k)).grid(row=r, column=c, sticky="nsew", padx=2, pady=2)
        bottom = tk.Frame(body, bg="#ffffff")
        bottom.pack(fill="x", pady=(6, 0))
        tk.Button(bottom, text="📋 Copy answer", command=self.copy, bg="#ffffff", fg="#0f766e", relief="flat",
                  bd=0, cursor="hand2", font=("Segoe UI", 9)).pack(side="left")
        tk.Label(bottom, text="Type or click · Enter = · Esc closes", bg="#ffffff", fg="#94a3b8",
                 font=("Segoe UI", 8)).pack(side="right")
        self.var.trace_add("write", lambda *a: self.live())
        self.entry.bind("<Return>", lambda e: self.press("="))
        self.entry.bind("<KP_Enter>", lambda e: self.press("="))
        self.entry.bind("<Escape>", lambda e: self.close())
        self.entry.bind("<KeyRelease>", lambda e: self.live())

    # ------------------------------------------------------------------ actions
    def focus(self):
        try:
            self.entry.focus_set()
            self.entry.icursor("end")
        except tk.TclError:
            pass

    def live(self):
        text = self.var.get()
        if not text.strip():
            self.result.config(text="0", fg="#0f172a")
            return
        try:
            self.result.config(text="= " + fmt(evaluate(text)), fg="#0f172a")
        except CalcError:
            self.result.config(text="…", fg="#94a3b8")

    def press(self, key):
        text = self.var.get()
        if key == "C":
            self.var.set("")
        elif key == "⌫":
            self.var.set(text[:-1])
        elif key == "±":
            self.var.set(text[1:] if text.startswith("-") else "-" + text if text else "-")
        elif key == "=":
            try:
                v = evaluate(text)
            except CalcError as e:
                self.result.config(text=str(e), fg="#b91c1c")
                return
            self.history = (self.history + ["%s = %s" % (text.strip(), fmt(v))])[-3:]
            self.hist_lbl.config(text="\n".join(self.history))
            self.var.set(fmt(v).replace(",", ""))
        else:
            self.var.set(text + key)
        self.live()
        self.focus()

    def copy(self):
        try:
            v = fmt(evaluate(self.var.get())).replace(",", "")
        except CalcError:
            v = self.var.get()
        try:
            self.clipboard_clear()
            self.clipboard_append(v)
            self.result.config(text="Copied " + v, fg="#0f766e")
        except tk.TclError:
            pass

    def close(self):
        if self.on_close:
            self.on_close()
