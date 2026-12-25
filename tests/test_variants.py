import unittest

from clipfarm import render, variants
from clipfarm.errors import UsageProblem
from tests.helpers import settings, speech

TEXT = ("Heute zeige ich dir etwas. Das ist ein ganz normaler Topf. Warum hat er unten kein Loch? "
        "Ohne Loch ertrinken die Wurzeln. Also nimm immer einen Topf mit Loch.")


class TestOneVariable(unittest.TestCase):
    words = speech(TEXT, 1, pause=.3)

    def build(self, test, **options):
        cfg = options.pop("cfg", None) or settings()
        return variants.build(self.words, self.words, 60, test, cfg, **options)

    def test_every_test_changes_exactly_one_setting(self):
        for test, info in variants.TESTS.items():
            with self.subTest(test):
                a, b = self.build(test)
                self.assertEqual([f for f in variants.FIELDS if a[f] != b[f]], [info["field"]])
                self.assertEqual((a["id"], b["id"]), ("A", "B"))
                self.assertGreater(len(variants.hypothesis(test, [a, b])), 40)
        self.assertIn("“ statt ohne Überschrift bleiben", variants.hypothesis("headline", self.build("headline")))

    def test_two_changes_or_none_are_refused(self):
        a, b = self.build("style")
        with self.assertRaisesRegex(UsageProblem, "motion, style|style, motion"):
            variants.only_difference([a, b | {"motion": "none"}], "style")
        with self.assertRaisesRegex(UsageProblem, "nichts"):
            variants.only_difference([a, a | {"id": "B"}], "style")
        with self.assertRaisesRegex(UsageProblem, "nichts"):
            self.build("headline", values=["Gleich", "Gleich"])

    def test_entry_starts_at_the_strongest_later_sentence_without_headline(self):
        a, b = self.build("entry")
        self.assertEqual(b["words"][0]["word"], "Warum")
        self.assertEqual((a["end"], a["title"], b["title"]), (b["end"], None, None))

    def test_shorter_version_ends_on_a_sentence(self):
        a, b = self.build("length")
        self.assertLess(b["end"], a["end"])
        self.assertTrue(b["words"][-1]["word"].endswith((".", "?")))

    def test_up_to_four_values(self):
        specs = self.build("style", values=["wucht", "pop", "balken"])
        self.assertEqual([(s["id"], s["style"]) for s in specs], [("A", "wucht"), ("B", "pop"), ("C", "balken")])
        self.assertEqual([s["title"] for s in self.build("headline", values=["-", "Eins", "Zwei"])], [None, "Eins", "Zwei"])
        for wrong in (["pop"], ["pop", "bunt"]):
            with self.assertRaises(UsageProblem):
                self.build("style", values=wrong)

    def test_impossible_tests_are_explained(self):
        single = speech("Nur ein einziger Satz ohne weiteres Ende hier.", 1)
        for test in ("entry", "length"):
            with self.assertRaisesRegex(UsageProblem, "gibt es kein"):
                variants.build(single, single, 60, test, settings())

    def test_learned_style_becomes_control_and_untested_style_challenges(self):
        cfg = settings()
        cfg["learned"] = {"criteria": {}, "styles": {"balken": 1.1, "pop": .9}, "tests": {"balken": 1, "pop": 1}}
        self.assertEqual([s["style"] for s in self.build("style", cfg=cfg)], ["balken", "wucht"])

    def test_clip_never_contains_a_piece_of_the_next_word(self):
        words = speech("eins zwei drei vier", 1)
        start, end = variants.span(words[1:3], words, 60)
        self.assertGreaterEqual(start, words[0]["end"])
        self.assertLessEqual(end, words[3]["start"])
        self.assertEqual(variants.span(words, words, 60), (.85, round(words[-1]["end"] + .35, 3)))


class TestCutPlan(unittest.TestCase):
    words = speech("Erster Satz hier. Zweiter Satz da.", 1, pause=2)
    gap = [words[2]["end"], words[3]["start"]]

    def test_pause_is_cut_only_where_it_is_also_quiet(self):
        segments = render.keep(self.words, .85, 6, [self.gap], .7)
        self.assertEqual(len(segments), 2)
        self.assertAlmostEqual(segments[1][0] - segments[0][1], self.gap[1] - self.gap[0] - 2 * render.PAUSE_LEFT, delta=.04)
        self.assertEqual(len(render.keep(self.words, .85, 6, [], .7)), 1)  # laughter or music: not silent
        self.assertEqual(len(render.keep(self.words, .85, 6, [self.gap], 5)), 1)

    def test_segments_are_whole_frames(self):
        for a, b in render.keep(self.words, .85, 6, [self.gap], .7):
            self.assertAlmostEqual((b - a) * 30, round((b - a) * 30), places=6)

    def test_captions_move_with_the_cut(self):
        spec = {"words": self.words, "start": .85, "end": 6, "style": "pop", "title": None, "cut_pauses": True}
        cut = render.plan(spec, [self.gap], settings())
        whole = render.plan(spec | {"cut_pauses": False}, [self.gap], settings())
        self.assertAlmostEqual(whole["length"] - cut["length"], cut["removed"], delta=.04)
        self.assertAlmostEqual(cut["words"][3]["start"] - cut["words"][2]["end"], 2 * render.PAUSE_LEFT, delta=.05)
        self.assertEqual(cut["words"][0]["start"], whole["words"][0]["start"])
        self.assertEqual(len(cut["beats"]), 1)

    def test_first_caption_starts_with_a_capital(self):
        spec = {"words": speech("warum nicht?", 1), "start": .9, "end": 2, "style": "pop", "title": None, "cut_pauses": True}
        self.assertEqual(render.plan(spec, [], settings())["words"][0]["word"], "Warum")
        self.assertEqual(spec["words"][0]["word"], "warum")

    def test_camera_moves(self):
        self.assertIsNone(render.zoom("none", 5, [1]))
        self.assertIn("n/150", render.zoom("push", 5, []))
        self.assertEqual(render.zoom("punch", 5, [1, 2, 3]).count("gte"), 2)
        self.assertIsNone(render.zoom("punch", 5, []))


if __name__ == "__main__":
    unittest.main()
