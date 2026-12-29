"""A quick listen to a voice, from the play buttons beside the voice menus.

One sample at a time: asking for another stops the one playing, and only the
last voice asked for is heard when several were clicked while a model loaded.
"""
import os
import threading

import pygame

import tempfiles
from appconfig import TTS_ENGINES
from engines.coqui_xtts import CLONE_PREFIX
from languages import LANG_XTTS, SPEAKER_MAP, XTTS_SUPPORTED
from theme import GREEN, RED, YELLOW
from voice_finder import KOKORO_LANG

# What a sample says: short, so it is quick to make on a slow machine
LINES = {
    "en": "Hello! This is how my voice sounds.",
    "es": "¡Hola! Así suena mi voz.",
    "fr": "Bonjour ! Voici comment sonne ma voix.",
    "de": "Hallo! So klingt meine Stimme.",
    "it": "Ciao! Ecco come suona la mia voce.",
    "pt": "Olá! É assim que soa a minha voz.",
    "pl": "Cześć! Tak brzmi mój głos.",
    "cs": "Ahoj! Takhle zní můj hlas.",
    "nl": "Hallo! Zo klinkt mijn stem.",
    "ru": "Привет! Вот так звучит мой голос.",
    "tr": "Merhaba! Sesim böyle duyuluyor.",
    "ar": "مرحبا! هكذا يبدو صوتي.",
    "hi": "नमस्ते! मेरी आवाज़ ऐसी है।",
    "ja": "こんにちは。私の声はこんな感じです。",
    "zh": "你好！这就是我的声音。",
    "ko": "안녕하세요! 제 목소리는 이렇습니다.",
}


class VoiceSamplesMixin:
    def _sample_init(self):
        if not hasattr(self, "_sample_cache"):
            self._sample_cache = {}             # (engine, voice, language) -> wav
            self._sample_next = None            # the one waiting to be made
            self._sample_working = False
            self._sample_gen = 0                # only the newest request is played
            self._sample_guard = threading.Lock()

    def _sample_voice(self, key, voice, say, done=None, lang="en"):
        """Play a short line in `voice`. Main thread; say(text, colour) reports.

        A sample made before plays at once. Otherwise it is made in the
        background: True is returned, and done() is called when that is over."""
        self._sample_init()
        problem = self._sample_problem(key, voice)
        if problem:
            say(problem, YELLOW)
            return False
        if key == "xtts" and not self._ensure_engine_tos("xtts"):
            return False
        if key == "kokoro":
            lang = KOKORO_LANG.get(voice[:1], "en")
        self._sample_cancel()
        pygame.mixer.music.stop()               # quiet now, not when the new one is ready
        path = self._sample_cache.get((key, voice, lang))
        if path and os.path.exists(path):
            self._sample_play(path, say)
            return False
        say("Making a sample of this voice...", YELLOW)
        with self._sample_guard:
            self._sample_next = (self._sample_gen, (key, voice, lang), say, done)
            start, self._sample_working = not self._sample_working, True
        if start:
            threading.Thread(target=self._sample_work, daemon=True).start()
        return True

    def _sample_problem(self, key, voice):
        if not voice:
            return "That voice is not available."
        if key == "qwen3":
            return self._qwen_missing()
        spec = TTS_ENGINES[key]
        if not spec.is_installed():             # a click must not start a big download
            return f"{spec.display_name}: not downloaded yet - get it in Models & Setup"
        return None

    def _sample_cancel(self):
        """Forget any sample still on its way (Stop, or something else is playing)."""
        self._sample_init()
        with self._sample_guard:
            self._sample_gen += 1
            waiting, self._sample_next = self._sample_next, None
        if waiting and waiting[3]:
            waiting[3]()

    def _sample_work(self):
        while True:
            with self._sample_guard:
                job, self._sample_next = self._sample_next, None
                if job is None:
                    self._sample_working = False
                    return
            want = job[1]
            path, error = self._sample_cache.get(want), None
            if not path or not os.path.exists(path):
                try:
                    path = tempfiles.new_sample()
                    self._sample_make(*want, path)
                    self._sample_cache[want] = path
                except Exception as e:
                    print(f"[AVS] Voice sample failed: {e!r}", flush=True)
                    error = str(e)
            self.root.after(0, self._sample_ready, job, path, error)

    def _sample_make(self, key, voice, lang, path):
        text = LINES.get(lang, LINES["en"])
        if key in ("xtts", "qwen3"):
            TTS_ENGINES[key].synthesize(text, voice, path, lang)
        else:
            TTS_ENGINES[key].synthesize(text, voice, path)

    def _sample_ready(self, job, path, error):
        gen, _want, say, done = job
        if done:
            done()
        if gen != self._sample_gen:
            return                              # something newer was asked for
        if error:
            say(f"Sample failed: {error[:120]}", RED)
        else:
            self._sample_play(path, say)

    def _sample_play(self, path, say):
        try:
            pygame.mixer.music.load(path)
            pygame.mixer.music.play()
        except pygame.error as e:
            say(f"Could not play the sample: {e}", RED)
            return
        say("Playing a voice sample", GREEN)

    # ── the voice menus ───────────────────────────────────────────────────
    def _sample_tts(self, engine, entry, menu):
        """A row of one of the Text-to-Speech tab's voice menus."""
        lang = "en"
        if engine == "vctk":
            name = self._voice_name_map.get(entry)
            voice = SPEAKER_MAP[name][0] if name in SPEAKER_MAP else None
        elif engine == "kokoro":
            voice = self._kokoro_map.get(entry)
        elif engine == "xtts":
            voice = entry
            code = LANG_XTTS.get(self.xtts_lang_var.get(), "en")
            lang = code if code in XTTS_SUPPORTED else "en"
        else:
            from ui.tts_tab import QWEN_LANGS
            voice = self._qwen_map.get(entry)
            lang = QWEN_LANGS.get(self.qwen_lang_var.get()) or "en"
        return self._sample_voice(engine, voice, self._set_tts_status,
                                  lambda: menu.sample_done(entry), lang)

    def _sample_vc(self, entry):
        """A row of the Voice Changer's voice menu."""
        choice = self.vc_tts_choice.get()
        engine = "vctk" if choice.startswith("VCTK") else "kokoro"
        voice = self._vc_voice_map.get(entry)
        if choice.startswith("XTTS"):
            engine, voice = "xtts", entry
            if entry.startswith("Cloned voice"):
                clone = getattr(self, "xtts_clone_path", None)
                if not clone:
                    self._vc_status.config(
                        text="Pick a file to clone on the Text-to-Speech tab first", fg=YELLOW)
                    return False
                voice = CLONE_PREFIX + clone
        return self._sample_voice(
            engine, voice, lambda text, color: self._vc_status.config(text=text, fg=color),
            lambda: self._vc_voice_cb.sample_done(entry))
