"""Small client for the CRM sandbox API."""
import requests

from .config import API_BASE, CRM_TOKEN, PARENT_NAME


class CRM:
    def __init__(self, token: str = CRM_TOKEN):
        if not token:
            raise RuntimeError("Set the CRM_TOKEN environment variable.")
        self.s = requests.Session()
        self.s.headers["Authorization"] = f"Bearer {token}"

    def _req(self, method, path, **kw):
        r = self.s.request(method, f"{API_BASE}{path}", timeout=30, **kw)
        r.raise_for_status()
        return r.json()

    def all_accounts(self) -> list[dict]:
        out, page = [], 1
        while True:
            j = self._req("GET", "/accounts", params={"page": page, "page_size": 50})
            out += j["data"]
            if len(out) >= j["total"] or not j["data"]:
                return out
            page += 1

    def get_account(self, account_id):
        j = self._req("GET", f"/accounts/{account_id}")
        return j.get("data", j)

    def update_account(self, account_id, fields: dict):
        j = self._req("PATCH", f"/accounts/{account_id}", json=fields)
        return j.get("data", j)

    def create_account(self, fields: dict):
        j = self._req("POST", "/accounts", json=fields)
        return j.get("data", j)


def find_parent_id(accounts: list[dict]) -> str:
    for a in accounts:
        if a["name"] == PARENT_NAME and not a.get("parent_id"):
            return a["account_id"]
    raise RuntimeError(f"Parent account '{PARENT_NAME}' not found")
