"""Run with python -m unittest. Synthetic media and words; no model download, no network."""
from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from auto_clip import (captions, font_size, headline, highlight, join_tokens, main, process, select, sentences,
                       write_manifest)


def speech(text, start=0.0, step=0.4):
    return [{"word": w, "start": start + i * step, "end": start + i * step + step * .9}
            for i, w in enumerate(text.split())]


class TestSelection(unittest.TestCase):
    def test_hook_beats_plain_statement_and_filler_is_cut(self):
        words = (speech("Heute ist ein ganz normaler Tag im Laden.")
                 + speech("Ja, also warum kauft eigentlich niemand dieses Buch?", 10)
                 + speech("Die Antwort ist wirklich überraschend einfach.", 14))
        best = select(words, minimum=3, maximum=8, top=1)[0]
        self.assertEqual(best["words"][0]["word"], "warum")
        self.assertIn("opens with a question", best["reasons"])

    def test_windows_do_not_overlap_and_respect_limit(self):
        words = speech(" ".join(["eins zwei drei vier fünf."] * 10))
        chosen = sorted(select(words, 3, 6, 5), key=lambda c: c["words"][0]["start"])
        self.assertTrue(chosen)
        for clip in chosen:
            self.assertLessEqual(clip["words"][-1]["end"] - clip["words"][0]["start"], 6)
        for left, right in zip(chosen, chosen[1:]):
            self.assertLessEqual(left["words"][-1]["end"], right["words"][0]["start"])

    def test_pause_splits_and_long_sentence_survives(self):
        self.assertEqual(len(sentences(speech("a b") + speech("c d", 5))), 2)
        self.assertTrue(select(speech(" ".join(["wort"] * 100)), 5, 10))
        self.assertEqual(select([], 5, 10), [])

    def test_continuation_tokens_are_joined(self):
        tokens = [SimpleNamespace(word=w, start=i, end=i + 1)
                  for i, w in enumerate([" Die", " E", "-Mail", " 50", "%"])]
        words = join_tokens(tokens)
        self.assertEqual([w["word"] for w in words], ["Die", "E-Mail", "50%"])
        self.assertEqual((words[1]["start"], words[1]["end"]), (1.0, 3.0))

    def test_manifest_lists_each_variant_with_hook_and_source(self):
        with TemporaryDirectory() as tmp:
            cut = {"headline": "Warum?", "test": "entry", "end": 9,
                   "files": {"A": "clip01_A.mp4", "B": "clip01_B.mp4"}, "starts": {"A": 0, "B": 4}}
            target = write_manifest(Path(tmp), [(Path("talk.mp4"), Path(tmp) / "talk_mp4", [cut])])
            entries = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual([(e["clip"], e["variant"], e["hook"]) for e in entries],
                         [("talk_mp4/clip01_A.mp4", "A", "Warum?"), ("talk_mp4/clip01_B.mp4", "B", "Warum?")])
        self.assertEqual(Path(entries[0]["source"]).name, "talk.mp4")
        self.assertEqual([(e["test"], e["start"]) for e in entries], [("entry", 0), ("entry", 4)])

    def test_empty_or_missing_input_fails_loudly(self):
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "notes.txt").write_text("x")
            for inbox, message in ((tmp, "No video files"), (str(Path(tmp) / "nope"), "Inbox not found")):
                error = StringIO()
                with redirect_stderr(error), self.assertRaises(SystemExit) as stop:
                    main([inbox, str(Path(tmp) / "out")])
                self.assertNotEqual(stop.exception.code, 0)
                self.assertIn(message, error.getvalue())

    def test_highlight_is_the_strongest_later_sentence(self):
        words = speech("Heute ist ein Tag. Das war es. Warum kauft niemand dieses Buch?")
        self.assertEqual(highlight(words, 1)[0]["word"], "Warum")
        self.assertIsNone(highlight(speech("Nur ein Satz."), 1))

    def test_headline_is_capitalized(self):
        self.assertEqual(headline(speech("warum das? Darum.")), "Warum das?")

    def test_long_words_shrink_instead_of_being_cut_off(self):
        long = "Donau-Dampfschiff-Fahrtsgesellschaftsbücher?"
        self.assertEqual(font_size("Warum kauft niemand", 86, 850), 86)
        self.assertLess(font_size(long, 86, 850), 50)
        ass = captions(speech(long + " Ja."), 0, 2, long)
        size = rf"{{\fs{font_size(long, 86, 850)}}}"
        self.assertIn(size + r"{\c&H00E5FF&", ass)
        self.assertIn(r"{\r}" + size, ass)
        self.assertIn(rf"{{\fs{font_size(long, 72, 880)}}}{{\fad", ass)

    def test_captions_escape_and_stay_relative(self):
        ass = captions(speech("Hallo {\\b1}Welt", 5), 5, 7, "Titel")
        self.assertIn("Dialogue: 1,0:00:00.00,0:00:02.00,Title", ass)
        self.assertNotIn("{\\b1}", ass)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class TestRender(unittest.TestCase):
    def test_vertical_variants_and_cut_list(self):
        with TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "talk.mp4", Path(tmp) / "out"
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=25:d=4",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                "-c:v", "libx264", "-c:a", "aac", str(src)
            ], check=True)
            words = speech("Warum ist das so? Weil es klappt.", 0.5)
            cuts = process(src, out, {"duration": 4, "words": words}, 1, 4, 1)
            data = json.loads((out / "schnittliste.json").read_text(encoding="utf-8"))
            self.assertEqual(data["draft"], cuts[0])
            for name in cuts[0]["files"].values():
                info = json.loads(subprocess.check_output([
                    "ffprobe", "-v", "error", "-of", "json", "-show_streams", str(out / name)
                ]))["streams"]
                self.assertEqual([s["codec_name"] for s in info], ["h264", "aac"])
                self.assertEqual((info[0]["width"], info[0]["height"]), (1080, 1920))
                self.assertAlmostEqual(float(info[0]["duration"]), cuts[0]["end"] - cuts[0]["start"],
                                       delta=.07)

            cuts = process(src, Path(tmp) / "entry", {"duration": 4, "words": words}, 2, 4, 1, "entry")
            self.assertEqual(cuts[0]["test"], "entry")
            self.assertGreater(cuts[0]["starts"]["B"], cuts[0]["starts"]["A"])


if __name__ == "__main__":
    unittest.main()
