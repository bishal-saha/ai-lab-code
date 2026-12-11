"""The BM25 tokenizer, shared by the query-group rule.

Lower-case, split into runs of letters and digits (so "IL-6" -> ["il", "6"] and "2.5mg" ->
["2", "5mg"]), and drop a fixed list of English stopwords. No stemming: "cells" and "cell" are
different tokens, which costs BM25 a little and keeps the rule easy to read.
"""

from __future__ import annotations

import re

TOKEN = re.compile(r"[a-z0-9]+")

# A short, fixed English stopword list (function words only), written out so the run never
# depends on a downloaded list.
_STOPWORD_TEXT = """a about above after again against all am an and any are as at be because been before
    being below between both but by can could did do does doing down during each few for from
    further had has have having he her here hers herself him himself his how i if in into is it
    its itself just me more most my myself no nor not now of off on once only or other our ours
    ourselves out over own same she should so some such than that the their theirs them
    themselves then there these they this those through to too under until up very was we were
    what when where which while who whom why will with would you your yours yourself
    yourselves"""
STOPWORDS = frozenset(_STOPWORD_TEXT.split())


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOPWORDS]
