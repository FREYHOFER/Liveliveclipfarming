"""From one variant to one MP4: cut out pauses, crop to 9:16, move the camera, burn in captions."""
from pathlib import Path
from tempfile import TemporaryDirectory

from . import captions, media
from .errors import RenderFailed
from .text import sentences

FPS = 30
PAUSE_LEFT = 0.12  # seconds kept on both sides of a removed pause


def keep(words, start, end, silences, minimum):
    """[(a, b)] to keep. A pause is only cut where the transcript has no word AND the sound is quiet."""
    def grid(t):  # whole frames, so that picture and sound cannot drift apart
        return start + round((t - start) * FPS) / FPS

    cuts = []
    for left, right in zip(words, words[1:]):
        if right["start"] - left["end"] < minimum:
            continue
        for a, b in silences:
            a, b = max(a, left["end"]) + PAUSE_LEFT, min(b, right["start"]) - PAUSE_LEFT
            if b - a >= 0.2:
                cuts.append((grid(a), grid(b)))
    edges = [start, *(t for cut in cuts for t in cut), start + max(1, round((end - start) * FPS)) / FPS]
    return [(a, b) for a, b in zip(edges[::2], edges[1::2]) if b - a > 0.5 / FPS]


def on_output(t, segments):
    """Recording time -> time in the exported clip."""
    done = 0.0
    for a, b in segments:
        if t < b:
            return done + max(0.0, t - a)
        done += b - a
    return done


def plan(spec, silences, cfg):
    """Everything the renderer needs, computed without FFmpeg (also used by --dry-run and the tests)."""
    said = spec["words"]
    segments = keep(said, spec["start"], spec["end"], silences if spec["cut_pauses"] else [], cfg["style"]["min_pause_s"])
    length = sum(b - a for a, b in segments)
    moved = [w | {"start": on_output(w["start"], segments), "end": on_output(w["end"], segments)} for w in said]
    first = moved[0]["word"]  # "Ja, also, warum ..." starts at "Warum"
    moved[0]["word"] = first[:1].upper() + first[1:]
    beats = [on_output(s[0]["start"], segments) for s in sentences(said)][1:]
    return {"segments": segments, "length": round(length, 3), "words": moved, "beats": beats,
            "removed": round(spec["end"] - spec["start"] - length, 2),
            "ass": captions.build(moved, length, spec["style"], spec["title"], cfg)}


def zoom(motion, length, beats):
    """Magnification over time as an FFmpeg expression, or None."""
    if motion == "push":
        return f"1+0.08*n/{max(1, round(length * FPS))}"
    if motion == "punch":  # every second sentence is closer
        edges = [*beats, length + 1]
        close = "+".join(f"gte(t,{a:.3f})*lt(t,{b:.3f})" for a, b in zip(edges[::2], edges[1::2]))
        return f"1+0.12*({close})" if beats else None
    return None


def picture_chain(plan, spec, info, size):
    w, h = size
    offset = plan["segments"][0][0]
    chain = [f"fps={FPS}:start_time=0"]
    if len(plan["segments"]) > 1:
        wanted = "+".join(f"gte(t,{a - offset - .001:.4f})*lt(t,{b - offset - .001:.4f})" for a, b in plan["segments"])
        chain.append(f"select='{wanted}',setpts=N/{FPS}/TB")
    if spec["layout"] == "fit":  # blurring a tiny copy costs almost nothing
        chain.append(f"split[small][whole];[small]scale={w // 10}:{h // 10}:force_original_aspect_ratio=increase,"
                     f"crop={w // 10}:{h // 10},boxblur=5:2,scale={w}:{h},eq=brightness=-0.12[back];"
                     f"[whole]scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2[front];"
                     f"[back][front]overlay=(W-w)/2:'min((H-h)/2,H*0.23)'")
    else:
        chain.append(f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}:(iw-{w})*{spec['focus']:g}")
    if info.get("hdr"):  # iPhone HDR would look washed out in a normal 8-bit video
        chain.append("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,"
                     "zscale=t=bt709:m=bt709:r=tv")
    factor = zoom(spec["motion"], plan["length"], plan["beats"])
    if factor:
        chain.append(f"scale=w='2*trunc({w // 2}*({factor}))':h=-2:eval=frame,crop={w}:{h}")
    return "[0:V:0]" + ",".join([*chain, "setsar=1", "ass=captions.ass", "format=yuv420p"]) + "[v]"


def sound_chain(plan):
    """Cut sample-exact and fade a few milliseconds at every cut, so that nothing clicks."""
    segments, offset = plan["segments"], plan["segments"][0][0]
    n = len(segments)
    parts = [f"[0:a:0]aresample=48000:async=1:first_pts=0,asplit={n}" + "".join(f"[a{i}]" for i in range(n))]
    for i, (a, b) in enumerate(segments):
        parts.append(f"[a{i}]atrim=start={a - offset:.5f}:end={b - offset:.5f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d=0.015,afade=t=out:st={max(0, b - a - .025):.5f}:d=0.025[b{i}]")
    parts.append("".join(f"[b{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1,loudnorm=I=-14:TP=-1.5,apad[a]")
    return ";".join(parts)


def render(source, target, plan, spec, info, cfg, draft=False):
    """Write a new MP4 and verify it. Draft: half size and fast, only for looking at it."""
    if target.exists():
        raise RenderFailed(f"Datei existiert bereits: {target}", "Mit --redo neu exportieren.")
    size = (540, 960) if draft else captions.CANVAS
    settings = cfg["render"]
    first, last = plan["segments"][0][0], plan["segments"][-1][1]
    with TemporaryDirectory(dir=target.parent) as folder:
        folder = Path(folder).resolve()
        (folder / "captions.ass").write_text(plan["ass"], encoding="utf-8")
        media.call(["-v", "error", "-ss", f"{first:.4f}", "-t", f"{last - first + 0.5:.4f}", *media.source_args(source),
                    "-filter_complex", picture_chain(plan, spec, info, size) + ";" + sound_chain(plan),
                    "-map", "[v]", "-map", "[a]", "-t", f"{plan['length']:.4f}",
                    "-map_metadata", -1, "-map_chapters", -1, "-c:v", "libx264",
                    "-preset", "ultrafast" if draft else settings["preset"], "-crf", 30 if draft else settings["crf"],
                    "-threads", settings["threads"], "-ar", 48000, "-c:a", "aac", "-b:a", "160k",
                    "-movflags", "+faststart", "out.mp4"],
                   RenderFailed(f"Export fehlgeschlagen: {target.name}.", "python -m clipfarm doctor ausführen."), cwd=folder)
        found = media.probe(folder / "out.mp4")
        checks = {"length_ok": abs((found["duration"] or 0) - plan["length"]) < 0.12,
                  "size_ok": (found["width"], found["height"]) == size, "sound_ok": bool(found["audio"]),
                  "no_gps": not found["gps"]}
        if not all(checks.values()):
            wrong = ", ".join(k for k, ok in checks.items() if not ok)
            raise RenderFailed(f"Export {target.name} hat die Endkontrolle nicht bestanden ({wrong}).")
        (folder / "out.mp4").rename(target)
    return checks


def cover(video, target, length):
    """Save the sharpest well-lit frame of the first seconds as cover suggestion; returns its time."""
    w, h, rate = 90, 160, 2
    begin = min(0.5, length / 4)
    raw, _ = media.call(["-v", "error", "-ss", begin, "-t", min(3.5, length - begin), *media.source_args(video),
                         "-vf", f"fps={rate},scale={w}:{h}", "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1"],
                        RenderFailed("Titelbild konnte nicht gelesen werden."))
    best = (-1.0, begin)
    for i in range(len(raw) // (w * h)):
        frame = raw[i * w * h:(i + 1) * w * h]
        light = sum(frame) / len(frame)
        sharp = sum(abs(a - b) for a, b in zip(frame, frame[1:])) / len(frame)
        best = max(best, (sharp * (1 if 45 < light < 210 else 0.3), begin + i / rate))
    media.call(["-v", "error", "-ss", f"{best[1]:.2f}", *media.source_args(video), "-frames:v", 1, "-q:v", 3, "-y", target],
               RenderFailed("Titelbild konnte nicht gespeichert werden."))
    return round(best[1], 2)
