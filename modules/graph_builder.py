"""builds a radial svg graph out of a report, target in the middle, categories
in a ring, findings fanned out past those. no graphing library, just trig.
"""

import math

WIDTH, HEIGHT = 960, 760
CENTER = (WIDTH // 2, HEIGHT // 2)

COLORS = {
    "bg": "#22252a",
    "center": "#5f97b0",
    "category": "#8fa8b8",
    "hit": "#7fa96b",
    "breach": "#c8695e",
    "info": "#a2938a",
    "line": "#3b4149",
    "text": "#d9d7d2",
}

# rough reliability weights (0-1) for scaling how big and bright a node
# looks, a confirmed breach shouldnt sit at the same weight as a loose
# paste mention or an offline phone guess even though theyre all hits
CONFIDENCE = {
    "http_200": 0.9,        # username hit via direct profile fetch, name not checked
    "http_200_name_exact": 0.97,     # hit + the real name shows up verbatim on the page
    "http_200_name_partial": 0.88,   # hit + every word in the name shows up, just not together
    "http_200_name_none": 0.55,      # hit but the name never showed up, could be someone else
    "name_guess": 0.45,      # hit came from a name-derived username guess, not a known handle
    "name_guess_confirmed": 0.75,    # name guess and the name turned up on the page too
    "name_guess_cross_confirmed": 0.95,  # name guess that links back to your known handle, best signal there is
    "hibp": 1.0,            # paid, curated breach database
    "xposedornot": 0.75,    # free aggregator, decent but noisier
    "paste_mention": 0.5,   # just means the string appears in a dump
    "numverify": 0.85,
    "offline_phone": 0.4,   # format-only parse, no live verification
    "dns": 0.95,
    "wayback": 0.9,
    "default": 0.7,
}


def _point_on_circle(center, radius, angle_rad):
    cx, cy = center
    return cx + radius * math.cos(angle_rad), cy + radius * math.sin(angle_rad)


def _svg_line(p1, p2, color, confidence=1.0):
    width = 0.6 + confidence * 1.4
    opacity = 0.25 + confidence * 0.4
    return (f'<line x1="{p1[0]:.1f}" y1="{p1[1]:.1f}" x2="{p2[0]:.1f}" y2="{p2[1]:.1f}" '
            f'stroke="{color}" stroke-width="{width:.2f}" opacity="{opacity:.2f}" />')


def _escape(text):
    return (str(text)[:38]
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _svg_node(pos, label, color, radius=6, font_size=11, confidence=1.0):
    x, y = pos
    label_esc = _escape(label)
    scaled_radius = radius * (0.6 + confidence * 0.6)
    opacity = 0.45 + confidence * 0.55
    return (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{scaled_radius:.1f}" fill="{color}" opacity="{opacity:.2f}" />'
            f'<text x="{x:.1f}" y="{y + scaled_radius + 12:.1f}" font-size="{font_size}" '
            f'fill="{COLORS["text"]}" text-anchor="middle" font-family="monospace">{label_esc}</text>')


def _tag(items, confidence):
    """pairs each label with a confidence score so the renderer knows how big to draw it."""
    return [(item, confidence) for item in items]


def _gather_categories(report):
    targets = report.get("targets", {})
    categories = []

    if "username" in targets:
        hits = [r for r in targets["username"]["results"] if r["exists"]]
        if hits:
            NAME_CONF = {
                "exact": CONFIDENCE["http_200_name_exact"],
                "partial": CONFIDENCE["http_200_name_partial"],
                "none": CONFIDENCE["http_200_name_none"],
            }
            tagged = [(r["site"], NAME_CONF.get(r.get("name_match"), CONFIDENCE["http_200"])) for r in hits]
            categories.append(("Username hits", COLORS["hit"], tagged))

    if "email" in targets:
        result = targets["email"]["results"]
        if result.get("breached"):
            source_conf = CONFIDENCE["hibp"] if result.get("source") == "HIBP" else CONFIDENCE["xposedornot"]
            categories.append(("Email breaches", COLORS["breach"], _tag(result["breaches"], source_conf)))

    if "phone" in targets:
        result = targets["phone"]["results"]
        if result.get("valid"):
            conf = CONFIDENCE["numverify"] if result.get("source") == "NumVerify" else CONFIDENCE["offline_phone"]
            details = [v for v in (result.get("carrier"), result.get("line_type"), result.get("location")) if v]
            if details:
                categories.append(("Phone info", COLORS["info"], _tag(details, conf)))

    if "pastes" in targets:
        result = targets["pastes"]["results"]
        if result.get("found"):
            labels = [p["id"] for p in result["pastes"][:10] if p.get("id")]
            if labels:
                categories.append(("Paste mentions", COLORS["breach"], _tag(labels, CONFIDENCE["paste_mention"])))

    if "name_search" in targets:
        hits = targets["name_search"]["results"]
        if hits:
            def _name_search_conf(r):
                if r.get("username_match") == "found":
                    return CONFIDENCE["name_guess_cross_confirmed"]
                if r.get("name_match") in ("exact", "partial"):
                    return CONFIDENCE["name_guess_confirmed"]
                return CONFIDENCE["name_guess"]

            tagged = [(f"{r['site']} ({r['matched_candidate']})", _name_search_conf(r)) for r in hits]
            categories.append(("Name-based leads", COLORS["hit"], tagged))

    if "domain_info" in targets:
        dns = targets["domain_info"].get("dns", {})
        dns_items = [f"{k}: {v[0]}" for k, v in dns.items() if v and not str(v[0]).startswith("error")]
        if dns_items:
            categories.append(("DNS records", COLORS["info"], _tag(dns_items[:8], CONFIDENCE["dns"])))

    if "subdomains" in targets:
        subs = targets["subdomains"].get("subdomains", [])
        if subs:
            categories.append(("Subdomains", COLORS["category"], _tag(subs[:15], CONFIDENCE["default"])))

    if "wayback" in targets:
        snaps = targets["wayback"]["results"].get("snapshots", [])
        if snaps:
            labels = [s["date"] for s in snaps[:10]]
            categories.append(("Wayback snapshots", COLORS["category"], _tag(labels, CONFIDENCE["wayback"])))

    if "dorks" in targets:
        dorks = targets["dorks"]
        if dorks:
            categories.append(("Search queries", COLORS["info"], _tag(dorks[:6], CONFIDENCE["default"])))

    return categories


def build_graph_svg(report, target_label="Target"):
    categories = _gather_categories(report)
    if not categories:
        return None

    svg = [f'<svg viewBox="0 0 {WIDTH} {HEIGHT}" xmlns="http://www.w3.org/2000/svg" '
           f'style="background:{COLORS["bg"]};border-radius:8px;width:100%;height:auto;">']

    n_categories = len(categories)
    category_radius = 230

    for i, (cat_name, color, items) in enumerate(categories):
        angle = (2 * math.pi * i) / n_categories - math.pi / 2
        cat_pos = _point_on_circle(CENTER, category_radius, angle)
        avg_conf = sum(c for _, c in items) / len(items) if items else CONFIDENCE["default"]
        svg.append(_svg_line(CENTER, cat_pos, color, confidence=avg_conf))

        n_items = len(items)
        item_radius = min(80 + n_items * 6, 170)
        fan_span = math.pi * 0.85

        for j, (item, confidence) in enumerate(items):
            item_angle = angle if n_items == 1 else angle - fan_span / 2 + (fan_span * j / (n_items - 1))
            item_pos = _point_on_circle(cat_pos, item_radius, item_angle)
            svg.append(_svg_line(cat_pos, item_pos, color, confidence=confidence))
            svg.append(_svg_node(item_pos, item, color, radius=4, font_size=9, confidence=confidence))

        svg.append(_svg_node(cat_pos, cat_name, color, radius=9, font_size=13, confidence=avg_conf))

    svg.append(_svg_node(CENTER, target_label, COLORS["center"], radius=15, font_size=14))
    svg.append("</svg>")
    return "\n".join(svg)
