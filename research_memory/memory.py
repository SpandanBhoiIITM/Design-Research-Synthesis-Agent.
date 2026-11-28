"""
Research memory: a ChromaDB vector store of past user-research studies.
"""

import hashlib
import os
import re
from typing import List

import chromadb
from chromadb.api.types import EmbeddingFunction, Documents, Embeddings
from google import genai

EMBED_MODEL = "gemini-embedding-001"
DB_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "research_memory_db")
COLLECTION_NAME = "past_studies"
DEFAULT_CHUNK_SIZE = 700


class GeminiEmbeddingFunction(EmbeddingFunction):
    """Generate embeddings with the configured Gemini API key."""

    def __init__(self):
        api_key = os.getenv("GOOGLE_API_KEY")
        if not api_key:
            raise ValueError("GOOGLE_API_KEY is required to use research memory.")
        self._client = genai.Client(api_key=api_key)

    def __call__(self, input: Documents) -> Embeddings:
        response = self._client.models.embed_content(
            model=EMBED_MODEL, contents=list(input)
        )
        if not response.embeddings:
            raise RuntimeError("Gemini returned no embeddings.")
        return [list(item.values) for item in response.embeddings]

    @staticmethod
    def name() -> str:
        return "gemini_embedding"

    def get_config(self):
        return {}

    @classmethod
    def build_from_config(cls, config):
        return cls()


def get_collection():
    """Open (or create) the persistent research collection."""
    client = chromadb.PersistentClient(path=DB_DIR)
    return client.get_or_create_collection(
        name=COLLECTION_NAME, embedding_function=GeminiEmbeddingFunction()
    )


def _chunk(text: str, size: int = DEFAULT_CHUNK_SIZE) -> List[str]:
    """Split text into bounded chunks without dropping long paragraphs."""
    if size < 1:
        raise ValueError("Chunk size must be greater than zero.")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return []

    chunks: List[str] = []
    current = ""
    for paragraph in re.split(r"\n\s*\n", normalized):
        paragraph = paragraph.strip()
        while len(paragraph) > size:
            if current:
                chunks.append(current)
                current = ""
            split_at = paragraph.rfind(" ", 0, size + 1)
            if split_at <= 0:
                split_at = size
            chunks.append(paragraph[:split_at].strip())
            paragraph = paragraph[split_at:].strip()
        if not paragraph:
            continue
        candidate = f"{current}\n\n{paragraph}" if current else paragraph
        if len(candidate) <= size:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = paragraph
    if current:
        chunks.append(current)
    return chunks


def _study_id(study_name: str) -> str:
    """Create a stable, collection-safe identifier for a study name."""
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", study_name.strip()).strip("-")
    if not slug:
        raise ValueError("Study name must contain at least one letter or number.")
    suffix = hashlib.sha1(study_name.strip().encode("utf-8")).hexdigest()[:8]
    return f"{slug[:80]}-{suffix}"


def add_study(study_name: str, text: str) -> int:
    """Upsert a study's chunks and remove stale chunks from an older version."""
    if not isinstance(study_name, str) or not study_name.strip():
        raise ValueError("Study name cannot be empty.")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Study text cannot be empty.")
    chunks = _chunk(text)
    if not chunks:
        raise ValueError("Study text does not contain any usable content.")

    col = get_collection()
    study_id = _study_id(study_name)
    ids = [f"{study_id}::{index}" for index in range(len(chunks))]
    metadata = [{"study": study_name.strip()} for _ in chunks]
    col.upsert(documents=chunks, metadatas=metadata, ids=ids)

    previous = col.get(where={"study": study_name.strip()}, include=["metadatas"])
    current_ids = set(ids)
    stale_ids = [item for item in previous.get("ids", []) if item not in current_ids]
    if stale_ids:
        col.delete(ids=stale_ids)
    return len(chunks)


def search_research_memory(query: str) -> str:
    """Return relevant snippets from stored studies for the librarian agent."""
    if not isinstance(query, str) or not query.strip():
        return "Please provide a non-empty research question."
    col = get_collection()
    count = col.count()
    if count == 0:
        return "Research memory is empty. Run ingest_memory.py first."
    result = col.query(query_texts=[query.strip()], n_results=min(4, count))
    documents = result.get("documents", [[]])[0]
    metadatas = result.get("metadatas", [[]])[0]
    if not documents:
        return "No relevant past research found."
    return "\n\n".join(
        f"[from study: {metadata.get('study', '?')}]\n{document}"
        for document, metadata in zip(documents, metadatas)
    )
