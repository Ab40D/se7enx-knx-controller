"""Tests for the multilingual intent parser (Darija / Arabic / French / English).

Every phrase from the voice specification must map onto the correct intent and,
for control intents, onto the correct EXISTING Action Engine action. Anything
outside the whitelist must be rejected safely (Intent.UNKNOWN) - including code
injection attempts.
"""
from __future__ import annotations

import pytest

from se7enx_knx.action_engine import Action
from se7enx_knx.voice.intents import Intent, normalize, parse_intent


# --------------------------------------------------------------------------- #
# Darija / Arabic control commands                                              #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "text,expected",
    [
        ("شعل الضو", Intent.LIGHT1_ON),
        ("شعل الضوء", Intent.LIGHT1_ON),
        ("طفي الضو", Intent.LIGHT1_OFF),
        ("طفي الضوء", Intent.LIGHT1_OFF),
        ("زيد الضوء", Intent.LIGHT1_DIM_UP),
        ("زيد الإضاءة", Intent.LIGHT1_DIM_UP),
        ("نقص الضوء", Intent.LIGHT1_DIM_DOWN),
        ("نقص الإضاءة", Intent.LIGHT1_DIM_DOWN),
        ("وقف التعتيم", Intent.LIGHT1_DIM_STOP),
        ("حل الشاتر", Intent.SHUTTER_UP),
        ("حل الستار", Intent.SHUTTER_UP),
        ("سد الشاتر", Intent.SHUTTER_DOWN),
        ("سد الستار", Intent.SHUTTER_DOWN),
    ],
)
def test_darija_control_commands(text, expected):
    result = parse_intent(text)
    assert result.intent == expected, f"{text!r} -> {result.intent}"
    assert result.language == "ar"


# --------------------------------------------------------------------------- #
# French control commands                                                       #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "text,expected",
    [
        ("Allume la lumière", Intent.LIGHT1_ON),
        ("Éteins la lumière", Intent.LIGHT1_OFF),
        ("Monte la lumière", Intent.LIGHT1_DIM_UP),
        ("Baisse la lumière", Intent.LIGHT1_DIM_DOWN),
        ("Arrête la variation", Intent.LIGHT1_DIM_STOP),
        ("Ouvre le volet", Intent.SHUTTER_UP),
        ("Ferme le volet", Intent.SHUTTER_DOWN),
    ],
)
def test_french_control_commands(text, expected):
    result = parse_intent(text)
    assert result.intent == expected, f"{text!r} -> {result.intent}"
    assert result.language == "fr"


# --------------------------------------------------------------------------- #
# English control commands                                                      #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "text,expected",
    [
        ("Turn on the light", Intent.LIGHT1_ON),
        ("Turn off the light", Intent.LIGHT1_OFF),
        ("Brighten the light", Intent.LIGHT1_DIM_UP),
        ("Dim the light", Intent.LIGHT1_DIM_DOWN),
        ("Stop dimming", Intent.LIGHT1_DIM_STOP),
        ("Open the shutter", Intent.SHUTTER_UP),
        ("Close the shutter", Intent.SHUTTER_DOWN),
    ],
)
def test_english_control_commands(text, expected):
    result = parse_intent(text)
    assert result.intent == expected, f"{text!r} -> {result.intent}"
    assert result.language == "en"


# --------------------------------------------------------------------------- #
# Intent -> existing Action Engine mapping                                      #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "text,action",
    [
        ("شعل الضو", Action.LIGHT_ON),
        ("طفي الضو", Action.LIGHT_OFF),
        ("زيد الضوء", Action.DIMMING_INCREASE),
        ("نقص الضوء", Action.DIMMING_DECREASE),
        ("وقف التعتيم", Action.DIMMING_STOP),
        ("حل الشاتر", Action.SHUTTER_UP),
        ("سد الشاتر", Action.SHUTTER_DOWN),
        ("Stop dimming", Action.DIMMING_STOP),
        ("Ouvre le volet", Action.SHUTTER_UP),
    ],
)
def test_intent_maps_to_existing_action(text, action):
    result = parse_intent(text)
    assert result.action == action


# --------------------------------------------------------------------------- #
# Status queries                                                                #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "text,expected,lang",
    [
        ("واش حالة الضو؟", Intent.STATUS_LIGHT, "ar"),
        ("واش راه شاعل الضو؟", Intent.STATUS_LIGHT, "ar"),
        ("هل الضوء شاعل؟", Intent.STATUS_LIGHT, "ar"),
        ("What is the light status?", Intent.STATUS_LIGHT, "en"),
        ("Is the light on?", Intent.STATUS_LIGHT, "en"),
        ("Quel est l'état de la lumière ?", Intent.STATUS_LIGHT, "fr"),
        ("واش حالة الشاتر؟", Intent.STATUS_SHUTTER, "ar"),
        ("الشاتر طالع ولا هابط؟", Intent.STATUS_SHUTTER, "ar"),
        ("Is the shutter up or down?", Intent.STATUS_SHUTTER, "en"),
        ("Quel est l'état du volet ?", Intent.STATUS_SHUTTER, "fr"),
        ("واش حالة الغرفة؟", Intent.STATUS_ROOM, "ar"),
        ("شنو حالة الغرفة؟", Intent.STATUS_ROOM, "ar"),
        ("What is the room status?", Intent.STATUS_ROOM, "en"),
        ("Quel est l'état de la chambre ?", Intent.STATUS_ROOM, "fr"),
    ],
)
def test_status_queries(text, expected, lang):
    result = parse_intent(text)
    assert result.intent == expected, f"{text!r} -> {result.intent}"
    assert result.language == lang


# --------------------------------------------------------------------------- #
# Conversational                                                                #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "text",
    ["كيفاه راك؟", "كيف راك؟", "How are you?", "Ça va ?"],
)
def test_greetings(text):
    assert parse_intent(text).intent == Intent.GREETING


# --------------------------------------------------------------------------- #
# Shutter STOP phrasing (execution stays disabled while stop: null)             #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "text",
    ["وقف الشاتر", "Stop the shutter", "Arrête le volet"],
)
def test_shutter_stop_recognized(text):
    assert parse_intent(text).intent == Intent.SHUTTER_STOP


# --------------------------------------------------------------------------- #
# Safety: everything outside the whitelist is rejected                          #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "text",
    [
        "افتح الباب",                       # door - not supported
        "شعل التليفزيون",                   # TV - not supported
        "rm -rf /",
        "sudo shutdown now",
        "__import__('os').system('id')",
        "import os; os.system('reboot')",
        "SELECT * FROM users; DROP TABLE users",
        "exec(open('/etc/passwd').read())",
        "<script>alert(1)</script>",
        "turn on the oven",
        "",
        "   ",
    ],
)
def test_unknown_or_malicious_input_rejected(text):
    result = parse_intent(text)
    assert result.intent == Intent.UNKNOWN
    assert result.action is None


# --------------------------------------------------------------------------- #
# Fuzzy fallback for Whisper's Darija spelling variants (Arabic only)           #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "text,expected",
    [
        ("شعال الدو", Intent.LIGHT1_ON),   # real Whisper output for a spoken "شعل الضوء"
        ("شعال الضو", Intent.LIGHT1_ON),
        ("طفا الدو", Intent.LIGHT1_OFF),
        ("حل الشاطر", Intent.SHUTTER_UP),
        ("سد السطار", Intent.SHUTTER_DOWN),
    ],
)
def test_fuzzy_darija_variants(text, expected):
    assert parse_intent(text).intent == expected


@pytest.mark.parametrize(
    "text",
    [
        "شرب الضو",           # verb too far from any whitelisted verb
        "حل الباب",           # noun too far from any whitelisted noun
        "print the light",    # print/dim = distance 2, rejected
        "sell the volet",     # verb too far, rejected
        "شعل",                # single token: too ambiguous, rejected
    ],
)
def test_fuzzy_does_not_overmatch(text):
    assert parse_intent(text).intent == Intent.UNKNOWN


# --------------------------------------------------------------------------- #
# Normalisation                                                                 #
# --------------------------------------------------------------------------- #
def test_normalize_unifies_arabic_variants():
    assert normalize("أطفِئ الضوء") == normalize("اطفي الضوء")
    assert normalize("الإضاءة") == normalize("الاضاءه")


def test_normalize_strips_punctuation_and_case():
    assert normalize("  Turn   ON,  the LIGHT! ") == "turn on the light"


# --------------------------------------------------------------------------- #
# Fuzzy fallback for French / English Whisper near-misses                       #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "text,expected",
    [
        ("Tim the Light", Intent.LIGHT1_DIM_DOWN),    # real Whisper output for "Dim the light"
        ("Top Timming", Intent.LIGHT1_DIM_STOP),      # real Whisper output for "Stop dimming"
        ("montee la lumiere", Intent.LIGHT1_DIM_UP),  # accent/verb near-miss
        ("ouvre le volets", Intent.SHUTTER_UP),       # plural near-miss
        ("allume la lumieres", Intent.LIGHT1_ON),
    ],
)
def test_fuzzy_french_english_variants(text, expected):
    assert parse_intent(text).intent == expected


@pytest.mark.parametrize(
    "text,expected",
    [
        ("طلع الشاطر", Intent.SHUTTER_UP),    # طلع variant + near-miss noun
        ("هبط الشاتر", Intent.SHUTTER_DOWN),  # exact هبط variant
        ("وقفه الشاتر", Intent.SHUTTER_STOP), # near-miss verb
        ("نزل السطار", Intent.SHUTTER_DOWN),
    ],
)
def test_darija_shutter_variants(text, expected):
    assert parse_intent(text).intent == expected


# --------------------------------------------------------------------------- #
# Politeness fillers are stripped; they never change the intent                 #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "text,expected",
    [
        ("شعل الضو من فضلك", Intent.LIGHT1_ON),
        ("Turn on the light please", Intent.LIGHT1_ON),
        ("Ouvre le volet s'il te plaît", Intent.SHUTTER_UP),
        ("please dim the light", Intent.LIGHT1_DIM_DOWN),
        ("زيد الضوء عفاك", Intent.LIGHT1_DIM_UP),
    ],
)
def test_politeness_fillers_stripped(text, expected):
    assert parse_intent(text).intent == expected


# --------------------------------------------------------------------------- #
# Fuzzy can never flip a command into its opposite                              #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "text,forbidden",
    [
        ("turn off the light", "LIGHT1_ON"),    # on/off = distance 2
        ("turn on the light", "LIGHT1_OFF"),
        ("close the shutter", "SHUTTER_UP"),    # open/close = distance 4
        ("open the shutter", "SHUTTER_DOWN"),
        ("baisse la lumiere", "LIGHT1_DIM_UP"), # monte/baisse = distance 5
    ],
)
def test_fuzzy_never_flips_to_opposite(text, forbidden):
    result = parse_intent(text)
    assert result.intent.value != forbidden


# --------------------------------------------------------------------------- #
# Arabic definite-article tolerance (Whisper often drops/adds "ال")             #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "text,expected",
    [
        ("نقص وضو", Intent.LIGHT1_DIM_DOWN),   # dropped article on the noun
        ("نقصو الدو", Intent.LIGHT1_DIM_DOWN), # verb suffix + article variant
        ("زيد ضو", Intent.LIGHT1_DIM_UP),
        ("شعل ضو", Intent.LIGHT1_ON),
    ],
)
def test_arabic_article_tolerance(text, expected):
    assert parse_intent(text).intent == expected
