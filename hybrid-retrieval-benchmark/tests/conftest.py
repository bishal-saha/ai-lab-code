import io
import json
import zipfile

import pytest

# A tiny BEIR-shaped corpus: enough to exercise parsing, BM25 and the query-group rule offline.
DOCS = [
    {"_id": "d1", "title": "BRCA1 mutations", "text": "BRCA1 mutations raise breast cancer risk."},
    {"_id": "d2", "title": "Diet and the heart", "text": "A plant diet lowers heart disease risk."},
    {"_id": "d3", "title": "Sleep", "text": "Poor sleep raises the risk of heart disease."},
    {"_id": "d4", "title": "Cancer screening", "text": "Screening finds breast cancer early."},
]
QUERIES = [
    {"_id": "1", "text": "Does BRCA1 raise cancer risk?"},
    {"_id": "2", "text": "Can diet protect the heart?"},
    {"_id": "3", "text": "a query with no qrels"},
]
QRELS = "query-id\tcorpus-id\tscore\n1\td1\t2\n1\td4\t1\n2\td2\t1\n2\td3\t0\n"


@pytest.fixture
def tiny_zip() -> zipfile.ZipFile:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("tiny/corpus.jsonl", "\n".join(json.dumps(d) for d in DOCS) + "\n")
        zf.writestr("tiny/queries.jsonl", "\n".join(json.dumps(q) for q in QUERIES) + "\n")
        zf.writestr("tiny/qrels/test.tsv", QRELS)
    buf.seek(0)
    return zipfile.ZipFile(buf)
