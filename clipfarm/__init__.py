"""Recording -> analysis -> candidates -> one chosen clip -> A/B variants -> manifest. Runs locally, posts nothing."""
import os

__version__ = "2.0.0"


def typed(text):
    """Show commands the way they are typed on this system; farm.cmd picks the right Python on Windows."""
    return text.replace("python -m clipfarm", ".\\farm") if os.name == "nt" else text
