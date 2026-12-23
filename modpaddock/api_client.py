from importlib.metadata import PackageNotFoundError, version

from beamng_api import BeamNGClient

from .state import load_state

try:
    APP_VERSION = version("modpaddock")
except PackageNotFoundError:
    APP_VERSION = "0.2.0"

USER_AGENT = f"ModPaddock/{APP_VERSION} (+https://github.com/Neon727/ModPaddock)"

_client = None
_client_key = None


def _apply_user_agent(client: BeamNGClient) -> None:
    """Override the SDK's default User-Agent with ModPaddock's own."""
    # Underlying httpx.Client used for all API requests
    http_client = getattr(client, "client", None)
    if http_client is not None and hasattr(http_client, "headers"):
        http_client.headers["User-Agent"] = USER_AGENT
    # Also update the SDK's stored header dict for consistency
    if isinstance(getattr(client, "headers", None), dict):
        client.headers["User-Agent"] = USER_AGENT


def get_client() -> BeamNGClient:
    global _client, _client_key
    key = (load_state().get("api_key") or "").strip()
    if _client is None or _client_key != key:
        _client = BeamNGClient(api_key=key or None)
        _apply_user_agent(_client)
        _client_key = key
    return _client


def reset_client() -> None:
    global _client, _client_key
    _client = None
    _client_key = None
