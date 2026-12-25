"""The documented flow from recording to learned weights, plus a pixel check of the caption layout."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from clipfarm import captions, demo, manifest, media, metrics, transcripts
from clipfarm.cli import main
from clipfarm.errors import RenderFailed
from tests.helpers import settings
from tests.test_media import FFMPEG, finished


@unittest.skipUnless(FFMPEG, "FFmpeg required")
class TestFlow(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.out, self.data = self.tmp / "schnitt", self.tmp / "daten"

    def cli(self, *args, code=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            found = main(["--out", str(self.out), "--data", str(self.data), *map(str, args)])
        self.assertEqual(found, code, out.getvalue() + err.getvalue())
        return out.getvalue() + err.getvalue()

    def test_recording_to_learned_weights(self):
        video = demo.make_recording(self.tmp / "inbox", 24, "Übung größer.mp4", "320x180", ("-metadata", "location=+53.5+010.0/"))
        finished(video)
        words = transcripts.MockTranscriber().transcribe({"duration": 24})["words"]
        # As if a real tool had written the subtitles; "Basilikum" is wrong and gets corrected later.
        video.with_suffix(".srt").write_text(captions_file(words).replace("Basilikum nach", "Basiliskum nach"), encoding="utf-8")
        self.assertIn("Warum geht eigentlich jedes Basiliskum", self.cli("analyze", video, "--min", 6))
        project = next(self.out.glob("uebung-groesser-*"))
        self.assertFalse(list(project.glob("*.wav")))

        srt = project / "transcript.srt"
        srt.write_text(srt.read_text(encoding="utf-8").replace("Basiliskum", "Basilikum"), encoding="utf-8")
        plan = self.cli("export", "--test", "entry", "--dry-run")
        self.assertIn("Warum geht eigentlich jedes Basilikum", plan)
        self.assertIn("Nebenwirkung: Variante B dauert", plan)
        self.assertEqual(list(project.glob("c01*")), [])

        self.cli("export", "--from", "0:06.5", "--to", "0:14", "--test", "headline", "--values", "-", "Größter Fehler?", "--draft")
        folder = next(project.glob("m*-headline"))
        m = manifest.read(folder / "manifest.json")
        self.assertEqual(manifest.problems(m, folder), [])
        self.assertTrue(m["transcript"]["corrected"])
        self.assertEqual([v["headline"] for v in m["variants"]], [None, "Größter Fehler?"])
        for v in m["variants"]:
            info = media.probe(folder / v["file"])
            self.assertEqual((info["width"], info["height"], info["video"], info["audio"], info["gps"]), (540, 960, "h264", "aac", False))
            self.assertAlmostEqual(info["duration"], v["length_s"], delta=.12)
            self.assertGreater(v["pauses_removed_s"], .5)
            self.assertTrue(all(v["checks"].values()))
        left = media.extract_audio(folder / m["variants"][0]["file"], self.tmp / "clip.wav")["silences"]
        self.assertLess(max((b - a for a, b in left if b < m["variants"][0]["length_s"] - .4), default=0), .6)

        same = ("export", "--from", "0:06.5", "--to", "0:14", "--test", "headline", "--values", "-", "Größter Fehler?", "--draft")
        self.assertIn("schon exportiert", self.cli(*same, code=2))
        self.assertIn("Entwurf", self.cli("review", "--ok", "all", "--by", "Test", code=10))
        self.assertIn("NICHT FREIGEGEBEN", (folder / "posting.md").read_text(encoding="utf-8"))
        self.assertEqual(metrics.experiments(self.data), {})  # drafts are not tracked

        metrics.register(self.data, m)
        for v, hold in zip(m["variants"], (50, 65)):
            self.cli("metrics", "add", v["metrics_id"], "--platform", "instagram", "--hours", 72, "--views", 800, "--hold3", hold)
        self.assertIn("B liegt 30 % vorn (Anteil über 3 Sekunden)", self.cli("metrics", "show"))
        self.assertIn("Nur Vorschau", self.cli("learn"))
        self.cli("learn", "--apply")
        self.assertEqual(len(manifest.read(self.data / "gelernt.json")["evidence"]), 1)

    def test_review_in_the_terminal(self):
        from tests.test_manifest_and_metrics import example
        folder = self.out / "talk-abc123" / "c01-style"
        folder.mkdir(parents=True)
        for name in ("A.mp4", "A.jpg", "B.mp4", "B.jpg"):
            (folder / name).write_bytes(b"x")
        manifest.write(folder / "manifest.json", example())
        terminal = mock.Mock(isatty=lambda: True)
        with mock.patch("sys.stdin", terminal), mock.patch("builtins.input", side_effect=["j"] * 2 + ["n", "Kundin"] + ["j"] * 3 + ["Paul"]):
            self.assertIn("voices: Problem: Kundin", self.cli("review", code=10))
        with mock.patch("sys.stdin", terminal), mock.patch("builtins.input", side_effect=["j"] * 6 + ["Paul"]):
            self.assertIn("Freigegeben von Paul", self.cli("review", "talk"))
        self.assertIn("**FREIGEGEBEN** von Paul", (folder / "posting.md").read_text(encoding="utf-8"))
        (folder / "B.mp4").unlink()
        self.assertIn("Datei fehlt: B.mp4", self.cli("review", code=3))

    def test_damaged_and_locked_files_are_explained(self):
        self.data.mkdir()
        (self.data / "gelernt.json").write_text("{", encoding="utf-8")
        self.assertIn("ist beschädigt", self.cli("learn", code=2))
        self.assertIn("Noch kein ausgewerteter Test", self.cli("--no-learned", "learn"))
        with mock.patch.object(metrics, "rows", side_effect=PermissionError(13, "gesperrt", "metriken.csv")):
            self.assertIn("in Excel", self.cli("--no-learned", "metrics", "show", code=1))

    def test_usage_mistakes(self):
        self.assertIn("Noch kein Projekt", self.cli("export", code=2))
        self.assertIn("Noch keine exportierten Tests", self.cli("metrics", "show"))
        self.assertIn("Noch kein ausgewerteter Test", self.cli("learn"))
        self.assertIn("gehören zusammen", self.cli("export", "--from", 3, code=2))


def captions_file(words):
    from clipfarm.text import to_srt
    return to_srt(words)


@unittest.skipUnless(FFMPEG, "FFmpeg required")
class TestPixels(unittest.TestCase):
    def test_rendered_text_stays_inside_the_safe_zone(self):
        """Render one frame per style with the worst words and measure where pixels really changed."""
        words = [{"word": "Pflanzgefäßentwässerungsöffnung", "start": 0, "end": 2}]
        cfg, (w, h) = settings(), (270, 480)
        _, top, bottom, _ = captions.area(cfg)
        with TemporaryDirectory() as tmp:
            for style in captions.STYLES:
                ass = captions.build(words, 2, style, "Warum hat kein Pflanzgefäß eine Entwässerungsöffnung?", cfg)
                (Path(tmp) / "c.ass").write_text(ass, encoding="utf-8")
                raw, _ = media.call(["-v", "error", "-f", "lavfi", "-i", "color=c=0x808080:s=1080x1920:r=10:d=2", "-ss", 1,
                                     "-vf", f"ass=c.ass,scale={w}:{h}", "-frames:v", 1, "-pix_fmt", "gray", "-f", "rawvideo",
                                     "pipe:1"], RenderFailed("Pixeltest"), cwd=tmp)
                self.assertEqual(len(raw), w * h)
                back = raw[0]
                changed = [(i % w * 4, i // w * 4) for i, p in enumerate(raw) if abs(p - back) > 25]
                xs, ys = [x for x, _ in changed], [y for _, y in changed]
                with self.subTest(style=style):
                    self.assertGreater(len([y for y in ys if y > 900]), 200, "caption is visible")
                    self.assertGreaterEqual(min(xs), cfg["safe_zone"]["left"] - 12)
                    self.assertLessEqual(max(xs), 1080 - cfg["safe_zone"]["right"] + 12)
                    self.assertGreaterEqual(min(ys), top - 8)
                    self.assertLessEqual(max(ys), bottom + 12)


class TestPublicRepository(unittest.TestCase):
    def test_no_code_can_publish_and_private_folders_are_ignored(self):
        root = Path(__file__).resolve().parent.parent
        code = "\n".join(p.read_text(encoding="utf-8") for p in (root / "clipfarm").glob("*.py"))
        self.assertIsNone(re.search(r"\b(requests|urllib|http\.client|socket|selenium|playwright)\b", code))
        ignored = (root / ".gitignore").read_text(encoding="utf-8").splitlines()
        for name in ("inbox/", "schnitt/", "daten/", "clipfarm.toml", "*.mp4", "*.mov", "*.webm", "*.mkv", "*.wav"):
            self.assertIn(name, ignored)


if __name__ == "__main__":
    unittest.main()
