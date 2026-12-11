"""Render a Clipdesk cut locally. Requires ffmpeg and ffprobe on PATH.

python render_cut.py recording.mp4 schnittliste.json final.mp4
Add --cut 2 for saved version B instead of the current draft.
"""
import argparse
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def bounds(cut, duration):
    a, b = cut["start"], cut["end"]
    if not all(type(v) in (float, int) and math.isfinite(v) for v in (a, b, duration)):
        raise ValueError("Non-numeric or non-finite timing")
    if not 0 <= a < b <= duration or b - a < 0.05:
        raise ValueError("Cut outside recording or too short")
    return a, b


def render(source, edits, destination, index=None):
    if not source.is_file() or not edits.is_file():
        raise ValueError("Choose local files")
    if destination.exists() or destination.suffix.lower() != ".mp4":
        raise ValueError("Choose a new MP4 filename")
    data = json.loads(edits.read_text(encoding="utf-8-sig"))
    if index is not None and not 1 <= index <= len(data["cuts"]):
        raise ValueError("Unknown version")
    cut = data["draft"] if index is None else data["cuts"][index - 1]
    src = str(source.resolve())
    length = float(subprocess.check_output([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file",
        "-show_entries", "format=duration", "-of", "csv=p=0", src
    ]))
    if not math.isclose(length, data["duration"], abs_tol=0.15):
        raise ValueError("Duration mismatch. Check the original recording.")
    a, b = bounds(cut, length)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        target = Path(tmp).resolve() / "cut.mp4"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-n", "-protocol_whitelist",
            "file", "-ss", str(a), "-i", src, "-t", str(b-a),
            "-map", "0:V:0", "-map", "0:a:0?", "-map_metadata", "-1",
            "-map_chapters", "-1", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19",
            "-c:a", "aac", "-movflags", "+faststart", str(target)
        ], check=True)
        destination.hardlink_to(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "edits", "destination"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--cut", type=int)
    args = parser.parse_args()
    try:
        render(args.source, args.edits, args.destination, args.cut)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        parser.error(str(error))
