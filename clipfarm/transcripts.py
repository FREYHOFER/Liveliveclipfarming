"""Transcription adapters.

An adapter has one method: transcribe(audio, language) -> {"provider", "language", "synthetic", "words"}.
`audio` comes from media.extract_audio: {"wav": Path, "duration": s, "silences": [[start, end], ...], ...}.
Words are {"word", "start", "end"} plus an optional "p" (0..1, how sure the recogniser is).
"""
import json
import os
from pathlib import Path
import re
import wave

from .errors import InputProblem, TranscriberMissing
from .manifest import write
from .text import decode, join_tokens, norm, parse_cues, sentences, spread, text_of

SIDECARS = (".srt", ".vtt", ".json")
INSTALL = """Einmalig im Repo-Ordner:
    .\\farm setup                                  (ohne Windows: pip install -r requirements.txt)
    python -m clipfarm analyze "<Video>" --download-model     (nur falls das Modell fehlt, small: ca. 484 MB)
  Ohne Whisper: eine SRT- oder VTT-Datei mit gleichem Namen neben das Video legen oder --transcript <Datei> angeben."""
# Whisper invents these credits in silence and music; nobody says them in a recording.
INVENTED = ("untertitel der amara", "untertitel von", "untertitel im auftrag", "untertitelung des zdf", "copyright wdr",
            "swr 20", "vielen dank fürs zuschauen", "thanks for watching", "subtitles by")

MOCK_TEXT = (
    "Willkommen in der Probeaufnahme. Heute geht es um Basilikum auf dem Balkon. "
    "Ja, also warum geht eigentlich jedes Basilikum nach drei Wochen ein? "
    "Der größte Fehler passiert schon beim Gießen. Fast alle gießen von oben, und genau dabei fault der Stängel. "
    "Stell dir lieber einen Untersetzer mit Wasser darunter. Nach zehn Minuten gießt du den Rest wieder ab. "
    "Das zweite Problem ist die Pflanzgefäßentwässerungsöffnung. Ohne Loch im Topf ertrinken die Wurzeln. "
    "Und dann noch ein Trick für den Winter. Schneide immer über einem Blattpaar, niemals nur einzelne Blätter. "
    "So verzweigt sich die Pflanze und wird doppelt so dicht. Probier es aus und schreib mir, ob es klappt.")


class MockTranscriber:
    """Invented text in a fixed rhythm for tests and dry runs. It is marked synthetic, which blocks any release."""

    def __init__(self, text=MOCK_TEXT):
        self.text = text

    def transcribe(self, audio, language=None):
        at, words, long = 0.4, [], False
        for token in self.text.split():
            length = 0.16 + 0.03 * len(token)
            words.append({"word": token, "start": round(at, 3), "end": round(at + length, 3)})
            at += length + 0.05
            if token.endswith((".", "?", "!")):
                long = not long
                at += 1.0 if long else 0.35  # every second pause is long enough to be cut
        return {"provider": "mock", "language": language or "de", "synthetic": True,
                "words": [w for w in words if w["end"] <= audio["duration"]]}


class FileTranscriber:
    """Subtitles from another tool or corrected by hand: .srt, .vtt or .json with words."""

    def __init__(self, path):
        self.path = Path(path)

    def transcribe(self, audio, language=None):
        kind = self.path.suffix.lower()
        if not self.path.is_file() or kind not in SIDECARS:
            raise InputProblem(f"Transkript nicht gefunden oder falsches Format: {self.path}", "Möglich: .srt, .vtt, .json")
        text = decode(self.path.read_bytes())
        result = {"provider": f"file{kind}", "language": language, "synthetic": False}
        if kind != ".json":
            return result | {"words": [w for a, b, said in parse_cues(text) for w in spread(said, a, b)]}
        try:
            data = json.loads(text)
            data = data if isinstance(data, dict) else {"words": data}
            words = data["words"] if "words" in data else [w for s in data["segments"] for w in s["words"]]
            words = [{"word": str(w["word"]), "start": float(w["start"]), "end": float(w["end"])} for w in words]
        except (ValueError, KeyError, TypeError) as error:
            raise InputProblem(f"{self.path.name} enthält keine Wörter mit Zeitmarken ({error!r}).",
                               'Erwartet: {"words": [{"word": "Hallo", "start": 0.0, "end": 0.4}]}') from error
        return result | {"words": words, "language": data.get("language") or language,
                         "synthetic": bool(data.get("synthetic"))}


def model_folder(model):
    """Folder of an already downloaded model or None. Never contacts the network."""
    if Path(model).is_dir():
        return Path(model)
    home = Path(os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface")
    hub = Path(os.environ.get("HF_HUB_CACHE") or home / "hub")
    for snapshot in sorted(hub.glob(f"models--*--faster-whisper-{model}/snapshots/*")):
        if all((snapshot / name).is_file() for name in ("model.bin", "config.json", "tokenizer.json")):
            return snapshot
    return None


def pieces(duration, silences, target=300.0, reach=60.0):
    """Cut long recordings near every five minutes, inside the longest pause around that point.

    One hour in a single pass needs well over 1 GB of memory; five minutes stay far below that.
    """
    at, out = 0.0, []
    while duration - at > target + reach:
        wanted = at + target
        near = [s for s in silences if abs((s[0] + s[1]) / 2 - wanted) <= reach]
        longest = max(near, key=lambda s: s[1] - s[0], default=(wanted, wanted))
        out.append((at, sum(longest) / 2))
        at = out[-1][1]
    return out + [(at, duration)]


class WhisperTranscriber:
    """faster-whisper on the CPU, offline from the local model folder. Finished pieces survive an interruption."""

    def __init__(self, model="small", threads=2, vocabulary=(), download=False, progress=None, say=print):
        self.model, self.threads, self.vocabulary = model, threads, vocabulary
        self.download, self.progress, self.say = download, progress, say

    @staticmethod
    def installed():
        from importlib.util import find_spec
        return bool(find_spec("faster_whisper"))

    def load(self):
        if not self.installed():
            raise TranscriberMissing("faster-whisper ist in diesem Python nicht installiert.", INSTALL)
        folder = model_folder(self.model)
        if not folder and not self.download:
            raise TranscriberMissing(f"Das Whisper-Modell „{self.model}“ liegt nicht auf diesem PC.",
                                     "Einmalig denselben Befehl mit --download-model starten (small: ca. 484 MB, "
                                     "tiny: ca. 75 MB). Danach läuft alles offline.")
        try:
            from faster_whisper import WhisperModel
            return WhisperModel(str(folder or self.model), device="cpu", compute_type="int8", cpu_threads=self.threads)
        except Exception as error:  # the libraries raise many unrelated types for a broken download or no network
            raise TranscriberMissing(
                f"Das Whisper-Modell „{self.model}“ lässt sich nicht laden: {error}",
                (f"Modellordner {folder} löschen und mit --download-model neu laden." if folder else
                 "Internetverbindung prüfen.") + " Bei wenig Arbeitsspeicher andere Programme schließen.") from error

    def transcribe(self, audio, language=None):
        import numpy as np

        parts = pieces(audio["duration"], audio["silences"])
        # Finished pieces only count if nothing that shapes the text or the cuts has changed since.
        asked = {"model": self.model, "asked": language, "vocabulary": list(self.vocabulary),
                 "parts": [[round(a, 2), round(b, 2)] for a, b in parts]}
        done = []
        if self.progress and self.progress.is_file():
            try:
                saved = json.loads(self.progress.read_text(encoding="utf-8"))
                if all(saved[key] == value for key, value in asked.items()):
                    done, language = saved["done"], language or saved["language"]
            except (ValueError, KeyError, TypeError):
                self.say("  Zwischenstand unlesbar, die Transkription beginnt von vorn.")
        model = self.load() if len(done) < len(parts) else None
        with wave.open(str(audio["wav"]), "rb") as f:
            rate = f.getframerate()
            for number, (a, b) in enumerate(parts[len(done):], len(done) + 1):
                if len(parts) > 1:
                    self.say(f"  Transkription Teil {number}/{len(parts)} ({a / 60:.0f}-{b / 60:.0f} min)")
                f.setpos(int(a * rate))
                sound = np.frombuffer(f.readframes(int((b - a) * rate)), np.int16).astype(np.float32) / 32768
                try:
                    segments, info = model.transcribe(
                        sound, language=language or None, word_timestamps=True, vad_filter=True,
                        condition_on_previous_text=False, hotwords=" ".join(self.vocabulary) or None)
                    words = join_tokens(w for s in segments for w in s.words or [])
                except (RuntimeError, MemoryError, ValueError) as error:
                    raise TranscriberMissing(
                        f"Die Transkription ist bei Teil {number}/{len(parts)} abgebrochen: {error or 'zu wenig Speicher'}",
                        "Andere Programme schließen oder --model tiny nehmen, dann den Befehl wiederholen. "
                        "Fertige Teile bleiben erhalten.") from error
                language = language or info.language
                done.append([w | {"start": w["start"] + a, "end": w["end"] + a} for w in words])
                if self.progress and len(parts) > 1:
                    write(self.progress, asked | {"language": language, "done": done})
        return {"provider": f"faster-whisper:{Path(self.model).name}", "language": language, "synthetic": False,
                "words": [w for part in done for w in part]}


def choose(source, kind="auto", file=None, **whisper):
    """--transcript, then a subtitle file next to the video, then Whisper. The mock is never picked by itself."""
    if file:
        return FileTranscriber(file)
    if kind == "mock":
        return MockTranscriber()
    if kind == "auto":
        for suffix in SIDECARS:
            beside = Path(source).with_suffix(suffix)
            if beside.is_file():
                return FileTranscriber(beside)
    return WhisperTranscriber(**whisper)


def drop_invented(words):
    """Returns (words, removed sentences)."""
    kept, removed = [], []
    for part in sentences(words):
        if any(text_of(part).lower().startswith(phrase) for phrase in INVENTED):
            removed.append(text_of(part))
        else:
            kept += part
    return kept, removed


def unsure(words, limit=0.5):
    """Words worth a second look, as "0:12 pücher"."""
    return [f"{int(w['start'] // 60)}:{int(w['start'] % 60):02} {w['word']}" for w in words
            if w.get("p", 1) < limit and len(norm(w["word"])) > 3 and not re.fullmatch(r"\d+", norm(w["word"]))]
