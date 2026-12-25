import copy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from clipfarm import manifest, metrics, posting, variants
from clipfarm.errors import UsageProblem
from tests.helpers import settings, speech


def example(test="style", name="talk-abc123-c01-style", opening=({}, {})):
    """A valid manifest without rendering anything."""
    words = speech("Heute zeige ich dir etwas. Warum hat der Topf kein Loch? Ohne Loch ertrinken die Wurzeln. Fertig ist es.", 1, .5)
    specs = variants.build(words, words, 60, test, settings())
    base = {"question": 0.0, "hook_phrase": 0.0, "backref": 0.0}
    return {
        "schema": manifest.SCHEMA, "experiment": name, "created": manifest.now(), "draft": False,
        "transcript": {"provider": "file.srt", "synthetic": False, "corrected": False, "text": "", "unsure": ["0:12 pücher"]},
        "test": {"variable": test, "hypothesis": variants.hypothesis(test, specs), "metrics": variants.TESTS[test]["metrics"],
                 "decision": {"min_views": 300, "min_lift": .1, "max_hours_apart": 12}},
        "side_effects": [], "variants": [{
            "id": s["id"], "metrics_id": f"{name}-{s['id']}", "control": s["id"] == "A", "value": s["value"], "hook": "Hook",
            "length_s": 10.0, "file": f"{s['id']}.mp4", "cover": f"{s['id']}.jpg", "cover_at_s": 1.0,
            "settings": {f: s[f] for f in variants.FIELDS}, "opening": base | opening[i]} for i, s in enumerate(specs)],
        "post": {"caption": posting.caption_draft(["warum?", "Darum."]), "hashtags": ["#[THEMA]"]},
        "review": manifest.open_review(), "release": {"status": "blocked"}}


class TestReview(unittest.TestCase):
    everything = {k: ("ok", "") for k in manifest.REVIEW}

    def test_release_needs_every_point_and_a_name(self):
        m = example()
        self.assertEqual(len(manifest.blockers(m)), 6)
        with self.assertRaisesRegex(UsageProblem, "wer geprüft hat"):
            manifest.answer(m, self.everything, " ")
        manifest.answer(m, {"faces": ("ok", "")}, "Paul")
        self.assertEqual((m["review"]["status"], m["release"]["status"]), ("open", "blocked"))
        manifest.answer(m, self.everything, "Paul")
        self.assertEqual((m["review"]["status"], m["release"]["status"]), ("ok", "released"))
        manifest.answer(m, {"voices": ("problem", "Kundin im Hintergrund")}, "Paul")
        self.assertEqual(m["release"]["status"], "blocked")
        self.assertIn("Kundin im Hintergrund", manifest.blockers(m)[0])
        with self.assertRaisesRegex(UsageProblem, "wetter"):
            manifest.answer(m, {"wetter": ("ok", "")}, "Paul")

    def test_invented_transcripts_and_drafts_are_never_released(self):
        for change in ("draft", "synthetic"):
            m = example()
            m["draft"] = change == "draft"
            m["transcript"]["synthetic"] = change == "synthetic"
            manifest.answer(m, self.everything, "Paul")
            self.assertEqual(m["release"]["status"], "blocked")

    def test_manipulated_manifest_is_noticed(self):
        self.assertEqual(manifest.problems(example()), [])
        for change, message in ((lambda m: m["variants"][1]["settings"].update(motion="punch"), "statt nur"),
                                (lambda m: m["variants"][1].update(metrics_id=m["variants"][0]["metrics_id"]), "eindeutig"),
                                (lambda m: m["test"].update(hypothesis=" "), "Hypothese"),
                                (lambda m: m["review"]["items"].pop("music"), "Prüfpunkte"),
                                (lambda m: m.update(schema="alt"), "Format")):
            m = copy.deepcopy(example())
            change(m)
            self.assertIn(message, " ".join(manifest.problems(m)))
        with TemporaryDirectory() as tmp:
            self.assertIn("Datei fehlt: A.mp4", manifest.problems(example(), Path(tmp)))

    def test_posting_package_has_everything_for_posting_by_hand(self):
        m = example()
        text = posting.package(m)
        for part in ("NICHT FREIGEGEBEN", "A.mp4", "B.jpg", "Einziger Unterschied: **Caption-Stil**", "#[THEMA]", "> Warum?",
                     "0:12 pücher", "metrics add talk-abc123-c01-style-B", "Musik", "Trial Reel", "- [ ] Gesichter"):
            self.assertIn(part, text)
        manifest.answer(m, self.everything, "Paul")
        self.assertIn("**FREIGEGEBEN** von Paul", posting.package(m))
        self.assertIn("- [x] Gesichter", posting.package(m))


class TestMetrics(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data, self.cfg = Path(folder.name) / "daten", settings()

    def register(self, *args, **options):
        m = example(*args, **options)
        metrics.register(self.data, m)
        return m["experiment"]

    def enter(self, name, a, b, platform="tiktok", views=1000, hours=(72, 72), **more):
        for variant, watch, at in (("A", a, hours[0]), ("B", b, hours[1])):
            metrics.add(self.data, f"{name}-{variant}", platform, at, views, watch_s=watch, **more)

    def result(self, name):
        return metrics.evaluate(metrics.experiments(self.data)[name], metrics.rows(self.data), self.cfg["decision"])[0]

    def test_winner_tie_and_too_little_data(self):
        name = self.register()
        metrics.add(self.data, f"{name}-A", "tiktok", 24, 900, watch_s=5)
        self.assertIn("Variante B fehlen", self.result(name)["why"])
        self.enter(name, 5, 6, views=200)
        self.assertIn("Zu wenig Views", self.result(name)["why"])
        self.enter(name, 5, 6, hours=(73, 100))
        self.assertIn("auseinander", self.result(name)["why"])
        self.enter(name, 5, 5.2, hours=(101, 101))
        self.assertEqual(self.result(name)["status"], "tie")
        self.enter(name, 5, 6, hours=(120, 120))
        self.assertEqual((self.result(name)["winner"], self.result(name)["lift"]), ("B", .2))

    def test_impossible_numbers_are_refused(self):
        name = self.register()
        for wrong in ({"views": -1}, {"views": 10, "likes": 11}, {"views": 900, "watch_s": 7200}, {"views": 900, "hold3": .6}):
            with self.subTest(wrong), self.assertRaises(UsageProblem):
                metrics.add(self.data, f"{name}-A", "tiktok", 24, **wrong)
        with self.assertRaisesRegex(UsageProblem, "Unbekannte Metrik-ID"):
            metrics.add(self.data, "gibt-es-nicht-A", "tiktok", 24, 100)
        self.assertEqual(metrics.rows(self.data), [])

    def test_table_saved_by_german_excel_still_works(self):
        name = self.register()
        self.enter(name, 5.5, 6.5)
        file = self.data / "metriken.csv"
        text = file.read_text(encoding="utf-8").replace(",", ";").replace("5.5", "5,5")
        file.write_text(text, encoding="utf-8-sig")
        self.assertEqual(metrics.rows(self.data)[0]["watch_s"], 5.5)
        self.enter(name, 5, 9, hours=(96, 96))
        self.assertEqual(self.result(name)["values"], {"A": 5, "B": 9})
        file.write_text(text.replace("5,5", "viel"), encoding="utf-8")
        with self.assertRaisesRegex(UsageProblem, "Zeile 2"):
            metrics.rows(self.data)

    def test_style_results_shift_styles_carefully(self):
        self.enter(self.register(name="x-c01-style"), 5, 7)
        once = metrics.learn(self.data, self.cfg)
        self.assertTrue(1 < once["styles"]["balken"] < 1.1 and .9 < once["styles"]["pop"] < 1)
        for i in range(2, 9):
            self.enter(self.register(name=f"x-c0{i}-style"), 5, 7)
        often = metrics.learn(self.data, self.cfg)["styles"]
        self.assertTrue(once["styles"]["balken"] < often["balken"] <= metrics.LIMITS[1])

    def test_entry_results_change_only_criteria_that_differed(self):
        name = self.register("entry", "x-c01-entry", ({"backref": 1.0}, {"question": 1.0}))
        self.enter(name, 5, 7)
        found = metrics.learn(self.data, self.cfg)["criteria"]
        self.assertGreater(found["question"], 1)   # the question won: worth more
        self.assertGreater(found["backref"], 1)    # the unclear start lost: penalised more
        self.assertNotIn("hook_phrase", found)

    def test_hand_picked_winner_counts_and_can_overrule_numbers(self):
        name = self.register()
        self.enter(name, 5, 7)
        metrics.set_winner(self.data, name, "A", "passt besser zu mir")
        found = metrics.learn(self.data, self.cfg)
        self.assertGreater(found["styles"]["pop"], 1)
        self.assertTrue(found["evidence"][0]["manual"])
        with self.assertRaises(UsageProblem):
            metrics.set_winner(self.data, name, "C", "")

    def test_length_tests_use_interactions_per_view(self):
        name = self.register("length", "x-c01-length")
        metrics.add(self.data, f"{name}-A", "tiktok", 72, 1000, watch_s=9, likes=20, shares=1)
        metrics.add(self.data, f"{name}-B", "tiktok", 72, 2000, watch_s=5, likes=60, shares=8, follows=2)
        self.assertEqual((self.result(name)["metric"], self.result(name)["values"]), ("engagement", {"A": 23, "B": 47}))

    def test_next_test_is_the_least_explored_one(self):
        self.assertEqual(metrics.next_test(self.data), "entry")
        self.register("entry", "x-c01-entry")
        self.assertEqual(metrics.next_test(self.data), "style")


if __name__ == "__main__":
    unittest.main()
