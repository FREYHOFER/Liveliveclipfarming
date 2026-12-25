"""Failure paths of the production flow on generated material: noise, long and upright recordings, broken models,
interrupted exports and the package check. No Whisper model is needed, its place is taken by a stand-in."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from clipfarm import check, demo, manifest, media, pipeline, render, transcripts
from clipfarm.cli import main
from tests.test_media import FFMPEG, SMALL, finished, make

NOISE = ("-f", "lavfi", "-i", "anoisesrc=r=16000:a=0.3:d=8")


class Cli(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.out, self.data = self.tmp / "schnitt", self.tmp / "daten"

    def cli(self, *args, code=0):
        out = StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            found = main(["--out", str(self.out), "--data", str(self.data), *map(str, args)])
        self.assertEqual(found, code, out.getvalue())
        self.assertNotIn("Traceback", out.getvalue())
        return out.getvalue()


class Stand:
    """Stands in for faster-whisper: says one sentence per piece, or whatever `fail_at` asks for."""

    def __init__(self, words=True, fail_at=None, failure=RuntimeError("mkl_malloc: failed to allocate memory")):
        self.words, self.fail_at, self.failure, self.calls = words, fail_at, failure, 0

    def transcribe(self, sound, **options):
        self.calls += 1
        if self.calls == self.fail_at:
            raise self.failure
        said = []
        for i, text in enumerate(("Warum", "gießt", "du", "noch", "von", "oben?")):
            said.append(mock.Mock(word=f" {text}", start=1 + i, end=1.8 + i, probability=0.9))
        info = mock.Mock(language="de")
        return ([mock.Mock(words=said)] if self.words else []), info


@unittest.skipUnless(FFMPEG, "FFmpeg required")
class TestSpeechRecognition(Cli):
    def recognise(self, stand):
        return mock.patch.object(transcripts.WhisperTranscriber, "load", lambda s: stand)

    def test_noise_without_speech_is_reported(self):
        video = make(self.tmp / "laerm.mp4", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=10:d=8", *NOISE, *SMALL)
        with self.recognise(Stand(words=False)):
            self.assertIn("Keine Sprache erkannt", self.cli("analyze", video, code=7))
        self.assertEqual(list(self.out.glob("*/ton.wav")) + list(self.out.glob("*/kandidaten.json")), [])

    def test_long_recording_resumes_without_duplicates(self):
        video = make(self.tmp / "lang.mp4", "-f", "lavfi", "-i", "color=s=64x36:r=1:d=900", "-f", "lavfi", "-i",
                     "sine=frequency=300:duration=900", *SMALL)
        first = Stand(fail_at=2)
        with self.recognise(first):
            text = self.cli("analyze", video, "--min", 3, code=6)
        self.assertIn("bei Teil 2/3 abgebrochen", text)
        project, = self.out.iterdir()
        self.assertEqual(len(manifest.read(project / "transcript.teil.json")["done"]), 1)
        again = Stand()
        with self.recognise(again):
            self.cli("analyze", video, "--min", 3)
        self.assertEqual(again.calls, 2)  # the finished piece is not recognised again
        words = manifest.read(project / "transcript.json")["words"]
        self.assertEqual(len(words), 18)
        self.assertEqual(len({w["start"] for w in words}), 18)
        self.assertFalse((project / "transcript.teil.json").exists())

    def test_pieces_from_other_settings_or_a_damaged_file_are_not_reused(self):
        audio = {"wav": self.tmp / "ton.wav", "duration": 600, "silences": []}
        media.call(["-y", "-v", "error", "-f", "lavfi", "-i", "sine=duration=600", "-ar", 16000, "-ac", 1,
                    audio["wav"]])
        progress = self.tmp / "teil.json"
        options = dict(progress=progress, say=lambda t: None)
        with self.recognise(Stand(fail_at=2)), self.assertRaises(transcripts.TranscriberMissing):
            transcripts.WhisperTranscriber(**options).transcribe(audio, "de")
        for language, damaged, calls in (("de", False, 1), ("en", False, 2), ("de", True, 2)):
            saved = progress.read_bytes()
            if damaged:
                progress.write_text("{", encoding="utf-8")
            stand = Stand()
            with self.recognise(stand):
                transcripts.WhisperTranscriber(**options).transcribe(audio, language)
            self.assertEqual(stand.calls, calls, (language, damaged))
            progress.write_bytes(saved)

    def test_damaged_model_is_explained(self):
        if not transcripts.WhisperTranscriber.installed():
            self.skipTest("faster-whisper required")
        model = self.tmp / "model"
        model.mkdir()
        for name in ("model.bin", "config.json", "tokenizer.json"):
            (model / name).write_text("{}")
        video = finished(demo.make_recording(self.tmp / "inbox", 10, size="160x90"))
        self.assertIn("lässt sich nicht laden", self.cli("analyze", video, "--model", model, code=6))

    def test_hand_edited_srt_in_old_windows_encoding(self):
        video = finished(demo.make_recording(self.tmp / "inbox", 24, size="160x90"))
        args = ("analyze", video, "--transcriber", "mock")
        self.cli(*args)
        project, = self.out.iterdir()
        srt = project / "transcript.srt"
        srt.write_bytes(srt.read_text(encoding="utf-8").replace("Balkon", "Bälkon").encode("cp1252"))
        self.cli(*args, "--redo")
        self.assertIn("Bälkon", next(project.glob("transcript.alt-*.srt")).read_text(encoding="cp1252"))

    def test_a_bug_ends_in_one_line_and_a_log_file(self):
        with mock.patch.object(pipeline, "find_project", side_effect=ZeroDivisionError("x")):
            self.assertIn("Unerwarteter Fehler", self.cli("candidates", code=1))
        self.assertIn("ZeroDivisionError", (self.data / "letzter-fehler.txt").read_text(encoding="utf-8"))


@unittest.skipUnless(FFMPEG, "FFmpeg required")
class TestPackage(unittest.TestCase):
    """One real export, copied for every test that damages it."""

    @classmethod
    def setUpClass(cls):
        folder = TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.shared = Path(folder.name)
        video = finished(demo.make_recording(cls.shared / "inbox", 24, size="320x180"))
        with redirect_stdout(StringIO()):
            for command in (["analyze", str(video), "--transcriber", "mock"], ["export", "--draft"]):
                assert main(["--out", str(cls.shared / "schnitt"), "--data", str(cls.shared / "daten"), *command]) == 0

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.out, self.data = self.tmp / "schnitt", self.tmp / "daten"
        shutil.copytree(self.shared / "schnitt", self.out)
        self.folder, = self.out.glob("*/c01-style")
        self.m = manifest.read(self.folder / "manifest.json")

    cli = Cli.cli

    def video(self, i):
        return self.folder / self.m["variants"][i]["file"]

    def files(self):
        return {p.name: p.read_bytes() for p in self.folder.iterdir()}

    def test_complete_package_passes(self):
        self.assertEqual(check.package(self.folder)[0], [])
        self.assertIn("vollständig", self.cli("check"))
        self.assertIn("Noch nicht freigegeben", self.cli("check", "--all"))

    def test_missing_and_damaged_parts_are_named(self):
        self.video(0).unlink()
        self.video(1).write_bytes(self.video(1).read_bytes()[:5000])
        (self.folder / self.m["variants"][0]["cover"]).write_bytes(b"kein Bild")
        (self.folder / "posting.md").unlink()
        text = self.cli("check", code=3)
        for part in (f"Datei fehlt: {self.video(0).name}", "verändert oder ist unvollständig", "beschädigt",
                     "kein gültiges JPEG", "posting.md fehlt"):
            self.assertIn(part, text)

    def test_wrong_format_and_length(self):
        make(self.video(0), "-f", "lavfi", "-i", "testsrc2=s=640x360:r=10:d=3", "-f", "lavfi", "-i", "sine=duration=3", *SMALL,
             "-c:a", "aac")
        text = self.cli("check", code=3)
        self.assertIn("Format 640x360 statt 540x960", text)
        self.assertIn("Dauer 3,0 s", text)
        with mock.patch.object(check, "LARGEST_BYTES", 10):
            self.assertIn("MB, höchstens", self.cli("check", code=3))

    def test_broken_manifest_is_explained_not_crashed(self):
        (self.folder / "manifest.json").write_text(json.dumps({"schema": manifest.SCHEMA}), encoding="utf-8")
        for command in ("check", "review"):
            self.assertIn("von Hand beschädigt", self.cli(command, code=3))

    def test_interrupted_redo_keeps_the_old_package(self):
        before, real, calls = self.files(), render.render, []

        def second_fails(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                raise KeyboardInterrupt
            return real(*args, **kwargs)

        with mock.patch.object(render, "render", second_fails):
            self.cli("export", "--draft", "--redo", code=130)
        self.assertEqual(self.files(), before)
        self.assertIn("Abgebrochener Export", self.cli("check"))
        (self.folder / "notiz.txt").write_text("meine")
        self.cli("export", "--draft", "--redo")
        self.assertIn("notiz.txt", self.files())
        self.assertEqual(sorted(p.name for p in self.folder.parent.iterdir() if p.is_dir()), ["c01-style"])
        self.assertEqual(check.package(self.folder)[0], [])

    def test_first_export_shows_nothing_until_complete(self):
        shutil.rmtree(self.folder)
        with mock.patch.object(render, "cover", side_effect=KeyboardInterrupt):
            self.cli("export", "--draft", code=130)
        self.assertFalse(self.folder.exists())
        self.assertIn("Noch kein Export", self.cli("review", code=2))
        self.cli("export", "--draft")
        self.assertEqual(check.package(self.folder)[0], [])

    def test_folder_open_elsewhere(self):
        before, rename = self.files(), Path.rename

        def locked(path, target):
            if path.is_dir():
                raise PermissionError(13, "gesperrt")
            return rename(path, target)

        with mock.patch.object(Path, "rename", locked):
            self.assertIn("Explorer-Vorschau schließen", self.cli("export", "--draft", "--redo", code=9))
        self.assertEqual(self.files(), before)


@unittest.skipUnless(FFMPEG, "FFmpeg required")
class TestOrientation(Cli):
    def test_upright_and_wide_recordings_both_become_full_size_9_to_16(self):
        for name, size in (("hoch.mp4", "180x320"), ("quer.mp4", "320x180")):
            with self.subTest(name):
                video = finished(demo.make_recording(self.tmp / name[:-4], 24, name, size))
                self.cli("analyze", video, "--transcriber", "mock")
                self.cli("export", name[:4], "--from", "0:06.5", "--to", "0:14")
                folder = next(self.out.glob(f"{name[:4]}-*/m*-style"))
                self.assertEqual(check.package(folder)[0], [])
                for v in manifest.read(folder / "manifest.json")["variants"]:
                    info = media.probe(folder / v["file"])
                    self.assertEqual((info["width"], info["height"]), (1080, 1920))


if __name__ == "__main__":
    unittest.main()
