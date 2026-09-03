"""searches psbdmp.ws, a public index of pastebin dumps, for pastes mentioning
a term, usually an email or username. good for cross-referencing whatever
email_check.py turns up. no key needed.

  https://psbdmp.ws/api/search/{query}
"""

import requests
from urllib.parse import quote
from modules.cache import cache_get, cache_set
from modules.net_errors import friendly_network_error

PSBDMP_URL = "https://psbdmp.ws/api/search/{}"
CACHE_TTL = 12 * 3600


def search_pastes(query, use_cache=True):
    cached = cache_get("paste", query) if use_cache else None
    if cached is not None:
        return cached

    url = PSBDMP_URL.format(quote(query, safe="@"))
    try:
        resp = requests.get(url, timeout=10)
    except requests.RequestException as e:
        return {"found": None, "pastes": [], "error": friendly_network_error(e, url), "source": "psbdmp"}

    if resp.status_code != 200:
        result = {
            "found": None, "pastes": [],
            "error": f"psbdmp returned status {resp.status_code}",
            "source": "psbdmp",
        }
        return result

    try:
        data = resp.json()
    except ValueError:
        return {"found": None, "pastes": [], "error": "Malformed response", "source": "psbdmp"}

    items = data.get("data", []) or data.get("data_", []) or []
    pastes = [
        {
            "id": item.get("id"),
            "date": item.get("time") or item.get("date"),
            "url": f"https://pastebin.com/{item.get('id')}" if item.get("id") else None,
        }
        for item in items
    ]

    result = {"found": bool(pastes), "pastes": pastes, "error": None, "source": "psbdmp"}
    if use_cache:
        cache_set("paste", query, result, ttl=CACHE_TTL)
    return result
