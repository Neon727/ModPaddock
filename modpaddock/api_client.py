from beamng_api import BeamNGClient

from .state import load_state

_client = None
_client_key = None


def get_client() -> BeamNGClient:
    global _client, _client_key
    key = (load_state().get("api_key") or "").strip()
    if _client is None or _client_key != key:
        _client = BeamNGClient(api_key=key or None)
        _client_key = key
    return _client


def reset_client() -> None:
    global _client, _client_key
    _client = None
    _client_key = None
