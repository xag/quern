"""A node may extend the node at its path a layer beneath defines (`Node.extends`), carrying only
what it adds (issue 77, first point).

Before it, a package could add a node beside the nodes a required package's examples define and
could not complete one of them, and a store over a base could rewrite a base's node whole and
not add to it. Now an example that extends is judged by the gate together with the node it
extends, and a store's row that extends is read laid over the base's row at its path.

The law of the addition is stated over every pair of nodes drawn from a small domain, as the
kind's is in test_extends.py, because it is the claim that lets the new form be used where a
whole node was without anything else moving.
"""

from __future__ import annotations

import itertools

import pytest

from quern import Node, Quantity, Quern, Rule, compose, extended_node, run_rules
from quern.library import CounterExample, Library, Package, _canonical
from quern.store import SqliteStore
from quern.tree import KindDef, PackageRef

# --- the law of the addition -------------------------------------------------------------------

NAMES = ["a", "b"]
SUBSETS = [c for n in range(3) for c in itertools.combinations(NAMES, n)]


def _q(v: float) -> Quantity:
    return Quantity(value=v, unit="mm", provenance="measured", grounded=True)


def every_node(who: str, value: float):
    """Each node whose params, links and payload keys are subsets of two names, marked with who
    gives them, with a child of each name as well."""
    for params in SUBSETS:
        for links in SUBSETS:
            for payload in SUBSETS:
                yield Node(id="n", kind="k", name=who if who == "ext" else "",
                           params={n: _q(value) for n in params},
                           links={n: [f"{who}:{n}"] for n in links},
                           payload={n: who for n in payload},
                           children=[Node(id=n, kind="c", payload={"from": who}) for n in links])


def test_an_addition_keeps_both_and_the_extension_wins_a_shared_name():
    pairs = 0
    for base in every_node("base", 1):
        for ext in every_node("ext", 2):
            got = extended_node(base, ext)
            pairs += 1
            assert set(got.params) == set(base.params) | set(ext.params)
            for n, q in got.params.items():
                assert q.value == (2 if n in ext.params else 1)
            assert set(got.links) == set(base.links) | set(ext.links)
            for n, targets in got.links.items():
                assert targets == [t for t in (f"base:{n}", f"ext:{n}")
                                   if t in base.links.get(n, []) + ext.links.get(n, [])]
            assert set(got.payload) == set(base.payload) | set(ext.payload)
            for n, who in got.payload.items():
                assert who == ("ext" if n in ext.payload else "base")
            assert got.name == "ext" and got.kind == "k" and got.extends is None
            # a child of the extension that does not extend stands in the base child's place
            assert [c.id for c in got.children] == [c.id for c in base.children] + [
                c.id for c in ext.children if c.id not in {b.id for b in base.children}]
    assert pairs == 64 * 64


def test_a_child_that_extends_adds_to_the_child_of_its_id_and_the_base_keeps_extending():
    base = Node(id="tools", kind="group", extends=True,
                children=[Node(id="zeta", kind="tool", params={"power": _q(1)})])
    ext = Node(id="tools", extends=True,
               children=[Node(id="zeta", extends=True, params={"weight": _q(3)}),
                         Node(id="saw", kind="tool")])
    got = extended_node(base, ext)
    assert got.extends is True and got.kind == "group"
    assert [c.id for c in got.children] == ["zeta", "saw"]
    assert got.children[0].kind == "tool" and set(got.children[0].params) == {"power", "weight"}


def test_an_extension_may_not_re_kind_what_it_extends():
    with pytest.raises(ValueError, match="'tools/zeta' extends a node of kind 'tool' and says it is a 'saw'"):
        extended_node(Node(id="zeta", kind="tool"), Node(id="zeta", kind="saw", extends=True), at="tools")


def test_compose_lays_above_over_below_by_id():
    below = [Node(id="a", kind="k", payload={"x": 1}), Node(id="b", kind="k", payload={"x": 1})]
    above = [Node(id="b", extends=True, payload={"y": 2}), Node(id="a", payload={"y": 2}),
             Node(id="c", kind="k")]
    got = compose(below, above)
    assert [n.id for n in got] == ["a", "b", "c"]
    assert got[0].payload == {"y": 2} and got[0].kind == ""        # replaced whole, as before
    assert got[1].payload == {"x": 1, "y": 2} and got[1].kind == "k"  # composed
    with pytest.raises(ValueError, match="'d' extends a node that nothing beneath defines"):
        compose(below, [Node(id="d", extends=True)])
    assert compose(below, [Node(id="d", extends=True)], strict=False)[-1].extends is True
    with pytest.raises(ValueError, match="'a/d' extends a node that nothing beneath defines"):
        compose(below, [Node(id="a", extends=True, children=[Node(id="d", extends=True)])])


# --- the gate ------------------------------------------------------------------------------------

POWER = Rule(name="a-tool-states-its-power", kind="tool", expr="param(self, 'power') > 0")
BASE = Package(
    name="tools", version="1.0.0",
    vocabulary=[KindDef(kind="group", description="A branch."), KindDef(kind="tool", description="A tool.")],
    rules=[POWER],
    examples=[Node(id="tools", kind="group", children=[
        Node(id="zeta", kind="tool", params={"power": _q(800)}, links={"made_by": ["makers/lamello"]})])],
    counter_examples=[CounterExample(rule=POWER.name, nodes=[Node(id="t", kind="tool", params={"power": _q(0)})])],
)
WEIGHT = Rule(name="a-tool-states-its-weight", kind="tool", expr="param(self, 'weight') > 0")
REQUIRES = [PackageRef(name="tools", version="1.0.0")]


def _extension(**more) -> Package:
    """A contribution that completes the base's zeta with its weight, and proves only that;
    `more` are further params it gives zeta."""
    return Package(
        name="weights", version="1.0.0", requires=REQUIRES, rules=[WEIGHT],
        examples=[Node(id="tools", extends=True, children=[
            Node(id="zeta", extends=True, params={"weight": _q(3), **more})])],
        counter_examples=[CounterExample(rule=WEIGHT.name, nodes=[Node(id="tools", extends=True, children=[
            Node(id="zeta", extends=True, params={"weight": _q(0)})])])],
    )


@pytest.fixture
def library(tmp_path):
    lib = Library(tmp_path)
    lib.publish(BASE, {})
    return lib


def test_an_example_that_extends_is_judged_with_the_node_it_extends(library):
    log = library.publish(_extension(), {})
    assert any("1 example(s) extend a node the closure's examples define, judged with it: tools" in line
               for line in log)
    # the rule binds to kind tool, which only the base's node says: the example proved its addition
    assert any("1 rule(s) exercised by 1 example(s), all pass" in line for line in log)


def test_the_base_s_rule_judges_the_composed_node(library):
    with pytest.raises(ValueError, match="rule 'a-tool-states-its-power' fails on the package's own example"):
        library.publish(_extension(power=_q(0)), {})


def test_an_example_that_extends_nothing_is_refused(library):
    orphan = _extension().model_copy(update={"examples": [
        Node(id="tools", extends=True, children=[Node(id="ghost", extends=True, params={"weight": _q(3)})])]})
    with pytest.raises(ValueError, match="an example: 'tools/ghost' extends a node that nothing beneath defines"):
        library.publish(orphan, {})
    alone = _extension().model_copy(update={"requires": []})
    with pytest.raises(ValueError, match="an example: 'tools' extends a node that nothing beneath defines"):
        library.publish(alone, {})


def test_a_counter_example_that_extends_is_staged_with_what_it_extends(library):
    bad = _extension().model_copy(update={"counter_examples": [CounterExample(
        rule=WEIGHT.name, nodes=[Node(id="tools", extends=True, children=[Node(id="nobody", extends=True)])])]})
    with pytest.raises(ValueError, match="the counter-example for rule 'a-tool-states-its-weight': 'tools/nobody'"):
        library.publish(bad, {})


def test_a_package_that_extends_no_node_keeps_its_bytes():
    assert "extends" not in _canonical(BASE)


# --- a store over a base -----------------------------------------------------------------------

@pytest.fixture
def over(tmp_path):
    base = SqliteStore(tmp_path / "base.db")
    base.ingest(Quern(root=Node(id="tree", children=BASE.examples + [
        Node(id="makers", children=[Node(id="lamello", kind="maker")])])))
    base.close()
    store = SqliteStore(tmp_path / "own.db", base=tmp_path / "base.db")
    yield store
    store.close()


def test_a_row_that_extends_is_read_laid_over_the_base_s_row(over):
    over.set("tools/zeta", {"extends": True, "params": {"weight": _q(3).model_dump()},
                            "links": {"made_by": ["makers/other"]}, "payload": {"note": "mine"}})
    zeta = over.get("tools/zeta")
    assert zeta.kind == "tool" and zeta.extends is None
    assert {k: q.value for k, q in zeta.params.items()} == {"power": 800, "weight": 3}
    assert zeta.links == {"made_by": ["makers/lamello", "makers/other"]}
    assert zeta.payload == {"note": "mine"}
    # the store's own row carries only the additions
    own = over._own_node("tools/zeta")
    assert own.extends is True and set(own.params) == {"weight"} and own.links == {"made_by": ["makers/other"]}
    # every read answers with the laid node, and the indexes with it
    assert [p for p, _ in over.walk(kind="tool")] == ["tools/zeta"]
    assert over.get("").children[0].children[0].params["power"].value == 800
    assert over.find(kind="tool")[0][1].params["weight"].value == 3
    assert over.backlinks("made_by", "makers/lamello") == ["tools/zeta"]
    assert over.backlinks("made_by", "makers/other") == ["tools/zeta"]
    assert [r.ok for r in run_rules(over.snapshot().model_copy(update={"rules": [POWER, WEIGHT]}))] == [True, True]


def test_a_second_set_patches_the_additions_and_a_child_stands_beside_the_base_s(over):
    over.set("tools/zeta", {"extends": True, "params": {"weight": _q(3).model_dump()}})
    over.set("tools/zeta", {"params": {"weight": _q(4).model_dump()}})
    assert {k: q.value for k, q in over.get("tools/zeta").params.items()} == {"power": 800, "weight": 4}
    assert set(over._own_node("tools/zeta").params) == {"weight"}
    over.set("tools", {"extends": True, "children": [Node(id="saw", kind="tool").model_dump()]})
    assert over.children("tools") == ["zeta", "saw"]
    assert over.get("tools").kind == "group"


def test_a_plain_set_at_a_base_s_path_replaces_it_whole_as_before(over):
    over.set("tools/zeta", {"params": {"weight": _q(3).model_dump()}})
    zeta = over.get("tools/zeta")
    assert {k: q.value for k, q in zeta.params.items()} == {"weight": 3}   # the field given replaces the field
    own = over._own_node("tools/zeta")
    assert own.kind == "tool" and own.links == {"made_by": ["makers/lamello"]} and own.extends is None  # a whole copy
    over.set("tools", {"children": []})
    assert over.children("tools") == []


def test_the_laid_node_survives_reopening(tmp_path, over):
    over.set("tools/zeta", {"extends": True, "params": {"weight": _q(3).model_dump()}})
    over.close()
    again = SqliteStore(tmp_path / "own.db", base=tmp_path / "base.db")
    try:
        assert {k: q.value for k, q in again.get("tools/zeta").params.items()} == {"power": 800, "weight": 3}
    finally:
        again.close()
