"""whois registration data plus the usual dns records. public registries and
nameservers only, nothing gets sent to the targets own infrastructure.
"""

import whois as whois_lib
import dns.resolver

from modules.cache import cache_get, cache_set
from modules.domain_utils import normalize_domain

DNS_RECORD_TYPES = ["A", "AAAA", "MX", "NS", "TXT", "CNAME"]
CACHE_TTL = 3600  # whois and dns dont change minute to minute, an hour is plenty


def get_whois(domain):
    try:
        w = whois_lib.whois(domain)
        return {
            "registrar": w.registrar,
            "creation_date": _stringify(w.creation_date),
            "expiration_date": _stringify(w.expiration_date),
            "updated_date": _stringify(w.updated_date),
            "name_servers": list(w.name_servers) if w.name_servers else [],
            "org": w.org,
            "country": w.country,
            "error": None,
        }
    except Exception as e:
        return {"error": str(e)}


def get_dns_records(domain):
    records = {}
    for rtype in DNS_RECORD_TYPES:
        try:
            answers = dns.resolver.resolve(domain, rtype, lifetime=6)
            records[rtype] = [str(r) for r in answers]
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
            records[rtype] = []
        except Exception as e:
            records[rtype] = [f"error: {e}"]
    return records


def _stringify(value):
    # whois dates sometimes come back as a list of datetimes instead of
    # one, no idea why, just take the first
    if isinstance(value, list):
        value = value[0] if value else None
    return str(value) if value else None


def get_domain_info(domain, use_cache=True, on_progress=None):
    """
    on_progress, if given, fires as on_progress(stage, total) at each step
    (1=whois done, 2=dns done) so a caller can drive a real progress bar
    instead of just spinning.
    """
    # dns is case-insensitive by spec, so "Example.com" and "example.com"
    # are one domain, normalize here or the cache splits in two and we run
    # the same lookup twice. also cuts a pasted url down to the domain.
    domain = normalize_domain(domain)

    cached = cache_get("domain", domain) if use_cache else None
    if cached is not None:
        if on_progress:
            on_progress(2, 2)
        return cached

    whois_result = get_whois(domain)
    if on_progress:
        on_progress(1, 2)

    dns_result = get_dns_records(domain)
    if on_progress:
        on_progress(2, 2)

    result = {"whois": whois_result, "dns": dns_result}

    # only cache if whois worked, no point locking in a failed lookup
    if use_cache and result["whois"].get("error") is None:
        cache_set("domain", domain, result, ttl=CACHE_TTL)
    return result
