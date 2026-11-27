"""
Jumpchain / CYOA — Parsed Document Schema
==========================================
These Pydantic models represent every artefact produced by the parsing
pipeline and stored in /storage/docs/{doc_id}.json.

They are INTENTIONALLY read-only data containers — no business logic.
"""
from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field


# ─── Raw extraction (output of parser plugins) ───────────────────────────────

class RawImage(BaseModel):
    """An image extracted from a PDF page."""
    data: bytes = Field(..., description="Raw PNG bytes")
    bbox: tuple[float, float, float, float] = Field(
        ..., description="(x0, y0, x1, y1) in page points"
    )
    page_number: int


class RawPage(BaseModel):
    raw_text: str
    page_number: int
    images: list[RawImage] = []
    # Layout-aware text from parsers that can see fonts (PyMuPDF). One paragraph per entry,
    # separated by blank lines:  "% " doc title, "# " section heading, "## " sub-heading,
    # **bold** runs (option titles).  Empty for parsers without layout info (e.g. OCR).
    marked_text: str = ""


class RawDocumentMeta(BaseModel):
    title: str = ""
    page_count: int = 0
    has_text: bool = False
    has_images: bool = False


class RawDocument(BaseModel):
    """Output of BaseParser.parse() — unstructured, per-page content."""
    pages: list[RawPage]
    metadata: RawDocumentMeta
    source_path: str = ""      # the file that was parsed, so later stages (vision) can re-read the page images


# ─── Structured document (output of the structuring pipeline) ─────────────────

class CurrencyDef(BaseModel):
    name: str                              # e.g. "CP", "JP", "Warehouse Points"
    starting_budget: float = 1000.0
    type: str = "standard"                 # standard | persistent | drawback


class DiscountRule(BaseModel):
    condition: str                         # Human-readable condition text
    pct_off: float = 0.0                   # 0.5 = 50% off
    flat_off: float = 0.0                  # absolute points off
    applies_to: list[str] = []             # option IDs this discount targets; [] = all in section


class UpgradeDef(BaseModel):
    id: str
    title: str
    extra_cost: float = 0.0
    requirements: list[str] = []          # option IDs


class QuantityRule(BaseModel):
    min: int = 1
    max: int = 1                           # -1 = unlimited


class ParsedOption(BaseModel):
    id: str
    title: str
    description: str = ""
    cost: float = 0.0
    currency: str = "CP"
    is_free: bool = False
    is_drawback: bool = False
    discounts: list[DiscountRule] = []
    requirements: list[str] = []          # option IDs that must be selected first
    incompatibilities: list[str] = []     # option IDs that cannot coexist
    upgrades: list[UpgradeDef] = []
    image_paths: list[str] = []           # relative paths under /storage/images/{doc_id}/
    quantity: Optional[QuantityRule] = None
    subsection: str = ""                  # heading the option sits under, e.g. "100 CP Perks"
    annotation: str = ""                  # raw parenthetical from the title, e.g. "Free Squaddie"
    cost_note: str = ""                   # cost wording that doesn't fit one number, e.g. "Free first, then 50 CP"
    tags: list[str] = []                  # e.g. ["alternate"]
    restricted_to: list[str] = []         # option IDs (origins) of which at least one must be selected
    raw_text: str = ""                    # original text chunk, for debugging / RAG


class ParsedSection(BaseModel):
    id: str
    title: str
    type: str = "general"                 # origins | perks | items | companions | drawbacks | general
    options: list[ParsedOption] = []
    section_notes: str = ""
    # Points that may only be spent on this section's options. Spent before the main budget;
    # once used up, purchases fall back to the main budget.
    stipend: float = 0.0
    stipend_currency: str = ""            # "" = the document's main currency


class ParsedDocument(BaseModel):
    """
    Final output written to /storage/docs/{doc_id}.json.
    This is what every downstream consumer (API, Rule Engine, RAG) reads.
    """
    id: str
    name: str
    doc_type: str = "jumpchain"           # jumpchain | cyoa | persistent
    parser_used: str = ""
    structurer_used: str = ""             # layout | heuristic | llm:<plugin>
    currencies: list[CurrencyDef] = []
    sections: list[ParsedSection] = []
    raw_page_count: int = 0
    parse_warnings: list[str] = []        # non-fatal issues found during parsing

    def n_options(self) -> int:
        return sum(len(s.options) for s in self.sections)
