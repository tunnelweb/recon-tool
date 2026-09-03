"""boils a hit down to a green/yellow/red tier, off the name_match and
username_match signals username_search.py already worked out.

  green   every signal we could actually check came back positive
  red     we checked at least one and none of them did
  yellow  nothing to check (no --name given), or a mixed result

search_username hits only ever have name_match, cross-checking a handle
against itself means nothing. search_name hits can have both, since those
are guessed handles going up against two separate signals.

green means look here first, not confirmed.
"""

POSITIVE_VALUES = ("exact", "partial", "found")
NEGATIVE_VALUES = ("none",)


def confidence_tier(result):
    name_match = result.get("name_match")
    username_match = result.get("username_match")

    signals_checked = [s for s in (name_match, username_match) if s is not None]
    if not signals_checked:
        return "yellow"

    positive = sum(1 for s in signals_checked if s in POSITIVE_VALUES)
    negative = sum(1 for s in signals_checked if s in NEGATIVE_VALUES)

    if positive and not negative:
        return "green"
    if negative and not positive:
        return "red"
    return "yellow"


# one place for the colors so cli, gui, html and pdf all agree
ANSI = {"green": "\033[92m", "yellow": "\033[93m", "red": "\033[91m", "reset": "\033[0m"}
HEX = {"green": "#7fa96b", "yellow": "#c6a02c", "red": "#c8695e"}
# darker than the HEX pair above, these land on white paper not the dark ui
RGB = {"green": (74, 110, 56), "yellow": (140, 107, 20), "red": (160, 62, 52)}
