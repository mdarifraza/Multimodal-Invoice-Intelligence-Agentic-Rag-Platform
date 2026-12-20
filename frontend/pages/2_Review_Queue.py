import pandas as pd
import streamlit as st

import api_client as api
from components import draw_boxes

st.title("Review Queue")
reviewer = st.sidebar.text_input("Reviewer name", "reviewer")
queue = api.review_queue("pending")
if not queue:
    st.success("Queue is empty 🎉")
    st.stop()

labels = {q["id"]: f"#{q['id']} · {q['filename']} · {', '.join(r.split(':')[-1] for r in q['reasons'][:2])}" for q in queue}
item_id = st.sidebar.radio("Pending items", list(labels), format_func=labels.get)
item = api.review_item(item_id)
ext = item["extraction"]
data, conf = ext["data"], ext["data"]["field_confidence"]

left, right = st.columns([3, 2])
with left:
    focus = st.selectbox("Highlight field", ["(all)"] + sorted(data["provenance"]))
    st.image(draw_boxes(api.page_image(item["document_id"]), data["provenance"], conf, None if focus == "(all)" else focus), use_container_width=True)
    st.caption("Green ≥ 0.85 · orange 0.60–0.85 · red < 0.60. A value with no box could not be found on the page.")

with right:
    for issue in ext["validation"]["issues"]:
        st.error(f"**{issue['code']}** — {issue['message']}")
    st.info("Why it is here: " + ", ".join(item["reasons"]))
    with st.form(f"edit-{item_id}"):
        vendor = st.text_input("Vendor", data["vendor"] or "")
        number = st.text_input("Invoice number", data["invoice_number"] or "")
        date = st.text_input("Invoice date (YYYY-MM-DD)", data["invoice_date"] or "")
        currency = st.text_input("Currency (ISO)", data["currency"] or "")
        c1, c2 = st.columns(2)
        subtotal = c1.text_input("Subtotal", data["subtotal"] or "")
        total = c2.text_input("Total", data["total"] or "")
        t1, t2, t3 = st.columns(3)
        tax_amount = t1.text_input("Tax amount", data["tax"]["amount"] or "")
        tax_rate = t2.text_input("Tax rate %", data["tax"]["rate"] or "")
        tax_id = t3.text_input("Tax ID", data["tax"]["tax_id"] or "")
        items = st.data_editor(pd.DataFrame(data["line_items"] or [{"description": "", "quantity": None, "unit_price": None, "amount": None}]),
                               num_rows="dynamic", use_container_width=True)
        reason = st.text_input("Reject reason (optional)")
        a, r = st.columns(2)
        approve = a.form_submit_button("✅ Approve", type="primary")
        reject = r.form_submit_button("🗑️ Reject")

    if approve:
        edited = {**data, "vendor": vendor or None, "invoice_number": number or None, "invoice_date": date or None, "currency": currency or None,
                  "subtotal": subtotal or None, "total": total or None,
                  "tax": {"amount": tax_amount or None, "rate": tax_rate or None, "tax_id": tax_id or None},
                  "line_items": [{k: (None if pd.isna(v) else v) for k, v in row.items()} for row in items.to_dict("records") if row.get("description")]}
        try:
            api.approve(item_id, reviewer, edited)           # server re-validates the edited values
            st.success("Approved and saved."); st.rerun()
        except api.ApiError as exc:
            st.error("Still invalid — fix these and try again:")
            for i in (exc.detail.get("issues", []) if isinstance(exc.detail, dict) else []):
                st.error(f"{i['code']}: {i['message']}")
    if reject:
        api.reject(item_id, reviewer, reason)
        st.warning("Rejected."); st.rerun()
