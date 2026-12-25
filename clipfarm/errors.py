"""Expected failures: a clear German message, the next step and a stable exit code (documented in the runbook)."""


class ClipError(Exception):
    code = 1

    def __init__(self, message, hint=""):
        super().__init__(message)
        self.hint = hint


class UsageProblem(ClipError):
    """Unknown candidate, broken configuration or an invalid test."""
    code = 2


class InputProblem(ClipError):
    """File missing, damaged, still being written, too short or without a picture."""
    code = 3


class ToolMissing(ClipError):
    code = 4


class NoAudio(ClipError):
    code = 5


class TranscriberMissing(ClipError):
    code = 6


class NoSpeech(ClipError):
    code = 7


class NoCandidates(ClipError):
    code = 8


class RenderFailed(ClipError):
    code = 9


class NotReleased(ClipError):
    """The manual privacy review is open or found a problem."""
    code = 10
