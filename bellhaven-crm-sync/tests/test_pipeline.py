"""Tests built from the cases seen in the sandbox data."""
import copy
from collections import Counter

from bs4 import BeautifulSoup

from bellhaven import store
from bellhaven.apply import apply_proposal
from bellhaven.matcher import build_proposals
from bellhaven.scraper import parse_community

BH = "P_BH"
P = {"P_BH": "Bellhaven Senior Living (Parent Account)", "P_HV": "Harborview Care Group (Parent Account)",
     "P_CT": "Cedar Trail Communities (Parent Account)", "P_JP": "Juniper Point Healthcare (Parent Account)"}


def loc(slug, name, street, city, state, zip_, care="Assisted Living"):
    return {"slug": slug, "url": f"https://x/communities/{slug}", "name": name, "street": street,
            "city": city, "state": state, "zip": zip_, "care_offerings": care.split("; "), "phone": ""}


def acc(aid, name, street, city, state, zip_, parent=BH, care="Assisted Living", rev=0, ar=0, status="Active"):
    return {"account_id": aid, "name": name, "parent_id": parent or "", "parent_name": P.get(parent, ""),
            "billing_street": street, "billing_city": city, "billing_state": state, "billing_zip": zip_,
            "care_type": care, "status": status, "phone": "", "lifetime_revenue": rev, "outstanding_ar": ar,
            "chow_current_account": "", "duplicate_of_account": "", "note": ""}


SNF = "Short-Term Rehabilitation & Nursing"
LOCS = [
    loc("maplewood", "Bellhaven of Maplewood", "210 Orchard Lane", "Maplewood", "OH", "44280"),
    loc("grove", "Bellhaven Rehabilitation & Nursing of Grove City", "3985 Broadway", "Grove City", "OH", "43123", SNF),
    loc("chagrin", "Bellhaven of Chagrin Falls", "150 River St", "Chagrin Falls", "OH", "44022"),
    loc("ashtabula", "Bellhaven of Ashtabula", "3156 W Prospect Rd", "Ashtabula", "OH", "44004", SNF),
    loc("portsmouth", "Bellhaven of Portsmouth", "2222 Gallia St", "Portsmouth", "OH", "45662", SNF),
    loc("port-clinton", "Bellhaven of Port Clinton", "1420 Harbor Point Dr", "Port Clinton", "OH", "43452"),
    loc("owosso", "Bellhaven of Owosso", "1120 W Main St", "Owosso", "MI", "48867"),
    loc("kettering", "Bellhaven of Kettering", "3313 Wilmington Pike", "Kettering", "OH", "45429"),
    loc("lima", "Bellhaven Crossings of Lima", "3115 N Cole St", "Lima", "OH", "45801"),
    loc("zanesville", "Bellhaven of Zanesville", "2680 Maple Ave", "Zanesville", "OH", "43701", SNF),
    loc("tiffin", "Bellhaven of Tiffin", "45 St Lawrence Dr", "Tiffin", "OH", "44883", SNF),
    loc("findlay", "Bellhaven Meadows of Findlay", "1800 N Blanchard St", "Findlay", "OH", "45840",
        "Assisted Living; Memory Support"),
    loc("union", "Bellhaven at Union Square", "118 Union Square Dr", "New Albany", "OH", "43054"),
    loc("new-carlisle", "Bellhaven of New Carlisle", "875 Elm Street", "New Carlisle", "OH", "45344", SNF),
    loc("carlisle", "Bellhaven of Carlisle", "640 Walnut Bottom Rd", "Carlisle", "PA", "17015", SNF),
    loc("amberly", "Amberly Manor", "4390 Darrow Rd", "Hudson", "OH", "44236"),
]
ACCS = [
    acc("PBH", P["P_BH"], "", "", "", "", parent=None),
    acc("A_MAPLE", "Bellhaven of Maplewood", "210 Orchard Lane", "Maplewood", "OH", "44280"),
    acc("A_GROVE", "Bellhaven Rehab and Nursing of Grove City", "3985 Broadway", "Grove City", "OH", "43123", care="Skilled Nursing"),
    acc("A_RIVER", "Riverbend Manor Care Center", "150 River St", "Chagrin Falls", "OH", "44022"),
    acc("A_ASHT", "Bellhaven of Ashtabula", "PO Box 517", "Ashtabula", "OH", "44004", care="Skilled Nursing"),
    acc("A_PORTS", "Bellhaven of Portsmouth", "2222 Gallia St", "Portsmouth", "OH", "45626", care="Skilled Nursing"),
    acc("A_PC_BH", "Bellhaven of Port Clinton", "1420 Harbor Point Dr", "Port Clinton", "OH", "43452"),
    acc("A_PC_HV", "Harborview Nursing & Rehab of Port Clinton", "1420 Harbor Point Drive", "Port Clinton", "OH", "43452", parent="P_HV"),
    acc("A_OW1", "Bellhaven of Owosso", "1120 W Main St", "Owosso", "MI", "48867"),
    acc("A_OW2", "Bellhaven of Owosso", "1120 West Main Street", "Owosso", "MI", "48867"),
    acc("A_KET1", "Kettering Care Centre", "3313 Wilmington Pike", "Kettering", "OH", "45429", parent="P_HV"),
    acc("A_KET2", "Kettering Nursing & Rehabilitation", "3313 Wilmington Pike", "Kettering", "OH", "45429", parent=None),
    acc("A_KET3", "Kettering Senior Campus", "3313 Wilmington Pk", "Kettering", "OH", "45429", parent="P_CT"),
    acc("A_LIMA", "Bellhaven Crossings of Lima", "3115 N Cole St", "Lima", "OH", "45801", parent="P_HV", rev=47000),
    acc("A_ZANE", "Cedar Trail of Zanesville", "2680 Maple Avenue", "Zanesville", "OH", "43701", parent="P_CT", care="Skilled Nursing"),
    acc("A_TIFF", "Bellhaven of Tiffin", "45 St Lawrence Dr", "Tiffin", "OH", "44883", parent="P_CT", care="Skilled Nursing", rev=84000, ar=12400),
    acc("A_FIND", "Bellhaven Meadows of Findlay", "1800 N Blanchard St", "Findlay", "OH", "45840", parent=None, rev=22000),
    acc("A_UNION", "Union Square Senior Living", "240 Market St", "New Albany", "OH", "43054", parent="P_JP"),
    acc("A_NEWC", "Bellhaven of New Carlisle", "875 Elm St", "New Carlisle", "OH", "45344", care="Skilled Nursing", rev=156000),
    acc("A_AMB", "Amberly Manor", "918 S Nevada Ave", "Colorado Springs", "CO", "80903", parent="P_JP"),
    acc("A_SAND", "Bellhaven of Sandusky", "2715 Columbus Ave", "Sandusky", "OH", "44870", care="Skilled Nursing", rev=130000, ar=5200),
    acc("A_COLD", "Bellhaven of Coldwater", "90 N Michigan Ave", "Coldwater", "MI", "49036"),
]
for a in ACCS:
    if a["account_id"] == "PBH":
        a["account_id"] = BH


def by(props, t):
    return [p for p in props if p["type"] == t]


def test_classification():
    props = build_proposals(LOCS, ACCS, BH)
    touched = {p["location"] for p in props}
    assert "maplewood" not in touched                       # clean match

    upd = {p["account_id"]: p["actions"][0]["fields"] for p in by(props, "update_fields")}
    assert upd["A_GROVE"] == {"name": "Bellhaven Rehabilitation & Nursing of Grove City"}  # care type mapped, not flagged
    assert upd["A_RIVER"] == {"name": "Bellhaven of Chagrin Falls"}
    assert upd["A_ASHT"] == {"billing_street": "3156 W Prospect Rd"}   # PO Box
    assert upd["A_PORTS"] == {"billing_zip": "45662"}                 # ZIP typo
    assert "A_FIND" not in upd                                       # 2 care types; AL is fine

    dups = {p["account_id"]: p["actions"][0]["fields"]["duplicate_of_account"] for p in by(props, "mark_duplicate")}
    assert dups["A_PC_HV"] == "A_PC_BH"
    assert dups["A_OW2"] == "A_OW1"                                  # exact website address wins
    assert len([d for d in dups if d.startswith("A_KET")]) == 2

    rep = {p["account_id"] for p in by(props, "reparent")}
    assert {"A_LIMA", "A_ZANE", "A_FIND"} <= rep                     # revenue but AR=0 -> direct
    assert any(a.startswith("A_KET") for a in rep)

    chow = by(props, "chow")
    assert [p["account_id"] for p in chow] == ["A_TIFF"]
    assert "A_TIFF" not in rep and "A_TIFF" not in upd               # old account untouched

    new = {p["location"] for p in by(props, "create_new")}
    assert new == {"union", "carlisle", "amberly"}                   # look-alikes NOT matched

    orph = {p["account_id"]: p["actions"][0]["fields"]["status"] for p in by(props, "orphan")}
    assert orph == {"A_SAND": "Needs Review", "A_COLD": "Inactive"}  # open AR -> review
    assert "new-carlisle" not in touched                    # St vs Street is not a change


class FakeCRM:
    def __init__(self, accounts):
        self.accounts = {a["account_id"]: copy.deepcopy(a) for a in accounts}
        self.n = 0

    def all_accounts(self):
        return [copy.deepcopy(a) for a in self.accounts.values()]

    def get_account(self, aid):
        return copy.deepcopy(self.accounts[aid])

    def update_account(self, aid, fields):
        a = self.accounts[aid]
        a.update(fields)
        if "parent_id" in fields:
            a["parent_name"] = P.get(fields["parent_id"], "")
        return a

    def create_account(self, fields):
        self.n += 1
        aid = f"NEW{self.n}"
        a = {**acc(aid, "", "", "", "", ""), **fields, "account_id": aid}
        a["parent_name"] = P.get(a["parent_id"], "")
        self.accounts[aid] = a
        return a


def test_approve_all_then_rerun_is_clean(tmp_path):
    crm = FakeCRM(ACCS)
    db = store.connect(str(tmp_path / "t.db"))
    props = build_proposals(LOCS, crm.all_accounts(), BH)
    store.save_run(db, props, len(LOCS), len(ACCS))

    for p in store.pending(db):
        if p["type"] == "create_new" and p["location"] == "amberly":
            store.decide(db, p["key"], "rejected", "test reject")
            continue
        res = apply_proposal(crm, p["payload"])
        store.decide(db, p["key"], "approved", result=res)

    tiff = crm.accounts["A_TIFF"]
    assert tiff["parent_id"] == "P_CT" and tiff["chow_current_account"].startswith("NEW")
    assert crm.accounts[tiff["chow_current_account"]]["parent_id"] == BH

    # second run: nothing new should be queued
    props2 = build_proposals(LOCS, crm.all_accounts(), BH)
    stats = store.save_run(db, props2, len(LOCS), len(crm.accounts))
    assert stats["new_pending"] == 0, [p["title"] for p in props2]
    assert store.pending(db) == []
    # only the rejected one is still produced, and it is skipped
    assert [p["location"] for p in props2] == ["amberly"]


def test_parse_community():
    html = """<html><body><div class="wrap"><h1>Bellhaven of Maplewood</h1><dl class="detail">
    <dt>Address</dt><dd>210 Orchard Lane<br>Maplewood, OH 44280</dd>
    <dt>Care Offerings</dt><dd><span class="badge">Assisted Living</span><span class="badge">Memory Support</span></dd>
    <dt>Administrator</dt><dd>Nadia Duval</dd><dt>Phone</dt><dd>(614) 250-9447</dd></dl></div></body></html>"""
    l = parse_community(BeautifulSoup(html, "html.parser"), "/communities/bellhaven-of-maplewood")
    assert (l["street"], l["city"], l["state"], l["zip"]) == ("210 Orchard Lane", "Maplewood", "OH", "44280")
    assert l["care_offerings"] == ["Assisted Living", "Memory Support"]
