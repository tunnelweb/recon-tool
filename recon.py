#!/usr/bin/env python3
# made by web, good luck lol
"""
recon.py - modular osint recon tool

usage:
    python recon.py --username "targetname"
    python recon.py --email "target@example.com"
    python recon.py --phone "+15551234567"
    python recon.py --domain "example.com"
    python recon.py --image "photo.jpg"
    python recon.py --document "report.pdf"
    python recon.py --name "Full Name" --username "targetname" --domain "example.com" \
        --html report.html --graph graph.html --pdf report.pdf

extra flags:
    --paste           also search paste-site dumps for --username/--email
    --wayback         also pull wayback machine snapshots for --domain
    --json            suppress the human-readable output, print only json to stdout
    --config path     use a specific config file for api keys (see modules/config.py)
    --no-cache        skip the local response cache and force fresh lookups
"""

import argparse
import json
import sys
from datetime import datetime, timezone

from modules.username_search import search_username, search_name
from modules.email_check import check_email, check_domain_signals
from modules.gravatar_check import check_gravatar
from modules.phone_check import check_phone
from modules.paste_search import search_pastes
from modules.wayback import get_snapshots
from modules.dork_generator import generate_dorks
from modules.html_report import generate_html_report
from modules.pdf_report import generate_pdf_report
from modules.domain_info import get_domain_info
from modules.subdomain_enum import enumerate_subdomains
from modules.exif_tool import extract_exif
from modules.doc_metadata import extract_document_metadata
from modules.graph_builder import build_graph_svg
from modules.timeline import build_timeline_svg
from modules.correlate import build_correlations
from modules.confidence_tier import confidence_tier, ANSI
from modules.config import set_config_path
from modules.cache import cache_clear

try:
    import colorama
    colorama.init()  # translates ANSI codes to the win32 console api on windows; no-op elsewhere
except ImportError:
    pass


def _log(quiet, *args):
    if not quiet:
        print(*args)


def build_report(name=None, username=None, email=None, phone=None, domain=None,
                  image=None, document=None, do_paste=False, do_wayback=False,
                  do_name_search=False, quiet=False):
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "target_name": name,
        "targets": {},
    }

    if username:
        _log(quiet, f"[*] Checking username: {username}")
        results = search_username(
            username, real_name=name,
            on_result=lambda r: _log(quiet, f"    {'[+]' if r['exists'] else '[-]'} {r['site']}")
        )
        report["targets"]["username"] = {"value": username, "results": results}

    if do_name_search and name:
        _log(quiet, f"[*] Searching platforms for name-based profiles: {name}")
        name_results = search_name(
            name, known_username=username,
            on_result=lambda r: _log(quiet, f"    [+] {r['site']} (as '{r['matched_candidate']}')")
        )
        report["targets"]["name_search"] = {"value": name, "results": name_results}

    if email:
        _log(quiet, f"[*] Checking email: {email}")
        report["targets"]["email"] = {"value": email, "results": check_email(email)}
        report["targets"]["email"]["domain_signals"] = check_domain_signals(email)

        _log(quiet, f"[*] Checking Gravatar: {email}")
        report["targets"]["gravatar"] = {"value": email, "results": check_gravatar(email)}

    if phone:
        _log(quiet, f"[*] Checking phone: {phone}")
        report["targets"]["phone"] = {"value": phone, "results": check_phone(phone)}

    if domain:
        _log(quiet, f"[*] Looking up WHOIS + DNS for: {domain}")
        report["targets"]["domain_info"] = get_domain_info(domain)

        _log(quiet, f"[*] Enumerating subdomains for: {domain}")
        report["targets"]["subdomains"] = enumerate_subdomains(
            domain, on_status=lambda msg: _log(quiet, f"    {msg}")
        )

        if do_wayback:
            _log(quiet, f"[*] Pulling Wayback Machine snapshots for: {domain}")
            report["targets"]["wayback"] = {"value": domain, "results": get_snapshots(domain)}

    if image:
        _log(quiet, f"[*] Reading EXIF data from: {image}")
        report["targets"]["exif"] = {"value": image, "results": extract_exif(image)}

    if document:
        _log(quiet, f"[*] Reading document metadata from: {document}")
        report["targets"]["document"] = {
            "value": document, "results": extract_document_metadata(document)
        }

    if do_paste and (username or email):
        paste_query = email or username
        _log(quiet, f"[*] Searching paste sites for: {paste_query}")
        report["targets"]["pastes"] = {"value": paste_query, "results": search_pastes(paste_query)}

    if name or username or domain:
        _log(quiet, "[*] Generating search dorks")
        report["targets"]["dorks"] = generate_dorks(name=name, username=username, domain=domain)

    correlations = build_correlations(report)
    if correlations:
        report["correlations"] = correlations

    return report


def _colorize(text, tier):
    return f"{ANSI[tier]}{text}{ANSI['reset']}"


def print_summary(report):
    green_hits = []  # collected as we go, printed as a round-up at the end

    print("\n" + "=" * 50)
    print("RECON SUMMARY")
    print("=" * 50)

    if "username" in report["targets"]:
        results = report["targets"]["username"]["results"]
        found = [r for r in results if r["exists"]]
        skipped = [r for r in results if r.get("inconclusive")]
        print(f"\nUsername '{report['targets']['username']['value']}':")
        print(f"  Found on {len(found)}/{len(results)} sites checked")
        if skipped:
            print(f"  ({len(skipped)} more behind a login wall, can't verify: {', '.join(r['site'] for r in skipped)})")
        for r in found:
            tier = confidence_tier(r)
            tag = ""
            if r.get("name_match") == "exact":
                tag = "  (name matched on page)"
            elif r.get("name_match") == "partial":
                tag = "  (name partially matched, worth a look)"
            elif r.get("name_match") == "none":
                tag = "  (name not found on page, could be a different person)"
            line = f"    [+] {r['site']}: {r['url']}{tag}"
            print(_colorize(line, tier))
            if tier == "green":
                green_hits.append(f"{r['site']}: {r['url']}")

    if "email" in report["targets"]:
        result = report["targets"]["email"]["results"]
        print(f"\nEmail '{report['targets']['email']['value']}':")
        if result.get("error"):
            print(f"  [!] {result['error']}")
        elif result.get("breached"):
            print(f"  [+] Found in {len(result['breaches'])} breach(es) (via {result.get('source', '?')}):")
            for b in result["breaches"]:
                print(f"      - {b}")
        else:
            print(f"  [-] No breaches found (via {result.get('source', '?')})")

        domain_signals = report["targets"]["email"].get("domain_signals")
        if domain_signals and domain_signals.get("domain"):
            mx_tag = "has mail servers" if domain_signals["has_mx"] else "NO mail servers (dead/typo'd domain?)"
            print(f"  Domain: {domain_signals['domain']}, {mx_tag}")
            if domain_signals["is_disposable"]:
                print("  [!] Known disposable/burner email provider")

    if "gravatar" in report["targets"]:
        result = report["targets"]["gravatar"]["results"]
        print(f"\nGravatar '{report['targets']['gravatar']['value']}':")
        if result.get("error"):
            print(f"  [!] {result['error']}")
        elif result.get("has_avatar"):
            print(f"  [+] Has a Gravatar profile: {result['avatar_url']}")
            profile = result.get("profile")
            if profile:
                if profile.get("display_name"):
                    print(f"  Display name: {profile['display_name']}")
                if profile.get("location"):
                    print(f"  Location: {profile['location']}")
                if profile.get("accounts"):
                    print(f"  Linked accounts ({len(profile['accounts'])}):")
                    for acc in profile["accounts"]:
                        print(f"    - {acc.get('name')}: {acc.get('url')}")
        else:
            print("  [-] No Gravatar profile found")

    if "phone" in report["targets"]:
        result = report["targets"]["phone"]["results"]
        print(f"\nPhone '{report['targets']['phone']['value']}':")
        if result.get("error"):
            print(f"  [!] {result['error']}")
        elif result.get("valid"):
            for label, key in (("Country", "country"), ("Location", "location"),
                                ("Carrier", "carrier"), ("Line type", "line_type")):
                if result.get(key):
                    print(f"  {label}: {result[key]}")
        else:
            print("  [-] Not a valid/resolvable number")
        if result.get("warning"):
            print(f"  [!] {result['warning']}")

    if "domain_info" in report["targets"]:
        whois = report["targets"]["domain_info"]["whois"]
        dns = report["targets"]["domain_info"]["dns"]
        print(f"\nDomain info:")
        if whois.get("error"):
            print(f"  [!] WHOIS: {whois['error']}")
        else:
            print(f"  Registrar: {whois.get('registrar')}")
            print(f"  Created: {whois.get('creation_date')}")
            print(f"  Org: {whois.get('org')}")
        for rtype, values in dns.items():
            if values:
                print(f"  {rtype}: {', '.join(values[:3])}")

    if "subdomains" in report["targets"]:
        result = report["targets"]["subdomains"]
        print(f"\nSubdomains:")
        if result.get("error"):
            print(f"  [!] {result['error']}")
        else:
            print(f"  Found {len(result['subdomains'])} subdomain(s)")
            for s in result["subdomains"][:15]:
                print(f"    - {s}")

    if "wayback" in report["targets"]:
        result = report["targets"]["wayback"]["results"]
        print(f"\nWayback snapshots:")
        if result.get("error"):
            print(f"  [!] {result['error']}")
        else:
            print(f"  Found {len(result['snapshots'])} snapshot(s)")
            for s in result["snapshots"][:10]:
                print(f"    - {s['date']}: {s['url']}")

    if "exif" in report["targets"]:
        result = report["targets"]["exif"]["results"]
        print(f"\nEXIF ({report['targets']['exif']['value']}):")
        if result.get("error"):
            print(f"  [!] {result['error']}")
        elif not result.get("has_data"):
            print("  No EXIF data found.")
        else:
            for k, v in result["tags"].items():
                print(f"  {k}: {v}")
            if result.get("gps"):
                print(f"  GPS: {result['gps']['latitude']}, {result['gps']['longitude']}")
                print(f"  Map: {result['gps']['maps_url']}")

    if "document" in report["targets"]:
        result = report["targets"]["document"]["results"]
        print(f"\nDocument ({report['targets']['document']['value']}):")
        if result.get("error"):
            print(f"  [!] {result['error']}")
        elif not result.get("fields"):
            print("  No metadata fields found.")
        else:
            for k, v in result["fields"].items():
                print(f"  {k}: {v}")

    if "pastes" in report["targets"]:
        result = report["targets"]["pastes"]["results"]
        print(f"\nPaste mentions ({report['targets']['pastes']['value']}):")
        if result.get("error"):
            print(f"  [!] {result['error']}")
        elif result.get("found"):
            for p in result["pastes"]:
                print(f"    - {p.get('date', '?')}: {p.get('url')}")
        else:
            print("  No paste mentions found.")

    if "name_search" in report["targets"]:
        results = report["targets"]["name_search"]["results"]
        print(f"\nName-based profile search ({report['targets']['name_search']['value']}):")
        if results:
            print(f"  {len(results)} lead(s) found, these are guesses, verify before trusting them")
            for r in results:
                tier = confidence_tier(r)
                tag = ""
                if r.get("name_match") == "exact":
                    tag = " (name confirmed on page)"
                elif r.get("name_match") == "partial":
                    tag = " (name partially confirmed)"
                if r.get("username_match") == "found":
                    tag += " (also links your known username, strong signal)"
                line = f"    [+] {r['site']} (as '{r['matched_candidate']}'): {r['url']}{tag}"
                print(_colorize(line, tier))
                if tier == "green":
                    green_hits.append(f"{r['site']} (as '{r['matched_candidate']}'): {r['url']}")
        else:
            print("  No candidate usernames matched on any site.")

    if "dorks" in report["targets"]:
        print(f"\nGenerated {len(report['targets']['dorks'])} search queries (see report file)")

    if report.get("correlations"):
        print("\nCross-check notes:")
        for note in report["correlations"]:
            print(f"  * {note}")

    if green_hits:
        print("\n" + "-" * 50)
        print(_colorize(f"HIGHEST-CONFIDENCE MATCHES ({len(green_hits)})", "green"))
        print("-" * 50)
        for hit in green_hits:
            print(_colorize(f"  [+] {hit}", "green"))

    print("\n" + "=" * 50)


def main():
    parser = argparse.ArgumentParser(description="Modular OSINT recon tool")
    parser.add_argument("--name", help="Full name to build search dorks for")
    parser.add_argument("--username", help="Username to search across platforms")
    parser.add_argument("--email", help="Email to check against breach databases")
    parser.add_argument("--phone", help="Phone number to look up (E.164 format recommended)")
    parser.add_argument("--domain", help="Domain for WHOIS, DNS, and subdomain lookup")
    parser.add_argument("--image", help="Path to an image file to extract EXIF data from")
    parser.add_argument("--document", help="Path to a PDF/DOCX file to extract metadata from")
    parser.add_argument("--paste", action="store_true", help="Also search paste sites for --username/--email")
    parser.add_argument("--wayback", action="store_true", help="Also pull Wayback Machine snapshots for --domain")
    parser.add_argument("--name-search", action="store_true",
                         help="Search platforms for profiles matching --name (generates username guesses from it, slower, noisier than --username)")
    parser.add_argument("--output", help="Save full JSON report to this file")
    parser.add_argument("--html", help="Save a readable HTML report to this file")
    parser.add_argument("--pdf", help="Save a PDF report to this file")
    parser.add_argument("--graph", help="Save a relationship graph (HTML) to this file")
    parser.add_argument("--timeline", help="Save a Wayback snapshot timeline (HTML) to this file (requires --domain --wayback)")
    parser.add_argument("--json", action="store_true", help="Print only the JSON report to stdout (no progress/summary text)")
    parser.add_argument("--config", help="Path to a config file with API keys (see modules/config.py)")
    parser.add_argument("--no-cache", action="store_true", help="Bypass the local response cache")
    args = parser.parse_args()

    if not any([args.username, args.email, args.phone, args.name, args.domain, args.image, args.document]):
        parser.error("Provide at least one of --username, --email, --phone, --name, --domain, --image, --document")

    if args.config:
        set_config_path(args.config)

    if args.no_cache:
        cache_clear()

    report = build_report(
        name=args.name, username=args.username, email=args.email, phone=args.phone,
        domain=args.domain, image=args.image, document=args.document,
        do_paste=args.paste, do_wayback=args.wayback, do_name_search=args.name_search, quiet=args.json,
    )

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_summary(report)

    if args.output:
        with open(args.output, "w") as f:
            json.dump(report, f, indent=2)
        if not args.json:
            print(f"\n[*] Full JSON report saved to {args.output}")

    if args.html:
        with open(args.html, "w") as f:
            f.write(generate_html_report(report))
        if not args.json:
            print(f"[*] HTML report saved to {args.html}")

    if args.pdf:
        generate_pdf_report(report, args.pdf)
        if not args.json:
            print(f"[*] PDF report saved to {args.pdf}")

    if args.graph:
        svg = build_graph_svg(report, target_label=args.username or args.name or args.domain or "target")
        if svg:
            with open(args.graph, "w") as f:
                f.write(f"<!DOCTYPE html><html><body style='margin:0;background:#0f0f14;'>{svg}</body></html>")
            if not args.json:
                print(f"[*] Relationship graph saved to {args.graph}")
        elif not args.json:
            print("[!] Not enough data to build a graph")

    if args.timeline:
        wayback_data = report["targets"].get("wayback", {}).get("results", {})
        svg = build_timeline_svg(wayback_data.get("snapshots", []), domain=args.domain or "target")
        if svg:
            with open(args.timeline, "w") as f:
                f.write(f"<!DOCTYPE html><html><body style='margin:0;background:#0f0f14;'>{svg}</body></html>")
            if not args.json:
                print(f"[*] Wayback timeline saved to {args.timeline}")
        elif not args.json:
            print("[!] No Wayback snapshots to build a timeline from (did you pass --wayback?)")


if __name__ == "__main__":
    main()
