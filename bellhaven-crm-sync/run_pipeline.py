"""Daily job: scrape the website, read the CRM, queue proposals for review.

This script never writes to the CRM. Changes are written only when a reviewer
approves them in the review app.

Usage:
    export CRM_TOKEN=...      # your sandbox token
    python run_pipeline.py
"""
import json
from collections import Counter

from bellhaven import store
from bellhaven.crm import CRM, find_parent_id
from bellhaven.matcher import build_proposals, matched_ok
from bellhaven.scraper import scrape_locations


def main():
    locations = scrape_locations()
    crm = CRM()
    accounts = crm.all_accounts()
    parent_id = find_parent_id(accounts)

    proposals = build_proposals(locations, accounts, parent_id)
    db = store.connect()
    stats = store.save_run(db, proposals, len(locations), len(accounts))

    print(f"Website locations: {len(locations)}   CRM accounts: {len(accounts)}")
    print(f"Clean matches (no change): {len(matched_ok(locations, accounts, parent_id))}")
    print("Proposals by type:", dict(Counter(p["type"] for p in proposals)))
    print(json.dumps(stats))


if __name__ == "__main__":
    main()
