"""
VectorStore
===========
Thin wrapper around ChromaDB for the RAG pipeline.

Design choices:
  - One Chroma collection per document ("doc_<doc_id>"), so deleting
    or re-embedding a document is a single collection drop, not a
    filtered delete across a shared collection.
  - All Chroma calls are wrapped; failures raise RuntimeError with a
    clear message rather than leaking Chroma's internal exceptions.
  - The client is created lazily and cached at module level.
"""
from __future__ import annotations

import logging
from typing import Optional

from app.core.config import settings

logger = logging.getLogger(__name__)

_chroma_client = None


def _get_client():
    global _chroma_client
    if _chroma_client is None:
        import chromadb
        from urllib.parse import urlparse

        parsed = urlparse(settings.chroma_url)
        host = parsed.hostname or "localhost"
        port = parsed.port or 8000
        _chroma_client = chromadb.HttpClient(host=host, port=port)
    return _chroma_client


def _collection_name(doc_id: str) -> str:
    # Chroma collection names must be 3-63 chars, alnum/underscore/hyphen
    return f"doc_{doc_id}"


class VectorStore:
    """RAG vector store operations, scoped to one document's collection."""

    def __init__(self, doc_id: str):
        self.doc_id = doc_id
        self.collection_name = _collection_name(doc_id)

    def upsert(self, ids: list[str], embeddings: list[list[float]], documents: list[str], metadatas: list[dict]) -> int:
        """
        Insert or update vectors in this document's collection.

        Returns:
            Number of vectors upserted.
        """
        try:
            client = _get_client()
            collection = client.get_or_create_collection(self.collection_name)
            collection.upsert(
                ids=ids,
                embeddings=embeddings,
                documents=documents,
                metadatas=metadatas,
            )
            return len(ids)
        except Exception as exc:
            raise RuntimeError(f"ChromaDB upsert failed for doc '{self.doc_id}': {exc}") from exc

    def query(self, query_embedding: list[float], top_k: int = 5, where: Optional[dict] = None) -> list[dict]:
        """
        Query the nearest `top_k` chunks to the given embedding.

        Returns:
            List of dicts: {id, text, metadata, distance}
        """
        try:
            client = _get_client()
            collection = client.get_or_create_collection(self.collection_name)
            result = collection.query(
                query_embeddings=[query_embedding],
                n_results=top_k,
                where=where,
            )
            hits = []
            ids        = result.get("ids", [[]])[0]
            docs       = result.get("documents", [[]])[0]
            metas      = result.get("metadatas", [[]])[0]
            distances  = result.get("distances", [[]])[0]
            for i in range(len(ids)):
                hits.append({
                    "id": ids[i],
                    "text": docs[i],
                    "metadata": metas[i],
                    "distance": distances[i],
                })
            return hits
        except Exception as exc:
            raise RuntimeError(f"ChromaDB query failed for doc '{self.doc_id}': {exc}") from exc

    def reset(self, embedded_with: str = "") -> None:
        """
        Empty this document's collection and record which embedding plugin will fill it. Called before every
        (re-)embedding: upserting alone would leave the options of an earlier parse behind, and vectors from
        two different embedding models cannot be mixed (different dimensions, meaningless distances).
        """
        try:
            client = _get_client()
            try:
                client.delete_collection(self.collection_name)
            except Exception:                                   # noqa: BLE001 - nothing to delete the first time
                pass
            client.get_or_create_collection(self.collection_name, metadata={"embedded_with": embedded_with})
        except Exception as exc:
            raise RuntimeError(f"ChromaDB reset failed for doc '{self.doc_id}': {exc}") from exc

    def embedded_with(self) -> str:
        """The embedding plugin the collection was built with ('' if unknown, e.g. built before this was recorded)."""
        try:
            md = _get_client().get_or_create_collection(self.collection_name).metadata or {}
            return str(md.get("embedded_with", ""))
        except Exception:                                       # noqa: BLE001
            return ""

    def delete_collection(self) -> None:
        try:
            client = _get_client()
            client.delete_collection(self.collection_name)
        except Exception as exc:
            logger.warning("Could not delete collection '%s': %s", self.collection_name, exc)

    def try_count(self) -> int:
        """Like count(), but raises RuntimeError when the store cannot be reached (so callers can tell 'empty' from 'down')."""
        try:
            return _get_client().get_or_create_collection(self.collection_name).count()
        except Exception as exc:
            raise RuntimeError(f"ChromaDB unreachable: {exc}") from exc

    def count(self) -> int:
        try:
            client = _get_client()
            collection = client.get_or_create_collection(self.collection_name)
            return collection.count()
        except Exception as exc:
            logger.warning("Could not count collection '%s': %s", self.collection_name, exc)
            return 0
