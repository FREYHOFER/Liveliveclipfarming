import re
import unittest

from clipfarm import captions
from tests.helpers import settings, speech

LONG = ("Pflanzgefäßentwässerungsöffnung.", "Donaudampfschifffahrtsgesellschaftskapitän",
        "Donau-Dampfschiff-Fahrtsgesellschaftsbücher?", "Rindfleischetikettierungsüberwachungsaufgabenübertragungsgesetz",
        "Rhythmusübungsstück", "Straßenbahnhaltestelle", "Mmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmm")


def spoken(ass, style):
    """Visible text of all caption events, without tags and drawings."""
    rows = [r.split(",,0,0,0,,", 1)[1] for r in ass.splitlines() if r.startswith("Dialogue") and f",{style}," in r]
    return [re.sub(r"\{[^}]*\}", "", r) for r in rows if r"\p1" not in r]


class TestLayout(unittest.TestCase):
    def test_long_words_fit_and_lose_no_letter(self):
        room = captions.area(settings())[3]
        for style, look in captions.STYLES.items():
            for word in LONG:
                with self.subTest(style=style, word=word):
                    width = room / look["grow"]
                    size, rows = captions.fit([word], look["font"], look["size"], look["floor"], width, look["lines"])
                    parts = [t for row in rows for _, t in row]
                    self.assertGreaterEqual(size, look["floor"])
                    for row in rows:
                        self.assertLessEqual(captions.width_of(" ".join(t for _, t in row), look["font"], size), width + .5)
                    self.assertEqual("".join(p.removesuffix("-") for p in parts).replace("-", ""), word.replace("-", ""))

    def test_compounds_are_divided_at_their_joints(self):
        self.assertEqual(captions.divide(LONG[0], "Arial", 56, 750), ["Pflanzgefäßentwässerungs-", "öffnung."])
        self.assertEqual(captions.divide(LONG[2], "Arial", 56, 750), ["Donau-Dampfschiff-", "Fahrtsgesellschaftsbücher?"])

    def test_two_lines_are_balanced(self):
        _, rows = captions.fit("Fast alle gießen von oben und genau".split(), "Arial", 66, 50, 760, 2)
        widths = [captions.width_of(" ".join(t for _, t in row), "Arial", 66) for row in rows]
        self.assertEqual(len(rows), 2)
        self.assertGreater(min(widths) / max(widths), .7)


class TestStyles(unittest.TestCase):
    words = speech("Größe zählt, sagt Jürgen. Über Straßen läuft Öl!", .2, pause=.7)

    def build(self, style, title=None, words=None):
        words = words or self.words
        return captions.build(words, words[-1]["end"] + .3, style, title, settings())

    def test_umlauts_survive_in_every_style(self):
        for style in ("pop", "balken"):
            text = " ".join(spoken(self.build(style), style))
            for word in ("Größe", "zählt,", "Jürgen.", "Über", "Straßen", "läuft", "Öl!"):
                self.assertIn(word, text)
        self.assertIn("STRASSEN", " ".join(spoken(self.build("wucht"), "wucht")))
        self.assertIn("GRÖSSE", " ".join(spoken(self.build("wucht"), "wucht")))

    def test_styles_animate_differently(self):
        pop, bar, slam = (self.build(s) for s in ("pop", "balken", "wucht"))
        self.assertIn(r"\fscx112", pop)
        self.assertIn(r"\p1", bar)
        self.assertIn(r"\alpha&HFF&", bar)
        self.assertRegex(slam, r"\\frz-?2\.5.*\\t\(0,90")
        for ass, foreign in ((pop, r"\move"), (pop, r"\frz"), (bar, r"\frz"), (slam, r"\p1")):
            self.assertNotIn(foreign, ass)

    def test_all_text_stays_in_the_safe_zone(self):
        cfg = settings(safe_zone={"top": 300, "bottom": 700, "left": 60, "right": 200})
        x, top, bottom, _ = captions.area(cfg)
        self.assertEqual((x, top, bottom), (470, 300, 1220))
        for style in captions.STYLES:
            ass = captions.build(self.words, 9, style, "Größe?", cfg)
            places = re.findall(r"\\(?:pos|move)\(([\d.]+),([\d.]+)", ass)
            self.assertTrue(places)
            for px, py in places:
                self.assertTrue(60 <= float(px) <= 880 and 300 <= float(py) <= 1246, (style, px, py))

    def test_events_have_a_duration_and_end_with_the_clip(self):
        for style in captions.STYLES:
            for a, b in re.findall(r"Dialogue: \d,([\d:.]+),([\d:.]+)", self.build(style, "Titel")):
                self.assertLess(a, b)
                self.assertLessEqual(b, captions.stamp(self.words[-1]["end"] + .3))

    def test_control_characters_cannot_break_the_subtitles(self):
        ass = self.build("pop", r"{\b1}Titel", speech(r"Hallo {\pos(0,0)}Welt \N"))
        self.assertNotIn(r"{\b1}", ass)
        self.assertNotIn(r"{\pos(0,0)}", ass)
        self.assertIn("(/pos(0,0))Welt", ass)

    def test_accent_colour_is_converted(self):
        self.assertEqual(captions.colour("#FFE500"), "&H00E5FF&")


if __name__ == "__main__":
    unittest.main()
