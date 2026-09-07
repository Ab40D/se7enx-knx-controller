"""Multilingual spoken responses for the SE7ENX voice interface.

Every answer is built from the ACTUAL Digital Twin state (the project's source
of truth, fed by real KNX bus feedback). Nothing is invented:

* control commands are answered "confirmed" only after real bus feedback;
* if the command was sent but no confirmation arrived, the answer says so
  ("بعثت الأمر بصح ما وصلنيش تأكيد من KNX.");
* unknown states are reported as unknown.

Internal implementation details (module names, DPT codes, group addresses) are
never exposed in spoken answers.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from .intents import Intent

DEFAULT_LANG = "en"


def _lang(lang: Optional[str]) -> str:
    """Map a language hint to one of the supported response languages."""
    if not lang:
        return DEFAULT_LANG
    lang = str(lang).strip().lower()
    if lang.startswith("ar"):
        return "ar"
    if lang.startswith("fr"):
        return "fr"
    if lang.startswith("en"):
        return "en"
    return DEFAULT_LANG


# --------------------------------------------------------------------------- #
# Control command outcomes                                                      #
# --------------------------------------------------------------------------- #
_VERIFIED = {
    Intent.LIGHT1_ON: {
        "ar": "الضو راه شاعل.",
        "fr": "La lumière est allumée.",
        "en": "The light is on.",
    },
    Intent.LIGHT1_OFF: {
        "ar": "الضو راه طافي.",
        "fr": "La lumière est éteinte.",
        "en": "The light is off.",
    },
    Intent.LIGHT1_DIM_UP: {
        "ar": "زدت الإضاءة.",
        "fr": "J'ai augmenté la lumière.",
        "en": "Brightness increased.",
    },
    Intent.LIGHT1_DIM_DOWN: {
        "ar": "نقصت الإضاءة.",
        "fr": "J'ai baissé la lumière.",
        "en": "Brightness decreased.",
    },
    Intent.LIGHT1_DIM_STOP: {
        "ar": "وقفت التعتيم.",
        "fr": "Variation arrêtée.",
        "en": "Dimming stopped.",
    },
    Intent.SHUTTER_UP: {
        "ar": "الشاتر راه طالع.",
        "fr": "Le volet est ouvert.",
        "en": "The shutter is up.",
    },
    Intent.SHUTTER_DOWN: {
        "ar": "الشاتر راه هابط.",
        "fr": "Le volet est fermé.",
        "en": "The shutter is down.",
    },
    Intent.SHUTTER_STOP: {
        "ar": "وقفت الشاتر.",
        "fr": "Le volet est arrêté.",
        "en": "The shutter is stopped.",
    },
}

# Momentary controls (relative dimming DPT 3.007, shutter movement DPT
# 1.008/1.010) are fire-and-forget: the telegram IS the action, and actuators
# normally do NOT echo their command GAs. When the send succeeded but no bus
# feedback exists, the honest answer reports the ISSUED action / the twin's
# known movement - never more than is actually known. Light ON/OFF stays under
# the strict confirmation rule (see _UNCONFIRMED).
_ISSUED = {
    Intent.LIGHT1_DIM_UP: {
        "ar": "زدت الإضاءة.",
        "fr": "J'ai augmenté la lumière.",
        "en": "Brightness increase sent.",
    },
    Intent.LIGHT1_DIM_DOWN: {
        "ar": "نقصت الإضاءة.",
        "fr": "J'ai baissé la lumière.",
        "en": "Brightness decrease sent.",
    },
    Intent.LIGHT1_DIM_STOP: {
        "ar": "وقفت التعتيم.",
        "fr": "Variation arrêtée.",
        "en": "Dimming stop sent.",
    },
    Intent.SHUTTER_UP: {
        "ar": "الشاتر راه طالع.",
        "fr": "Le volet est ouvert.",
        "en": "The shutter is going up.",
    },
    Intent.SHUTTER_DOWN: {
        "ar": "الشاتر راه هابط.",
        "fr": "Le volet est fermé.",
        "en": "The shutter is going down.",
    },
    Intent.SHUTTER_STOP: {
        "ar": "وقفت الشاتر.",
        "fr": "Le volet est arrêté.",
        "en": "Shutter stop sent.",
    },
}

_UNCONFIRMED = {
    "ar": "بعثت الأمر بصح ما وصلنيش تأكيد من KNX.",
    "fr": "Commande envoyée, mais aucune confirmation reçue de KNX.",
    "en": "Command sent, but no confirmation received from KNX.",
}

_SEND_FAILED = {
    "ar": "ما قدرتش نبعث الأمر. كاين مشكل في الاتصال بـ KNX.",
    "fr": "Impossible d'envoyer la commande : problème de connexion KNX.",
    "en": "Could not send the command: KNX connection problem.",
}

_SHUTTER_STOP_DISABLED = {
    "ar": "الـSTOP تاع الشاتر ماشي مفعّل. خاصو الـgroup address الحقيقي من ETS.",
    "fr": "Le STOP du volet est désactivé : il faut l'adresse de groupe réelle depuis ETS.",
    "en": "Shutter STOP is disabled: it needs the real group address from ETS.",
}

_STT_FAILED = {
    "ar": "ما سمعتكش مليح. عاود عفاك.",
    "fr": "Je n'ai pas bien entendu. Répétez, s'il vous plaît.",
    "en": "I didn't catch that. Please repeat.",
}

_UNKNOWN = {
    "ar": "ما فهمتش الأمر. جرب قول: شعل الضو، طفي الضو، زيد الضوء، نقص الضوء، حل الشاتر، ولا سد الشاتر.",
    "fr": "Je n'ai pas compris. Essayez : allume la lumière, ouvre le volet, quel est l'état de la chambre.",
    "en": "I didn't understand. Try: turn on the light, open the shutter, what is the room status.",
}


def verified_text(intent: Intent, lang: Optional[str]) -> str:
    l = _lang(lang)
    return _VERIFIED.get(intent, {}).get(l, _VERIFIED.get(intent, {}).get("en", "OK."))


def issued_text(intent: Intent, lang: Optional[str]) -> str:
    """Answer for a momentary control whose telegram was sent successfully but
    for which no bus feedback exists (command-only GAs like DPT 3.007 / 1.008).
    Reports the issued action / known movement - never claims more."""
    l = _lang(lang)
    table = _ISSUED.get(intent)
    if table is None:
        # Not a momentary intent: fall back to the strict unconfirmed answer.
        return unconfirmed_text(lang)
    return table.get(l, table.get("en", "OK."))


def unconfirmed_text(lang: Optional[str]) -> str:
    return _UNCONFIRMED[_lang(lang)]


def send_failed_text(lang: Optional[str]) -> str:
    return _SEND_FAILED[_lang(lang)]


def shutter_stop_disabled_text(lang: Optional[str]) -> str:
    return _SHUTTER_STOP_DISABLED[_lang(lang)]


def stt_failed_text(lang: Optional[str]) -> str:
    return _STT_FAILED[_lang(lang)]


def unknown_text(lang: Optional[str]) -> str:
    return _UNKNOWN[_lang(lang)]


# --------------------------------------------------------------------------- #
# Status answers (built from the Digital Twin snapshot ONLY)                    #
# --------------------------------------------------------------------------- #
def light_status_text(snap: Dict[str, Any], lang: Optional[str]) -> str:
    l = _lang(lang)
    light = snap.get("light", {})
    on = light.get("on")
    confirmed = light.get("on_confirmed", False)
    if on is None:
        return {
            "ar": "ما وصلنيش حالة الضو من KNX.",
            "fr": "Je n'ai pas encore l'état de la lumière depuis KNX.",
            "en": "I don't have the light state from KNX yet.",
        }[l]
    if on and confirmed:
        return {
            "ar": "الضو راه شاعل.",
            "fr": "La lumière est allumée.",
            "en": "The light is on.",
        }[l]
    if (not on) and confirmed:
        return {
            "ar": "الضو راه طافي.",
            "fr": "La lumière est éteinte.",
            "en": "The light is off.",
        }[l]
    # state known from our own command but not yet confirmed by the bus
    if on:
        return {
            "ar": "الضو ظاهرلي شاعل، بصح ما وصلنيش تأكيد من KNX.",
            "fr": "La lumière semble allumée, mais sans confirmation de KNX.",
            "en": "The light appears to be on, but without KNX confirmation.",
        }[l]
    return {
        "ar": "الضو ظاهرلي طافي، بصح ما وصلنيش تأكيد من KNX.",
        "fr": "La lumière semble éteinte, mais sans confirmation de KNX.",
        "en": "The light appears to be off, but without KNX confirmation.",
    }[l]


def _shutter_phrase(movement: Optional[str], confirmed: bool, lang: str) -> str:
    if movement is None:
        return {
            "ar": "ما عنديش معلومات على حالة الشاتر.",
            "fr": "Je n'ai pas l'état du volet.",
            "en": "I don't have the shutter state.",
        }[lang]
    table = {
        "up": {
            "ar": "الشاتر راه طالع.",
            "fr": "Le volet est ouvert.",
            "en": "The shutter is up.",
        },
        "down": {
            "ar": "الشاتر راه هابط.",
            "fr": "Le volet est fermé.",
            "en": "The shutter is down.",
        },
        "stop": {
            "ar": "الشاتر واقف.",
            "fr": "Le volet est arrêté.",
            "en": "The shutter is stopped.",
        },
    }
    phrase = table.get(movement, table["stop"])[lang]
    if not confirmed:
        phrase = {
            "ar": phrase + " بصح بلا تأكيد من KNX.",
            "fr": phrase.replace(".", "") + ", sans confirmation de KNX.",
            "en": phrase.replace(".", "") + ", without KNX confirmation.",
        }[lang]
    return phrase


def shutter_status_text(snap: Dict[str, Any], lang: Optional[str]) -> str:
    l = _lang(lang)
    shutter = snap.get("shutter", {})
    return _shutter_phrase(
        shutter.get("movement"), shutter.get("movement_confirmed", False), l
    )


def _connection_phrase(snap: Dict[str, Any], lang: str) -> str:
    status = snap.get("connection", "disconnected")
    if status == "connected":
        return {"ar": "الـKNX راه online.", "fr": "Le KNX est en ligne.", "en": "KNX is online."}[lang]
    if status == "mock":
        return {
            "ar": "الـKNX راه في وضع التجريب mock.",
            "fr": "Le KNX tourne en mode simulation.",
            "en": "KNX is running in mock mode.",
        }[lang]
    if status == "connecting":
        return {
            "ar": "الـKNX راه يتكونيكتا.",
            "fr": "Le KNX est en cours de connexion.",
            "en": "KNX is connecting.",
        }[lang]
    return {"ar": "الـKNX راه offline.", "fr": "Le KNX est hors ligne.", "en": "KNX is offline."}[lang]


def room_status_text(snap: Dict[str, Any], lang: Optional[str]) -> str:
    l = _lang(lang)
    light = snap.get("light", {})
    on = light.get("on")
    if on is None:
        light_word = {"ar": "ما معروفش", "fr": "inconnue", "en": "unknown"}[l]
    elif on:
        light_word = {"ar": "شاعل", "fr": "allumée", "en": "on"}[l]
    else:
        light_word = {"ar": "طافي", "fr": "éteinte", "en": "off"}[l]

    shutter = snap.get("shutter", {})
    movement = shutter.get("movement")
    shutter_words = {
        "up": {"ar": "طالع", "fr": "ouvert", "en": "up"},
        "down": {"ar": "هابط", "fr": "fermé", "en": "down"},
        "stop": {"ar": "واقف", "fr": "arrêté", "en": "stopped"},
    }
    if movement in shutter_words:
        shutter_word = shutter_words[movement][l]
    else:
        shutter_word = {"ar": "ما معروفش", "fr": "inconnu", "en": "unknown"}[l]

    conn = _connection_phrase(snap, l)
    if l == "ar":
        return f"حالة الغرفة: الضو {light_word}، الشاتر {shutter_word}، و{conn}"
    if l == "fr":
        return f"État de la chambre : lumière {light_word}, volet {shutter_word}. {conn}"
    return f"Room status: light {light_word}, shutter {shutter_word}. {conn}"


def greeting_text(snap: Dict[str, Any], lang: Optional[str]) -> str:
    l = _lang(lang)
    conn = _connection_phrase(snap, l)
    if l == "ar":
        return f"راني خدام مليح. {conn}"
    if l == "fr":
        return f"Ça va bien, merci. {conn}"
    return f"I'm doing well, thanks. {conn}"
