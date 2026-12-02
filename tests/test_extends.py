"""A package adds to a kind of a package it requires (`KindDef.extends`), and four things a
rule could not ask: a link's targets in the order the node lists them (`listed`), the names
of the links a node carries (`links`), the kinds the vocabulary defines (`kinds`) and the
names a kind declares (`declared`).

Before `extends`, a layer that defined a kind its base defines replaced it whole, so a
package adding one link to a base's kind had to state the kind again. With it the kind in
force is the base's with the layer's additions.

The law of the addition is stated over every pair of entries drawn from a small domain, not
on one pair drawn by hand, and the agreement of `listed` with `linked` over every graph of
three nodes, because each is the claim that lets the new form be used where the old one was
without anything else moving.
"""

import itertools

import pytest

from quern import (KindDef, Library, Node, Package, PackageRef, Quern, Rule, compile_expr,
                   declared, extended, kind_names, link_names, linked, listed, rule_env,
                   run_rules, set_node)
from quern.library import CounterExample, _canonical

# --- the law of the addition ---------------------------------------------------

NAMES = ["a", "b"]


def every_entry(who: str):
    """Each entry whose links and fields are a subset of two names, its hints marked with
    who states them; fields also left unstated (None)."""
    subsets = [c for n in range(3) for c in itertools.combinations(NAMES, n)]
    for links in subsets:
        for fields in [None, *subsets]:
            yield KindDef(kind="k", description=who,
                          links={n: f"{who}:{n}" for n in links},
                          fields=None if fields is None else {n: f"{who}:{n}" for n in fields})


def test_an_addition_keeps_both_and_the_layer_wins_a_shared_name():
    pairs = 0
    for base in every_entry("base"):
        for ext in every_entry("ext"):
            got = extended(base, ext)
            pairs += 1
            assert set(got.links) == set(base.links) | set(ext.links)
            for n, hint in got.links.items():
                assert hint == (ext.links[n] if n in ext.links else base.links[n])
            if base.fields is None and ext.fields is None:
                assert got.fields is None
            else:
                assert set(got.fields) == set(base.fields or {}) | set(ext.fields or {})
                for n, hint in got.fields.items():
                    assert hint == ((ext.fields or {}).get(n) or base.fields[n])
            assert got.description == "base\n\next"
            assert got.kind == "k" and got.extends is None
    assert pairs == 400


def test_an_addition_to_an_entry_that_itself_extends_still_extends():
    base = KindDef(kind="k", description="mid", extends=True)
    assert extended(base, KindDef(kind="k", description="top", extends=True)).extends is True


# --- composition in a library --------------------------------------------------

def base_package() -> Package:
    return Package(
        name="base", version="1",
        vocabulary=[KindDef(kind="claim", description="a claim",
                            links={"supports": "a reason for the target"},
                            fields={"text": "what it says"})],
        rules=[Rule(name="a-claim-says-something", kind="claim",
                    expr="payload(self, 'text', '') != ''")],
        examples=[Node(id="c1", kind="claim", payload={"text": "x"})],
        counter_examples=[CounterExample(
            rule="a-claim-says-something", node=Node(id="c0", kind="claim"),
            because="a claim that says nothing")])


def layer(extends: bool | None, name: str = "layer", requires: str = "base") -> Package:
    return Package(
        name=name, version="1", requires=[PackageRef(name=requires, version="1")],
        vocabulary=[KindDef(kind="claim", description=f"in {name}", extends=extends,
                            links={f"{name}_link": f"added by {name}"},
                            fields={f"{name}_field": f"added by {name}"})],
        examples=[Node(id="c2", kind="claim", payload={"text": "y"})])


def claim_of(lib: Library, pin: str) -> KindDef:
    eff = lib.effective(Quern(packages=[PackageRef(name=pin, version="1")]))
    (k,) = [k for k in eff.vocabulary if k.kind == "claim"]
    return k


def test_a_layer_that_extends_adds_to_the_kind_beneath(tmp_path):
    lib = Library(tmp_path)
    lib.publish(base_package(), {})
    lib.publish(layer(True), {})
    k = claim_of(lib, "layer")
    assert sorted(k.links) == ["layer_link", "supports"]
    assert sorted(k.fields) == ["layer_field", "text"]
    assert k.description == "a claim\n\nin layer"


def test_a_layer_that_does_not_extend_replaces_the_kind_as_before(tmp_path):
    lib = Library(tmp_path)
    lib.publish(base_package(), {})
    lib.publish(layer(None), {})
    k = claim_of(lib, "layer")
    assert sorted(k.links) == ["layer_link"] and k.description == "in layer"


def test_a_chain_of_layers_adds_up(tmp_path):
    lib = Library(tmp_path)
    lib.publish(base_package(), {})
    lib.publish(layer(True, "mid"), {})
    lib.publish(layer(True, "top", requires="mid"), {})
    k = claim_of(lib, "top")
    assert sorted(k.links) == ["mid_link", "supports", "top_link"]
    assert k.description == "a claim\n\nin mid\n\nin top"


def test_a_tree_s_own_entry_may_extend_a_pinned_package_s_kind(tmp_path):
    lib = Library(tmp_path)
    lib.publish(base_package(), {})
    tree = Quern(packages=[PackageRef(name="base", version="1")],
                 vocabulary=[KindDef(kind="claim", description="here", extends=True,
                                     links={"local": "of this tree"})])
    (k,) = [k for k in lib.effective(tree).vocabulary if k.kind == "claim"]
    assert sorted(k.links) == ["local", "supports"]


def test_the_base_s_rule_judges_the_layer_s_examples(tmp_path):
    lib = Library(tmp_path)
    lib.publish(base_package(), {})
    bad = layer(True)
    bad.examples = [Node(id="c2", kind="claim")]
    with pytest.raises(ValueError, match="a-claim-says-something"):
        lib.publish(bad, {})


def test_an_entry_that_extends_nothing_is_refused(tmp_path):
    lib = Library(tmp_path)
    lib.publish(base_package(), {})
    orphan = Package(
        name="orphan", version="1", requires=[PackageRef(name="base", version="1")],
        vocabulary=[KindDef(kind="other", description="o", extends=True)],
        examples=[Node(id="o1", kind="other")])
    with pytest.raises(ValueError, match="other extend a kind that no package"):
        lib.publish(orphan, {})
    alone = Package(name="alone", version="1",
                    vocabulary=[KindDef(kind="other", description="o", extends=True)],
                    examples=[Node(id="o1", kind="other")])
    with pytest.raises(ValueError, match="requires none"):
        lib.publish(alone, {})


def test_a_package_that_uses_neither_field_keeps_its_bytes():
    text = _canonical(base_package().model_copy(update={"vocabulary": [
        KindDef(kind="claim", description="a claim")]}))
    assert "extends" not in text and "fields" not in text


# --- the four verbs ------------------------------------------------------------

THREE = ["a", "b", "c"]


def every_graph_of_three():
    """Each of the 2**9 ways the three nodes can hold `to` links, self-links included."""
    pairs = list(itertools.product(THREE, THREE))
    for held in itertools.product((False, True), repeat=len(pairs)):
        t = Quern()
        for n in THREE:
            set_node(t, n, {"kind": "n", "links": {
                "to": [b for (a, b), h in zip(pairs, held) if h and a == n]}})
        yield t


def test_listed_holds_what_linked_holds_over_every_graph_of_three():
    graphs = 0
    for t in every_graph_of_three():
        graphs += 1
        for n in THREE:
            assert sorted(listed(t, n, "to")) == linked(t, n, "to")
    assert graphs == 512


def a_tree() -> Quern:
    t = Quern(vocabulary=[
        KindDef(kind="passage", description="p", links={"tells": "in order"},
                params={"words": "how long"}, fields={"purpose": "what for"}),
        KindDef(kind="point", description="a point")])
    for n in ("z", "m", "a"):
        set_node(t, n, {"kind": "point"})
    set_node(t, "p", {"kind": "passage",
                      "links": {"tells": ["z", "a", "gone", "m", "a"], "after": ["z"]}})
    return t


def test_listed_keeps_the_node_s_order_and_drops_what_does_not_resolve():
    t = a_tree()
    assert listed(t, "p", "tells") == ["z", "a", "m", "a"]
    assert linked(t, "p", "tells") == ["a", "a", "m", "z"]
    assert listed(t, "p", "none") == [] and listed(t, "nowhere", "tells") == []


def test_links_names_what_a_node_carries():
    t = a_tree()
    assert link_names(t, "p") == ["after", "tells"]
    assert link_names(t, "z") == [] and link_names(t, "nowhere") == []


def test_kinds_and_declared_read_the_vocabulary():
    t = a_tree()
    assert kind_names(t) == ["passage", "point"]
    assert declared(t, "passage", "links") == ["tells"]
    assert declared(t, "passage", "params") == ["words"]
    assert declared(t, "passage", "fields") == ["purpose"]
    assert declared(t, "point", "fields") == []       # states nothing of its payload
    assert declared(t, "unknown", "links") == [] and declared(t, "passage", "kind") == []


def holds(t: Quern, expr: str, at: str) -> bool:
    value, _ = compile_expr(expr).trace(rule_env(t), {"self": at})
    return bool(value)


def test_the_verbs_through_the_grammar():
    t = a_tree()
    # the first thing a passage tells is z, which no sorted read can say
    assert holds(t, "some(x, i, listed(self, 'tells'), i == 0 and x == 'z')", "p")
    # a node carries a link its kind does not declare
    undeclared = "every(l, links(self), some(d, declared(kind(self), 'links'), d == l))"
    assert not holds(t, undeclared, "p")
    t.root.children[-1].links.pop("after")
    assert holds(t, undeclared, "p")
    # every node is of a kind the vocabulary defines
    known = "every(n, nodes(), some(k, kinds(), k == kind(n)))"
    assert holds(t, known, "")
    set_node(t, "stray", {"kind": "nothing-defined"})
    assert not holds(t, known, "")


def test_a_rule_over_the_order_of_a_link_is_judged_and_a_reordering_moves_it():
    t = a_tree()
    t.rules = [Rule(name="z-is-told-first", kind="passage",
                    expr="every(x, i, listed(self, 'tells'), x != 'z' or i == 0)")]
    assert [r.verdict for r in run_rules(t)] == ["holds"]
    set_node(t, "p", {"kind": "passage", "links": {"tells": ["a", "z"]}})
    assert [r.verdict for r in run_rules(t)] == ["broken"]
