"""A collection needs consolidating (issue 79): `collect` reports the members that say one thing
twice, and a base version can retire a kind for another.

Two contributions that agree pass every proof, so the gate cannot see them. What is mechanical is
finding the pairs worth a reader's judgment: kinds declaring the same names or nearly, rules of
one scope red on the same nodes, over the members' own examples and over the domain's real trees.
The report decides nothing. The judgment is carried out by the base: a kind that `replaces`
another retires the member that defined the old name at the next collect, and `rebase` moves a
member's rules and examples onto the replacing kind through the gate, reporting every rule that
no longer passes.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from quern.cli import run
from quern.collection import collect, consolidation, rebase, rename_kinds, replacements
from quern.library import CounterExample, Library, Package, _canonical
from quern.store import SqliteStore
from quern.tree import KindDef, Node, PackageRef, Quantity, Quern, Rule, extended


def _box(id, size):
    return Node(id=id, kind="box", payload={"size": size})


def _q(v):
    return Quantity(value=v, unit="kg", provenance="measured", grounded=True)


SIZE = Rule(name="a-box-states-its-size", kind="box", expr="len(payload(self, 'size', '')) > 0")
SHAPES = Package(
    name="shapes", version="1.0.0", publisher="base-owner",
    vocabulary=[KindDef(kind="box", description="A box: payload size.")], rules=[SIZE],
    examples=[_box("b", "big")],
    counter_examples=[CounterExample(rule=SIZE.name, nodes=[Node(id="b", kind="box")])],
)
ON_BASE = [PackageRef(name="shapes", version="1.0.0")]


def _vessel(name, kind, params, *, box_rule=None, box_counter=None, more_counter=()):
    """A contribution: one kind of container with its params, stamped with a tag; optionally a
    rule on boxes with the counter-example that refutes it."""
    stamped = Rule(name=f"a-{kind}-is-stamped", kind=kind, expr="len(payload(self, 'tag', '')) > 0")
    rules = [stamped] + ([box_rule] if box_rule else [])
    counters = [CounterExample(rule=stamped.name, nodes=[Node(id=f"{name}-0", kind=kind), *more_counter])]
    if box_rule:
        counters.append(CounterExample(rule=box_rule.name, nodes=[box_counter]))
    return Package(
        name=name, version="1.0.0", publisher="someone", requires=ON_BASE,
        vocabulary=[KindDef(kind=kind, description=f"A {kind}.", params=params, links={"made_by": "its maker"})],
        rules=rules,
        examples=[Node(id=f"{name}-1", kind=kind, payload={"tag": "t"},
                       params={p: _q(1) for p in params}), _box(f"{name}-box", "big")],
        counter_examples=counters,
    )


SHORT = Rule(name="a-box-size-is-short", kind="box", expr="len(payload(self, 'size', '')) <= 3")
TINY = Rule(name="a-box-size-is-tiny", kind="box", expr="len(payload(self, 'size', '')) <= 3")
UNDER5 = Rule(name="a-box-size-is-under-five", kind="box", expr="len(payload(self, 'size', '')) <= 5")
CRATES = _vessel("crates", "crate", {"power": "W", "weight": "kg"},
                 box_rule=SHORT, box_counter=_box("x", "enormous"))
CASKS = _vessel("casks", "cask", {"power": "W", "weight": "kg", "volume": "l"},
                box_rule=TINY, box_counter=_box("y", "gigantic"))
LIDS = _vessel("lids", "lid", {"color": "name"}, box_rule=UNDER5, box_counter=_box("z", "sixsix"),
               more_counter=[_box("w", "abcd")])   # four letters: short refuses it, under-five does not


def _drop(dir: Path, *packages: Package) -> Path:
    dir.mkdir(exist_ok=True)
    for i, p in enumerate(packages):
        (dir / f"{i:02d}-{p.name}.json").write_text(p.model_dump_json(indent=2), encoding="utf-8")
    return dir


@pytest.fixture
def registry(tmp_path):
    lib = Library(tmp_path / "registry")
    lib.publish(SHAPES, {})
    return lib


def _doubles(log: list[str]) -> list[str]:
    at = next(i for i, line in enumerate(log) if line.startswith("two takes on one thing?"))
    return [line.strip() for line in log[at + 1:]]


def test_collect_reports_kinds_and_rules_that_look_like_one_thing_and_keeps_every_member(registry, tmp_path):
    log = collect(registry, "extras", ON_BASE[0], _drop(tmp_path / "c", CRATES, CASKS, LIDS))
    assert [r.name for r in registry.get("extras", "0.1.0").requires] == ["shapes", "crates", "casks", "lids"]
    doubles = _doubles(log)
    assert doubles == [
        "kinds cask (casks) and crate (crates) declare 3 of 4 of the same names: link:made_by, param:power, param:weight",
        "rules a-box-size-is-short (crates) and a-box-size-is-tiny (casks), kind box, over the examples and "
        "counter-examples: identical, red on the same 4 node(s) and green on the same 3",
        "rules a-box-size-is-short (crates) and a-box-size-is-under-five (lids), kind box, over the examples and "
        "counter-examples: a-box-size-is-under-five is contained in a-box-size-is-short: its 3 red node(s) are "
        "among the other's 4",
        "rules a-box-size-is-tiny (casks) and a-box-size-is-under-five (lids), kind box, over the examples and "
        "counter-examples: a-box-size-is-under-five is contained in a-box-size-is-tiny: its 3 red node(s) are "
        "among the other's 4",
    ]
    assert "two takes on one thing? 4 pair(s) for a reader to judge; nothing is left out for it:" in log


def test_a_lone_member_or_unalike_members_report_nothing(registry, tmp_path):
    log = collect(registry, "extras", ON_BASE[0], _drop(tmp_path / "c", LIDS))
    assert not any(line.startswith("two takes") for line in log)
    plain = [p.model_copy(update={"version": "1.1.0", "rules": [p.rules[0]], "counter_examples": p.counter_examples[:1]})
             for p in (CRATES, LIDS)]
    log = collect(registry, "extras", ON_BASE[0], _drop(tmp_path / "d", *plain))
    assert not any(line.startswith("two takes") for line in log)
    # a candidate at a version the registry holds with other words is left out, not the whole collect
    log = collect(registry, "extras", ON_BASE[0], _drop(tmp_path / "e", LIDS.model_copy(update={"version": "1.1.0"})))
    assert any(line.startswith("left out lids@1.1.0") and "already exists with different content" in line for line in log)


def test_the_domain_s_trees_are_the_strongest_sign(registry, tmp_path):
    trees = tmp_path / "trees"
    trees.mkdir()
    world = Quern(root=Node(id="tree", children=[
        _box("one", "big"), _box("two", "enormous"), _box("three", "gigantic"),
        Node(id="c1", kind="crate", params={"power": _q(1)}, links={"made_by": ["m"]}, payload={"tag": "t"}),
        Node(id="k1", kind="cask", params={"power": _q(1), "weight": _q(2)}, links={"made_by": ["m"]},
             payload={"tag": "t", "note": "x"}),
    ]))
    (trees / "world.json").write_text(world.model_dump_json(), encoding="utf-8")
    store = SqliteStore(trees / "shop.db")
    store.ingest(Quern(root=Node(id="tree", children=[_box("four", "sixsix")])))
    store.close()

    log = collect(registry, "extras", ON_BASE[0], _drop(tmp_path / "c", CRATES, CASKS), on=[trees])
    over = [line for line in _doubles(log) if "tree(s)" in line]
    assert over == [
        "kinds cask (casks) and crate (crates) carry, as used in the 2 tree(s), 3 of 5 of the same names: "
        "field:tag, link:made_by, param:power",
        "rules a-box-size-is-short (crates) and a-box-size-is-tiny (casks), kind box, over the 2 tree(s): "
        "identical, red on the same 3 node(s) and green on the same 1",
    ]
    with pytest.raises(ValueError, match="is not a directory of trees"):
        collect(registry, "extras", ON_BASE[0], _drop(tmp_path / "c", CRATES), on=[tmp_path / "nowhere"])


# --- a base version retires a kind for another ---------------------------------------------------

VESSEL = KindDef(kind="vessel", description="A vessel, which the two contributions called crate and cask.",
                 params={"power": "W", "weight": "kg", "volume": "l"}, links={"made_by": "its maker"},
                 replaces="cask")
SHAPES2 = SHAPES.model_copy(deep=True, update={
    "version": "2.0.0",
    "vocabulary": SHAPES.vocabulary + [VESSEL],
    "rules": SHAPES.rules + [Rule(name="a-cask-is-stamped", kind="vessel", expr="len(payload(self, 'tag', '')) > 0")],
    "examples": SHAPES.examples + [Node(id="v", kind="vessel", payload={"tag": "t"})],
    "counter_examples": SHAPES.counter_examples + [
        CounterExample(rule="a-cask-is-stamped", nodes=[Node(id="v", kind="vessel")])],
})


def test_replaces_travels_through_an_extension_and_costs_no_digest():
    assert replacements(SHAPES2) == {"cask": "vessel"}
    assert extended(VESSEL, KindDef(kind="vessel", description="", extends=True)).replaces == "cask"
    assert extended(VESSEL, KindDef(kind="vessel", description="", extends=True, replaces="crate")).replaces == "crate"
    assert "replaces" not in _canonical(SHAPES)


def test_rename_kinds_moves_rules_examples_and_counter_examples_and_drops_the_old_definition():
    moved = rename_kinds(CASKS, {"cask": "vessel"})
    assert [k.kind for k in moved.vocabulary] == []
    assert [r.kind for r in moved.rules] == ["vessel", "box"]
    assert moved.examples[0].kind == "vessel" and moved.examples[1].kind == "box"
    assert moved.counter_examples[0].nodes[0].kind == "vessel"
    assert rename_kinds(CASKS, {"lid": "vessel"}) is CASKS


def test_collect_retires_the_member_whose_kind_the_base_replaced_and_records_it(registry, tmp_path):
    registry.publish(SHAPES2, {})
    casks_on_2 = CASKS.model_copy(update={"requires": [PackageRef(name="shapes", version="2.0.0")],
                                          "rules": [CASKS.rules[0]], "counter_examples": CASKS.counter_examples[:1]})
    crates_on_2 = CRATES.model_copy(update={"requires": [PackageRef(name="shapes", version="2.0.0")]})
    log = collect(registry, "extras", PackageRef(name="shapes", version="2.0.0"),
                  _drop(tmp_path / "c", casks_on_2, crates_on_2))
    assert any("left out casks@1.0.0 (00-casks.json): replaced: shapes@2.0.0's vessel replaces cask, and it "
               "carries its 1 rule(s) on the new kind(s) with the same words" in line for line in log)
    collection = registry.get("extras", "0.1.0")
    assert [r.name for r in collection.requires] == ["shapes", "crates"]
    assert collection.retired == [{"name": "casks", "version": "1.0.0", "replaced": {"cask": "vessel"},
                                   "why": "replaced: shapes@2.0.0's vessel replaces cask, and it carries its "
                                          "1 rule(s) on the new kind(s) with the same words"}]
    # a member whose kind is replaced but whose rules the base does not carry stays, and is reported
    extra = casks_on_2.model_copy(update={
        "rules": casks_on_2.rules + [Rule(name="a-cask-has-volume", kind="cask", expr="param(self, 'volume') > 0")],
        "counter_examples": casks_on_2.counter_examples + [CounterExample(
            rule="a-cask-has-volume", nodes=[Node(id="k", kind="cask", payload={"tag": "t"},
                                                  params={"volume": _q(0)})])]})
    log = collect(registry, "extras", PackageRef(name="shapes", version="2.0.0"), _drop(tmp_path / "d", extra))
    assert [r.name for r in registry.get("extras", "0.1.1").requires] == ["shapes", "casks"]


def test_rebase_moves_a_member_onto_the_replacing_kind_through_the_gate(registry, tmp_path):
    registry.publish(SHAPES2, {})
    registry.publish(CASKS, {})
    log = rebase(registry, "casks", "1.0.0", PackageRef(name="shapes", version="2.0.0"))
    assert log[:2] == ["casks@1.0.0 republished as casks@1.0.1 on shapes@2.0.0",
                       "kind cask moved to vessel, which replaces it"]
    moved = registry.get("casks", "1.0.1")
    assert moved.vocabulary == [] and [r.kind for r in moved.rules] == ["vessel", "box"]
    assert moved.examples[0].kind == "vessel"
    # collected on the new base, what it still adds (the rule on boxes) keeps it a member
    log = collect(registry, "extras", PackageRef(name="shapes", version="2.0.0"), _drop(tmp_path / "c", moved))
    assert [r.name for r in registry.get("extras", "0.1.0").requires] == ["shapes", "casks"]


def test_rebase_reports_every_rule_that_no_longer_passes_and_publishes_nothing(registry):
    strict = SHAPES2.model_copy(deep=True, update={"version": "3.0.0"})
    strict.rules += [Rule(name="a-vessel-tag-is-long", kind="vessel", expr="len(payload(self, 'tag', '')) >= 3"),
                     Rule(name="a-vessel-has-weight", kind="vessel", expr="param(self, 'weight') > 1")]
    strict.examples[-1] = Node(id="v", kind="vessel", payload={"tag": "tag"}, params={"weight": _q(2)})
    strict.counter_examples += [
        CounterExample(rule="a-vessel-tag-is-long", nodes=[Node(id="v", kind="vessel", payload={"tag": "t"}, params={"weight": _q(2)})]),
        CounterExample(rule="a-vessel-has-weight", nodes=[Node(id="v", kind="vessel", payload={"tag": "tag"}, params={"weight": _q(1)})])]
    registry.publish(strict, {})
    registry.publish(CASKS, {})
    with pytest.raises(ValueError) as refused:
        rebase(registry, "casks", "1.0.0", PackageRef(name="shapes", version="3.0.0"))
    said = str(refused.value)
    assert said.startswith("2 rule(s) of casks@1.0.0 no longer pass on shapes@3.0.0: ")
    assert "'a-vessel-tag-is-long' on 'casks-1'" in said and "'a-vessel-has-weight' on 'casks-1'" in said
    assert registry.get("casks", "1.0.1") is None


def test_the_command_takes_the_trees(registry, tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    trees = tmp_path / "trees"
    trees.mkdir()
    (trees / "t.json").write_text(Quern(root=Node(id="tree", children=[_box("two", "enormous")])).model_dump_json(),
                                  encoding="utf-8")
    run(["--registry", str(registry.root), "collect", "extras", str(_drop(tmp_path / "c", CRATES, CASKS)),
         "--base", "shapes@1.0.0", "--on", str(trees)])
    out = capsys.readouterr().out
    assert "two takes on one thing? 3 pair(s)" in out
    assert "over the 1 tree(s): identical, red on the same 1 node(s) and green on the same 0" in out
