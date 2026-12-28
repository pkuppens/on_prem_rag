"""Check that a corrected transcript keeps the numbers, units and periods of the dictation.

A correction model may fix spelling, but a changed dose or unit looks just as plausible as a right one. Both texts are
reduced to their measurements, in order, with spelling variants of a unit mapped to one form. Any difference means the
correction cannot be trusted.
"""

import re
import unicodedata

# Spelling variants, including the misspellings a correction is expected to repair, mapped to one form.
_VARIANTS = {
    "mg": "mg milligram miligram",
    "g": "g gr gram",
    "kg": "kg kilo kilogram",
    "ug": "ug mcg microgram",
    "ng": "ng nanogram",
    "l": "l liter",
    "dl": "dl deciliter",
    "ml": "ml milliliter mililiter",
    "mol": "mol",
    "mmol": "mmol millimol milimol",
    "umol": "umol micromol",
    "mm": "mm millimeter",
    "cm": "cm centimeter",
    "mmhg": "mmhg",
    "%": "% procent",
    "ie": "ie eenheid eenheden",
    "minute": "min minuut minuten",
    "hour": "uur uren",
    "day": "dag dagen daags daagse dagelijks",
    "week": "week weken wekelijks",
    "month": "maand maanden maandelijks",
    "1": "eenmaal eenmalig",
    "2": "twee tweemaal",
    "3": "drie driemaal",
    "4": "vier viermaal",
    "5": "vijf vijfmaal",
    "6": "zes zesmaal",
    "7": "zeven",
    "8": "acht",
    "9": "negen",
    "10": "tien",
    "half": "half halve",
}
_CANONICAL = {variant: canonical for canonical, variants in _VARIANTS.items() for variant in variants.split()}
_TOKEN = re.compile(r"\d+(?:[.,]\d+)?|%|[a-z]+")


def measurements(text: str) -> list[str]:
    """Return the numbers, units and periods of a text in the order they occur."""
    plain = unicodedata.normalize("NFKD", text.lower().replace("µ", "u").replace("μ", "u"))
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    found = []
    for token in _TOKEN.findall(plain):
        if token[0].isdigit():
            found.append(token.replace(",", "."))
        elif token in _CANONICAL:
            found.append(_CANONICAL[token])
    return found
