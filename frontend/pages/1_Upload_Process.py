import streamlit as st

import api_client as api
from components import draw_boxes

st.title("Upload & Process")
files = st.file_uploader("Invoices / receipts", type=["pdf", "png", "jpg", "jpeg", "tif", "tiff", "webp"], accept_multiple_files=True)
if files and st.button("Process", type="primary"):
    for f in files:
        with st.status(f"Processing {f.name}…", expanded=True) as status:
            try:
                doc = api.upload(f.name, f.getvalue(), f.type or "application/octet-stream")
            except api.ApiError as exc:
                status.update(label=f"{f.name}: {exc.detail}", state="error")
                continue
            ext = doc["extraction"]
            data, conf = ext["data"], ext["data"]["field_confidence"]
            ok = doc["status"] == "auto_approved"
            status.update(label=f"{f.name}: {'✅ auto-approved' if ok else '🕵️ sent to review'}", state="complete" if ok else "running")
            left, right = st.columns([3, 2])
            with left:
                st.image(draw_boxes(api.page_image(doc["id"]), data["provenance"], conf), use_container_width=True)
            with right:
                st.json({k: data[k] for k in ("vendor", "invoice_number", "invoice_date", "subtotal", "tax", "total", "currency")})
                if ext["routing_reasons"]:
                    st.warning("Routing reasons: " + ", ".join(ext["routing_reasons"]))
                for issue in ext["validation"]["issues"]:
                    st.error(f"{issue['code']}: {issue['message']}")
                st.caption("Per-field confidence: " + ", ".join(f"{k}={v:.2f}" for k, v in conf.items()))
