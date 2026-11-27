"""
Vision structurer
=================
For documents that are pictures: image-only PDFs, or photos/screenshots of a CYOA. There is no text to
extract and OCR cannot read the big stylised type these documents are made of, so a vision-capable
model reads each page image and returns the options it sees.

  1. Each page becomes an image (the original embedded image when the page is one, else a render).
  2. A vision model (Gemini / Claude / Ollama vision model) returns JSON per page: the options with their
     prices, discounts and restrictions, plus any stated budget and rule text.
  3. Entries go through the same assemble() step as every other structurer (tier costs, deterministic
     IDs, name -> ID resolution), so discounts, requirements and stipends work the same way.

Because the model transcribes text itself, descriptions here come from the model, unlike the `llm` structurer
which copies them from the source. The prompt asks for a verbatim transcription, but check a few against the
page. Pages are processed one at a time, carrying the current section forward.
"""
from __future__ import annotations

import io
import logging
from typing import Iterator, Optional

import fitz
from PIL import Image
from pydantic import BaseModel

from app.parsers.schema import ParsedDocument, RawDocument
from app.parsers.structuring.assemble import assemble
from app.parsers.structuring.entries import Entry
from app.parsers.structuring.llm_structurer import LLMEntry, extract_json
from app.parsers.textutil import collapse_ws
from app.llm.base import ImagePart

logger = logging.getLogger(__name__)

MAX_SIDE = 2200          # longest side sent to the model, in pixels
MAX_ATTEMPTS = 3
MAX_TOKENS = 8000

SYSTEM_PROMPT = """You read ONE page of a Jumpchain / CYOA (choose-your-own-adventure) document from an image and return its selectable options as JSON.

Return ONLY a JSON object (no prose, no code fences):
{"budget": {"amount": 1000, "currency": "CP"} or null,
 "notes":  [{"section": "...", "text": "..."}],
 "entries": [ ... ]}

ENTRIES: one per selectable thing (a perk, skill, origin/identity, region, item, vehicle, companion option, body type, stat level, drawback/flaw, ...). Fields:
  "section"       the section it belongs to, taken from the heading (e.g. "Skills & Abilities"; drop words like "Section Four"). Use CONTEXT if the page continues a section.
  "subsection"    a sub-heading it sits under (e.g. "100 CP Perks", "Utilities"), or ""
  "title"         its name, in normal capitalisation (convert ALL CAPS to Title Case). No price in it.
  "description"   the text printed for it, transcribed faithfully. Do not paraphrase, summarise or add anything. "" if it has none.
  "cost"          points it costs, a positive number; null if it states no price of its own (a sub-heading like "100 CP Perks" may set it)
  "currency"      "CP" unless another currency is printed
  "is_free"       true only if it is free for everyone ("FREE")
  "is_drawback"   true if taking it GIVES points (flaws, drawbacks: printed like "+100CP")
  "free_for"      names of identities/origins/ranks it is free for  ("FREE: SMALL TOWN" -> ["Small Town"]; "free for Moneybags")
  "discount_for"  names that get a discount ("DISCOUNT: DROP IN" -> ["Drop In"]; "50% off for Moneybags")
  "undiscounted"  true if it says it is never discounted
  "restricted_to" names it is limited to
  "requirements"  names of other options it requires ("Requires Portal" -> ["Portal"])
  "incompatibilities"  names it cannot be combined with
  "max_quantity"  how many times it can be bought ("CAN BE BOUGHT TWICE" -> 2, "ONCE" -> 1), else null
  "cost_note"     any pricing wording that does not fit the fields above ("free if rolled", "400K free for Moneybags"), else ""

PRICE NOTATION. "100CP", "100 cp" and "- 10cp" printed next to an option all mean it COSTS that many points: use a positive number. "+100CP" on a flaw means it GIVES 100 (is_drawback true, cost 100).
"CAN BE BOUGHT TWICE. 100CP EACH" -> cost 100, max_quantity 2.

SPECIAL LAYOUTS
  * A table of levels (e.g. Strength 1-4) where every level costs the same and needs the ones before it: one entry per level, titled "<Name> <level>" (e.g. "Strength 2"), subsection "<Name>", cost = the per-level price, requirements = ["<Name> <level-1>"] for level 2 and up.
  * "Roll 1d8 to determine X, or pay 100CP to choose": each outcome is an entry with cost 100 (the price of choosing it) and cost_note "free if rolled".
  * A free sample row such as "All builds are free" means each of those entries has is_free true.

BUDGET. If the page states how many points the player has ("You get 1000 choice points", "operating budget of 600 CP", "+100cp" for a supplement), set budget {amount, currency}. Otherwise null.
NOTES. Do NOT make entries from introductions, story text, instructions, or end-of-jump choices (like "go home / stay / move on"). Put only RULE sentences into notes, copied verbatim and short: budgets, stipends ("You get a 400 CP stipend to spend in this section"), discount rules ("Discounts are 50% off"), limits ("You can take up to two flaws"), "choose one". Skip pure story text.

If the page has no options (a cover, an intro), return {"budget": null, "notes": [], "entries": []}. Output ONLY the JSON."""


# ── response schema (lenient) ─────────────────────────────────────────────────

class _Budget(BaseModel):
    amount: Optional[float] = None
    currency: Optional[str] = None


class _Note(BaseModel):
    section: str = ""
    text: str = ""


class VisionPage(BaseModel):
    budget: Optional[_Budget] = None
    notes: list[_Note] = []
    entries: list[LLMEntry] = []


def _num(v) -> Optional[float]:
    if v in (None, "", "null"):
        return None
    try:
        return abs(float(str(v).replace(",", "").strip().lstrip("+")))
    except ValueError:
        return None


def parse_vision_reply(reply: str) -> VisionPage:
    data = extract_json(reply)
    if isinstance(data, list):
        data = {"entries": data}
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object with an 'entries' list")

    budget = None
    b = data.get("budget")
    if isinstance(b, dict) and _num(b.get("amount")):
        budget = _Budget(amount=_num(b.get("amount")), currency=(str(b.get("currency") or "CP").strip().upper() or "CP"))

    notes = []
    for n in data.get("notes") or []:
        if isinstance(n, dict) and str(n.get("text") or "").strip():
            notes.append(_Note(section=str(n.get("section") or "").strip(), text=str(n["text"]).strip()))

    entries, problems = [], []
    raw_entries = data.get("entries") or []
    if not isinstance(raw_entries, list):
        raise ValueError("'entries' must be a list")
    for i, item in enumerate(raw_entries):
        try:
            e = LLMEntry.model_validate(item)
            if e.title.strip():
                entries.append(e)
        except Exception as exc:                       # one malformed entry must not lose the page
            problems.append(f"entry {i}: {str(exc)[:80]}")
    if raw_entries and not entries:
        raise ValueError("no valid entries; " + "; ".join(problems[:3]))
    return VisionPage(budget=budget, notes=notes, entries=entries)


# ── page images ───────────────────────────────────────────────────────────────

def _fit(data: bytes, max_side: int) -> ImagePart:
    img = Image.open(io.BytesIO(data)).convert("RGB")
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return ImagePart(buf.getvalue(), "image/jpeg")


def page_images(raw: RawDocument, max_side: int = MAX_SIDE) -> Iterator[tuple[int, ImagePart]]:
    """Yield (page number, image) for every page: the page's own image if it is one, else a render."""
    if raw.source_path:
        doc = fitz.open(raw.source_path)
        try:
            for i, page in enumerate(doc):
                yield i + 1, _one_page(doc, page, max_side)
        finally:
            doc.close()
        return
    for page in raw.pages:                               # no file on disk: use the images the parser extracted
        if page.images:
            biggest = max(page.images, key=lambda im: len(im.data))
            yield page.page_number, _fit(biggest.data, max_side)


def _one_page(doc: "fitz.Document", page: "fitz.Page", max_side: int) -> ImagePart:
    imgs = page.get_images(full=True)
    if len(imgs) == 1:
        rects = page.get_image_rects(imgs[0][0])
        if rects and rects[0].width * rects[0].height >= 0.9 * page.rect.width * page.rect.height:
            info = doc.extract_image(imgs[0][0])           # the original bytes: no re-render, no loss
            if max(info["width"], info["height"]) <= max_side and info["ext"] in ("jpeg", "jpg", "png"):
                return ImagePart(info["image"], "image/jpeg" if info["ext"] in ("jpeg", "jpg") else "image/png")
            return _fit(info["image"], max_side)
    zoom = max_side / max(page.rect.width, page.rect.height)
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    return ImagePart(pix.tobytes("jpeg", jpg_quality=90), "image/jpeg")


# ── main entry point ──────────────────────────────────────────────────────────

def structure_with_vision(
    raw: RawDocument,
    doc_id: str,
    doc_name: str,
    doc_type: str,
    parser_used: str,
    llm_plugin: Optional[str] = None,
    llm=None,
) -> ParsedDocument:
    from app.core.config import settings
    from app.llm.base import get_llm

    plugin = llm_plugin or settings.llm_plugin
    llm = llm or get_llm(plugin)
    if not llm.supports_vision():
        raise ValueError(f"The '{plugin}' provider cannot read images. Use gemini, claude, or an Ollama vision model.")

    pages = list(page_images(raw))
    if not pages:
        raise ValueError("No page images could be read from this document.")

    entries: list[Entry] = []
    notes: dict[str, list[str]] = {}
    order: list[str] = []
    warnings: list[str] = []
    budgets: list[tuple[float, str]] = []
    section, sub = "", ""

    def see(name: str) -> None:
        if name and name not in order:
            order.append(name)

    for n, (page_no, image) in enumerate(pages, 1):
        seen = ", ".join(f'"{s}"' for s in order) or "none yet"
        user = (f'PAGE {n} of {len(pages)}.\nCONTEXT: the previous page ended in section "{section}", sub-section "{sub}". '
                f"Sections seen so far: {seen}.\nRead the page image and return the JSON.")
        result: VisionPage | None = None
        last_err = ""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            prompt = user if not last_err else user + f"\n\nYour previous reply could not be used ({last_err}). Reply with ONLY the JSON object."
            try:
                reply = llm.chat_with_images(SYSTEM_PROMPT, prompt, [image], max_tokens=MAX_TOKENS, json_output=True)
                result = parse_vision_reply(reply)
                break
            except RuntimeError as exc:                   # connection / auth / quota: retrying cannot help
                raise RuntimeError(f"Vision request failed on page {page_no}/{len(pages)}: {exc}") from exc
            except ValueError as exc:
                last_err = str(exc)[:200]
                logger.warning("Vision page %d attempt %d unusable: %s", page_no, attempt, last_err)
        if result is None:
            warnings.append(f"Page {page_no} was skipped: the model's reply was unusable ({last_err}).")
            continue

        if result.budget and result.budget.amount:
            budgets.append((result.budget.amount, result.budget.currency or "CP"))
        for note in result.notes:
            key = note.section or section or "Front Matter"
            see(key)
            notes.setdefault(key, []).append(collapse_ws(note.text))
        for le in result.entries:
            sec = le.section.strip() or section or "Front Matter"
            sb = le.subsection.strip() if (le.section.strip() or le.subsection.strip()) else sub
            entries.append(Entry(
                section=sec, subsection=sb, title=collapse_ws(le.title).rstrip(":"), description=le.description.strip(),
                cost=le.cost, currency=le.currency, is_free=le.is_free, is_drawback=le.is_drawback,
                free_for=le.free_for, discount_for=le.discount_for, undiscounted=le.undiscounted,
                restricted_to=le.restricted_to, requirements=le.requirements, incompatibilities=le.incompatibilities,
                max_quantity=le.max_quantity, cost_note=le.cost_note,
            ))
            see(sec)
            section, sub = sec, sb

    hint = None
    if budgets:
        hint = max(budgets, key=lambda b: b[0])
        if len({b for b in budgets}) > 1:
            warnings.append("Several budgets were read from the pages ("
                            + ", ".join(f"{a:g} {c}" for a, c in dict.fromkeys(budgets)) + f"); using the largest ({hint[0]:g} {hint[1]}).")
    warnings.insert(0, f"Read {len(pages)} page image(s) with {plugin}: {len(entries)} option(s). Descriptions are transcribed by the model, so spot-check a few against the page.")
    return assemble(entries, notes, order, doc_id=doc_id, doc_name=doc_name, doc_type=doc_type,
                    parser_used=f"{parser_used}+vision", structurer_used=f"vision:{plugin}",
                    full_text="", page_count=raw.metadata.page_count, warnings=warnings, budget_hint=hint)
