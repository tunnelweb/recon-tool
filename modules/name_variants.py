"""turns a real name into the username patterns people actually use, so we can
search someone by name the same way we search a known handle, just against a
pile of guesses instead of one exact string.

it cant cover everything and it gets noisy on common names, so treat a hit
from this like any other username hit, a lead worth a look.
"""

import re


def generate_candidates(name, max_candidates=8):
    parts = [p for p in re.split(r"\s+", name.strip().lower()) if p]
    parts = [re.sub(r"[^a-z0-9]", "", p) for p in parts]
    parts = [p for p in parts if p]
    if not parts:
        return []

    first = parts[0]
    last = parts[-1] if len(parts) > 1 else ""
    initial = first[0] if first else ""

    candidates = []

    def add(c):
        if c and c not in candidates:
            candidates.append(c)

    if last and last != first:
        add(first + last)
        add(first + "." + last)
        add(first + "_" + last)
        add(initial + last)
        add(first + last[0])
        add(last + first)
        add(last + "." + first)
    add(first)
    if last and last != first:
        add(last)

    return candidates[:max_candidates]
