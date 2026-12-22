"""Scrape every Bellhaven community from the public website.

The directory is paged (/communities?page=N). Some communities are only linked
from the home page (for example a new acquisition), so we also collect
community links from the home page.
"""
import re
import requests
from bs4 import BeautifulSoup

from .config import BASE_URL

COMMUNITY_LINK = re.compile(r"^/communities/[^/?#]+$")


def _get(session, path):
    r = session.get(f"{BASE_URL}{path}", timeout=30)
    r.raise_for_status()
    return BeautifulSoup(r.text, "html.parser")


def _community_links(soup):
    links = []
    for a in soup.find_all("a", href=True):
        href = a["href"].split("?")[0]
        if COMMUNITY_LINK.match(href) and href not in links:
            links.append(href)
    return links


def find_community_paths(session) -> list[str]:
    paths = []
    page = 1
    while page <= 50:  # safety stop
        soup = _get(session, f"/communities?page={page}")
        new = [p for p in _community_links(soup) if p not in paths]
        paths += new
        has_next = any("next" in a.get_text().lower() for a in soup.find_all("a"))
        if not new or not has_next:
            break
        page += 1
    for p in _community_links(_get(session, "/")):
        if p not in paths:
            paths.append(p)
    return paths


def parse_community(soup, path) -> dict:
    fields = {}
    for dt in soup.select("dl.detail dt"):
        fields[dt.get_text(strip=True)] = dt.find_next_sibling("dd")

    addr = fields.get("Address")
    lines = [t.strip() for t in addr.stripped_strings] if addr else []
    street = lines[0] if lines else ""
    city = state = zip_code = ""
    if len(lines) > 1:
        m = re.match(r"^(.*),\s*([A-Z]{2})\s+(\d{5})", lines[1])
        if m:
            city, state, zip_code = m.groups()

    care_dd = fields.get("Care Offerings")
    care = [b.get_text(strip=True) for b in care_dd.select(".badge")] if care_dd else []

    def text(key):
        return fields[key].get_text(strip=True) if fields.get(key) else ""

    return {
        "slug": path.rsplit("/", 1)[-1],
        "url": f"{BASE_URL}{path}",
        "name": soup.find("h1").get_text(strip=True),
        "street": street,
        "city": city,
        "state": state,
        "zip": zip_code,
        "care_offerings": care,
        "administrator": text("Administrator"),
        "phone": text("Phone"),
    }


def scrape_locations() -> list[dict]:
    with requests.Session() as s:
        return [parse_community(_get(s, p), p) for p in find_community_paths(s)]


if __name__ == "__main__":
    import json
    locs = scrape_locations()
    print(json.dumps(locs, indent=2))
    print(f"{len(locs)} locations")
