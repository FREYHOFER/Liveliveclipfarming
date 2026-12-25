"""Is a posting package complete and are its files what the manifest says? Reads only, changes nothing.

Captions are burned into the picture: this verifies that they were given to the renderer, not what they look like.
"""
from . import manifest, media, posting
from .captions import CANVAS, STYLES
from .errors import ClipError, InputProblem

LONGEST_S = 180          # Reels and TikTok accept longer, but that is no longer a short clip
LARGEST_BYTES = 250e6    # generous guideline below the upload limits of the apps, not an official figure


def video_findings(path, variant, draft):
    out = []
    try:
        info = media.probe(path)
        _, log = media.call(["-v", "error", *media.source_args(path), "-f", "null", "-"],
                            InputProblem("Nicht abspielbar."))
    except InputProblem as error:
        return [f"{path.name}: beschädigt oder nicht abspielbar ({error})"]
    if log.strip():
        out.append(f"{path.name}: beschädigte Bild- oder Tondaten ({log.strip().splitlines()[0][:120]})")
    size = (540, 960) if draft else CANVAS
    if (info["width"], info["height"]) != size:
        out.append(f"{path.name}: Format {info['width']}x{info['height']} statt {size[0]}x{size[1]} (9:16)")
    if info["video"] != "h264" or info["audio"] != "aac":
        out.append(f"{path.name}: Bild {info['video']}, Ton {info['audio'] or 'fehlt'}; erwartet h264 und aac")
    length = info["duration"]
    if length is None or abs(length - variant["length_s"]) > 0.15:
        out.append(f"{path.name}: Dauer {posting.german(length or 0)} s, laut Manifest "
                   f"{posting.german(variant['length_s'])} s")
    elif length > LONGEST_S:
        out.append(f"{path.name}: {posting.german(length)} s ist zu lang, höchstens {LONGEST_S} s")
    if info["gps"]:
        out.append(f"{path.name}: enthält GPS-Daten")
    bytes_ = path.stat().st_size
    if bytes_ > LARGEST_BYTES:
        out.append(f"{path.name}: {bytes_ / 1e6:.0f} MB, höchstens {LARGEST_BYTES / 1e6:.0f} MB")
    return out


def package(folder):
    """Returns (findings, manifest or None). No findings means complete."""
    path = folder / "manifest.json"
    if not path.is_file():
        return ["manifest.json fehlt: der Export ist nicht fertig. Denselben export-Befehl wiederholen."], None
    try:
        m = manifest.read(path)
        out = manifest.problems(m, folder)
        variants = m["variants"]
        if not 2 <= len(variants) <= 4 or [v["id"] for v in variants] != list("ABCD"[:len(variants)]):
            out.append("Ein A/B-Test braucht die Varianten A und B (bis D).")
        if not m["transcript"]["text"].strip():
            out.append("Captions fehlen: das Manifest enthält keinen gesprochenen Text.")
        note = folder / "posting.md"
        if not note.is_file() or not note.stat().st_size:
            out.append("posting.md fehlt. Neu erzeugen: export ... --redo")
        else:
            text = note.read_text(encoding="utf-8", errors="replace")
            out += [f"posting.md nennt {v['file']} nicht" for v in variants if v["file"] not in text]
            if manifest.blockers(m) and "**FREIGEGEBEN**" in text:
                out.append("posting.md sagt freigegeben, das Manifest nicht. Erneut review ausführen.")
        for v in variants:
            if v["caption_style"] not in STYLES or v["checks"].get("captions_ok") is False:
                out.append(f"Variante {v['id']}: Captions fehlen oder unbekannter Stil.")
            video, cover = folder / v["file"], folder / v["cover"]
            if video.is_file() and video.stat().st_size:
                out += video_findings(video, v, m["draft"])
            if cover.is_file() and cover.stat().st_size:
                with cover.open("rb") as f:
                    if f.read(2) != b"\xff\xd8":
                        out.append(f"{cover.name}: kein gültiges JPEG")
        return out, m
    except ClipError as error:
        return [str(error)], None
    except (KeyError, TypeError, AttributeError) as error:
        return [f"Das Manifest ist unvollständig oder von Hand beschädigt ({type(error).__name__}: {error})."], None
