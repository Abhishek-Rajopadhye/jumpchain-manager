"""
Rule Engine — Phase 3
=====================
Validates a proposed selection change against the full rule set derived
from a ParsedDocument and the current session state.

Rules enforced (in order):
  1. Session is open (in_progress)
  2. Option exists in the document
  3. Budget: character has enough of the relevant currency
  4. Requirements: all prerequisite option IDs are already selected
  5. Incompatibilities: none of the conflicting options are selected
  6. Quantity cap: option has not exceeded its max purchase count
  7. Drawback cap: total drawback refund does not exceed the document cap (if any)

Each rule returns a RuleResult.  The engine short-circuits on the first
failure so the user gets one clear error message at a time.

Discount resolution (applied before budget check):
  - Origin discount: if the character has chosen an origin whose
    discount_rules apply to this option, reduce cost accordingly.
  - Flat drawback bonus: drawback cost is negated (adds to budget).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

from app.parsers.schema import ParsedDocument, ParsedOption, ParsedSection

logger = logging.getLogger(__name__)


# ── Public data types ──────────────────────────────────────────────────────────

@dataclass
class RuleResult:
    ok: bool
    error: str = ""
    effective_cost: float = 0.0      # cost after discounts
    currency: str = "CP"
    discount_applied: float = 0.0
    stipend_covered: float = 0.0     # part of effective_cost paid from the section's stipend
    global_cost: float = 0.0         # part paid from the main budget


@dataclass
class SessionSnapshot:
    """
    Lightweight view of an in-progress session passed to the engine.
    The API route builds this from the DB before calling validate_*.
    """
    session_id: str
    character_id: str
    doc_id: str
    status: str                              # must be "in_progress"
    selected_option_ids: set[str]            # set of currently selected option IDs
    currency_available: dict[str, float]     # {"CP": 750.0, "WP": 200.0}
    origin_option_id: Optional[str] = None  # the chosen origin option ID, if any (single-origin docs)
    origin_option_ids: set[str] = field(default_factory=set)  # every selected option in an origins section
    # (option_id, cost_paid, currency) for every selection, used to work out stipend usage
    selections: list[tuple[str, float, str]] = field(default_factory=list)


# ── Engine ────────────────────────────────────────────────────────────────────

class RuleEngine:
    """
    Stateless validator.  Instantiate once per request with the loaded
    ParsedDocument; call validate_add / validate_remove for each toggle.
    """

    def __init__(self, doc: ParsedDocument):
        self._doc = doc
        self._option_map: dict[str, ParsedOption]  = {}
        self._section_map: dict[str, ParsedSection] = {}
        self._option_to_section: dict[str, str]   = {}   # option_id → section_id
        self._build_index()
        self._main_currency = doc.currencies[0].name if doc.currencies else "CP"
        # section_id -> (stipend amount, currency): points only spendable on that section's options
        self._stipends: dict[str, tuple[float, str]] = {
            sec.id: (sec.stipend, sec.stipend_currency or self._main_currency)
            for sec in doc.sections if sec.stipend > 0
        }

    def _build_index(self) -> None:
        for section in self._doc.sections:
            self._section_map[section.id] = section
            for opt in section.options:
                self._option_map[opt.id] = opt
                self._option_to_section[opt.id] = section.id

    # ── Public API ────────────────────────────────────────────────────────────

    def validate_add(
        self,
        option_id: str,
        snap: SessionSnapshot,
        quantity: int = 1,
    ) -> RuleResult:
        """Check whether `option_id` can be added to the session."""

        # Rule 0: session open
        if snap.status != "in_progress":
            return RuleResult(ok=False, error="Session is not open.")

        # Rule 1: option exists
        opt = self._option_map.get(option_id)
        if not opt:
            return RuleResult(ok=False, error=f"Option '{option_id}' not found in document.")

        # Rule 2: not already selected (unless quantity allows it)
        if option_id in snap.selected_option_ids:
            if opt.quantity is None or opt.quantity.max <= 1:
                return RuleResult(ok=False, error=f"'{opt.title}' is already selected.")

        # Rule 3: quantity cap
        current_qty = self._count_selected(option_id, snap)
        max_qty = opt.quantity.max if opt.quantity else 1
        if max_qty != -1 and current_qty + quantity > max_qty:
            return RuleResult(
                ok=False,
                error=f"'{opt.title}' can only be taken {max_qty} time(s) "
                      f"(already taken {current_qty})."
            )

        # Rule 4: requirements
        for req_id in opt.requirements:
            if req_id not in snap.selected_option_ids:
                req_opt = self._option_map.get(req_id)
                req_name = req_opt.title if req_opt else req_id
                return RuleResult(
                    ok=False,
                    error=f"'{opt.title}' requires '{req_name}' to be selected first."
                )

        # Rule 4b: restricted to certain origins ("Squaddie Only")
        if not self._restriction_ok(opt, snap):
            names = ", ".join(self._option_map[r].title for r in opt.restricted_to if r in self._option_map)
            return RuleResult(ok=False, error=f"'{opt.title}' is only available to: {names}.")

        # Rule 5: incompatibilities
        for inc_id in opt.incompatibilities:
            if inc_id in snap.selected_option_ids:
                inc_opt = self._option_map.get(inc_id)
                inc_name = inc_opt.title if inc_opt else inc_id
                return RuleResult(
                    ok=False,
                    error=f"'{opt.title}' is incompatible with '{inc_name}'."
                )

        # Rule 6: budget. A section stipend is spent first; only the rest comes from the main budget.
        # (Drawbacks give currency instead of costing it.)
        discount = self._resolve_discount(opt, snap)
        effective_cost = round((opt.cost - discount) * quantity, 4)
        covered, global_cost = 0.0, effective_cost
        if not opt.is_drawback and not opt.is_free:
            covered = round(min(effective_cost, self._stipend_remaining(opt, snap)), 4)
            global_cost = round(effective_cost - covered, 4)
            currency = opt.currency
            available = snap.currency_available.get(currency, 0.0)
            if global_cost > available + 1e-9:
                detail = (f" ({covered:.0f} from the {self._section_map[self._option_to_section[opt.id]].title} stipend, "
                          f"{global_cost:.0f} from the main budget)") if covered else ""
                return RuleResult(
                    ok=False,
                    error=(
                        f"Insufficient {currency}: "
                        f"'{opt.title}' costs {effective_cost:.0f}{detail} "
                        f"but only {available:.0f} is available in the main budget."
                    ),
                )

        return RuleResult(
            ok=True,
            effective_cost=effective_cost,
            currency=opt.currency,
            discount_applied=discount * quantity,
            stipend_covered=covered,
            global_cost=global_cost,
        )

    def validate_remove(
        self,
        option_id: str,
        snap: SessionSnapshot,
    ) -> RuleResult:
        """Check whether `option_id` can be removed from the session."""

        if snap.status != "in_progress":
            return RuleResult(ok=False, error="Session is not open.")

        opt = self._option_map.get(option_id)
        if not opt:
            return RuleResult(ok=False, error=f"Option '{option_id}' not found.")

        if option_id not in snap.selected_option_ids:
            return RuleResult(ok=False, error=f"'{opt.title}' is not currently selected.")

        # Check nothing selected depends on this option
        for other_id in snap.selected_option_ids:
            if other_id == option_id:
                continue
            other = self._option_map.get(other_id)
            if other and option_id in other.requirements:
                return RuleResult(
                    ok=False,
                    error=(
                        f"Cannot remove '{opt.title}': "
                        f"'{other.title}' depends on it."
                    ),
                )

        cost = opt.cost if not opt.is_drawback else -opt.cost
        return RuleResult(
            ok=True,
            effective_cost=cost,
            currency=opt.currency,
        )

    def get_budget_summary(self, snap: SessionSnapshot) -> dict:
        """
        Return a summary of all currency budgets with spent/available
        broken down, useful for the frontend budget display.
        """
        result = {}
        for cur_def in self._doc.currencies:
            name = cur_def.name
            available = snap.currency_available.get(name, 0.0)
            result[name] = {
                "name": name,
                "starting_budget": cur_def.starting_budget,
                "available": available,
                "type": cur_def.type,
            }
        return result

    def get_stipends(self, snap: SessionSnapshot) -> list[dict]:
        """Per-section stipend pools and how much of each is used."""
        out = []
        for sid, (amount, cur) in self._stipends.items():
            spent = self._stipend_spent(sid, cur, snap.selections)
            out.append({
                "section_id": sid, "section_title": self._section_map[sid].title, "currency": cur,
                "amount": amount, "used": round(min(spent, amount), 4),
                "remaining": round(max(amount - spent, 0.0), 4), "overflow": round(max(spent - amount, 0.0), 4),
            })
        return out

    def stipend_credit(self, selections: list[tuple[str, float, str]]) -> dict[str, float]:
        """
        Points of stipend currently in use, per currency: for each section min(stipend, spent there).
        The main budget pays only for the remainder, so this is what the wallet gets credited back.
        Derived from the selections alone, so it stays right whatever order things were bought or removed in.
        """
        credit: dict[str, float] = {}
        for sid, (amount, cur) in self._stipends.items():
            covered = min(amount, self._stipend_spent(sid, cur, selections))
            if covered:
                credit[cur] = round(credit.get(cur, 0.0) + covered, 4)
        return credit

    def get_option_states(self, snap: SessionSnapshot) -> list[dict]:
        """
        For every option in the document, return its current state: selected, affordable, locked
        (and why), its description, and a structured explanation of its price. The frontend renders
        the whole option list from this in one pass.
        """
        paid: dict[str, float] = {}
        for oid, cost, _ in snap.selections:
            paid[oid] = round(paid.get(oid, 0.0) + cost, 4)
        sel = snap.selected_option_ids

        states = []
        for section in self._doc.sections:
            for opt in section.options:
                selected = opt.id in sel
                discount, applied, potential = self._discount_info(opt, snap)
                effective_cost = round(opt.cost - discount, 4)
                pays = not (opt.is_free or opt.is_drawback)

                stipend_left = self._stipend_remaining(opt, snap) if pays else 0.0
                covered = round(min(effective_cost, stipend_left), 4) if pays else 0.0
                global_cost = round(effective_cost - covered, 4) if pays else 0.0
                available = snap.currency_available.get(opt.currency, 0.0)
                affordable = (not pays) or selected or global_cost <= available + 1e-9

                unmet = [r for r in opt.requirements if r not in sel]
                restriction_ok = self._restriction_ok(opt, snap)
                req_met = not unmet and restriction_ok
                conflicts = [i for i in opt.incompatibilities if i in sel]
                incompat_clear = not conflicts

                reason = ""
                if not selected:
                    if unmet:
                        reason = "Requires " + ", ".join(self._title(i) for i in unmet)
                    elif not restriction_ok:
                        reason = "Only available to: " + ", ".join(self._title(i) for i in opt.restricted_to if i in self._option_map)
                    elif conflicts:
                        reason = "Incompatible with " + ", ".join(self._title(i) for i in conflicts)
                    elif not affordable:
                        reason = f"Not enough {opt.currency}: needs {global_cost:g} from the main budget ({available:g} left)"

                sid = section.id
                funding = None
                if pays and not selected and sid in self._stipends and self._stipends[sid][1] == opt.currency and effective_cost > 0:
                    funding = {"pool": section.title, "stipend_remaining": stipend_left,
                               "stipend_covered": covered, "main": global_cost}

                states.append({
                    "option_id":      opt.id,
                    "section_id":     sid,
                    "title":          opt.title,
                    "subsection":     opt.subsection,
                    "description":    opt.description,
                    "annotation":     opt.annotation,
                    "cost_note":      opt.cost_note,
                    "tags":           opt.tags,
                    "cost":           opt.cost,
                    "effective_cost": effective_cost,
                    "currency":       opt.currency,
                    "discount":       discount,
                    "is_free":        opt.is_free,
                    "is_drawback":    opt.is_drawback,
                    "selected":       selected,
                    "affordable":     affordable,
                    "req_met":        req_met,
                    "incompat_clear": incompat_clear,
                    "available":      req_met and incompat_clear,
                    "lock_reason":    reason,
                    "cost_info": {
                        "list_price": opt.cost,
                        "effective_cost": effective_cost,
                        "paid": paid.get(opt.id) if selected else None,
                        "discounts": applied,
                        "potential_discounts": [] if selected else potential,
                        "funding": funding,
                    },
                })
        return states

    # ── Private helpers ───────────────────────────────────────────────────────

    # ── Public lookups (routes must not reach into the private maps) ─────────

    def get_option(self, option_id: str):
        """The ParsedOption with this id, or None."""
        return self._option_map.get(option_id)

    def get_section(self, section_id: str):
        return self._section_map.get(section_id)

    def section_of(self, option_id: str):
        """The ParsedSection an option sits in, or None."""
        return self._section_map.get(self._option_to_section.get(option_id) or "")

    def option_title(self, option_id: str) -> str:
        """The option's title, or its id when it is unknown."""
        opt = self._option_map.get(option_id)
        return opt.title if opt else option_id

    _title = option_title                               # internal alias used by get_option_states

    def restriction_met(self, opt: ParsedOption, snap: SessionSnapshot) -> bool:
        """Is the option's 'only for X' restriction satisfied by what is selected? (True when it has none.)"""
        return self._restriction_ok(opt, snap)

    def _restriction_ok(self, opt: ParsedOption, snap: SessionSnapshot) -> bool:
        """An option with restricted_to needs at least one of those options selected."""
        valid = [r for r in opt.restricted_to if r in self._option_map]
        return not valid or any(r in snap.selected_option_ids for r in valid)

    def _stipend_spent(self, section_id: str, currency: str, selections: list[tuple[str, float, str]]) -> float:
        return round(sum(
            cost for oid, cost, cur in selections
            if cost > 0 and cur == currency and self._option_to_section.get(oid) == section_id
        ), 4)

    def _stipend_remaining(self, opt: ParsedOption, snap: SessionSnapshot) -> float:
        sid = self._option_to_section.get(opt.id)
        if sid not in self._stipends:
            return 0.0
        amount, cur = self._stipends[sid]
        if cur != opt.currency:
            return 0.0
        return max(round(amount - self._stipend_spent(sid, cur, snap.selections), 4), 0.0)

    @staticmethod
    def _rule_label(rule, opt: ParsedOption) -> str:
        if rule.pct_off >= 1 and not rule.flat_off:
            return "Free"
        parts = []
        if rule.pct_off:
            parts.append(f"{round(rule.pct_off * 100):g}% off")
        if rule.flat_off:
            parts.append(f"{rule.flat_off:g} {opt.currency} off")
        return " + ".join(parts) or "Discount"

    def _discount_info(self, opt: ParsedOption, snap: SessionSnapshot) -> tuple[float, list[dict], list[dict]]:
        """
        Returns (discount applied, matching rules, rules that would apply if you picked something else).

        A rule applies when one of the options it names (rule.applies_to) is selected. Rules written by
        hand with only a `condition` still match by name against selected origins. A rule that names
        nothing applies to nobody. Only the best matching discount is used; they don't stack.
        """
        origins = set(snap.origin_option_ids)
        if snap.origin_option_id:
            origins.add(snap.origin_option_id)
        selected = snap.selected_option_ids | origins

        matched: list[dict] = []
        potential: list[dict] = []
        for rule in opt.discounts:
            amount = round(min(rule.flat_off + opt.cost * rule.pct_off, opt.cost), 4)
            label = self._rule_label(rule, opt)
            if rule.applies_to:
                hits = [i for i in rule.applies_to if i in selected]
                names = [self._option_map[i].title for i in rule.applies_to if i in self._option_map]
            else:
                hits = [oid for oid in origins
                        if (o := self._option_map.get(oid)) and rule.condition.lower() in o.title.lower()]
                names = [rule.condition]
            if hits:
                matched.append({"label": label, "amount": amount,
                                "via": [self._option_map[i].title for i in hits if i in self._option_map]})
            else:
                potential.append({"label": label, "amount": amount,
                                  "requires_any": names[:6], "more": max(len(names) - 6, 0)})
        best = max(matched, key=lambda d: d["amount"], default=None)
        for m in matched:
            m["applied"] = m is best
        return (best["amount"] if best else 0.0), matched, potential

    def _resolve_discount(self, opt: ParsedOption, snap: SessionSnapshot) -> float:
        return self._discount_info(opt, snap)[0]

    def _count_selected(self, option_id: str, snap: SessionSnapshot) -> int:
        """How many times is this option currently selected (for quantity cap)."""
        # Simple: either 0 or 1 in current impl; multi-select tracked separately
        return 1 if option_id in snap.selected_option_ids else 0
