"""phone number lookup, carrier, line type, rough location.

uses numverify if you have a key. caps out at 100 requests a month on the
free tier so go easy on it, key from
  https://numverify.com/product
and it goes in NUMVERIFY_API_KEY or "numverify_api_key" in the config file.

the free tier is http only, which means the key and the number youre looking
up both cross the wire in the clear. so this asks over https first and only
drops to http if numverify says the plan wont allow it, and when it does drop
it says so in the result rather than doing it quietly.

no key just falls back to the phonenumbers library for an offline parse,
country and region guessed from the format itself. less detail but instant.
"""

import re
import requests
from modules.cache import cache_get, cache_set
from modules.config import get_setting
from modules.net_errors import friendly_network_error

NUMVERIFY_URL = "https://apilayer.net/api/validate"
NUMVERIFY_URL_PLAIN = "http://apilayer.net/api/validate"
# apilayers code for "your plan doesnt include https"
HTTPS_RESTRICTED_CODE = 105
CACHE_TTL = 30 * 24 * 3600  # carrier/line-type info is effectively static


def _ask_numverify(url, phone, api_key):
    try:
        resp = requests.get(
            url,
            params={"access_key": api_key, "number": phone},
            timeout=8,
        )
    except requests.RequestException as e:
        return None, {"valid": None, "error": friendly_network_error(e, url), "source": "NumVerify"}

    if resp.status_code != 200:
        return None, {"valid": None, "error": f"NumVerify returned status {resp.status_code}", "source": "NumVerify"}

    try:
        return resp.json(), None
    except ValueError:
        return None, {"valid": None, "error": "NumVerify sent back something that wasn't JSON", "source": "NumVerify"}


def _check_via_numverify(phone, api_key):
    data, failure = _ask_numverify(NUMVERIFY_URL, phone, api_key)
    warning = None

    # a free key gets refused over https, so fall back rather than just
    # failing, but hand the warning back up so it can be shown
    if data and isinstance(data.get("error"), dict) and data["error"].get("code") == HTTPS_RESTRICTED_CODE:
        data, failure = _ask_numverify(NUMVERIFY_URL_PLAIN, phone, api_key)
        warning = ("NumVerify's free plan doesn't allow HTTPS, so this lookup went over plain "
                   "HTTP. Your API key and the number were sent unencrypted.")

    if failure is not None:
        return failure

    if not data.get("valid", False) and data.get("error"):
        return {"valid": None, "error": data["error"].get("info", "Unknown error"), "source": "NumVerify"}

    return {
        "valid": data.get("valid"),
        "number": data.get("number"),
        "country": data.get("country_name"),
        "location": data.get("location"),
        "carrier": data.get("carrier"),
        "line_type": data.get("line_type"),
        "error": None,
        "warning": warning,
        "source": "NumVerify",
    }


def _check_offline(phone):
    try:
        import phonenumbers
        from phonenumbers import geocoder, carrier as pn_carrier
    except ImportError:
        return {
            "valid": None,
            "error": (
                "No NUMVERIFY_API_KEY set and the optional 'phonenumbers' "
                "package isn't installed (pip install phonenumbers), "
                "can't do even an offline lookup."
            ),
            "source": "offline",
        }

    try:
        parsed = phonenumbers.parse(phone, None)
    except phonenumbers.NumberParseException as e:
        return {"valid": False, "error": str(e), "source": "offline"}

    return {
        "valid": phonenumbers.is_valid_number(parsed),
        "number": phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164),
        "country": geocoder.description_for_number(parsed, "en"),
        "location": geocoder.description_for_number(parsed, "en"),
        "carrier": pn_carrier.name_for_number(parsed, "en") or None,
        "line_type": None,
        "error": None,
        "source": "offline (phonenumbers)",
    }


def _cache_key_for(phone):
    # "+1 415-555-2671", "+14155552671" and "(415) 555-2671" are one
    # number, so key the cache off E.164 when it parses, otherwise a bit of
    # spacing burns another numverify request on the same lookup. falls
    # back to a lightly cleaned raw string when it doesnt parse.
    try:
        import phonenumbers
        parsed = phonenumbers.parse(phone, None)
        return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    except Exception:
        return re.sub(r"[\s\-().]", "", phone.strip())


def check_phone(phone, use_cache=True):
    cache_key = _cache_key_for(phone)
    cached = cache_get("phone", cache_key) if use_cache else None
    if cached is not None:
        return cached

    api_key = get_setting("numverify_api_key")
    result = _check_via_numverify(phone, api_key) if api_key else _check_offline(phone)

    if use_cache and result.get("error") is None:
        cache_set("phone", cache_key, result, ttl=CACHE_TTL)
    return result
