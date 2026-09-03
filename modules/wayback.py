"""pulls historical snapshot timestamps for a domain out of the internet
archives cdx api. public, no key needed. good next to domain_info.py and
subdomain_enum.py for seeing how a site has shifted over time.

  https://web.archive.org/cdx/search/cdx
"""

import requests
from modules.cache import cache_get, cache_set
from modules.net_errors import friendly_network_error
from modules.domain_utils import normalize_domain

CDX_URL = "https://web.archive.org/cdx/search/cdx"
CACHE_TTL = 7 * 24 * 3600


def get_snapshots(domain, limit=25, use_cache=True):
    domain = normalize_domain(domain)

    cached = cache_get("wayback", f"{domain}:{limit}") if use_cache else None
    if cached is not None:
        return cached

    params = {
        "url": domain,
        "output": "json",
        "collapse": "timestamp:8",  # one snapshot per day max
        "limit": str(limit),
        "filter": "statuscode:200",
    }
    try:
        resp = requests.get(CDX_URL, params=params, timeout=10)
    except requests.RequestException as e:
        return {"snapshots": [], "error": friendly_network_error(e, CDX_URL)}

    if resp.status_code != 200:
        return {"snapshots": [], "error": f"CDX API returned status {resp.status_code}"}

    try:
        rows = resp.json()
    except ValueError:
        return {"snapshots": [], "error": "Malformed response"}

    if not rows or len(rows) < 2:
        result = {"snapshots": [], "error": None}
        if use_cache:
            cache_set("wayback", f"{domain}:{limit}", result, ttl=CACHE_TTL)
        return result

    header, *data_rows = rows
    idx = {name: i for i, name in enumerate(header)}
    snapshots = []
    for row in data_rows:
        ts = row[idx.get("timestamp", 1)]
        original = row[idx.get("original", 2)]
        snapshot_url = f"https://web.archive.org/web/{ts}/{original}"
        formatted_date = f"{ts[0:4]}-{ts[4:6]}-{ts[6:8]}"
        snapshots.append({"date": formatted_date, "url": snapshot_url})

    result = {"snapshots": snapshots, "error": None}
    if use_cache:
        cache_set("wayback", f"{domain}:{limit}", result, ttl=CACHE_TTL)
    return result
