"""
Turns text into vectors with an embedding model.

Models want the text in their own way: some need words before it that say what it is for,
and all of them have a limit. Texts are split to stay far below that, because one vector
of a long text is about everything in it and so about nothing.
"""

from dataclasses import dataclass
from typing import List

import numpy as np
import requests

OLLAMA = "ollama"
# The model that is built into Chroma, which runs in this process
CHROMA = "chroma"

# Words of bills can be many tokens: "(42 U.S.C. 1395w-4(b)(1)(B))"
TOKENS_PER_WORD = 2.5


class EmbeddingError(Exception):
    """The model can't be used, or refused a text"""


@dataclass(frozen=True)
class EmbeddingModel:
    provider: str
    name: str
    # The most tokens it is given at once
    context: int = 2048
    document_prefix: str = ""
    query_prefix: str = ""

    @property
    def full_name(self) -> str:
        return f"{self.provider}/{self.name}"

    @property
    def max_words(self) -> int:
        return int(self.context / TOKENS_PER_WORD)


# What the authors of the models say to put before a text. Names are without the size
KNOWN_MODELS = {
    "nomic-embed-text": {
        "document_prefix": "search_document: ",
        "query_prefix": "search_query: ",
    },
    "qwen3-embedding": {
        "context": 8192,
        "query_prefix": (
            "Instruct: Given a description of legislation, retrieve the sections of "
            "bills that it is about\nQuery: "
        ),
    },
    "embeddinggemma": {
        "document_prefix": "title: none | text: ",
        "query_prefix": "task: search result | query: ",
    },
    "snowflake-arctic-embed2": {"context": 8192, "query_prefix": "query: "},
    "bge-m3": {"context": 8192},
    "all-minilm": {"context": 256},
}


def find_model(full_name: str) -> EmbeddingModel:
    """The model of a name like ollama/nomic-embed-text or ollama/qwen3-embedding:0.6b"""
    provider, _, name = full_name.partition("/")
    if provider not in (OLLAMA, CHROMA) or not name:
        raise ValueError(f"{full_name} doesn't look like ollama/nomic-embed-text")
    if provider == CHROMA:
        return EmbeddingModel(provider, name, context=256)
    options = KNOWN_MODELS.get(name.split(":")[0].split("/")[-1], {})
    return EmbeddingModel(provider, name, **options)


def split_text(text: str, max_words: int) -> List[str]:
    """Parts of about the same length with at most that many words, at the ends of lines"""
    size = len(text.split())
    if size <= max_words:
        return [text]
    target = size / -(-size // max_words)
    parts, current = [], []
    for line in text.splitlines():
        words = line.split()
        while words:
            room = max_words - len(current)
            if current and len(words) > room and len(current) >= target / 2:
                parts.append(current)
                current = []
                continue
            current, words = current + words[:room], words[room:]
            if len(current) >= target:
                parts.append(current)
                current = []
    if current:
        parts.append(current)
    return [" ".join(x) for x in parts]


def normalize(vectors: np.ndarray) -> np.ndarray:
    lengths = np.linalg.norm(vectors, axis=-1, keepdims=True)
    return vectors / np.where(lengths == 0, 1, lengths)


def embed(
    model: EmbeddingModel, texts: List[str], ollama_host: str = "", query: bool = False
) -> np.ndarray:
    """One vector for each text, which all have a length of 1. Doesn't split them."""
    prefix = model.query_prefix if query else model.document_prefix
    texts = [prefix + x for x in texts]
    if model.provider == CHROMA:
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

        return normalize(np.array(DefaultEmbeddingFunction()(texts), dtype=np.float32))
    try:
        response = requests.post(
            f"{ollama_host.rstrip('/')}/api/embed",
            json={
                "model": model.name,
                "input": texts,
                # Or it would leave out the end of a long text without saying so
                "truncate": False,
                "options": {"num_ctx": model.context},
            },
            timeout=600,
        )
    except requests.RequestException as error:
        raise EmbeddingError(f"Ollama can't be reached: {error}") from error
    if response.status_code != 200:
        raise EmbeddingError(f"{model.name}: {response.text[:300]}")
    vectors = response.json()["embeddings"]
    if len(vectors) != len(texts):
        raise EmbeddingError(f"{model.name} returned {len(vectors)} of {len(texts)}")
    return normalize(np.array(vectors, dtype=np.float32))
