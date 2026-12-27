"""Find a broken mod by disabling half of the suspects at a time.

The session lives in state["troubleshoot"], so it survives a restart. Each step is
saved before any file moves: if a move fails, applying again finishes the job.
"""
from . import mods_service as svc
from .state import load_state, mutate_state

KEY = "troubleshoot"


def _save(session: dict | None) -> None:
    mutate_state(lambda s: s.__setitem__(KEY, session))


def status() -> dict | None:
    return load_state().get(KEY)


def _session() -> dict:
    session = status()
    if not session:
        raise ValueError("Troubleshooting is not running")
    return session


def apply() -> dict:
    """Make the mods on disk match the current step."""
    session = _session()
    wanted = set(session["testing"])
    installed = {m["filename"] for m in svc.scan_installed()}
    # Disable first, and only ever touch mods that were enabled at the start.
    for name in session["original"]:
        if name in installed and name not in wanted:
            svc.disable_mod(name)
    for name in session["original"]:
        if name in installed and name in wanted:
            svc.enable_mod(name)
    session["applied"] = True
    _save(session)
    return session


def start() -> dict:
    if status():
        raise ValueError("Troubleshooting is already running")
    enabled = [m["filename"] for m in svc.scan_installed() if m["enabled"]]
    if not enabled:
        raise ValueError("There are no enabled mods to test")
    _save({
        "stage": "baseline", "original": enabled, "suspects": enabled,
        "testing": [], "round": 1, "culprit": None, "applied": False,
    })
    return apply()


def answer(broken: bool, round_number: int) -> dict:
    session = _session()
    if not session["applied"]:
        raise ValueError("Finish applying this step before answering")
    # The round number stops a double click from counting as two answers.
    if session["stage"] == "done" or round_number != session["round"]:
        raise ValueError("That step has already been answered")
    suspects, testing = session["suspects"], session["testing"]

    if session["stage"] == "baseline":
        if broken:
            # Still broken with every suspect off, so no mod is to blame.
            suspects = []
    else:
        tested = set(testing)
        suspects = testing if broken else [n for n in suspects if n not in tested]

    if session["stage"] == "baseline" and suspects:
        session["stage"] = "search"
    if len(suspects) <= 1:
        session.update(stage="done", culprit=suspects[0] if suspects else None, testing=[])
    else:
        session["testing"] = suspects[: (len(suspects) + 1) // 2]
    session.update(suspects=suspects, round=session["round"] + 1, applied=False)
    _save(session)
    return apply()


def finish(disable_culprit: bool = False) -> None:
    """Restore the starting setup, optionally leaving the culprit off."""
    session = _session()
    skip = {session["culprit"]} if disable_culprit and session["culprit"] else set()
    session.update(testing=[n for n in session["original"] if n not in skip], applied=False)
    _save(session)
    apply()
    _save(None)
