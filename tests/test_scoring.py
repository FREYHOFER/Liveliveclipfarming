from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from clipfarm import config, scoring
from clipfarm.errors import NoCandidates, UsageProblem
from tests.helpers import settings, speech

QUESTION = "Warum kauft eigentlich niemand dieses Buch? Es ist wirklich gut geschrieben und spannend."
PLAIN = "Heute ist ein ganz normaler Tag im Laden. Wir räumen ein paar Kisten in das Lager."


class TestScore(unittest.TestCase):
    def test_every_point_can_be_recalculated(self):
        points, best, rows = scoring.score(speech(QUESTION), settings())
        self.assertEqual({r["id"] for r in rows}, set(settings()["weights"]))
        self.assertAlmostEqual(points, sum(r["value"] * r["weight"] * r["factor"] for r in rows), delta=.06)
        self.assertLessEqual(points, best)
        text = scoring.explain(rows)
        self.assertIn("+3,0 Öffnet mit einer Frage („Warum kauft eigentlich niemand dieses Buch?“)", text)
        self.assertIn("Hook-Wort ganz vorn („warum“)", text)

    def test_hook_words_match_whole_words_and_wildcards(self):
        def hook(text):
            return dict(scoring.judge(speech(text), settings()))["hook_phrase"][1]
        self.assertEqual(hook("Wieder ein Tag im Laden."), "")
        self.assertEqual(hook("Fehlern begegnet man täglich."), "„fehlern“")
        self.assertEqual(hook("Stell dir das vor."), "„stell dir“")

    def test_tiny_questions_do_not_count_as_a_hook(self):
        self.assertEqual(scoring.judge(speech("Okay? Dann fangen wir mal an."), settings())["question"][0], 0)

    def test_unclear_reference_costs_points_unless_it_is_a_hook(self):
        def lost(text):
            return scoring.judge(speech(text), settings())["backref"][0]
        self.assertEqual(lost("Deshalb machen wir das so."), 1)
        self.assertEqual(lost("Das Problem kennt jeder."), 0)
        self.assertEqual(lost("Das glaubst du nicht?"), 0)

    def test_preferences_change_the_ranking(self):
        words = speech(QUESTION, 0) + speech(PLAIN, 30)
        short = {"min_s": 4, "max_s": 8}
        self.assertIn("Warum", scoring.candidates(words, settings(clip=short))[0]["hook"])
        cfg = settings(clip=short, preferences={"topics": ["kiste*"]}, weights={"topic": 9})
        self.assertIn("normaler Tag", scoring.candidates(words, cfg)[0]["hook"])
        cfg = settings(clip=short, preferences={"exclude": ["buch"]})
        self.assertNotIn("Buch", " ".join(c["text"] for c in scoring.candidates(words, cfg)))

    def test_learned_factor_is_visible_in_the_breakdown(self):
        cfg = settings()
        cfg["learned"]["criteria"]["question"] = 1.2
        row = next(r for r in scoring.score(speech(QUESTION), cfg)[2] if r["id"] == "question")
        self.assertEqual((row["factor"], row["points"]), (1.2, 3.6))

    def test_suggestions_do_not_overlap_and_respect_the_limits(self):
        cfg = settings(clip={"min_s": 5, "max_s": 9, "top": 4})
        found = sorted(scoring.candidates(speech(f"{PLAIN} {QUESTION} " * 4), cfg), key=lambda c: c["start"])
        self.assertGreater(len(found), 1)
        for c in found:
            self.assertTrue(5 <= c["length_s"] <= 9)
        for left, right in zip(found, found[1:]):
            self.assertLessEqual(left["end"], right["start"])

    def test_no_candidate_says_why(self):
        far_apart = speech("Kurzer Satz hier.", 0) + speech("Noch einer dort.", 100)
        with self.assertRaisesRegex(NoCandidates, "zwischen 10 und 30") as caught:
            scoring.candidates(far_apart, settings())
        self.assertIn("--from", caught.exception.hint)
        with self.assertRaisesRegex(NoCandidates, "ausgeschlossene"):
            scoring.candidates(speech(QUESTION), settings(clip={"min_s": 3}, preferences={"exclude": ["*"]}))


class TestConfig(unittest.TestCase):
    def load(self, text):
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "clipfarm.toml"
            file.write_text(text, encoding="utf-8")
            return config.load(file)

    def test_own_values_replace_only_what_they_name(self):
        cfg = self.load('[weights]\nquestion = 5\n[transcript]\ncorrections = { Klipp = "Clip" }\n')
        self.assertEqual((cfg["weights"]["question"], cfg["weights"]["number"]), (5, 1.5))
        self.assertEqual(cfg["transcript"]["corrections"], {"Klipp": "Clip"})

    def test_mistakes_are_named(self):
        for text, message in (('[weights]\nfrage = 1', "weights.frage"), ('[weights]\nquestion = "viel"', "falschen Typ"),
                              ("[clip]\nmin_s = 40", "min_s <= max_s"), ('[style]\ncaption = "bunt"', "style.caption"),
                              ('[style]\naccent = "gelb"', "#RRGGBB"), ("[clip", "nicht lesbar")):
            with self.subTest(text), self.assertRaisesRegex(UsageProblem, message):
                self.load(text)


if __name__ == "__main__":
    unittest.main()
