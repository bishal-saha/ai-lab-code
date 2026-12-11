"""The two public BEIR datasets, downloaded at run time and cached in `cache/data/`.

Both come from the official BEIR zips (Thakur et al., 2021). Each zip holds `corpus.jsonl`,
`queries.jsonl` and `qrels/<split>.tsv`. A document's text is its title and body joined with a
space, as BEIR's own evaluation does. Only queries that have test qrels are evaluated, and the
relevance labels are the datasets' own: nothing here invents or edits a label.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

BEIR_BASE = "https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets"
DATASETS = {
    "scifact": f"{BEIR_BASE}/scifact.zip",
    "nfcorpus": f"{BEIR_BASE}/nfcorpus.zip",
}
SPLIT = "test"


@dataclass
class Dataset:
    name: str
    doc_ids: list[str]
    doc_texts: list[str]
    query_ids: list[str]
    query_texts: list[str]
    qrels: dict[str, dict[str, int]]  # query id -> doc id -> graded relevance (> 0 only)
    source: dict


def download(name: str, cache_dir: Path) -> Path:
    """Fetch the zip once; later runs reuse the cached copy."""
    path = cache_dir / "data" / f"{name}.zip"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        with urllib.request.urlopen(DATASETS[name], timeout=120) as r, tmp.open("wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        tmp.rename(path)
    return path


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def parse(name: str, zf: zipfile.ZipFile, split: str = SPLIT) -> tuple[list, list, dict]:
    """Read corpus, queries and qrels from an open BEIR zip (also used by the tests)."""
    docs = []
    with zf.open(f"{name}/corpus.jsonl") as f:
        for line in io.TextIOWrapper(f, encoding="utf-8"):
            row = json.loads(line)
            docs.append((row["_id"], f"{row.get('title', '')} {row['text']}".strip()))
    queries = {}
    with zf.open(f"{name}/queries.jsonl") as f:
        for line in io.TextIOWrapper(f, encoding="utf-8"):
            row = json.loads(line)
            queries[row["_id"]] = row["text"]
    qrels: dict[str, dict[str, int]] = {}
    with zf.open(f"{name}/qrels/{split}.tsv") as f:
        reader = csv.reader(io.TextIOWrapper(f, encoding="utf-8"), delimiter="\t")
        next(reader)  # header: query-id, corpus-id, score
        for qid, did, score in reader:
            if int(score) > 0:
                qrels.setdefault(qid, {})[did] = int(score)
    return docs, [(q, queries[q]) for q in sorted(qrels, key=_natural)], qrels


def _natural(key: str) -> tuple:
    return (0, int(key), "") if key.isdigit() else (1, 0, key)


def load(name: str, cache_dir: Path) -> Dataset:
    path = download(name, cache_dir)
    with zipfile.ZipFile(path) as zf:
        docs, queries, qrels = parse(name, zf)
    doc_ids = [d for d, _ in docs]
    known = set(doc_ids)
    missing = sum(1 for rels in qrels.values() for d in rels if d not in known)
    source = {
        "url": DATASETS[name],
        "zip_sha256": sha256(path),
        "zip_bytes": path.stat().st_size,
        "split": SPLIT,
        "documents": len(docs),
        "queries_evaluated": len(queries),
        "qrels_positive": sum(len(r) for r in qrels.values()),
        "qrels_pointing_outside_corpus": missing,
        "relevance_grades": sorted({g for r in qrels.values() for g in r.values()}),
    }
    return Dataset(
        name,
        doc_ids,
        [t for _, t in docs],
        [q for q, _ in queries],
        [t for _, t in queries],
        qrels,
        source,
    )
