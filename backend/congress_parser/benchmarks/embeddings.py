"""
Compares embedding models on bills, with questions that don't need anyone to label them.

    python3 -m congress_parser.benchmarks.embeddings                # Only the baselines
    python3 -m congress_parser.benchmarks.embeddings \
        --model ollama/nomic-embed-text --model ollama/qwen3-embedding:0.6b

What it measures, from the text of bills as introduced and what the Congressional Research
Service (CRS) says about them:

- Off topic: a section of a bill from another policy area is put into a bill. How often is
  that the section that is least like the others? This is how we would look for riders.
- Topic: how many of the 5 nearest sections of other bills are from the same policy area?
- Search: the first words of a CRS summary, without the title of the bill, have to find the
  bill. "Top 10" is how often that is among the first ten.
- Speed, as the hours that every bill of the dataset would take on this computer.

The ranges are 95% intervals from resampling bills. Models whose ranges overlap a lot can't
be told apart, use more --bills for that.

"words" is not a model: it compares the words that texts have in common (TF-IDF). A model
that isn't better than that is not worth running.

It doesn't use the database, unless --ollama is missing: then it asks for the address that
is set on the admin pages. The first run downloads about 150 MB from govinfo. Everything is
kept in --dir, so a run that was stopped continues where it was, and the table has the
earlier results for the same dataset too.
"""

import argparse
import hashlib
import json
import random
import re
import sqlite3
import time
import zipfile
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, Dict, List, Tuple

import numpy as np
import requests
from lxml import etree

from congress_parser.importers.amendments import ARCHIVE_URL
from congress_parser.importers.bills import PATH_TEMPLATE
from congress_parser.prompt_runners.embeddings import (
    EmbeddingModel,
    embed,
    find_model,
    normalize,
    split_text,
)
from congress_parser.prompt_runners.utils import (
    get_legis_by_parent_and_id,
    print_clause,
)
from congress_parser.run_through import find_body, recursive_bill_content
from congress_parser.sections import read_sections, split_words
from congress_parser.utils.congresses import congress_for

SEED = 1
# Increase this when the same archives would give another dataset
DATASET_VERSION = 1
MIN_WORDS = 40
MAX_SECTIONS = 8
# A bill needs this many sections to say what it is about without one of them
MIN_HOST_SECTIONS = 4
INSERTS_PER_BILL = 10
# About a sentence. With all of a summary, comparing words finds every bill
QUERY_WORDS = 20
BATCH_SIZE = 16
WORDS_BASELINE = "words"

# These are about the bill and not about a topic
BOILERPLATE = re.compile(
    r"short title|table of contents|definition|finding|effective date|severab|sense of"
    r"|authorization of appropriation|rule of construction|purpose|applicab|sunset",
    re.I,
)
INTRODUCED = re.compile(r"BILLS-\d+(hr|s)(\d+)(?:ih|is)\.xml$")
STATUS = re.compile(r"BILLSTATUS-\d+(hr|s)(\d+)\.xml$")


class Rows:
    """Stands in for a database session, to get the content of a bill without one"""

    def __init__(self):
        self.rows = []

    def add(self, row):
        self.rows.append(row)
        row.legislation_content_id = len(self.rows)

    def flush(self):
        pass


def read_bill(document: bytes) -> List[str]:
    """The text of the sections of a bill that are about something"""
    body = find_body(etree.fromstring(document))
    if body is None:
        return []
    store = Rows()
    recursive_bill_content(None, body, 0, 1, store)
    by_parent, by_id = get_legis_by_parent_and_id(store.rows)
    return [
        print_clause(by_id, by_parent, x.content_id)
        for x in read_sections(store.rows)
        if len(x.words) >= MIN_WORDS and not BOILERPLATE.search(x.heading)
    ]


def read_status(document: bytes) -> dict:
    """What CRS says about a bill, and the bills it is related to"""
    bill = etree.fromstring(document).find("bill")
    congress = bill.findtext("congress")
    html = bill.findtext("summaries//text") or ""
    # It starts with the title in bold, which would make the search too easy
    html = re.sub(r"^\s*(<p>)?\s*<(b|strong)>.*?</\2>", "", html, flags=re.S)
    summary = re.sub(r"\s+", " ", re.sub(r"<[^>]+>|&\w+;", " ", html)).strip()
    return {
        "area": bill.findtext("policyArea/name"),
        "summary": " ".join(summary.split()[:QUERY_WORDS]),
        "related": [
            f"{x.findtext('type').lower()}{x.findtext('number')}"
            for x in bill.findall("relatedBills/item")
            if x.findtext("congress") == congress
        ],
    }


def choose_bills(bills: Dict[str, dict], count: int) -> List[str]:
    """
    Bills from all policy areas in turn, and only one of those that are related. Every
    other one has enough sections to put another one in.
    """
    shuffled = sorted(bills)
    random.Random(SEED).shuffle(shuffled)
    pools = defaultdict(lambda: ([], []))
    for name in shuffled:
        size = len(bills[name]["sections"])
        pools[bills[name]["area"]][size >= MIN_HOST_SECTIONS].append(name)
    chosen, excluded = [], set()
    turn = 0
    while len(chosen) < count and any(any(x) for x in pools.values()):
        for area in sorted(pools):
            pool = pools[area][1 - turn % 2] or pools[area][turn % 2]
            while pool:
                name = pool.pop()
                if name not in excluded:
                    chosen.append(name)
                    excluded.update(bills[name]["related"], [name])
                    break
            if len(chosen) == count:
                break
        turn += 1
    return chosen


def download(url: str, folder: Path) -> Path:
    path = folder / url.split("/")[-1]
    if not path.exists():
        print(f"Downloading {url}")
        partial = path.with_suffix(".part")
        with requests.get(url, stream=True, timeout=120) as response:
            response.raise_for_status()
            with partial.open("wb") as file:
                for chunk in response.iter_content(1 << 20):
                    file.write(chunk)
        partial.rename(path)
    return path


def load_dataset(folder: Path, congress: int, count: int) -> dict:
    path = folder / f"dataset-{DATASET_VERSION}-{congress}-{count}.json"
    if path.exists():
        return json.loads(path.read_text())
    bills: Dict[str, dict] = {}
    for kind in ["hr", "s"]:
        text_url = PATH_TEMPLATE.format(congress=congress, session=1, chamber=kind)
        status_url = ARCHIVE_URL.format(congress=congress, bill_type=kind)
        with zipfile.ZipFile(download(text_url, folder)) as archive:
            for name in archive.namelist():
                match = INTRODUCED.search(name)
                if match:
                    sections = read_bill(archive.read(name))
                    bills[match[1] + match[2]] = {"sections": sections}
        with zipfile.ZipFile(download(status_url, folder)) as archive:
            for name in archive.namelist():
                match = STATUS.search(name)
                if match and match[1] + match[2] in bills:
                    bills[match[1] + match[2]].update(read_status(archive.read(name)))
    all_words = sum(len(y.split()) for x in bills.values() for y in x["sections"])
    usable = {
        name: x
        for name, x in bills.items()
        if x["sections"] and x.get("area") and x.get("summary")
    }
    # The long ones would take most of the time, and count for more than the others
    for name in usable:
        sections = usable[name]["sections"]
        chosen = random.Random(f"{SEED}{name}").sample(
            range(len(sections)), min(len(sections), MAX_SECTIONS)
        )
        usable[name]["sections"] = [sections[x] for x in sorted(chosen)]
    dataset = {
        "congress": congress,
        "all_words": all_words,
        "bills": [
            {"name": x, **{k: usable[x][k] for k in ["area", "summary", "sections"]}}
            for x in choose_bills(usable, count)
        ],
    }
    path.write_text(json.dumps(dataset))
    return dataset


def first_words(text: str, count: int) -> str:
    match = re.match(r"(?:\s*\S+){1,%d}" % count, text)
    return match[0] if match else text


class Cache:
    """Vectors of the texts that a model has done, and how long they took"""

    def __init__(self, path: Path):
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS vector"
            " (key TEXT PRIMARY KEY, vector BLOB, seconds REAL)"
        )

    def get(
        self,
        model: EmbeddingModel,
        texts: List[str],
        query: bool,
        run: Callable[[List[str]], np.ndarray],
    ) -> Tuple[np.ndarray, float]:
        settings = f"{model}{query}"
        keys = [hashlib.sha256((settings + x).encode()).hexdigest() for x in texts]
        found = {}
        for key in set(keys):
            row = self.db.execute(
                "SELECT vector, seconds FROM vector WHERE key = ?", [key]
            ).fetchone()
            if row:
                found[key] = row
        # Texts of the same length take the least time together
        missing = sorted(
            {k: x for k, x in zip(keys, texts) if k not in found}.items(),
            key=lambda x: len(x[1]),
        )
        for start in range(0, len(missing), BATCH_SIZE):
            batch = missing[start : start + BATCH_SIZE]
            began = time.monotonic()
            vectors = run([x for _, x in batch])
            seconds = (time.monotonic() - began) / len(batch)
            for (key, _), vector in zip(batch, vectors):
                found[key] = (vector.astype(np.float32).tobytes(), seconds)
                self.db.execute("INSERT INTO vector VALUES (?, ?, ?)", [key, *found[key]])
            self.db.commit()
            print(f"  {start + len(batch)}/{len(missing)}", end="\r", flush=True)
        vectors = np.stack([np.frombuffer(found[x][0], np.float32) for x in keys])
        return vectors, sum(found[x][1] for x in set(keys))


def embed_dataset(
    model: EmbeddingModel, dataset: dict, chunk_words: int, host: str, cache: Cache
) -> Tuple[np.ndarray, np.ndarray, float]:
    """Vectors of the sections and of the summaries, and the seconds the sections took"""
    sections = [y for x in dataset["bills"] for y in x["sections"]]
    # Chroma is used as it is now: it gets everything and leaves out what doesn't fit
    limit = min(chunk_words, model.max_words) if chunk_words else None
    parts = [split_text(x, limit) if limit else [x] for x in sections]
    vectors, seconds = cache.get(
        model,
        [y for x in parts for y in x],
        False,
        lambda x: embed(model, x, host),
    )
    ends = np.cumsum([len(x) for x in parts])
    pooled = np.stack([x.mean(axis=0) for x in np.split(vectors, ends[:-1])])
    queries, _ = cache.get(
        model,
        [x["summary"] for x in dataset["bills"]],
        True,
        lambda x: embed(model, x, host, query=True),
    )
    return normalize(pooled), queries, seconds


def compare_words(dataset: dict) -> Tuple[np.ndarray, np.ndarray]:
    """TF-IDF vectors of the sections and of the summaries"""
    sections = [Counter(split_words(y)) for x in dataset["bills"] for y in x["sections"]]
    queries = [Counter(split_words(x["summary"])) for x in dataset["bills"]]
    documents = Counter(word for x in sections for word in x)
    terms = [word for word, count in documents.items() if count > 1]
    column = {word: index for index, word in enumerate(terms)}
    weight = np.array([np.log(len(sections) / documents[x]) for x in terms])

    def vectors(texts: List[Counter]) -> np.ndarray:
        matrix = np.zeros((len(texts), len(terms)), dtype=np.float32)
        for index, words in enumerate(texts):
            for word, count in words.items():
                if word in column:
                    matrix[index, column[word]] = 1 + np.log(count)
        return normalize(matrix * weight.astype(np.float32))

    return vectors(sections), vectors(queries)


def interval(values: List[float]) -> List[float]:
    """The mean of one value per bill, and its 95% interval"""
    data = np.array(values)
    picks = np.random.default_rng(SEED).integers(0, len(data), (2000, len(data)))
    low, high = np.percentile(data[picks].mean(axis=1), [2.5, 97.5])
    return [float(data.mean()), float(low), float(high)]


def measure(dataset: dict, vectors: np.ndarray, queries: np.ndarray) -> dict:
    bills = dataset["bills"]
    owner = np.repeat(np.arange(len(bills)), [len(x["sections"]) for x in bills])
    areas = np.array([x["area"] for x in bills])
    picker = random.Random(SEED)

    off_topic = []
    for index, bill in enumerate(bills):
        own = vectors[owner == index]
        if len(own) < MIN_HOST_SECTIONS:
            continue
        others = np.flatnonzero(areas[owner] != bill["area"]).tolist()
        inserts = picker.sample(others, min(INSERTS_PER_BILL, len(others)))
        hits = 0
        for insert in inserts:
            together = np.vstack([own, vectors[insert]])
            rest = normalize(together.sum(axis=0) - together)
            hits += int(np.argmin((together * rest).sum(axis=1)) == len(own))
        off_topic.append(hits / len(inserts))

    similar = vectors @ vectors.T
    similar[owner[:, None] == owner[None, :]] = -np.inf
    nearest = np.argsort(-similar, axis=1)[:, :5]
    same_area = (areas[owner][nearest] == areas[owner][:, None]).mean(axis=1)
    topic = [same_area[owner == x].mean() for x in range(len(bills))]

    # A bill is as close as its closest section
    scores = queries @ vectors.T
    starts = np.flatnonzero(np.r_[True, np.diff(owner) > 0])
    by_bill = np.maximum.reduceat(scores, starts, axis=1)
    ranks = (by_bill > np.diag(by_bill)[:, None]).sum(axis=1)
    return {
        "off topic": interval(off_topic),
        "topic": interval(topic),
        "search": interval(ranks == 0),
        "top 10": interval(ranks < 10),
    }


def chance(dataset: dict) -> dict:
    """What guessing would give"""
    bills = dataset["bills"]
    sizes = [len(x["sections"]) for x in bills]
    hosts = [x for x in sizes if x >= MIN_HOST_SECTIONS]
    per_area = Counter()
    for bill, size in zip(bills, sizes):
        per_area[bill["area"]] += size
    topic = [
        (per_area[x["area"]] - size) / (sum(sizes) - size)
        for x, size in zip(bills, sizes)
    ]
    return {
        "off topic": [float(np.mean([1 / (x + 1) for x in hosts]))],
        "topic": [float(np.mean(topic))],
        "search": [1 / len(bills)],
        "top 10": [min(10 / len(bills), 1)],
    }


def show(results: Dict[str, dict]) -> None:
    names = ["off topic", "topic", "search", "top 10"]
    print(f"\n{'':44}" + "".join(f"{x:>16}" for x in names) + f"{'hours':>8}")
    for label, result in sorted(results.items(), key=lambda x: -x[1]["off topic"][0]):
        cells = ""
        for name in names:
            value, *ends = result[name]
            text = f"{value:.0%}"
            if ends:
                text += f" ({ends[0] * 100:.0f}-{ends[1] * 100:.0f})"
            cells += f"{text:>16}"
        hours = result.get("hours")
        print(f"{label:44}{cells}" + (f"{hours:8.1f}" if hours is not None else ""))


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--model",
        action="append",
        default=[],
        type=find_model,
        help="such as ollama/bge-m3 or chroma/default, can be given more than once",
    )
    parser.add_argument(
        "--chunk-words",
        type=int,
        default=350,
        help="split longer sections, 0 doesn't (default: %(default)s)",
    )
    parser.add_argument(
        "--section-words",
        type=int,
        default=350,
        help="only use the start of longer sections, which saves most of the time. "
        "0 uses all of them, to compare ways to split (default: %(default)s)",
    )
    parser.add_argument("--bills", type=int, default=240, help="(default: %(default)s)")
    parser.add_argument(
        "--congress",
        type=int,
        # CRS needs months for its summaries
        default=congress_for(date.today() - timedelta(days=365)),
        help="(default: %(default)s)",
    )
    parser.add_argument("--ollama", help="such as http://localhost:11434")
    parser.add_argument("--dir", type=Path, default=Path("embedding_benchmark"))
    args = parser.parse_args()

    args.dir.mkdir(parents=True, exist_ok=True)
    dataset = load_dataset(args.dir, args.congress, args.bills)
    if args.section_words:
        for bill in dataset["bills"]:
            bill["sections"] = [
                first_words(x, args.section_words) for x in bill["sections"]
            ]
    sections = [y for x in dataset["bills"] for y in x["sections"]]
    words = sum(len(x.split()) for x in sections)
    print(
        f"{len(dataset['bills'])} bills, {len(sections)} sections, {words:,} words"
        f" (of {dataset['all_words']:,} in all introduced bills)"
    )

    name = f"{DATASET_VERSION}-{args.congress}-{args.bills}-{args.section_words}"
    path = args.dir / f"results-{name}.json"
    results = json.loads(path.read_text()) if path.exists() else {}
    results["guessing"] = chance(dataset)
    results[WORDS_BASELINE] = measure(dataset, *compare_words(dataset))
    cache = Cache(args.dir / "vectors.db")
    host = args.ollama or ""
    if not host and any(x.provider == "ollama" for x in args.model):
        from congress_parser.prompt_runners.llm import ollama_host

        host = ollama_host()
    for model in args.model:
        split = f"{args.chunk_words} words" if args.chunk_words else "not split"
        label = f"{model.full_name}, {split}"
        print(label)
        vectors, queries, seconds = embed_dataset(
            model, dataset, args.chunk_words, host, cache
        )
        results[label] = {
            **measure(dataset, vectors, queries),
            "dimensions": vectors.shape[1],
            "hours": seconds / words * dataset["all_words"] / 3600,
        }
        path.write_text(json.dumps(results, indent=2))
    show(results)


if __name__ == "__main__":
    main()
