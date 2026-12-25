"""A complete run on generated material: no Whisper, no real person, nothing outside <out>/_demo."""
import array
import math
import shutil
import wave

from . import manifest, media, metrics, pipeline, posting
from .errors import RenderFailed, UsageProblem
from .transcripts import MockTranscriber

LENGTH = 56


def make_recording(folder, length=LENGTH, name="probe.mp4", size="640x360", extra=()):
    """A test picture plus a tone burst for every word of the mock transcript, with real pauses in between."""
    folder.mkdir(parents=True, exist_ok=True)
    rate, wav = 16000, folder / "probe.wav"
    samples = array.array("h", bytes(2 * rate * length))
    for i, word in enumerate(MockTranscriber().transcribe({"duration": length})["words"]):
        pitch = 2 * math.pi * (140 + 25 * (i % 4)) / rate
        a, b = int(word["start"] * rate), int(word["end"] * rate)
        for n in range(a, b):
            samples[n] = int(9000 * math.sin(pitch * n) * math.sin(math.pi * (n - a) / (b - a)))
    with wave.open(str(wav), "wb") as f:
        f.setnchannels(1), f.setsampwidth(2), f.setframerate(rate)
        f.writeframes(samples.tobytes())
    target = folder / name
    media.call(["-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=25:d={length}", "-i", wav,
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", 32, "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                *extra, target], RenderFailed("Das künstliche Testvideo konnte nicht erzeugt werden."))
    wav.unlink()
    return target


def run(out, cfg, rendering=True, say=print):
    root = out / "_demo"
    if root.exists():
        if not (root / "inbox" / "probe.mp4").is_file():
            raise UsageProblem(f"{root} stammt nicht von einem Probelauf und wird nicht gelöscht.")
        shutil.rmtree(root)
    say("1. Künstliche Aufnahme erzeugen (Testbild und Töne, keine Stimme)")
    video = make_recording(root / "inbox")
    say("2. Analysieren mit erfundenem Transkript")
    project = pipeline.analyze(video, root / "schnitt", cfg, kind="mock", say=say)
    for c in manifest.read(project / "kandidaten.json")["candidates"]:
        say(f"   {c['number']}. [{posting.german(c['score'])}/{posting.german(c['max_score'])}] {c['hook']}")
        say(f"      {c['reason']}")
    say("3. Vorschlag 1 als A/B-Test " + ("exportieren (Entwurf)" if rendering else "planen (kein Video)"))
    data = root / "daten"
    result = pipeline.export(project, cfg, data, test="style", draft=True, dry_run=not rendering, register=True, say=say)
    m = manifest.read(result) if rendering else result
    say(f"   Hypothese: {m['test']['hypothesis']}")
    say("4. Freigabe: gesperrt, weil " + str(len(manifest.blockers(m))) + " Punkte offen sind")
    if not rendering:
        metrics.register(data, m)
    say("5. Erfundene Zahlen eintragen und daraus lernen")
    for v, watch in zip(m["variants"], (6.1, 7.6)):
        metrics.add(data, v["metrics_id"], "instagram", 72, 1500, watch_s=watch, likes=60, shares=8, follows=2)
    lesson = metrics.learn(data, cfg)
    say(f"   {metrics.evaluate(metrics.experiments(data)[m['experiment']], metrics.rows(data), cfg['decision'])[0]['why']}")
    say(f"   Neue Stil-Faktoren: {lesson['styles']}")
    say(f"Fertig. Ergebnisse: {root}")
    return 0
