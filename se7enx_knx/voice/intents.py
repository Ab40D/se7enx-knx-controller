"""Multilingual intent parser for the SE7ENX voice interface.

Supported languages: Algerian Darija / Arabic (ar), French (fr), English (en).

SECURITY MODEL
--------------
Voice input is ONLY ever matched against this fixed whitelist of intents.
Nothing here executes, evaluates, interpolates or forwards free text anywhere:
no ``eval``, no shell, no SQL, no dynamic imports. A command that does not
match a known pattern becomes ``Intent.UNKNOWN`` and is rejected safely.

The parser maps intents onto the EXISTING action names of the Action Engine
(``LIGHT_ON``, ``SHUTTER_UP``, ...). It never contains group addresses or DPTs -
those stay in ``config/knx.yaml`` inside :class:`KnxAdapter`.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import Enum
from typing import List, Optional, Tuple

from ..action_engine import Action

SUPPORTED_LANGUAGES = ("ar", "fr", "en")


class Intent(str, Enum):
    """Voice intents. Control intents map 1:1 onto existing Action Engine actions."""

    LIGHT1_ON = "LIGHT1_ON"
    LIGHT1_OFF = "LIGHT1_OFF"
    LIGHT1_DIM_UP = "LIGHT1_DIM_UP"
    LIGHT1_DIM_DOWN = "LIGHT1_DIM_DOWN"
    LIGHT1_DIM_STOP = "LIGHT1_DIM_STOP"
    SHUTTER_UP = "SHUTTER_UP"
    SHUTTER_DOWN = "SHUTTER_DOWN"
    SHUTTER_STOP = "SHUTTER_STOP"
    # Non-control intents (read-only):
    STATUS_LIGHT = "STATUS_LIGHT"
    STATUS_SHUTTER = "STATUS_SHUTTER"
    STATUS_ROOM = "STATUS_ROOM"
    GREETING = "GREETING"
    UNKNOWN = "UNKNOWN"


#: The ONLY bridge between voice and KNX: intent -> existing Action Engine action.
INTENT_TO_ACTION = {
    Intent.LIGHT1_ON: Action.LIGHT_ON,
    Intent.LIGHT1_OFF: Action.LIGHT_OFF,
    Intent.LIGHT1_DIM_UP: Action.DIMMING_INCREASE,
    Intent.LIGHT1_DIM_DOWN: Action.DIMMING_DECREASE,
    Intent.LIGHT1_DIM_STOP: Action.DIMMING_STOP,
    Intent.SHUTTER_UP: Action.SHUTTER_UP,
    Intent.SHUTTER_DOWN: Action.SHUTTER_DOWN,
    Intent.SHUTTER_STOP: Action.SHUTTER_STOP,
}

CONTROL_INTENTS = frozenset(INTENT_TO_ACTION)
QUERY_INTENTS = frozenset(
    {Intent.STATUS_LIGHT, Intent.STATUS_SHUTTER, Intent.STATUS_ROOM, Intent.GREETING}
)


# --------------------------------------------------------------------------- #
# Text normalisation (Arabic script + Latin)                                   #
# --------------------------------------------------------------------------- #
_AR_DIACRITICS_RE = re.compile("[\u064b-\u0652\u0670\u0640]")  # tashkeel, tatweel
_AR_LETTER_MAP = str.maketrans(
    {
        "\u0623": "\u0627",  # أ -> ا
        "\u0625": "\u0627",  # إ -> ا
        "\u0622": "\u0627",  # آ -> ا
        "\u0671": "\u0627",  # ٱ -> ا
        "\u0649": "\u064a",  # ى -> ي
        "\u0626": "\u064a",  # ئ -> ي
        "\u0624": "\u0648",  # ؤ -> و
        "\u0629": "\u0647",  # ة -> ه
    }
)
_PUNCT_RE = re.compile(
    r"[^\w\s\u0600-\u06ff]|[\u060c\u060d\u061b\u061f\u06d4]", re.UNICODE
)  # ASCII/other punctuation + Arabic comma/semicolon/question mark/period
_SPACE_RE = re.compile(r"\s+")


def _strip_accents(text: str) -> str:
    """Remove Latin combining accents (plaît -> plait). Arabic is untouched:
    its diacritics are already stripped and its letters do not decompose."""
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def normalize(text: str) -> str:
    """Normalise user text so matching is spelling-tolerant.

    Lowercases, strips Arabic diacritics/tatweel, unifies alef/yeh/teh-marbuta
    variants, removes Latin accents (lumière == lumiere, plaît == plait) and
    turns punctuation into spaces. Whisper output for Darija/MSA varies a lot
    (الضوء vs الضو vs الإضاءة) - normalisation absorbs most of it.
    """
    text = unicodedata.normalize("NFKC", text or "")
    text = text.lower()
    text = _AR_DIACRITICS_RE.sub("", text)
    text = text.translate(_AR_LETTER_MAP)
    text = _PUNCT_RE.sub(" ", text)
    text = _SPACE_RE.sub(" ", text).strip()
    text = _strip_accents(text)
    return text


def normalize_pattern(pattern: str) -> str:
    """Apply ONLY the letter-level normalisation to a regex pattern.

    Same Arabic unification as :func:`normalize` (so patterns and user text
    live in the same normal form) but WITHOUT punctuation stripping or space
    collapsing - those would destroy regex metacharacters like ``(?:`` ``|``
    ``\\s`` ``^`` ``$``.
    """
    pattern = unicodedata.normalize("NFKC", pattern)
    pattern = pattern.lower()
    pattern = _AR_DIACRITICS_RE.sub("", pattern)
    pattern = pattern.translate(_AR_LETTER_MAP)
    return pattern


# --------------------------------------------------------------------------- #
# Whitelist pattern table                                                      #
# Patterns are written in *normalised* form and compiled at import time.       #
# --------------------------------------------------------------------------- #
# الدو is a common Whisper/Darija spelling of الضو - accepted as an exact noun.
_AR_LIGHT_N = r"(?:الضو|الضوء|الدو|النور|الاضاءه|المصباح)"
_AR_SHUTTER_N = r"(?:الشاتر|الساتر|الستار|الستاره|الستارات)"

_PATTERNS: List[Tuple[Intent, str, "re.Pattern[str]"]] = []


def _add(intent: Intent, lang: str, pattern: str) -> None:
    _PATTERNS.append((intent, lang, re.compile(normalize_pattern(pattern))))

# ---- LIGHT ON (Darija / Arabic) ---------------------------------------------
_add(Intent.LIGHT1_ON, "ar", rf"^(?:شعل|شعلي|شعلو|ولع|ولعي|اشعل|اضوي|شعللي)\s+{_AR_LIGHT_N}$")
_add(Intent.LIGHT1_ON, "ar", rf"^(?:شعل|ولع|اشعل)\s+لي\s+{_AR_LIGHT_N}$")
# ---- LIGHT OFF (Darija / Arabic) --------------------------------------------
_add(Intent.LIGHT1_OFF, "ar", rf"^(?:طفي|طفيي|اطفي|اطفئ|طفيها)\s+{_AR_LIGHT_N}$")
_add(Intent.LIGHT1_OFF, "ar", rf"^(?:طفي|اطفي)\s+لي\s+{_AR_LIGHT_N}$")
# ---- DIM UP ------------------------------------------------------------------
_add(Intent.LIGHT1_DIM_UP, "ar", rf"^(?:زيد|زيدو|زيدلي|زد|كثر|قوي)\s+{_AR_LIGHT_N}$")
_add(Intent.LIGHT1_DIM_UP, "ar", r"^(?:زيد|كثر)\s+(?:شويه|شوية|شوي)$")
# ---- DIM DOWN ----------------------------------------------------------------
_add(Intent.LIGHT1_DIM_DOWN, "ar", rf"^(?:نقص|نقصو|نقصلي|خفض|قلل|نقصها)\s+{_AR_LIGHT_N}$")
_add(Intent.LIGHT1_DIM_DOWN, "ar", r"^(?:نقص|قلل)\s+(?:شويه|شوية|شوي)$")
# ---- DIM STOP ----------------------------------------------------------------
_add(Intent.LIGHT1_DIM_STOP, "ar", r"^(?:وقف|حبس|وقي)\s+(?:التعتيم|الديمينغ|الاضاءه)$")
# ---- SHUTTER UP --------------------------------------------------------------
_add(Intent.SHUTTER_UP, "ar", rf"^(?:حل|حلي|حلّي|افتح|افتحي|طلع|طلعي)\s+{_AR_SHUTTER_N}$")
# ---- SHUTTER DOWN --------------------------------------------------------------
_add(Intent.SHUTTER_DOWN, "ar", rf"^(?:سد|سدي|غلق|غلقي|هبط|هبطي|نزل|نزلي)\s+{_AR_SHUTTER_N}$")
# ---- SHUTTER STOP --------------------------------------------------------------
_add(Intent.SHUTTER_STOP, "ar", rf"^(?:وقف|حبس|وقي)\s+{_AR_SHUTTER_N}$")
# ---- STATUS LIGHT (AR) ---------------------------------------------------------
_add(Intent.STATUS_LIGHT, "ar", rf"^(?:واش|شنو|شلون|ما|كيفاه)?\s*حالة\s+{_AR_LIGHT_N}$")
_add(Intent.STATUS_LIGHT, "ar", rf"^(?:واش|هل)?\s*(?:راه\s+)?(?:شاعل|طافي|شغال)\s+{_AR_LIGHT_N}$")
_add(Intent.STATUS_LIGHT, "ar", rf"^(?:واش|هل)?\s*{_AR_LIGHT_N}\s+(?:شاعل|طافي|شغال)(?:\s+ولا\s+(?:شاعل|طافي))?$")
# ---- STATUS SHUTTER (AR) -------------------------------------------------------
_add(Intent.STATUS_SHUTTER, "ar", rf"^(?:واش|شنو)?\s*حالة\s+{_AR_SHUTTER_N}$")
_add(Intent.STATUS_SHUTTER, "ar", rf"^{_AR_SHUTTER_N}\s+(?:طالع|هابط|طالع\s+ولا\s+هابط|في\s+وين)$")
_add(Intent.STATUS_SHUTTER, "ar", rf"^(?:واش)?\s*{_AR_SHUTTER_N}\s+(?:طالع|هابط)$")
# ---- STATUS ROOM (AR) ------------------------------------------------------------
_add(Intent.STATUS_ROOM, "ar", r"^(?:واش|شنو|شلون)?\s*حالة\s+(?:الغرفة|البيت)$")
# ---- GREETING (AR) -----------------------------------------------------------------
_add(Intent.GREETING, "ar", r"^(?:كيفاه|كيف|كيفاش|واش)\s+راك(?:\s+دير)?$")
_add(Intent.GREETING, "ar", r"^لاباس(?:\s+عليك)?$")
_add(Intent.GREETING, "ar", r"^(?:صباح|مساء)\s+الخير$")

# ---- LIGHT ON (French) -------------------------------------------------------------
_add(Intent.LIGHT1_ON, "fr", r"^allume(?:r|z)?\s+(?:la\s+lumi[èe]re|l\s+clairage|la\s+lampe)$")
_add(Intent.LIGHT1_ON, "fr", r"^(?:mets|met)\s+la\s+lumi[èe]re$")
# ---- LIGHT OFF (French) --------------------------------------------------------------
_add(Intent.LIGHT1_OFF, "fr", r"^(?:[ée]teins|[ée]teindre|[ée]teignez)\s+(?:la\s+lumi[èe]re|l\s+clairage|la\s+lampe)$")
# ---- DIM (French) ----------------------------------------------------------------------
_add(Intent.LIGHT1_DIM_UP, "fr", r"^(?:monte|augmente|montez|augmenter)\s+(?:la\s+lumi[èe]re|l\s+clairage|l\s+intensit[ée])$")
_add(Intent.LIGHT1_DIM_DOWN, "fr", r"^(?:baisse|diminue|baissez|diminuer)\s+(?:la\s+lumi[èe]re|l\s+clairage|l\s+intensit[ée])$")
_add(Intent.LIGHT1_DIM_STOP, "fr", r"^(?:arr[êe]te|arr[êe]ter|stoppe)\s+(?:la\s+variation|le\s+dimming)$")
# ---- SHUTTER (French) --------------------------------------------------------------------
_add(Intent.SHUTTER_UP, "fr", r"^(?:ouvre|ouvrir|monte|ouvrez)\s+(?:le\s+volet|les\s+volets|le\s+store|les\s+stores)$")
_add(Intent.SHUTTER_DOWN, "fr", r"^(?:ferme|fermer|descends|descendre|baissez|fermez)\s+(?:le\s+volet|les\s+volets|le\s+store|les\s+stores)$")
_add(Intent.SHUTTER_STOP, "fr", r"^(?:arr[êe]te|arr[êe]ter|stoppe)\s+(?:le\s+volet|les\s+volets)$")
# ---- STATUS (French) ----------------------------------------------------------------------
_add(Intent.STATUS_LIGHT, "fr", r"^(?:quel\s+est\s+l\s+[ée]tat\s+de\s+la\s+lumi[èe]re|[ée]tat\s+de\s+la\s+lumi[èe]re|statut\s+de\s+la\s+lumi[èe]re)$")
_add(Intent.STATUS_LIGHT, "fr", r"^(?:est\s+ce\s+que\s+)?la\s+lumi[èe]re\s+est\s+elle\s+(?:allum[ée]e|[ée]teinte)\s*$")
_add(Intent.STATUS_LIGHT, "fr", r"^la\s+lumi[èe]re\s+est\s+(?:allum[ée]e|[ée]teinte)\s*$")
_add(Intent.STATUS_SHUTTER, "fr", r"^(?:quel\s+est\s+l\s+[ée]tat\s+du\s+volet|[ée]tat\s+du\s+volet|statut\s+du\s+volet)$")
_add(Intent.STATUS_SHUTTER, "fr", r"^le\s+volet\s+est\s+(?:il\s+)?(?:ouvert|ferm[ée]|mont[ée]|descendu)\s*$")
_add(Intent.STATUS_ROOM, "fr", r"^(?:quel\s+est\s+l\s+[ée]tat\s+de\s+la\s+chambre|[ée]tat\s+de\s+la\s+chambre|statut\s+de\s+la\s+chambre)$")
# ---- GREETING (French) ---------------------------------------------------------------------
_add(Intent.GREETING, "fr", r"^(?:[çc]a\s+va|comment\s+[çc]a\s+va|comment\s+vas\s+tu|tu\s+vas\s+bien|salut\s+[çc]a\s+va)$")

# ---- LIGHT (English) ------------------------------------------------------------------------
_add(Intent.LIGHT1_ON, "en", r"^(?:turn|switch)\s+(?:on\s+)?(?:the\s+)?lights?\s+on$")
_add(Intent.LIGHT1_ON, "en", r"^turn\s+on\s+(?:the\s+)?lights?$")
_add(Intent.LIGHT1_ON, "en", r"^lights?\s+on$")
_add(Intent.LIGHT1_OFF, "en", r"^(?:turn|switch)\s+(?:off\s+)?(?:the\s+)?lights?\s+off$")
_add(Intent.LIGHT1_OFF, "en", r"^turn\s+off\s+(?:the\s+)?lights?$")
_add(Intent.LIGHT1_OFF, "en", r"^lights?\s+off$")
# ---- DIM (English) ------------------------------------------------------------------------------
_add(Intent.LIGHT1_DIM_UP, "en", r"^(?:brighten|increase|raise)\s+(?:the\s+)?(?:light|lights|brightness)(?:\s+up)?$")
_add(Intent.LIGHT1_DIM_UP, "en", r"^make\s+(?:the\s+)?lights?\s+brighter$")
_add(Intent.LIGHT1_DIM_UP, "en", r"^more\s+light$")
_add(Intent.LIGHT1_DIM_DOWN, "en", r"^(?:dim|decrease|lower|reduce)\s+(?:the\s+)?(?:light|lights|brightness)(?:\s+down)?$")
_add(Intent.LIGHT1_DIM_DOWN, "en", r"^make\s+(?:the\s+)?lights?\s+darker$")
_add(Intent.LIGHT1_DIM_DOWN, "en", r"^less\s+light$")
_add(Intent.LIGHT1_DIM_STOP, "en", r"^stop\s+(?:the\s+)?dimming$")
# ---- SHUTTER (English) ------------------------------------------------------------------------------
_add(Intent.SHUTTER_UP, "en", r"^(?:open|raise)\s+(?:the\s+)?(?:shutters?|blinds?)$")
_add(Intent.SHUTTER_UP, "en", r"^shutters?\s+up$")
_add(Intent.SHUTTER_DOWN, "en", r"^(?:close|lower)\s+(?:the\s+)?(?:shutters?|blinds?)$")
_add(Intent.SHUTTER_DOWN, "en", r"^shutters?\s+down$")
_add(Intent.SHUTTER_STOP, "en", r"^stop\s+(?:the\s+)?(?:shutters?|blinds?)$")
# ---- STATUS (English) --------------------------------------------------------------------------------
_add(Intent.STATUS_LIGHT, "en", r"^(?:what\s+is\s+(?:the\s+)?(?:light|lights)\s+(?:status|state)|(?:light|lights)\s+(?:status|state))$")
_add(Intent.STATUS_LIGHT, "en", r"^is\s+the\s+light\s+(?:on|off)(?:\s+or\s+(?:on|off))?$")
_add(Intent.STATUS_LIGHT, "en", r"^(?:tell\s+me\s+(?:the\s+)?light\s+(?:status|state))$")
_add(Intent.STATUS_SHUTTER, "en", r"^(?:what\s+is\s+the\s+shutter\s+(?:status|state)|shutter\s+(?:status|state))$")
_add(Intent.STATUS_SHUTTER, "en", r"^is\s+the\s+shutter\s+(?:up|down)(?:\s+or\s+(?:up|down))?$")
_add(Intent.STATUS_ROOM, "en", r"^(?:what\s+(?:is|s)\s+the\s+room\s+(?:status|state)|room\s+(?:status|state)|what\s+is\s+the\s+state\s+of\s+the\s+room)$")
# ---- GREETING (English) ------------------------------------------------------------------------------
_add(Intent.GREETING, "en", r"^(?:how\s+are\s+you(?:\s+doing)?|how\s+is\s+it\s+going|how\s+s\s+it\s+going|are\s+you\s+(?:ok|okay|all\s+right)|what\s+s\s+up)$")


@dataclass
class ParseResult:
    """Outcome of parsing one utterance."""

    intent: Intent
    language: Optional[str]  # "ar" | "fr" | "en" | None (no match)
    matched_text: str = ""
    score: int = 0
    normalized: str = ""

    @property
    def is_control(self) -> bool:
        return self.intent in CONTROL_INTENTS

    @property
    def action(self) -> Optional[Action]:
        return INTENT_TO_ACTION.get(self.intent)

    def to_dict(self) -> dict:
        return {
            "intent": self.intent.value,
            "language": self.language,
            "matched_text": self.matched_text,
            "score": self.score,
            "normalized": self.normalized,
        }


# Common politeness fillers Whisper may append/prepend. They carry no intent,
# so they are stripped before matching. Nothing else is ever removed.
_FILLERS = (
    "من فضلك",
    "عفاك",
    "عافاك",
    "لو سمحت",
    "please",
    "pls",
    "merci",
    "svp",
    "s il vous plait",
    "s il te plait",
)


def _strip_fillers(norm: str) -> str:
    """Remove leading/trailing politeness fillers from a normalized utterance."""
    changed = True
    while changed:
        changed = False
        for filler in _FILLERS:
            if norm == filler:
                return ""
            if norm.startswith(filler + " "):
                norm = norm[len(filler) :].strip()
                changed = True
            if norm.endswith(" " + filler):
                norm = norm[: len(norm) - len(filler)].strip()
                changed = True
    return norm


def parse_intent(text: str) -> ParseResult:
    """Match ``text`` against the fixed intent whitelist.

    Returns ``Intent.UNKNOWN`` (safely rejected) when nothing matches.
    Full-sentence matches outscore partial ones; longer matches outscore
    shorter ones. Nothing is ever executed - only enum values are returned.
    """
    norm = _strip_fillers(normalize(text))
    best: Optional[ParseResult] = None
    if not norm:
        return ParseResult(Intent.UNKNOWN, None, normalized=norm)

    for intent, lang, pattern in _PATTERNS:
        m = pattern.fullmatch(norm)
        if m:
            score = 1000 + len(m.group(0))
        else:
            m = pattern.search(norm)
            if not m:
                continue
            score = 100 + len(m.group(0))
        if best is None or score > best.score:
            best = ParseResult(
                intent=intent,
                language=lang,
                matched_text=m.group(0),
                score=score,
                normalized=norm,
            )

    if best is None:
        fuzzy = _fuzzy_match(norm)
        if fuzzy is not None:
            return fuzzy
        return ParseResult(Intent.UNKNOWN, _script_language(norm), normalized=norm)
    return best


# --------------------------------------------------------------------------- #
# Fuzzy fallback (near-miss tolerance for Whisper transcription errors)           #
#                                                                                 #
# Whisper transcribes short commands with near-miss spellings ("شعال الدو" for    #
# "شعل الضوء", "Tim the Light" for "Dim the light"). This fallback STILL maps     #
# only onto the fixed whitelist: an utterance is accepted when it has the same    #
# token count as a canonical phrase and EVERY token is within edit distance 1     #
# of the canonical token. The cap-1-per-token rule keeps semantically opposite    #
# pairs apart (on/off = distance 2, open/close = 4, monte/baisse = 5, allume/     #
# eteins = 6), so a misheard command cannot flip into its opposite. Exact regex   #
# matches always outscore fuzzy ones (1000+ vs <=59).                             #
# --------------------------------------------------------------------------- #
_FUZZY_PHRASES: List[Tuple[Intent, str, str]] = [
    (intent, lang, normalize_pattern(phrase))
    for intent, lang, phrase in [
        # ---- Darija / Arabic ----
        (Intent.LIGHT1_ON, "ar", "شعل الضو"),
        (Intent.LIGHT1_ON, "ar", "شعل الضوء"),
        (Intent.LIGHT1_ON, "ar", "شعل النور"),
        (Intent.LIGHT1_OFF, "ar", "طفي الضو"),
        (Intent.LIGHT1_OFF, "ar", "طفي الضوء"),
        (Intent.LIGHT1_OFF, "ar", "طفي النور"),
        (Intent.LIGHT1_DIM_UP, "ar", "زيد الضو"),
        (Intent.LIGHT1_DIM_UP, "ar", "زيد الضوء"),
        (Intent.LIGHT1_DIM_UP, "ar", "زيد الاضاءه"),
        (Intent.LIGHT1_DIM_DOWN, "ar", "نقص الضو"),
        (Intent.LIGHT1_DIM_DOWN, "ar", "نقص الضوء"),
        (Intent.LIGHT1_DIM_DOWN, "ar", "نقص الاضاءه"),
        (Intent.LIGHT1_DIM_STOP, "ar", "وقف التعتيم"),
        (Intent.SHUTTER_UP, "ar", "حل الشاتر"),
        (Intent.SHUTTER_UP, "ar", "حل الستار"),
        (Intent.SHUTTER_UP, "ar", "طلع الشاتر"),
        (Intent.SHUTTER_UP, "ar", "طلع الستار"),
        (Intent.SHUTTER_UP, "ar", "افتح الشاتر"),
        (Intent.SHUTTER_DOWN, "ar", "سد الشاتر"),
        (Intent.SHUTTER_DOWN, "ar", "سد الستار"),
        (Intent.SHUTTER_DOWN, "ar", "هبط الشاتر"),
        (Intent.SHUTTER_DOWN, "ar", "هبط الستار"),
        (Intent.SHUTTER_DOWN, "ar", "نزل الشاتر"),
        (Intent.SHUTTER_DOWN, "ar", "نزل الستار"),
        (Intent.SHUTTER_DOWN, "ar", "غلق الشاتر"),
        (Intent.SHUTTER_STOP, "ar", "وقف الشاتر"),
        (Intent.SHUTTER_STOP, "ar", "وقف الستار"),
        (Intent.STATUS_LIGHT, "ar", "واش حاله الضو"),
        (Intent.STATUS_LIGHT, "ar", "واش راه شاعل الضو"),
        (Intent.STATUS_SHUTTER, "ar", "واش حاله الشاتر"),
        (Intent.STATUS_ROOM, "ar", "واش حاله الغرفه"),
        (Intent.GREETING, "ar", "كيفاه راك"),
        (Intent.GREETING, "ar", "كيف راك"),
        # ---- French (written de-accented; tokens are de-accented before compare) ----
        (Intent.LIGHT1_ON, "fr", "allume la lumiere"),
        (Intent.LIGHT1_OFF, "fr", "eteins la lumiere"),
        (Intent.LIGHT1_DIM_UP, "fr", "monte la lumiere"),
        (Intent.LIGHT1_DIM_UP, "fr", "augmente la lumiere"),
        (Intent.LIGHT1_DIM_DOWN, "fr", "baisse la lumiere"),
        (Intent.LIGHT1_DIM_DOWN, "fr", "diminue la lumiere"),
        (Intent.LIGHT1_DIM_STOP, "fr", "arrete la variation"),
        (Intent.SHUTTER_UP, "fr", "ouvre le volet"),
        (Intent.SHUTTER_DOWN, "fr", "ferme le volet"),
        (Intent.SHUTTER_STOP, "fr", "arrete le volet"),
        # ---- English ----
        (Intent.LIGHT1_ON, "en", "turn on the light"),
        (Intent.LIGHT1_OFF, "en", "turn off the light"),
        (Intent.LIGHT1_DIM_UP, "en", "brighten the light"),
        (Intent.LIGHT1_DIM_DOWN, "en", "dim the light"),
        (Intent.LIGHT1_DIM_STOP, "en", "stop dimming"),
        (Intent.SHUTTER_UP, "en", "open the shutter"),
        (Intent.SHUTTER_DOWN, "en", "close the shutter"),
        (Intent.SHUTTER_STOP, "en", "stop the shutter"),
    ]
]

_ARABIC_RE = re.compile(r"[\u0600-\u06ff]")


def _deaccent(token: str) -> str:
    """Strip Latin accents for comparison (lumière == lumiere). Arabic untouched."""
    if not re.search(r"[a-z\u00e0-\u00ff]", token):
        return token
    decomposed = unicodedata.normalize("NFD", token)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _edit_distance(a: str, b: str, cap: int = 1) -> int:
    """Levenshtein distance with early exit above ``cap``."""
    if a == b:
        return 0
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        row_min = i
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
            row_min = min(row_min, cur[j])
        if row_min > cap:
            return cap + 1
        prev = cur
    return prev[-1]


def _token_distance(a: str, b: str, cap: int = 1) -> int:
    """Edit distance with Arabic definite-article tolerance.

    Whisper often drops or adds the "ال" prefix ("نقص وضو" for "نقص الضو",
    "دو" for "الدو"). When the raw distance exceeds the cap we retry with the
    leading "ال" stripped from both tokens and keep the better result.
    """
    d = _edit_distance(a, b, cap)
    if d <= cap:
        return d
    a2 = a[2:] if a.startswith("ال") and len(a) > 3 else a
    b2 = b[2:] if b.startswith("ال") and len(b) > 3 else b
    if (a2, b2) != (a, b):
        d = min(d, _edit_distance(a2, b2, cap))
    return d


def _fuzzy_match(norm: str) -> Optional[ParseResult]:
    """Near-miss fallback (see the note above). Whitelist-only by construction."""
    tokens = norm.split()
    if not 2 <= len(tokens) <= 6:
        return None
    tokens = [_deaccent(t) for t in tokens]
    best: Optional[ParseResult] = None
    for intent, lang, phrase in _FUZZY_PHRASES:
        p_tokens = phrase.split()
        if len(p_tokens) != len(tokens):
            continue
        total = 0
        for tok, p_tok in zip(tokens, p_tokens):
            d = _token_distance(tok, _deaccent(p_tok), cap=1)
            if d > 1:
                total = -1
                break
            total += d
        if total <= 0:
            continue  # -1 = too far; 0 = exact (regex path already handles it)
        score = 60 - total
        if best is None or score > best.score:
            best = ParseResult(
                intent=intent,
                language=lang,
                matched_text=phrase,
                score=score,
                normalized=norm,
            )
    return best


def _script_language(norm: str) -> Optional[str]:
    """Fallback language hint from the script when nothing matched."""
    if not norm:
        return None
    if re.search(r"[\u0600-\u06ff]", norm):
        return "ar"
    if re.search(r"[a-z]", norm):
        return "en"
    return None
