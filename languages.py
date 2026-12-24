"""Language tables (speech, captions, translator, XTTS) and the VCTK speaker names."""

LANGUAGES = [
    ("English",    "en", "en", "en", "en"),
    ("Slovenian",  "sl", "sl", "sl", "sl"),
    ("Russian",    "ru", "ru", "ru", "ru"),
    ("German",     "de", "de", "de", "de"),
    ("French",     "fr", "fr", "fr", "fr"),
    ("Spanish",    "es", "es", "es", "es"),
    ("Italian",    "it", "it", "it", "it"),
    ("Japanese",   "ja", "ja", "ja", "ja"),
    ("Chinese",    "zh", "zh", "zh", "zh"),
    ("Portuguese", "pt", "pt", "pt", "pt"),
    ("Polish",     "pl", "pl", "pl", "pl"),
    ("Czech",      "cs", "cs", "cs", "cs"),
    ("Dutch",      "nl", "nl", "nl", "nl"),
    ("Turkish",    "tr", "tr", "tr", "tr"),
    ("Croatian",   "hr", "hr", "hr", "hr"),
    ("Korean",     "ko", "ko", "ko", "ko"),
    ("Arabic",     "ar", "ar", "ar", "ar"),
]

LANG_DISPLAY = [l[0] for l in LANGUAGES]
LANG_WHISPER = {l[0]: l[1] for l in LANGUAGES}
LANG_VOSK    = {l[0]: l[2] for l in LANGUAGES}
LANG_XTTS    = {l[0]: l[3] for l in LANGUAGES}

# The Translator panel used to reuse LANGUAGES/LANG_TR above - the same
# 17-language table built for Whisper/Vosk/XTTS's much smaller actual
# supported-language sets. Google Translate's free endpoint supports
# well over 100 languages, so capping the Translator's dropdowns at 17
# threw away most of what it can actually do. This is a separate,
# broader table just for the Translator panel.
TR_LANGUAGES = [
    ("Afrikaans","af"),("Albanian","sq"),("Amharic","am"),("Arabic","ar"),
    ("Armenian","hy"),("Azerbaijani","az"),("Basque","eu"),("Belarusian","be"),
    ("Bengali","bn"),("Bosnian","bs"),("Bulgarian","bg"),("Catalan","ca"),
    ("Cebuano","ceb"),("Chinese (Simplified)","zh-CN"),("Chinese (Traditional)","zh-TW"),
    ("Corsican","co"),("Croatian","hr"),("Czech","cs"),("Danish","da"),
    ("Dutch","nl"),("English","en"),("Esperanto","eo"),("Estonian","et"),
    ("Finnish","fi"),("French","fr"),("Frisian","fy"),("Galician","gl"),
    ("Georgian","ka"),("German","de"),("Greek","el"),("Gujarati","gu"),
    ("Haitian Creole","ht"),("Hausa","ha"),("Hawaiian","haw"),("Hebrew","he"),
    ("Hindi","hi"),("Hmong","hmn"),("Hungarian","hu"),("Icelandic","is"),
    ("Igbo","ig"),("Indonesian","id"),("Irish","ga"),("Italian","it"),
    ("Japanese","ja"),("Javanese","jv"),("Kannada","kn"),("Kazakh","kk"),
    ("Khmer","km"),("Korean","ko"),("Kurdish","ku"),("Kyrgyz","ky"),
    ("Lao","lo"),("Latin","la"),("Latvian","lv"),("Lithuanian","lt"),
    ("Luxembourgish","lb"),("Macedonian","mk"),("Malagasy","mg"),("Malay","ms"),
    ("Malayalam","ml"),("Maltese","mt"),("Maori","mi"),("Marathi","mr"),
    ("Mongolian","mn"),("Myanmar (Burmese)","my"),("Nepali","ne"),("Norwegian","no"),
    ("Pashto","ps"),("Persian","fa"),("Polish","pl"),("Portuguese","pt"),
    ("Punjabi","pa"),("Romanian","ro"),("Russian","ru"),("Samoan","sm"),
    ("Scots Gaelic","gd"),("Serbian","sr"),("Sesotho","st"),("Shona","sn"),
    ("Sindhi","sd"),("Sinhala","si"),("Slovak","sk"),("Slovenian","sl"),
    ("Somali","so"),("Spanish","es"),("Sundanese","su"),("Swahili","sw"),
    ("Swedish","sv"),("Tajik","tg"),("Tamil","ta"),("Telugu","te"),
    ("Thai","th"),("Turkish","tr"),("Ukrainian","uk"),("Urdu","ur"),
    ("Uzbek","uz"),("Vietnamese","vi"),("Welsh","cy"),("Xhosa","xh"),
    ("Yiddish","yi"),("Yoruba","yo"),("Zulu","zu"),
]
LANG_TR_DISPLAY = [l[0] for l in TR_LANGUAGES]
LANG_TR_FROM_DISPLAY = ["Auto-Detect"] + LANG_TR_DISPLAY
LANG_TR = {l[0]: l[1] for l in TR_LANGUAGES}
LANG_TR["Auto-Detect"] = "auto"

# XTTS-v2 genuinely supports only these 17 languages (Coqui's own docs:
# en, es, fr, de, it, pt, pl, tr, ru, nl, cs, ar, zh-cn, hu, ko, ja, hi).
# Two languages in our LANGUAGES table above - Slovenian and Croatian -
# are NOT among them, despite the old XTTS_SUPPORTED set (wrongly)
# including "sl"/"hr" and omitting "hi". That let unsupported codes
# reach Coqui's code, which raises: "Language sl is not supported."
# "hu"/"ro" below were dead entries with no matching LANGUAGES row.
XTTS_SUPPORTED = {"en","ru","de","fr","es","it","ja","zh","pt","pl","cs","nl","ar","ko","tr"}

# Languages selectable for XTTS specifically - filtered to what the
# model actually supports, so an unsupported language can't be picked
# in the first place (rather than silently falling back to English).
XTTS_LANG_DISPLAY = [name for name in LANG_DISPLAY if LANG_XTTS[name] in XTTS_SUPPORTED]

# ──────────────────────────────────────────────────────────────
#  VCTK SPEAKER MAP
# ──────────────────────────────────────────────────────────────
SPEAKER_MAP = {
    "Adam":("p225","M"),"Liam":("p226","M"),"John":("p227","M"),"Emma":("p228","F"),
    "Mia":("p229","F"),"Olivia":("p230","F"),"James":("p231","M"),"Emily":("p232","F"),
    "Sophie":("p233","F"),"Grace":("p234","F"),"Lucas":("p236","M"),"Nathan":("p237","M"),
    "Ethan":("p238","M"),"Chloe":("p239","F"),"Zoe":("p240","F"),"Hannah":("p241","F"),
    "Daniel":("p243","M"),"Oliver":("p244","M"),"Amelia":("p245","F"),"Isabella":("p246","F"),
    "Charlotte":("p247","F"),"Ella":("p248","F"),"Scarlett":("p249","F"),"Victoria":("p250","F"),
    "Henry":("p251","M"),"Mason":("p252","M"),"Logan":("p253","M"),"Harper":("p254","F"),
    "Evelyn":("p255","F"),"Avery":("p256","F"),"Abigail":("p257","F"),"Lily":("p258","F"),
    "Aria":("p259","F"),"Ellie":("p260","F"),"Jackson":("p261","M"),"Aiden":("p262","M"),
    "Sebastian":("p263","M"),"Luna":("p264","F"),"Camila":("p265","F"),"Penelope":("p266","F"),
    "Riley":("p267","F"),"Layla":("p268","F"),"Nora":("p269","F"),"Lillian":("p270","F"),
    "Eleanor":("p271","F"),"Eliana":("p272","F"),"Paisley":("p273","F"),"Naomi":("p274","F"),
    "Elena":("p275","F"),"Savannah":("p276","F"),"Stella":("p277","F"),"Aurora":("p278","F"),
    "Bella":("p279","F"),"Claire":("p280","F"),"Skylar":("p281","F"),"Lucy":("p282","F"),
    "Anna":("p283","F"),"Samantha":("p284","F"),"Caroline":("p285","F"),"Genesis":("p286","F"),
    "Aaliyah":("p287","F"),"Kennedy":("p288","F"),"Kinsley":("p292","F"),"Allison":("p293","F"),
    "Violet":("p294","F"),"Natalie":("p295","F"),"Aubrey":("p297","F"),"Leah":("p298","F"),
    "Audrey":("p299","F"),"Autumn":("p300","F"),"Lila":("p301","F"),"Zoey":("p302","F"),
    "Brooklyn":("p303","F"),"Alexa":("p304","F"),"Kylie":("p305","F"),"Maya":("p306","F"),
    "Madeline":("p307","F"),"Peyton":("p308","F"),"Katherine":("p310","F"),"Mackenzie":("p311","F"),
    "Adaline":("p312","F"),"Eva":("p313","F"),"Josephine":("p314","F"),"Emilia":("p316","F"),
    "Serenity":("p317","F"),"Piper":("p318","F"),"Sadie":("p323","F"),"Delilah":("p326","F"),
    "Ariana":("p329","F"),"Ivy":("p330","F"),"Quinn":("p333","F"),"Everleigh":("p334","F"),
    "Adeline":("p335","F"),"Ruby":("p336","F"),"Isla":("p339","F"),"Lydia":("p340","F"),
    "Jade":("p341","F"),"Melody":("p343","F"),"Brianna":("p345","F"),"Lena":("p347","F"),
    "Valentina":("p351","F"),"Leila":("p360","F"),"Vivienne":("p361","F"),"Margot":("p362","F"),
    "Diana":("p363","F"),"Kate":("p374","F"),"Rose":("p376","F"),
}

def disp(name, sid): return f"{name} ({sid})"
