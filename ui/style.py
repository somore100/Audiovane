"""How the standard widgets look: ttk styles and Tk defaults, set once at start."""
from tkinter import ttk

from theme import BG, BLUE, BORDER, CARD, CYAN, FG, FG_DIM, ORANGE, PURPLE, SURFACE


def select_all_with_ctrl_a(root):
    """Tk on Linux moves to the start of the line on Ctrl+A. Make it select
    everything, in every box for typing."""
    if root.tk.call("tk", "windowingsystem") == "aqua":
        return                              # macOS has Command+A already

    def select_all(event):
        w = event.widget
        if w.winfo_class() == "Text":
            w.tag_add("sel", "1.0", "end-1c")
            w.mark_set("insert", "end-1c")
        else:
            w.selection_range(0, "end")
            w.icursor("end")
        return "break"

    for kind in ("Text", "Entry", "TEntry", "TCombobox", "Spinbox"):
        for key in ("<Control-a>", "<Control-Lock-Key-A>"):     # the second: Caps Lock on
            root.bind_class(kind, key, select_all)


def apply_style(root):
    root.configure(bg=BG)
    # Tk draws a light focus ring by default, which on a dark theme looks like a border
    # around every button and canvas.
    for kind in ("Button", "Canvas", "Checkbutton", "Radiobutton"):
        root.option_add(f"*{kind}.highlightThickness", 0)
    for option, value in (("background", SURFACE), ("foreground", FG), ("selectBackground", BORDER),
                          ("selectForeground", FG), ("borderWidth", 0)):
        root.option_add(f"*TCombobox*Listbox.{option}", value)
    select_all_with_ctrl_a(root)

    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", bordercolor=BORDER, focuscolor=BLUE)

    style.configure("TCombobox", fieldbackground=SURFACE, background=SURFACE, foreground=FG,
                    selectbackground=SURFACE, selectforeground=FG, arrowcolor=FG,
                    bordercolor=BORDER, lightcolor=SURFACE, darkcolor=SURFACE, padding=(6, 3))
    style.map("TCombobox",
              fieldbackground=[("readonly", SURFACE), ("disabled", CARD), ("!disabled", SURFACE)],
              background=[("active", BORDER), ("disabled", CARD)],
              foreground=[("disabled", FG_DIM)], bordercolor=[("focus", BLUE)])

    for name in ("TCheckbutton", "TRadiobutton"):
        style.configure(name, background=CARD, foreground=FG, indicatorbackground=SURFACE,
                        indicatorforeground=BG, upperbordercolor=BORDER, lowerbordercolor=BORDER,
                        padding=2, font=("Segoe UI", 9))
        style.map(name, background=[("active", CARD)], foreground=[("disabled", FG_DIM)],
                  indicatorbackground=[("selected", BLUE), ("disabled", CARD)],
                  indicatorforeground=[("selected", BG)])

    style.configure("Horizontal.TScale", background=BLUE, troughcolor=SURFACE, bordercolor=SURFACE,
                    lightcolor=BLUE, darkcolor=BLUE, gripcount=0, sliderlength=16,
                    sliderthickness=14)
    look = [("disabled", BORDER), ("active", CYAN)]
    style.map("Horizontal.TScale", background=look, lightcolor=look, darkcolor=look)

    # a thin scrollbar with no arrow buttons
    style.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    style.configure("Vertical.TScrollbar", background=BORDER, troughcolor=BG, bordercolor=BG,
                    lightcolor=BORDER, darkcolor=BORDER, gripcount=0, width=10, arrowsize=10)
    style.map("Vertical.TScrollbar", background=[("active", FG_DIM)])
    style.configure("Horizontal.TScrollbar", background=BORDER, troughcolor=BG, bordercolor=BG,
                    lightcolor=BORDER, darkcolor=BORDER, arrowcolor=FG_DIM, gripcount=0)
    style.configure("Horizontal.TProgressbar", troughcolor=SURFACE, background=BLUE,   # pop-ups
                    bordercolor=SURFACE, lightcolor=BLUE, darkcolor=BLUE, thickness=8)

    for name, colour in (("Loading", BLUE), ("Trans", ORANGE), ("XTTS", PURPLE)):
        style.configure(f"{name}.Horizontal.TProgressbar", troughcolor=SURFACE, background=colour,
                        bordercolor=SURFACE, lightcolor=colour, darkcolor=colour, thickness=6)
