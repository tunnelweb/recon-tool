"""config file for api keys, so theres no exporting env vars every time you
open a terminal. order of precedence: env var, then config file, then
nothing.

it looks for the file at:
  1. whatever set_config_path() was called with (--config)
  2. $RECON_CONFIG_PATH
  3. ~/.recon-tool/config.json

format, every key optional:
{
  "hibp_api_key": "...",
  "numverify_api_key": "...",
  "shodan_api_key": "..."
}
"""

import os
import json

DEFAULT_CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".recon-tool", "config.json")

_config_path_override = None
_cached = None


def set_config_path(path):
    global _config_path_override, _cached
    _config_path_override = path
    _cached = None  # invalidate cache so it reloads from the new path


def _resolve_path():
    return _config_path_override or os.environ.get("RECON_CONFIG_PATH") or DEFAULT_CONFIG_PATH


def _load():
    global _cached
    if _cached is not None:
        return _cached
    path = _resolve_path()
    if not os.path.exists(path):
        _cached = {}
        return _cached
    try:
        with open(path, "r") as f:
            _cached = json.load(f)
    except (json.JSONDecodeError, OSError):
        _cached = {}
    return _cached


def get_setting(key, default=None):
    """env var wins if its set (uppercased), otherwise fall back to the config file."""
    env_key = key.upper()
    if env_key in os.environ:
        return os.environ[env_key]
    return _load().get(key, default)


def get_config_path():
    """where the config file resolves to right now, for a settings ui to show."""
    return _resolve_path()


def read_config():
    """returns the raw config file contents as a dict (no env var overrides applied)."""
    return dict(_load())


def _lock_down(path):
    # the config holds api keys, so it has no business being world readable.
    # 0600 on the file, 0700 on the folder. windows doesnt do unix modes so
    # this quietly does nothing there, which is fine.
    for target, mode in ((os.path.dirname(path), 0o700), (path, 0o600)):
        try:
            os.chmod(target, mode)
        except OSError:
            pass


def write_config(updates):
    """
    merges `updates` into the config file and writes it back, making the
    file and folder if theyre not there yet. empty strings are kept, so
    clearing a field in the settings ui actually clears it on disk.
    """
    global _cached
    path = _resolve_path()
    current = read_config()
    current.update(updates)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(current, f, indent=2)
    _lock_down(path)
    _cached = current
    return path


def write_default_config():
    """creates a starter config file with empty slots, if theres none already."""
    path = _resolve_path()
    if os.path.exists(path):
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(
            {"hibp_api_key": "", "numverify_api_key": "", "shodan_api_key": ""},
            f,
            indent=2,
        )
    _lock_down(path)
    return path
