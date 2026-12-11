"""Which queries carry a rare or exact token, and which are natural language.

The rule is fixed in code before any retrieval result is looked at. A query is in the
**exact-token** group if at least one of its words or tokens is:

    digit     a BM25 token containing a digit ("p53", "6", "2001", "5mg");
    acronym   a word in the query, as written, with two or more capital letters
              ("DNA", "PrP", "SIDS", "mTORC1" is also caught by `digit`);
    rare      a BM25 token that occurs in the corpus and whose IDF is at or above the 98th
              percentile of IDF over every token *occurrence* in the corpus. In words: rarer
              than the words that make up 98% of the running text.

Every other query is **natural language**. The labels come from the query text and the corpus
only, never from the relevance judgements or any retriever's output.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from hybrid_retrieval.text import tokenize

WORD = re.compile(r"[A-Za-z0-9]+")
RARE_PERCENTILE = 98.0


def document_frequencies(doc_tokens: list[list[str]]) -> Counter:
    df: Counter = Counter()
    for tokens in doc_tokens:
        df.update(set(tokens))
    return df


def idf(n_docs: int, df: int) -> float:
    return math.log(n_docs / df)


def rare_df_threshold(doc_tokens: list[list[str]], percentile: float = RARE_PERCENTILE) -> int:
    """The largest document frequency counted as rare.

    Token occurrences are sorted from commonest (lowest IDF) to rarest; a token is rare if its
    IDF is at or above the value found `percentile`% of the way through. Since IDF falls as df
    rises, that is the same as df at or below the df found there.
    """
    df = document_frequencies(doc_tokens)
    occurrences = sorted(
        ((df[t], c) for t, c in Counter(t for d in doc_tokens for t in d).items()),
        reverse=True,
    )
    total = sum(c for _, c in occurrences)
    cut = total * percentile / 100.0
    seen = 0
    for d, c in occurrences:
        seen += c
        if seen >= cut:
            return d
    return 1


class QueryGrouper:
    def __init__(self, doc_tokens: list[list[str]], percentile: float = RARE_PERCENTILE):
        self.df = document_frequencies(doc_tokens)
        self.threshold = rare_df_threshold(doc_tokens, percentile)

    def reasons(self, query: str) -> list[str]:
        tokens = tokenize(query)
        found = []
        if any(any(ch.isdigit() for ch in t) for t in tokens):
            found.append("digit")
        if any(sum(ch.isupper() for ch in w) >= 2 for w in WORD.findall(query)):
            found.append("acronym")
        if any(0 < self.df.get(t, 0) <= self.threshold for t in tokens):
            found.append("rare")
        return found

    def group(self, query: str) -> str:
        return "exact-token" if self.reasons(query) else "natural-language"
