"""ASS captions in three styles. Line breaks are computed here, so every PC shows the same layout inside the safe zone.

pop     groups of up to three words, the spoken word jumps out in the accent colour
balken  whole lines on a dark rounded bar, words appear as they are spoken
wucht   one or two huge capitals at a time, slammed in with a slight tilt
"""
import re

from .text import ends_sentence, norm, text_of

CANVAS = (1080, 1920)
STYLES = {
    "pop": {"font": "Arial", "size": 86, "floor": 56, "lines": 2, "words": 3, "chars": 17, "grow": 1.12},
    "balken": {"font": "Arial", "size": 66, "floor": 50, "lines": 2, "words": 9, "chars": 44, "grow": 1.0},
    "wucht": {"font": "Impact", "size": 170, "floor": 84, "lines": 2, "words": 2, "chars": 11, "grow": 1.05},
}
# Glyph widths in thousandths of the ASS font size, measured from arialbd.ttf and impact.ttf (libass scales a font so
# that its Windows ascent + descent equals the font size). Unknown characters count as the widest one.
WIDTHS = {name: {c: w for w, chars in table.items() for c in chars} for name, table in {
    "Arial": {
        249: "'ijlI.,/ ", 298: "ft:;!-()", 348: "r", 448: "\"z„“”*", 498: "aceksvxyäJ0123456789–€#",
        547: "+bdghnopquöüßFLTZ?", 597: "EPSVXY", 646: "ABCDHKNRUÄÜ&", 696: "wGOQÖ", 746: "M", 796: "m%",
        845: "W", 895: "@…"},
    "Impact": {
        152: ", .'", 230: "ijl:;!", 257: "Itf()-", 303: "Jrz\"„“”", 341: "L17ZFE/", 392: "xvyTsYkX",
        430: "c4–P2aäAÄeoöSqbdgpuünVh?", 455: "3€+08K5RN69OQUÖÜßGBDC…H", 520: "&#", 570: "w%", 635: "mM@",
        667: "W"},
}.items()}
WIDEST = {name: max(table.values()) for name, table in WIDTHS.items()}
VOWELS = "aeiouyäöü"


def width_of(text, font, size):
    table = WIDTHS[font]
    return sum(table.get(c, WIDEST[font]) for c in text) * size / 1000


def area(cfg):
    """(centre x, top, bottom, width) of the region that no app interface covers."""
    zone, (w, h) = cfg["safe_zone"], CANVAS
    return (zone["left"] + w - zone["right"]) / 2, zone["top"], h - zone["bottom"], w - zone["left"] - zone["right"]


def break_points(word):
    """Places to divide a word, best kind first: its own hyphens, compound joints ("...ungs|öffnung"), syllables."""
    low = word.lower()
    own = [m.end() for m in re.finditer(r"(?<=\w)[-–](?=\w)", word)]
    joints = [m.end() for m in re.finditer(r"(?:ung|heit|keit|schaft|tion|tät|fahrt|arbeit)s?(?=\w{4})", low)]
    syllables = []
    for i in range(3, len(word) - 2):  # the last consonant before a vowel starts the next syllable
        if low[i] not in VOWELS and low[i + 1] in VOWELS and any(c in VOWELS for c in low[:i]):
            cluster = next((c for c in ("sch", "ch", "ck", "ph", "th", "qu") if low[:i + 1].endswith(c)), low[i])
            at = i + 1 - len(cluster)
            if at > 2 and low[at - 1].isalpha():
                syllables.append(at)
    return own, joints, [p for p in syllables if p + 1 not in joints]


def divide(word, font, size, width):
    """Split a word that is too wide even at the smallest size: "Pflanzgefäßentwässerungs-", "öffnung"."""
    def wide(text):
        return width_of(text, font, size)

    parts = []
    while wide(word) > width:
        at = 0
        for kind in break_points(word):
            fits = [p for p in kind if wide(word[:p] + "-") <= width]
            whole = [p for p in fits if wide(word[p:]) <= width]
            if whole:  # two lines are enough: take the most even split
                at = min(whole, key=lambda p: abs(wide(word[:p]) - wide(word[p:])))
                break
            at = at or max(fits, default=0)
        at = at or max(1, int(len(word) * width / wide(word + "-")) - 1)
        head = word[:at]
        parts.append(head if head[-1] in "-–" else head + "-")
        word = word[at:]
    return parts + [word]


def wrap(tokens, font, size, width, most):
    """Balanced lines of (word index, text), or None if they need more than `most` lines."""
    def fill(limit):
        lines = [[]]
        for token in tokens:
            if lines[-1] and width_of(" ".join(t for _, t in lines[-1] + [token]), font, size) > limit:
                lines.append([])
            lines[-1].append(token)
        return lines

    if any(width_of(t, font, size) > width for _, t in tokens):
        return None
    best = fill(width)
    if len(best) > most:
        return None
    for percent in range(95, 40, -5):  # narrower lines as long as no extra line is needed
        limit = width * percent / 100
        tighter = fill(limit)
        if len(tighter) > len(best) or any(width_of(t, font, size) > limit for _, t in tokens):
            break
        best = tighter
    return best


def fit(texts, font, size, floor, width, most):
    """Largest size down to `floor` that fits; only then are over-long words divided."""
    tokens = list(enumerate(texts))
    for now in range(size, floor - 1, -2):
        lines = wrap(tokens, font, now, width, most)
        if lines:
            return now, lines
    tokens = [(i, part) for i, t in tokens for part in divide(t, font, floor, width)]
    return floor, wrap(tokens, font, floor, width, 99)


def stamp(seconds):
    cs = max(0, round(seconds * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def safe(text):
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def colour(rgb):
    """#RRGGBB -> ASS &HBBGGRR&"""
    return f"&H{rgb[5:7]}{rgb[3:5]}{rgb[1:3]}&".upper()


def groups(words, style):
    """Words that are on screen together. A group ends at a pause, a sentence end or when it is full."""
    limit, chars = STYLES[style]["words"], STYLES[style]["chars"]
    out, current = [], []
    for word in words:
        if current and (len(current) >= limit or word["start"] - current[-1]["end"] > 0.6
                        or ends_sentence(current[-1]["word"]) or len(text_of(current + [word])) > chars):
            out.append(current)
            current = []
        current.append(word)
    return out + ([current] if current else [])


def rounded_box(w, h, r):
    return (f"m {r} 0 l {w - r} 0 b {w} 0 {w} 0 {w} {r} l {w} {h - r} b {w} {h} {w} {h} {w - r} {h} "
            f"l {r} {h} b 0 {h} 0 {h} 0 {h - r} l 0 {r} b 0 0 0 0 {r} 0")


def build(words, length, style, title, cfg):
    """words: times relative to the exported clip. Returns the complete ASS file."""
    look, accent = STYLES[style], colour(cfg["style"]["accent"])
    x, top, bottom, room = area(cfg)
    font = look["font"]
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {CANVAS[0]}", f"PlayResY: {CANVAS[1]}", "WrapStyle: 2",
        "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: pop,Arial,86,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,7,2,2,0,0,0,1",
        "Style: balken,Arial,66,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1",
        "Style: wucht,Impact,170,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,9,4,5,0,0,0,1",
        f"Style: title,Arial,72,&H00000000,&H00000000,&H00{accent[2:]},&H00{accent[2:]},"
        "-1,0,0,0,100,100,0,0,3,18,0,8,0,0,0,1".replace("&,", ","),
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    def event(layer, a, b, name, text):
        if stamp(a) != stamp(b):
            lines.append(f"Dialogue: {layer},{stamp(a)},{stamp(b)},{name},,0,0,0,,{text}")

    if title:
        size, rows = fit(title.split(), "Arial", 72, 48, room - 40, 3)
        event(2, 0, min(cfg["style"]["title_s"], length), "title",
              rf"{{\pos({x:g},{top + 24})\fs{size}\fad(120,200)\fscx60\fscy60\t(0,220,\fscx100\fscy100)}}"
              + r"\N".join(" ".join(safe(t) for _, t in row) for row in rows))

    shown = groups(words, style)
    for g, group in enumerate(shown):
        limit = shown[g + 1][0]["start"] if g + 1 < len(shown) else length
        last = min(limit, group[-1]["end"] + 0.4, length)
        texts = [w["word"].upper() if style == "wucht" else w["word"] for w in group]
        if style == "balken":
            size, rows = fit(texts, font, look["size"], look["floor"], room - 80, look["lines"])
        else:
            size, rows = fit(texts, font, look["size"], look["floor"], room / look["grow"], look["lines"])

        def paint(mark):
            """Join the lines; mark(i) returns the tags for word i, or None for plain text."""
            out = []
            for row in rows:
                out.append(" ".join(mark(i) + safe(t) + rf"{{\r\fs{size}}}" if mark(i) else safe(t) for i, t in row))
            return r"\N".join(out)

        if style == "pop":
            for i, word in enumerate(group):
                event(1, word["start"], group[i + 1]["start"] if i + 1 < len(group) else last, "pop",
                      rf"{{\pos({x:g},{bottom - 12})\fs{size}}}"
                      + paint(lambda j: rf"{{\c{accent}\fscx112\fscy112}}" if j == i else None))
        elif style == "balken":
            wide = round(max(width_of(" ".join(t for _, t in row), font, size) for row in rows)) + 72
            high = len(rows) * size + 44
            left, y = round(x - wide / 2), bottom - high
            start = group[0]["start"]
            slide = r"\move({0},{1},{0},{2},0,110)"
            event(0, start, last, "balken",
                  rf"{{\an7{slide.format(left, y + 26, y)}\fad(70,0)\c&H141414&\alpha&H26&\p1}}"
                  + rounded_box(wide, high, 22))
            for i, word in enumerate(group):
                place = slide.format(f"{x:g}", y + high // 2 + 26, y + high // 2) if i == 0 else \
                    rf"\pos({x:g},{y + high // 2})"
                event(1, word["start"], group[i + 1]["start"] if i + 1 < len(group) else last, "balken",
                      rf"{{{place}\fs{size}}}"
                      + paint(lambda j: rf"{{\c{accent}}}" if j == i else r"{\alpha&HFF&}" if j > i else None))
        else:
            tilt = (-2.5, 0, 2.5, 0)[g % 4]
            loud = g % 2 == 0 or any(re.search(r"\d", norm(t)) for t in texts)
            widest = max(width_of(" ".join(t for _, t in row), font, size) for row in rows)
            burst = max(100, min(145, int(104000 / widest)))  # the slam must not leave the picture
            event(1, group[0]["start"], last, "wucht",
                  rf"{{\pos({x:g},{bottom - 130})\fs{size}\frz{tilt:g}" + (rf"\c{accent}" if loud else "")
                  + rf"\fscx{burst}\fscy{burst}\alpha&H60&\t(0,90,\fscx100\fscy100\alpha&H00&)}}" + paint(lambda j: None))
    return "\n".join(lines) + "\n"
