"""
Prompt Builder
==============
Assembles grounded prompts for the AI build assistant.

Two prompt types:
  - build_prompt():   "suggest a build" — given retrieved options +
                        character budget/history, propose a build.
  - critique_prompt(): "review my build" — given the character's
                        current selections in an active session,
                        critique synergy, efficiency, and gaps.

Both explicitly instruct the LLM to only reference options that
appear in the provided context, to avoid hallucinated option names.
"""
from __future__ import annotations

from app.rag.retriever import RetrievedChunk


SYSTEM_PREAMBLE = (
    "You are a Jumpchain/CYOA build assistant. You help users build effective, "
    "synergistic characters for their jump documents. You ONLY reference perks, "
    "items, origins, and drawbacks that appear in the CONTEXT section below — "
    "never invent option names, costs, or effects that aren't given to you. "
    "If the context doesn't contain enough information to answer well, say so "
    "plainly rather than guessing. When a RELATIONS section is present, its lines are "
    "rules taken directly from the document (prerequisites, restrictions, conflicts, "
    "discounts): trust them over your own inference and check them before recommending "
    "an option."
)


def build_prompt(
    query: str,
    chunks: list[RetrievedChunk],
    budget_summary: dict | None = None,
    character_name: str = "",
    facts: list[str] | None = None,
) -> tuple[str, str]:
    """
    Build the (system_prompt, user_prompt) pair for a build suggestion.
    """
    context = _format_chunks(chunks)
    budget_text = _format_budget(budget_summary) if budget_summary else "No budget information provided."

    system = SYSTEM_PREAMBLE + (
        "\n\nWhen suggesting a build, structure your answer as: "
        "1) a short rationale for the overall strategy, "
        "2) a list of recommended options with their costs, "
        "3) total cost vs available budget, "
        "4) any notable synergies or risks."
    )

    user = (
        f"Character: {character_name or 'Unnamed Jumper'}\n\n"
        f"Budget:\n{budget_text}\n\n"
        f"{_format_facts(facts)}"
        f"CONTEXT (available options):\n{context}\n\n"
        f"Request: {query}"
    )

    return system, user


def critique_prompt(
    query: str,
    chunks: list[RetrievedChunk],
    selected_options: list[dict],
    budget_summary: dict | None = None,
    facts: list[str] | None = None,
) -> tuple[str, str]:
    """
    Build the (system_prompt, user_prompt) pair for a build critique.

    `selected_options` is a list of dicts with at least 'title' and 'cost'.
    """
    context = _format_chunks(chunks)
    budget_text = _format_budget(budget_summary) if budget_summary else "No budget information provided."
    selections_text = "\n".join(
        f"- {o.get('title', o.get('option_id', '?'))} "
        f"({o.get('cost', '?')} {o.get('currency', '')})"
        for o in selected_options
    ) or "No options selected yet."

    system = SYSTEM_PREAMBLE + (
        "\n\nWhen critiquing a build, structure your answer as: "
        "1) overall assessment, "
        "2) strengths (synergies that work well together), "
        "3) weaknesses or gaps, "
        "4) up to 3 concrete suggestions for improvement, referencing only "
        "options present in CONTEXT."
    )

    user = (
        f"Current selections:\n{selections_text}\n\n"
        f"Budget:\n{budget_text}\n\n"
        f"{_format_facts(facts)}"
        f"CONTEXT (other available options for reference):\n{context}\n\n"
        f"Request: {query or 'Please critique this build.'}"
    )

    return system, user


def _format_facts(facts: list[str] | None) -> str:
    if not facts:
        return ""
    return "RELATIONS (rules from the document):\n" + "\n".join(f"- {f}" for f in facts) + "\n\n"


def _format_chunks(chunks: list[RetrievedChunk]) -> str:
    if not chunks:
        return "(no relevant options found)"
    lines = []
    for c in chunks:
        why = f" (included because: {c.reason})" if c.reason else ""
        lines.append(f"[{c.section_title} / {c.option_title}]{why}\n{c.text}\n")
    return "\n".join(lines)


def _format_budget(budget: dict) -> str:
    lines = []
    for name, info in budget.items():
        available = info.get("available", info) if isinstance(info, dict) else info
        lines.append(f"- {name}: {available} available")
    return "\n".join(lines) if lines else "No currencies tracked."
