"""Words, sentences and timings. A word is {"word", "start", "end"} in seconds since the recording started."""
from bisect import bisect
from difflib import SequenceMatcher
import math
import re
import unicodedata

FILLER = {"äh", "ähm", "öh", "hm", "also", "ja", "genau", "so", "und", "okay", "ok", "naja",
          "um", "uh", "well", "and"}
ABBREVIATIONS = {"bzw.", "ca.", "d.h.", "dr.", "etc.", "evtl.", "ggf.", "inkl.", "max.", "min.", "mio.", "mrd.",
                 "nr.", "prof.", "st.", "str.", "u.a.", "usw.", "z.b."}
CLOSING = "\"'“”«»)"


def nfc(text):
    """One code point per umlaut: "u" + combining dots from macOS files would otherwise render as two glyphs."""
    return unicodedata.normalize("NFC", text)


def decode(raw):
    """Subtitle files: UTF-8, or the ANSI encoding of older Windows editors."""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def text_of(words):
    return " ".join(w["word"] for w in words)


def capital(text):
    """A clip may begin in the middle of a spoken sentence ("Ja, also, warum ..."), its text starts at "Warum"."""
    return text[:1].upper() + text[1:]


def norm(word):
    return re.sub(r"\W", "", word.lower())


def ends_sentence(word):
    return word.rstrip(CLOSING).endswith((".", "?", "!", "…"))


def sentences(words, pause=0.8):
    """Split at punctuation or speech pauses; "am 25. Dezember" and "z.B." stay together."""
    out, current = [], []
    for word in words:
        if current:
            gap, last = word["start"] - current[-1]["end"], current[-1]["word"]
            only_a_dot = gap < 0.3 and (last.lower() in ABBREVIATIONS or re.fullmatch(r"\d{1,3}\.", last))
            if gap > pause or (ends_sentence(last) and not only_a_dot):
                out.append(current)
                current = []
        current.append(word)
    return out + ([current] if current else [])


def trim_filler(words):
    i = 0
    while i < len(words) - 1 and norm(words[i]["word"]) in FILLER:
        i += 1
    return words[i:]


def windows(words, minimum, maximum):
    """Yield (words, filler_was_cut) for every run of whole sentences within the length limits."""
    parts = []
    for part in sentences(words):
        # A sentence longer than the limit is split so that it cannot vanish.
        chunk = []
        for word in part:
            if chunk and word["end"] - chunk[0]["start"] > maximum:
                parts.append(chunk)
                chunk = []
            chunk.append(word)
        parts.append(chunk)
    found = False
    for i in range(len(parts)):
        window = []
        for part in parts[i:]:
            window = window + part
            trimmed = trim_filler(window)
            length = trimmed[-1]["end"] - trimmed[0]["start"]
            if length > maximum:
                break
            if length >= minimum:
                found = True
                yield trimmed, len(trimmed) < len(window)
    if not found and words:  # short recording: keep all of it rather than nothing
        trimmed = trim_filler(words)
        if 1 <= trimmed[-1]["end"] - trimmed[0]["start"] <= maximum:
            yield trimmed, len(trimmed) < len(words)


def best_apart(found, top):
    """Highest points first, skipping whatever overlaps an earlier choice. found = [(points, words, extra), ...]"""
    chosen = []
    for item in sorted(found, key=lambda f: (-f[0], f[1][0]["start"])):
        start, end = item[1][0]["start"], item[1][-1]["end"]
        if all(end <= c[1][0]["start"] or start >= c[1][-1]["end"] for c in chosen):
            chosen.append(item)
        if len(chosen) == top:
            break
    return chosen


def headline(words, limit=8, chars=64):
    """The opening sentence; long ones are cut after `limit` words."""
    first = [w["word"] for w in sentences(words)[0]]
    whole = len(first) <= limit or len(" ".join(first)) <= chars
    text = " ".join(first if whole else first[:limit]).rstrip(".,:;") + ("" if whole else " …")
    return capital(text)


def join_tokens(tokens):
    """Whisper marks a new word with a leading space; "E" + "-Mail" or "50" + "%" is one word."""
    words = []
    for token in tokens:
        text = token.word.strip()
        if not text:
            continue
        sure = getattr(token, "probability", None)
        if words and not token.word[0].isspace():
            words[-1].update(word=words[-1]["word"] + text, end=float(token.end))
            if sure is not None:
                words[-1]["p"] = round(min(words[-1].get("p", 1.0), float(sure)), 2)
        else:
            words.append({"word": text, "start": float(token.start), "end": float(token.end)})
            if sure is not None:
                words[-1]["p"] = round(float(sure), 2)
    return words


def spread(text, start, end):
    """Estimate word times inside a cue: long words take longer."""
    tokens = text.split()
    total = sum(len(t) + 2 for t in tokens)
    at, out = start, []
    for token in tokens:
        span = (end - start) * (len(token) + 2) / total
        out.append({"word": token, "start": round(at, 3), "end": round(at + span * 0.95, 3)})
        at += span
    return out


def clean(words, duration=None, corrections=None):
    """Make any transcript safe to use: NFC text, finite increasing times inside the recording, fixed spellings."""
    fixes = {nfc(k).lower(): nfc(v) for k, v in (corrections or {}).items()}
    out = []
    for word in words:
        text = " ".join(nfc(str(word["word"])).split())
        start, end = float(word["start"]), float(word["end"])
        if not norm(text) or not (math.isfinite(start) and math.isfinite(end)):
            continue
        start = max(start, out[-1]["start"] + 0.02 if out else 0.0)
        if duration is not None and start > duration - 0.05:
            break
        end = max(end, start + 0.05)
        if duration is not None:
            end = min(end, duration)
        if out:
            out[-1]["end"] = min(out[-1]["end"], start)
        before, core, after = re.fullmatch(r"(\W*)(.*?)(\W*)", text, re.S).groups()
        item = {"word": before + fixes.get(core.lower(), core) + after, "start": round(start, 3), "end": round(end, 3)}
        out.append(item | ({"p": word["p"]} if "p" in word else {}))
    return out


def snap(words, silences, least=0.12, air=0.05):
    """Recognisers stretch words across neighbouring pauses; pull their edges back to where sound was measured."""
    begins, out = [a for a, _ in silences], []
    for word in words:
        start, end = word["start"], word["end"]
        i = bisect(begins, end) - 1
        while i >= 0 and silences[i][1] > word["start"]:
            a, b = silences[i]
            if a <= start and b + least < end:
                start = max(start, round(b - air, 3))
            elif start + least < a and b >= end:
                end = min(end, round(a + air, 3))
            i -= 1
        out.append(word | {"start": start, "end": end})
    return out


def clock(seconds, comma=True):
    ms = max(0, round(seconds * 1000))
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02}{',' if comma else '.'}{ms % 1000:03}"


def to_srt(words):
    """One cue per sentence: readable, editable in Notepad and readable by every editing tool."""
    cues = [f"{i}\n{clock(s[0]['start'])} --> {clock(s[-1]['end'])}\n{text_of(s)}\n"
            for i, s in enumerate(sentences(words), 1)]
    return "\n".join(cues)


def parse_cues(raw):
    """[(start, end, text)] from SRT or WebVTT, without markup."""
    mark = r"(?:(\d+):)?(\d{1,2}):(\d{1,2})[.,](\d{1,3})"
    cues = []
    for block in re.split(r"\r?\n[ \t]*\r?\n", nfc(raw)):
        lines = block.strip().splitlines()
        for i, line in enumerate(lines):
            hit = re.match(rf"\s*{mark}\s*-->\s*{mark}", line)
            if hit:
                g = hit.groups()
                a, b = (int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000
                        for h, m, s, ms in (g[:4], g[4:]))
                text = re.sub(r"<[^>]*>|\{\\[^}]*\}", "", " ".join(lines[i + 1:]))
                text = re.sub(r"^\s*-\s+", "", " ".join(text.split()))
                if text and b > a:
                    cues.append((a, b, text))
                break
    return cues


def apply_edits(words, cues):
    """Merge a hand-corrected SRT back into the word list. Untouched words keep their measured times."""
    out = []
    for start, end, text in cues:
        old = [w for w in words if start - 0.01 <= (w["start"] + w["end"]) / 2 <= end + 0.01]
        new = text.split()
        for tag, i1, i2, j1, j2 in SequenceMatcher(None, [w["word"] for w in old], new, autojunk=False).get_opcodes():
            if tag == "equal":
                out += old[i1:i2]
            elif tag == "insert" and i1:  # squeeze additions into the word before them
                said = out.pop()
                out += spread(" ".join([said["word"], *new[j1:j2]]), said["start"],
                              old[i1]["start"] if i1 < len(old) else end)
            elif tag != "delete":
                a = old[i1]["start"] if i2 > i1 else start
                b = old[i2 - 1]["end"] if i2 > i1 else (old[0]["start"] if old else end)
                out += spread(" ".join(new[j1:j2]), a, max(b, a + 0.05 * (j2 - j1)))
    return clean(out)


def slug(text, limit=32):
    text = nfc(text).lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(a, b)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:limit].strip("-") or "aufnahme"
