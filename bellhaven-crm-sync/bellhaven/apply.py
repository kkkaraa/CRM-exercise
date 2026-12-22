"""Write an approved proposal to the CRM. Called only from the review app."""


class StaleProposal(Exception):
    pass


def apply_proposal(crm, proposal: dict) -> dict:
    """Run the proposal's actions in order.

    Before each update we re-read the account and check the fields still hold
    the values the reviewer saw. If someone changed them since, we stop.
    '$new' in a later action is replaced with the id of the account created
    by an earlier 'create' action (used for CHOW).
    """
    created = {}
    log = []
    for act in proposal["actions"]:
        if act["op"] == "create":
            acc = crm.create_account(act["fields"])
            created[act["ref"]] = acc["account_id"]
            log.append({"created": acc["account_id"], "name": acc.get("name")})
        elif act["op"] == "update":
            current = crm.get_account(act["account_id"])
            for k, v in act.get("before", {}).items():
                if (current.get(k) or "") != (v or ""):
                    raise StaleProposal(f"{act['account_id']}.{k} changed since review "
                                        f"(was {v!r}, now {current.get(k)!r})")
            fields = {k: created.get("new") if v == "$new" else v for k, v in act["fields"].items()}
            crm.update_account(act["account_id"], fields)
            log.append({"updated": act["account_id"], "fields": fields})
    return {"actions": log}
