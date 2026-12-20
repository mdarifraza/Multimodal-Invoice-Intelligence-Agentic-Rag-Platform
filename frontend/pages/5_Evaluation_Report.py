import os
from pathlib import Path

import streamlit as st

st.title("Evaluation report")
root = Path(os.getenv("EVAL_REPORTS_DIR", Path(__file__).resolve().parents[2] / "evaluation" / "reports"))
shown = False
for name, title in [("extraction_report.md", "Extraction"), ("rag_report.md", "RAG"), ("ablation.md", "Ablation")]:
    p = root / name
    if p.exists():
        shown = True
        with st.expander(title, expanded=title == "Extraction"):
            st.markdown(p.read_text())
if not shown:
    st.info("No reports found. Run `make eval` and mount evaluation/reports (see docker-compose).")
