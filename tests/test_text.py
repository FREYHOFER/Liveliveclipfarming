import math
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unicodedata
import unittest
from unittest import mock

from clipfarm import transcripts
from clipfarm.errors import InputProblem, TranscriberMissing
from clipfarm.text import apply_edits, clean, headline, join_tokens, parse_cues, sentences, slug, snap, spread, text_of, to_srt
from tests.helpers import speech


class TestSentences(unittest.TestCase):
    def test_dates_and_abbreviations_do_not_end_a_sentence(self):
        words = speech("Am 25. Dezember kommen z.B. viele Leute. Danach ist Ruhe.")
        self.assertEqual([text_of(s) for s in sentences(words)],
                         ["Am 25. Dezember kommen z.B. viele Leute.", "Danach ist Ruhe."])

    def test_short_questions_stay_whole_and_long_openings_are_cut(self):
        question = "Warum geht eigentlich jedes Basilikum nach drei Wochen ein?"
        self.assertEqual(headline(speech(question)), question)
        self.assertTrue(headline(speech("eins zwei drei vier fünf sechs sieben " + "sehrlangeswort " * 9)).endswith(" …"))


class TestClean(unittest.TestCase):
    def test_decomposed_umlauts_become_single_characters(self):
        word = clean([{"word": unicodedata.normalize("NFD", "Übergröße"), "start": 0, "end": 1}])[0]["word"]
        self.assertEqual((word, len(word)), ("Übergröße", 9))

    def test_times_are_finite_increasing_and_inside_the_recording(self):
        broken = [("a", 0, 5), ("b", 1, 0.5), ("c", math.nan, 2), ("♪", 1, 2), ("d", 1, 2), ("e", 9.5, 12), ("f", 99, 100)]
        words = clean([{"word": w, "start": a, "end": b} for w, a, b in broken], duration=10)
        self.assertEqual([w["word"] for w in words], ["a", "b", "d", "e"])
        for left, right in zip(words, words[1:]):
            self.assertLess(left["start"], right["start"])
            self.assertLessEqual(left["end"], right["start"])
        self.assertLessEqual(words[-1]["end"], 10)

    def test_corrections_keep_punctuation(self):
        words = clean(speech("„Klipp“, sagt der Klipp-Schneider: klipp!"), corrections={"Klipp": "Clip"})
        self.assertEqual(text_of(words), "„Clip“, sagt der Klipp-Schneider: Clip!")


class TestSnap(unittest.TestCase):
    def test_stretched_words_return_to_the_measured_sound(self):
        words = [{"word": w, "start": a, "end": b} for w, a, b in (("Eins.", 0, 2), ("Zwei", 2, 4), ("leise", 6.1, 6.4))]
        moved = snap(words, [[.5, 3.5], [6, 7]])
        self.assertEqual([(w["start"], w["end"]) for w in moved], [(0, .55), (3.45, 4), (6.1, 6.4)])
        self.assertEqual(snap(words, []), words)


class TestSubtitles(unittest.TestCase):
    def test_srt_round_trip_keeps_text_and_sentence_times(self):
        words = speech("Größe zählt. Straßen auch!", 1, pause=1)
        self.assertEqual([(round(a, 2), text) for a, _, text in parse_cues(to_srt(words))],
                         [(1.0, "Größe zählt."), (2.8, "Straßen auch!")])

    def test_vtt_with_markup_and_without_hours(self):
        raw = "WEBVTT\n\nid-1\n00:01.500 --> 00:03.000 align:start\n<v Paul>Hallo <i>schöne</i>\nWelt</v>\n"
        self.assertEqual(parse_cues(raw), [(1.5, 3.0, "Hallo schöne Welt")])

    def test_old_windows_subtitles_keep_their_umlauts(self):
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "alt.srt"
            file.write_bytes("1\r\n00:00:01,000 --> 00:00:03,000\r\nGrüße aus Köln\r\n".encode("cp1252"))
            result = transcripts.FileTranscriber(file).transcribe({}, "de")
        self.assertEqual(text_of(result["words"]), "Grüße aus Köln")
        self.assertFalse(result["synthetic"])

    def test_spread_gives_long_words_more_time_and_stays_inside(self):
        words = spread("Ja Pflanzgefäßentwässerungsöffnung", 2, 4)
        self.assertGreater(words[1]["end"] - words[1]["start"], 3 * (words[0]["end"] - words[0]["start"]))
        self.assertLessEqual(words[1]["end"], 4)

    def test_corrected_words_change_while_all_others_keep_their_times(self):
        words = speech("Der fertige Klipp ist da. Alles gut.", pause=1)
        cues = parse_cues(to_srt(words).replace("Klipp ist", "Clip ist jetzt").replace("Alles gut.", ""))
        edited = apply_edits(words, cues)
        self.assertEqual(text_of(edited), "Der fertige Clip ist jetzt da.")
        self.assertEqual([edited[0], edited[1], edited[-1]], [words[0], words[1], words[4]])
        self.assertEqual(edited[2]["start"], words[2]["start"])


class TestTranscribers(unittest.TestCase):
    def test_choice_prefers_a_neighbouring_file_and_never_invents_text(self):
        with TemporaryDirectory() as tmp:
            video = Path(tmp) / "talk.mp4"
            self.assertIsInstance(transcripts.choose(video), transcripts.WhisperTranscriber)
            video.with_suffix(".srt").write_text("x")
            self.assertIsInstance(transcripts.choose(video), transcripts.FileTranscriber)
            self.assertIsInstance(transcripts.choose(video, "mock"), transcripts.MockTranscriber)

    def test_mock_is_repeatable_and_marked(self):
        first, second = (transcripts.MockTranscriber().transcribe({"duration": 30}) for _ in range(2))
        self.assertEqual(first, second)
        self.assertTrue(first["synthetic"])
        self.assertLessEqual(first["words"][-1]["end"], 30)

    def test_missing_whisper_or_model_explains_the_next_step(self):
        adapter = transcripts.WhisperTranscriber(model="gibt-es-nicht")
        for installed, message in ((False, "nicht installiert"), (True, "liegt nicht auf diesem PC")):
            with mock.patch.object(transcripts.WhisperTranscriber, "installed", staticmethod(lambda: installed)):
                with self.assertRaisesRegex(TranscriberMissing, message) as caught:
                    adapter.load()
                self.assertIn("--download-model", caught.exception.hint)

    def test_json_from_other_whisper_tools(self):
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "t.json"
            file.write_text('{"segments": [{"words": [{"word": " Hallo", "start": 0, "end": 1}]}]}', encoding="utf-8")
            self.assertEqual(clean(transcripts.FileTranscriber(file).transcribe({})["words"])[0]["word"], "Hallo")
            for broken in ("{", '{"words": [{"word": "x"}]}', "[1]"):
                file.write_text(broken, encoding="utf-8")
                with self.assertRaises(InputProblem):
                    transcripts.FileTranscriber(file).transcribe({})

    def test_long_recordings_are_divided_inside_pauses_without_gaps(self):
        parts = transcripts.pieces(1500, [[290, 290.4], [310, 314], [640, 641]])
        self.assertEqual(parts[0], (0.0, 312.0))
        self.assertEqual(parts[1], (312.0, 640.5))
        self.assertEqual(parts[-1][1], 1500)
        for left, right in zip(parts, parts[1:]):
            self.assertEqual(left[1], right[0])
        self.assertEqual(transcripts.pieces(200, []), [(0.0, 200)])

    def test_whisper_credits_are_removed_and_reported(self):
        words = speech("Echter Satz. Untertitel der Amara.org-Community. Noch einer.")
        kept, removed = transcripts.drop_invented(words)
        self.assertEqual(text_of(kept), "Echter Satz. Noch einer.")
        self.assertEqual(len(removed), 1)

    def test_token_confidence_marks_words_to_check(self):
        tokens = [SimpleNamespace(word=w, start=i, end=i + 1, probability=p)
                  for i, (w, p) in enumerate([(" gute", .9), (" pü", .4), ("cher", .8)])]
        self.assertEqual(transcripts.unsure(join_tokens(tokens)), ["0:01 pücher"])

    def test_whisper_pieces_are_shifted_and_resumed(self):
        try:
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("numpy kommt mit faster-whisper")
        import wave
        calls = []

        class Model:
            def transcribe(self, sound, **options):
                calls.append(len(sound))
                word = SimpleNamespace(word=" Wort", start=1.0, end=1.5, probability=.9)
                return [SimpleNamespace(words=[word])], SimpleNamespace(language="de")

        with TemporaryDirectory() as tmp:
            wav, progress = Path(tmp) / "a.wav", Path(tmp) / "teil.json"
            with wave.open(str(wav), "wb") as f:
                f.setnchannels(1), f.setsampwidth(2), f.setframerate(100)
                f.writeframes(bytes(2 * 100 * 700))
            audio = {"wav": wav, "duration": 700, "silences": []}
            adapter = transcripts.WhisperTranscriber(progress=progress, say=lambda text: None)
            with mock.patch.object(adapter, "load", Model):
                result = adapter.transcribe(audio, "de")
                self.assertEqual([w["start"] for w in result["words"]], [1.0, 301.0, 601.0][:len(calls)])
                again = len(calls)
                self.assertEqual(adapter.transcribe(audio, "de"), result)
        self.assertEqual(len(calls), again)
        self.assertGreater(again, 1)


class TestSlug(unittest.TestCase):
    def test_file_names_are_safe_on_every_system(self):
        self.assertEqual(slug("Größe: Übung/№1 "), "groesse-uebung-no1")
        self.assertEqual(slug("???"), "aufnahme")


if __name__ == "__main__":
    unittest.main()
