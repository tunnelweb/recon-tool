"""username enumeration, checks whether a handle exists on a pile of platforms
by hitting each profile url and reading what comes back. runs in parallel but
throttled, with a progress callback so a gui can stream results in live.

two things sit on top of the plain "did it 200" check.

soft-404s: a lot of sites serve a "user not found" page with a 200 status, so
a raw status check reports those as hits. SOFT_404_MARKERS holds a snippet of
that page per site, and we flip exists back to False when it turns up.

name matching: pass a real name in and the page text of every hit gets
checked for it, either an exact phrase or a partial (all the words present,
not necessarily together). it works the other way round too, search_name can
take a handle you already confirmed and look for it on pages found by name
guessing. that direction is the stronger one, a bio linking to another
account is a deliberate choice by whoever owns the profile.

none of it proves anything, its all for deciding which hits to look at first.
"""

import time
import random
import re
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote

from modules.cache import cache_get, cache_set
from modules.net_errors import friendly_network_error

SITES = {
    "GitHub": "https://github.com/{}",
    "GitLab": "https://gitlab.com/{}",
    "Bitbucket": "https://bitbucket.org/{}/",
    "Reddit": "https://www.reddit.com/user/{}",
    "Twitter/X": "https://x.com/{}",
    "Instagram": "https://www.instagram.com/{}",
    "Facebook": "https://www.facebook.com/{}",
    "Steam": "https://steamcommunity.com/id/{}",
    "Twitch": "https://www.twitch.tv/{}",
    "TikTok": "https://www.tiktok.com/@{}",
    "YouTube": "https://www.youtube.com/@{}",
    "Pinterest": "https://www.pinterest.com/{}",
    "Tumblr": "https://{}.tumblr.com",
    "SoundCloud": "https://soundcloud.com/{}",
    "Spotify": "https://open.spotify.com/user/{}",
    "DeviantArt": "https://{}.deviantart.com",
    "Keybase": "https://keybase.io/{}",
    "Bluesky": "https://bsky.app/profile/{}.bsky.social",
    "Threads": "https://www.threads.net/@{}",
    "Mastodon": "https://mastodon.social/@{}",
    "Snapchat": "https://www.snapchat.com/add/{}",
    "Vimeo": "https://vimeo.com/{}",
    "Flickr": "https://www.flickr.com/people/{}",
    "Medium": "https://medium.com/@{}",
    "Dev.to": "https://dev.to/{}",
    "HackerNews": "https://news.ycombinator.com/user?id={}",
    "ProductHunt": "https://www.producthunt.com/@{}",
    "Behance": "https://www.behance.net/{}",
    "Dribbble": "https://dribbble.com/{}",
    "Patreon": "https://www.patreon.com/{}",
    "Ko-fi": "https://ko-fi.com/{}",
    "Letterboxd": "https://letterboxd.com/{}",
    "MyAnimeList": "https://myanimelist.net/profile/{}",
    "AniList": "https://anilist.co/user/{}",
    "Roblox": "https://www.roblox.com/user.aspx?username={}",
    "Chess.com": "https://www.chess.com/member/{}",
    "Lichess": "https://lichess.org/@/{}",
    "Telegram": "https://t.me/{}",
    "VK": "https://vk.com/{}",
    "Quora": "https://www.quora.com/profile/{}",
    "Kaggle": "https://www.kaggle.com/{}",
    "Replit": "https://replit.com/@{}",
    "CodePen": "https://codepen.io/{}",
    "NPM": "https://www.npmjs.com/~{}",
    "Docker Hub": "https://hub.docker.com/u/{}",
}

# best effort "not found" text for the sites that soft-404, 200 status on
# a "no such user" page. sites redo their markup so these go stale, and if
# one starts getting it wrong the fix is nearly always its entry here.
# case-insensitive substring match.
SOFT_404_MARKERS = {
    "GitHub": ["Not Found"],
    "Reddit": ["Sorry, nobody on Reddit goes by that name", "page not found"],
    "Instagram": ["Sorry, this page isn't available"],
    "TikTok": ["Couldn't find this account"],
    "Steam": ["The specified profile could not be found"],
    "Twitch": ["Sorry. Unless you've got a time machine"],
    "SoundCloud": ["We can't find that user"],
    "DeviantArt": ["This deviant doesn't exist"],
    "Roblox": ["Page cannot be found"],
    "Chess.com": ["This user does not exist", "Member Not Found"],
    "Behance": ["We can't find the page"],
    "Dribbble": ["Whoops, that page is gone"],
    "Letterboxd": ["Sorry, we can't find the page"],
    "MyAnimeList": ["Invalid Profile"],
    "Medium": ["404"],
}

# some sites put a login wall in front of profiles for anonymous requests,
# and the wall comes back 200 whether or not the username exists, so every
# result from that site would look like a hit. when the wall text shows up
# we genuinely cant tell, so it gets marked inconclusive instead.
#
# these were written without checking the live pages, so expect gaps. if a
# site thats not in here gives false positives, grab its wall text from
# view-source while logged out and add it.
LOGIN_WALL_MARKERS = {
    "Facebook": ["You must log in to continue", "log in to Facebook"],
    "Threads": ["You'll need to log in"],
    "Quora": ["Log In to Quora", "Continue with email"],
    "LinkedIn": ["Sign in to see"],
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}

# small delay between requests so a tight thread pool loop isnt slamming
# one host. most sites are fine with it, instagram and tiktok will start
# soft-blocking without it.
MIN_DELAY = 0.4
MAX_RETRIES = 2
CACHE_TTL = 6 * 3600  # profiles dont blink in and out, 6h cache is safe


def _looks_like_login_wall(site, body):
    markers = LOGIN_WALL_MARKERS.get(site)
    if not markers or not body:
        return False
    lowered = body.lower()
    return any(marker.lower() in lowered for marker in markers)


def _looks_like_soft_404(site, body):
    markers = SOFT_404_MARKERS.get(site)
    if not markers or not body:
        return False
    lowered = body.lower()
    return any(marker.lower() in lowered for marker in markers)


def _name_appears_on_page(name, body):
    """
    "exact" if the whole name shows up as a phrase, "partial" if every
    significant word is on the page somewhere but not together, which
    catches "Doe, Jane", a middle initial, a name split across elements.
    "none" if neither, None if there was nothing to check at all.

    partial goes off on common names, and both tiers miss profiles that
    dont show a display name.
    """
    if not name or not body:
        return None

    lowered_body = body.lower()
    lowered_name = name.strip().lower()

    if lowered_name in lowered_body:
        return "exact"

    tokens = [t for t in re.split(r"\s+", lowered_name) if len(t) > 1]
    # want two real words before a partial match counts, one first name on
    # its own is far too common to mean anything
    if len(tokens) >= 2 and all(t in lowered_body for t in tokens):
        return "partial"

    return "none"


def _username_appears_on_page(username, body):
    """
    the other direction from _name_appears_on_page: does a handle we
    already know turn up on a page we found some other way, like a
    name-guessed profile linking back to the real account. usernames are
    one token so its a plain substring check. returns "found" / "none" /
    None when theres nothing to check.
    """
    if not username or not body:
        return None
    return "found" if username.strip().lower() in body.lower() else "none"


def check_site(site, url_template, username, real_name=None, cross_username=None):
    # usernames are case-insensitive on every platform in SITES, so
    # normalize once or "JohnDoe" and "johndoe" run as two unrelated
    # searches with their own cache entries. also strip a leading "@",
    # a few templates already bake one in (medium.com/@{}, dev.to/@{}) and
    # "@@handle" would miss on all of them.
    username = username.strip().lstrip("@").lower()
    # encode before it goes in the template. a couple of these put the handle
    # in the hostname (https://{}.tumblr.com), so a handle with a slash in it
    # would otherwise send the request somewhere else entirely
    url = url_template.format(quote(username, safe=""))

    cache_key = f"{site}:{username}:{(real_name or '').strip().lower()}:{(cross_username or '').strip().lstrip('@').lower()}"
    cached = cache_get("username", cache_key)
    if cached is not None:
        return cached

    # only throttle requests that actually hit the network
    time.sleep(random.uniform(0, MIN_DELAY))

    delay = MIN_DELAY
    for attempt in range(MAX_RETRIES + 1):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=6, allow_redirects=True)
            if resp.status_code == 429 and attempt < MAX_RETRIES:
                time.sleep(delay + random.uniform(0, 0.5))
                delay *= 2
                continue

            exists = resp.status_code == 200
            name_match = None
            username_match = None
            inconclusive = False

            if exists and _looks_like_soft_404(site, resp.text):
                exists = False
            elif exists and _looks_like_login_wall(site, resp.text):
                # cant tell either way behind a login wall, so dont call it
                # a hit, just flag it so the summary can say it needs a
                # login rather than dropping it like a normal miss
                exists = False
                inconclusive = True
            elif exists:
                name_match = _name_appears_on_page(real_name, resp.text)
                # skip the cross-check when the candidate we hit is the
                # known username, thats the same string twice not a
                # cross-reference
                if cross_username and cross_username.strip().lower() != username.strip().lower():
                    username_match = _username_appears_on_page(cross_username, resp.text)

            result = {
                "site": site, "url": url, "exists": exists, "status": resp.status_code,
                "name_match": name_match, "username_match": username_match,
                "inconclusive": inconclusive,
            }
            cache_set("username", cache_key, result, ttl=CACHE_TTL)
            return result
        except requests.RequestException as e:
            if attempt < MAX_RETRIES:
                time.sleep(delay)
                delay *= 2
                continue
            return {"site": site, "url": url, "exists": False, "status": None,
                     "name_match": None, "username_match": None, "inconclusive": False,
                     "error": friendly_network_error(e, url)}

    return {"site": site, "url": url, "exists": False, "status": None,
             "name_match": None, "username_match": None, "inconclusive": False, "error": "unknown"}


def search_username(username, real_name=None, on_result=None, max_workers=8, sites=None):
    """
    checks every site in parallel with a bounded worker pool, small random
    delay per request plus backoff on 429 so no one host gets hammered.
    on_result, if you pass it, fires with each result dict the moment that
    site finishes, in completion order, which is what a gui wants for live
    progress. the full list still comes back at the end either way.

    `real_name` gets checked for on any page that comes back a hit.
    `sites` overrides the default SITES dict if you want a smaller run.
    """
    site_map = sites or SITES
    results = []

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(check_site, site, template, username, real_name): site
            for site, template in site_map.items()
        }
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            if on_result:
                on_result(result)
    return results


def search_name(name, known_username=None, on_result=None, max_workers=10, sites=None, max_candidates=8):
    """
    same as search_username, except instead of one known handle it builds
    common username patterns off a real name (see modules/name_variants.py,
    "janedoe", "jane.doe", "jdoe") and runs all of them against every site.

    much wider net, candidates times sites requests, noisy on common names,
    and every hit is a lead to go check rather than a find.
    matched_candidate on each result says which guess landed.

    `known_username`, if you pass one, gets looked for on every hit too.
    people link their other accounts in a bio all the time, so that one
    firing is real corroboration and not a guess stacked on a guess.

    duplicate hits, same site and url under more than one candidate, get
    collapsed into one result.
    """
    from modules.name_variants import generate_candidates

    candidates = generate_candidates(name, max_candidates=max_candidates)
    if not candidates:
        return []

    site_map = sites or SITES
    results = []
    seen_urls = set()

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {}
        for candidate in candidates:
            for site, template in site_map.items():
                future = executor.submit(check_site, site, template, candidate, name, known_username)
                futures[future] = (site, candidate)

        for future in as_completed(futures):
            site, candidate = futures[future]
            result = future.result()
            if not result["exists"]:
                continue
            key = (result["site"], result["url"])
            if key in seen_urls:
                continue
            seen_urls.add(key)
            result["matched_candidate"] = candidate
            results.append(result)
            if on_result:
                on_result(result)

    return results
