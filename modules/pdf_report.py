"""same content as html_report.py, just as a pdf for when you want to share a
report without needing a browser. uses fpdf2, pure python so theres no
wkhtmltopdf or weasyprint to wrangle.
"""

from fpdf import FPDF
from modules.confidence_tier import confidence_tier, RGB

MARGIN = 15


class _ReportPDF(FPDF):
    def header(self):
        self.set_font("Helvetica", "B", 16)
        self.cell(0, 10, "Recon Report", ln=True)
        self.set_font("Helvetica", "", 9)
        self.set_text_color(120, 120, 120)
        self.cell(0, 6, self.generated_at, ln=True)
        self.set_text_color(0, 0, 0)
        self.ln(2)

    def section_title(self, text):
        self.set_font("Helvetica", "B", 12)
        self.set_text_color(45, 90, 112)
        self.ln(4)
        self.set_x(self.l_margin)
        self.cell(0, 8, text, ln=True)
        self.set_text_color(0, 0, 0)

    def line_item(self, text, positive=True, color=None, link=None):
        self.set_font("Helvetica", "", 10)
        prefix = "[+] " if positive else "[-] "
        if color:
            self.set_text_color(*color)
        # fpdf2 quirk, multi_cell(w=0) measures width from the current x
        # and not the left margin, so without resetting x the second line
        # in a row runs out of room and throws "not enough horizontal space"
        self.set_x(self.l_margin)
        self.multi_cell(0, 6, f"{prefix}{text}", link=link)
        if color:
            self.set_text_color(0, 0, 0)


def _write_username(pdf, username, results):
    found = [r for r in results if r["exists"]]
    pdf.section_title(f"Username: {username}")
    if found:
        for r in found:
            tag = ""
            if r.get("name_match") == "exact":
                tag = " (name matched)"
            elif r.get("name_match") == "partial":
                tag = " (name partially matched)"
            elif r.get("name_match") == "none":
                tag = " (name not found on page)"
            pdf.line_item(f"{r['site']}: {r['url']}{tag}", color=RGB[confidence_tier(r)])
    else:
        pdf.line_item("No matches found.", positive=False)
    pdf.set_font("Helvetica", "I", 9)
    pdf.cell(0, 6, f"Found on {len(found)}/{len(results)} sites checked", ln=True)


def _write_email(pdf, email, result, domain_signals=None):
    pdf.section_title(f"Email: {email}")
    if result.get("error"):
        pdf.line_item(f"Error: {result['error']}", positive=False)
    elif result.get("breached"):
        for b in result["breaches"]:
            pdf.line_item(b)
    else:
        pdf.line_item("No breaches found.", positive=False)

    if domain_signals and domain_signals.get("domain"):
        mx_note = "has mail servers" if domain_signals["has_mx"] else "NO mail servers (dead/typo'd domain?)"
        pdf.line_item(f"Domain {domain_signals['domain']}: {mx_note}", positive=domain_signals["has_mx"])
        if domain_signals.get("is_disposable"):
            pdf.line_item("Known disposable/burner email provider", positive=False)


def _write_gravatar(pdf, email, result):
    pdf.section_title(f"Gravatar: {email}")
    if result.get("error"):
        pdf.line_item(f"Error: {result['error']}", positive=False)
    elif result.get("has_avatar"):
        pdf.line_item(f"Has a Gravatar profile: {result['avatar_url']}")
        profile = result.get("profile")
        if profile:
            if profile.get("display_name"):
                pdf.line_item(f"Display name: {profile['display_name']}")
            if profile.get("location"):
                pdf.line_item(f"Location: {profile['location']}")
            for acc in profile.get("accounts", []):
                pdf.line_item(f"{acc.get('name')}: {acc.get('url')}")
    else:
        pdf.line_item("No Gravatar profile found.", positive=False)


def _write_phone(pdf, phone, result):
    pdf.section_title(f"Phone: {phone}")
    if result.get("error"):
        pdf.line_item(f"Error: {result['error']}", positive=False)
    elif result.get("valid"):
        for label, key in (("Country", "country"), ("Location", "location"),
                            ("Carrier", "carrier"), ("Line type", "line_type")):
            if result.get(key):
                pdf.line_item(f"{label}: {result[key]}")
    else:
        pdf.line_item("Not a valid/resolvable number.", positive=False)


def _write_pastes(pdf, query, result):
    pdf.section_title(f"Paste mentions: {query}")
    if result.get("error"):
        pdf.line_item(f"Error: {result['error']}", positive=False)
    elif result.get("found"):
        for p in result["pastes"]:
            pdf.line_item(f"{p.get('date', 'unknown date')}: {p.get('url')}")
    else:
        pdf.line_item("No paste mentions found.", positive=False)


def _write_name_search(pdf, name, results):
    pdf.section_title(f"Name-based profile search: {name}")
    if results:
        for r in results:
            tag = ""
            if r.get("name_match") == "exact":
                tag = " (name confirmed)"
            elif r.get("name_match") == "partial":
                tag = " (name partially confirmed)"
            if r.get("username_match") == "found":
                tag += " (links known username)"
            pdf.line_item(f"{r['site']} (as '{r['matched_candidate']}'): {r['url']}{tag}", color=RGB[confidence_tier(r)])
    else:
        pdf.line_item("No candidate usernames matched on any site.", positive=False)


def _write_green_roundup(pdf, green_hits):
    pdf.section_title(f"Highest-confidence Matches ({len(green_hits)})")
    for label, url in green_hits:
        pdf.line_item(f"{label}: {url}", color=RGB["green"], link=url)


def _write_dorks(pdf, dorks):
    pdf.section_title("Suggested Search Queries")
    for d in dorks:
        pdf.line_item(d)


def _write_correlations(pdf, notes):
    pdf.section_title("Cross-check Notes")
    for n in notes:
        pdf.line_item(n)


def generate_pdf_report(report, output_path):
    pdf = _ReportPDF()
    pdf.generated_at = f"Generated: {report.get('generated_at', '')}"
    pdf.set_margins(MARGIN, MARGIN, MARGIN)
    pdf.add_page()

    targets = report.get("targets", {})
    green_hits = []

    if "username" in targets:
        t = targets["username"]
        _write_username(pdf, t["value"], t["results"])
        green_hits += [
            (r["site"], r["url"]) for r in t["results"]
            if r["exists"] and confidence_tier(r) == "green"
        ]

    if "email" in targets:
        t = targets["email"]
        _write_email(pdf, t["value"], t["results"], t.get("domain_signals"))

    if "gravatar" in targets:
        t = targets["gravatar"]
        _write_gravatar(pdf, t["value"], t["results"])

    if "phone" in targets:
        t = targets["phone"]
        _write_phone(pdf, t["value"], t["results"])

    if "pastes" in targets:
        t = targets["pastes"]
        _write_pastes(pdf, t["value"], t["results"])

    if "name_search" in targets:
        t = targets["name_search"]
        _write_name_search(pdf, t["value"], t["results"])
        green_hits += [
            (f"{r['site']} (as '{r['matched_candidate']}')", r["url"]) for r in t["results"]
            if confidence_tier(r) == "green"
        ]

    if "dorks" in targets:
        _write_dorks(pdf, targets["dorks"])

    if report.get("correlations"):
        _write_correlations(pdf, report["correlations"])

    if green_hits:
        _write_green_roundup(pdf, green_hits)

    pdf.output(output_path)
    return output_path
