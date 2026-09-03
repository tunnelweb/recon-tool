"""draws wayback snapshots as a flat horizontal timeline, one dot per snapshot,
oldest to newest, labelled with dates. separate from graph_builder.py since
dates read a lot better on a straight line than crammed into a radial fan.
"""

WIDTH = 960
ROW_HEIGHT = 90
PADDING = 60
DOT_RADIUS = 5

COLORS = {
    "bg": "#22252a",
    "line": "#3b4149",
    "dot": "#5f97b0",
    "text": "#d9d7d2",
    "muted": "#8b9098",
}


def _escape(text):
    return (str(text)
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def build_timeline_svg(snapshots, domain="target"):
    """
    `snapshots` is a list of {"date": "YYYY-mm-dd", "url": "..."} dicts,
    same shape wayback.get_snapshots() hands back. newest first is fine,
    this sorts them oldest to newest itself.
    """
    if not snapshots:
        return None

    ordered = sorted(snapshots, key=lambda s: s["date"])
    n = len(ordered)
    height = ROW_HEIGHT + 40

    usable_width = WIDTH - (2 * PADDING)
    step = usable_width / max(n - 1, 1)

    svg = [
        f'<svg viewBox="0 0 {WIDTH} {height}" xmlns="http://www.w3.org/2000/svg" '
        f'style="background:{COLORS["bg"]};border-radius:8px;width:100%;height:auto;">',
        f'<text x="{PADDING}" y="28" font-size="14" fill="{COLORS["text"]}" '
        f'font-family="monospace" font-weight="bold">Wayback timeline: {_escape(domain)} '
        f'({n} snapshot{"s" if n != 1 else ""})</text>',
    ]

    y = ROW_HEIGHT // 2 + 20
    svg.append(f'<line x1="{PADDING}" y1="{y}" x2="{WIDTH - PADDING}" y2="{y}" '
               f'stroke="{COLORS["line"]}" stroke-width="2" />')

    for i, snap in enumerate(ordered):
        x = PADDING + step * i
        svg.append(f'<circle cx="{x:.1f}" cy="{y}" r="{DOT_RADIUS}" fill="{COLORS["dot"]}" />')
        # flip the label above and below so dense timelines dont overlap
        label_y = y - 16 if i % 2 == 0 else y + 26
        svg.append(
            f'<text x="{x:.1f}" y="{label_y}" font-size="10" fill="{COLORS["text"]}" '
            f'text-anchor="middle" font-family="monospace">{_escape(snap["date"])}</text>'
        )

    svg.append("</svg>")
    return "\n".join(svg)
