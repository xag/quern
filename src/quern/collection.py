"""A collection: everything proven on top of a base package, published as one pin.

A package can already extend another: it requires the base and adds kinds and rules, and
the gate proves it against the base. What was missing is everything after that. The
contributed package sat in its author's local library, a consumer got only what it had
pinned, and when the base published a new version every package written on the old one
was left behind. Three verbs close the gap, and each is a thing the registry already knew
how to do, pointed at several packages at once:

  - `collect` builds the next version of a collection from a directory of candidates.
    A collection is a package that holds nothing but `requires`: its members, each by
    exact version and digest, all on one version of the base. Pinning it pins the
    closure, and the lock, the sync and the proof on the consumer's side are unchanged.
  - `follow` records in a consumer's lock that it wants the newest version of a
    collection; `quern sync` then moves the lock to it, still by exact version and digest.
    The registry carries one new file for this, `packages/<name>/latest.json`.
  - `rebase` republishes a contributed package on a new version of its base, through the
    gate, from its own examples and counter-examples.

Who may contribute stays the domain's: `collect` reads a directory, and an optional list
of accepted names lets a domain put a person's review before it. The gate shows a rule
fires on its counter-example and holds on its example, not that it is worth having, and
quern does not pretend to judge that.

What a proof cannot see is two contributions that agree and say one thing twice: two
kinds under two names for one thing, a kind covering part of another, two rules red on
the same nodes. Contributors work apart, so this is the normal outcome, and each pair
passes the gate. Whether two words mean the same thing is a reader's judgment; finding
the pairs worth it is mechanical, and `collect` reports them (`consolidation`) with the
count each suspicion rests on, deciding nothing and leaving no member out. Carrying the
judgment out is the base's: a base version whose kind `replaces` another retires, at the
next `collect`, the member that defined the old name, and `rebase` moves a member's rules
and examples from the retired kind to the one that replaces it, through the gate.
"""

from __future__ import annotations

import itertools
import tempfile
from pathlib import Path

from pydantic import BaseModel

from .library import (
    Library,
    Package,
    _blob_runner,
    lock_refs,
    package_digest,
    read_follow,
    read_lock,
    read_text,
    sync,
    write_lock,
)
from .tree import KindDef, Node, PackageRef, Quern, Rule, RuleResult, run_rules


class Member(BaseModel):
    """What a collection records of one member besides its pin: who published it and
    where `collect` took the candidate from."""

    name: str
    version: str
    publisher: str = ""
    source: str = ""


class Retired(BaseModel):
    """A candidate the collection left out because the base now carries what it said: `why`
    in words, and `replaced`, the kinds it defined mapped to the base's kinds that replace
    them, so a consumer holding nodes of the old kind learns what became of it."""

    name: str
    version: str
    why: str
    replaced: dict[str, str] = {}


def next_version(version: str) -> str:
    """The version after `version`, by its last numeric component: 0.3.1 -> 0.3.2. A version
    whose last component is not a number has no next, and the caller must name one."""
    head, _, last = version.rpartition(".")
    if not last.isdigit():
        raise ValueError(f"'{version}' has no numeric last component to count from: pass --version")
    return f"{head}.{int(last) + 1}" if head else str(int(last) + 1)


def _ref(pkg: Package) -> PackageRef:
    return PackageRef(name=pkg.name, version=pkg.version, sha256=package_digest(pkg))


def _requires_base(pkg: Package, base: PackageRef) -> str | None:
    """None when `pkg` requires the base at the base's version; else why it does not."""
    for r in pkg.requires:
        if r.name == base.name:
            if r.version == base.version:
                return None
            return (f"requires {base.name}@{r.version}, not {base.version}: "
                    f"`quern rebase {pkg.name}@{pkg.version} --onto {base.name}@{base.version}`")
    return f"does not require {base.name}"


def _stage_requires(registry: Library, scratch: Library, pkg: Package) -> None:
    """Bring into the scratch library what `pkg` requires, from the registry, with the proof
    re-run, so the candidate's gate resolves against the registry's content and nothing else."""
    refs = []
    for r in pkg.requires:
        held = registry.get(r.name, r.version)
        if held is None:
            raise ValueError(f"requires {r.name}@{r.version}, which the registry does not hold")
        refs.append(PackageRef(name=r.name, version=r.version, sha256=r.sha256 or package_digest(held)))
    if refs:
        sync(registry, scratch, refs)


def replacements(base: Package) -> dict[str, str]:
    """The kinds a base version retires: each old name mapped to the base's kind that `replaces` it."""
    return {k.replaces: k.kind for k in base.vocabulary if k.replaces}


def _words(rule: Rule) -> tuple:
    return (rule.name, rule.kind, rule.path, rule.expr)


def _retired(candidate: Package, base: Package) -> Retired | None:
    """Why the base now carries what the candidate said, or None. Merged: every rule of it is in
    the base with the same words. Replaced: every kind it defines is replaced by a kind of the
    base, and every rule of it, read on the replacing kind, is in the base with the same words.
    A candidate with no rules and no kinds says nothing the base could carry."""
    carried = {_words(r) for r in base.rules}
    replaced = replacements(base)
    if candidate.rules and not candidate.vocabulary \
            and all(_words(r) in carried for r in candidate.rules):
        return Retired(name=candidate.name, version=candidate.version,
                       why=f"merged: {base.name}@{base.version} carries its {len(candidate.rules)} "
                           "rule(s) with the same words")
    kinds = {k.kind for k in candidate.vocabulary}
    if kinds and kinds <= set(replaced):
        moved = [_words(r.model_copy(update={"kind": replaced.get(r.kind, r.kind)})) for r in candidate.rules]
        if all(w in carried for w in moved):
            return Retired(name=candidate.name, version=candidate.version,
                           why=f"replaced: {base.name}@{base.version}'s "
                               + ", ".join(f"{replaced[k]} replaces {k}" for k in sorted(kinds))
                               + (f", and it carries its {len(moved)} rule(s) on the new kind(s) with the "
                                  "same words" if moved else ""),
                           replaced={k: replaced[k] for k in sorted(kinds)})
    return None


def _renamed(node: Node, names: dict[str, str]) -> Node:
    return node.model_copy(update={
        "kind": names.get(node.kind, node.kind),
        "children": [_renamed(c, names) for c in node.children]})


def rename_kinds(pkg: Package, names: dict[str, str]) -> Package:
    """`pkg` with each kind in `names` moved to the kind that replaces it: its own definition of
    the old kind dropped (the base's replacing kind is the definition now), its rules' scope,
    its examples and its counter-examples re-kinded. The words of the rules stay."""
    hit = {k.kind for k in pkg.vocabulary if k.kind in names} | {r.kind for r in pkg.rules if r.kind in names}
    if not hit:
        return pkg
    return pkg.model_copy(deep=True, update={
        "vocabulary": [k for k in pkg.vocabulary if k.kind not in names],
        "rules": [r.model_copy(update={"kind": names.get(r.kind, r.kind)}) for r in pkg.rules],
        "examples": [_renamed(n, names) for n in pkg.examples],
        "counter_examples": [ce.model_copy(update={"nodes": [_renamed(n, names) for n in ce.nodes]})
                             for ce in pkg.counter_examples],
    })


def _joint_stage(scratch: Library, members: list[Package]) -> Quern:
    stage = scratch.effective(Quern(packages=[_ref(m) for m in members]))
    return stage


def _prove_together(scratch: Library, members: list[Package]) -> str | None:
    """Every member's examples must hold under every member's rules. None when they do; else
    why not, naming the rule and the example. `effective` refuses two unrelated members that
    define one name, which is the clash `collect` reports instead of keeping the first."""
    ids: dict[str, str] = {}
    for m in members:
        for ex in m.examples:
            if ex.id in ids and ids[ex.id] != m.name:
                return f"its example '{ex.id}' has the id of an example of {ids[ex.id]}"
            ids[ex.id] = m.name
    try:
        stage = _joint_stage(scratch, members)
    except ValueError as e:
        return str(e)
    stage.root.children = [ex.model_copy(deep=True) for m in members for ex in m.examples]
    owner = {r.name: m.name for m in members for r in m.rules}
    runner = _blob_runner({s.name: s for m in members for s in m.solvers}, scratch.blob_dir)
    for r in run_rules(stage, solver_runner=runner):
        if not r.ok:
            example = r.node.lstrip("/").split("/")[0]
            return (f"rule '{r.rule}' of {owner.get(r.rule, 'the base')} fails on example "
                    f"'{example}' of {ids.get(example, '?')}"
                    + (f" ({r.detail})" if r.detail else ""))
    return None


# --- two takes on one thing -----------------------------------------------------------------------


def _declared(kind: KindDef) -> set[str]:
    """The names a kind declares, each tagged with what it is: 'param:depth', 'link:made_by',
    'field:held_by'."""
    return ({f"param:{n}" for n in kind.params} | {f"link:{n}" for n in kind.links}
            | {f"field:{n}" for n in (kind.fields or {})})


def _carried(nodes: list[Node]) -> set[str]:
    """The names nodes of one kind carry in the trees, tagged as `_declared` tags them."""
    out: set[str] = set()
    for n in nodes:
        out |= {f"param:{p}" for p in n.params} | {f"link:{l}" for l in n.links} \
            | {f"field:{f}" for f in n.payload}
    return out


def _alike(a: set[str], b: set[str]) -> tuple[int, int] | None:
    """(shared, of) when two name sets share at least one name and at least half of their
    union; else None. Half is where 'nearly the same' starts to be worth a reader's look."""
    shared, union = len(a & b), len(a | b)
    if shared and 2 * shared >= union:
        return shared, union
    return None


def _kind_pairs(by: dict[str, tuple[str, set[str]]], how: str) -> list[str]:
    """One line per pair of kinds, of different owners, whose names are alike."""
    out = []
    for (ka, (oa, na)), (kb, (ob, nb)) in itertools.combinations(sorted(by.items()), 2):
        if oa == ob:
            continue
        hit = _alike(na, nb)
        if hit is None:
            continue
        shared, of = hit
        same = "the same" if shared == of else f"{shared} of {of} of the same"
        out.append(f"kinds {ka} ({oa}) and {kb} ({ob}) {how} {same} names: "
                   + ", ".join(sorted(na & nb)))
    return out


def _verdicts(stage: Quern, runner, label: str,
              red: dict[str, set[str]], green: dict[str, set[str]]) -> None:
    for r in run_rules(stage, solver_runner=runner):
        where = f"{label}:{r.node}"
        if r.verdict == "broken":
            red.setdefault(r.rule, set()).add(where)
        elif r.verdict == "holds":
            green.setdefault(r.rule, set()).add(where)


def _rule_pairs(rules: list[Rule], owner: dict[str, str], red: dict[str, set[str]],
                green: dict[str, set[str]], over: str) -> list[str]:
    """One line per pair of rules of the same scope, of different owners, red on at least one
    node in common: identical (the same red and the same green), one contained in the other
    (its reds are among the other's), or partly overlapping, each with its counts."""
    out = []
    for a, b in itertools.combinations(sorted(rules, key=lambda r: r.name), 2):
        if a.kind != b.kind or a.path != b.path or owner.get(a.name) == owner.get(b.name):
            continue
        ra, rb = red.get(a.name, set()), red.get(b.name, set())
        both = ra & rb
        if not both:
            continue
        ga, gb = green.get(a.name, set()), green.get(b.name, set())
        scope = f"kind {a.kind}" if a.kind else f"path {a.path}" if a.path else "every tree"
        head = (f"rules {a.name} ({owner.get(a.name, 'the base')}) and {b.name} "
                f"({owner.get(b.name, 'the base')}), {scope}, {over}: ")
        if ra == rb and ga == gb:
            out.append(head + f"identical, red on the same {len(both)} node(s) and green on the same {len(ga)}")
        elif ra < rb:
            out.append(head + f"{a.name} is contained in {b.name}: its {len(ra)} red node(s) are among the other's {len(rb)}")
        elif rb < ra:
            out.append(head + f"{b.name} is contained in {a.name}: its {len(rb)} red node(s) are among the other's {len(ra)}")
        else:
            out.append(head + f"partly overlapping: red on the same {len(both)} node(s) of {len(ra)} and {len(rb)}")
    return out


def load_tree(file: Path) -> Quern:
    """A tree a domain passes: a Quern as JSON (`*.json`), or a SqliteStore file (`*.db`)."""
    if file.suffix == ".db":
        from .store import SqliteStore
        store = SqliteStore(file)
        try:
            return store.snapshot()
        finally:
            store.close()
    return Quern.model_validate_json(read_text(file))


def consolidation(scratch: Library, members: list[Package], on: list[Path] | None = None) -> list[str]:
    """The members that look like two takes on one thing, for a reader to judge: kinds that
    declare the same names or nearly, rules of one scope red on the same nodes over every
    member's examples and counter-examples, and the same over the trees in the `on`
    directories, where a domain holds real trees and a member holds a handful of examples.
    Decides nothing; a line per pair, with the count each suspicion rests on."""
    if len(members) < 2:
        return []
    stage = _joint_stage(scratch, members)
    owner = {r.name: m.name for m in members for r in m.rules}
    owner.update({k.kind: m.name for m in members for k in m.vocabulary})
    rules = list(stage.rules)
    runner = _blob_runner({s.name: s for m in members for s in m.solvers}, scratch.blob_dir)

    lines = _kind_pairs({k.kind: (owner.get(k.kind, "the base"), _declared(k)) for k in stage.vocabulary},
                        "declare")

    red: dict[str, set[str]] = {}
    green: dict[str, set[str]] = {}
    stage.root.children = [ex.model_copy(deep=True) for m in members for ex in m.examples]
    _verdicts(stage, runner, "examples", red, green)
    for m in members:
        for i, ce in enumerate(m.counter_examples):
            stage.root.children = [n.model_copy(deep=True) for n in ce.nodes]
            _verdicts(stage, runner, f"{m.name}/counter-example {i}", red, green)
    lines += _rule_pairs(rules, owner, red, green, "over the examples and counter-examples")

    files = sorted(f for d in (on or []) for f in Path(d).iterdir() if f.suffix in (".json", ".db"))
    if files:
        red, green = {}, {}
        seen: dict[str, list[Node]] = {}
        for file in files:
            tree = load_tree(file)
            judged = stage.model_copy(update={"root": tree.root})
            _verdicts(judged, runner, file.name, red, green)
            for _path, node in tree.walk(""):
                if node.kind in owner or any(k.kind == node.kind for k in stage.vocabulary):
                    seen.setdefault(node.kind, []).append(node)
        lines += _kind_pairs({k: (owner.get(k, "the base"), _carried(nodes)) for k, nodes in seen.items()},
                             f"carry, as used in the {len(files)} tree(s),")
        lines += _rule_pairs(rules, owner, red, green, f"over the {len(files)} tree(s)")
    return lines


# --- the verbs ---------------------------------------------------------------------------------


def collect(registry: Library, name: str, base: PackageRef, candidates: Path,
            accepted: list[str] | None = None, version: str | None = None,
            publisher: str = "", on: list[Path] | None = None) -> list[str]:
    """Build and publish the next version of collection `name` on `base` from the packages
    in `candidates` (one JSON artifact each), and point the registry's `latest` at it.

    Each candidate is published into a scratch library against the base, so the gate runs
    again here whatever its author's machine said; the survivors are then proven together,
    in the order of their names, each joining the members so far only when every example
    holds under every rule. A candidate that fails either step is left out, and the log says
    which and why. One whose rules the base carries with the same words is left out as
    merged, and one whose kinds a base kind `replaces` is left out as replaced; the
    collection records both (`retired`). The members and the collection are published into
    the registry. The log ends with the members that look like two takes on one thing
    (`consolidation`), over the examples and over the trees in the `on` directories.

    Returns the log. Raises when the base is not in the registry, when the candidates
    directory does not exist, or when the next version cannot be counted."""
    base_pkg = registry.get(base.name, base.version)
    if base_pkg is None:
        raise ValueError(f"{base.name}@{base.version} is not in the registry")
    base = _ref(base_pkg)
    if not candidates.is_dir():
        raise ValueError(f"'{candidates}' is not a directory of candidate packages")
    for d in on or []:
        if not Path(d).is_dir():
            raise ValueError(f"'{d}' is not a directory of trees")
    if version is None:
        latest = registry.latest(name)
        version = next_version(latest.version) if latest else "0.1.0"

    log: list[str] = []
    members: list[Package] = []
    retired: list[Retired] = []
    sources: dict[str, str] = {}
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Library(Path(tmp))
        sync(registry, scratch, [base])
        for file in sorted(candidates.glob("*.json")):
            try:
                candidate = Package.model_validate_json(read_text(file))
            except Exception as e:  # noqa: BLE001 - whatever is wrong with the file, say so
                log.append(f"left out {file.name}: not a package ({e})")
                continue
            label = f"{candidate.name}@{candidate.version} ({file.name})"
            if accepted is not None and candidate.name not in accepted:
                log.append(f"left out {label}: not in the accepted names")
                continue
            why = _requires_base(candidate, base)
            if why:
                log.append(f"left out {label}: {why}")
                continue
            try:
                _stage_requires(registry, scratch, candidate)
                scratch.publish(candidate, {})
            except Exception as e:  # noqa: BLE001 - the gate's refusal, whatever it is
                log.append(f"left out {label}: fails the gate ({e})")
                continue
            gone = _retired(candidate, base_pkg)
            if gone:
                retired.append(gone)
                log.append(f"left out {label}: {gone.why}")
                continue
            why = _prove_together(scratch, members + [candidate])
            if why:
                log.append(f"left out {label}: with the members so far, {why}")
                continue
            try:
                registry.publish(candidate, {})
            except Exception as e:  # noqa: BLE001 - the registry holds that version with other words
                log.append(f"left out {label}: not published ({e})")
                continue
            members.append(candidate)
            sources[candidate.name] = file.name
            log.append(f"member {label}: proven against the base and the members so far")
        doubles = consolidation(scratch, members, on)
    collection = Package(
        name=name, version=version, publisher=publisher,
        description=f"Everything proven on {base.name}@{base.version}: "
                    f"{len(members)} member(s) collected",
        requires=[base] + [_ref(m) for m in members],
        members=[Member(name=m.name, version=m.version, publisher=m.publisher,
                        source=sources[m.name]).model_dump() for m in members] or None,
        retired=[r.model_dump() for r in retired] or None,
    )
    registry.publish(collection, {})
    ref = _ref(collection)
    registry.set_latest(ref)
    log.append(f"published {name}@{version} sha256:{ref.sha256[:12]}… with {len(members)} "
               f"member(s) on {base.name}@{base.version}; latest points at it")
    if doubles:
        log.append(f"two takes on one thing? {len(doubles)} pair(s) for a reader to judge; "
                   "nothing is left out for it:")
        log += [f"  {line}" for line in doubles]
    return log


def follow(lock: Path, name: str) -> list[str]:
    """Record in the lock that this consumer wants the newest version of collection `name`.
    `quern sync` moves the lock to it. The lock stays exact: moving it is one command and
    not a hand edit."""
    refs = read_lock(lock)
    names = read_follow(lock)
    if name not in names:
        names.append(name)
    write_lock(lock, refs, follow=names)
    return names


def move_followed(registry: Library, lock: Path) -> list[str]:
    """Move the lock's followed collections to the registry's latest version of each, and
    re-lock the closure, every entry hash-bearing. What the old version's closure brought
    in leaves the lock with it; what the new one requires comes in. Returns the log, empty
    when nothing moved."""
    log: list[str] = []
    refs = read_lock(lock)
    names = read_follow(lock)
    for name in names:
        latest = registry.latest(name)
        if latest is None:
            raise ValueError(f"the registry points at no latest version of {name}: "
                             "`quern collect` publishes one")
        held = next((r for r in refs if r.name == name), None)
        if held is not None and (held.version, held.sha256) == (latest.version, latest.sha256):
            continue
        gone: set[str] = set()
        if held is not None:
            gone = {p.name for p in registry.resolve(Quern(packages=[held]), check_clashes=False)}
        pins = [r for r in refs if r.name not in gone] + [latest]
        refs = lock_refs(registry, pins)
        log.append(f"{name}: {held.version if held else 'not locked'} -> {latest.version} "
                   f"sha256:{latest.sha256[:12]}…")
    if log:
        write_lock(lock, refs, follow=names)
    return log


def _failing(registry: Library, pkg: Package) -> list[RuleResult]:
    """Every rule of `pkg` that fails on its examples in the semantics of its requires, where the
    gate would stop at the first: what `rebase` reports."""
    stage = registry.effective(Quern(vocabulary=pkg.vocabulary, rules=pkg.rules,
                                     solvers=pkg.solvers, packages=pkg.requires))
    stage.root.children = [n.model_copy(deep=True) for n in pkg.examples]
    runner = _blob_runner({s.name: s for s in pkg.solvers}, registry.blob_dir)
    return [r for r in run_rules(stage, solver_runner=runner) if not r.ok]


def rebase(registry: Library, name: str, version: str, onto: PackageRef,
           new_version: str | None = None) -> list[str]:
    """Republish `name@version` as a new version requiring `onto` in place of the version of
    that base it required, through the gate, from its own examples and counter-examples. A
    kind of the package that a kind of the new base `replaces` is moved to it: the package's
    own definition dropped, its rules, examples and counter-examples re-kinded. The rules
    that no longer pass are all reported, and nothing is published while one fails.
    Returns the proof log."""
    pkg = registry.get(name, version)
    if pkg is None:
        raise ValueError(f"{name}@{version} is not in the registry")
    base = registry.get(onto.name, onto.version)
    if base is None:
        raise ValueError(f"{onto.name}@{onto.version} is not in the registry")
    if not any(r.name == onto.name for r in pkg.requires):
        raise ValueError(f"{name}@{version} does not require {onto.name}: nothing to rebase")
    moved = pkg.model_copy(deep=True, update={
        "version": new_version or next_version(version),
        "requires": [_ref(base) if r.name == onto.name else r for r in pkg.requires],
    })
    names = {old: new for old, new in replacements(base).items()
             if any(k.kind == old for k in pkg.vocabulary) or any(r.kind == old for r in pkg.rules)}
    moved = rename_kinds(moved, names)
    failing = _failing(registry, moved)
    if failing:
        raise ValueError(f"{len(failing)} rule(s) of {name}@{version} no longer pass on "
                         f"{onto.name}@{onto.version}: "
                         + "; ".join(f"'{r.rule}' on '{r.node}'" + (f" ({r.detail})" if r.detail else "")
                                     for r in failing))
    log = registry.publish(moved, {})
    return ([f"{name}@{version} republished as {name}@{moved.version} on {onto.name}@{onto.version}"]
            + [f"kind {old} moved to {new}, which replaces it" for old, new in sorted(names.items())]
            + log)
