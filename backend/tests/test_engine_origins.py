"""Rule engine: discounts and restrictions driven by several selected origins (rank + branch + division …)."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.engine.rule_engine import RuleEngine, SessionSnapshot
from app.parsers.schema import CurrencyDef, DiscountRule, ParsedDocument, ParsedOption, ParsedSection


def _o(i, title, cost=0.0, **kw):
    return ParsedOption(id=i, title=title, cost=cost, currency="CP", **kw)


DOC = ParsedDocument(id="d", name="D", currencies=[CurrencyDef(name="CP", starting_budget=1000)], sections=[
    ParsedSection(id="r", title="Ranks", type="origins", options=[_o("sq", "Squaddie", is_free=True), _o("of", "Officer", is_free=True)]),
    ParsedSection(id="b", title="Branch", type="origins", options=[_o("army", "Army", is_free=True), _o("navy", "Navy", is_free=True)]),
    ParsedSection(id="p", title="Perks", type="perks", options=[
        _o("free_sq", "Free for Squaddie", 100, discounts=[DiscountRule(condition="Squaddie", pct_off=1.0, applies_to=["sq"])]),
        _o("half_navy", "Half for Navy", 200, subsection="200 CP Perks", discounts=[DiscountRule(condition="Navy", pct_off=0.5, applies_to=["navy"])]),
        _o("both", "Either", 400, discounts=[DiscountRule(condition="Officer", pct_off=0.5, applies_to=["of"]),
                                               DiscountRule(condition="Army", pct_off=1.0, applies_to=["army"])]),
        _o("nobody", "Names nobody", 100, discounts=[DiscountRule(condition="Ghost", pct_off=1.0)]),
        _o("sq_only", "Squaddies only", 100, restricted_to=["sq"]),
        _o("sq_or_navy", "Squaddie or Navy", 100, restricted_to=["sq", "navy"]),
    ]),
])
E = RuleEngine(DOC)


def snap(*selected, cp=1000.0):
    s = set(selected)
    return SessionSnapshot(session_id="s", character_id="c", doc_id="d", status="in_progress", selected_option_ids=s,
                           currency_available={"CP": cp}, origin_option_ids={x for x in s if x in {"sq", "of", "army", "navy"}})


def test_discount_from_one_of_several_origins():
    assert E.validate_add("free_sq", snap("sq", "army")).effective_cost == 0
    assert E.validate_add("half_navy", snap("sq", "navy")).effective_cost == 100


def test_best_discount_wins_across_origins():
    assert E.validate_add("both", snap("of", "army")).effective_cost == 0          # free (Army) beats 50% (Officer)
    assert E.validate_add("both", snap("of", "navy")).effective_cost == 200


def test_no_matching_origin_no_discount():
    assert E.validate_add("free_sq", snap("of", "army")).effective_cost == 100


def test_rule_that_names_nobody_applies_to_nobody():
    """Regression: an empty applies_to used to mean 'everyone' as soon as any origin was selected."""
    assert E.validate_add("nobody", snap("sq", "army")).effective_cost == 100


def test_legacy_single_origin_field_still_works():
    s = SessionSnapshot(session_id="s", character_id="c", doc_id="d", status="in_progress", selected_option_ids={"sq"},
                        currency_available={"CP": 1000.0}, origin_option_id="sq")
    assert E.validate_add("free_sq", s).effective_cost == 0


def test_restriction_blocks_without_the_origin():
    r = E.validate_add("sq_only", snap("of"))
    assert not r.ok and "only available to: Squaddie" in r.error
    assert E.validate_add("sq_only", snap("sq")).ok


def test_restriction_accepts_any_listed_origin():
    assert E.validate_add("sq_or_navy", snap("navy")).ok
    assert not E.validate_add("sq_or_navy", snap("of", "army")).ok


def test_option_states_show_restriction_and_subsection():
    states = {s["option_id"]: s for s in E.get_option_states(snap("of"))}
    assert states["sq_only"]["req_met"] is False and states["sq_only"]["available"] is False
    assert states["half_navy"]["subsection"] == "200 CP Perks"
    assert states["free_sq"]["effective_cost"] == 100
