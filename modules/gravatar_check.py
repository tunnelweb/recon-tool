"""checks whether an email has a public gravatar. this is opt-in data by
design, the whole point of gravatar is showing your photo on sites you never
uploaded it to, and the profile json only holds fields the person filled in
themselves, linked accounts included.

  https://www.gravatar.com/avatar/{md5}?d=404  200 if a photo is set, 404 if not
  https://www.gravatar.com/{md5}.json          public profile, if they made one
"""

import hashlib
import requests

from modules.cache import cache_get, cache_set
from modules.net_errors import friendly_network_error

AVATAR_URL = "https://www.gravatar.com/avatar/{}?d=404"
PROFILE_URL = "https://www.gravatar.com/{}.json"
CACHE_TTL = 24 * 3600


def _email_hash(email):
    return hashlib.md5(email.strip().lower().encode("utf-8")).hexdigest()


def check_gravatar(email, use_cache=True):
    cached = cache_get("gravatar", email) if use_cache else None
    if cached is not None:
        return cached

    email_hash = _email_hash(email)
    avatar_url = AVATAR_URL.format(email_hash)

    try:
        resp = requests.get(avatar_url, timeout=8)
    except requests.RequestException as e:
        return {"has_avatar": None, "profile": None, "error": friendly_network_error(e, avatar_url)}

    has_avatar = resp.status_code == 200
    profile = None

    if has_avatar:
        profile_url = PROFILE_URL.format(email_hash)
        try:
            presp = requests.get(profile_url, timeout=8)
            if presp.status_code == 200:
                entries = presp.json().get("entry", [])
                if entries:
                    entry = entries[0]
                    profile = {
                        "display_name": entry.get("displayName"),
                        "profile_url": entry.get("profileUrl"),
                        "location": entry.get("currentLocation"),
                        "accounts": [
                            {"name": a.get("name"), "url": a.get("url")}
                            for a in entry.get("accounts", [])
                        ],
                    }
        except requests.RequestException:
            pass  # the profile is a bonus, dont fail the whole check over a timeout

    result = {
        "has_avatar": has_avatar, "profile": profile, "error": None,
        "avatar_url": avatar_url if has_avatar else None,
    }
    if use_cache:
        cache_set("gravatar", email, result, ttl=CACHE_TTL)
    return result
