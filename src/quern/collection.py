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
"""

from __future__ import annotations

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
from .tree import PackageRef, Quern, run_rules


class Member(BaseModel):
    """What a collection records of one member besides its pin: who published it and
    where `collect` took the candidate from."""

    name: str
    version: str
    publisher: str = ""
    source: str = ""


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


def _merged(candidate: Package, base: Package) -> bool:
    """A candidate whose rules the base now carries with the same words is merged: the base's
    owner published a version that holds the content, and the collection retires the copy."""
    if not candidate.rules:
        return False
    carried = {(r.name, r.kind, r.path, r.expr) for r in base.rules}
    return all((r.name, r.kind, r.path, r.expr) in carried for r in candidate.rules)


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
    stage = Quern(packages=[_ref(m) for m in members])
    try:
        stage = scratch.effective(stage)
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


def collect(registry: Library, name: str, base: PackageRef, candidates: Path,
            accepted: list[str] | None = None, version: str | None = None,
            publisher: str = "") -> list[str]:
    """Build and publish the next version of collection `name` on `base` from the packages
    in `candidates` (one JSON artifact each), and point the registry's `latest` at it.

    Each candidate is published into a scratch library against the base, so the gate runs
    again here whatever its author's machine said; the survivors are then proven together,
    in the order of their names, each joining the members so far only when every example
    holds under every rule. A candidate that fails either step is left out, and the log says
    which and why. One whose rules the base carries with the same words is left out as
    merged. The members and the collection are published into the registry.

    Returns the log. Raises when the base is not in the registry, when the candidates
    directory does not exist, or when the next version cannot be counted."""
    base_pkg = registry.get(base.name, base.version)
    if base_pkg is None:
        raise ValueError(f"{base.name}@{base.version} is not in the registry")
    base = _ref(base_pkg)
    if not candidates.is_dir():
        raise ValueError(f"'{candidates}' is not a directory of candidate packages")
    if version is None:
        latest = registry.latest(name)
        version = next_version(latest.version) if latest else "0.1.0"

    log: list[str] = []
    members: list[Package] = []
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
            if _merged(candidate, base_pkg):
                log.append(f"left out {label}: merged, {base.name}@{base.version} carries its "
                           f"{len(candidate.rules)} rule(s) with the same words")
                continue
            why = _prove_together(scratch, members + [candidate])
            if why:
                log.append(f"left out {label}: with the members so far, {why}")
                continue
            members.append(candidate)
            sources[candidate.name] = file.name
            log.append(f"member {label}: proven against the base and the members so far")

        for m in members:
            registry.publish(m, {})
    collection = Package(
        name=name, version=version, publisher=publisher,
        description=f"Everything proven on {base.name}@{base.version}: "
                    f"{len(members)} member(s) collected",
        requires=[base] + [_ref(m) for m in members],
        members=[Member(name=m.name, version=m.version, publisher=m.publisher,
                        source=sources[m.name]).model_dump() for m in members] or None,
    )
    registry.publish(collection, {})
    ref = _ref(collection)
    registry.set_latest(ref)
    log.append(f"published {name}@{version} sha256:{ref.sha256[:12]}… with {len(members)} "
               f"member(s) on {base.name}@{base.version}; latest points at it")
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


def rebase(registry: Library, name: str, version: str, onto: PackageRef,
           new_version: str | None = None) -> list[str]:
    """Republish `name@version` as a new version requiring `onto` in place of the version of
    that base it required, through the gate, from its own examples and counter-examples.
    One that no longer passes is refused with the gate's words. Returns the proof log."""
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
    log = registry.publish(moved, {})
    return [f"{name}@{version} republished as {name}@{moved.version} on "
            f"{onto.name}@{onto.version}"] + log
