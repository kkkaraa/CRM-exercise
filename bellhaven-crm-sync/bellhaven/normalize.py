"""Helpers to compare addresses, names and care types written in different ways."""
import re
from difflib import SequenceMatcher

from .config import CARE_MAP

STREET_WORDS = {
    "street": "st", "avenue": "ave", "road": "rd", "drive": "dr", "lane": "ln",
    "boulevard": "blvd", "court": "ct", "place": "pl", "parkway": "pkwy",
    "pike": "pk", "highway": "hwy", "circle": "cir", "terrace": "ter",
    "north": "n", "south": "s", "east": "e", "west": "w",
    "northwest": "nw", "northeast": "ne", "southwest": "sw", "southeast": "se",
    "saint": "st",
}


def norm_street(s: str) -> str:
    """'1120 West Main Street' -> '1120 w main st'"""
    s = re.sub(r"[.,#]", " ", (s or "").lower())
    words = [STREET_WORDS.get(w, w) for w in s.split()]
    return " ".join(words)


def street_number(s: str) -> str:
    m = re.match(r"\s*(\d+)", s or "")
    return m.group(1) if m else ""


def is_po_box(s: str) -> bool:
    return bool(re.match(r"\s*p\.?\s*o\.?\s*box", (s or "").lower()))


def norm_name(s: str) -> str:
    s = (s or "").lower().replace("&", " and ")
    s = s.replace("centre", "center").replace("healthcare", "health care")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\brehab\b", "rehabilitation", s)
    return " ".join(s.split())


def name_similarity(a: str, b: str) -> float:
    return round(SequenceMatcher(None, norm_name(a), norm_name(b)).ratio(), 2)


def care_types(offerings: list[str]) -> list[str]:
    """Map website care offerings to CRM care_type values."""
    out = []
    for o in offerings:
        mapped = CARE_MAP.get(o.strip().lower(), o.strip())
        if mapped not in out:
            out.append(mapped)
    return out
