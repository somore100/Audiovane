"""The Translator panel (the one online feature: Google Translate)."""
import json
import threading
import tkinter as tk
import urllib.parse
import urllib.request
from tkinter import messagebox

from languages import LANG_TR, LANG_TR_DISPLAY, LANG_TR_FROM_DISPLAY
from theme import BG, BLUE, CARD, CYAN, FG_DIM, GREEN, ORANGE, RED, SURFACE


# ──────────────────────────────────────────────────────────────
#  GOOGLE TRANSLATE
# ──────────────────────────────────────────────────────────────
def google_translate(text, src, tgt):
    if src == tgt: return text
    # the text goes in the body: in the URL a long one is refused (HTTP 400)
    params = urllib.parse.urlencode({"client":"gtx","sl":src,"tl":tgt,"dt":"t"})
    req = urllib.request.Request(
        f"https://translate.googleapis.com/translate_a/single?{params}",
        data=urllib.parse.urlencode({"q":text}).encode("utf-8"),
        headers={"User-Agent":"Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=8) as r:
        data = json.loads(r.read().decode())
    return "".join(seg[0] for seg in data[0] if seg[0])


class TranslatorTabMixin:
    def _build_translator_frame(self):
        f = self._lf("Translator", fg_title=ORANGE)
        ob = tk.Frame(f, bg=CARD); ob.pack(fill="x", padx=2, pady=(0,6))
        tk.Label(ob, text="ONLINE", bg=CARD, fg=CYAN,
                 font=("Segoe UI",8,"bold")).pack(side="left")
        self._label(ob, "  Requires internet  (Google Translate)",
                    fg=FG_DIM, font=("Segoe UI",8)).pack(side="left")

        lr = tk.Frame(f, bg=CARD); lr.pack(fill="x", padx=2, pady=(0,6))
        self._label(lr, "From:").pack(side="left")
        self.tr_from_var = tk.StringVar(value="Auto-Detect")
        self._searchable_combo(lr, self.tr_from_var, LANG_TR_FROM_DISPLAY, width=18,
                                side="left", padx=4)
        self._btn(lr, "Swap", self._tr_swap, color=SURFACE, padx=8).pack(side="left", padx=6)
        self._label(lr, "To:").pack(side="left")
        self.tr_to_var = tk.StringVar(value="English")
        self._searchable_combo(lr, self.tr_to_var, LANG_TR_DISPLAY, width=18,
                                side="left", padx=4)

        sh = tk.Frame(f, bg=CARD); sh.pack(fill="x", padx=2)
        self._label(sh, "Source text:").pack(side="left")
        self._btn(sh, "Paste from STT", self._tr_paste_stt,
                  color=SURFACE, padx=8).pack(side="right")
        self.tr_input = self._textarea(f, height=5)

        tb = tk.Frame(f, bg=CARD); tb.pack(pady=(2,4))
        self._btn(tb, "Translate", self._do_translate, color=ORANGE, fg=BG, bold=True).pack(side="left", padx=5)
        self._btn(tb, "Clear All", self._tr_clear,     color=SURFACE).pack(side="left", padx=5)

        self._tr_prog_label, self._tr_progressbar_w = self._prog_widgets(f, "Trans")

        rh = tk.Frame(f, bg=CARD); rh.pack(fill="x", padx=2)
        self._label(rh, "Translation:").pack(side="left")
        self._btn(rh, "Copy result", self._tr_copy_result, color=BLUE, fg=BG).pack(side="right")
        self.tr_output = self._textarea(f, height=5)
        self.tr_output.config(state="disabled")
        self.tr_status = self._label(f, "", fg=FG_DIM); self.tr_status.pack(pady=(0,4))

    def _tr_swap(self):
        a, b = self.tr_from_var.get(), self.tr_to_var.get()
        if a == "Auto-Detect":
            # "To" isn't in LANG_TR_FROM_DISPLAY's extra "Auto-Detect"
            # entry, and translating *to* an auto-detected language
            # makes no sense anyway - just leave both as they are.
            return
        self.tr_from_var.set(b); self.tr_to_var.set(a)

    def _tr_paste_stt(self):
        t = self.transcript.get("1.0", tk.END).strip()
        if not t: messagebox.showinfo("Nothing to paste", "STT transcript is empty."); return
        self.tr_input.delete("1.0", tk.END); self.tr_input.insert("1.0", t)

    def _tr_clear(self):
        self.tr_input.delete("1.0", tk.END)
        self.tr_output.config(state="normal"); self.tr_output.delete("1.0", tk.END)
        self.tr_output.config(state="disabled"); self.tr_status.config(text="")

    def _tr_copy_result(self):
        t = self.tr_output.get("1.0", tk.END).strip()
        if t:
            self.root.clipboard_clear(); self.root.clipboard_append(t)
            self.tr_status.config(text="Copied!", fg=GREEN)
            self.root.after(1800, lambda: self.tr_status.config(text=""))

    def _do_translate(self):
        text = self.tr_input.get("1.0", tk.END).strip()
        if not text: messagebox.showerror("Error", "Please enter text to translate."); return
        src = LANG_TR[self.tr_from_var.get()]; tgt = LANG_TR[self.tr_to_var.get()]
        self._tr_prog_label.config(text="Translating...", fg=ORANGE)
        self._tr_progressbar_w.start(12); self.tr_status.config(text="")
        threading.Thread(target=self._translate_thread, args=(text,src,tgt), daemon=True).start()

    def _translate_thread(self, text, src, tgt):
        # google_translate()'s urlopen(timeout=8) only bounds the socket
        # connect/read phase - hostname resolution (getaddrinfo) happens
        # first and isn't covered by that timeout at all. On a network
        # that silently drops (rather than rejects) traffic to
        # translate.googleapis.com - a firewall/DNS filter, some VPNs -
        # that lookup can hang indefinitely and the "Translating..."
        # spinner never resolves either way. Run the real call on its
        # own daemon thread and enforce our own hard timeout here so the
        # UI always gets an answer.
        result = {}
        done = threading.Event()

        def worker():
            try:
                result["value"] = google_translate(text, src, tgt)
            except Exception as e:
                result["error"] = str(e)
            finally:
                done.set()

        threading.Thread(target=worker, daemon=True).start()
        if not done.wait(timeout=12):
            self.root.after(0, lambda: self._tr_error(
                "Timed out after 12s reaching Google Translate - check your "
                "internet connection, or whether translate.googleapis.com "
                "is reachable from this network (some firewalls/VPNs block "
                "it silently)."))
            return
        if "error" in result:
            self.root.after(0, lambda: self._tr_error(result["error"]))
        else:
            self.root.after(0, lambda: self._show_translation(result["value"]))

    def _show_translation(self, r):
        self._tr_progressbar_w.stop(); self._tr_progressbar_w["value"] = 0
        self._tr_prog_label.config(text="")
        self.tr_output.config(state="normal"); self.tr_output.delete("1.0", tk.END)
        self.tr_output.insert("1.0", r); self.tr_output.config(state="disabled")
        self.tr_status.config(text="Done", fg=GREEN)

    def _tr_error(self, msg):
        self._tr_progressbar_w.stop(); self._tr_progressbar_w["value"] = 0
        self._tr_prog_label.config(text="")
        self.tr_status.config(text=f"Error: {msg}", fg=RED)
