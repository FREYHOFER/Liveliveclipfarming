"""Inbox -> Whisper word timestamps -> hook scoring -> 9:16 clips with karaoke captions.

python auto_clip.py INBOX OUTPUT            (INBOX: folder or single video)
Every clip is rendered twice for Trial Reels, differing in one thing (--ab):
headline: A = captions only, B = captions plus animated headline.
entry:    A = from the first word, B = starts at the strongest later sentence; no headline.
Everything runs locally; nothing is uploaded or published.
"""
import argparse
from datetime import datetime
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

from render_cut import bounds

VIDEO = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
FILLER = {"äh", "ähm", "öh", "hm", "also", "ja", "genau", "so", "und", "okay", "ok", "naja",
          "um", "uh", "well", "and"}
HOOKS = ("warum", "wie ", "nie ", "niemand", "keiner", "fehler", "geheim", "wusstest", "stell dir",
         "das beste", "das problem", "der grund", "endlich", "kostenlos", "verrückt", "achtung",
         "why ", "how ", "never ", "secret", "mistake", "nobody")


def text_of(words):
    return " ".join(w["word"] for w in words)


def norm(word):
    return re.sub(r"\W", "", word.lower())


def sentences(words, pause=0.8):
    """Split at punctuation or speech pauses."""
    out, current = [], []
    for word in words:
        if current and word["start"] - current[-1]["end"] > pause:
            out.append(current)
            current = []
        current.append(word)
        if word["word"].rstrip('"“”)').endswith((".", "?", "!", "…")):
            out.append(current)
            current = []
    return out + ([current] if current else [])


def trim_filler(words):
    i = 0
    while i < len(words) - 1 and norm(words[i]["word"]) in FILLER:
        i += 1
    return words[i:]


def score(words, filler_start=False):
    """Transparent heuristic; returns (points, reasons). Not a performance prediction."""
    length = max(words[-1]["end"] - words[0]["start"], 0.1)
    first = sentences(words)[0]
    opening = text_of(first).lower() + " "
    early = text_of([w for w in words if w["start"] - words[0]["start"] < 3]).lower() + " "
    points, reasons = 0.0, []
    for hit, value, reason in (
        ("?" in opening, 3, "opens with a question"),
        (any(h in early for h in HOOKS), 3, "hook phrase in first 3 s"),
        (bool(re.search(r"\d", early)), 1.5, "number up front"),
        (words[-1]["word"].rstrip('"“”)').endswith((".", "?", "!")), 2, "ends on a full sentence"),
        (filler_start, -1, "speaker started with filler"),
    ):
        if hit:
            points += value
            reasons.append(reason)
    points += min(len(words) / length, 3.5)  # dense speech holds attention better than silence
    return round(points, 2), reasons


def select(words, minimum=10, maximum=30, top=3):
    """Best non-overlapping windows that start and end on sentence boundaries."""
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
    found = []
    for i in range(len(parts)):
        window = []
        for part in parts[i:]:
            window = window + part
            trimmed = trim_filler(window)
            length = trimmed[-1]["end"] - trimmed[0]["start"]
            if length > maximum:
                break
            if length >= minimum:
                points, reasons = score(trimmed, len(trimmed) < len(window))
                found.append((points, trimmed, reasons))
    if not found and words:  # short recording: keep all of it rather than nothing
        trimmed = trim_filler(words)
        if 1 <= trimmed[-1]["end"] - trimmed[0]["start"] <= maximum:
            points, reasons = score(trimmed, len(trimmed) < len(words))
            found.append((points, trimmed, reasons))
    chosen = []
    for points, window, reasons in sorted(found, key=lambda f: (-f[0], f[1][0]["start"])):
        start, end = window[0]["start"], window[-1]["end"]
        if all(end <= c["words"][0]["start"] or start >= c["words"][-1]["end"] for c in chosen):
            chosen.append({"words": window, "score": points, "reasons": reasons})
        if len(chosen) == top:
            break
    return chosen


def stamp(seconds):
    cs = max(0, round(seconds * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def safe(text):
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def font_size(text, size, width):
    """libass wraps only at spaces: shrink the font until the longest word fits into width."""
    def em(word):  # Arial Bold glyph widths per font size, slightly generous
        return sum(.82 if c in "MWmw%@" else .62 if c.isupper() else .48 for c in word)
    longest = max((em(word) for word in text.split()), default=0)
    return size if longest * size <= width else int(width / longest)


def headline(words, limit=8):
    first = [w["word"] for w in sentences(words)[0]]
    text = " ".join(first[:limit]).rstrip(".,:;") + (" …" if len(first) > limit else "")
    return text[:1].upper() + text[1:]


def captions(words, start, end, title=None, group=3):
    """ASS subtitles: short word groups, the spoken word pops in yellow."""
    lines = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920", "WrapStyle: 0", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Word,Arial,86,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,7,2,2,60,60,520,1",
        "Style: Title,Arial,72,&H00000000,&H00000000,&H0000E5FF,&H0000E5FF,-1,0,0,0,100,100,0,0,3,18,0,8,90,90,230,1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    def event(layer, a, b, style, text):
        lines.append(f"Dialogue: {layer},{stamp(a)},{stamp(b)},{style},,0,0,0,,{text}")

    if title:
        event(1, 0, min(3.0, end - start), "Title",
              rf"{{\fs{font_size(title, 72, 880)}}}" + r"{\fad(120,200)\fscx60\fscy60\t(0,220,\fscx100\fscy100)}" + safe(title))
    groups, current = [], []
    for word in words:
        if current and (len(current) == group or word["start"] - current[-1]["end"] > 0.6
                        or current[-1]["word"].endswith((".", "?", "!"))
                        or len(text_of(current + [word])) > 20):
            groups.append(current)
            current = []
        current.append(word)
    groups += [current] if current else []
    for g, shown in enumerate(groups):
        limit = groups[g + 1][0]["start"] if g + 1 < len(groups) else end
        # 850 leaves room for the 112 % highlight inside the 960 px between the margins
        size = rf"{{\fs{font_size(text_of(shown), 86, 850)}}}"
        for i, word in enumerate(shown):
            a = word["start"] - start
            b = (shown[i + 1]["start"] if i + 1 < len(shown) else min(limit, shown[-1]["end"] + 0.4)) - start
            if b <= a:
                continue
            event(0, a, b, "Word", size + " ".join(
                r"{\c&H00E5FF&\fscx112\fscy112}" + safe(w["word"]) + r"{\r}" + size if j == i else safe(w["word"])
                for j, w in enumerate(shown)))
    return "\n".join(lines) + "\n"


def tool(name):
    found = shutil.which(name)
    if not found:
        try:  # the bundled build, so no manual PATH setup is needed
            from static_ffmpeg import add_paths
            add_paths(weak=True)
            found = shutil.which(name)
        except ImportError:
            pass
    if not found:
        raise ValueError(f"{name} not found on PATH")
    return found


def duration_of(source):
    """Container duration, or None (browser-recorded WebM often has none)."""
    out = subprocess.check_output([
        tool("ffprobe"), "-v", "error", "-protocol_whitelist", "file",
        "-show_entries", "format=duration", "-of", "csv=p=0", str(source.resolve())
    ], text=True).strip()
    try:
        return float(out)
    except ValueError:
        return None


def render(source, destination, subtitles, start, end):
    """Center-cropped 1080x1920 with a slow push-in and burned-in captions."""
    with TemporaryDirectory(dir=destination.parent) as tmp:
        tmp = Path(tmp).resolve()
        (tmp / "captions.ass").write_text(subtitles, encoding="utf-8")
        frames = max(1, round((end - start) * 30))
        video = (
            "fps=30,scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
            f"scale=w='2*trunc(540*(1+0.08*n/{frames}))':h=-2:eval=frame,crop=1080:1920,"
            "setsar=1,ass=captions.ass"
        )
        subprocess.run([
            tool("ffmpeg"), "-nostdin", "-v", "error", "-protocol_whitelist", "file",
            "-ss", str(start), "-i", str(source.resolve()), "-t", str(end - start),
            "-map", "0:V:0", "-map", "0:a:0?", "-map_metadata", "-1", "-map_chapters", "-1",
            "-vf", video, "-af", "loudnorm=I=-14:TP=-1.5", "-ar", "48000",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-c:a", "aac",
            "-movflags", "+faststart", "out.mp4"
        ], check=True, cwd=tmp)
        destination.hardlink_to(tmp / "out.mp4")


def join_tokens(tokens):
    """Whisper marks a new word with a leading space; "E" + "-Mail" or "50" + "%" is one word."""
    words = []
    for token in tokens:
        text = token.word.strip()
        if not text:
            continue
        if words and not token.word[0].isspace():
            words[-1].update(word=words[-1]["word"] + text, end=float(token.end))
        else:
            words.append({"word": text, "start": float(token.start), "end": float(token.end)})
    return words


def transcribe(source, model, language=None):
    segments, info = model.transcribe(str(source), word_timestamps=True, vad_filter=True,
                                      language=language)
    words = join_tokens(w for s in segments for w in s.words or [])
    return {"duration": float(info.duration), "language": info.language, "words": words}


def highlight(words, minimum):
    """Strongest later sentence start that still leaves at least `minimum` seconds, or None."""
    best, offset = None, 0
    for part in sentences(words)[:-1]:
        offset += len(part)
        rest = trim_filler(words[offset:])
        if rest[-1]["end"] - rest[0]["start"] >= minimum:
            points = score(rest)[0]
            if best is None or points > best[0]:
                best = (points, rest)
    return best and best[1]


def process(source, folder, transcript, minimum=10, maximum=30, top=3, ab="headline"):
    """Write clips, captions source data and a render_cut-compatible cut list into folder."""
    duration = duration_of(source) or transcript["duration"]
    words = [dict(w, end=min(w["end"], duration)) for w in transcript["words"] if w["start"] < duration]
    chosen = select(words, minimum, maximum, top)
    if not chosen:
        raise ValueError("No usable speech found")
    folder.mkdir(parents=True, exist_ok=True)
    cuts = []
    for number, clip in enumerate(chosen, 1):
        spoken = clip["words"]
        def span(said):
            a, b = max(0.0, said[0]["start"] - 0.15), min(duration, said[-1]["end"] + 0.35)
            bounds({"start": a, "end": b}, duration)
            return a, b

        start, end = span(spoken)
        title = headline(spoken)
        later = highlight(spoken, minimum / 2) if ab == "entry" else None
        if ab == "entry" and not later:
            print(f"clip{number:02}: no later entry point, using headline A/B")
        test = "entry" if later else "headline"
        variants = {"A": (spoken, None), "B": (later, None) if later else (spoken, title)}
        files, starts = {}, {}
        for variant, (said, shown) in variants.items():
            target = folder / f"clip{number:02}_{variant}.mp4"
            target.unlink(missing_ok=True)  # leftovers of an interrupted run
            a, b = span(said)
            render(source, target, captions(said, a, b, shown), a, b)
            files[variant], starts[variant] = target.name, a
        cuts.append({"start": start, "end": end, "score": clip["score"], "reasons": clip["reasons"],
                     "headline": title, "text": text_of(spoken), "test": test,
                     "files": files, "starts": starts})
    listing = folder / "schnittliste.json"  # written last: marks the recording as done
    listing.write_text(json.dumps({"source": source.name, "duration": duration, "cuts": cuts,
                                   "draft": cuts[0]}, ensure_ascii=False, indent=2), encoding="utf-8")
    return cuts


def write_manifest(output, runs):
    """One file per run listing every exported clip; runs = [(source, folder, cuts), ...]."""
    entries = [{"clip": f"{folder.name}/{name}", "variant": variant, "hook": cut["headline"],
                "test": cut["test"], "start": cut["starts"][variant], "end": cut["end"],
                "source": str(source.resolve())}
               for source, folder, cuts in runs for cut in cuts for variant, name in cut["files"].items()]
    target = output / f"manifest_{datetime.now():%Y%m%d-%H%M%S-%f}.json"
    target.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def inbox_files(inbox):
    if inbox.is_file():
        return [inbox]
    if not inbox.is_dir():
        raise ValueError(f"Inbox not found: {inbox}")
    files = sorted(p for p in inbox.iterdir() if p.is_file() and p.suffix.lower() in VIDEO)
    if not files:
        raise ValueError(f"No video files ({', '.join(sorted(VIDEO))}) in {inbox}")
    return files


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("inbox", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--model", default="small", help="faster-whisper model (default: small)")
    parser.add_argument("--language", help="e.g. de; default: detect")
    parser.add_argument("--min", type=float, default=10, dest="minimum")
    parser.add_argument("--max", type=float, default=30, dest="maximum")
    parser.add_argument("--top", type=int, default=3)
    parser.add_argument("--ab", choices=("headline", "entry"), default="headline",
                        help="what variant B changes (default: headline)")
    args = parser.parse_args(argv)
    if not (0 < args.minimum <= args.maximum < math.inf and args.top > 0):
        parser.error("Need 0 < --min <= --max and --top > 0")
    try:
        files = inbox_files(args.inbox)
        tool("ffmpeg"), tool("ffprobe")
    except ValueError as error:
        parser.error(str(error))
    model, failed, runs = None, 0, []
    for source in files:
        folder = args.output / f"{source.stem}_{source.suffix[1:].lower()}"
        if (folder / "schnittliste.json").exists():
            print(f"skip (done): {source.name}")
            continue
        try:
            if model is None:
                from faster_whisper import WhisperModel
                model = WhisperModel(args.model, device="auto", compute_type="int8")
            transcript = transcribe(source, model, args.language)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "transcript.json").write_text(
                json.dumps(transcript, ensure_ascii=False, indent=1), encoding="utf-8")
            cuts = process(source, folder, transcript, args.minimum, args.maximum, args.top, args.ab)
            runs.append((source, folder, cuts))
            print(f"ok: {source.name} -> {len(cuts)} clip(s) x A/B in {folder}")
        except Exception as error:  # one broken recording must not stop the inbox
            failed += 1
            print(f"failed: {source.name}: {error}")
    if runs:
        print(f"manifest: {write_manifest(args.output, runs)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
