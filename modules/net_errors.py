"""turns a raw requests exception into something readable instead of a wall of
"NameResolutionError(...)". every module that touches the network runs its
errors through here first, so they read the same whichever api choked.
"""

import re
from urllib.parse import urlparse


_SECRETS = re.compile(r"((?:access_key|api_?key|apikey|token|secret|password)=)[^&\s'\"()]+", re.I)


def _host_from_url(url):
    try:
        return urlparse(url).netloc or url
    except Exception:
        return url


def _redact(msg):
    # requests puts the whole url in its exceptions, query string and all, so
    # an api key can walk straight out into the report or the terminal. take
    # the value off anything that looks like a key before it goes anywhere.
    return _SECRETS.sub(r"\1REDACTED", msg)


def friendly_network_error(exc, url=None):
    host = _host_from_url(url) if url else "the server"
    msg = _redact(str(exc))
    lowered = msg.lower()

    if "nameresolutionerror" in lowered or "getaddrinfo failed" in lowered or "failed to resolve" in lowered:
        return (
            f"couldn't resolve {host}, this is almost always a dns/connectivity issue on "
            f"your end (no internet, a vpn/firewall/pihole blocking it) rather than a bug "
            f"in the tool. try opening https://{host} in a browser, if that doesn't load "
            f"either, that confirms it. if it does load fine, the site may be blocking "
            f"scripted requests specifically."
        )

    if "timed out" in lowered or "timeout" in lowered:
        return f"{host} took too long to respond (timed out), might just be slow right now, worth retrying."

    if "connection refused" in lowered:
        return f"{host} refused the connection outright, it might be down, or actively blocking this."

    if "certificate" in lowered or "ssl" in lowered:
        return f"ssl/certificate error talking to {host}, could be a proxy, vpn, or an outdated cert store on your end."

    if "connectionreseterror" in lowered or "connection reset" in lowered:
        return f"connection to {host} got reset mid-request, network hiccup, safe to retry."

    # nothing friendlier for this one, so just strip the nested exception
    # repr off it rather than dumping the whole thing raw
    cleaned = re.sub(r"HTTPS?ConnectionPool.*?\)\)", "", msg).strip(" :()")
    return cleaned or msg
