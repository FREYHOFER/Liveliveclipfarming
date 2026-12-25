"""Shared by the tests: spoken words without a recording."""
from clipfarm import config


def speech(text, start=0.0, step=0.4, pause=0.0):
    """Evenly spoken words; `pause` seconds of silence after every sentence."""
    words, at = [], start
    for token in text.split():
        words.append({"word": token, "start": round(at, 3), "end": round(at + step * 0.9, 3)})
        at += step + (pause if token.endswith((".", "?", "!")) else 0)
    return words


def settings(**sections):
    cfg = config.load()
    for name, values in sections.items():
        cfg[name].update(values)
    return cfg
