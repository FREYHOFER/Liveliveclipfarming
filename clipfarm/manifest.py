"""The export manifest: what was tested, why, with which files, and whether a person has released it."""
from datetime import datetime
import json

from .errors import UsageProblem
from .variants import FIELDS, TESTS, only_difference

SCHEMA = "clipfarm/2"
REVIEW = {
    "faces": "Gesichter und Personen: Ist jede erkennbare Person einverstanden? Auch Kinder, Spiegel und Passanten prüfen.",
    "location": "Standort: Verraten Schilder, Kennzeichen, Adressen, Aussicht oder gesprochene Orte mehr als gewollt?",
    "voices": "Fremde Stimmen: Ist jede hörbare Person einverstanden? Auch Gespräche im Hintergrund prüfen.",
    "music": "Musik: Läuft in der Aufnahme fremde Musik? Musik nur in der App aus der dort freigegebenen Auswahl ergänzen.",
    "screen": "Sichtfenster und Bildschirm: Sind Chats, Namen, Benachrichtigungen, Tabs oder vom Filter übersehene "
              "Personen zu sehen?",
    "wording": "Text: Stimmen Captions und Überschrift mit dem Gesagten überein?",
}


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def open_review():
    return {"status": "open", "by": None, "at": None,
            "items": {key: {"question": q, "answer": None, "note": ""} for key, q in REVIEW.items()}}


def blockers(manifest):
    """Everything that still speaks against posting; empty means released."""
    out = []
    if manifest["transcript"]["synthetic"]:
        out.append("Das Transkript ist erfunden (Mock).")
    if manifest["draft"]:
        out.append("Das ist nur ein Entwurf in halber Auflösung.")
    for key, item in manifest["review"]["items"].items():
        if item["answer"] != "ok":
            out.append(f"{key}: " + (f"Problem: {item['note'] or 'ohne Notiz'}" if item["answer"] else "noch nicht geprüft"))
    return out


def answer(manifest, answers, by):
    """answers = {"faces": ("ok" | "problem", note)}. Only a named person can release a clip."""
    unknown = [k for k in answers if k not in REVIEW]
    if unknown:
        raise UsageProblem(f"Unbekannter Prüfpunkt: {', '.join(unknown)}", "Möglich: " + ", ".join(REVIEW))
    if not (by or "").strip():
        raise UsageProblem("Es fehlt, wer geprüft hat.", "--by <Name> angeben.")
    review = manifest["review"]
    for key, (result, note) in answers.items():
        review["items"][key].update(answer=result, note=note)
    results = [item["answer"] for item in review["items"].values()]
    review.update(by=by.strip(), at=now(), status="problem" if "problem" in results else
                  "ok" if all(r == "ok" for r in results) else "open")
    manifest["release"]["status"] = "blocked" if blockers(manifest) else "released"
    return manifest


def problems(manifest, folder=None):
    """Consistency check of a manifest, e.g. after it was edited by hand. Returns readable findings."""
    try:
        return findings(manifest, folder)
    except (KeyError, TypeError, AttributeError) as error:
        return [f"Das Manifest ist unvollständig oder von Hand beschädigt ({type(error).__name__}: {error})."]


def findings(manifest, folder):
    out = []
    if manifest.get("schema") != SCHEMA:
        return [f"Unbekanntes Format: {manifest.get('schema')}"]
    test, variants = manifest["test"], manifest["variants"]
    if test["variable"] not in TESTS:
        out.append(f"Unbekannter Test: {test['variable']}")
    else:
        try:
            only_difference([v["settings"] | {"id": v["id"]} for v in variants], TESTS[test["variable"]]["field"])
        except UsageProblem as error:
            out.append(str(error))
    if not test["hypothesis"].strip():
        out.append("Die Hypothese fehlt.")
    if len({v["metrics_id"] for v in variants}) != len(variants):
        out.append("Metrik-IDs sind nicht eindeutig.")
    if set(manifest["review"]["items"]) != set(REVIEW):
        out.append("Prüfpunkte der Freigabe sind unvollständig.")
    for v in variants:
        if set(v["settings"]) != set(FIELDS) or not v["length_s"] > 0:
            out.append(f"Variante {v['id']} ist unvollständig.")
        for name in (v["file"], v["cover"]):
            if folder and not (folder / name).is_file():
                out.append(f"Datei fehlt: {name}")
            elif folder and not (folder / name).stat().st_size:
                out.append(f"Datei ist leer: {name}")
        video = folder / v["file"] if folder else None
        if video and "bytes" in v and video.is_file() and video.stat().st_size not in (0, v["bytes"]):
            out.append(f"Datei wurde nach dem Export verändert oder ist unvollständig: {v['file']} "
                       f"({video.stat().st_size} statt {v['bytes']} Bytes)")
    return out


def read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise UsageProblem(f"{path} ist beschädigt: {error}", "Datei löschen und den Schritt wiederholen.") from error


def write_text(path, text):
    """Replace the file in one step, so that an interruption never leaves half a file."""
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)


def write(path, data):
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
