"""Real files through FFmpeg: everything that can be wrong with a recording. Small synthetic material only."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from clipfarm import demo, manifest, media, pipeline, render, transcripts
from clipfarm.cli import main
from clipfarm.errors import InputProblem, ToolMissing
from tests.helpers import settings

try:
    media.ffmpeg()
    FFMPEG = True
except ToolMissing:
    FFMPEG = False


def finished(file):
    """Pretend the file was completed a while ago; fresh files are watched for a second."""
    os.utime(file, (file.stat().st_atime, file.stat().st_mtime - 60))
    return file


def make(target, *args):
    media.call(["-y", "-v", "error", *args, target], InputProblem("Testmaterial"))
    return finished(target)


PICTURE = ("-f", "lavfi", "-i", "testsrc2=s=160x90:r=10:d=8")
TONE = ("-f", "lavfi", "-i", "sine=frequency=300:duration=8")
SMALL = ("-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p")


@unittest.skipUnless(FFMPEG, "FFmpeg required")
class TestRecordings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.tmp = Path(cls.folder.name)
        cls.good = make(cls.tmp / "gut.mp4", *PICTURE, *TONE, *SMALL, "-metadata", "location=+53.5000+010.0000/",
                        "-movflags", "+faststart")

    def run_cli(self, *args):
        out, err, own = StringIO(), StringIO(), self.tmp / self._testMethodName
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--out", str(own / "schnitt"), "--data", str(own / "daten"), *map(str, args)])
        return code, out.getvalue(), err.getvalue()

    def expect(self, code, message, *args):
        found, _, err = self.run_cli(*args)
        self.assertEqual((found, message in err), (code, True), err)
        self.assertIn(f"FEHLER {code}:", err)

    def test_probe_reads_picture_sound_and_gps_flag(self):
        info = media.probe(self.good)
        self.assertEqual((info["width"], info["height"], info["audio"], info["gps"], info["hdr"]), (160, 90, "aac", True, False))
        self.assertAlmostEqual(info["duration"], 8, delta=.1)

    def test_upright_phone_video_is_recognised(self):
        turned = make(self.tmp / "hochkant.mp4", "-display_rotation", "90", "-i", self.good, "-c", "copy")
        info = media.probe(turned)
        self.assertEqual((info["width"], info["height"]), (90, 160))

    def test_iphone_hdr_is_recognised_and_keeps_its_brightness(self):
        hdr = make(self.tmp / "hdr.mp4", "-f", "lavfi", "-i", "color=black:s=160x90:r=10:d=1,format=yuv420p10le,geq=lum=721:cb=512"
                   ":cr=512,setparams=range=tv:color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc",
                   "-c:v", "libx265", "-preset", "ultrafast", "-x265-params", "log-level=none")
        info = media.probe(hdr)
        self.assertTrue(info["hdr"])
        plan, spec = {"segments": [(0, 1)], "length": 1, "beats": []}, {"layout": "crop", "focus": .5, "motion": "none"}
        chain = render.picture_chain(plan, spec, info, (90, 160)).replace("ass=captions.ass", "null")
        raw, _ = media.call(["-v", "error", "-i", hdr, "-filter_complex", chain, "-map", "[v]", "-frames:v", 1, "-f", "rawvideo",
                             "pipe:1"], InputProblem("HDR"))
        self.assertAlmostEqual(raw[90 * 80 + 45], 180, delta=12)  # 75 % signal is diffuse white in HLG

    def test_unusable_files_stop_with_exit_code_3(self):
        broken, empty, text = (self.tmp / n for n in ("kaputt.mp4", "leer.mp4", "notiz.txt"))
        broken.write_bytes(b"kein Video" * 500), empty.write_bytes(b""), text.write_text("x")
        self.expect(3, "beschädigt oder kein Video", "analyze", finished(broken))
        self.expect(3, "Datei ist leer", "analyze", empty)
        self.expect(3, "Kein unterstütztes Videoformat", "analyze", text)
        self.expect(3, "Datei nicht gefunden", "analyze", self.tmp / "fehlt.mp4")
        self.expect(3, "zu kurz", "analyze", make(self.tmp / "kurz.mp4", "-t", 2, "-i", self.good, "-c", "copy"))
        cut_off = self.tmp / "abgebrochen.mp4"  # no index at the end, as after a crash of the recording app
        whole = make(self.tmp / "ohne-index.mp4", "-i", self.good, "-c", "copy")
        cut_off.write_bytes(whole.read_bytes()[:whole.stat().st_size // 2])
        self.expect(3, "beschädigt", "analyze", finished(cut_off))

    def test_recording_in_progress_is_not_touched(self):
        growing = self.tmp / "laeuft.mp4"
        growing.write_bytes(self.good.read_bytes())
        with mock.patch.object(media.time, "sleep", lambda s: growing.write_bytes(growing.read_bytes() + b"mehr")):
            self.expect(3, "wird noch geschrieben", "analyze", growing)

    def test_incomplete_sichtfenster_transfer_is_noticed(self):
        size = self.good.stat().st_size
        name = "Sichtfenster-2026-12-25T10-00-00-000Z-1-{}B.mp4"
        for stated, problem in ((size, None), (size + 1, "Übertragung unvollständig")):
            copy = self.tmp / name.format(stated)
            copy.write_bytes(self.good.read_bytes())
            finished(copy)
            if problem:
                self.expect(3, problem, "analyze", copy)
            else:
                self.assertEqual(media.check_file(copy), copy)

    def test_missing_or_silent_sound_stops_with_exit_code_5(self):
        self.expect(5, "keine Tonspur", "analyze", make(self.tmp / "stumm.mp4", *PICTURE, *SMALL))
        quiet = make(self.tmp / "leise.mp4", *PICTURE, "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", 8, *SMALL)
        self.expect(5, "stumm", "analyze", quiet)

    def test_missing_tools_have_their_own_exit_codes(self):
        media.ffmpeg.cache_clear()
        self.addCleanup(media.ffmpeg.cache_clear)
        with mock.patch.dict(os.environ, {"CLIPFARM_FFMPEG": str(self.tmp / "nix.exe")}):
            self.expect(4, "CLIPFARM_FFMPEG", "analyze", self.good)
        media.ffmpeg.cache_clear()
        with mock.patch.object(transcripts.WhisperTranscriber, "installed", staticmethod(lambda: False)):
            self.expect(6, "nicht installiert", "analyze", self.good)

    def test_empty_transcript_and_missing_candidates(self):
        srt = self.tmp / "leer.srt"
        srt.write_text("")
        self.expect(7, "Keine Sprache erkannt", "analyze", self.good, "--transcript", srt)
        srt.write_text("1\n00:00:01,000 --> 00:00:04,000\nEin kurzer Satz.\n\n2\n00:00:05,500 --> 00:00:07,500\nUnd noch einer.\n")
        self.expect(8, "Keine zusammenhängende Aussage", "analyze", self.good, "--transcript", srt, "--min", 4.5, "--max", 5)
        code, out, _ = self.run_cli("analyze", self.good, "--min", 2.5, "--max", 5)  # the transcript is reused
        self.assertEqual(code, 0, out)
        self.assertIn("Transkript vorhanden", out)
        self.assertIn("GPS-Daten", out)

    def test_browser_recording_without_duration(self):
        webm = make(self.tmp / "browser.webm", *PICTURE, *TONE, "-c:v", "libvpx", "-deadline", "realtime", "-b:v", "100k",
                    "-c:a", "libopus", "-live", 1)
        info = media.probe(webm)
        self.assertIsNone(info["duration"])
        project = pipeline.analyze(webm, self.tmp / "web", settings(clip={"min_s": 3}), kind="mock", say=lambda t: None)
        self.assertAlmostEqual(pipeline.load(project)[0]["duration"], 8, delta=.2)

    def test_late_sound_keeps_the_clock_of_the_picture(self):
        late = make(self.tmp / "spaet.mkv", *PICTURE, "-itsoffset", 2, *TONE, "-map", "0:v", "-map", "1:a", *SMALL, "-c:a", "aac")
        sound = media.extract_audio(late, self.tmp / "spaet.wav")
        self.assertAlmostEqual(sound["silences"][0][0], 0, delta=.05)
        self.assertAlmostEqual(sound["silences"][0][1], 2, delta=.1)

    def test_pauses_are_found_where_nobody_speaks(self):
        video = finished(demo.make_recording(self.tmp / "probe", 10, size="160x90"))
        words = transcripts.MockTranscriber().transcribe({"duration": 10})["words"]
        found = media.extract_audio(video, self.tmp / "probe.wav")["silences"]
        pause = next((a["end"], b["start"]) for a, b in zip(words, words[1:]) if b["start"] - a["end"] > .9)
        self.assertTrue(any(abs(a - pause[0]) < .1 and abs(b - pause[1]) < .1 for a, b in found), (pause, found))

    def test_folder_continues_after_a_broken_file_and_skips_finished_ones(self):
        inbox = self.tmp / "inbox"
        inbox.mkdir()
        self.expect(3, "Keine Videos", "analyze", inbox)
        (inbox / "a-kaputt.mp4").write_bytes(b"x" * 100)
        (inbox / "b-gut.mp4").write_bytes(self.good.read_bytes() + b"\0")
        finished(inbox / "a-kaputt.mp4"), finished(inbox / "b-gut.mp4")
        args = ("analyze", inbox, "--transcriber", "mock", "--min", 3, "--max", 7)
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 3)
        self.assertIn("a-kaputt.mp4", err)
        self.assertIn("Details:", out)
        (inbox / "b-gut.mp4").rename(inbox / "c-neuer-name.mp4")
        self.assertIn("c-neuer-name.mp4: schon ausgewertet als b-gut-", self.run_cli(*args)[1])
        self.assertEqual(self.known_path(), (inbox / "c-neuer-name.mp4").resolve())
        (inbox / "c-neuer-name.mp4").rename(inbox / "d-verschoben.mp4")
        self.run_cli("analyze", inbox / "d-verschoben.mp4", "--min", 3, "--max", 7)
        self.assertEqual(self.known_path(), (inbox / "d-verschoben.mp4").resolve())
        with mock.patch.object(pipeline, "LONGEST_PATH", 60):
            self.expect(2, "Speicherpfad ist zu lang", "export", "--dry-run")

    def known_path(self):
        """Where the one and only project expects its recording."""
        project, = (self.tmp / self._testMethodName / "schnitt").iterdir()
        return Path(manifest.read(project / "aufnahme.json")["path"])


if __name__ == "__main__":
    unittest.main()
