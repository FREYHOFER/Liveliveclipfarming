"""Run with python -m unittest test_render_cut. No API credentials or network."""
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from render_cut import bounds, render


class TestRender(unittest.TestCase):
    def test_bad_ranges(self):
        for a, b in [(-1, 1), (2, 1), (1, 1), (0, 3), (False, 1), (0, float("nan"))]:
            with self.subTest(a=a, b=b), self.assertRaises(ValueError):
                bounds({"start": a, "end": b}, 2)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_export_and_protection(self):
        with TemporaryDirectory() as tmp:
            src, edits, dst = (Path(tmp) / s for s in ("input.mp4", "cuts.json", "result.mp4"))
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=128x72:r=25:d=2",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                "-c:v", "libx264", "-c:a", "aac", str(src)
            ], check=True)
            data = {"duration": 2, "cuts": [{"start": .4, "end": 1.2}],
                    "draft": {"start": 0, "end": 1.6}}
            edits.write_text(json.dumps(data))
            for bad in (0, 2):
                with self.assertRaises(ValueError):
                    render(src, edits, dst, bad)
            for version, expected in ((1, .8), (None, 1.6)):
                render(src, edits, dst, version)
                info = json.loads(subprocess.check_output([
                    "ffprobe", "-v", "error", "-of", "json", "-show_streams", str(dst)
                ]))["streams"]
                self.assertEqual([x["codec_name"] for x in info], ["h264", "aac"])
                for stream in info:
                    self.assertAlmostEqual(float(stream["duration"]), expected, delta=.041)
                with self.assertRaises(ValueError):
                    render(src, edits, dst)
                dst.unlink()
            data["duration"] = 20
            edits.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                render(src, edits, dst)
            self.assertFalse(dst.exists())
