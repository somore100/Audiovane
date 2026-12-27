"""Deciding how each word is said: what to stress, draw out, shout or hurry.

Marks in the text, which work even with Expression at 0:

    *word*              stress it
    **word**            hit it harder
    word~               sing its end: up, then down
    WORD                shout it
    shiiit, shi-i-it    draw it out

With Expression on, words are also picked automatically (swear words, "very",
"really", ...). Everything else is left the way the model says it: that is what
sounds natural, so the picked words are only nudged.
"""
import difflib
import re

import numpy as np

_VOWELS = set("ɑɐɒæɔəɚɛɜɝɨɪʊʉʌɤɯɵøœaeiouyAIOWY")
_PUNCT = ";:,.!?¡¿—…\"«»“”()[]{}"
_SWEAR = re.compile(r"^(fuck|shit|damn|bitch)\w*$|^(hell|ass|asshole|crap|wtf)$")
_INTENSE = {"very", "really", "never", "ever", "literally", "actually", "totally", "absolutely", "insane",
            "crazy", "huge", "massive", "amazing", "awesome", "terrible", "awful", "horrible", "worst",
            "best", "wow", "holy", "honestly", "seriously", "completely", "extremely", "love", "hate"}
_SMALL = {"a", "an", "the", "to", "of", "and", "or", "is", "are", "was", "were", "it", "i", "in", "on", "at",
          "for", "that", "this", "you", "we", "he", "she", "they", "my", "your", "do", "did", "be", "as",
          "with", "if", "can", "so", "but", "from", "them", "there", "have", "has", "got"}
_ACRONYMS = set("AKA API ATM BBC CEO CIA CNN CPU CSS DIY FAQ FBI FPS GPS GPU HTML IDE IQ LLM NASA NATO NBA NFL "
                "NPC PDF PIN RAM RGB SQL SSD STT TTS UFO URL USA USB VIP VPN XML".split())
_TONE_STEPS = (1.5, -1.0, 0.8, -1.5, 2.0, -0.5)         # semitones, one per sentence

_STARRED = re.compile(r"(\*{1,2})(?![\s*])([^*\n]{1,60}?)(?<![\s*])\1")     # one star or two
_TILDE = re.compile(r"(?<=[A-Za-z!?.])~+(?![\w~/])")                   # after a word, not "~5"
_STRAY = re.compile(r"\*(?! ?\d)|(?<!\d)(?<!\d )\*")                  # any star but the one in "2 * 3"
_HELD = re.compile(r"([A-Za-z])(?:-\1){2,}", re.I)      # i-i-i
_REPEATED = re.compile(r"([A-Za-z])\1{2,}", re.I)       # iii


class Word:
    def __init__(self, text):
        self.text = text            # as it will be read, marks removed
        self.stress = 0             # 0 none, 1 some, 2 strong
        self.marked = False         # asked for in the text itself
        self.drawn = 0              # 1 drawn out, 2 drawn out and wavering
        self.bold = False           # **word**
        self.lilt = False           # word~
        self.small = False
        self.sentence = 0
        self.shout = False          # in a sentence ending with "!"


def _shouted(letters):
    """Capitals meant as a shout, not an acronym."""
    return (len(letters) >= 3 and letters.isupper() and letters not in _ACRONYMS
            and bool(re.search("[AEIOUY]", letters)) and len(set(letters)) > 1)


def _collapse(match, text):
    """"shiiit" -> "shit", keeping the doubles English has ("good", "hell")."""
    letter = match.group(1)
    after = text[match.end():match.end() + 1].lower()
    double = letter.lower() == "l" or (letter.lower() in "oe" and after.isalpha() and after not in "aeiouy")
    return letter * (2 if double else 1)


def has_marks(text):
    """Whether the text itself asks for a delivery."""
    words = read(text, auto=False)[1]
    return bool(_STARRED.search(text)) or any(word.marked for word in words)


def strip_marks(text):
    """The text without its marks, for speech without word control: a voice reads them out."""
    return _TILDE.sub("", _STRAY.sub("", _STARRED.sub(r"\2", text)))


def read(text, auto=True):
    """(the text to speak, a Word for each of its words)."""
    starred = []                        # (start, end, two stars)
    plain, last = "", 0
    for match in _STARRED.finditer(text):
        plain += text[last:match.start()]
        starred.append((len(plain), len(plain) + len(match.group(2)), len(match.group(1)) == 2))
        plain += match.group(2)
        last = match.end()
    plain += text[last:]

    shouting = plain.isupper()          # all capitals is a style, not a shout
    words, spoken, sentence = [], [], 0
    for match in re.finditer(r"\S+", plain):
        token, lilt = _TILDE.subn("", _STRAY.sub("", match.group()))
        said, drawn = token, 0
        # not in addresses ("www.a.com"), nor where one letter is the whole word ("III", "zzz")
        if not re.search(r"\w[./@\\]\w", token) and len(set(re.sub(r"[^a-z]", "", token.lower()))) > 1:
            said, drawn = _HELD.subn(r"\1", token)
            if drawn:
                drawn = 2
            else:
                said, drawn = _REPEATED.subn(lambda m: _collapse(m, token), token)
                drawn = min(drawn, 1)
        letters = re.sub(r"[^A-Za-z]", "", said)
        capital = _shouted(letters) and not shouting
        if capital:
            said = said.lower()
        spoken.append(said)
        if not re.search(r"\w", said):
            continue
        word = Word(said)
        core = re.sub(r"^\W+|\W+$", "", said).lower()
        stars = [two for a, b, two in starred if a < match.end() and match.start() < b]
        if capital or drawn or lilt or stars:
            word.stress, word.marked, word.drawn, word.shout = 2, True, drawn, capital
            word.bold, word.lilt = any(stars), bool(lilt)
        elif auto and _SWEAR.match(core):
            word.stress = 2
        elif auto and core in _INTENSE:
            word.stress = 1
        word.small = core in _SMALL and not word.stress
        word.sentence = sentence
        words.append(word)
        if re.search(r"[.!?]+[\"')\]]*$", said):
            if said.rstrip("\"')]").endswith("!"):
                for other in words:
                    if other.sentence == sentence:
                        other.shout = True
                if auto:
                    word.stress = max(word.stress, 1)
            sentence += 1

    if auto:        # a picked word is hit, not held; "holy shit" is the one phrase said long
        for before, word in zip(words, words[1:]):
            core = re.sub(r"^\W+|\W+$", "", word.text).lower()
            if core.startswith("shit") and before.text.lower().startswith("holy") and not word.drawn:
                word.drawn = 1
    return " ".join(spoken), words


def _bare(phonemes):
    return phonemes.strip(_PUNCT).replace("ˈ", "").replace("ˌ", "")


def locate(words, phonemes, phonemize):
    """(start, end) in `phonemes` for every word."""
    groups = [m.span() for m in re.finditer(r"[^\s]+", phonemes) if _bare(m.group())]
    if len(groups) == len(words):
        return groups
    # some words are read as several ("2024") or run together: match them up by sound
    pieces, owner = [], []
    for i, word in enumerate(words):
        for piece in phonemize(re.sub(r"^\W+|\W+$", "", word.text)).split():
            if _bare(piece):
                pieces.append(_bare(piece))
                owner.append(i)
    found = [None] * len(words)
    matcher = difflib.SequenceMatcher(a=pieces, b=[_bare(phonemes[a:b]) for a, b in groups], autojunk=False)
    for _tag, i1, i2, j1, j2 in matcher.get_opcodes():
        for k, j in enumerate(range(j1, j2)):
            if i2 > i1:
                i = owner[min(i1 + k * (i2 - i1) // (j2 - j1), i2 - 1)]
                start, end = groups[j]
                found[i] = (start, end) if found[i] is None else (found[i][0], end)
    return found


class Plan:
    """Per-sound settings for one stretch of speech. A "sound" is one token of
    the model; the first and last are the silences at the ends."""
    def __init__(self, count, amount, tone):
        self.length = np.ones(count, np.float32)
        self.semitones = np.zeros(count)
        self.decibels = np.zeros(count)
        self.energy = np.zeros(count)
        self.glides = {}                # sound -> how much it wavers
        self.lilts = []                 # (sounds of a word's end, its vowels, whether a pause follows)
        self.widen = 1.0 + 0.25 * amount * tone

    def curves(self, pitch, level, where):
        """What to add to the model's pitch (Hz) and loudness curves."""
        voiced = pitch > 40
        add = np.zeros(len(pitch))
        energy = np.convolve(self.energy[where], np.ones(9) / 9, mode="same")
        if voiced.any():
            usual = np.median(pitch[voiced])
            own = np.zeros(len(pitch))
            own[voiced] = 12 * np.log2(pitch[voiced] / usual)
            new = own * self.widen + self.semitones[where]
            change = np.clip(new - own, -9.0, 9.0) * voiced
            change = np.convolve(change, np.ones(9) / 9, mode="same")
            add = np.where(voiced, np.clip(pitch * 2 ** (change / 12), 55, 500) - pitch, 0.0)
            # a drawn out vowel: left to itself the model lets it die halfway, so hold
            # its pitch and loudness up, sliding from a little above to a little below
            for sound, waver in self.glides.items():
                at = np.nonzero(where == sound)[0]
                if len(at) < 4:
                    continue
                head = at[:max(len(at) // 3, 4)]
                sung = head[voiced[head]]
                start = np.median(new[sung]) if len(sung) else self.semitones[sound]
                t = np.linspace(0.0, 1.0, len(at))
                line = np.clip(start + 1.0 - 3.0 * t + waver * np.sin(2 * np.pi * 2.0 * t), -12.0, 14.0)
                add[at] = np.clip(usual * 2 ** (line / 12), 55, 500) - pitch[at]
                held = np.percentile(level[head], 90)
                energy[at] = np.maximum(held - 1.5 * t - level[at], 0.0) + self.energy[sound]
            # "ever~": one wave of pitch over the end of the word, sung all the way through
            for tail, vowels, trails in self.lilts:
                region = np.isin(where, tail)
                if trails:      # at the end of a phrase the last sound is mostly the pause after it
                    last = np.nonzero(where == tail[-1])[0]
                    region[last[len(last) // 2:]] = False
                at = np.nonzero(region)[0]
                if len(at) < 4:
                    continue
                sung = at[voiced[at]]
                start = np.median(new[sung[:max(len(sung) // 4, 1)]]) if len(sung) else self.semitones[tail[0]]
                t = np.linspace(0.0, 1.0, len(at))
                line = np.clip(start + 2.0 * np.sin(2 * np.pi * t) - 0.5 * t, -12.0, 14.0)
                add[at] = np.clip(usual * 2 ** (line / 12), 55, 500) - pitch[at]
                held = at[np.isin(where[at], vowels)]
                if len(held):
                    target = np.percentile(level[held], 90) - 2.0
                    energy[held] = np.maximum(target - level[held], 0.0) + self.energy[tail[0]]
        return add, energy

    def loudness(self, audio, owner):
        gain = 10 ** (self.decibels[owner] / 20.0)
        edge = 480                                          # 20 ms, so there is no click
        total = np.cumsum(np.concatenate([np.full(edge // 2, gain[0]), gain, np.full(edge // 2, gain[-1])]))
        out = audio * ((total[edge:] - total[:-edge]) / edge)[:len(audio)]
        over = np.abs(out) > 0.85                           # soft limit: no clipping
        return np.where(over, np.sign(out) * (0.85 + 0.14 * np.tanh((np.abs(out) - 0.85) / 0.14)),
                        out).astype(np.float32)


def plan(words, spans, phonemes, index, settings):
    """A Plan for the words. `index[i]` is the sound that phoneme character i
    became (None if the model ignores it); `settings` has amount (0..1), tone,
    loud and pace (1 = normal strength)."""
    amount = min(max(float(settings.get("amount", 0.0)), 0.0), 1.0)
    tone = float(settings.get("tone", 1.0))
    loud = float(settings.get("loud", 1.0))
    pace = float(settings.get("pace", 1.0))
    count = 2 + sum(i is not None for i in index)
    out = Plan(count, amount, tone)

    previous = ""
    for word, span in zip(words, spans):
        before, previous = previous, re.sub(r"^\W+|\W+$", "", word.text).lower()
        if span is None:
            continue
        sounds = [index[i] for i in range(*span) if index[i] is not None and phonemes[i] not in _PUNCT]
        if not sounds:
            continue
        vowels = [i for i in range(*span) if phonemes[i] in _VOWELS and index[i] is not None]
        # The model speaks a stressed vowel during the stress mark in front of it;
        # the vowel's own sound is mostly its fade. So the mark is what gets stretched.
        mark = phonemes.find("ˈ", span[0], span[1])
        if mark >= 0 and index[mark] is not None:
            vowel = index[mark]
        else:
            vowel = index[vowels[0]] if vowels else None
        power = max(amount, 0.6) if word.marked else amount     # marks count even with Expression off

        lift = 0.4 * power * tone * _TONE_STEPS[word.sentence % len(_TONE_STEPS)] * (amount > 0)
        if word.stress:
            strong = word.stress == 2
            # how much slower the whole word and its vowel get
            slow, held = (0.2, 1.2) if word.marked else (0.05, 0.3) if strong else (0.03, 0.25)
            out.length[sounds] *= 1 + slow * power * pace
            if vowel is not None:
                out.length[vowel] *= 1 + held * power * pace
                out.semitones[vowel] += 0.5 * power * tone
            out.semitones[sounds] += (1.5 if strong else 1.0) * power * tone
            out.decibels[sounds] += (2.0 if strong else 1.2) * power * loud
            out.energy[sounds] += (0.7 if strong else 0.3) * power * loud
            first = sounds[0] - 1                       # a breath before it
            if strong and first > 0 and before != "holy":       # "holy shit" is one breath
                out.length[first] *= 1 + 0.3 * power * pace
        elif word.small:
            out.length[sounds] *= max(1 - 0.1 * amount * pace, 0.7)
        if word.shout:
            out.decibels[sounds] += 1.0 * power * loud
            out.energy[sounds] += 0.5 * power * loud
            out.semitones[sounds] += 0.5 * power * tone
        if word.drawn and vowel is not None:
            if word.marked and word.drawn:
                out.length[vowel] *= 1 + 2.0 * power * pace
            elif word.drawn:
                out.length[vowel] *= 1 + 1.0 * power * pace     # "holy shit"
            out.glides[vowel] = (0.8 if word.drawn == 2 else 0.0) * power * tone
        if word.bold:
            out.length[sounds] *= 1 + 0.1 * power * pace
            out.semitones[sounds] += 1.0 * power * tone
            out.decibels[sounds] += 1.5 * power * loud
        if word.lilt and vowel is not None:
            last = mark if mark >= 0 else vowels[0]
            tail = [i for i in range(last, span[1]) if index[i] is not None and phonemes[i] not in _PUNCT]
            trails = not phonemes[span[1]:].strip() or phonemes[span[0]:span[1]].strip()[-1] in _PUNCT
            out.lilts.append(([index[i] for i in tail],
                              [index[i] for i in tail if phonemes[i] in _VOWELS or phonemes[i] == "ˈ"], trails))
        out.semitones[sounds] += lift
    out.length = np.clip(out.length, 0.4, 8.0)
    return out
