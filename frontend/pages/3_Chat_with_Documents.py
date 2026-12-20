import streamlit as st

import api_client as api
from components import draw_boxes

st.title("Chat with your documents")
st.caption("Answers come only from approved invoices. Counts/sums use a safe read-only SQL route; other questions use hybrid retrieval.")
if "chat" not in st.session_state:
    st.session_state.chat = []

for m in st.session_state.chat:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
        if m.get("meta"):
            meta = m["meta"]
            st.caption(f"route: {meta['route']}" + (" · cached" if meta.get("cached") else ""))
            for c in meta["citations"]:
                with st.expander(f"📎 {c['invoice_number']} (doc {c['document_id']}, page {c['page'] + 1})"):
                    st.write(c["snippet"])
                    if c.get("bbox"):
                        st.image(draw_boxes(api.page_image(c["document_id"], c["page"]), {"source": [c["bbox"]]}, {"source": 1.0}), use_container_width=True)
            if meta.get("sql"):
                st.code(meta["sql"], language="sql")
            with st.expander("Agent trace"):
                st.write(meta["trace"])

if q := st.chat_input("e.g. What is the total of invoice INV-2025-0001? · How many invoices per vendor?"):
    history = [{"role": m["role"], "content": m["content"]} for m in st.session_state.chat]
    st.session_state.chat.append({"role": "user", "content": q})
    with st.chat_message("user"):
        st.markdown(q)
    with st.spinner("Thinking…"):
        try:
            r = api.chat(q, history)
            st.session_state.chat.append({"role": "assistant", "content": r["answer"], "meta": r})
        except api.ApiError as exc:
            st.session_state.chat.append({"role": "assistant", "content": f"Error: {exc.detail}"})
    st.rerun()
