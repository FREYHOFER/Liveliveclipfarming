"""defaults.toml plus an optional clipfarm.toml. Typos are reported instead of silently ignored."""
import math
from pathlib import Path
import re
import tomllib

from .errors import UsageProblem

DEFAULTS = Path(__file__).with_name("defaults.toml")
FREE_KEYS = {"transcript.corrections"}
CHOICES = {
    ("style", "caption"): ("pop", "balken", "wucht"),
    ("style", "motion"): ("none", "push", "punch"),
    ("style", "layout"): ("crop", "fit"),
}


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def merge(base, own, name, where=""):
    for key, value in own.items():
        path = where + key
        if key not in base:
            raise UsageProblem(f"{name}: unbekannte Einstellung „{path}“.", "Möglich sind hier: " + ", ".join(base))
        old = base[key]
        if path in FREE_KEYS and isinstance(value, dict):
            base[key] = {str(k): str(v) for k, v in value.items()}
        elif isinstance(old, dict) and isinstance(value, dict):
            merge(old, value, name, path + ".")
        elif (number(old) and number(value)) or (not number(old) and type(old) is type(value)
                                                 and not isinstance(old, dict)):
            base[key] = value
        else:
            raise UsageProblem(f"{name}: „{path}“ hat den falschen Typ ({value!r}).", f"Beispiel: {key} = {old!r}")
    return base


def check(cfg, name):
    clip, zone = cfg["clip"], cfg["safe_zone"]
    ideal = clip["ideal_s"]
    problems = [
        (not 0 < clip["min_s"] <= clip["max_s"], "clip.min_s und clip.max_s: es muss 0 < min_s <= max_s gelten"),
        (len(ideal) != 2 or not all(map(number, ideal)) or not 0 < ideal[0] <= ideal[1],
         "clip.ideal_s braucht zwei aufsteigende Zahlen"),
        (int(clip["top"]) < 1, "clip.top muss mindestens 1 sein"),
        (min(zone.values()) < 0 or zone["left"] + zone["right"] > 680 or zone["top"] + zone["bottom"] > 1400,
         "safe_zone lässt zu wenig Platz für Text"),
        (not 0 <= cfg["style"]["focus"] <= 1, "style.focus muss zwischen 0 und 1 liegen"),
        (not re.fullmatch(r"#[0-9a-fA-F]{6}", cfg["style"]["accent"]), "style.accent braucht die Form #RRGGBB"),
    ]
    problems += [(cfg[a][b] not in allowed, f"{a}.{b} muss eines davon sein: {', '.join(allowed)}")
                 for (a, b), allowed in CHOICES.items()]
    for broken, message in problems:
        if broken:
            raise UsageProblem(f"{name}: {message}.")
    return cfg


def load(path=None):
    cfg = tomllib.loads(DEFAULTS.read_text(encoding="utf-8"))
    own = Path(path) if path else Path("clipfarm.toml")
    if path and not own.is_file():
        raise UsageProblem(f"Konfiguration nicht gefunden: {own}")
    if own.is_file():
        try:
            merge(cfg, tomllib.loads(own.read_text(encoding="utf-8-sig")), own.name)
        except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
            raise UsageProblem(f"{own.name} ist nicht lesbar: {error}",
                               "Vorlage mit Erklärungen: clipfarm/defaults.toml") from error
    cfg["learned"] = {"criteria": {}, "styles": {}, "tests": {}}
    return check(cfg, own.name)
