"""Query transformations: history-aware rewrite, multi-query, HyDE, step-back, decomposition.
Each uses the LLM when one is configured and a deterministic heuristic otherwise."""
from __future__ import annotations

import json
import re

from rag.retrievers.bm25 import STOP
from src.llm import LLMUnavailable

_PRONOUNS = re.compile(r"\b(it|its|that|this|those|these|them|same|that one|the same)\b", re.I)


class QueryTransformer:
    def __init__(self, provider) -> None:  # noqa: ANN001
        self.provider = provider

    def _llm(self, prompt: str, json_mode: bool = False) -> str | None:
        try:
            return self.provider.chat([{"role": "user", "content": prompt}], json_mode=json_mode, max_tokens=300)
        except LLMUnavailable:
            return None

    def rewrite(self, question: str, history: list[dict]) -> str:
        """History-aware rewrite into a standalone question."""
        if not history:
            return question
        hist = "\n".join(f"{h['role']}: {h['content']}" for h in history[-4:])
        out = self._llm(f"Rewrite the last question as a standalone question using the chat history. Return only the question.\n"
                        f"History:\n{hist}\nQuestion: {question}")
        if out:
            return out.strip()
        if _PRONOUNS.search(question) or len(question.split()) < 4:
            last_user = next((h["content"] for h in reversed(history) if h["role"] == "user"), "")
            return f"{question} (regarding: {last_user})" if last_user else question
        return question

    def multi_query(self, question: str, n: int = 3) -> list[str]:
        out = self._llm(f"Give {n} different paraphrases of this question for search over invoices. "
                        f'Return JSON {{"queries": [..]}}.\nQuestion: {question}', json_mode=True)
        if out:
            try:
                qs = json.loads(out).get("queries", [])
                return [question, *[q for q in qs if isinstance(q, str)]][: n + 1]
            except (ValueError, AttributeError):
                pass
        keywords = " ".join(w for w in re.findall(r"[\w\-/]+", question) if w.lower() not in STOP)
        return list(dict.fromkeys([question, keywords, f"invoice {keywords}"]))

    def hyde(self, question: str) -> str | None:
        """Hypothetical Document Embeddings: embed a fabricated answer-shaped passage instead of the question."""
        return self._llm(f"Write a short, plausible invoice record excerpt that would answer this question. Question: {question}")

    def stepback(self, question: str) -> str:
        out = self._llm(f"Rewrite this as a broader, more general search query. Return only the query.\n{question}")
        if out:
            return out.strip()
        words = re.findall(r"[\w\-/]+", question)
        return " ".join(w for w in words if not re.search(r"[\d\-/]", w) and w.lower() not in STOP) or question

    def decompose(self, question: str) -> list[str]:
        out = self._llm(f'Split this question into independent sub-questions if it needs several lookups, else return it alone. '
                        f'JSON {{"sub_questions": [..]}}.\nQuestion: {question}', json_mode=True)
        if out:
            try:
                subs = json.loads(out).get("sub_questions", [])
                if subs:
                    return [s for s in subs if isinstance(s, str)][:4]
            except (ValueError, AttributeError):
                pass
        parts = re.split(r"\s*(?:;|\band then\b|\band also\b|\?\s+)\s*", question.strip(" ?"))
        if len(parts) == 1:
            m = re.split(r"\s+and\s+(?=(?:what|which|who|when|how|list|show)\b)", question.strip(" ?"), flags=re.I)
            parts = m
        return [p.strip() + "?" for p in parts if len(p.split()) >= 3] or [question]
