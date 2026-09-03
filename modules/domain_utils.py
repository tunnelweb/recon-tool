"""shared domain input cleanup. people paste a whole url when a tool asks for a
domain, this turns that into what whois, dns, crt.sh and wayback actually
want, instead of quietly failing on every one of them.
"""

import re


def normalize_domain(domain):
    if not domain:
        return domain

    domain = domain.strip().lower()
    domain = re.sub(r"^[a-z][a-z0-9+.-]*://", "", domain)  # strip any://scheme
    domain = domain.split("/")[0]                            # drop path/query/fragment
    domain = domain.split("?")[0].split("#")[0]
    domain = domain.split(":")[0]                             # drop a trailing :port
    if domain.startswith("www."):
        domain = domain[4:]

    return domain.strip(".")
