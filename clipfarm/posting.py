"""posting.md: everything needed to post by hand. This program has no code that could publish anything."""
from . import typed
from .manifest import blockers
from .variants import TESTS

METRICS = {"hold3": "Anteil über 3 Sekunden", "watch_s": "durchschnittliche Wiedergabedauer",
           "engagement": "Interaktionen je 1000 Views"}


def german(number, digits=1):
    return f"{number:.{digits}f}".replace(".", ",")


def caption_draft(sentences, limit=180):
    """Hook plus what follows, as spoken. The placeholders force a human decision."""
    hook, rest = sentences[0], ""
    for sentence in sentences[1:]:
        if len(rest) + len(sentence) > limit:
            break
        rest = f"{rest} {sentence}".strip()
    return "\n\n".join(filter(None, [hook, rest, "[FRAGE AN DIE ZUSCHAUER]"]))


def package(m):
    """Markdown text for one experiment, built only from its manifest."""
    open_points, test, rule = blockers(m), m["test"], m["test"]["decision"]
    released = f"**FREIGEGEBEN** von {m['review']['by']} am {(m['review']['at'] or '')[:10]}. Posten musst du selbst."
    lines = [
        f"# Posting-Paket {m['experiment']}", "",
        released if not open_points else "**NICHT FREIGEGEBEN.** Noch offen:", "",
        *[f"- {p}" for p in open_points], *([""] if open_points else []),
        "## Was getestet wird", "",
        f"- Einziger Unterschied: **{TESTS[test['variable']]['label']}**",
        f"- Hypothese: {test['hypothesis']}",
        f"- Entscheidung: {' oder '.join(METRICS[x] for x in test['metrics'])}, ab {rule['min_views']} Views je Variante "
        f"und mindestens {german(rule['min_lift'] * 100, 0)} % Vorsprung",
        *[f"- Unvermeidbare Nebenwirkung: {s}" for s in m["side_effects"]], "",
        "## Dateien", "", "| Variante | Datei | Wert | Länge | Titelbild |", "| --- | --- | --- | --- | --- |",
        *[f"| {v['id']}{' (Kontrolle)' if v['control'] else ''} | `{v['file']}` | {v['value']} | {german(v['length_s'])} s "
          f"| `{v['cover']}` (bei {german(v['cover_at_s'])} s) |" for v in m["variants"]], "",
        "## Text zum Post (Entwurf)", "", "Für alle Varianten denselben Text verwenden, sonst testest du zwei Dinge.", "",
        *[f"> {line}".rstrip() for line in m["post"]["caption"].splitlines()], ">",
        f"> {' '.join(m['post']['hashtags'])}", "",
        "Den Ort nur nennen, wenn er öffentlich sein darf.", "",
    ]
    if m["transcript"]["unsure"]:
        lines += ["## Unsicher erkannte Wörter", "", "Captions an diesen Stellen der Aufnahme prüfen: "
                  + ", ".join(m["transcript"]["unsure"]), ""]
    lines += [
        "## Checkliste", "",
        *[f"- [{'x' if i['answer'] == 'ok' else ' '}] {i['question']}" for i in m["review"]["items"].values()],
        "- [ ] Alle Varianten einmal ganz mit Ton angesehen",
        "- [ ] Titelbild gewählt, Text in der App nicht von Knöpfen verdeckt",
        "- [ ] Varianten am selben Tag, mit gleichem Text und ohne zusätzliche Musik oder mit derselben Musik posten",
        "- [ ] Trial Reel: automatisches Teilen mit allen Followern ausgeschaltet, falls du selbst entscheiden willst", "",
        "## Zahlen eintragen (nach 24 und 72 Stunden)", "",
        *[f"    python -m clipfarm metrics add {v['metrics_id']} --platform instagram --hours 72 --views 0 --watch 0 "
          "--likes 0 --shares 0 --follows 0" for v in m["variants"]], "",
        "`--watch` ist die durchschnittliche Wiedergabedauer in Sekunden, nicht die gesamte.", "",
    ]
    return typed("\n".join(lines))
