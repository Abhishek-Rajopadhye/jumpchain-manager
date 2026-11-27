"""
Chunker
=======
Converts a ParsedDocument's options into discrete text chunks suitable
for embedding and vector search.

Chunking strategy: one chunk per option (not per-paragraph). Each
option is already a self-contained semantic unit (a perk, item, or
drawback), so chunking finer would fragment meaning; chunking coarser
(per-section) would dilute relevance for specific queries.

Each chunk's text includes the section context so the embedding
captures category as well as content (e.g. "Section: Perks. ...").
"""
from __future__ import annotations

from dataclasses import dataclass

from app.parsers.schema import ParsedDocument, ParsedOption, ParsedSection


@dataclass
class Chunk:
    chunk_id: str          # f"{doc_id}::{option_id}"
    text: str              # the text to embed
    metadata: dict         # stored alongside the vector for filtering/display


def option_text(doc_name: str, section: ParsedSection, opt: ParsedOption) -> str:
    """The text of one option as it is embedded and as it is shown to the LLM."""
    parts = [
        f"Document: {doc_name}",
        f"Section: {section.title} ({section.type})",
        f"Option: {opt.title}",
    ]
    if opt.is_free:
        parts.append("Cost: Free")
    elif opt.is_drawback:
        parts.append(f"Drawback granting +{opt.cost} {opt.currency}")
    else:
        parts.append(f"Cost: {opt.cost} {opt.currency}")
    if opt.description:
        parts.append(f"Description: {opt.description}")
    if opt.requirements:
        parts.append(f"Requires: {', '.join(opt.requirements)}")
    if opt.incompatibilities:
        parts.append(f"Incompatible with: {', '.join(opt.incompatibilities)}")
    return "\n".join(parts)


def option_metadata(doc: ParsedDocument, section: ParsedSection, opt: ParsedOption) -> dict:
    return {
        "doc_id": doc.id, "doc_name": doc.name, "section_id": section.id, "section_title": section.title,
        "section_type": section.type, "option_id": opt.id, "option_title": opt.title, "cost": opt.cost,
        "currency": opt.currency, "is_free": opt.is_free, "is_drawback": opt.is_drawback,
    }


def chunk_document(doc: ParsedDocument) -> list[Chunk]:
    """
    Build one Chunk per option in the document.

    Returns:
        List of Chunk, ready to pass to VectorStore.upsert().
    """
    return [
        Chunk(chunk_id=f"{doc.id}::{opt.id}", text=option_text(doc.name, section, opt), metadata=option_metadata(doc, section, opt))
        for section in doc.sections for opt in section.options
    ]
