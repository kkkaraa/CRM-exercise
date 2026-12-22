"""Click through the review app with a fake CRM (no network)."""
import os

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")

from bellhaven import crm as crm_mod
from bellhaven import store
from bellhaven.matcher import build_proposals
from tests.test_pipeline import ACCS, BH, LOCS, FakeCRM

APP = os.path.join(os.path.dirname(__file__), "..", "review_app.py")


def test_approve_and_reject(tmp_path, monkeypatch):
    db_path = str(tmp_path / "r.db")
    monkeypatch.setattr(store, "DB_PATH", db_path)
    monkeypatch.setattr(store.connect, "__defaults__", (db_path,))
    fake = FakeCRM(ACCS)
    monkeypatch.setattr(crm_mod, "CRM", lambda *a, **k: fake)

    db = store.connect(db_path)
    store.save_run(db, build_proposals(LOCS, fake.all_accounts(), BH), len(LOCS), len(ACCS))
    n = len(store.pending(db))

    at = st_testing.AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert len(at.expander) >= n

    # first card in the list is the CHOW (Tiffin)
    ok = [b for b in at.button if b.key and b.key.startswith("ok_")]
    ok[0].click().run()
    assert not at.exception
    approved = db.execute("SELECT type FROM proposals WHERE status='approved'").fetchall()
    assert [r[0] for r in approved] == ["chow"]
    assert fake.accounts["A_TIFF"]["chow_current_account"].startswith("NEW")
    assert fake.accounts["A_TIFF"]["parent_id"] == "P_CT"   # old account untouched

    no = [b for b in at.button if b.key and b.key.startswith("no_")]
    no[0].click().run()
    assert db.execute("SELECT COUNT(*) FROM proposals WHERE status='rejected'").fetchone()[0] == 1
    assert len(store.pending(db)) == n - 2
