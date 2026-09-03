"""cross-check pass over a finished report. doesnt fetch anything new, it just
reads what the other modules found and flags combinations worth a second
look, like a username with a lot of hits next to a breached email.

theyre "go check this" notes, not claims. we cant actually link a username
to an email account, thats on whoever reads the report.
"""


def build_correlations(report):
    targets = report.get("targets", {})
    notes = []

    username_hits = []
    name_match_count = 0
    name_mismatch_count = 0
    if "username" in targets:
        results = targets["username"]["results"]
        username_hits = [r["site"] for r in results if r["exists"]]
        name_match_count = sum(
            1 for r in results if r["exists"] and r.get("name_match") in ("exact", "partial")
        )
        name_mismatch_count = sum(1 for r in results if r["exists"] and r.get("name_match") == "none")

    email_breached = False
    email_breach_count = 0
    if "email" in targets:
        result = targets["email"]["results"]
        email_breached = bool(result.get("breached"))
        email_breach_count = len(result.get("breaches", []))

    phone_valid = "phone" in targets and targets["phone"]["results"].get("valid")

    paste_found = "pastes" in targets and targets["pastes"]["results"].get("found")

    subdomains_found = 0
    if "subdomains" in targets:
        subdomains_found = len(targets["subdomains"].get("subdomains", []))

    # the actual heuristics

    if username_hits and email_breached:
        notes.append(
            f"Username has {len(username_hits)} hit(s) and the email has been in "
            f"{email_breach_count} breach(es), if the same person owns both, breach "
            f"data may include the password reuse pattern for the profiles above."
        )

    if username_hits and paste_found:
        notes.append(
            "Username has active profiles and turned up in a paste dump, worth "
            "checking whether the paste content references any of the platforms above."
        )

    if email_breached and paste_found:
        notes.append(
            "Both the breach check and paste search returned hits for this "
            "identity, there may be overlapping source material between them."
        )

    if len(username_hits) >= 8:
        notes.append(
            f"Username found on {len(username_hits)} platforms, a wide footprint "
            f"like this makes it easier to correlate activity/interests across sites."
        )

    if phone_valid and email_breached:
        notes.append(
            "Both phone and email checks returned results, some breaches include "
            "phone numbers directly, worth checking the breach list for that."
        )

    if subdomains_found >= 20:
        notes.append(
            f"{subdomains_found} subdomains found via certificate transparency logs, "
            f"consider narrowing down to the ones that look actively used (non-staging, "
            f"non-test) before digging further."
        )

    if name_mismatch_count and not name_match_count:
        notes.append(
            f"Real name wasn't found on any of the {name_mismatch_count} matched profile(s), "
            f"worth double-checking these aren't just someone else using the same handle."
        )

    if name_match_count and name_mismatch_count:
        notes.append(
            f"Real name showed up on {name_match_count} profile(s) but not the other "
            f"{name_mismatch_count}, mixed signal, the unmatched ones deserve a manual look "
            f"before assuming they belong to the same person."
        )

    target_name = report.get("target_name")

    if target_name and "name_search" in targets:
        name_search_hits = targets["name_search"]["results"]
        confirmed = sum(1 for r in name_search_hits if r.get("name_match") in ("exact", "partial"))
        cross_confirmed = [r for r in name_search_hits if r.get("username_match") == "found"]

        if cross_confirmed:
            sites_list = ", ".join(r["site"] for r in cross_confirmed)
            notes.append(
                f"Strong signal: {len(cross_confirmed)} name-guessed profile(s) ({sites_list}) "
                f"actually link back to the known username on the page, that's a deliberate "
                f"connection someone made, not just a coincidence. these are worth treating as "
                f"near-confirmed rather than speculative."
            )

        if name_search_hits:
            notes.append(
                f"Name-based search turned up {len(name_search_hits)} lead(s) from guessed "
                f"usernames ({confirmed} with the name confirmed on the page), these are "
                f"speculative by nature, cross-check against the direct username results above "
                f"before treating them as the same person."
            )

    if target_name and "document" in targets:
        doc_result = targets["document"]["results"]
        fields = doc_result.get("fields", {}) if not doc_result.get("error") else {}
        author_fields = {
            "Author": fields.get("Author"),
            "Last Modified By": fields.get("Last Modified By"),
        }
        matched_fields = [
            label for label, value in author_fields.items()
            if value and target_name.strip().lower() in value.lower()
        ]
        if matched_fields:
            notes.append(
                f"Document metadata's {' / '.join(matched_fields)} field matches the name you "
                f"searched, decent corroborating signal this file traces back to the same person."
            )
        elif any(author_fields.values()):
            notes.append(
                f"Document metadata has author info that doesn't match the name you searched "
                f"({', '.join(v for v in author_fields.values() if v)}), could be a different "
                f"author, a shared/edited document, or just not the same person."
            )

    return notes
