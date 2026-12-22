"""Review app: approve or reject each proposed CRM change.

Nothing is written to the CRM unless you click Approve.

Run:
    export $(cat .env)
    streamlit run review_app.py
"""
import json

import streamlit as st

from bellhaven import store
from bellhaven.apply import StaleProposal, apply_proposal

TYPE_LABEL = {
    "chow": "CHOW (change of ownership)",
    "reparent": "Move under Bellhaven",
    "mark_duplicate": "Duplicate",
    "update_fields": "Fix name / address / care type",
    "create_new": "New account",
    "orphan": "Not on website",
}
TYPE_ORDER = list(TYPE_LABEL)

st.set_page_config(page_title="Bellhaven CRM review", layout="wide")


@st.cache_resource
def get_crm():
    from bellhaven.crm import CRM
    return CRM()


def get_db():
    return store.connect()


def money(x):
    return f"${x:,.0f}" if isinstance(x, (int, float)) else "-"


def show_record(title, rec):
    if not rec:
        return
    st.markdown(f"**{title}**")
    rows = {k: v for k, v in rec.items() if v not in (None, "") and k not in ("url",)}
    for k in ("lifetime_revenue", "outstanding_ar"):
        if k in rows:
            rows[k] = money(rows[k])
    if isinstance(rows.get("care_offerings"), list):
        rows["care_offerings"] = ", ".join(rows["care_offerings"])
    st.table({"field": list(rows), "value": [str(v) for v in rows.values()]})


def show_evidence(p):
    ev = p["evidence"]
    if ev.get("warnings"):
        for w in ev["warnings"]:
            st.warning(w)
    if ev.get("sop"):
        st.info("Billing SOP: " + ev["sop"])
    if ev.get("reason"):
        st.caption(ev["reason"])
    if "match" in ev:
        st.caption(f"Match level: **{ev['match']}**"
                   + (f" · name similarity {ev['name_similarity']}" if "name_similarity" in ev else ""))

    if ev.get("changes"):
        st.markdown("**Changes**")
        st.table({"field": list(ev["changes"]),
                  "CRM now": [str(c["crm"]) for c in ev["changes"].values()],
                  "website": [str(c["website"]) for c in ev["changes"].values()]})

    c1, c2 = st.columns(2)
    with c1:
        web = ev.get("website")
        if web:
            show_record("Website", {k: web.get(k) for k in
                                    ("name", "street", "city", "state", "zip", "care_offerings", "phone")})
            st.markdown(f"[Open website page]({web['url']})")
    with c2:
        show_record("CRM account", ev.get("crm") or ev.get("duplicate"))
        if ev.get("survivor"):
            show_record("Survivor (kept)", ev["survivor"])

    with st.expander("What will be written to the CRM"):
        st.code(json.dumps(p["actions"], indent=2), language="json")


def approve(db, row, note):
    try:
        result = apply_proposal(get_crm(), row["payload"])
        store.decide(db, row["key"], "approved", note, result)
        st.session_state["last_result"] = (row["title"], result)
    except StaleProposal as e:
        store.decide(db, row["key"], "failed", f"stale: {e}")
        st.session_state["last_error"] = f"Not applied. {e}. Re-run the pipeline."
    except Exception as e:  # API error: keep a record, write nothing else
        store.decide(db, row["key"], "failed", str(e))
        st.session_state["last_error"] = f"API error: {e}"


def reject(db, row, note):
    store.decide(db, row["key"], "rejected", note)


# ---------------- page ----------------

db = get_db()
st.title("Bellhaven CRM review queue")

with st.sidebar:
    st.header("Pipeline")
    if st.button("Run pipeline now"):
        with st.spinner("Scraping website and reading CRM..."):
            from run_pipeline import main
            main()
        st.success("Done")
    last = db.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    if last:
        st.caption(f"Last run {last['ran_at']}: {last['locations']} locations, "
                   f"{last['accounts']} accounts, {last['new_pending']} new, "
                   f"{last['skipped_decided']} already decided")
    counts = dict(db.execute("SELECT status, COUNT(*) FROM proposals GROUP BY status").fetchall())
    st.markdown("  \n".join(f"**{k}**: {v}" for k, v in counts.items()) or "No proposals yet")

if "last_result" in st.session_state:
    title, result = st.session_state.pop("last_result")
    st.success(f"Approved and written: {title}")
    st.json(result)
if "last_error" in st.session_state:
    st.error(st.session_state.pop("last_error"))

tab_queue, tab_history, tab_lookup = st.tabs(["Pending", "Decided", "Check an account"])

with tab_queue:
    rows = store.pending(db)
    if not rows:
        st.write("Nothing to review.")
    types = sorted({r["type"] for r in rows}, key=TYPE_ORDER.index)
    pick = st.multiselect("Show types", types, default=types, format_func=TYPE_LABEL.get)
    for r in sorted(rows, key=lambda r: (TYPE_ORDER.index(r["type"]), r["title"])):
        if r["type"] not in pick:
            continue
        p = r["payload"]
        with st.expander(f"[{TYPE_LABEL[r['type']]}] {r['title']}"):
            show_evidence(p)
            note = st.text_input("Reviewer note (optional)", key=f"note_{r['key']}")
            b1, b2, _ = st.columns([1, 1, 6])
            if b1.button("Approve", key=f"ok_{r['key']}", type="primary"):
                approve(db, r, note)
                st.rerun()
            if b2.button("Reject", key=f"no_{r['key']}"):
                reject(db, r, note)
                st.rerun()

with tab_history:
    hist = db.execute("SELECT title, type, status, decided_at, reviewer_note, result "
                      "FROM proposals WHERE status != 'pending' ORDER BY decided_at DESC").fetchall()
    if hist:
        st.dataframe([dict(h) for h in hist], use_container_width=True)
    else:
        st.write("No decisions yet.")

with tab_lookup:
    st.caption("Read an account straight from the CRM to confirm a change landed.")
    aid = st.text_input("Account id")
    if aid:
        try:
            show_record(aid, get_crm().get_account(aid.strip()))
        except Exception as e:
            st.error(str(e))
