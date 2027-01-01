"""The building blocks every panel uses: scrolling page, buttons, text boxes,
the type-to-search drop-down and the number box next to a slider."""
import tkinter as tk
from tkinter import messagebox, ttk

from prefs import _open_folder, _prefs_load, _prefs_set
from theme import BG, BLUE, BORDER, CARD, CYAN, FG, FG_DIM, PURPLE, SURFACE


# Shown when the mouse rests on a slider's name.
HINTS = {
    "Speed": "How fast the voice talks. 100% is normal.",
    "Pitch": "Higher or lower, in semitones. 0 is unchanged.",
    "Volume": "How loud the whole recording is.",
    "Expression": "How big the swings in the voice are. With Kokoro it also acts out the words "
                  "you mark. With other voices it widens the rise and fall of pitch and volume: "
                  "it does not make them angrier. For Qwen3, say how strong in 'How to say it'.",
    "Tone": "Kokoro only: how far the pitch moves on stressed words.",
    "Loudness": "Kokoro only: how much louder stressed words get.",
    "Pace": "Kokoro only: how much words speed up and slow down.",
    "their speed": "Speed for the selected text only.",
    "their pitch": "Pitch for the selected text only.",
    "Depth": "Plus sounds bigger and deeper, minus smaller and lighter. The pitch stays.",
    "Bass": "More or less of the low end.",
    "Echo": "How strong the repeats are. 0 is off.",
    "Echo gap": "Time between the repeats.",
}


class ScrollableFrame(tk.Frame):
    """A page that scrolls, with a scrollbar only while there is something to scroll."""
    def __init__(self, parent, **kw):
        super().__init__(parent, bg=BG, **kw)
        gutter = tk.Frame(self, bg=BG, width=10)   # reserved, so the page does not jump
        gutter.pack(side="right", fill="y")
        gutter.pack_propagate(False)
        self._canvas = tk.Canvas(self, bg=BG, highlightthickness=0)
        self._vsb    = ttk.Scrollbar(gutter, orient="vertical", command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=self._scrolled)
        self._canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self._canvas, bg=BG)
        self._win  = self._canvas.create_window((0,0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda _: self._resized())
        self._canvas.bind("<Configure>", lambda e: (self._canvas.itemconfig(
            self._win, width=e.width), self._resized()))
        for s in ("<MouseWheel>","<Button-4>","<Button-5>"):
            self._canvas.bind(s, self._scroll)

    def _fits(self):
        return self.inner.winfo_reqheight() <= self._canvas.winfo_height()

    def _resized(self):
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))
        if self._fits():
            self._canvas.yview_moveto(0)

    def _scrolled(self, first, last):
        if float(first) <= 0.0 and float(last) >= 1.0:
            self._vsb.pack_forget()
        else:
            self._vsb.pack(fill="y", expand=True)
        self._vsb.set(first, last)

    def _scroll(self, e):
        if self._fits():
            return
        if   e.num==4: self._canvas.yview_scroll(-1, "units")
        elif e.num==5: self._canvas.yview_scroll( 1, "units")
        else:          self._canvas.yview_scroll(int(-1*(e.delta/120)), "units")

    def _scroll_only(self, e):
        self._scroll(e)
        return "break"

    def bind_all_mousewheel(self, w):
        # over a drop-down the wheel must scroll the page, not change the choice
        handler = self._scroll_only if isinstance(w, ttk.Combobox) else self._scroll
        for s in ("<MouseWheel>","<Button-4>","<Button-5>"):
            w.bind(s, handler, add="+")
        for c in w.winfo_children(): self.bind_all_mousewheel(c)


class _ProgressText(tk.Label):
    """The text above a progress bar; tells the bar when to show."""
    on_text = None

    def configure(self, cnf=None, **kw):
        result = super().configure(cnf, **kw)
        changes = dict(cnf) if isinstance(cnf, dict) else {}
        changes.update(kw)
        if "text" in changes and self.on_text:
            self.on_text(changes["text"])
        return result

    config = configure


class WidgetsMixin:
    def _label(self, parent, text, fg=FG, font=("Segoe UI",9), **kw):
        try:    bg = parent.cget("bg")
        except: bg = BG
        return tk.Label(parent, text=text, bg=bg, fg=fg, font=font, **kw)

    def _btn(self, parent, text, cmd, color=SURFACE, fg=FG, bold=False, padx=12, pady=5):
        f = ("Segoe UI",9,"bold") if bold else ("Segoe UI",9)
        b = tk.Button(parent, text=text, command=cmd, bg=color, fg=fg,
                      activebackground=self._lc(color), activeforeground=fg,
                      relief="flat", cursor="hand2", padx=padx, pady=pady, font=f, bd=0,
                      highlightthickness=0)
        b.bind("<Enter>", lambda e: b.config(bg=self._lc(color)))
        b.bind("<Leave>", lambda e: b.config(bg=color))
        return b

    @staticmethod
    def _lc(h):
        r,g,b = int(h[1:3],16), int(h[3:5],16), int(h[5:7],16)
        return f"#{min(255,r+28):02x}{min(255,g+28):02x}{min(255,b+28):02x}"

    def _link(self, parent, text, cmd, font=("Segoe UI",8)):
        """A quiet text button, for things like Reset."""
        b = tk.Button(parent, text=text, command=cmd, bg=parent.cget("bg"), fg=FG_DIM,
                      activebackground=SURFACE, activeforeground=FG, relief="flat", bd=0,
                      highlightthickness=0, cursor="hand2", padx=6, pady=1, font=font)
        b.bind("<Enter>", lambda e: b.config(fg=FG))
        b.bind("<Leave>", lambda e: b.config(fg=FG_DIM))
        return b

    def _row(self, parent, label=None, pady=3, width=16):
        """One line of a form. Labels share a width, so the fields line up."""
        r = tk.Frame(parent, bg=CARD); r.pack(fill="x", pady=pady)
        if label is not None:
            tk.Label(r, text=label, bg=CARD, fg=FG, font=("Segoe UI",9), width=width,
                     anchor="w").pack(side="left")
        return r

    def _entry(self, parent, var, width, **kw):
        return tk.Entry(parent, textvariable=var, width=width, bg=SURFACE, fg=FG,
                        insertbackground=BLUE, relief="flat", font=("Segoe UI",9),
                        highlightthickness=1, highlightbackground=BORDER, highlightcolor=BLUE, **kw)

    def _slider_row(self, parent, label, var, lo, hi, scale, fmt, unit, reset=None, length=230):
        """Label, slider, exact value and Reset. Returns the slider."""
        r = self._row(parent, label, pady=2)
        hint = HINTS.get(label.strip().rstrip(":"))
        if hint:
            self._hint(r.winfo_children()[0], hint)
        slider = ttk.Scale(r, from_=lo, to=hi, orient="horizontal", variable=var, length=length)
        slider.pack(side="left", padx=(0, 8))
        self._value_entry(r, var, lo, hi, scale, fmt, unit)
        if reset is not None:
            self._link(r, "Reset", lambda: var.set(reset)).pack(side="left", padx=(4, 0))
        return slider

    def _hint(self, widget, text, delay=450):
        """Explain `widget` in a small box above it while the mouse rests there."""
        box, wait = [None], [None]

        def hide(*_):
            if wait[0] is not None:
                widget.after_cancel(wait[0]); wait[0] = None
            if box[0] is not None:
                box[0].destroy(); box[0] = None

        def show():
            wait[0] = None
            tip = box[0] = tk.Toplevel(widget)
            tip.wm_overrideredirect(True)
            tk.Label(tip, text=text, bg=SURFACE, fg=FG, font=("Segoe UI", 9), justify="left",
                     wraplength=320, padx=9, pady=6, highlightthickness=1,
                     highlightbackground=BORDER).pack()
            tip.update_idletasks()
            y = widget.winfo_rooty() - tip.winfo_reqheight() - 4
            if y < 0:                               # no room above: below it
                y = widget.winfo_rooty() + widget.winfo_height() + 4
            x = min(widget.winfo_rootx(), widget.winfo_screenwidth() - tip.winfo_reqwidth())
            tip.wm_geometry(f"+{max(x, 0)}+{y}")

        def enter(*_):
            hide()
            wait[0] = widget.after(delay, show)

        widget.bind("<Enter>", enter, add="+")
        for event in ("<Leave>", "<ButtonPress>", "<Unmap>", "<Destroy>"):
            widget.bind(event, hide, add="+")

    def _optional(self, parent, bg=CARD):
        """A part of a page that comes and goes. Returns (frame to fill, show(bool))."""
        holder = tk.Frame(parent, bg=bg, height=1); holder.pack(fill="x")
        body = tk.Frame(holder, bg=bg); body.pack(fill="x")

        def show(flag):
            if flag:
                body.pack(fill="x")
            else:
                body.pack_forget()
                holder.configure(height=1)      # an emptied frame would keep its size
        return body, show

    def _more(self, parent, key, title, watch):
        """A section that opens on click. `watch` is [(variable, its off value)]: while
        closed, the heading still says how many of them are in use."""
        head = self._row(parent, pady=(6, 0))
        body, show = self._optional(parent)
        is_open = [bool(_prefs_load().get("open_" + key, False))]

        def draw(*_):
            used = 0
            for var, off in watch:
                try:
                    used += abs(var.get() - off) > 1e-6
                except (tk.TclError, ValueError, TypeError):
                    pass
            note = f"   ({used} in use)" if used else ""
            button.config(text=("\u25be  " if is_open[0] else "\u25b8  ") + title + note)

        def toggle():
            is_open[0] = not is_open[0]
            _prefs_set("open_" + key, is_open[0])
            show(is_open[0])
            draw()

        button = self._link(head, "", toggle, font=("Segoe UI",9))
        button.pack(side="left")
        for var, _off in watch:
            var.trace_add("write", draw)
        show(is_open[0])
        draw()
        return body

    def _textarea(self, parent, height=6):
        wrap = tk.Frame(parent, bg=BORDER, padx=1, pady=1)
        wrap.pack(fill="x", padx=2, pady=(0,4))
        t = tk.Text(wrap, height=height, width=40, bg=SURFACE, fg=FG,
                    insertbackground=BLUE, relief="flat", highlightthickness=0,
                    font=("Segoe UI",10), wrap="word", padx=10, pady=8)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=t.yview)

        def scrolled(first, last):
            # placed, not packed: showing it must not change how the text wraps
            if float(first) <= 0.0 and float(last) >= 1.0:
                sb.place_forget()
            else:
                sb.place(relx=1.0, rely=0.0, relheight=1.0, anchor="ne")
            sb.set(first, last)

        t.configure(yscrollcommand=scrolled)
        t.pack(side="left", fill="both", expand=True)
        def _mw(e):
            if   e.num==4: t.yview_scroll(-1,"units")
            elif e.num==5: t.yview_scroll( 1,"units")
            else:          t.yview_scroll(int(-1*(e.delta/120)),"units")
            return "break"
        for s in ("<MouseWheel>","<Button-4>","<Button-5>"): t.bind(s, _mw)
        return t

    def _prog_widgets(self, parent, style="Loading"):
        """A line of progress text and a bar. Both are hidden while the text is empty."""
        body, show = self._optional(parent)
        lbl = _ProgressText(body, text="", bg=CARD, fg=FG_DIM, font=("Segoe UI",8),
                            justify="left"); lbl.pack(anchor="w")
        bar = ttk.Progressbar(body, style=f"{style}.Horizontal.TProgressbar",
                               mode="indeterminate", length=200)
        bar.pack(fill="x", pady=(2,6))
        lbl.on_text = lambda text: show(bool(text))
        show(False)
        return lbl, bar

    def _searchable_combo(self, parent, var, full_values, width, preview=None, **pack_kw):
        """A drop-down you can type into. Typing filters the list (entries
        that START with what you typed first, then entries that contain it)
        in our own popup, which never takes keyboard focus - so you keep
        typing. Up/Down move, Enter picks, Esc cancels, click picks.
        `var` only ever receives a real entry, never half-typed text.
        Use cb.set_values(list) to change the list and state "normal" /
        "disabled" (not "readonly"); cb.set(v) / cb.get() act on `var`.
        With `preview`, every row has a play button: preview(entry) is called
        and the menu stays open. It returns True while a sound is being made;
        cb.sample_done(entry) then takes the row's waiting mark away."""
        root = self.root
        disp = tk.StringVar(value=var.get())
        cb = ttk.Combobox(parent, textvariable=disp, width=width,
                          font=("Segoe UI", 9))
        st = {"values": list(full_values), "matches": [], "pop": None, "lb": None,
              "play": None, "busy": None}
        NAV = {"Up", "Down", "Return", "KP_Enter", "Escape", "Tab", "ISO_Left_Tab",
               "Left", "Right", "Home", "End", "Shift_L", "Shift_R", "Control_L",
               "Control_R", "Alt_L", "Alt_R", "Caps_Lock"}

        def _disabled():
            return str(cb.cget("state")) == "disabled"

        def _commit(value):
            var.set(value)
            disp.set(value)

        def _sync_in(*_):
            if disp.get() != var.get():
                disp.set(var.get())
        var.trace_add("write", _sync_in)

        def _hide(revert=False):
            pop = st["pop"]
            if pop is not None:
                try:
                    pop.destroy()
                except tk.TclError:
                    pass
            st["pop"] = st["lb"] = st["play"] = None
            if revert:
                disp.set(var.get())

        def _rank(typed):
            vals = st["values"]
            if not typed:
                return list(vals)
            t = typed.lower()
            first = [v for v in vals if v.lower().startswith(t)]
            rest = [v for v in vals if t in v.lower() and v not in first]
            return first + rest

        def _pick_from_listbox(index):
            if st["matches"] and 0 <= index < len(st["matches"]):
                _commit(st["matches"][index])
            _hide()
            cb.icursor("end")
            cb.selection_range(0, "end")

        def _marks():
            """The play buttons, one per row, kept level with the names."""
            play = st["play"]
            if play is None:
                return
            play.delete(0, "end")
            play.insert("end", *["\u2026" if m == st["busy"] else "\u25b6" for m in st["matches"]])
            play.yview_moveto(st["lb"].yview()[0])

        def _play(event):
            play = st["play"]
            index = play.nearest(event.y)
            if 0 <= index < len(st["matches"]):
                entry = st["matches"][index]
                _busy(entry if preview(entry) else None)
            return "break"

        def _busy(value):
            st["busy"] = value
            _marks()

        def _wheel(event):
            up = event.num == 4 or getattr(event, "delta", 0) > 0
            st["lb"].yview_scroll(-3 if up else 3, "units")
            return "break"

        def _show(matches, current=None):
            if _disabled():
                return
            if not matches:
                _hide()
                return
            st["matches"] = matches
            rows = min(len(matches), 10)
            if st["pop"] is None:
                pop = tk.Toplevel(root)
                pop.withdraw()
                pop.overrideredirect(True)
                pop.configure(bg=BORDER)
                frm = tk.Frame(pop, bg=SURFACE)
                frm.pack(padx=1, pady=1, fill="both", expand=True)
                lb = tk.Listbox(frm, exportselection=False, activestyle="none",
                                bg=SURFACE, fg=FG, selectbackground=CYAN,
                                selectforeground=BG, highlightthickness=0,
                                borderwidth=0, font=("Segoe UI", 9), takefocus=0)
                sb = ttk.Scrollbar(frm, orient="vertical", command=lb.yview,
                                   takefocus=0)

                def scrolled(first, last):
                    sb.set(first, last)
                    if st["play"] is not None:
                        st["play"].yview_moveto(first)

                lb.configure(yscrollcommand=scrolled)
                if preview is not None:
                    play = tk.Listbox(frm, exportselection=False, activestyle="none",
                                      bg=SURFACE, fg=CYAN, selectbackground=CYAN,
                                      selectforeground=BG, highlightthickness=0, borderwidth=0,
                                      font=("Segoe UI", 9), takefocus=0, width=3,
                                      justify="center", cursor="hand2")
                    play.pack(side="left", fill="y")
                    play.bind("<Button-1>", lambda e: "break")
                    play.bind("<B1-Motion>", lambda e: "break")
                    play.bind("<ButtonRelease-1>", _play)
                    play.bind("<Motion>", lambda e: (play.selection_clear(0, "end"),
                                                     play.selection_set(play.nearest(e.y))))
                    play.bind("<Leave>", lambda e: play.selection_clear(0, "end"))
                    for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                        play.bind(seq, _wheel)
                    st["play"] = play
                lb.pack(side="left", fill="both", expand=True)
                st["sb"] = sb
                st["pop"], st["lb"] = pop, lb
                # Listbox's own click binding would grab keyboard focus;
                # take over the mouse handling so focus stays in the entry.
                lb.bind("<Button-1>", lambda e: "break")
                lb.bind("<B1-Motion>", lambda e: "break")
                lb.bind("<ButtonRelease-1>",
                        lambda e: (_pick_from_listbox(lb.nearest(e.y)), "break")[1])
                lb.bind("<Motion>", lambda e: (lb.selection_clear(0, "end"),
                                               lb.selection_set(lb.nearest(e.y))))
            lb = st["lb"]
            lb.delete(0, "end")
            lb.insert("end", *matches)
            lb.configure(height=rows, width=0)      # as wide as its longest entry
            if st["play"] is not None:
                st["play"].configure(height=rows)
                _marks()
            if len(matches) > rows:
                st["sb"].pack(side="right", fill="y", before=st["play"] or lb)
            else:
                st["sb"].pack_forget()
            root.update_idletasks()
            need = st["pop"].winfo_reqwidth() + 12
            w = max(cb.winfo_width(), min(need, root.winfo_screenwidth() - 20))
            x = cb.winfo_rootx()
            y = cb.winfo_rooty() + cb.winfo_height()
            h = st["pop"].winfo_reqheight()
            if y + h > root.winfo_screenheight():
                y = max(0, cb.winfo_rooty() - h)
            st["pop"].geometry(f"{w}x{h}+{x}+{y}")
            st["pop"].deiconify()
            st["pop"].lift()
            lb.selection_clear(0, "end")
            idx = matches.index(current) if current in matches else 0
            lb.selection_set(idx)
            lb.see(idx)

        def _on_key_release(e):
            if e.keysym in NAV:
                return
            _show(_rank(disp.get().strip()))

        def _on_key_press(e):
            if _disabled():
                return
            lb = st["lb"]
            if e.keysym in ("Down", "Up"):
                if st["pop"] is None:
                    _show(_rank(""), var.get())
                else:
                    sel = lb.curselection()
                    i = sel[0] if sel else -1
                    i = min(i + 1, lb.size() - 1) if e.keysym == "Down" else max(i - 1, 0)
                    lb.selection_clear(0, "end")
                    lb.selection_set(i)
                    lb.see(i)
                return "break"
            if e.keysym in ("Return", "KP_Enter"):
                if st["pop"] is not None and lb.curselection():
                    _pick_from_listbox(lb.curselection()[0])
                else:
                    typed = disp.get().strip().lower()
                    exact = next((v for v in st["values"] if v.lower() == typed), None)
                    if exact:
                        _commit(exact)
                    else:
                        disp.set(var.get())
                    _hide()
                    cb.selection_range(0, "end")
                return "break"
            if e.keysym == "Escape":
                _hide(revert=True)
                return "break"

        def _on_click(e):
            if _disabled():
                return "break"
            if "arrow" in str(cb.identify(e.x, e.y)):
                cb.focus_set()
                if st["pop"] is not None:
                    _hide()
                else:
                    _show(_rank(""), var.get())
                return "break"
            def _after():
                cb.focus_set()
                cb.selection_range(0, "end")
                cb.icursor("end")
                _show(_rank(""), var.get())
            cb.after_idle(_after)

        def _on_focus_out(e):
            typed = disp.get().strip().lower()
            exact = next((v for v in st["values"] if v.lower() == typed), None)
            if exact:
                _commit(exact)
            else:
                disp.set(var.get())
            _hide()

        def _outside(e):
            if st["pop"] is None:
                return
            w = str(e.widget)
            if w == str(cb) or w.startswith(str(st["pop"])):
                return
            _hide(revert=True)

        cb.bind("<KeyPress>", _on_key_press)
        cb.bind("<KeyRelease>", _on_key_release)
        cb.bind("<Button-1>", _on_click)
        cb.bind("<FocusOut>", _on_focus_out)
        cb.bind("<Destroy>", lambda e: _hide() if e.widget is cb else None)
        for seq in ("<Button-1>", "<MouseWheel>", "<Button-4>", "<Button-5>"):
            root.bind_all(seq, _outside, add="+")

        def set_values(values):
            st["values"] = list(values)
            if st["pop"] is not None:
                _show(_rank(disp.get().strip()))
        cb.set_values = set_values
        cb.sample_done = lambda entry: st["busy"] == entry and _busy(None)
        cb.set = lambda v: _commit(v)       # act on `var`, not the display text
        cb.get = lambda: var.get()
        if pack_kw:
            cb.pack(**pack_kw)
        return cb

    def _value_entry(self, parent, var, lo, hi, scale, fmt, unit):
        """A small box next to a slider: shows the value and lets you TYPE
        an exact one (Enter or click away to apply; Esc cancels). The shown
        number is var * scale (e.g. speed 1.5 -> 150 %). Out-of-range input
        is clamped to the slider's range, junk reverts."""
        sv = tk.StringVar()
        st = {"dirty": False}
        e = tk.Entry(parent, textvariable=sv, width=6, justify="right",
                     bg=SURFACE, fg=CYAN, insertbackground=CYAN, relief="flat",
                     font=("Segoe UI", 9, "bold"), highlightthickness=1,
                     highlightbackground=BORDER, highlightcolor=CYAN)
        e.pack(side="left", padx=(0, 0))
        tk.Label(parent, text=unit.strip(), bg=CARD, fg=FG_DIM, width=3, anchor="w",
                 font=("Segoe UI", 9)).pack(side="left", padx=(2, 0))

        def show(*_):
            if not st["dirty"]:
                try:
                    sv.set(fmt.format(var.get() * scale))
                except (tk.TclError, ValueError):
                    pass

        def commit(_e=None):
            txt = sv.get().strip().lower()
            for junk in ("%", "x", "st", "semitones"):
                txt = txt.replace(junk, "")
            txt = txt.replace(",", ".").strip()
            st["dirty"] = False
            try:
                v = min(max(float(txt) / scale, lo), hi)
                var.set(v)
            except ValueError:
                pass
            show()
            return "break" if _e is not None and _e.keysym == "Return" else None

        def cancel(_e=None):
            st["dirty"] = False
            show()
            parent.focus_set()
            return "break"

        def on_key(ev):
            if ev.keysym not in ("Return", "KP_Enter", "Escape", "Tab"):
                st["dirty"] = True

        e.bind("<KeyRelease>", on_key)
        e.bind("<Return>", commit)
        e.bind("<KP_Enter>", commit)
        e.bind("<FocusOut>", commit)
        e.bind("<Escape>", cancel)
        e.bind("<FocusIn>", lambda ev: e.after_idle(lambda: e.selection_range(0, "end")))
        var.trace_add("write", show)
        show()

        # Fine steps: one unit of the last digit shown (1 % or 0.1 st / depth),
        # with the arrow buttons, Left / Right on the slider or Up / Down in the box
        unit_step = 0.1 if ".1f" in fmt else 1.0
        slider = next((w for w in reversed(parent.winfo_children())
                       if isinstance(w, ttk.Scale)), None)

        def nudge(direction):
            if slider is not None and slider.instate(["disabled"]):
                return "break"
            if st["dirty"]:
                commit()
            try:
                steps = round(var.get() * scale / unit_step) + direction
                var.set(min(max(steps * unit_step / scale, lo), hi))
            except (tk.TclError, ValueError):
                pass
            return "break"

        for text, direction, side in (("\u25c0", -1, {"before": e}), ("\u25b6", 1, {"after": e})):
            tk.Button(parent, text=text, command=lambda d=direction: nudge(d),
                      bg=CARD, fg=FG_DIM, activebackground=SURFACE, activeforeground=CYAN,
                      relief="flat", bd=0, highlightthickness=0, padx=3, pady=0,
                      font=("Segoe UI", 7), cursor="hand2", takefocus=False,
                      repeatdelay=400, repeatinterval=60).pack(side="left", padx=1, fill="y", **side)
        e.bind("<Up>", lambda ev: nudge(1))
        e.bind("<Down>", lambda ev: nudge(-1))
        if slider is not None:
            slider.bind("<Button-1>", lambda ev: slider.focus_set(), add="+")
            for key, direction in (("<Left>", -1), ("<Down>", -1), ("<Right>", 1), ("<Up>", 1)):
                slider.bind(key, lambda ev, d=direction: nudge(d))
        return e

    def _open_folder_ui(self, path):
        err = _open_folder(path)
        if err:
            messagebox.showerror("Open folder", err)
