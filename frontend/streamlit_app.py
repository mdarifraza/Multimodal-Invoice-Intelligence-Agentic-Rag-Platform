import streamlit as st

import api_client as api

st.set_page_config(page_title="Invoice Intelligence", page_icon="🧾", layout="wide")
st.title("🧾 Invoice and Receipt Intelligence")
st.caption("Extract → validate → human review → ask questions. Nothing invalid is saved without a person looking at it.")

try:
    h = api.health()
    s = api.analytics()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Documents", s["documents"])
    c2.metric("Auto-approval rate", f"{s['auto_approval_rate']:.0%}")
    c3.metric("Waiting for review", s["pending_review"])
    c4.metric("LLM provider", h["llm_provider"])
except Exception as exc:  # noqa: BLE001
    st.error(f"Backend not reachable at {api.API_URL}: {exc}")

st.markdown("""
**Pages (left sidebar)**
1. **Upload & Process** – drop invoices/receipts (PDF, PNG, JPG, TIFF). See extracted fields, validation and routing.
2. **Review Queue** – low-confidence or failed extractions: see where each value came from on the page, fix it, approve or reject.
3. **Chat with Documents** – ask about approved invoices; answers cite the document, page and box.
4. **Analytics** – spend by vendor and month, exports (CSV / Excel / Tally).
5. **Evaluation Report** – field-level accuracy, RAG metrics and the ablation study.
""")
