"""Aufnahme -> Analyse -> Vorschläge -> A/B-Clips -> Freigabe -> Zahlen. Alles lokal, nichts wird veröffentlicht."""
import argparse
import os
from pathlib import Path
import shutil
import sys
import time
import traceback

from . import __version__, check, config, demo, manifest, media, metrics, pipeline, transcripts, typed, variants
from .errors import ClipError, InputProblem, NotReleased, ToolMissing, TranscriberMissing, UsageProblem
from .posting import german


def seconds(text):
    """12.5, 0:12 or 1:02:03"""
    try:
        value = 0.0
        for part in text.replace(",", ".").split(":"):
            value = value * 60 + float(part)
        return value
    except ValueError:
        raise argparse.ArgumentTypeError(f"„{text}“ ist keine Zeit (Beispiel: 0:12 oder 12.5)") from None


def parser():
    main = argparse.ArgumentParser(prog="python -m clipfarm", description=__doc__)
    main.add_argument("--version", action="version", version=__version__)
    main.add_argument("--out", type=Path, default=Path("schnitt"), help="Ordner für Ergebnisse (Standard: schnitt)")
    main.add_argument("--data", type=Path, default=Path("daten"), help="Ordner für Zahlen (Standard: daten)")
    main.add_argument("--config", type=Path, help="andere Einstellungsdatei statt clipfarm.toml")
    main.add_argument("--no-learned", action="store_true", help="gelernte Gewichte ignorieren")
    sub = main.add_subparsers(dest="command", required=True, metavar="BEFEHL")

    sub.add_parser("doctor", help="prüft FFmpeg, Whisper, Modell, Speicher").set_defaults(run=doctor)
    p = sub.add_parser("demo", help="kompletter Probelauf mit künstlichem Material, ohne Whisper")
    p.add_argument("--no-render", action="store_true", help="nur planen, kein Video erzeugen")
    p.set_defaults(run=lambda a, c: demo.run(a.out, c, not a.no_render))

    p = sub.add_parser("analyze", help="Aufnahme oder Ordner auswerten und Clips vorschlagen")
    p.add_argument("source", type=Path, nargs="?", default=Path("inbox"), help="Video oder Ordner (Standard: inbox)")
    p.add_argument("--transcript", type=Path, help="fertiges Transkript (.srt, .vtt, .json) statt Whisper")
    p.add_argument("--transcriber", choices=("auto", "whisper", "mock"), default="auto",
                   help="mock = erfundener Text, nur für Proben")
    p.add_argument("--model", help="Whisper-Modell, z. B. tiny, small, medium")
    p.add_argument("--language", help="Sprache, z. B. de; auto = erkennen")
    p.add_argument("--download-model", action="store_true", help="fehlendes Modell einmalig herunterladen")
    p.add_argument("--min", type=float, dest="minimum", help="kürzester Vorschlag in Sekunden")
    p.add_argument("--max", type=float, dest="maximum", help="längster Vorschlag in Sekunden")
    p.add_argument("--top", type=int, help="Anzahl Vorschläge")
    p.add_argument("--redo", action="store_true", help="neu transkribieren")
    p.set_defaults(run=analyze)

    p = sub.add_parser("candidates", help="Vorschläge mit aktuellen Einstellungen neu bewerten und zeigen")
    p.add_argument("project", nargs="?", help="Anfang des Projektnamens (Standard: neuestes)")
    p.set_defaults(run=candidates)

    p = sub.add_parser("export", help="einen Vorschlag als A/B-Test exportieren")
    p.add_argument("project", nargs="?", help="Anfang des Projektnamens (Standard: neuestes)")
    p.add_argument("--pick", type=int, default=1, help="Nummer des Vorschlags (Standard: 1)")
    p.add_argument("--from", type=seconds, dest="begin", help="eigene Stelle statt Vorschlag, z. B. 0:12")
    p.add_argument("--to", type=seconds, dest="end")
    p.add_argument("--test", choices=list(variants.TESTS), default="style", help="was sich unterscheidet (Standard: style)")
    p.add_argument("--values", nargs="+", metavar="WERT",
                   help="Werte der Varianten, A zuerst (Beispiel: pop wucht; bei headline: - \"Mein Text\", - = keine)")
    p.add_argument("--title", help="eigene Überschrift für alle Varianten")
    p.add_argument("--hypothesis", help="eigene Hypothese")
    p.add_argument("--style", help="Caption-Stil für alle Varianten: pop, balken, wucht")
    p.add_argument("--motion", choices=variants.MOTIONS, help="Kamerabewegung für alle Varianten")
    p.add_argument("--layout", choices=variants.LAYOUTS, help="crop = Zuschnitt, fit = ganzes Bild (gut für Bildschirme)")
    p.add_argument("--focus", type=float, help="Zuschnitt von 0 (links) bis 1 (rechts)")
    p.add_argument("--keep-pauses", action="store_true", help="Sprechpausen nicht herausschneiden")
    p.add_argument("--draft", action="store_true", help="schneller Entwurf in halber Auflösung")
    p.add_argument("--dry-run", action="store_true", help="nur zeigen, was entstehen würde")
    p.add_argument("--redo", action="store_true", help="vorhandenen Export ersetzen")
    p.set_defaults(run=export)

    p = sub.add_parser("review", help="Datenschutz und Rechte von Hand prüfen und freigeben")
    p.add_argument("experiment", nargs="?", help="Anfang des Namens (Standard: neuester Export)")
    p.add_argument("--ok", default="", help="geprüfte Punkte, z. B. faces,music oder all")
    p.add_argument("--problem", action="append", default=[], metavar="PUNKT=NOTIZ")
    p.add_argument("--by", help="wer geprüft hat")
    p.set_defaults(run=review)

    p = sub.add_parser("check", help="Posting-Paket prüfen: Varianten, Captions, Dauer, Format, Dateigrößen")
    p.add_argument("experiment", nargs="?", help="Anfang des Namens (Standard: neuester Export)")
    p.add_argument("--all", action="store_true", help="alle Exporte prüfen")
    p.set_defaults(run=check_packages)

    p = sub.add_parser("metrics", help="Zahlen eintragen und Tests auswerten")
    kinds = p.add_subparsers(dest="action", required=True, metavar="AKTION")
    q = kinds.add_parser("add", help="Zahlen einer Variante eintragen")
    q.add_argument("id", help="Metrik-ID aus posting.md")
    q.add_argument("--platform", choices=metrics.PLATFORMS, required=True)
    q.add_argument("--hours", type=float, required=True, help="Stunden seit dem Posten")
    q.add_argument("--views", type=int, required=True)
    q.add_argument("--watch", type=float, help="durchschnittliche Wiedergabedauer in Sekunden")
    q.add_argument("--hold3", type=float, help="Prozent, die nach 3 Sekunden noch zusehen")
    for name in ("likes", "shares", "follows", "comments"):
        q.add_argument(f"--{name}", type=int, default=0)
    q.add_argument("--url", default="")
    q.add_argument("--note", default="")
    q.set_defaults(run=metrics_add)
    kinds.add_parser("show", help="alle Tests mit Ergebnis").set_defaults(run=metrics_show)
    q = kinds.add_parser("winner", help="Gewinner von Hand festlegen")
    q.add_argument("experiment")
    q.add_argument("variant", type=str.upper)
    q.add_argument("--reason", default="")
    q.set_defaults(run=metrics_winner)

    p = sub.add_parser("learn", help="aus fertigen Tests neue Gewichte ableiten")
    p.add_argument("--apply", action="store_true", help="Gewichte übernehmen (sonst nur zeigen)")
    p.set_defaults(run=learn)
    return main


def line(text=""):
    print(typed(text), flush=True)


def doctor(args, cfg):
    """Exit code 4 without FFmpeg, 6 if only Whisper is missing."""
    worst = 0

    def report(good, name, detail, code=0):
        nonlocal worst
        worst = worst or (0 if good else code)
        line(f"{'OK    ' if good else 'FEHLT ' if code else 'ACHTUNG'} {name}: {detail}")

    try:
        version = media.call(["-version"])[0].decode("utf-8", "replace").split(" Copyright")[0]
        gone = media.missing_filters("ass", "loudnorm", "silencedetect", "zscale", "tonemap")
        report(not gone, "FFmpeg", version if not gone else f"{version}, es fehlen Filter: {', '.join(gone)}", 4)
        line(f"        {media.ffmpeg()}")
    except ToolMissing as error:
        report(False, "FFmpeg", f"{error} {error.hint}", 4)
    installed = transcripts.WhisperTranscriber.installed()
    report(installed, "Whisper", "faster-whisper ist installiert" if installed else
           "nicht installiert (.\\farm setup), ohne Whisper braucht jedes Video eine SRT-Datei", 6)
    model = cfg["transcript"]["model"]
    folder = transcripts.model_folder(model)
    report(bool(folder), "Modell", f"{model} liegt lokal" if folder else
           f"{model} fehlt, einmalig: analyze <Video> --download-model", 6)
    free = shutil.disk_usage(Path.cwd()).free / 1e9
    report(free > 3, "Speicherplatz", f"{german(free)} GB frei" + ("" if free > 3 else ", bitte aufräumen"))
    memory = free_memory()
    if memory is not None:
        report(memory > 1.2, "Arbeitsspeicher", f"{german(memory)} GB frei"
               + ("" if memory > 1.2 else ", vor Whisper mit „small“ andere Programme schließen oder --model tiny nutzen"))
    line(f"        Einstellungen: {'clipfarm.toml' if Path('clipfarm.toml').is_file() else 'Standard (clipfarm/defaults.toml)'}")
    return worst


def free_memory():
    """Free RAM in GB on Windows, otherwise None."""
    if os.name != "nt":
        return None
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (name, ctypes.c_ulonglong) for name in ("total", "free", "page", "page_free", "virtual", "virtual_free", "extra")]

    status = Status(length=ctypes.sizeof(Status))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status.free / 1e9


def show(project):
    found = manifest.read(project / "kandidaten.json")["candidates"]
    for w in manifest.read(project / "aufnahme.json")["warnings"]:
        line(f"  Achtung: {w}")
    for c in found:
        line(f"  {c['number']}. [{german(c['score'])}/{german(c['max_score'])}] {pipeline.minutes(c['start'])}-"
             f"{pipeline.minutes(c['end'])} ({german(c['length_s'])} s)  {c['hook']}")
        line(f"     {c['reason']}")
    line(f"  Details: {project / 'kandidaten.md'}")
    line(f"  Weiter:  python -m clipfarm export {project.name} --pick 1 --test style")


def analyze(args, cfg):
    clip, speech = cfg["clip"], cfg["transcript"]
    clip.update({k: v for k, v in (("min_s", args.minimum), ("max_s", args.maximum), ("top", args.top)) if v is not None})
    clip["ideal_s"] = [max(clip["ideal_s"][0], clip["min_s"]), min(clip["ideal_s"][1], clip["max_s"])]
    if clip["ideal_s"][0] > clip["ideal_s"][1]:
        clip["ideal_s"] = [clip["min_s"], clip["max_s"]]
    speech.update({k: v for k, v in (("model", args.model), ("language", args.language)) if v})
    speech["language"] = "" if speech["language"] == "auto" else speech["language"]
    config.check(cfg, "Optionen")
    options = dict(kind=args.transcriber, transcript=args.transcript, download=args.download_model, redo=args.redo, say=line)
    if not args.source.is_dir():
        line(f"{args.source.name}")
        show(pipeline.analyze(args.source, args.out, cfg, **options))
        return 0
    if args.transcript:
        raise UsageProblem("--transcript gilt für ein einzelnes Video, nicht für einen Ordner.",
                           "SRT-Dateien mit gleichem Namen neben die Videos legen.")
    files = sorted(p for p in args.source.iterdir() if p.is_file() and p.suffix.lower() in media.VIDEO)
    if not files:
        raise InputProblem(f"Keine Videos in {args.source.resolve()}.", "Möglich: " + ", ".join(sorted(media.VIDEO)))
    done = {manifest.read(p / "aufnahme.json")["fingerprint"]: p.name for p in pipeline.projects(args.out)}
    codes = []
    for file in files:  # one broken recording must not stop the others
        try:
            known = None if args.redo else done.get(media.fingerprint(media.check_file(file)))
            if known:
                pipeline.found_at(args.out / known, file.resolve())
                line(f"{file.name}: schon ausgewertet als {known}")
                continue
            line(f"{file.name}")
            show(pipeline.analyze(file, args.out, cfg, **options))
        except (ToolMissing, TranscriberMissing):
            raise
        except ClipError as error:
            fail(error)
            codes.append(error.code)
    return codes[0] if len(set(codes)) == 1 else 1 if codes else 0


def candidates(args, cfg):
    project = pipeline.find_project(args.out, args.project)
    pipeline.rescore(project, cfg)
    line(project.name)
    show(project)


def export(args, cfg):
    if (args.begin is None) != (args.end is None):
        raise UsageProblem("--from und --to gehören zusammen.")
    if args.focus is not None and not 0 <= args.focus <= 1:
        raise UsageProblem("--focus liegt zwischen 0 (links) und 1 (rechts).")
    project = pipeline.find_project(args.out, args.project)
    line(f"{project.name}: Test „{args.test}“")
    began = time.monotonic()
    result = pipeline.export(
        project, cfg, args.data, pick=args.pick, span=None if args.begin is None else (args.begin, args.end), test=args.test,
        hypothesis=args.hypothesis, draft=args.draft, dry_run=args.dry_run, redo=args.redo, say=line,
        values=args.values, title=args.title, style=args.style,
        motion=args.motion, layout=args.layout, focus=args.focus, cut_pauses=False if args.keep_pauses else None)
    m = result if args.dry_run else manifest.read(result)
    describe(m)
    if args.dry_run:
        line("  Probelauf: es wurde nichts geschrieben.")
    else:
        line(f"  Fertig in {time.monotonic() - began:.0f} s: {result.parent}")
        line(f"  Weiter:  Clips ansehen, dann python -m clipfarm review {m['experiment']}")


def describe(m):
    line(f"  Clip: {m['candidate']['reason']}")
    line(f"  Hypothese: {m['test']['hypothesis']}")
    for v in m["variants"]:
        line(f"  {v['id']}: {v['value']} · {german(v['length_s'])} s · {v['file']}")
    for s in m["side_effects"]:
        line(f"  Nebenwirkung: {s}")


def review(args, cfg):
    path = pipeline.find_experiment(args.out, args.experiment)
    m = manifest.read(path)
    line(f"{path.parent.parent.name}-{path.parent.name}")
    findings = manifest.problems(m, path.parent)
    if findings:
        raise InputProblem("Der Export ist unvollständig: " + " ".join(findings), "Mit export ... --redo neu erzeugen.")
    names = list(manifest.REVIEW) if args.ok == "all" else [k.strip() for k in args.ok.split(",") if k.strip()]
    answers = {k: ("ok", "") for k in names}
    for entry in args.problem:
        key, _, note = entry.partition("=")
        answers[key.strip()] = ("problem", note.strip())
    by = args.by
    if not answers and sys.stdin and sys.stdin.isatty():
        line("Bitte zuerst alle Varianten mit Ton ansehen. Antworten: j = in Ordnung, n = Problem, Enter = offen lassen.")
        for key, question in manifest.REVIEW.items():
            reply = input(f"  {question} [j/n] ").strip().lower()
            if reply in ("j", "ja"):
                answers[key] = ("ok", "")
            elif reply in ("n", "nein"):
                answers[key] = ("problem", input("    Was genau? ").strip())
        by = by or input("  Wer hat geprüft? ").strip()
    if answers:
        pipeline.save(path, manifest.answer(m, answers, by))
    still = manifest.blockers(m)
    if still:
        for point in still:
            line(f"  offen: {point}")
        raise NotReleased("Nicht freigegeben.", f"Prüfen und eintragen: python -m clipfarm review {m['experiment']}")
    line(f"  Freigegeben von {m['review']['by']}. Posten musst du selbst: {path.parent / 'posting.md'}")


def check_packages(args, cfg):
    """Exit code 0 only if every checked package is complete."""
    unfinished = sorted(p for p in args.out.glob("*/*.teil") if p.is_dir())
    for folder in unfinished:
        line(f"  Abgebrochener Export: {folder} (denselben export-Befehl wiederholen)")
    if args.all:
        folders = [p.parent for p in pipeline.experiment_manifests(args.out)]
    else:
        folders = [pipeline.find_experiment(args.out, args.experiment).parent]
    if not folders:
        raise InputProblem("Noch kein fertiger Export vorhanden.", "Zuerst: python -m clipfarm export")
    broken = 0
    for folder in folders:
        found, m = check.package(folder)
        line(f"{folder.parent.name}-{folder.name}: " + ("unvollständig" if found else "vollständig"))
        for point in found:
            line(f"  FEHLER {point}")
        broken += bool(found)
        if not found:
            sizes = ", ".join(f"{v['id']} {german(v['length_s'])} s {german((folder / v['file']).stat().st_size / 1e6)} MB"
                              for v in m["variants"])
            line(f"  {sizes}")
            open_points = manifest.blockers(m)
            line(f"  Noch nicht freigegeben ({len(open_points)} Punkte offen): python -m clipfarm review {m['experiment']}"
                 if open_points else "  Freigegeben.")
    if broken:
        raise InputProblem(f"{broken} Posting-Paket(e) unvollständig.", "Mit export ... --redo neu erzeugen.")


def metrics_add(args, cfg):
    metrics.add(args.data, args.id, args.platform, args.hours, args.views, args.watch, args.hold3, args.likes, args.shares,
                args.follows, args.comments, args.url, args.note)
    line(f"Eingetragen: {args.id}")
    return metrics_show(args, cfg, args.id.rpartition("-")[0])


def metrics_show(args, cfg, only=None):
    table, found = metrics.rows(args.data), metrics.experiments(args.data)
    if not found:
        line("Noch keine exportierten Tests.")
    for name, experiment in found.items():
        if only and name != only:
            continue
        line(f"{name}  ({variants.TESTS[experiment['variable']]['label']})")
        for v in experiment["variants"]:
            line(f"  {v['metrics_id']}: {v['value']}")
        if experiment["winner"]:
            line(f"  Gewinner von Hand: {experiment['winner']['variant']} {experiment['winner']['reason']}")
        results = metrics.evaluate(experiment, table, cfg["decision"])
        for r in results:
            numbers = ", ".join(f"{k} = {v:g}" for k, v in r["values"].items())
            line(f"  {r['platform']}: {r['why']}" + (f" {numbers}" if numbers else ""))
        if not results:
            line("  Noch keine Zahlen.")
    return 0


def metrics_winner(args, cfg):
    metrics.set_winner(args.data, args.experiment, args.variant, args.reason)
    line(f"Gewinner gespeichert: {args.experiment} -> {args.variant}")


def learn(args, cfg):
    found = metrics.learn(args.data, cfg)
    if not found["evidence"]:
        line("Noch kein ausgewerteter Test. Zahlen eintragen mit: python -m clipfarm metrics add ...")
    for e in found["evidence"]:
        line(f"  {e['experiment']} ({e['variable']}): {e['b']} gegen {e['a']} {100 * e['gain']:+.0f} %" + (" (von Hand)" if e["manual"] else ""))
    from .scoring import LABELS
    for key, factor in found["criteria"].items():
        line(f"  Hook-Kriterium „{LABELS[key]}“: Gewicht x {german(factor, 2)}")
    for key, factor in found["styles"].items():
        line(f"  Caption-Stil „{key}“: x {german(factor, 2)}")
    if args.apply and found["evidence"]:
        manifest.write(args.data / "gelernt.json", found)
        line(f"Übernommen: {args.data / 'gelernt.json'}")
    elif found["evidence"]:
        line("Nur Vorschau. Übernehmen mit: python -m clipfarm learn --apply")
    line(f"Nächster sinnvoller Test: --test {metrics.next_test(args.data)}")


def fail(error):
    print(typed(f"FEHLER {error.code}: {error}"), file=sys.stderr)
    if error.hint:
        print(typed(f"  So geht es weiter: {error.hint}"), file=sys.stderr)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):  # umlauts must survive pipes and old consoles
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = parser().parse_args(argv)
    try:
        cfg = config.load(args.config)
        if not args.no_learned:
            cfg["learned"] = metrics.learned(args.data)
        return args.run(args, cfg) or 0
    except ClipError as error:
        fail(error)
        return error.code
    except OSError as error:
        fail(ClipError(f"Datei nicht zugänglich: {error.filename or error}",
                       "Ist sie noch in Excel oder im Player geöffnet? Schließen und den Befehl wiederholen."))
        return 1
    except Exception as error:  # a bug: say so in one line and keep the details for the report
        log = args.data / "letzter-fehler.txt"
        try:
            args.data.mkdir(parents=True, exist_ok=True)
            log.write_text(traceback.format_exc(), encoding="utf-8")
        except OSError:
            log = "nicht gespeichert"
        fail(ClipError(f"Unerwarteter Fehler ({type(error).__name__}: {error}).", f"Details für die Fehlersuche: {log}"))
        return 1
    except KeyboardInterrupt:
        print("Abgebrochen. Denselben Befehl wiederholen: fertige Transkript-Teile bleiben, ein halber Export wird neu erzeugt.", file=sys.stderr)
        return 130
