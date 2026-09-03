"""turns a report into a readable html page you can open in a browser or send on.
"""

from html import escape
from urllib.parse import urlparse

from modules.confidence_tier import confidence_tier, HEX

HTML_TEMPLATE = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Recon Report</title>
<style>
  body {{ font-family: sans-serif; background: #22252a; color: #d9d7d2; margin: 24px 30px; max-width: 62em; }}
  h1 {{ font-size: 22px; border-bottom: 1px solid #3b4149; padding-bottom: 10px; }}
  h2 {{ font-size: 17px; margin-top: 30px; color: #5f97b0; }}
  .meta {{ color: #8b9098; font-size: 13px; margin-bottom: 20px; }}
  .hit {{ background: #2b2f35; border-left: 3px solid #7fa96b; padding: 8px 12px; margin: 6px 0; }}
  .hit a {{ color: #5f97b0; text-decoration: none; }}
  .miss-count {{ color: #757b83; font-size: 13px; margin-top: 8px; }}
  .breach {{ background: #2b2f35; border-left: 3px solid #c8695e; padding: 8px 12px; margin: 6px 0; }}
  .none {{ color: #757b83; }}
  .dork {{ font-family: monospace; background: #2b2f35; padding: 6px 10px; margin: 4px 0; font-size: 13px; }}
  .error {{ color: #c6a02c; font-size: 13px; }}
</style>
</head>
<body>
  <h1>Recon Report</h1>
  <div class="meta">Generated: {generated_at}</div>
  {body}
</body>
</html>
"""


def _escape(text):
    # everything in a report came off somebody elses api, so none of it can
    # go into the page as-is. a gravatar display name is just a string they
    # picked, and if that string is a <script> tag it runs the moment you
    # open the report. quote=True as well, half of these land in attributes.
    return escape("" if text is None else str(text), quote=True)


def _safe_url(url):
    # same idea for links, except escaping isnt enough on its own. a
    # javascript: or data: url in an href still fires on click, so anything
    # thats not plain http or https gets dropped and the link goes nowhere.
    # the visible text still shows the real url so you can see what it was.
    text = "" if url is None else str(url)
    try:
        if urlparse(text).scheme.lower() in ("http", "https"):
            return escape(text, quote=True)
    except ValueError:
        pass
    return "#"


def _tier_div_style(tier):
    color = HEX[tier]
    return f'background: #2b2f35; border-left: 3px solid {color}; padding: 8px 12px; margin: 6px 0;'


def _render_username_section(username, results):
    found = [r for r in results if r["exists"]]
    html = f"<h2>Username: {_escape(username)}</h2>"
    if found:
        for r in found:
            tier = confidence_tier(r)
            tag = ""
            if r.get("name_match") == "exact":
                tag = ' <span style="color:#7fa96b;font-size:12px">(name matched)</span>'
            elif r.get("name_match") == "partial":
                tag = ' <span style="color:#5f97b0;font-size:12px">(name partially matched)</span>'
            elif r.get("name_match") == "none":
                tag = ' <span style="color:#c6a02c;font-size:12px">(name not found on page)</span>'
            html += (f'<div style="{_tier_div_style(tier)}">[+] {_escape(r["site"])}: '
                     f'<a href="{_safe_url(r["url"])}" target="_blank" style="color:{HEX[tier]};text-decoration:none">{_escape(r["url"])}</a>{tag}</div>')
    else:
        html += '<div class="none">No matches found.</div>'
    html += f'<div class="miss-count">Found on {len(found)}/{len(results)} sites checked</div>'
    return html


def _render_email_section(email, result, domain_signals=None):
    html = f"<h2>Email: {_escape(email)}</h2>"
    source = result.get("source", "")
    tag = f' <span style="color:#757b83;font-size:12px">(via {_escape(source)})</span>' if source else ""
    if result.get("error"):
        html += f'<div class="error">{_escape(result["error"])}</div>'
    elif result.get("breached"):
        for b in result["breaches"]:
            html += f'<div class="breach">[+] {_escape(b)}</div>'
        html += f'<div class="miss-count">{len(result["breaches"])} breach(es) found{tag}</div>'
    else:
        html += f'<div class="none">No breaches found{tag}.</div>'

    if domain_signals and domain_signals.get("domain"):
        mx_note = "has mail servers configured" if domain_signals["has_mx"] else "NO mail servers configured (dead/typo'd domain?)"
        html += f'<div class="miss-count">Domain {_escape(domain_signals["domain"])}: {mx_note}</div>'
        if domain_signals.get("is_disposable"):
            html += '<div class="error">Known disposable/burner email provider</div>'

    return html


def _render_gravatar_section(email, result):
    html = f"<h2>Gravatar: {_escape(email)}</h2>"
    if result.get("error"):
        html += f'<div class="error">{_escape(result["error"])}</div>'
    elif result.get("has_avatar"):
        html += f'<div class="hit">[+] Has a Gravatar profile: <a href="{_safe_url(result["avatar_url"])}" target="_blank">{_escape(result["avatar_url"])}</a></div>'
        profile = result.get("profile")
        if profile:
            if profile.get("display_name"):
                html += f'<div class="miss-count">Display name: {_escape(profile["display_name"])}</div>'
            if profile.get("location"):
                html += f'<div class="miss-count">Location: {_escape(profile["location"])}</div>'
            for acc in profile.get("accounts", []):
                html += f'<div class="hit">[+] {_escape(acc.get("name"))}: <a href="{_safe_url(acc.get("url"))}" target="_blank">{_escape(acc.get("url"))}</a></div>'
    else:
        html += '<div class="none">No Gravatar profile found.</div>'
    return html


def _render_phone_section(phone, result):
    html = f"<h2>Phone: {_escape(phone)}</h2>"
    source = result.get("source", "")
    tag = f' <span style="color:#757b83;font-size:12px">(via {_escape(source)})</span>' if source else ""
    if result.get("error"):
        html += f'<div class="error">{_escape(result["error"])}</div>'
    elif result.get("valid"):
        for label, key in (("Country", "country"), ("Location", "location"),
                            ("Carrier", "carrier"), ("Line type", "line_type")):
            if result.get(key):
                html += f'<div class="hit">{label}: {_escape(result[key])}</div>'
        html += f'<div class="miss-count">Lookup succeeded{tag}</div>'
    else:
        html += f'<div class="none">Not a valid/resolvable number{tag}.</div>'
    if result.get("warning"):
        html += f'<div class="error">{_escape(result["warning"])}</div>'
    return html


def _render_paste_section(query, result):
    html = f"<h2>Paste site mentions: {_escape(query)}</h2>"
    if result.get("error"):
        html += f'<div class="error">{_escape(result["error"])}</div>'
    elif result.get("found"):
        for p in result["pastes"]:
            url = p.get("url") or "#"
            html += f'<div class="breach">[+] {_escape(p.get("date", "unknown date"))}: <a href="{_safe_url(url)}" target="_blank">{_escape(url)}</a></div>'
    else:
        html += '<div class="none">No paste mentions found.</div>'
    return html


def _render_wayback_section(domain, result):
    html = f"<h2>Wayback snapshots: {_escape(domain)}</h2>"
    if result.get("error"):
        html += f'<div class="error">{_escape(result["error"])}</div>'
    elif result.get("snapshots"):
        for s in result["snapshots"]:
            html += f'<div class="hit">{_escape(s["date"])}: <a href="{_safe_url(s["url"])}" target="_blank">{_escape(s["url"])}</a></div>'
    else:
        html += '<div class="none">No archived snapshots found.</div>'
    return html


def _render_dorks_section(dorks):
    html = "<h2>Suggested Search Queries</h2>"
    for d in dorks:
        html += f'<div class="dork">{_escape(d)}</div>'
    return html


def _render_correlations_section(notes):
    html = "<h2>Cross-check Notes</h2>"
    for n in notes:
        html += f'<div class="hit">* {_escape(n)}</div>'
    return html


def _render_name_search_section(name, results):
    html = f"<h2>Name-based Profile Search: {_escape(name)}</h2>"
    if results:
        html += '<div class="miss-count">These are guesses based on common username patterns, verify before trusting them.</div>'
        for r in results:
            tier = confidence_tier(r)
            tag = ""
            if r.get("name_match") == "exact":
                tag = ' <span style="color:#7fa96b;font-size:12px">(name confirmed on page)</span>'
            elif r.get("name_match") == "partial":
                tag = ' <span style="color:#5f97b0;font-size:12px">(name partially confirmed)</span>'
            if r.get("username_match") == "found":
                tag += ' <span style="color:#7fa96b;font-size:12px">(links known username, strong signal)</span>'
            html += (f'<div style="{_tier_div_style(tier)}">[+] {_escape(r["site"])} (as "{_escape(r["matched_candidate"])}"): '
                     f'<a href="{_safe_url(r["url"])}" target="_blank" style="color:{HEX[tier]};text-decoration:none">{_escape(r["url"])}</a>{tag}</div>')
    else:
        html += '<div class="none">No candidate usernames matched on any site.</div>'
    return html


def _render_green_roundup_section(green_hits):
    html = f"<h2>Highest-confidence Matches ({len(green_hits)})</h2>"
    for label, url in green_hits:
        html += (f'<div style="{_tier_div_style("green")}">[+] {_escape(label)}: '
                 f'<a href="{_safe_url(url)}" target="_blank" style="color:{HEX["green"]};text-decoration:none">{_escape(url)}</a></div>')
    return html


def generate_html_report(report):
    body = ""
    targets = report["targets"]
    green_hits = []  # (label, url) pairs, collected as sections render

    if "username" in targets:
        t = targets["username"]
        body += _render_username_section(t["value"], t["results"])
        green_hits += [
            (r["site"], r["url"]) for r in t["results"]
            if r["exists"] and confidence_tier(r) == "green"
        ]

    if "email" in targets:
        t = targets["email"]
        body += _render_email_section(t["value"], t["results"], t.get("domain_signals"))

    if "gravatar" in targets:
        t = targets["gravatar"]
        body += _render_gravatar_section(t["value"], t["results"])

    if "phone" in targets:
        t = targets["phone"]
        body += _render_phone_section(t["value"], t["results"])

    if "pastes" in targets:
        t = targets["pastes"]
        body += _render_paste_section(t["value"], t["results"])

    if "name_search" in targets:
        t = targets["name_search"]
        body += _render_name_search_section(t["value"], t["results"])
        green_hits += [
            (f'{r["site"]} (as "{r["matched_candidate"]}")', r["url"]) for r in t["results"]
            if confidence_tier(r) == "green"
        ]

    if "wayback" in targets:
        t = targets["wayback"]
        body += _render_wayback_section(t["value"], t["results"])

    if "dorks" in targets:
        body += _render_dorks_section(targets["dorks"])

    if report.get("correlations"):
        body += _render_correlations_section(report["correlations"])

    if green_hits:
        body += _render_green_roundup_section(green_hits)

    return HTML_TEMPLATE.format(generated_at=_escape(report["generated_at"]), body=body)
