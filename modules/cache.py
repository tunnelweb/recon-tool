"""simple file cache with a ttl, for anything hitting a rate limited api.
its just a json blob on disk keyed by "<namespace>:<key>" with an expiry,
so re-running a scan on the same target doesnt burn the quota twice.
"""

import os
import json
import time
import hashlib
import tempfile

CACHE_DIR = os.environ.get(
    "RECON_CACHE_DIR",
    os.path.join(os.path.expanduser("~"), ".recon-tool", "cache"),
)
_DEFAULT_TTL = 3600  # 1 hour


def _cache_path():
    os.makedirs(CACHE_DIR, exist_ok=True)
    return os.path.join(CACHE_DIR, "cache.json")


def _key_hash(namespace, key):
    raw = f"{namespace}:{key}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _load():
    path = _cache_path()
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def _save(data):
    path = _cache_path()
    # write to a temp file then swap it in, so a crash halfway through
    # cant leave a corrupted cache behind
    fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        os.replace(tmp_path, path)
    except OSError:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def cache_get(namespace, key):
    """returns the cached value, or none if missing/expired."""
    data = _load()
    entry = data.get(_key_hash(namespace, key))
    if not entry:
        return None
    if entry["expires_at"] < time.time():
        return None
    return entry["value"]


def cache_set(namespace, key, value, ttl=_DEFAULT_TTL):
    data = _load()
    data[_key_hash(namespace, key)] = {
        "expires_at": time.time() + ttl,
        "value": value,
    }
    _save(data)


def cache_clear():
    path = _cache_path()
    if os.path.exists(path):
        os.remove(path)
