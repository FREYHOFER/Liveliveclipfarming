"""Everything that talks to FFmpeg. Only ffmpeg is needed, no ffprobe; it runs below normal process priority."""
from functools import lru_cache
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import wave

from .errors import InputProblem, NoAudio, ToolMissing

VIDEO = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
LOW_PRIORITY = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
INSTALL = "Im Repo-Ordner einmalig .\\farm setup ausführen (ohne Windows: pip install -r requirements.txt)."


@lru_cache
def ffmpeg():
    """CLIPFARM_FFMPEG, then PATH, then the binary inside the imageio-ffmpeg package."""
    wanted = os.environ.get("CLIPFARM_FFMPEG")
    if wanted:
        if not shutil.which(wanted):
            raise ToolMissing(f"CLIPFARM_FFMPEG zeigt auf keine ausführbare Datei: {wanted}", INSTALL)
        return shutil.which(wanted)
    found = shutil.which("ffmpeg")
    if not found:
        try:
            from imageio_ffmpeg import get_ffmpeg_exe
            found = get_ffmpeg_exe()
        except (ImportError, RuntimeError):
            raise ToolMissing("FFmpeg wurde nicht gefunden.", INSTALL) from None
    return found


def call(args, failure=None, cwd=None):
    """Run FFmpeg and return (stdout bytes, log text). `failure` is raised with FFmpeg's own reason attached."""
    done = subprocess.run([ffmpeg(), "-nostdin", "-hide_banner", *map(str, args)], cwd=cwd,
                          capture_output=True, creationflags=LOW_PRIORITY)
    log = done.stderr.decode("utf-8", "replace")
    if done.returncode and failure:
        reason = [line.strip() for line in log.splitlines() if line.strip()][-3:]
        raise type(failure)(f"{failure} FFmpeg meldet: {' | '.join(reason)}", failure.hint)
    return done.stdout, log


def source_args(source):
    """The whitelist keeps a disguised playlist from opening network addresses."""
    return ["-protocol_whitelist", "file", "-i", Path(source).resolve()]


def probe(source):
    """Read duration, picture and sound from FFmpeg's banner. duration is None for many browser recordings."""
    _, log = call(source_args(source))
    if not re.search(r"^Input #0", log, re.M):
        reason = next((x for x in ("moov atom not found", "Invalid data found when processing input") if x in log), "")
        raise InputProblem(f"Datei ist beschädigt oder kein Video: {Path(source).name}" + (f" ({reason})" if reason else ""),
                           "Aufnahme erneut übertragen oder aus der Aufnahme-App neu exportieren.")
    picture = next((line for line in log.splitlines()
                    if re.search(r"Stream #.*: Video:", line) and "attached pic" not in line), None)
    size = picture and re.search(r", (\d{2,5})x(\d{2,5})", picture)
    if not size:
        raise InputProblem(f"Keine Bildspur gefunden: {Path(source).name}", "Eine Videodatei wählen, keine Tonaufnahme.")
    width, height = map(int, size.groups())
    turn = re.search(r"rotation of (-?[\d.]+) degrees", log)
    if turn and round(abs(float(turn[1]))) % 180 == 90:
        width, height = height, width
    length = re.search(r"Duration: (\d+):(\d\d):(\d\d(?:\.\d+)?)", log)
    fps = re.search(r"([\d.]+) fps", picture)
    sound = re.search(r"Stream #.*: Audio: (\w+)", log)
    return {
        "duration": int(length[1]) * 3600 + int(length[2]) * 60 + float(length[3]) if length else None,
        "width": width, "height": height, "fps": float(fps[1]) if fps else None,
        "video": re.search(r"Video: (\w+)", picture)[1], "audio": sound[1] if sound else None,
        "tracks": len(re.findall(r"Stream #.*: Audio:", log)),
        "hdr": bool(re.search(r"arib-std-b67|smpte2084", picture)),
        "gps": bool(re.search(r"^\s*(?:location|com\.apple\.quicktime\.location\.ISO6709)[\w-]*\s*:", log, re.M | re.I)),
    }


def check_file(source):
    """Catch what goes wrong between phone and PC before any expensive step."""
    source = Path(source)
    if not source.is_file():
        raise InputProblem(f"Datei nicht gefunden: {source}", "Pfade mit Leerzeichen in Anführungszeichen setzen.")
    if source.suffix.lower() not in VIDEO:
        raise InputProblem(f"Kein unterstütztes Videoformat: {source.name}", "Möglich: " + ", ".join(sorted(VIDEO)))
    size = source.stat().st_size
    if not size:
        raise InputProblem(f"Datei ist leer: {source.name}")
    declared = re.fullmatch(r"Sichtfenster-.*-(\d+)B", source.stem)  # the app writes the final size into the name
    if declared and int(declared[1]) != size:
        raise InputProblem(f"Übertragung unvollständig: {size} von {declared[1]} Bytes ({source.name})",
                           "Datei erneut vom iPhone übertragen.")
    if time.time() - source.stat().st_mtime < 20:
        time.sleep(1)
        if source.stat().st_size != size:
            raise InputProblem(f"Datei wird noch geschrieben: {source.name}", "Aufnahme beenden oder Kopie abwarten.")
    return source


def fingerprint(source):
    """Identify the content, so that a reused name like Aufnahme.mp4 never mixes two recordings."""
    size = source.stat().st_size
    digest = hashlib.sha256(str(size).encode())
    with source.open("rb") as f:
        digest.update(f.read(1 << 20))
        f.seek(max(0, size - (1 << 20)))
        digest.update(f.read())
    return digest.hexdigest()[:12]


def brightness(source, at):
    """Decode one frame; returns its mean brightness 0..255 or None if the picture cannot be decoded."""
    raw, _ = call(["-v", "error", "-ss", round(at, 3), *source_args(source), "-map", "0:V:0", "-frames:v", 1,
                   "-vf", "scale=16:16", "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1"])
    return sum(raw) / len(raw) if raw else None


def extract_audio(source, target):
    """16 kHz mono WAV on the video's clock; gaps in browser recordings are filled so that captions stay in sync."""
    _, log = call(["-y", *source_args(source), "-map", "0:a:0", "-vn", "-af",
                   "aresample=16000:async=1:first_pts=0,volumedetect", "-ac", 1, "-ar", 16000, "-c:a", "pcm_s16le", target],
                  InputProblem("Tonspur nicht lesbar.", "Aufnahme erneut übertragen."))
    with wave.open(str(target), "rb") as f:
        duration = f.getnframes() / f.getframerate()
    peak, mean = (re.search(rf"{kind}_volume: (-?[\d.]+) dB", log) for kind in ("max", "mean"))
    if not duration or not peak or float(peak[1]) < -50:
        raise NoAudio("Die Tonspur ist stumm.", "Mikrofon in der Aufnahme-App prüfen "
                      "(Sichtfenster: Mikrofonton vor dem Kamerastart aktivieren).")
    # Speech pauses are quieter than the recording's own average, whatever its level is.
    limit = max(-50.0, min(-28.0, float(mean[1]) - 10))
    _, log = call(["-i", target, "-af", f"silencedetect=noise={limit:.0f}dB:d=0.3", "-f", "null", "-"],
                  InputProblem("Tonanalyse fehlgeschlagen."))
    starts = [max(0.0, float(x)) for x in re.findall(r"silence_start: (-?[\d.]+)", log)]
    ends = [float(x) for x in re.findall(r"silence_end: (-?[\d.]+)", log)]
    ends += [duration] * (len(starts) - len(ends))
    return {"wav": target, "duration": duration, "mean_db": float(mean[1]), "max_db": float(peak[1]),
            "silences": [[round(a, 3), round(b, 3)] for a, b in zip(starts, ends)]}


def missing_filters(*names):
    known = call(["-v", "error", "-filters"])[0].decode("utf-8", "replace")
    return [n for n in names if not re.search(rf"^\s*\S+\s+{n}\s", known, re.M)]

