"""The semantic package library: capitalizing vocabulary, rules and solvers.

A package is the unit of capitalization — everything a use case learned, as data:
what its kinds mean (vocabulary), what must hold (rules), what computes (solvers,
as content-addressed blobs) and the subtrees and worked cases that *prove* it all.
Publishing is gated on that proof, and the gate is the whole argument for authoring
meaning locally: cheap local semantics without one is a thousand private vocabularies
nobody can trust, so nothing leaves a tree on its author's word.

One obligation per kind of knowledge, each the checkable half of a claim:
  - every kind is instantiated by an example, or declares itself a `convention` and
    is then held to naming nothing — what a kind MEANS stays prose a reader judges,
    but whether anything IS one is mechanical, and that is the word-with-no-referent
    the whole gate exists against,
  - every rule is exercised by the package's own examples and passes on them,
  - every rule is refused by a counter-example, so a rule that guards nothing is
    told apart from one that guards,
  - every executable contract holds against demonstrations — a tree state, the call,
    the answer — including two that expect *different* answers, so a contract that
    returns a constant is told apart from one that computes.

Versions are immutable: republishing name@version with different content is
refused, so a pin (`Quern.packages`) means the same thing forever — packaged
clients freeze on pins and never go stale, live environments move their pins.

Merging is by precedence, never by magic: a tree's own vocabulary, rules and
solvers always win over package ones. Among packages a name is settled only by a
stated relation: a package that requires another may redefine its names (the
extender wins), and a tree that pins two unrelated packages defining one name says
which it uses (`Quern.prefer`). Two unrelated definitions of one name with no such
statement are refused — pin order used to decide, and a failing rule from the
package pinned second vanished without a word.
The library interprets nothing — it stores, validates and serves.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, model_validator

from .tree import (
    NATIVE,
    NATIVE_SPEC,
    Demonstration,
    KindDef,
    Node,
    PackageRef,
    Rule,
    Quern,
    check_demonstrations,
    compose,
    extended,
    get_node,
    run_rules,
)
from .solver import (
    CALC,
    SolverDef,
    SolverError,
    is_calc,
    load_blob,
    run_calc,
    run_solver,
    save_blob,
)


class CounterExample(BaseModel):
    """A node a rule MUST reject: the evidence that a guard guards.

    An example proves a rule does not fire on sound data. It says nothing about
    whether the rule fires on unsound data — so a rule rotted into vacuity ('1 ==
    1', a renamed param, a contract quietly returning 0) publishes exactly like a
    real one, and every consumer that pins it keeps trusting it. The failure is
    silent and open, which for a package whose whole purpose is to *reject* is the
    only failure that matters.

    `because` names the defect this embodies. It is not decoration: it is what the
    proof log reports, and the sentence a later reader checks the rule against when
    they wonder what it was ever for.

    `nodes` is a tree state, not a single node — the same shape as `examples` — because
    a defect is often relational: a design fitted against an unmeasured wall needs both
    the design and the wall to exist. Staging only the design would trip the rule for
    the wrong reason (a dangling link, not an unmeasured one) and the proof would be a
    lie that reads like a proof.
    """

    rule: str                # the rule this state must trip
    nodes: list[Node] = Field(default_factory=list)  # the defect, embodied
    because: str = ""

    @model_validator(mode="before")
    @classmethod
    def _accept_single_node(cls, data: Any) -> Any:
        """`node: {...}` is the common case — one node is one defect."""
        if isinstance(data, dict) and "node" in data and "nodes" not in data:
            data = dict(data)
            data["nodes"] = [data.pop("node")]
        return data


class Package(BaseModel):
    """One versioned bundle of semantics, self-demonstrating via its examples.

    `requires` lets a package depend on and extend others — exact versions only,
    so a pin (direct or transitive) means the same thing forever. No ranges, no
    resolver algebra: organic innovation favors fork-or-republish over dependency
    SAT solving. Extension needs no machinery beyond precedence: redefining a
    dependency's kind or re-implementing a contract name already wins for whoever
    sits nearer in the closure.

    `examples` prove the rules pass on sound data; `counter_examples` prove they
    fire on unsound data. A guard must ship the evidence that it guards.

    `demonstrations` are the same obligation for the third kind of knowledge:
    a contract called on a stated tree state, with the answer it must give.
    Vocabulary is prose a reader judges; rules and solvers are claims a machine
    can check, and nothing that can be checked ships here unchecked.
    """

    name: str
    version: str
    description: str = ""
    publisher: str = ""
    requires: list[PackageRef] = Field(default_factory=list)
    vocabulary: list[KindDef] = Field(default_factory=list)
    rules: list[Rule] = Field(default_factory=list)
    solvers: list[SolverDef] = Field(default_factory=list)
    examples: list[Node] = Field(default_factory=list)
    counter_examples: list[CounterExample] = Field(default_factory=list)
    # None, not []: `_canonical` excludes None, so a package published before this
    # field existed serializes byte-identically and keeps its digest. A schema
    # addition must not silently re-hash content nobody edited — every lock in every
    # consumer pins these bytes, and "the meaning drifted" is the one thing a digest
    # exists to say. Every read is `package.demonstrations or []`.
    demonstrations: list[Demonstration] | None = None
    # Proofs of formulas (quern.derivation): each derives a module's formula from equations
    # sources state, checked as algebra, and holds the module to it. Data, checked by the
    # gate with the `derivation` extra; None like demonstrations, so digests stay as they were.
    derivations: list[dict[str, Any]] | None = None
    # A collection's record of its members (quern.collection.Member): who published each and
    # where the candidate came from. Its pins are its `requires`. None like the two above.
    members: list[dict[str, Any]] | None = None
    # ... and of the candidates it left out because the base carries what they said
    # (quern.collection.Retired): merged word for word, or their kinds replaced by the base's.
    retired: list[dict[str, Any]] | None = None


def package_digest(package: Package) -> str:
    """The package's content identity: sha256 of its canonical serialization.

    Deliberately NOT a hash of the stored file's bytes. Storage and transport
    mangle bytes without changing meaning — text-mode writes translate newlines
    per platform, git checkouts rewrite them per .gitattributes — and an identity
    that flips when a file crosses an OS boundary would report drift where there
    is none. Re-parse, re-serialize, hash that: the digest names the semantics,
    wherever and however they are stored.
    """
    return hashlib.sha256(_canonical(package).encode("utf-8")).hexdigest()


def _canonical(package: Package) -> str:
    return package.model_dump_json(indent=2, exclude_none=True)


def read_text(path: Path) -> str | None:
    """Every character quern takes from the world arrives here — and `None` when there is
    nothing at `path`.

    Absence is folded in deliberately rather than left to a separate `exists()`. It is an
    ANSWER, and one the tape has to carry: a boundary that recorded only the contents would
    send a replay back to the real filesystem to ask whether the file was there, which is the
    one question a replay must never have to ask. One call, one answer, missing included.

    Text and not bytes, equally deliberately: the tape can represent a string exactly, and
    a `bytes` result would be recorded as an opaque repr — replayable in appearance only.
    Everything quern reads through this door is UTF-8 JSON. The one thing that is not is a
    wasm blob, and that limit is recorded in the ledger rather than papered over here."""
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    """The write half, parents included so the caller has no second effect to declare.

    `write_bytes` of the UTF-8 encoding, never `write_text`: the latter would translate `\\n`
    to `\\r\\n` on Windows, and these bytes are the ones a content digest is taken over — a
    pin that changed meaning by platform would defeat the entire point of the digest."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


LATEST = "latest.json"


class Library:
    """Directory-backed registry: packages/<name>/<version>.json + blobs/, and per name an
    optional latest.json, the version a follower moves to."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)

    @property
    def blob_dir(self) -> Path:
        return self.root / "blobs"

    def _path(self, name: str, version: str) -> Path:
        safe = "".join(c if (c.isalnum() or c in "-_.") else "-" for c in name)
        safev = "".join(c if (c.isalnum() or c in "-_.") else "-" for c in version)
        return self.root / "packages" / safe / f"{safev}.json"

    def list(self) -> list[tuple[str, list[str]]]:
        pdir = self.root / "packages"
        if not pdir.exists():
            return []
        out = []
        for d in sorted(p for p in pdir.iterdir() if p.is_dir()):
            versions = sorted(f.stem for f in d.glob("*.json") if f.name != LATEST)
            if versions:
                out.append((d.name, versions))
        return out

    def get(self, name: str, version: str) -> Package | None:
        raw = read_text(self._path(name, version))
        return None if raw is None else Package.model_validate_json(raw)

    def latest(self, name: str) -> PackageRef | None:
        """The version of `name` the registry points at as its newest, with its digest
        (`packages/<name>/latest.json`, written by `quern collect`); None when it points at
        none. A pointer, not a pin: a consumer that follows it moves its lock to it, and
        the lock stays exact."""
        raw = read_text(self._path(name, "latest"))
        if raw is None:
            return None
        return PackageRef(name=name, **json.loads(raw))

    def set_latest(self, ref: PackageRef) -> None:
        """Point `latest` at `ref`, which must carry its digest and be in this library."""
        if not ref.sha256:
            raise ValueError(f"{ref.name}@{ref.version} carries no sha256: latest points at content")
        held = self.get(ref.name, ref.version)
        if held is None or package_digest(held) != ref.sha256:
            raise ValueError(f"{ref.name}@{ref.version} sha256:{ref.sha256[:12]}… is not in this "
                             "library: latest points at a version it holds")
        write_text(self._path(ref.name, "latest"),
                   json.dumps({"version": ref.version, "sha256": ref.sha256}, indent=2) + "\n")

    def publish(self, package: Package, wasm_blobs: dict[str, bytes]) -> list[str]:
        """Validate and store; returns the proof log. `wasm_blobs` maps solver
        names to modules (their hashes go in the stored descriptors)."""
        for s in package.solvers:
            if s.name in wasm_blobs:
                s.blob = save_blob(self.blob_dir, wasm_blobs[s.name])
        if package.version == "latest":
            raise ValueError(f"{package.name}@latest: 'latest' is the registry's pointer at a "
                             "version, not a version")
        log = validate_package(package, self.blob_dir, self)

        path = self._path(package.name, package.version)
        raw = read_text(path)
        if raw is not None:
            existing = Package.model_validate_json(raw)
            if existing.model_dump() != package.model_dump():
                raise ValueError(
                    f"{package.name}@{package.version} already exists with different "
                    "content — versions are immutable, publish a new one")
        else:
            write_text(path, _canonical(package))
        log.append(f"digest sha256:{package_digest(package)} — a pin carrying it "
                   "freezes this meaning across libraries, not just this one")
        return log

    def resolve(self, tree: Quern, strict: bool = True,
                check_clashes: bool = True) -> list[Package]:
        """The pinned packages and their dependency closure, in deterministic
        order: each pin followed depth-first by its requires, already-seen
        skipped — so a package precedes its dependencies and `effective`'s
        precedence fold makes the extender win over what it extends.

        A dangling reference (pin or require) raises when strict — a silent hole
        in the semantics is worse than an error — as does a diamond conflict
        (two exact versions of one name in the closure) and a hash-bearing ref
        whose library content digests differently: the version string says the
        semantics are the pinned ones, the bytes say otherwise, and serving them
        anyway would be exactly the silent drift the hash exists to catch. Read
        paths may pass strict=False to keep serving while tree_package reports
        the hole; there the first version encountered wins and a mismatched
        package is skipped like a missing one.

        Strict, it also refuses a name two unrelated packages define that the
        tree does not settle (`clashes`). Locking and syncing pass
        check_clashes=False: they move and verify bytes and never see the tree's
        `prefer`, so the clash is judged where the tree is composed."""
        out: list[Package] = []
        chosen: dict[str, str] = {}

        def visit(ref: PackageRef, via: str) -> None:
            if ref.sha256:
                pinned = self.get(ref.name, ref.version)
                if pinned is not None and package_digest(pinned) != ref.sha256:
                    if strict:
                        raise ValueError(
                            f"{ref.name}@{ref.version} ({via}) is not the content "
                            f"pinned: the library holds sha256:"
                            f"{package_digest(pinned)[:12]}…, the pin says "
                            f"{ref.sha256[:12]}… — same name, different meaning; "
                            "repin what you actually mean")
                    return
            if ref.name in chosen:
                if chosen[ref.name] != ref.version and strict:
                    raise ValueError(
                        f"diamond conflict: {ref.name}@{chosen[ref.name]} and "
                        f"{ref.name}@{ref.version} ({via}) are both in the "
                        "closure — exact versions only, republish against one")
                return
            pkg = self.get(ref.name, ref.version)
            if pkg is None:
                if strict:
                    raise ValueError(f"{ref.name}@{ref.version} ({via}) "
                                     "is not in the library")
                return
            chosen[ref.name] = ref.version
            out.append(pkg)
            for req in pkg.requires:
                visit(req, f"required by {ref.name}@{ref.version}")
        for ref in tree.packages:
            visit(ref, "pinned")
        if strict and check_clashes:
            problems = clashes(tree, out)
            if problems:
                raise ValueError("; ".join(problems))
        return out

    def effective(self, tree: Quern, strict: bool = True) -> Quern:
        """A composed copy where package semantics apply, the tree's own always
        winning, then the package the tree prefers for a name, then the extender
        over what it requires. Strict, a clash nothing settles is refused (in
        `resolve`); non-strict, for read paths that must keep serving, the package
        met first in the closure wins and the clash is left for a strict path to
        report.

        A kind entry that `extends` does not win whole: it waits for the next definition
        of its kind in the closure, which is the one beneath it, and the kind in force
        is that definition with the entry's additions (`quern.tree.extended`). Strict, an
        entry left waiting when the closure ends is refused."""
        eff = tree.model_copy(deep=True)
        taken = {"kind": {k.kind for k in eff.vocabulary}, "rule": {r.name for r in eff.rules},
                 "calculation": {s.name for s in eff.solvers}}
        lists = {"kind": eff.vocabulary, "rule": eff.rules, "calculation": eff.solvers}
        waiting = {k.kind for k in eff.vocabulary if k.extends}
        for pkg in self.resolve(tree, strict=strict):
            for category, name, item in _named(pkg):
                wanted = tree.prefer.get(name)
                if wanted and wanted != pkg.name:
                    continue
                if category == "kind" and name in waiting:
                    at = next(i for i, k in enumerate(eff.vocabulary) if k.kind == name)
                    eff.vocabulary[at] = extended(item, eff.vocabulary[at])
                    if not item.extends:
                        waiting.discard(name)
                    continue
                if name in taken[category]:
                    continue
                lists[category].append(item)
                taken[category].add(name)
                if category == "kind" and item.extends:
                    waiting.add(name)
        if strict and waiting:
            raise ValueError(
                f"kind(s) {', '.join(sorted(waiting))} extend a kind that no package "
                "beneath defines: an entry that `extends` adds to a kind a required "
                "package defines, so require the package that defines it or drop the flag")
        return eff


def _named(pkg: Package):
    """(category, name, item) for every name a package defines."""
    for k in pkg.vocabulary:
        yield "kind", k.kind, k
    for r in pkg.rules:
        yield "rule", r.name, r
    for s in pkg.solvers:
        yield "calculation", s.name, s


def clashing_names(tree: Quern, packages: list[Package]) -> set[str]:
    """The names two unrelated packages among `packages` both define and the tree does
    not define itself — the names a `prefer` entry may settle."""
    return {name for name, _a, _b, _category in _unrelated(tree, packages)}


def _unrelated(tree: Quern, packages: list[Package]):
    """(category:name, a, b) for each name two packages define with neither requiring
    the other, the tree not defining it itself; one pair per name."""
    requires = {p.name: {r.name for r in p.requires} for p in packages}

    def below(name: str) -> set[str]:
        seen: set[str] = set()
        stack = list(requires.get(name, ()))
        while stack:
            n = stack.pop()
            if n not in seen:
                seen.add(n)
                stack.extend(requires.get(n, ()))
        return seen

    own = {"kind": {k.kind for k in tree.vocabulary}, "rule": {r.name for r in tree.rules},
           "calculation": {s.name for s in tree.solvers}}
    owners: dict[tuple[str, str], list[str]] = {}
    for pkg in packages:
        for category, name, _ in _named(pkg):
            owners.setdefault((category, name), []).append(pkg.name)
    for (category, name), pkgs in owners.items():
        if len(pkgs) < 2 or name in own[category]:
            continue
        pairs = [(a, b) for i, a in enumerate(pkgs) for b in pkgs[i + 1:]
                 if b not in below(a) and a not in below(b)]
        if pairs:
            yield name, pairs[0][0], pairs[0][1], category


def clashes(tree: Quern, packages: list[Package]) -> list[str]:
    """What composing `packages` into `tree` would settle by accident: a kind, rule or
    calculation name two of them define when neither requires the other (directly or
    through its own requires) and the tree neither defines the name itself nor
    `prefer`s one of them — and every `prefer` entry that settles no such clash, or
    names a package that does not define the name. Empty when nothing is left to pin
    order."""
    problems: list[str] = []
    clashing: set[str] = set()
    for name, a, b, category in _unrelated(tree, packages):
        clashing.add(name)
        if name not in tree.prefer:
            problems.append(
                f"{category} '{name}' is defined by both {a} and {b}, and neither requires "
                f"the other: make one require the other, or say which this tree uses with "
                f"prefer={{'{name}': '<package>'}}")
    defined: dict[str, set[str]] = {}
    for pkg in packages:
        for _category, name, _ in _named(pkg):
            defined.setdefault(name, set()).add(pkg.name)
    for name, pkg in tree.prefer.items():
        if pkg not in defined.get(name, set()):
            problems.append(f"prefer names {pkg} for '{name}', which {pkg} does not define")
        elif name not in clashing:
            problems.append(f"prefer for '{name}' settles nothing: no two unrelated packages "
                            f"this tree pins define it; drop it")
    return problems


def lock_refs(library: Library, pins: list[PackageRef]) -> list[PackageRef]:
    """The flattened dependency closure of `pins`, every entry hash-bearing —
    what a lockfile records. Exact names, exact versions, exact bytes: a lock
    that leaves any of the three open is not a lock."""
    closure = library.resolve(Quern(packages=pins), check_clashes=False)
    return [PackageRef(name=p.name, version=p.version, sha256=package_digest(p))
            for p in closure]


def consume(root: Path, registry: Path | str | None = None,
            ) -> tuple[Library, list[PackageRef]]:
    """Everything a consumer does at load, in one call: read `root/quern.lock`,
    sync `root/.quern/library` from the first reachable registry (the explicit
    argument, else $QUERN_REGISTRY) with the proof re-run, and hand back the
    cache with the locked refs — ready for `Quern(packages=...)` + `effective`.

    No registry reachable is not an error: the last synced cache serves, and
    `effective` verifies the digests against it either way — offline never
    means unverified. An empty lock IS an error; consuming nothing is a
    mistake, not a state.
    """
    refs = read_lock(root / "quern.lock")
    if not refs:
        raise ValueError(f"nothing locked in {root} — `quern pin name@version` "
                         "against a registry first")
    cache = Library(root / ".quern" / "library")
    reg = registry or os.environ.get("QUERN_REGISTRY")
    if reg and Path(reg).exists():
        sync(Library(Path(reg)), cache, refs)
    return cache, refs


PUBLIC_REGISTRY = "https://raw.githubusercontent.com/xag/quern-registry/main"


def fetch_text(url: str) -> str | None:
    """The other door text enters by: a registry read over HTTP(S). `None` when the address
    holds nothing (404), as `read_text` answers for a missing file; any other failure raises.
    Text, for the reason `read_text` gives: a package descriptor is UTF-8 JSON."""
    import urllib.error
    import urllib.request

    try:
        with urllib.request.urlopen(url, timeout=30) as answer:
            return answer.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


class RemoteLibrary(Library):
    """A registry read over HTTP(S): `<url>/packages/<name>/<version>.json`, as a git host
    serves a registry repo's raw files. Read-only, and it lists nothing: a reader asks for
    the versions it pinned. Solver blobs are bytes and are not fetched; a package that
    carries one is synced from a registry directory instead."""

    def __init__(self, url: str) -> None:
        self.url = url.rstrip("/")
        self.root = Path(".")  # unused: every read goes to the url

    @property
    def blob_dir(self) -> Path:
        raise ValueError(f"{self.url} is read over HTTP, which fetches no solver blob: sync a "
                         "package that carries one from a registry directory")

    def list(self) -> list[tuple[str, list[str]]]:
        raise ValueError(f"{self.url} is read over HTTP and lists nothing: ask for a pinned version")

    def get(self, name: str, version: str) -> Package | None:
        rel = self._path(name, version).relative_to(self.root).as_posix()
        raw = fetch_text(f"{self.url}/{rel}")
        return None if raw is None else Package.model_validate_json(raw)

    def latest(self, name: str) -> PackageRef | None:
        rel = self._path(name, "latest").relative_to(self.root).as_posix()
        raw = fetch_text(f"{self.url}/{rel}")
        return None if raw is None else PackageRef(name=name, **json.loads(raw))

    def publish(self, package: Package, wasm_blobs: dict[str, bytes]) -> list[str]:
        raise ValueError(f"{self.url} is read over HTTP: publish into a registry checkout and push it")

    def set_latest(self, ref: PackageRef) -> None:
        raise ValueError(f"{self.url} is read over HTTP: point latest in a registry checkout and push it")


def cache_dir() -> Path:
    """Where `require` keeps what it fetched: $QUERN_CACHE, else ~/.cache/quern/library."""
    return Path(os.environ.get("QUERN_CACHE") or Path.home() / ".cache" / "quern" / "library")


def require(ref: PackageRef, registry: Path | str | None = None) -> Package:
    """A pinned package, for code that needs one when it is imported: an installed Python
    package that builds on a registry package names it by its pin and gets it here, instead
    of carrying a copy of it. The pin must carry its sha256.

    Served from the cache (`cache_dir()`) when it holds the pinned content; else synced into
    it, the proof re-run and its requires with it, from `registry`, else $QUERN_REGISTRY,
    else the public registry over HTTPS. A path is a registry directory, a URL one served
    over HTTP(S). Offline with a cache that holds it is not an error."""
    if not ref.sha256:
        raise ValueError(f"{ref.name}@{ref.version} carries no sha256: a package is required "
                         "by its pin, digest included")
    cache = Library(cache_dir())
    held = cache.get(ref.name, ref.version)
    if held is not None and package_digest(held) == ref.sha256:
        return held
    source = str(registry or os.environ.get("QUERN_REGISTRY") or PUBLIC_REGISTRY)
    sync(RemoteLibrary(source) if source.startswith(("http://", "https://")) else Library(Path(source)),
         cache, [ref])
    return cache.get(ref.name, ref.version)


def read_lock(path: Path) -> list[PackageRef]:
    """The lockfile's refs — the flattened, hash-bearing closure `lock_refs`
    computed. Missing file means nothing locked, not an error: the caller
    decides whether an empty lock is a state or a mistake."""
    raw = read_text(path)
    if raw is None:
        return []
    return [PackageRef.model_validate(e) for e in json.loads(raw)["packages"]]


def read_follow(path: Path) -> list[str]:
    """The collections the lockfile follows (`quern follow`): the names whose newest registry
    version `quern sync` moves the lock to. Missing file or key means none."""
    raw = read_text(path)
    if raw is None:
        return []
    return list(json.loads(raw).get("follow", []))


def write_lock(path: Path, refs: list[PackageRef], follow: list[str] | None = None) -> None:
    """Write the lock: the refs, and the collections it follows when there are any. A caller
    that rewrites the refs alone (`pin`) passes `follow=read_follow(path)` to keep them."""
    lock: dict[str, Any] = {"packages": [r.model_dump(exclude_none=True) for r in refs]}
    if follow:
        lock["follow"] = list(follow)
    write_text(path, json.dumps(lock, indent=2) + "\n")


def sync(source: Library, dest: Library, refs: list[PackageRef]) -> list[str]:
    """Materialize `refs` (and their solver blobs) from one library into another,
    hash-verified — the consumer half of the channel: registry in, local cache out.

    Every ref must carry its sha256; resolve refuses any whose source content
    digests differently. Entry into `dest` is through `publish` and nowhere
    else, so the proof gate re-runs on the consumer's machine — a registry is
    trusted for transport, not for validation. Dependencies are published
    first (publish resolves requires against `dest`), and a re-sync of already
    materialized content is the identical-republish no-op.
    """
    hashless = [r for r in refs if not r.sha256]
    if hashless:
        raise ValueError("refusing to sync without content pins: "
                         + ", ".join(f"{r.name}@{r.version}" for r in hashless)
                         + " carry no sha256 — a lock is exact or it is not a lock")
    closure = source.resolve(Quern(packages=refs), check_clashes=False)  # verifies every pinned hash
    log: list[str] = []
    done: set[tuple[str, str]] = set()

    def emit(pkg: Package) -> None:
        if (pkg.name, pkg.version) in done:
            return
        done.add((pkg.name, pkg.version))
        for req in pkg.requires:
            dep = source.get(req.name, req.version)
            if dep is not None:  # a dangling require already raised in resolve
                emit(dep)
        for s in pkg.solvers:
            if s.blob:
                save_blob(dest.blob_dir, load_blob(source.blob_dir, s.blob))
        dest.publish(pkg, {})
        log.append(f"{pkg.name}@{pkg.version} sha256:{package_digest(pkg)[:12]}… "
                   "synced, proof re-run")
    for pkg in closure:
        emit(pkg)
    return log


def validate_package(package: Package, blob_dir: Path,
                     library: Library | None = None) -> list[str]:
    """The publish gate: a package must demonstrate itself.

    Every rule must be *exercised* by the package's own examples (at least one
    binding) and pass on all of them; every solver blob must exist, hash true and
    export the ABI. The examples run against the package's dependency closure —
    the chain's vocabulary, rules and solvers in scope, the package's own on top —
    so a package that extends another proves itself in the semantics it will
    actually live in, and its examples must satisfy the layers beneath too.

    Vocabulary is checked for the one thing about it that is not prose: every kind
    must be instantiated by an example, or declare `convention=True` and then be
    instantiated by nothing at all. The flag is a claim, not an exemption — held both
    ways, because an opt-out anyone could flip reads like a check while being none.

    Examples alone prove only that a rule does not fire on sound data. A rule that
    guards nothing passes them identically to one that guards everything, so a
    `counter_examples` entry — a node the named rule MUST reject — is the evidence
    that the guard guards. Each is staged alone, so the rule has to fail *on that
    node*: a defect elsewhere in the package cannot stand in for the proof. Every
    rule needs one: an unrefuted rule is a claim nothing has ever contradicted.

    Solvers carry the same obligation in the shape their answers take. Every
    executable contract must hold against demonstrations — a tree state, the call,
    the answer — and against at least two that expect *different* answers, since one
    expected number is satisfied by a contract that returns it and nothing else. A
    blob's demonstrations travel in the package; a native's are registered beside its
    implementation (`register_native(..., spec=...)`), because a package cannot be
    allowed to state the proof of code it does not ship.

    A package may also carry `derivations`, proofs of its modules' formulas
    (quern.derivation); each is checked here, which needs the `derivation` extra.

    Raises ValueError with the first failure (ImportError naming the extra when a
    derivation is to be checked without it); returns the proof log when
    everything holds.
    """
    log: list[str] = []

    # An example that `extends` a node a required package's examples define is judged
    # together with it: the node beneath with the example's additions (`compose`), so a
    # package may complete another's node and prove only what it adds. One that extends
    # nothing beneath is refused, as a kind entry that extends nothing is.
    closure: list[Package] = []
    if package.requires:
        if library is None:
            raise ValueError("the package declares requires but there is no "
                             "library to resolve them against")
        closure = library.resolve(Quern(packages=package.requires))  # dangling / diamond raise here
    beneath: list[Node] = []
    for pkg in reversed(closure):   # the base first, each layer's examples over it
        beneath = compose(beneath, pkg.examples, strict=False)

    def staged(nodes: list[Node], what: str) -> list[Node]:
        try:
            laid = compose(beneath, nodes)
        except ValueError as e:
            raise ValueError(f"{what}: {e}") from e
        ids = {n.id for n in nodes}
        return [n.model_copy(deep=True) for n in laid if n.id in ids]

    examples = staged(package.examples, "an example")
    refuting = [(ce, staged(ce.nodes, f"the counter-example for rule '{ce.rule}'"))
                for ce in package.counter_examples]

    # --- the first kind of knowledge ---------------------------------------------
    #
    # What a kind MEANS is prose and a reader judges it; no gate can pretend to. What
    # is mechanical is whether anything in the package IS one — and that is the exact
    # failure the whole gate exists against, a word entering the library with no
    # referent. A namespace entry says so with `convention`, and pays for the licence
    # by being held to it: say a kind is a convention and nothing may be one.
    instantiated: set[str] = set()
    for node in examples:
        _collect_kinds(node, instantiated)
    in_counter: set[str] = set()
    for _ce, nodes in refuting:
        for node in nodes:
            _collect_kinds(node, in_counter)

    conventions = [k.kind for k in package.vocabulary if k.convention]
    for kind in conventions:
        where = ("an example" if kind in instantiated else
                 "a counter-example" if kind in in_counter else None)
        if where:
            raise ValueError(
                f"kind '{kind}' is declared a convention — a namespace its contracts "
                f"hang prose on, which no node is — but {where} in this package is one. "
                "Either it is a node kind and the flag is wrong, or the node is")
    undemonstrated = sorted({k.kind for k in package.vocabulary
                             if not k.convention} - instantiated)
    if undemonstrated:
        raise ValueError(
            f"{len(undemonstrated)} kind(s) that no example is: "
            f"{', '.join(undemonstrated)}. A word with no referent is what a private "
            "vocabulary is made of — ship a node that is one, or mark the entry "
            "`convention=True` if nothing ever should be")
    if package.vocabulary:
        log.append(
            f"{len(package.vocabulary) - len(conventions)} kind(s) instantiated by the "
            f"package's examples"
            + (f"; {len(conventions)} convention(s) held to naming nothing: "
               + ", ".join(conventions) if conventions else ""))

    said = check_messages(package)
    if said:
        log.append(said)

    if package.rules and not package.examples:
        raise ValueError("a package with rules must carry examples that exercise them")

    named = {r.name for r in package.rules}
    for ce in package.counter_examples:
        if ce.rule not in named:
            raise ValueError(f"counter-example names rule '{ce.rule}', which this "
                             "package does not define")

    stage = Quern(vocabulary=package.vocabulary, rules=package.rules,
                solvers=package.solvers, packages=package.requires)
    if package.requires:
        log.append("closure: " + ", ".join(f"{p.name}@{p.version}" for p in closure)
                   + " staged beneath the package's own semantics")
        stage = library.effective(stage)  # an entry that extends nothing raises here
        extending = [n.id for n in package.examples if n.extends]
        if extending:
            log.append(f"{len(extending)} example(s) extend a node the closure's examples define, "
                       "judged with it: " + ", ".join(extending))
    else:
        alone = sorted(k.kind for k in package.vocabulary if k.extends)
        if alone:
            raise ValueError(
                f"kind(s) {', '.join(alone)} extend a kind of a required package, and "
                "this package requires none: require the package that defines the kind "
                "or drop the flag")
    stage.root.children = examples
    # a rule that calls a module this package ships is answered by that module, as a
    # demonstration of it is: a rule proven with no way to run what it calls is unproven
    runner = _blob_runner({s.name: s for s in package.solvers}, blob_dir)
    results = run_rules(stage, solver_runner=runner)
    exercised = {r.rule for r in results}
    for rule in package.rules:
        if rule.name not in exercised:
            raise ValueError(f"rule '{rule.name}' is never exercised by the "
                             "package's examples — prove it or drop it")
    failing = [r for r in results if not r.ok]
    if failing:
        f = failing[0]
        raise ValueError(f"rule '{f.rule}' fails on the package's own example "
                         f"@ '{f.node}'{f' ({f.detail})' if f.detail else ''}")
    if package.rules:
        log.append(f"{len(package.rules)} rule(s) exercised by "
                   f"{len(package.examples)} example(s), all pass")

    # The other half of the proof: each counter-example is staged ALONE, so the rule
    # it names must reject THAT node. A rule that fires on something else in the
    # package cannot borrow the credit.
    refuted: list[str] = []
    for ce, nodes in refuting:
        stage.root.children = nodes
        outcomes = run_rules(stage, solver_runner=runner)
        # Only a broken verdict refutes: a rule that reads a fact the counter-example
        # lacks, or cannot run, has said nothing about the defect it is meant to reject.
        mine = [r for r in outcomes if r.rule == ce.rule]
        caught = [r for r in mine if r.verdict == "broken"]
        if not caught:
            unjudged = next((r for r in mine if r.verdict in ("absent", "error")), None)
            why = (f"it cannot judge it ({unjudged.detail})" if unjudged
                   else "it passes there" if mine
                   else "the rule does not even bind to that node")
            defect = ce.because or "its own counter-example"
            raise ValueError(f"counter-example for rule '{ce.rule}' is not refuted — "
                             f"{why}. A rule that cannot reject {defect} guards nothing")
        refuted.append(f"{ce.rule} @ {caught[0].node}"
                       + (f" ({ce.because})" if ce.because else ""))
    if refuted:
        log.append(f"{len(refuted)} rule(s) refuted by their counter-example(s): "
                   + ", ".join(refuted))
    unproven = sorted(named - {ce.rule for ce in package.counter_examples})
    if unproven:
        raise ValueError(
            f"{len(unproven)} rule(s) carry no counter-example, so nothing shows they "
            f"reject anything: {', '.join(unproven)}. Every rule here passes its "
            "examples; so does '1 == 1'. Ship the node each one must refuse")

    # --- the third kind of knowledge -------------------------------------------------
    #
    # Rules answer to examples and counter-examples. Solvers answered to nothing: a
    # contract shipped on its prose, and every gate reading `solve(...) == 0` trusted
    # it. These are the worked cases that make a contract checkable, and the split is
    # the boundary's, not a convenience: a blob is content, so its proof travels with
    # it in the package; a native is the host's own code, so its proof is registered
    # beside that code and no republication of the package can soften it.
    by_contract: dict[str, list[Demonstration]] = {}
    for dem in (package.demonstrations or []):
        by_contract.setdefault(dem.contract, []).append(dem)
    declared = {s.name for s in package.solvers}
    for contract in by_contract:
        if contract not in declared:
            raise ValueError(f"demonstration names contract '{contract}', which this "
                             "package does not declare")

    for s in package.solvers:
        if s.medium != "wasm":
            # Presentation or instructions: content-addressed, never executed here, and
            # never a source of derived values. There is no answer to demonstrate.
            load_blob(blob_dir, s.blob)  # exists + hashes true
            log.append(f"artifact '{s.name}' ({s.medium}) @ {s.blob[:12]}… stored — "
                       "serves experience/guidance, never derived values")
            continue

        if s.native:
            if s.name not in NATIVE:
                raise ValueError(
                    f"'{s.name}' is declared native but nothing is registered under "
                    "that name in this process — the package claims a capability this "
                    "install does not have. Import the module that registers it, or "
                    "ship the contract as wasm")
            spec = NATIVE_SPEC.get(s.name, [])
            if not spec:
                raise ValueError(
                    f"native contract '{s.name}' registers no spec — it runs outside "
                    "the sandbox on the host's own clock and answers gates that decide "
                    "whether work is safe to act on, on nothing but its description. "
                    "Pass `spec=` to register_native")
            cases = spec + by_contract.get(s.name, [])
            _demonstrate(s.name, cases, stage, runner, log,
                         source=f"{len(spec)} registered beside the implementation"
                                + (f" + {len(by_contract[s.name])} from the package"
                                   if s.name in by_contract else ""))
            continue

        blob = load_blob(blob_dir, s.blob)  # exists + hashes true
        _check_abi(blob, s.name)
        cases = by_contract.get(s.name, [])
        if not cases:
            raise ValueError(
                f"solver '{s.name}' meets the ABI and demonstrates nothing — the ABI "
                "says it is callable, not that it is right. Ship a demonstration: a "
                "tree state, the call, and the answer it must give")
        _demonstrate(s.name, cases, stage, runner, log,
                     source=f"{len(cases)} from the package")

    # A derivation proves a module's formula from equations sources state: each step is
    # checked as algebra and the module is held to what was derived (quern.derivation,
    # which needs the `derivation` extra and says so when it is missing).
    if package.derivations:
        from .derivation import in_package

        calcs = {}
        for s in package.solvers:
            if s.medium == "wasm" and not s.native and is_calc(load_blob(blob_dir, s.blob)):
                calcs[s.name] = lambda *point, name=s.name: runner(None, name, list(point))
        for d in package.derivations:
            log.append(in_package(d, calcs))
    return log


def _demonstrate(contract: str, cases: list[Demonstration], stage: Quern,
                 runner, log: list[str], source: str) -> None:
    """Run one contract's demonstrations, refusing vacuity first.

    A single expected answer is no evidence: a contract returning that number
    unconditionally satisfies it exactly as well as one that computes. Two distinct
    answers is the least that can tell them apart — the same argument counter-examples
    make for rules, one level down."""
    distinct = {_expectation_key(d) for d in cases}
    if len(distinct) < 2:
        only = cases[0].expect if cases[0].expect is not None else cases[0].expect_proposals
        raise ValueError(
            f"every demonstration of '{contract}' expects the same answer ({only!r}) — "
            "a contract that returns it unconditionally passes all of them. Demonstrate "
            "a case that answers differently")
    failures = check_demonstrations(cases, stage, runner)
    if failures:
        raise ValueError(f"contract '{contract}' fails its own demonstration — "
                         + "; ".join(failures))
    scenarios = ", ".join(d.because for d in cases if d.because)
    log.append(f"contract '{contract}': {len(cases)} demonstration(s) hold ({source})"
               + (f" — {scenarios}" if scenarios else ""))


_LANGUAGE_TAG = re.compile(r"[a-z]{2,3}(-[A-Za-z0-9]{2,8})*")


def check_messages(package: Package) -> str:
    """Hold what a package's kinds and rules say to people (`tree.Messages`) to the one
    thing about it that is mechanical: every pattern is a Fluent pattern, and every
    language of an item says the same messages with the same variables. A translation
    that drops a sentence, or a variable the reader fills, is refused here rather than
    found by somebody reading a blank. Whether the words are right is a reader's to judge.

    Raises ValueError on the first failure; returns a proof-log line ('' when the
    package says nothing to people)."""
    from fluent.syntax import FluentParser, ast as fl
    from fluent.syntax.visitor import Visitor

    parser = FluentParser(with_spans=False)

    def variables(where: str, pattern: str) -> set[str]:
        res = parser.parse(f"m = {pattern}\n")
        bad = [e for e in res.body if isinstance(e, fl.Junk)]
        if bad or len(res.body) != 1:
            why = "; ".join(a.message for e in bad for a in e.annotations) or "not one message"
            raise ValueError(f"{where} is not a Fluent pattern: {why}")
        found: set[str] = set()

        class Vars(Visitor):
            def visit_VariableReference(self, node):
                found.add(node.id.name)
                self.generic_visit(node)

        Vars().visit(res.body[0])
        return found

    items = [(f"kind '{k.kind}'", k.messages) for k in package.vocabulary if k.messages] \
        + [(f"rule '{r.name}'", r.messages) for r in package.rules if r.messages]
    languages: set[str] = set()
    for what, messages in items:
        shape: dict[str, dict[str, set[str]]] = {}
        for lang, said in messages.items():
            if not _LANGUAGE_TAG.fullmatch(lang):
                raise ValueError(f"{what}: '{lang}' is not a language tag (fr, en, pt-BR)")
            shape[lang] = {mid: variables(f"{what}, {lang}, '{mid}'", p) for mid, p in said.items()}
        first, *rest = sorted(shape)
        for lang in rest:
            if set(shape[lang]) != set(shape[first]):
                odd = sorted(set(shape[lang]) ^ set(shape[first]))
                raise ValueError(f"{what}: {first} and {lang} do not say the same messages ({', '.join(odd)})")
            for mid in shape[first]:
                if shape[lang][mid] != shape[first][mid]:
                    raise ValueError(
                        f"{what}, '{mid}': {first} fills {sorted(shape[first][mid])} and {lang} fills "
                        f"{sorted(shape[lang][mid])} - a translation says the same thing with the same blanks")
        languages |= set(shape)
    if not items:
        return ""
    return (f"{len(items)} item(s) say what they mean to people in {', '.join(sorted(languages))}: "
            "every language the same messages with the same variables")


def _collect_kinds(node: Node, acc: set[str]) -> None:
    acc.add(node.kind)
    for child in node.children:
        _collect_kinds(child, acc)


def _expectation_key(dem: Demonstration):
    if dem.expect is not None:
        return ("n", round(dem.expect, 9))
    if dem.expect_error is not None:
        return ("e", dem.expect_error)
    return ("p", tuple(sorted(
        (str(p.get("path", "")), str(p.get("param", "")), float(p.get("value", 0.0)))
        for p in (dem.expect_proposals or []))))


def _blob_runner(solvers: dict[str, SolverDef], blob_dir: Path):
    """Call a packaged wasm contract the way the host does — same payload, same fuel,
    same output validation — so a demonstration proves the module a caller will meet.

    A demonstration's `args` reach it as the host's two: the path first, then an
    optional dict of the named params `params_doc` documents. A module of the numeric
    ABI (it exports `calc`) is given the args as its numbers and answers a number."""
    def run(tree, name: str, args: list[Any]) -> dict[str, Any] | float:
        s = solvers.get(name)
        if s is None or s.medium != "wasm" or not s.blob:
            raise SolverError(f"no runnable wasm module for contract '{name}'")
        blob = load_blob(blob_dir, s.blob)
        if is_calc(blob):
            return run_calc(blob, args, fuel=s.fuel)
        path = str(args[0]) if args else ""
        params = args[1] if len(args) > 1 and isinstance(args[1], dict) else {}
        node = get_node(tree, path)
        if node is None:
            raise SolverError(f"no node at '{path}' to slice for '{name}'")
        return run_solver(load_blob(blob_dir, s.blob),
                          {"path": path, "slice": node.model_dump(exclude_none=True),
                           "params": params}, fuel=s.fuel)
    return run


def _check_abi(wasm: bytes, name: str) -> None:
    import wasmtime

    try:
        engine = wasmtime.Engine()
        module = wasmtime.Module(engine, wasm)
    except Exception as e:
        raise ValueError(f"solver '{name}' is not a valid wasm module: {e}") from e
    exports = {e.name: e for e in module.exports}
    for needed in () if CALC in exports else ("memory", "alloc", "run"):
        if needed not in exports:
            raise ValueError(f"solver '{name}' does not export '{needed}' — "
                             "the ABI is memory/alloc/run, or calc alone")
    if module.imports:
        raise ValueError(f"solver '{name}' declares imports — the sandbox "
                         "provides none, it could never instantiate")


def solver_blob(user_dir: Path, library: Library, sha: str) -> bytes:
    """A solver's code, wherever it lives: the user's own store first, then the
    shared library."""
    try:
        return load_blob(user_dir, sha)
    except SolverError:
        return load_blob(library.blob_dir, sha)
