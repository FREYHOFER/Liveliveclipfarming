"""The two steps behind the CLI: analyze (recording -> candidates) and export (candidate -> A/B variants + manifest).

schnitt/<project>/            one folder per recording, named after file name and content
    aufnahme.json             what was found out about the file
    transcript.json/.srt      words with times; corrections go into the .srt
    kandidaten.json/.md       suggestions with score breakdown
    c01-style/                one A/B test: MP4s, cover images, manifest.json, posting.md
    c01-style.teil/           an export in progress; only a complete one gets the name without .teil
daten/                        numbers and learned weights, independent of the large folders above
"""
from datetime import datetime
import os
from pathlib import Path
import re
import shutil

from . import manifest, media, metrics, posting, render, scoring, transcripts, variants
from .errors import InputProblem, NoAudio, NoSpeech, RenderFailed, UsageProblem
from .posting import german
from .text import apply_edits, capital, clean, decode, parse_cues, sentences, slug, snap, text_of, to_srt

LONGEST_PATH = 259 if os.name == "nt" else 4000
UNFINISHED = (".teil", ".alt")  # folders of an export in progress or being replaced
MADE_HERE = re.compile(r"_[A-D]-[a-z0-9-]+(_cover\.jpg|\.mp4)$|^manifest\.json(\.tmp)?$|^posting\.md$")

def minutes(seconds):
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}".replace(".", ",")


def analyze(source, out, cfg, kind="auto", transcript=None, download=False, redo=False, say=print):
    """Returns the project folder. An existing transcript is reused, so changed settings only cost seconds."""
    source = media.check_file(source).resolve()
    info = media.probe(source)
    mark = media.fingerprint(source)
    # The same recording under a new file name keeps its project.
    project = next(iter(sorted(out.glob(f"*-{mark[:6]}"))), out / f"{slug(source.stem)}-{mark[:6]}")
    if (project / "transcript.json").is_file() and not (redo or transcript or kind != "auto"):
        say("  Transkript vorhanden, bewerte neu.")
        found_at(project, source)
        rescore(project, cfg)
        return project

    shortest = cfg["clip"]["min_recording_s"]
    if info["duration"] is not None and info["duration"] < shortest:
        raise InputProblem(f"Aufnahme ist zu kurz: {german(info['duration'])} s, nötig sind {german(shortest)} s.")
    if not info["audio"]:
        raise NoAudio("Die Aufnahme hat keine Tonspur.", "Mikrofon in der Aufnahme-App einschalten "
                      "(Sichtfenster: Mikrofonton vor dem Kamerastart aktivieren).")
    project.mkdir(parents=True, exist_ok=True)
    wav, partial = project / "ton.wav", project / "transcript.teil.json"
    try:
        sound = media.extract_audio(source, wav)
        warnings = []
        duration = info["duration"] or sound["duration"]
        if info["duration"] and sound["duration"] < 0.9 * info["duration"]:
            warnings.append(f"Der Ton endet nach {german(sound['duration'])} von {german(info['duration'])} s, "
                            "der Rest wird nicht benutzt.")
            duration = sound["duration"]
        if duration < shortest:
            raise InputProblem(f"Aufnahme ist zu kurz: {german(duration)} s, nötig sind {german(shortest)} s.")
        light = media.brightness(source, duration / 2)
        if light is None:
            raise InputProblem("Das Bild lässt sich nicht lesen.", "Aufnahme erneut übertragen oder neu exportieren.")
        if light < 6:
            warnings.append("Das Bild ist in der Mitte der Aufnahme schwarz.")
        if info["gps"]:
            warnings.append("Die Aufnahme enthält GPS-Daten. Die Exporte enthalten sie nicht, das Original schon.")
        if info["tracks"] > 1:
            warnings.append(f"Die Aufnahme hat {info['tracks']} Tonspuren, benutzt wird nur die erste.")
        if info["hdr"]:
            warnings.append("HDR-Aufnahme: Farben werden umgerechnet, der Export dauert länger.")
        settings = cfg["transcript"]
        adapter = transcripts.choose(source, kind, transcript, model=settings["model"], threads=settings["threads"],
                                     vocabulary=settings["vocabulary"], download=download, progress=partial, say=say)
        result = adapter.transcribe(sound, settings["language"] or None)
    finally:
        wav.unlink(missing_ok=True)
    words = clean(snap(result["words"], sound["silences"]), duration, settings["corrections"])
    words, invented = transcripts.drop_invented(words)
    warnings += [f"Vermutlich von Whisper erfunden und entfernt: „{s}“" for s in invented]
    if len(words) < 3:
        raise NoSpeech("Keine Sprache erkannt." if not words else f"Nur {len(words)} Wörter erkannt, das reicht nicht.",
                       "Ist die Stimme laut genug? Sprache mit --language festlegen oder ein größeres Modell wählen.")
    keep_edits(project)
    srt = project / "transcript.srt"
    srt.unlink(missing_ok=True)  # an interruption must not leave old text next to new words, it would count as edits
    manifest.write(project / "aufnahme.json", {
        "name": source.name, "path": str(source), "fingerprint": mark, "duration": round(duration, 3), "info": info,
        "recorded": datetime.fromtimestamp(source.stat().st_mtime).date().isoformat(),
        "mean_db": sound["mean_db"], "max_db": sound["max_db"], "silences": sound["silences"], "warnings": warnings})
    manifest.write(project / "transcript.json", result | {"words": words})
    manifest.write_text(srt, to_srt(words))
    partial.unlink(missing_ok=True)
    rescore(project, cfg)
    return project


def found_at(project, source):
    """A recording that was moved or renamed is exported from its new place."""
    recording = manifest.read(project / "aufnahme.json")
    if recording["path"] != str(source):
        manifest.write(project / "aufnahme.json", recording | {"name": source.name, "path": str(source)})


def keep_edits(project):
    """A new transcription must not silently delete corrections made by hand."""
    srt, old = project / "transcript.srt", project / "transcript.json"
    if srt.is_file() and old.is_file() and decode(srt.read_bytes()).replace("\r\n", "\n") != to_srt(manifest.read(old)["words"]):
        srt.replace(project / f"transcript.alt-{datetime.now():%Y%m%d-%H%M%S}.srt")


def load(project):
    """(recording, transcript) with corrections from transcript.srt applied."""
    for name in ("aufnahme.json", "transcript.json"):
        if not (project / name).is_file():
            raise UsageProblem(f"{project} ist keine fertige Analyse.", "Zuerst: python -m clipfarm analyze <Video>")
    transcript, srt = manifest.read(project / "transcript.json"), project / "transcript.srt"
    transcript["corrected"] = False
    if srt.is_file():
        text = decode(srt.read_bytes())
        if text.replace("\r\n", "\n") != to_srt(transcript["words"]):
            transcript.update(words=apply_edits(transcript["words"], parse_cues(text)), corrected=True)
    return manifest.read(project / "aufnahme.json"), transcript


def rescore(project, cfg):
    """Score again with the current settings, corrections and learned weights."""
    recording, transcript = load(project)
    found = scoring.candidates(transcript["words"], cfg)
    manifest.write(project / "kandidaten.json", {"transcript": transcript["provider"], "candidates": found})
    (project / "kandidaten.md").write_text(overview(project.name, recording, transcript, found), encoding="utf-8")
    return found


def overview(name, recording, transcript, found):
    lines = [f"# Vorschläge für {recording['name']}", "",
             f"Projekt `{name}` · {minutes(recording['duration'])} min · Transkript: {transcript['provider']}"
             + (" **(erfunden, nur Probe)**" if transcript["synthetic"] else "")
             + (" · Korrekturen übernommen" if transcript["corrected"] else ""), ""]
    lines += [f"- Achtung: {w}" for w in recording["warnings"]] + ([""] if recording["warnings"] else [])
    for c in found:
        lines += [f"## {c['number']}. {c['hook']}", "",
                  f"{minutes(c['start'])} bis {minutes(c['end'])} · {german(c['length_s'])} s · "
                  f"**{german(c['score'])} von {german(c['max_score'])} Punkten**", "", f"> {c['text']}", "",
                  f"Warum: {c['reason']}", ""]
    doubtful = transcripts.unsure(transcript["words"])
    if doubtful:
        lines += ["## Unsicher erkannte Wörter", "", ", ".join(doubtful[:40]), "",
                  "Korrigieren: `transcript.srt` in diesem Ordner im Editor ändern und speichern, dann exportieren.", ""]
    lines += ["Die Punkte sind eine nachvollziehbare Heuristik, keine Vorhersage. Gewichte: `clipfarm.toml`.", ""]
    return "\n".join(lines)


def projects(out):
    return sorted((p.parent for p in out.glob("*/kandidaten.json")), key=lambda p: (p / "kandidaten.json").stat().st_mtime)


def find(folders, wanted, what):
    """None = newest, otherwise a unique beginning of the name."""
    if not folders:
        raise UsageProblem(f"Noch kein {what} vorhanden.", "Zuerst: python -m clipfarm analyze <Video>")
    if not wanted:
        return folders[-1]
    exact = [f for f in folders if f[0] == wanted]
    hits = exact or [f for f in folders if f[0].startswith(wanted)]
    if len(hits) != 1:
        raise UsageProblem(f"„{wanted}“ passt auf {len(hits)} Einträge ({what}).",
                           "Vorhanden: " + ", ".join(f[0] for f in folders[-8:]))
    return hits[0]


def find_project(out, wanted=None):
    return find([(p.name, p) for p in projects(out)], wanted, "Projekt")[1]


def experiment_manifests(out):
    """Finished exports only, oldest first."""
    found = (p for p in out.glob("*/*/manifest.json") if p.parent.suffix not in UNFINISHED)
    return sorted(found, key=lambda p: p.stat().st_mtime)


def find_experiment(out, wanted=None):
    found = experiment_manifests(out)
    return find([(f"{p.parent.parent.name}-{p.parent.name}", p) for p in found], wanted, "Export")[1]


def choose_words(project, words, duration, cfg, pick, span):
    """Returns (label, words, scored candidate) for a suggestion or for a range chosen by hand."""
    if span:
        a, b = span
        said = [w for w in words if a <= (w["start"] + w["end"]) / 2 <= b]
        if not 0 <= a < b <= duration + 0.5 or not said:
            raise UsageProblem(f"Zwischen {minutes(a)} und {minutes(b)} wird nichts gesagt.",
                               f"Die Aufnahme ist {minutes(duration)} min lang.")
        return f"m{round(a):04}-{round(b):04}", said, scoring.describe(said, cfg, 0)
    found = manifest.read(project / "kandidaten.json")["candidates"]
    chosen = next((c for c in found if c["number"] == pick), None)
    if not chosen:
        raise UsageProblem(f"Vorschlag {pick} gibt es nicht.", f"Möglich: 1 bis {len(found)}")
    said = [w for w in words if chosen["start"] - 0.01 <= (w["start"] + w["end"]) / 2 <= chosen["end"] + 0.01]
    if not said:
        raise UsageProblem(f"Vorschlag {pick} enthält nach den Korrekturen keinen Text mehr.",
                           "Neu bewerten: python -m clipfarm candidates")
    return f"c{pick:02}", said, scoring.describe(said, cfg, pick)


def side_effects(specs, plans):
    """What changes along with the tested setting, stated openly instead of hidden."""
    a, out = plans[0]["length"], []
    for spec, plan in zip(specs[1:], plans[1:]):
        if abs(plan["length"] - a) > 0.1:
            out.append(f"Variante {spec['id']} dauert {german(plan['length'])} s statt {german(a)} s.")
    return out


def short_value(test, spec):
    if test == "entry":
        return "original" if spec["id"] == "A" else "spaeter"
    return slug(str(spec["value"]), 18) if spec["title"] or test != "headline" else "ohne"


def target_folder(project, label, test, settings, data, redo):
    """A repeated command is reported, a different test of the same clip gets its own folder."""
    for n in range(1, 100):
        folder = project / (f"{label}-{test}" + (f"-{n}" if n > 1 else ""))
        done = folder / "manifest.json"
        if not done.is_file():
            return folder
        if [v["settings"] for v in manifest.read(done)["variants"]] == settings:
            if not redo:
                raise UsageProblem(f"Dieser Test ist schon exportiert: {folder}", "Mit --redo neu exportieren.")
            name = f"{project.name}-{folder.name}"
            if any(r["metrics_id"].rpartition("-")[0] == name for r in metrics.rows(data)):
                raise UsageProblem(f"Für {name} sind schon Zahlen eingetragen, die Dateien bleiben unverändert.")
            return folder  # the old package stays untouched until the new one is complete
    raise UsageProblem("Zu viele Tests für diesen Clip.")


def export(project, cfg, data, pick=1, span=None, test="style", hypothesis=None, draft=False, dry_run=False, redo=False,
           register=None, say=print, **choices):
    """Render one A/B test. Returns the manifest path, or the unsaved manifest for a dry run."""
    recording, transcript = load(project)
    words, duration = transcript["words"], recording["duration"]
    label, said, scored = choose_words(project, words, duration, cfg, pick, span)
    specs = variants.build(said, words, duration, test, cfg, **choices)
    plans = [render.plan(spec, recording["silences"], cfg) for spec in specs]
    settings = [{f: spec[f] for f in variants.FIELDS} for spec in specs]
    folder = project / f"{label}-{test}" if dry_run else target_folder(project, label, test, settings, data, redo)
    name = f"{project.name}-{folder.name}"
    stem = f"{recording['recorded']}_{project.name}_{folder.name}"
    entries = []
    for spec, plan, setting in zip(specs, plans, settings):
        file = f"{stem}_{spec['id']}-{short_value(test, spec)}"
        entries.append({
            "id": spec["id"], "metrics_id": f"{name}-{spec['id']}", "control": spec["id"] == "A", "value": spec["value"],
            "hook": capital(text_of(sentences(spec["words"])[0])), "caption_style": spec["style"], "headline": spec["title"],
            "length_s": plan["length"], "pauses_removed_s": plan["removed"], "file": f"{file}.mp4",
            "cover": f"{file}_cover.jpg", "cover_at_s": 0.0, "settings": setting,
            "opening": variants.opening_criteria(spec, cfg), "checks": {}})
    result = {
        "schema": manifest.SCHEMA, "experiment": name, "created": manifest.now(), "draft": draft,
        "source": {"name": recording["name"], "fingerprint": recording["fingerprint"], "duration_s": duration,
                   "start_s": min(s["start"] for s in specs), "end_s": max(s["end"] for s in specs)},
        "transcript": {"provider": transcript["provider"], "synthetic": transcript["synthetic"],
                       "corrected": transcript["corrected"], "text": text_of(said), "unsure": transcripts.unsure(said)},
        "candidate": {k: scored[k] for k in ("number", "score", "max_score", "reason", "criteria")},
        "test": {"variable": test, "hypothesis": hypothesis or variants.hypothesis(test, specs),
                 "metrics": variants.TESTS[test]["metrics"],
                 "decision": {k: cfg["decision"][k] for k in ("min_views", "min_lift", "max_hours_apart")}},
        "side_effects": side_effects(specs, plans), "variants": entries,
        "post": {"caption": posting.caption_draft([text_of(s) for s in sentences(said)]),
                 "hashtags": ["#[THEMA]", "#[NISCHE]", "#[FORMAT]"]},
        "review": manifest.open_review(),
        "release": {"status": "blocked", "note": "Gepostet wird nur von Hand. Dieses Programm veröffentlicht nichts."}}
    findings = manifest.problems(result)
    if findings:
        raise UsageProblem("Der Test ist nicht schlüssig: " + " ".join(findings))
    work = folder.with_name(folder.name + ".teil")
    longest = max(len(str((work / e["cover"]).resolve())) for e in entries)
    if longest > LONGEST_PATH:  # FFmpeg would only say "No such file or directory", after minutes of rendering
        raise UsageProblem(f"Der Speicherpfad ist zu lang: {longest} Zeichen, erlaubt sind {LONGEST_PATH}.",
                           "Den ganzen Ordner an einen kürzeren Ort verschieben, z. B. C:\\clipfarm, dann analyze wiederholen.")
    if dry_run:
        return result

    source = Path(recording["path"])
    if not source.is_file():
        raise InputProblem(f"Die Originalaufnahme liegt nicht mehr unter {source}.",
                           "Datei zurücklegen oder analyze mit dem neuen Ort starten.")
    if media.fingerprint(source) != recording["fingerprint"]:
        raise InputProblem(f"{source.name} wurde seit der Analyse verändert.", "Neu starten mit: analyze <Video>")
    if work.exists():  # an interrupted run: start this export again from the beginning
        shutil.rmtree(work)
    work.mkdir(parents=True)
    for spec, plan, entry in zip(specs, plans, entries):
        say(f"  {spec['id']}: {entry['value']} ({german(plan['length'])} s) ...")
        entry["checks"] = render.render(source, work / entry["file"], plan, spec, recording["info"], cfg, draft)
        entry["cover_at_s"] = render.cover(work / entry["file"], work / entry["cover"], plan["length"])
        entry["bytes"] = (work / entry["file"]).stat().st_size
    save(work / "manifest.json", result)
    publish(work, folder)
    if register if register is not None else not (draft or transcript["synthetic"]):
        metrics.register(data, result)
    return folder / "manifest.json"


def publish(work, folder):
    """Swap the complete package in with renames, so that no half package is ever visible under its real name."""
    old = folder.with_name(folder.name + ".alt")
    try:
        if old.exists():
            shutil.rmtree(old)
        if folder.exists():
            folder.rename(old)
        work.rename(folder)
    except OSError as error:
        if old.exists() and not folder.exists():
            old.rename(folder)
        raise RenderFailed(f"Der Ordner {folder} lässt sich nicht ersetzen.",
                           "Player und Explorer-Vorschau schließen, dann den Befehl wiederholen.") from error
    if old.exists():
        for extra in old.iterdir():  # notes or pictures added by hand move along
            if not MADE_HERE.search(extra.name) and not (folder / extra.name).exists():
                extra.rename(folder / extra.name)
        shutil.rmtree(old, ignore_errors=True)


def save(path, data):
    """posting.md is always derived from the manifest, so the two cannot contradict each other."""
    manifest.write_text(path.parent / "posting.md", posting.package(data))
    manifest.write(path, data)
