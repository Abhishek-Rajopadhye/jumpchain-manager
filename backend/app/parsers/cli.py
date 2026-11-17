"""
Try the parsing pipeline on a PDF without Docker, Celery or the UI.

    python -m app.parsers.cli my_jump.pdf                       # layout/auto, prints a summary
    python -m app.parsers.cli my_jump.pdf --list perks          # also list the options of matching sections
    python -m app.parsers.cli my_jump.pdf --structurer llm --llm ollama --out parsed.json
    python -m app.parsers.cli scan.pdf --parser tesseract --structurer llm --llm claude

Exit code is 1 if no options were found.
"""
from __future__ import annotations

import argparse
import sys
import time

from app.parsers.base import get_parser
from app.parsers.structuring.pipeline import STRUCTURERS, structure_document


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf")
    ap.add_argument("--parser", default="pymupdf", help="pymupdf (default) or tesseract")
    ap.add_argument("--structurer", default="auto", choices=STRUCTURERS)
    ap.add_argument("--llm", default=None, help="LLM plugin for --structurer llm (default: LLM_PLUGIN from .env)")
    ap.add_argument("--out", help="write the ParsedDocument JSON here")
    ap.add_argument("--list", metavar="TEXT", help="list options of sections whose title/type contains TEXT ('all' for everything)")
    args = ap.parse_args(argv)

    t0 = time.time()
    raw = get_parser(args.parser).parse(args.pdf)
    t1 = time.time()
    doc = structure_document(raw, "cli", args.pdf.rsplit("/", 1)[-1].rsplit(".", 1)[0], "jumpchain",
                             args.parser, structurer=args.structurer, llm_plugin=args.llm)
    t2 = time.time()

    print(f"{doc.name}: {doc.raw_page_count} pages | extract {t1 - t0:.1f}s | structure {t2 - t1:.1f}s | {doc.parser_used}")
    print("budget:", ", ".join(f"{c.starting_budget:g} {c.name}" for c in doc.currencies))
    print(f"{doc.n_options()} options in {sum(1 for s in doc.sections if s.options)} sections\n")
    for s in doc.sections:
        if not s.options:
            continue
        subs: dict[str, int] = {}
        for o in s.options:
            subs[o.subsection] = subs.get(o.subsection, 0) + 1
        detail = " | ".join(f"{k or '-'}: {v}" for k, v in list(subs.items())[:6]) + (" …" if len(subs) > 6 else "")
        print(f"  {s.title:<22} [{s.type:<10}] {len(s.options):>3}   {detail}")
        if args.list and (args.list == "all" or args.list.lower() in (s.title + " " + s.type).lower()):
            for o in s.options:
                price = "free" if o.is_free else f"{'+' if o.is_drawback else ''}{o.cost:g} {o.currency}"
                extra = f"  [{o.annotation}]" if o.annotation else ""
                print(f"       - {o.title}  ({price}){extra}")
    if doc.parse_warnings:
        print("\nwarnings:")
        for w in doc.parse_warnings:
            print("  -", w)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(doc.model_dump_json(indent=2))
        print(f"\nwrote {args.out}")
    return 0 if doc.n_options() else 1


if __name__ == "__main__":
    sys.exit(main())
