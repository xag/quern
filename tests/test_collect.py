"""A collection: everything proven on top of a base package, published as one pin (issue 77).

`collect` builds the next version of a collection from a directory of candidates, each proven
again against the base and then together with the members so far; `follow` makes a lock move
to a collection's newest version at the next `sync`; `rebase` republishes a contributed
package on a new version of its base. The scenario below is the one the issue tells: a base,
contributions written on it by people who never met, one that contradicts another's, one that
is stale, one the base took in, and a consumer who wants all of them with one pin.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from quern.cli import run
from quern.collection import collect, follow, move_followed, next_version, rebase
from quern.library import (
    CounterExample,
    Library,
    Package,
    package_digest,
    read_follow,
    read_lock,
    write_lock,
)
from quern.tree import KindDef, Node, PackageRef, Rule


def _box(id, size):
    return Node(id=id, kind="box", payload={"size": size})


SIZE = Rule(name="a-box-states-its-size", kind="box", expr="len(payload(self, 'size', '')) > 0",
            description="A box states its size.")
SHAPES = Package(
    name="shapes", version="1.0.0", publisher="base-owner",
    vocabulary=[KindDef(kind="box", description="A box: payload size.")], rules=[SIZE],
    examples=[_box("b", "big")],
    counter_examples=[CounterExample(rule=SIZE.name, nodes=[Node(id="b", kind="box")])],
)
OLD_SHAPES = SHAPES.model_copy(update={"version": "0.9.0"})


def _on(base: str, name: str, kind: str, rule: str, *, more_examples=(), rules=(),
        counter_examples=(), version="1.0.0", publisher="someone") -> Package:
    """A contribution on `base`: one kind with one rule that its payload names a `tag`."""
    r = Rule(name=rule, kind=kind, expr="len(payload(self, 'tag', '')) > 0", description=rule)
    return Package(
        name=name, version=version, publisher=publisher,
        requires=[PackageRef(name="shapes", version=base)],
        vocabulary=[KindDef(kind=kind, description=f"A {kind}.")], rules=[r, *rules],
        examples=[Node(id=f"{name}-1", kind=kind, payload={"tag": "t"}), *more_examples],
        counter_examples=[CounterExample(rule=rule, nodes=[Node(id=f"{name}-0", kind=kind)]),
                          *counter_examples],
    )


SHORT = Rule(name="a-box-size-is-short", kind="box", expr="len(payload(self, 'size', '')) <= 3",
             description="A box's size is a short word.")
CRATES = _on("1.0.0", "crates", "crate", "a-crate-is-stamped",
             more_examples=[_box("crates-box", "big")], rules=[SHORT],
             counter_examples=[CounterExample(rule=SHORT.name, nodes=[_box("x", "enormous")])])
LIDS = _on("1.0.0", "lids", "lid", "a-lid-fits")
# sound alone, but its box example breaks the rule crates adds on boxes
BARRELS = _on("1.0.0", "barrels", "barrel", "a-barrel-is-sealed",
              more_examples=[_box("barrels-box", "enormous")])
# a second contributor who picked the name of crates' rule
CRATES_TOO = _on("1.0.0", "crates-too", "crate2", "a-crate-is-stamped")
STALE = _on("0.9.0", "stale", "pallet", "a-pallet-is-tagged")
UNPROVEN = _on("1.0.0", "unproven", "sack", "a-sack-is-tied").model_copy(update={"counter_examples": []})
MERGED = Package(name="taken-in", version="1.0.0", publisher="someone",
                 requires=[PackageRef(name="shapes", version="1.0.0")], rules=[SIZE],
                 examples=[_box("m", "big")],
                 counter_examples=[CounterExample(rule=SIZE.name, nodes=[Node(id="m", kind="box")])])

BASE = PackageRef(name="shapes", version="1.0.0")


def _drop(dir: Path, *packages: Package) -> Path:
    dir.mkdir(exist_ok=True)
    for i, p in enumerate(packages):
        (dir / f"{i:02d}-{p.name}.json").write_text(p.model_dump_json(indent=2), encoding="utf-8")
    return dir


@pytest.fixture
def registry(tmp_path):
    lib = Library(tmp_path / "registry")
    lib.publish(OLD_SHAPES, {})
    lib.publish(SHAPES, {})
    lib.publish(STALE, {})
    return lib


def test_the_members_are_proven_against_the_base_and_each_other_and_the_rest_left_out_with_why(registry, tmp_path):
    dir = _drop(tmp_path / "candidates", CRATES, BARRELS, LIDS, CRATES_TOO, STALE, UNPROVEN, MERGED)
    (dir / "99-noise.json").write_text("{not a package", encoding="utf-8")

    log = collect(registry, "shapes-extras", BASE, dir, publisher="the-domain")

    collection = registry.get("shapes-extras", "0.1.0")
    assert [r.name for r in collection.requires] == ["shapes", "crates", "lids"]
    assert all(r.sha256 for r in collection.requires)
    assert [(m["name"], m["publisher"], m["source"]) for m in collection.members] == [
        ("crates", "someone", "00-crates.json"), ("lids", "someone", "02-lids.json")]
    assert collection.publisher == "the-domain"
    assert registry.get("crates", "1.0.0") is not None and registry.get("lids", "1.0.0") is not None
    assert registry.latest("shapes-extras") == PackageRef(
        name="shapes-extras", version="0.1.0", sha256=package_digest(collection))

    why = {line.split(":", 1)[0]: line.split(":", 1)[1] for line in log if line.startswith("left out")}
    assert "rule 'a-box-size-is-short' of crates fails on example 'barrels-box' of barrels" \
        in why["left out barrels@1.0.0 (01-barrels.json)"]
    assert "rule 'a-crate-is-stamped' is defined by both crates and crates-too" \
        in why["left out crates-too@1.0.0 (03-crates-too.json)"]
    assert "`quern rebase stale@1.0.0 --onto shapes@1.0.0`" in why["left out stale@1.0.0 (04-stale.json)"]
    assert "fails the gate" in why["left out unproven@1.0.0 (05-unproven.json)"]
    assert "merged: shapes@1.0.0 carries its 1 rule(s) with the same words" \
        in why["left out taken-in@1.0.0 (06-taken-in.json)"]
    assert "not a package" in why["left out 99-noise.json"]
    for name in ("barrels", "crates-too", "unproven", "taken-in"):
        assert registry.get(name, "1.0.0") is None, f"{name} was left out and must not be published"


def test_the_order_of_candidates_decides_which_of_two_that_contradict_stays(registry, tmp_path):
    dir = _drop(tmp_path / "candidates", BARRELS, CRATES)  # barrels first this time
    collect(registry, "shapes-extras", BASE, dir)
    assert [r.name for r in registry.get("shapes-extras", "0.1.0").requires] == ["shapes", "barrels"]


def test_a_person_s_acceptance_goes_before_the_gate(registry, tmp_path):
    dir = _drop(tmp_path / "candidates", CRATES, LIDS)
    log = collect(registry, "shapes-extras", BASE, dir, accepted=["lids"])
    assert [r.name for r in registry.get("shapes-extras", "0.1.0").requires] == ["shapes", "lids"]
    assert any("crates@1.0.0" in line and "not in the accepted names" in line for line in log)


def test_two_members_whose_examples_share_an_id_are_told_apart(registry, tmp_path):
    twin = LIDS.model_copy(update={"name": "lids-twin", "vocabulary": [KindDef(kind="lid2", description="x")],
                                   "rules": [Rule(name="a-lid2-fits", kind="lid2", expr="len(payload(self, 'tag', '')) > 0")],
                                   "examples": [Node(id="lids-1", kind="lid2", payload={"tag": "t"})],
                                   "counter_examples": [CounterExample(rule="a-lid2-fits", nodes=[Node(id="z", kind="lid2")])]})
    log = collect(registry, "shapes-extras", BASE, _drop(tmp_path / "c", LIDS, twin))
    assert any("example 'lids-1' has the id of an example of lids" in line for line in log)


def test_each_collect_is_the_next_version_and_a_version_may_be_named(registry, tmp_path):
    dir = _drop(tmp_path / "candidates", CRATES)
    collect(registry, "shapes-extras", BASE, dir)
    collect(registry, "shapes-extras", BASE, dir)
    collect(registry, "shapes-extras", BASE, dir, version="2.0.0")
    assert registry.list() == [("crates", ["1.0.0"]), ("shapes", ["0.9.0", "1.0.0"]),
                               ("shapes-extras", ["0.1.0", "0.1.1", "2.0.0"]), ("stale", ["1.0.0"])]
    assert registry.latest("shapes-extras").version == "2.0.0"


def test_collect_refuses_a_base_or_a_directory_that_is_not_there(registry, tmp_path):
    with pytest.raises(ValueError, match="shapes@3.0.0 is not in the registry"):
        collect(registry, "x", PackageRef(name="shapes", version="3.0.0"), tmp_path)
    with pytest.raises(ValueError, match="is not a directory"):
        collect(registry, "x", BASE, tmp_path / "nowhere")


def test_latest_is_a_pointer_at_content_the_library_holds(registry):
    with pytest.raises(ValueError, match="carries no sha256"):
        registry.set_latest(PackageRef(name="shapes", version="1.0.0"))
    with pytest.raises(ValueError, match="is not in this library"):
        registry.set_latest(PackageRef(name="shapes", version="1.0.0", sha256="0" * 64))
    with pytest.raises(ValueError, match="'latest' is the registry's pointer"):
        registry.publish(SHAPES.model_copy(update={"version": "latest"}), {})
    assert registry.latest("shapes") is None


def test_next_version_counts_the_last_component():
    assert next_version("0.1.0") == "0.1.1"
    assert next_version("7") == "8"
    with pytest.raises(ValueError, match="pass --version"):
        next_version("1.0.0-rc")


def test_a_lock_that_follows_moves_to_the_newest_at_sync_and_leaves_what_the_old_version_brought(registry, tmp_path):
    lock = tmp_path / "quern.lock"
    assert follow(lock, "shapes-extras") == ["shapes-extras"]
    assert follow(lock, "shapes-extras") == ["shapes-extras"]  # once
    with pytest.raises(ValueError, match="points at no latest version"):
        move_followed(registry, lock)

    collect(registry, "shapes-extras", BASE, _drop(tmp_path / "c1", CRATES, LIDS))
    assert move_followed(registry, lock) == [
        f"shapes-extras: not locked -> 0.1.0 sha256:{registry.latest('shapes-extras').sha256[:12]}…"]
    assert {(r.name, r.version) for r in read_lock(lock)} == {
        ("shapes-extras", "0.1.0"), ("shapes", "1.0.0"), ("crates", "1.0.0"), ("lids", "1.0.0")}
    assert all(r.sha256 for r in read_lock(lock))
    assert move_followed(registry, lock) == []  # already there

    collect(registry, "shapes-extras", BASE, _drop(tmp_path / "c2", CRATES))  # lids dropped
    assert len(move_followed(registry, lock)) == 1
    assert {(r.name, r.version) for r in read_lock(lock)} == {
        ("shapes-extras", "0.1.1"), ("shapes", "1.0.0"), ("crates", "1.0.0")}
    assert read_follow(lock) == ["shapes-extras"]


def test_a_pin_the_consumer_made_itself_outlives_the_move(registry, tmp_path):
    lock = tmp_path / "quern.lock"
    write_lock(lock, [PackageRef(name="stale", version="1.0.0", sha256=package_digest(STALE))])
    follow(lock, "shapes-extras")
    collect(registry, "shapes-extras", BASE, _drop(tmp_path / "c", CRATES))
    with pytest.raises(ValueError, match="diamond conflict"):
        move_followed(registry, lock)  # stale wants shapes@0.9.0, the collection shapes@1.0.0

    rebase(registry, "stale", "1.0.0", BASE)
    write_lock(lock, [PackageRef(name="stale", version="1.0.1",
                                 sha256=package_digest(registry.get("stale", "1.0.1")))],
               follow=read_follow(lock))
    move_followed(registry, lock)
    assert {(r.name, r.version) for r in read_lock(lock)} == {
        ("shapes-extras", "0.1.0"), ("shapes", "1.0.0"), ("crates", "1.0.0"), ("stale", "1.0.1")}


def test_rebase_republishes_on_the_new_base_through_the_gate_and_the_next_collect_takes_it(registry, tmp_path):
    log = rebase(registry, "stale", "1.0.0", BASE)
    assert log[0] == "stale@1.0.0 republished as stale@1.0.1 on shapes@1.0.0"
    moved = registry.get("stale", "1.0.1")
    assert moved.requires == [PackageRef(name="shapes", version="1.0.0", sha256=package_digest(SHAPES))]
    assert registry.get("stale", "1.0.0").requires == [PackageRef(name="shapes", version="0.9.0")]

    dir = _drop(tmp_path / "c", moved)
    collect(registry, "shapes-extras", BASE, dir)
    assert [r.name for r in registry.get("shapes-extras", "0.1.0").requires] == ["shapes", "stale"]


def test_rebase_refuses_what_it_cannot_move(registry):
    with pytest.raises(ValueError, match="ghost@1.0.0 is not in the registry"):
        rebase(registry, "ghost", "1.0.0", BASE)
    with pytest.raises(ValueError, match="shapes@3.0.0 is not in the registry"):
        rebase(registry, "stale", "1.0.0", PackageRef(name="shapes", version="3.0.0"))
    with pytest.raises(ValueError, match="does not require stale"):
        rebase(registry, "shapes", "1.0.0", PackageRef(name="stale", version="1.0.0"))
    # a base whose new version refuses what the contribution's example is: the gate says so
    strict = SHAPES.model_copy(deep=True, update={"version": "2.0.0"})
    strict.vocabulary.append(KindDef(kind="pallet", description="A pallet carries no tag."))
    strict.rules.append(Rule(name="a-pallet-carries-no-tag", kind="pallet",
                             expr="len(payload(self, 'tag', '')) == 0"))
    strict.examples.append(Node(id="pal", kind="pallet"))
    strict.counter_examples.append(CounterExample(rule="a-pallet-carries-no-tag",
                                                  nodes=[Node(id="pal", kind="pallet", payload={"tag": "t"})]))
    registry.publish(strict, {})
    with pytest.raises(ValueError, match="1 rule\(s\) of stale@1.0.0 no longer pass on shapes@2.0.0: 'a-pallet-carries-no-tag' on 'stale-1'"):
        rebase(registry, "stale", "1.0.0", PackageRef(name="shapes", version="2.0.0"))


def test_the_commands(registry, tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    reg = ["--registry", str(registry.root)]
    dir = _drop(tmp_path / "candidates", CRATES, LIDS)
    run([*reg, "collect", "shapes-extras", str(dir), "--base", "shapes@1.0.0", "--publisher", "me"])
    out = capsys.readouterr().out
    assert "member crates@1.0.0" in out and "published shapes-extras@0.1.0" in out

    run(["follow", "shapes-extras"])
    assert json.loads(Path("quern.lock").read_text(encoding="utf-8")) == {"packages": [],
                                                                            "follow": ["shapes-extras"]}
    run([*reg, "sync"])
    out = capsys.readouterr().out
    assert "followed shapes-extras: not locked -> 0.1.0" in out
    assert {r.name for r in read_lock(Path("quern.lock"))} == {"shapes-extras", "shapes", "crates", "lids"}
    assert Library(".quern/library").get("lids", "1.0.0") is not None

    run([*reg, "rebase", "stale@1.0.0", "--onto", "shapes@1.0.0", "--version", "1.1.0"])
    assert "republished as stale@1.1.0" in capsys.readouterr().out
    run([*reg, "pin", "stale@1.1.0"])
    assert read_follow(Path("quern.lock")) == ["shapes-extras"], "pin keeps what the lock follows"
    assert {r.name for r in read_lock(Path("quern.lock"))} == {"shapes-extras", "shapes", "crates", "lids", "stale"}
    with pytest.raises(SystemExit, match="not rebased"):
        run([*reg, "rebase", "stale@1.0.0", "--onto", "shapes@9.0.0"])
    with pytest.raises(SystemExit, match="not collected"):
        run([*reg, "collect", "x", str(tmp_path / "nowhere"), "--base", "shapes@1.0.0"])
