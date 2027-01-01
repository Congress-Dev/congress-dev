"""Embedding models, and the benchmark that compares them"""

from types import SimpleNamespace

import numpy as np
import pytest
import requests

from congress_parser.benchmarks import embeddings as benchmark
from congress_parser.prompt_runners import embeddings
from congress_parser.prompt_runners.embeddings import (
    EmbeddingError,
    EmbeddingModel,
    embed,
    find_model,
    split_text,
)


def test_find_model():
    model = find_model("ollama/qwen3-embedding:0.6b")
    assert (model.name, model.context) == ("qwen3-embedding:0.6b", 8192)
    assert model.query_prefix.startswith("Instruct: ")
    assert find_model("ollama/something-new").document_prefix == ""
    for name in ["nomic-embed-text", "gemini/x", "ollama/"]:
        with pytest.raises(ValueError):
            find_model(name)


@pytest.mark.parametrize("lines", [[250], [30] * 9, [5, 120, 3, 90, 7], [101]])
def test_split_text(lines):
    words = iter(range(1000))
    text = "\n".join(" ".join(str(next(words)) for _ in range(x)) for x in lines)
    parts = split_text(text, 100)
    assert " ".join(parts).split() == text.split()
    assert all(0 < len(x.split()) <= 100 for x in parts)


def test_short_text_is_not_split():
    assert split_text("a\n\tb", 2) == ["a\n\tb"]


@pytest.fixture
def ollama(monkeypatch):
    state = SimpleNamespace(sent=[], status=200, vectors=[[3, 4], [0, 2]])

    def post(url, json, timeout):
        state.sent.append((url, json))
        return SimpleNamespace(
            status_code=state.status,
            text="the input length exceeds the context length",
            json=lambda: {"embeddings": state.vectors},
        )

    monkeypatch.setattr(embeddings.requests, "post", post)
    return state


def test_embed(ollama):
    model = EmbeddingModel("ollama", "x", 512, "document: ", "query: ")
    vectors = embed(model, ["a", "b"], "http://host/")
    assert vectors.tolist() == [pytest.approx([0.6, 0.8]), [0, 1]]
    embed(model, ["a", "b"], "http://host", query=True)
    (url, document), (_, query) = ollama.sent
    assert url == "http://host/api/embed"
    assert document["input"] == ["document: a", "document: b"]
    assert query["input"] == ["query: a", "query: b"]
    assert (document["truncate"], document["options"]) == (False, {"num_ctx": 512})


def test_errors(ollama, monkeypatch):
    model = EmbeddingModel("ollama", "x")
    with pytest.raises(EmbeddingError):
        embed(model, ["only one"])
    ollama.status = 400
    with pytest.raises(EmbeddingError, match="context length"):
        embed(model, ["a", "b"])

    def unreachable(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(embeddings.requests, "post", unreachable)
    with pytest.raises(EmbeddingError):
        embed(model, ["a", "b"])


def make_dataset(sizes=(5, 5, 1, 1)):
    """Bills that are about A, B, A and B"""
    return {
        "bills": [
            {"area": "AB"[i % 2], "summary": f"s{i}", "sections": ["text"] * size}
            for i, size in enumerate(sizes)
        ]
    }


def test_measure_a_perfect_model():
    dataset = make_dataset()
    about = {"A": [1, 0], "B": [0, 1]}
    # The last numbers are about the bill itself
    bills = [about[x["area"]] + np.eye(4)[i].tolist() for i, x in enumerate(dataset["bills"])]
    sections = [b for b, x in zip(bills, dataset["bills"]) for _ in x["sections"]]
    vectors = embeddings.normalize(np.array(sections, dtype=np.float32))
    queries = embeddings.normalize(np.array(bills, dtype=np.float32))
    result = benchmark.measure(dataset, vectors, queries)
    assert result["off topic"] == result["search"] == [1, 1, 1]
    # A section of the first bill has only one other section about A
    assert result["topic"][0] == pytest.approx((0.2 + 0.2 + 1 + 1) / 4)


def test_measure_a_useless_model(monkeypatch):
    dataset = make_dataset([7] * 60)
    random = np.random.default_rng(0)
    vectors = embeddings.normalize(random.normal(size=(420, 32)))
    queries = embeddings.normalize(random.normal(size=(60, 32)))
    result = benchmark.measure(dataset, vectors, queries)
    guess = benchmark.chance(dataset)
    for name in result:
        assert result[name][0] == pytest.approx(guess[name][0], abs=0.08)


def test_choose_bills():
    def bill(area, size, related=()):
        return {"area": area, "sections": ["x"] * size, "related": list(related)}

    bills = {
        "hr1": bill("A", 1, ["s1"]),
        "s1": bill("A", 1, ["hr1"]),
        "hr2": bill("A", 5),
        "hr3": bill("B", 5),
        "hr4": bill("B", 1),
    }
    chosen = benchmark.choose_bills(bills, 10)
    assert len(chosen) == 4 and len({"hr1", "s1"} & set(chosen)) == 1
    assert set(benchmark.choose_bills(bills, 2)) == {"hr2", "hr3"}


def test_read_status():
    status = benchmark.read_status(
        b"""<billStatus><bill><congress>119</congress>
        <policyArea><name>Taxation</name></policyArea>
        <relatedBills>
          <item><type>S</type><number>5</number><congress>119</congress></item>
          <item><type>S</type><number>6</number><congress>118</congress></item>
        </relatedBills>
        <summaries><summary><cdata><text><![CDATA[<p><strong>Example Act</strong></p>
        <p>This bill taxes&nbsp;things.</p>]]></text></cdata></summary></summaries>
        </bill></billStatus>"""
    )
    assert status == {
        "area": "Taxation",
        "summary": "This bill taxes things.",
        "related": ["s5"],
    }


def test_cache(tmp_path):
    cache = benchmark.Cache(tmp_path / "vectors.db")
    model, done = EmbeddingModel("ollama", "x"), []

    def run(texts):
        done.extend(texts)
        return np.array([[len(x), 1] for x in texts], dtype=np.float32)

    texts = ["ccc", "a", "ccc", "bb"]
    for _ in range(2):
        vectors, _ = cache.get(model, texts, False, run)
        assert vectors[:, 0].tolist() == [3, 1, 3, 2]
    assert done == ["a", "bb", "ccc"]
    cache.get(model, ["a"], True, run)
    assert done[3:] == ["a"]


def test_first_words():
    assert benchmark.first_words("1. Title\n\tSome text", 3) == "1. Title\n\tSome"
    assert benchmark.first_words("Some text", 3) == "Some text"
