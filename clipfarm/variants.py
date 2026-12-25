"""A/B tests. The rule behind every test: a variant differs from A in exactly one setting."""
from .captions import STYLES
from .errors import UsageProblem
from .scoring import judge, later_entry
from .text import ends_sentence, headline, sentences

METRICS = {"hold3": "Anteil über 3 Sekunden", "watch_s": "durchschnittliche Wiedergabedauer",
           "engagement": "Interaktionen je 1000 Views"}
OPENING = ("question", "hook_phrase", "number", "address", "contrast", "backref")
FIELDS = ("start", "end", "style", "title", "motion", "layout", "focus", "cut_pauses")
MOTIONS, LAYOUTS = ("none", "push", "punch"), ("crop", "fit")
# metrics: the first one that was entered for every variant decides
TESTS = {
    "entry": {"field": "start", "label": "Einstieg", "metrics": ["hold3", "watch_s"],
              "hypothesis": "Wenn der Clip direkt bei „{b}“ einsteigt statt bei „{a}“, bleiben mehr Zuschauer dran, "
                            "weil die stärkste Aussage sofort kommt."},
    "headline": {"field": "title", "label": "Überschrift", "metrics": ["hold3", "watch_s"],
                 "hypothesis": "Mit der Überschrift {b} statt {a} bleiben mehr Zuschauer über die ersten 3 Sekunden, "
                               "weil das Thema auch ohne Ton sofort klar ist."},
    "style": {"field": "style", "label": "Caption-Stil", "metrics": ["watch_s"],
              "hypothesis": "Im Caption-Stil {b} statt {a} steigt die durchschnittliche Wiedergabedauer."},
    "length": {"field": "end", "label": "Länge", "metrics": ["engagement"],
               "hypothesis": "Wenn der Clip nach {b} statt nach {a} endet, gibt es mehr Interaktionen je 1000 Views, "
                             "weil mehr Zuschauer das Ende erreichen."},
    "motion": {"field": "motion", "label": "Kamerabewegung", "metrics": ["watch_s"],
               "hypothesis": "Mit der Bewegung {b} statt {a} steigt die durchschnittliche Wiedergabedauer."},
    "layout": {"field": "layout", "label": "Bildausschnitt", "metrics": ["watch_s"],
               "hypothesis": "Im Ausschnitt {b} statt {a} steigt die durchschnittliche Wiedergabedauer."},
}


def span(said, words, duration):
    """Clip borders with a little air, but never into the neighbouring word."""
    first, last = said[0]["start"], said[-1]["end"]
    before = max((w["end"] for w in words if w["end"] <= first), default=0.0)
    after = min((w["start"] for w in words if w["start"] >= last), default=duration)
    return round(max(first - 0.15, min(before + 0.02, first), 0.0), 3), round(min(last + 0.35, max(after - 0.03, last), duration), 3)


def only_difference(specs, field):
    """Raises unless every variant differs from the control in `field` and in nothing else."""
    control = specs[0]
    for spec in specs[1:]:
        changed = [f for f in FIELDS if spec[f] != control[f]]
        if changed != [field]:
            raise UsageProblem(f"Variante {spec['id']} ändert {', '.join(changed) or 'nichts'} statt nur „{field}“.",
                               "Ein Test vergleicht genau eine Sache, sonst sagt das Ergebnis nichts aus.")
    return specs


def options(test, values, allowed, default, preferred):
    """Values for tests with a fixed set of options, the control first."""
    chosen = values or [default, preferred if preferred != default else next(o for o in allowed if o != default)]
    wrong = [v for v in chosen if v not in allowed]
    if wrong:
        raise UsageProblem(f"--values {', '.join(wrong)} passt nicht zum Test „{test}“.", "Möglich: " + ", ".join(allowed))
    return chosen


def earlier_end(said, minimum):
    """Sentence end closest to 60 % of the length that still leaves `minimum` seconds, or None."""
    start, full, ends, at = said[0]["start"], said[-1]["end"] - said[0]["start"], [], 0
    for part in sentences(said)[:-1]:
        at += len(part)
        length = said[at - 1]["end"] - start
        if ends_sentence(said[at - 1]["word"]) and minimum <= length <= 0.85 * full:
            ends.append((abs(length / full - 0.6), at))
    return said[:min(ends)[1]] if ends else None


def build(said, words, duration, test, cfg, values=None, title=None, style=None, motion=None, layout=None, focus=None,
          cut_pauses=None):
    """Returns the variants as dicts with all FIELDS plus "id", "words" (spoken in it) and "value" (what is tested)."""
    if test not in TESTS:
        raise UsageProblem(f"Unbekannter Test „{test}“.", "Möglich: " + ", ".join(TESTS))
    look, learned = cfg["style"], cfg["learned"]["styles"]
    allowed = list(STYLES)
    favourite = style or (max(allowed, key=lambda s: learned.get(s, 1.0)) if learned else look["caption"])
    if favourite not in allowed:
        raise UsageProblem(f"Unbekannter Caption-Stil „{favourite}“.", "Möglich: " + ", ".join(allowed))
    start, end = span(said, words, duration)
    hook = title or headline(said)
    base = {"start": start, "end": end, "style": favourite, "title": hook if look["title"] or title else None,
            "motion": motion or look["motion"], "layout": layout or look["layout"],
            "focus": look["focus"] if focus is None else focus,
            "cut_pauses": look["cut_pauses"] if cut_pauses is None else cut_pauses}
    shortest = max(3.0, cfg["clip"]["min_s"] / 2)

    if test == "entry":
        later = later_entry(said, cfg, shortest)
        if not later:
            raise UsageProblem("In diesem Clip gibt es keinen späteren Einstieg, der lang genug ist.",
                               "Anderen Test wählen, z. B. --test style.")
        # The headline repeats the opening words, so it would change together with the entry: leave it out.
        rows = [({"title": None}, said), ({"title": None, "start": span(later, words, duration)[0]}, later)]
        shown = [headline(said), headline(later)]
    elif test == "length":
        short = earlier_end(said, shortest)
        if not short:
            raise UsageProblem("In diesem Clip gibt es kein früheres Satzende, das lang genug ist.",
                               "Anderen Test wählen, z. B. --test style.")
        rows = [({}, said), ({"end": span(short, words, duration)[1]}, short)]
        shown = [f"{s[-1]['end'] - s[0]['start']:.0f} s" for _, s in rows]
    elif test == "headline":
        texts = [None if v.strip() == "-" else v.strip() for v in values or ["-", hook]]
        rows = [({"title": t}, said) for t in texts]
        shown = [f"„{t}“" if t else "ohne Überschrift" for t in texts]
    else:
        tried = cfg["learned"]["tests"]
        fresh = min((s for s in allowed if s != favourite), key=lambda s: tried.get(s, 0))
        chosen = {"style": lambda: options(test, values, allowed, favourite, fresh),
                  "motion": lambda: options(test, values, MOTIONS, base["motion"], "punch"),
                  "layout": lambda: options(test, values, LAYOUTS, base["layout"], "fit")}[test]()
        rows, shown = [({test: v}, said) for v in chosen], chosen
    if not 2 <= len(rows) <= 4:
        raise UsageProblem("Ein Test braucht 2 bis 4 Varianten.")
    specs = [base | change | {"id": "ABCD"[i], "words": spoken, "value": shown[i]}
             for i, (change, spoken) in enumerate(rows)]
    return only_difference(specs, TESTS[test]["field"])


def hypothesis(test, specs):
    quote = "„{}“" if test in ("style", "motion", "layout") else "{}"
    return TESTS[test]["hypothesis"].format(a=quote.format(specs[0]["value"]),
                                            b=quote.format(" / ".join(s["value"] for s in specs[1:])))


def opening_criteria(spec, cfg):
    """Only what the first seconds decide: an entry test must not credit the length that changed along with it."""
    return {key: found for key, (found, _) in judge(spec["words"], cfg).items() if key in OPENING}
