"""The window's frame: a sidebar, one scrolling page per section, and the footer."""
import tkinter as tk

from appconfig import TTS_ENGINES
from prefs import _prefs_load, _prefs_set
from theme import BG, BORDER, CARD, FG, FG_DIM, GREEN, SIDEBAR, SURFACE
from ui.style import apply_style
from ui.widgets import ScrollableFrame
from version import APP_VERSION

PAGES = [("tts", "Text-to-Speech"), ("stt", "Speech-to-Text"), ("captions", "Captions"),
         ("translator", "Translator"), ("vc", "Voice Changer"), ("soundboard", "Soundboard"),
         ("models", "Models & Setup"), ("api", "Local API")]


class ShellMixin:
    def _build_window(self):
        root = self.root
        height = max(560, min(820, root.winfo_screenheight() - 90))
        root.geometry(f"980x{height}")
        root.minsize(930, 520)
        apply_style(root)
        self._build_shell()
        for name in ("models", "tts", "stt", "captions", "translator", "voice_changer",
                     "soundboard", "api"):
            getattr(self, f"_build_{name}_frame")()
        try:
            self._settings_load()
        except Exception as e:
            print(f"[AVS] could not restore settings: {e}")
        self._show_page(self._first_page(), remember=False)
        root.after(150, self._bind_page_wheels)
        self._watch_activity()

    def _build_shell(self):
        side = tk.Frame(self.root, bg=SIDEBAR, width=178)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Label(side, text="Audiovane", bg=SIDEBAR, fg=FG, anchor="w",
                 font=("Segoe UI", 15, "bold")).pack(fill="x", padx=17, pady=(16, 14))
        self._nav, self._pages, self._page_key = {}, {}, None
        for key, name in PAGES:
            row = tk.Frame(side, bg=SIDEBAR)
            row.pack(fill="x")
            mark = tk.Frame(row, bg=SIDEBAR, width=3)
            mark.pack(side="left", fill="y")
            button = tk.Button(row, text=name, anchor="w", relief="flat", bd=0, bg=SIDEBAR,
                               fg=FG_DIM, activebackground=SURFACE, activeforeground=FG,
                               font=("Segoe UI", 10), padx=14, pady=8, cursor="hand2",
                               command=lambda k=key: self._show_page(k))
            button.pack(side="left", fill="x", expand=True)
            dot = tk.Label(row, text="", bg=SIDEBAR, fg=GREEN, font=("Segoe UI", 8))
            dot.place(relx=1.0, x=-10, rely=0.5, anchor="e")
            self._nav[key] = (mark, button, dot)

        foot = tk.Frame(side, bg=SIDEBAR)
        foot.pack(side="bottom", fill="x", padx=14, pady=14)
        self._btn(foot, "Leave Feedback", self.open_feedback, color=SURFACE, pady=4).pack(fill="x")
        tk.Label(foot, text=f"made by domore100\nv{APP_VERSION}", bg=SIDEBAR, fg=FG_DIM,
                 font=("Segoe UI", 8)).pack(pady=(8, 0))

        self._content = tk.Frame(self.root, bg=BG)
        self._content.pack(side="left", fill="both", expand=True)

    # ── pages ─────────────────────────────────────────────────────────────
    def _page(self, key, title, subtitle=""):
        """A new section: returns the frame its cards go into."""
        scroller = ScrollableFrame(self._content)
        self._pages[key] = scroller
        body = tk.Frame(scroller.inner, bg=BG)
        body.pack(fill="x", padx=20, pady=(14, 10))
        tk.Label(body, text=title, bg=BG, fg=FG, font=("Segoe UI", 17, "bold")).pack(anchor="w")
        tk.Label(body, text=subtitle, bg=BG, fg=FG_DIM, font=("Segoe UI", 9), justify="left",
                 wraplength=600).pack(anchor="w", pady=(0, 10))
        return body

    def _card(self, parent, title=None):
        """A boxed group on a page: returns the frame to fill (its .master is the box)."""
        box = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER,
                       highlightcolor=BORDER)
        box.pack(fill="x", pady=(0, 12))
        inner = tk.Frame(box, bg=CARD)
        inner.pack(fill="x", padx=16, pady=12)
        if title:
            tk.Label(inner, text=title, bg=CARD, fg=FG,
                     font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 6))
        return inner

    def _first_page(self):
        saved = _prefs_load().get("page")
        if saved in self._pages:
            return saved
        try:                        # a new install has nothing to speak with yet
            ready = any(spec.is_installed() for spec in TTS_ENGINES.values())
        except Exception:
            ready = True
        return "tts" if ready else "models"

    def _show_page(self, key, remember=True):
        if key not in self._pages:
            return
        for other, page in self._pages.items():
            if other != key:
                page.pack_forget()
        self._pages[key].pack(fill="both", expand=True)
        for other, (mark, button, dot) in self._nav.items():
            chosen = other == key
            back = SURFACE if chosen else SIDEBAR
            mark.config(bg=GREEN if chosen else SIDEBAR)
            button.config(bg=back, fg=FG if chosen else FG_DIM,
                          font=("Segoe UI", 10, "bold" if chosen else "normal"))
            dot.config(bg=back)
        self._page_key = key
        if remember:
            _prefs_set("page", key)

    def _bind_page_wheels(self):
        for page in self._pages.values():
            page.bind_all_mousewheel(page.inner)

    def _bind_wheel(self, widget):
        """For widgets made after start: make the wheel scroll their page."""
        page = widget
        while page is not None and not isinstance(page, ScrollableFrame):
            page = page.master
        if page is not None:
            page.bind_all_mousewheel(widget)

    def _watch_activity(self):
        """A dot beside each section that is doing something, since only one is on screen."""
        api = getattr(self, "_api", None)
        running = {"vc": getattr(self, "_vc_running", False),
                   "stt": getattr(self, "is_listening", False),
                   "soundboard": bool(getattr(self, "_sb_playing", None)),
                   "api": bool(api and api.running)}
        for key, on in running.items():
            self._nav[key][2].config(text="●" if on else "")
        self.root.after(700, self._watch_activity)
