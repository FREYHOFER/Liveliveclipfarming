"""Hook scoring without a black box: points = value (0..1) x weight x learned factor, for every single criterion."""
import re

from .errors import NoCandidates
from .text import best_apart, ends_sentence, headline, norm, sentences, text_of, trim_filler, windows

LABELS = {
    "question": "Öffnet mit einer Frage",
    "hook_phrase": "Hook-Wort ganz vorn",
    "number": "Zahl ganz vorn",
    "address": "Spricht Zuschauer direkt an",
    "contrast": "Gegensatz oder Überraschung",
    "topic": "Bevorzugtes Thema",
    "complete": "Endet auf vollständigem Satz",
    "pace": "Sprechtempo",
    "length": "Länge im Zielbereich",
    "backref": "Beginnt mit unklarem Rückbezug",
    "filler": "Füllwort-Anlauf abgeschnitten",
    "avoid": "Enthält unerwünschtes Wort",
}
NUMBERS = [r"\d+", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf", "zwölf",
           r"\w*hundert\w*", r"\w*tausend\w*", r"million\w*", "prozent", "hälfte", "doppelt"]
ADDRESS = ["du", "dich", "dir", r"dein\w*", "ihr", "euch", "euer", "eure", r"euren?\b", "you", "your"]
CONTRAST = ["aber", "sondern", "statt", "trotzdem", "obwohl", "dabei", "stattdessen", "falsch", "anders",
            r"überrasch\w*", "plötzlich", "but", "instead"]
BACKREF = {"das", "dies", "diese", "dieser", "dieses", "es", "er", "sie", "dann", "deshalb", "deswegen", "darum",
           "dadurch", "dabei", "dazu", "damit", "daher", "davon", "außerdem", "aber", "denn", "weil", "sondern",
           "oder", "dort", "da", "it", "that", "then", "because", "but"}


def first_match(text, patterns):
    for pattern in patterns:
        hit = re.search(rf"(?<!\w)(?:{pattern})(?!\w)", text)
        if hit:
            return hit[0]
    return ""


def phrases(entries):
    """Settings are plain words; only a trailing * has a meaning."""
    return [re.escape(" ".join(e.lower().split())).replace(r"\*", r"\w*") for e in entries]


def plain(words):
    return " ".join(filter(None, (norm(w["word"]) for w in words)))


def judge(words, cfg, filler_cut=False):
    """{criterion: (value 0..1, evidence)}"""
    clip, likes = cfg["clip"], cfg["preferences"]
    start = words[0]["start"]
    length = max(words[-1]["end"] - start, 0.1)
    opening = text_of(sentences(words)[0])
    early = plain([w for w in words if w["start"] - start < clip["hook_window_s"]])
    everything = plain(words)
    hook = first_match(early, phrases(likes["hook_phrases"]))
    figure, you, twist = (first_match(early, p) for p in (NUMBERS, ADDRESS, CONTRAST))
    topic = first_match(everything, phrases(likes["topics"]))
    avoid = first_match(everything, phrases(likes["avoid"]))
    low, high = clip["ideal_s"]
    fits = 1 - max((low - length) / max(low - clip["min_s"], 0.1), (length - high) / max(clip["max_s"] - high, 0.1), 0)
    rate = len(words) / length
    question = opening.rstrip("\"'“”«»)").endswith("?") and len(opening.split()) > 2  # not "Okay?"
    first = norm(words[0]["word"])
    lost = first in BACKREF and not hook and not question
    return {
        "question": (float(question), f"„{opening}“" if question else ""),
        "hook_phrase": (float(bool(hook)), f"„{hook}“" if hook else ""),
        "number": (float(bool(figure)), f"„{figure}“" if figure else ""),
        "address": (float(bool(you)), f"„{you}“" if you else ""),
        "contrast": (float(bool(twist)), f"„{twist}“" if twist else ""),
        "topic": (float(bool(topic)), f"„{topic}“" if topic else ""),
        "complete": (float(ends_sentence(words[-1]["word"])), ""),
        "pace": (min(1.0, max(0.0, (rate - 1.2) / 1.4)), f"{rate:.1f} Wörter/s".replace(".", ",")),
        "length": (max(0.0, fits), f"{length:.1f} s".replace(".", ",")),
        "backref": (float(lost), f"„{words[0]['word']}“" if lost else ""),
        "filler": (float(filler_cut), ""),
        "avoid": (float(bool(avoid)), f"„{avoid}“" if avoid else ""),
    }


def score(words, cfg, filler_cut=False):
    """Returns (points, best possible points, one row per criterion). A heuristic, not a performance forecast."""
    learned = cfg.get("learned", {}).get("criteria", {})
    rows = []
    for key, (value, evidence) in judge(words, cfg, filler_cut).items():
        weight, factor = cfg["weights"][key], learned.get(key, 1.0)
        rows.append({"id": key, "label": LABELS[key], "value": round(value, 2), "weight": weight,
                     "factor": round(factor, 3), "points": round(value * weight * factor, 2), "evidence": evidence})
    best = sum(r["weight"] * r["factor"] for r in rows
               if r["weight"] > 0 and (r["id"] != "topic" or cfg["preferences"]["topics"]))
    return round(sum(r["points"] for r in rows), 2), round(best, 2), rows


def explain(rows):
    """Largest contributions first: "+3,0 Öffnet mit einer Frage („Warum ...?“)"."""
    hits = sorted((r for r in rows if r["points"]), key=lambda r: -abs(r["points"]))
    return " · ".join(f"{r['points']:+.1f} ".replace(".", ",") + r["label"] + (f" ({r['evidence']})" if r["evidence"] else "")
                      for r in hits)


def describe(words, cfg, number, filler_cut=False):
    points, best, rows = score(words, cfg, filler_cut)
    return {"number": number, "start": words[0]["start"], "end": words[-1]["end"],
            "length_s": round(words[-1]["end"] - words[0]["start"], 2), "score": points, "max_score": best,
            "hook": headline(words), "text": text_of(words), "reason": explain(rows), "criteria": rows}


def candidates(words, cfg):
    """The best passages that do not overlap, each with its full score breakdown."""
    clip, never = cfg["clip"], phrases(cfg["preferences"]["exclude"])
    found, excluded = [], 0
    for window, cut in windows(words, clip["min_s"], clip["max_s"]):
        if first_match(plain(window), never):
            excluded += 1
        else:
            found.append((score(window, cfg, cut)[0], window, cut))
    if not found:
        if excluded:
            raise NoCandidates(f"Alle {excluded} möglichen Stellen enthalten ausgeschlossene Wörter.",
                               "preferences.exclude in clipfarm.toml prüfen.")
        raise NoCandidates(
            f"Keine zusammenhängende Aussage zwischen {clip['min_s']:g} und {clip['max_s']:g} Sekunden gefunden.",
            "Mit --min 5 erneut versuchen oder die Stelle selbst wählen: export --from 0:12 --to 0:25")
    return [describe(window, cfg, number, cut)
            for number, (_, window, cut) in enumerate(best_apart(found, int(clip["top"])), 1)]


def later_entry(words, cfg, minimum):
    """Strongest later sentence start that still leaves `minimum` seconds, or None."""
    best, offset = None, 0
    for part in sentences(words)[:-1]:
        offset += len(part)
        rest = trim_filler(words[offset:])
        if rest[-1]["end"] - rest[0]["start"] >= minimum:
            points = score(rest, cfg)[0]
            if best is None or points > best[0]:
                best = (points, rest)
    return best and best[1]
