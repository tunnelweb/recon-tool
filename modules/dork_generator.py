"""builds a list of search engine queries useful for recon on a name, username
or domain. theyre just query strings, running them is up to you.
"""


def generate_dorks(name=None, username=None, domain=None):
    dorks = []

    if name:
        q = f'"{name}"'
        dorks += [
            f'{q} site:linkedin.com',
            f'{q} site:facebook.com',
            f'{q} resume OR cv filetype:pdf',
            f'{q} site:pastebin.com',
            f'{q} "phone" OR "address" OR "email"',
        ]

    if username:
        u = f'"{username}"'
        dorks += [
            f'{u} site:github.com',
            f'{u} site:reddit.com',
            f'{u} intext:{u} -site:github.com -site:reddit.com',
            f'{u} filetype:pdf OR filetype:doc OR filetype:txt',
        ]

    if domain:
        d = domain
        dorks += [
            f'site:{d}',
            f'site:{d} filetype:pdf',
            f'site:{d} inurl:admin OR inurl:login',
            f'site:{d} intext:"index of"',
            f'"@{d}"',
        ]

    return dorks
