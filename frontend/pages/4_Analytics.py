import pandas as pd
import streamlit as st

import api_client as api

st.title("Analytics")
s = api.analytics()
c1, c2, c3 = st.columns(3)
c1.metric("Documents", s["documents"]); c2.metric("Auto-approval rate", f"{s['auto_approval_rate']:.0%}"); c3.metric("Pending review", s["pending_review"])
st.subheader("Documents by status"); st.bar_chart(pd.Series(s["by_status"]))
if s["by_vendor"]:
    st.subheader("Spend by vendor"); st.dataframe(pd.DataFrame(s["by_vendor"]), use_container_width=True)
if s["by_month"]:
    st.subheader("Spend by month"); st.bar_chart(pd.DataFrame(s["by_month"]).pivot_table(index="month", columns="currency", values="total", aggfunc="sum"))
st.subheader("Export approved records")
cols = st.columns(3)
for col, (label, fmt, mime, ext) in zip(cols, [("CSV", "csv", "text/csv", "csv"), ("Excel", "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
                                              ("Tally CSV", "tally", "text/csv", "csv")], strict=True):
    col.download_button(f"⬇️ {label}", api.export(fmt), f"approved_invoices_{fmt}.{ext}", mime)
