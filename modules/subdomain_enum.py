"""subdomain enumeration through crt.sh, which indexes certificate transparency
logs. every publicly trusted ca has to publish to those, so this is passive,
nothing goes near the targets own servers.

crt.sh is a free community service and rate limits hard under load, so this
retries with backoff and caches the result, a full query takes a few seconds
and the answer isnt going to change within the hour.
"""

import time
import requests

from modules.cache import cache_get, cache_set
from modules.net_errors import friendly_network_error
from modules.domain_utils import normalize_domain

MAX_RETRIES = 3
BACKOFF_BASE_SECONDS = 3
CACHE_TTL = 3600


def enumerate_subdomains(domain, on_status=None, use_cache=True):
    domain = normalize_domain(domain)

    cached = cache_get("subdomains", domain) if use_cache else None
    if cached is not None:
        if on_status:
            on_status("Using cached crt.sh results")
        return cached

    url = "https://crt.sh/"
    params = {"q": f"%.{domain}", "output": "json"}

    last_error = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.get(url, params=params, timeout=15)
        except requests.RequestException as e:
            last_error = friendly_network_error(e, url)
            break  # retrying wont fix a connection level error

        if resp.status_code == 200:
            try:
                data = resp.json()
            except ValueError:
                return {"error": "Could not parse crt.sh response", "subdomains": []}

            names = set()
            for entry in data:
                for name in entry.get("name_value", "").split("\n"):
                    name = name.strip().lower()
                    if name and "*" not in name:
                        names.add(name)
            result = {"error": None, "subdomains": sorted(names)}
            if use_cache:
                cache_set("subdomains", domain, result, ttl=CACHE_TTL)
            return result

        elif resp.status_code == 429 and attempt < MAX_RETRIES:
            wait = BACKOFF_BASE_SECONDS * (2 ** (attempt - 1))
            if on_status:
                on_status(f"crt.sh rate limited, retrying in {wait}s (attempt {attempt}/{MAX_RETRIES})")
            time.sleep(wait)
            last_error = "Rate limited (429)"
            continue

        else:
            last_error = f"crt.sh returned status {resp.status_code}"
            break

    return {"error": last_error or "crt.sh request failed after retries", "subdomains": []}
