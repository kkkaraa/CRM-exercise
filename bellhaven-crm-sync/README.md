# Bellhaven CRM sync

Keeps the CRM's Bellhaven ownership links in line with the Bellhaven website.

1. **Scrape** every community from the website (paged directory + home page links).
2. **Match** each community to CRM accounts and build change proposals.
3. **Review**: a person approves or rejects each proposal. Only approved proposals write to the CRM.
4. **Run daily**. Decisions are stored, so a re-run never queues the same item again.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # put your token in .env (never commit it)
export $(cat .env)
python run_pipeline.py      # scrape + match + queue proposals (no CRM writes)
streamlit run review_app.py # review queue at http://localhost:8501
python -m pytest -q
```

## Review app

- **Pending**: one card per proposal, with website vs CRM side by side, the match level, the billing SOP numbers, and the exact API calls it will make.
- **Approve** writes to the CRM. **Reject** records the decision. Both are final for that proposal.
- **Decided**: history of every decision and what was written.
- **Check an account**: read an account straight from the CRM to confirm a change landed.

## Matching approach

Address first, name second. Names change when a facility is sold or rebranded; the building does not move.

| Level | Rule | Example it catches |
|---|---|---|
| strong | same ZIP + same street number | most locations |
| medium | same city/state + same normalized street | ZIP typo (Portsmouth) |
| weak | already under Bellhaven + same city + same name | PO Box instead of street (Ashtabula) |

A name alone is never a match. The CRM has look-alikes: "Amberly Manor" in Colorado, "Union Square Senior Living" at another address, "New Carlisle, OH" vs "Carlisle, PA".

Addresses are normalized (`Street`→`st`, `West`→`w`, `Pike`→`pk`), and website care offerings are mapped to the CRM vocabulary (`Short-Term Rehabilitation & Nursing` → `Skilled Nursing`, `Memory Support` → `Memory Care`), so format differences are not flagged as changes.

## Proposal types

| Type | When | CRM change |
|---|---|---|
| `update_fields` | matched, but name / address / care type differ from the website | PATCH those fields |
| `mark_duplicate` | more than one active account at the same address | losing copy: `duplicate_of_account` = survivor, `status` = Inactive |
| `reparent` | survivor is not under Bellhaven, and NOT (revenue > 0 AND AR > 0) | PATCH `parent_id` |
| `chow` | survivor is not under Bellhaven, revenue > 0 AND AR > 0 | create new account under Bellhaven; old account: only `chow_current_account` = new id |
| `create_new` | no CRM account at this address | POST new account under Bellhaven |
| `orphan` | account under Bellhaven that is not on the website | Inactive, or Needs Review if it has open AR |

**Survivor rule for duplicates:** already under Bellhaven > has billing history > address written exactly as on the website.

## Safe re-runs

- Every proposal has a stable key built from what it would change. Approved and rejected keys are never queued again.
- Resolved accounts (Inactive, `duplicate_of_account` set, or `chow_current_account` set) leave the matching pool.
- Before writing, the app re-reads the account and checks the fields still hold the values the reviewer saw. If not, it stops.
- Pending proposals the pipeline no longer produces are marked `stale`.

## Schedule

- `crontab.txt`: daily at 6:15 AM Pacific.
- `.github/workflows/daily.yml`: same schedule on GitHub Actions; token from repo secrets.
