"""email breach check.

default source is xposedornot, free and public, no key needed.
  https://api.xposedornot.com/v1/check-email/{email}

haveibeenpwned gives better results but its paid now, around $4 a month.
key from https://haveibeenpwned.com/API/Key, then set HIBP_API_KEY or
"hibp_api_key" in the config file and it gets used instead.
"""

import os
import requests
from urllib.parse import quote

from modules.cache import cache_get, cache_set
from modules.config import get_setting
from modules.net_errors import friendly_network_error

XON_API_URL = "https://api.xposedornot.com/v1/check-email/{}"
HIBP_API_URL = "https://haveibeenpwned.com/api/v3/breachedaccount/{}"
CACHE_TTL = 24 * 3600  # breach data doesnt change minute to minute


def _check_via_xposedornot(email):
    # safe="@" so a normal address goes out looking exactly like it always
    # did, but a slash or a ? in one cant reshape the request
    url = XON_API_URL.format(quote(email, safe="@"))
    try:
        resp = requests.get(url, timeout=8)
    except requests.RequestException as e:
        return {"breached": None, "breaches": [], "error": friendly_network_error(e, url), "source": "XposedOrNot"}

    if resp.status_code == 200:
        data = resp.json()
        raw = data.get("breaches", [])
        # xposedornot nests the breach names in a single item list of
        # lists, [["SiteA", "SiteB"]], so unwrap it
        names = raw[0] if raw else []
        return {"breached": bool(names), "breaches": names, "error": None, "source": "XposedOrNot"}
    elif resp.status_code == 404:
        return {"breached": False, "breaches": [], "error": None, "source": "XposedOrNot"}
    elif resp.status_code == 429:
        return {
            "breached": None, "breaches": [],
            "error": "Rate limited (free tier: 2/sec, 100/day). Wait a bit and retry.",
            "source": "XposedOrNot",
        }
    else:
        return {
            "breached": None, "breaches": [],
            "error": f"XposedOrNot API returned status {resp.status_code}",
            "source": "XposedOrNot",
        }


def _check_via_hibp(email, api_key):
    headers = {"hibp-api-key": api_key, "User-Agent": "personal-osint-recon-tool"}
    url = HIBP_API_URL.format(quote(email, safe="@"))
    try:
        resp = requests.get(
            url,
            headers=headers,
            params={"truncateResponse": "true"},
            timeout=8,
        )
    except requests.RequestException as e:
        return {"breached": None, "breaches": [], "error": friendly_network_error(e, url), "source": "HIBP"}

    if resp.status_code == 200:
        breaches = [b["Name"] for b in resp.json()]
        return {"breached": True, "breaches": breaches, "error": None, "source": "HIBP"}
    elif resp.status_code == 404:
        return {"breached": False, "breaches": [], "error": None, "source": "HIBP"}
    else:
        return {
            "breached": None, "breaches": [],
            "error": f"HIBP API returned status {resp.status_code}",
            "source": "HIBP",
        }


def check_email(email, use_cache=True):
    # every mail provider treats addresses as case-insensitive in practice
    # even though the RFC doesnt have to, so normalize or "Test@X.com" and
    # "test@x.com" end up as two separate lookups and two cache entries
    email = email.strip().lower()

    cached = cache_get("email", email) if use_cache else None
    if cached is not None:
        return cached

    api_key = os.environ.get("HIBP_API_KEY") or get_setting("hibp_api_key")
    result = _check_via_hibp(email, api_key) if api_key else _check_via_xposedornot(email)

    if use_cache and result.get("error") is None:
        cache_set("email", email, result, ttl=CACHE_TTL)
    return result


# well known burner email providers. nowhere near all of them, theres
# hundreds, this just catches the common ones. its a static offline list
# because spotting a throwaway address is a spam question, not an osint one.
DISPOSABLE_DOMAINS = {
    "mailinator.com", "guerrillamail.com", "10minutemail.com", "tempmail.com",
    "throwawaymail.com", "yopmail.com", "getnada.com", "trashmail.com",
    "sharklasers.com", "maildrop.cc", "temp-mail.org", "fakeinbox.com",
    "dispostable.com", "mintemail.com",
}


def check_domain_signals(email):
    """
    two offline checks on the domain, no third party api, just dns and a
    static list:
      - has_mx: does it have mail servers at all (no MX means it cant
        receive email, which catches typos and dead parked domains)
      - is_disposable: is it a known burner provider
    """
    domain = email.split("@")[-1].lower().strip() if "@" in email else ""
    if not domain:
        return {"domain": None, "has_mx": None, "is_disposable": None}

    is_disposable = domain in DISPOSABLE_DOMAINS

    try:
        import dns.resolver
        answers = dns.resolver.resolve(domain, "MX", lifetime=6)
        has_mx = len(answers) > 0
    except Exception:
        has_mx = False

    return {"domain": domain, "has_mx": has_mx, "is_disposable": is_disposable}
