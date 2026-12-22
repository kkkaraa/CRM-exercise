"""Match website locations to CRM accounts and build change proposals.

Matching is address-first, because names change when facilities are sold or
rebranded but the building does not move:

  1. strong : same ZIP + same street number
  2. medium : same city/state + same normalized street (catches ZIP typos)
  3. weak   : already under the Bellhaven parent + same city + same name
              (catches a PO Box or missing street address)

A name alone is never enough: the CRM has look-alikes such as an
"Amberly Manor" in Colorado and "Bellhaven of New Carlisle" vs "Carlisle, PA".

Each proposal is a dict with a stable `key`, a human `title`, `evidence` for
the reviewer, and a list of `actions` to run against the CRM if approved.
"""
import hashlib
import json

from .normalize import (care_types, is_po_box, name_similarity, norm_name,
                        norm_street, street_number)

STRENGTH = {"strong": 3, "medium": 2, "weak": 1}
COMPARE_FIELDS = ["name", "billing_street", "billing_city", "billing_state",
                  "billing_zip", "care_type"]


# ---------- helpers ----------

def _key(kind, target, changes):
    blob = json.dumps(changes, sort_keys=True)
    return f"{kind}:{target}:{hashlib.sha1(blob.encode()).hexdigest()[:10]}"


def _is_parent_account(a):
    return not a.get("parent_id") and "(parent account)" in a["name"].lower()


def _in_pool(a):
    """Accounts that can still be matched. Losing duplicates and CHOW'd
    accounts were already resolved, so they are skipped on re-runs."""
    return (not _is_parent_account(a)
            and a.get("status") != "Inactive"
            and not a.get("duplicate_of_account")
            and not a.get("chow_current_account"))


def _snapshot(a):
    keys = ["account_id", "name", "parent_name", "status", "billing_street",
            "billing_city", "billing_state", "billing_zip", "care_type",
            "lifetime_revenue", "outstanding_ar", "note"]
    return {k: a.get(k) for k in keys}


def _match_strength(loc, a):
    num = street_number(loc["street"])
    if num and a.get("billing_zip") == loc["zip"] and street_number(a.get("billing_street")) == num:
        return "strong"
    same_city = (a.get("billing_city", "").lower() == loc["city"].lower()
                 and a.get("billing_state") == loc["state"])
    if same_city and norm_street(a.get("billing_street")) == norm_street(loc["street"]):
        return "medium"
    return None


def _site_fields(loc, parent_id):
    """CRM fields for a location, as the website shows it."""
    cares = care_types(loc["care_offerings"])
    return {
        "name": loc["name"],
        "parent_id": parent_id,
        "billing_street": loc["street"],
        "billing_city": loc["city"],
        "billing_state": loc["state"],
        "billing_zip": loc["zip"],
        "care_type": cares[0] if cares else "",
        "phone": loc.get("phone", ""),
        "status": "Active",
    }


def _field_diffs(a, loc):
    """Fields where the CRM disagrees with the website (ignoring format only)."""
    site = _site_fields(loc, None)
    diffs = {}
    if a["name"] != site["name"]:
        diffs["name"] = site["name"]
    if is_po_box(a.get("billing_street")) or norm_street(a.get("billing_street")) != norm_street(site["billing_street"]):
        diffs["billing_street"] = site["billing_street"]
    if (a.get("billing_city") or "").lower() != site["billing_city"].lower():
        diffs["billing_city"] = site["billing_city"]
    if a.get("billing_state") != site["billing_state"]:
        diffs["billing_state"] = site["billing_state"]
    if a.get("billing_zip") != site["billing_zip"]:
        diffs["billing_zip"] = site["billing_zip"]
    if a.get("care_type") not in care_types(loc["care_offerings"]):
        diffs["care_type"] = site["care_type"]
    return diffs


def _update(account, fields):
    return {"op": "update", "account_id": account["account_id"], "fields": fields,
            "before": {k: account.get(k) for k in fields}}


# ---------- matching ----------

def find_candidates(loc, pool, parent_id):
    found = []
    for a in pool:
        s = _match_strength(loc, a)
        if not s and (a.get("parent_id") == parent_id
                      and a.get("billing_city", "").lower() == loc["city"].lower()
                      and norm_name(a["name"]) == norm_name(loc["name"])):
            s = "weak"
        if s:
            found.append((a, s))
    return found


def choose_survivor(cands, loc, parent_id):
    """Keep the copy already under Bellhaven, then the one with billing
    history, then the one whose address matches the website exactly."""
    def rank(item):
        a, s = item
        return (a.get("parent_id") == parent_id,
                (a.get("lifetime_revenue") or 0) > 0,
                (a.get("billing_street") or "") == loc["street"],
                STRENGTH[s],
                name_similarity(a["name"], loc["name"]))
    return sorted(cands, key=rank, reverse=True)


def build_proposals(locations, accounts, parent_id):
    pool = [a for a in accounts if _in_pool(a)]
    used = set()
    proposals = []

    for loc in locations:
        cands = [(a, s) for a, s in find_candidates(loc, pool, parent_id)
                 if a["account_id"] not in used]
        base_ev = {"website": loc}

        # 1. No CRM account -> create
        if not cands:
            fields = _site_fields(loc, parent_id)
            fields["note"] = f"Created from Bellhaven website: {loc['url']}"
            proposals.append({
                "key": _key("create", loc["slug"], {k: v for k, v in fields.items() if k != "note"}),
                "type": "create_new",
                "title": f"Create account for {loc['name']} ({loc['city']}, {loc['state']})",
                "location": loc["slug"],
                "account_id": None,
                "evidence": {**base_ev, "reason": "No active CRM account at this address (ZIP + street number, or city + street)."},
                "actions": [{"op": "create", "ref": "new", "fields": fields}],
            })
            continue

        ranked = choose_survivor(cands, loc, parent_id)
        survivor, strength = ranked[0]
        for a, _ in ranked:
            used.add(a["account_id"])

        match_ev = {**base_ev,
                    "match": strength,
                    "name_similarity": name_similarity(survivor["name"], loc["name"]),
                    "crm": _snapshot(survivor)}

        # 2. Other accounts at the same address -> duplicates
        for dup, s in ranked[1:]:
            fields = {"duplicate_of_account": survivor["account_id"], "status": "Inactive"}
            note = (f"Duplicate of {survivor['account_id']} ({survivor['name']}): "
                    f"same address as website location {loc['name']}.")
            changes = dict(fields)
            fields["note"] = (dup.get("note") + " | " if dup.get("note") else "") + note
            warn = []
            if (dup.get("lifetime_revenue") or 0) > 0 and (dup.get("outstanding_ar") or 0) > 0:
                warn.append("This copy has revenue and open AR. Check with billing before inactivating.")
            proposals.append({
                "key": _key("duplicate", dup["account_id"], changes),
                "type": "mark_duplicate",
                "title": f"Mark '{dup['name']}' ({dup['account_id']}) as duplicate of '{survivor['name']}' ({survivor['account_id']})",
                "location": loc["slug"],
                "account_id": dup["account_id"],
                "evidence": {**base_ev, "match": s, "duplicate": _snapshot(dup),
                             "survivor": _snapshot(survivor), "warnings": warn,
                             "reason": "Same building as the survivor. Survivor chosen by: under Bellhaven > has billing history > exact website address."},
                "actions": [_update(dup, fields)],
            })

        # 3. Wrong parent -> re-parent or CHOW
        if survivor.get("parent_id") != parent_id:
            rev = survivor.get("lifetime_revenue") or 0
            ar = survivor.get("outstanding_ar") or 0
            if rev > 0 and ar > 0:
                new_fields = _site_fields(loc, parent_id)
                new_fields["note"] = (f"New account after change of ownership. "
                                      f"Previous account: {survivor['account_id']} ({survivor['name']}).")
                proposals.append({
                    "key": _key("chow", survivor["account_id"], {"parent_id": parent_id, "loc": loc["slug"]}),
                    "type": "chow",
                    "title": f"CHOW: new Bellhaven account for {loc['name']}; keep old account for billing",
                    "location": loc["slug"],
                    "account_id": survivor["account_id"],
                    "evidence": {**match_ev,
                                 "sop": f"lifetime_revenue={rev} > 0 AND outstanding_ar={ar} > 0, so the old account must stay as is."},
                    "actions": [
                        {"op": "create", "ref": "new", "fields": new_fields},
                        {"op": "update", "account_id": survivor["account_id"],
                         "fields": {"chow_current_account": "$new"},
                         "before": {"chow_current_account": survivor.get("chow_current_account", "")}},
                    ],
                })
                continue  # the old account is not edited in any other way
            proposals.append({
                "key": _key("reparent", survivor["account_id"], {"parent_id": parent_id}),
                "type": "reparent",
                "title": f"Move '{survivor['name']}' under Bellhaven (now: {survivor.get('parent_name') or 'no parent'})",
                "location": loc["slug"],
                "account_id": survivor["account_id"],
                "evidence": {**match_ev,
                             "sop": f"lifetime_revenue={rev}, outstanding_ar={ar}: not both > 0, so re-parent directly."},
                "actions": [_update(survivor, {"parent_id": parent_id})],
            })

        # 4. Field fixes (name, address, care type)
        diffs = _field_diffs(survivor, loc)
        if diffs:
            proposals.append({
                "key": _key("update", survivor["account_id"], diffs),
                "type": "update_fields",
                "title": f"Update {', '.join(diffs)} for '{survivor['name']}'",
                "location": loc["slug"],
                "account_id": survivor["account_id"],
                "evidence": {**match_ev, "changes": {k: {"crm": survivor.get(k), "website": v} for k, v in diffs.items()}},
                "actions": [_update(survivor, diffs)],
            })

    # 5. Accounts under Bellhaven that are not on the website
    for a in pool:
        if a.get("parent_id") != parent_id or a["account_id"] in used:
            continue
        ar = a.get("outstanding_ar") or 0
        status = "Needs Review" if ar > 0 else "Inactive"
        if a.get("status") == status:
            continue
        reason = "Not listed on the Bellhaven website."
        if ar > 0:
            reason += f" Open AR {ar}: left for billing review instead of inactivating."
        fields = {"status": status,
                  "note": (a.get("note") + " | " if a.get("note") else "") + reason}
        proposals.append({
            "key": _key("orphan", a["account_id"], {"status": status}),
            "type": "orphan",
            "title": f"'{a['name']}' is not on the website: set {status}",
            "location": None,
            "account_id": a["account_id"],
            "evidence": {"crm": _snapshot(a), "reason": reason},
            "actions": [_update(a, fields)],
        })

    return proposals


def matched_ok(locations, accounts, parent_id):
    """Locations that match cleanly with nothing to change (for the run report)."""
    keys = {p["location"] for p in build_proposals(locations, accounts, parent_id)}
    return [l["name"] for l in locations if l["slug"] not in keys]
