"""Knowledge graph: building from a parsed document, traversals, findings, facts and document isolation."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from app.kg.builder import GraphBuilder, section_node_id
from app.kg.facts import build_state_facts, option_facts, section_facts
from app.kg.schema import EdgeType
from app.parsers.schema import CurrencyDef, DiscountRule, ParsedDocument, ParsedOption, ParsedSection


def o(i, title, cost=100, **kw):
    return ParsedOption(id=i, title=title, cost=cost, currency="CP", **kw)


def make_doc(doc_id="g1", prefix=""):
    p = prefix
    return ParsedDocument(id=doc_id, name=doc_id, currencies=[CurrencyDef(name="CP", starting_budget=1000)], sections=[
        ParsedSection(id="ranks", title="Ranks", type="origins", options=[o(p+"sq", "Squaddie", 0, is_free=True), o(p+"off", "Officer", 0, is_free=True)]),
        ParsedSection(id="perks", title="Perks", type="perks", options=[
            o(p+"a", "Quick Study", 100, description="You learn fast."),
            o(p+"b", "Command Voice", 200, requirements=[p+"a"], description="Builds on Quick Study. People listen."),
            o(p+"c", "Battle Tactics", 400, requirements=[p+"b"]),
            o(p+"d", "Slow Burner", 100, incompatibilities=[p+"a"]),
            o(p+"e", "Army Proof", 100, restricted_to=[p+"sq"]),
            o(p+"f", "Free Ride", 200, discounts=[DiscountRule(condition="Squaddie", pct_off=1.0, applies_to=[p+"sq"])]),
            o(p+"g", "Half Price", 200, discounts=[DiscountRule(condition="Officer", pct_off=0.5, applies_to=[p+"off"])]),
            o(p+"x", "Chicken", 100, requirements=[p+"y"]),
            o(p+"y", "Egg Layer", 100, requirements=[p+"x"]),
        ]),
        ParsedSection(id="items", title="Items", type="items", stipend=400, options=[o(p+"i", "Camera", 100)]),
        ParsedSection(id="empty", title="Notes", type="notes", options=[]),
    ])


@pytest.fixture
def g():
    return GraphBuilder().build(make_doc())


def types(g, src, t):
    return {e.target for e in g.out_edges(src, [t])}


class TestBuilder:
    def test_nodes_for_options_and_non_empty_sections_only(self, g):
        assert len(g.options()) == 12
        assert g.node(section_node_id("perks")).label == "Perks"
        assert g.node(section_node_id("empty")) is None
        assert g.node(section_node_id("items")).stipend == 400

    def test_rule_edges(self, g):
        assert types(g, "b", EdgeType.REQUIRES) == {"a"}
        assert g.incompatible_with("a") == ["d"] and g.incompatible_with("d") == ["a"]
        assert types(g, "e", EdgeType.RESTRICTED_TO) == {"sq"}
        assert types(g, "f", EdgeType.FREE_FOR) == {"sq"}
        half = g.out_edges("g", [EdgeType.DISCOUNTED_FOR])[0]
        assert (half.target, half.pct_off, half.label) == ("off", 0.5, "50% off for")
        assert types(g, "a", EdgeType.IN_SECTION) == {section_node_id("perks")}

    def test_incompatibility_is_stored_once(self):
        d = make_doc()
        d.sections[1].options[0].incompatibilities = ["d"]            # both sides declare it
        g = GraphBuilder().build(d)
        assert sum(1 for e in g.edges if e.type == EdgeType.INCOMPATIBLE_WITH) == 1

    def test_mentions_are_soft_edges_found_in_descriptions(self, g):
        m = g.out_edges("b", [EdgeType.MENTIONS])
        assert [(e.target, e.origin) for e in m] == [("a", "text")]
        assert not g.out_edges("a", [EdgeType.MENTIONS])

    def test_short_names_never_create_mentions(self):
        d = make_doc()
        d.sections[1].options.append(o("fly", "Fly", 100))
        d.sections[1].options[0].description = "You can fly and learn."
        assert not GraphBuilder().build(d).out_edges("a", [EdgeType.MENTIONS])

    def test_edges_to_unknown_ids_are_dropped_not_crashed_on(self):
        d = make_doc()
        d.sections[1].options[0].requirements = ["ghost"]
        g = GraphBuilder().build(d)
        assert g.requirements("a") == []

    def test_documents_never_share_nodes(self):
        a, b = GraphBuilder().build(make_doc("one")), GraphBuilder().build(make_doc("two", prefix="z_"))
        assert a.doc_id == "one" and b.doc_id == "two"
        assert not {n.id for n in a.options()} & {n.id for n in b.options()}
        assert a.view().doc_id == "one" and b.view().doc_id == "two"


class TestTraversals:
    def test_requirement_closure_nearest_first(self, g):
        assert g.requirement_closure("c") == [("b", 1), ("a", 2)]
        assert g.requirement_closure("a") == []

    def test_unlocks_and_neighbourhood(self, g):
        assert g.unlocks("a") == ["b"]
        assert g.neighborhood("b", 1) >= {"a", "c"} and section_node_id("perks") not in g.neighborhood("b", 1)
        assert section_node_id("perks") in g.neighborhood("b", 1, include_sections=True)
        assert "c" in g.neighborhood("a", 2) and "c" not in g.neighborhood("a", 1)
        assert "sq" not in g.neighborhood("b", 1)

    def test_shortest_path(self, g):
        assert g.path("c", "a") == ["c", "b", "a"]
        assert g.path("camera", "a") == [] and g.path("a", "a") == ["a"]

    def test_requirement_cycles_are_found(self, g):
        cycles = g.requirement_cycles()
        assert [sorted(c) for c in cycles] == [["x", "y"]]

    def test_longest_chain(self, g):
        assert g.requirement_depth() == 2

    def test_build_state_queries(self, g):
        assert g.unlockable({"a"}) == ["b"]
        assert g.unlockable({"a", "b"}) == ["c"]
        assert g.missing_prerequisites({"c"}) == {"c": ["b"]}
        assert g.conflicts({"a", "d", "i"}) == [("a", "d")]


class TestViews:
    def test_stats(self, g):
        s = g.stats()
        assert s.options == 12 and s.sections == 3 and s.requirement_cycles == 1 and s.max_requirement_depth == 2
        assert s.edges_by_type["requires"] == 4 and s.edges_by_type["in_section"] == 12
        assert s.isolated_options >= 1                                     # the camera has no relations

    def test_view_filters_edge_types_and_nodes(self, g):
        v = g.view(edge_types={EdgeType.REQUIRES})
        assert {e.type for e in v.edges} == {EdgeType.REQUIRES}
        sub = g.view(node_ids={"a", "b", "zzz"})
        assert {n.id for n in sub.nodes} == {"a", "b"} and all(e.source in {"a", "b"} and e.target in {"a", "b"} for e in sub.edges)

    def test_view_is_capped_keeping_the_best_connected_nodes(self, g):
        v = g.view(max_nodes=3)
        assert v.truncated and v.total_nodes == 15 and len(v.nodes) == 3
        assert "b" in {n.id for n in v.nodes}                              # a hub (requires a, required by c, mentions a)


class TestFacts:
    def test_option_facts_state_the_rules(self, g):
        text = " ".join(option_facts(g, "b"))
        assert "Command Voice requires Quick Study." in text and "prerequisite of Battle Tactics" in text
        assert "refers to Quick Study" in text
        assert "free for Squaddie" in " ".join(option_facts(g, "f"))
        assert "50% off for Officer" in " ".join(option_facts(g, "g"))
        assert "only available to Squaddie" in " ".join(option_facts(g, "e"))
        assert "cannot be combined with Slow Burner" in " ".join(option_facts(g, "a"))

    def test_origin_facts_describe_what_choosing_it_does(self, g):
        sq = " ".join(option_facts(g, "sq"))
        assert "makes Free Ride free" in sq and "is required for Army Proof" in sq
        assert "discounts Half Price" in " ".join(option_facts(g, "off"))

    def test_an_option_without_relations_has_no_facts(self, g):
        assert option_facts(g, "i") == [] and option_facts(g, "nope") == []

    def test_stipend_and_build_state_facts(self, g):
        assert "400 CP stipend" in section_facts(g, {section_node_id("items")})[0]
        state = " ".join(build_state_facts(g, {"a", "c", "d"}))
        assert "Already selected" in state and "Battle Tactics is selected but its prerequisite Command Voice is not" in state
        assert "cannot be combined" in state and "Now available" in state
        assert build_state_facts(g, set()) == []
