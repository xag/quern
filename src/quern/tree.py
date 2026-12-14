"""The generic backend substrate: a node tree where semantics are data.

One structural concept — the node. A node has a free-text `kind` (an étiquette, not
a class: nothing in this module branches on it), parameters whose every number is a
unit- and provenance-carrying Quantity, named `links` to other nodes, a generic
`payload` for domain-typed content (a geometry package puts shapes there; another
domain puts whatever it defines), free-form `meta`, and children. What a kind
*means* lives in the tree's `vocabulary`, what must hold in its `rules`, what
computes in its `solvers` — all written and read through the same API as the tree.

The core interprets none of the payload: shapes, rendering and geometric checks
live entirely in the `quern.geometry` package, reached — like any domain — through
the rule language's one bridge, solve('geometry/…', …). Nodes are addressed by
slash paths ("parent/child/leaf"), so a client edits a branch without
resending the tree.

Every verb here runs against the `TreeStore` protocol — the structural contract
`Quern` satisfies in memory and `quern.store.SqliteStore` satisfies with indexes on
disk — so the same model serves a hundred-node design and a hundred-thousand-line
bill without changing a call site.
"""

from __future__ import annotations

import sys
from typing import Any, Iterable, Iterator, Literal, Protocol

from pydantic import BaseModel, Field, model_validator

from .expr import Absent, Bindings, Read, compile_expr
from .provenance import Quantity
from .solver import SolverDef, path_allowed

# Payload keys that predate the generic `payload` field; folded in for back-compat,
# exactly like Quantity.tolerance_mm. The core still assigns them no meaning.
_LEGACY_PAYLOAD_KEYS = ("shape", "transform")

# The reserved structural verbs: link names the core reads (unlike every other link
# name, whose meaning is domain data). They are *verbs a consumer branches on*, not
# nouns a domain names — the only kind of meaning the substrate is allowed to fix.
EXPECTED = "expected"          # meta KEY PREFIX: `expected:<rule>` -> why that rule is
#                                RED here on purpose. The second reserved meta name,
#                                beside roll.AMENDED, and the same discipline: it names
#                                exactly what it excuses and goes stale the moment that
#                                stops being true. The rule rides in the KEY, not the
#                                value, where AMENDED puts its digest — because a node
#                                has exactly one digest and can be red under several
#                                rules at once, and because meta is str -> str, so a
#                                list has nowhere to live.

SUPERSEDES = "supersedes"      # A links supersedes->[B]: A replaces B; B is not current
DERIVED_FROM = "derived_from"  # A links derived_from->[B]: A was computed from B (lineage)
USES = "uses"                  # A links uses->[D]: A is a usage of definition D; A
#                                resolves through D (params, kind); first target is
#                                the primary definition, later targets are alternates


class Node(BaseModel):
    """One line of the tree: a component, an assembly, or anything the vocabulary defines."""

    id: str
    kind: str = ""   # free label — meaning lives in the tree vocabulary, not here
    name: str = ""
    params: dict[str, Quantity] = Field(default_factory=dict)
    links: dict[str, list[str]] = Field(default_factory=dict)  # name -> node paths
    meta: dict[str, str] = Field(default_factory=dict)
    payload: dict[str, Any] = Field(default_factory=dict)  # domain content, opaque here
    children: list[Node] = Field(default_factory=list)
    # A node that adds to the node at its path a layer beneath defines (a required package's
    # example, a store's base), carrying only what it adds: see `extended_node`. None, not
    # False, so a node written before this field existed serializes as it did.
    extends: bool | None = None

    @model_validator(mode="before")
    @classmethod
    def _fold_legacy_payload(cls, data: Any) -> Any:
        """Pre-`payload` nodes carried `shape`/`transform` as top-level fields; move
        them into `payload` so old stores load and the core stays payload-agnostic."""
        if isinstance(data, dict) and any(k in data for k in _LEGACY_PAYLOAD_KEYS):
            data = dict(data)
            payload = dict(data.get("payload") or {})
            for k in _LEGACY_PAYLOAD_KEYS:
                if k in data:
                    payload[k] = data.pop(k)
            data["payload"] = payload
        return data

    def child(self, cid: str) -> Node | None:
        return next((c for c in self.children if c.id == cid), None)


class OperationDef(BaseModel):
    """One capability a kind affords: a name bound to a solver contract that makes
    sense on nodes of that kind. Pure data — the core stores, validates and serves
    it; only hosts and agents interpret it (resolve `contract` against the
    effective solvers and execute through the existing verbs, e.g. tree_solve).
    `medium` names how the capability is carried — 'wasm' compute today; a free
    label so richer media stay data too. The moment the core branches on an
    operation name, a noun has leaked back in."""

    contract: str                  # the solver name the operation resolves to
    description: str = ""
    params_doc: dict[str, str] = Field(default_factory=dict)
    medium: str = "wasm"


# What a kind or a rule says to a person who is not reading its prose: {language tag:
# {message id: pattern}}, each pattern a WHOLE sentence in Fluent syntax
# (projectfluent.org), whose variables are filled only with an entry's own text or a
# number - never with another message. A sentence is never assembled from terms, because
# assembling one builds a language's grammar into the code that glues it: "remplacée par
# « {$by} »" agrees with a decision and "remplacé par « {$by} »" with a debt, so each kind
# owns its own. Plural and gender are the pattern's own business, through Fluent's
# selectors. The ids are the vocabulary's and its readers' to agree on (the core names
# none); publication holds every language of an item to the same ids with the same
# variables, so a translation can be missing a sentence only by not existing. None, not
# {}, so a package that predates the field keeps its digest.
Messages = dict[str, dict[str, str]]


class KindDef(BaseModel):
    """One vocabulary entry: what a `kind` means, in prose the next client reads.

    This is where semantics live — registered at runtime, per tree, by whoever
    designs there. `params` and `links` document the names a node of this kind is
    expected to carry ("depth: how deep, in mm", "separates: the two it divides").
    `operations` binds the kind to capabilities — what can be computed wherever a
    node means this, discovered with the slice like the rest of the vocabulary.

    `section` says nodes of this kind are branches of the tree and not claims: a
    heading the brief and the navigator open, whose children are the entries. A
    ledger of two hundred entries reads as ten branches with a count each instead
    of one list; a rule binds beneath a section exactly as it does anywhere. None
    rather than False for the same digest reason as `convention` below.

    `convention` says this entry names a namespace and not a shape a node can have:
    it exists so a package's contracts have somewhere to hang their prose, and no
    node is ever one. It is the one thing about a kind that publication can check,
    and it is checked BOTH ways — a kind that is not a convention must be
    instantiated by an example, and a kind that says it is one must be instantiated
    by nothing. That symmetry is the whole point: an escape hatch anybody could flip
    would be worth less than no check, because it would read as a check. None rather
    than False so a package that predates the field serializes unchanged and keeps
    its digest.

    `messages` is what the kind says to a person, per language: see `Messages`.

    `refs` says which payload fields hold the name of another node: a dotted path in
    the payload, read as `payload()` reads it (a segment that meets a list is applied
    to each element), mapped to the branch the name is found under -
    `{"citations.source": "sources"}` reads `citations[i].source == "smith-2020"` as
    the node `sources/smith-2020`, and `""` takes the value as a whole path. A tree
    that refers to nodes from its payload states which fields do so here, rather than
    have a reader guess from a string that happens to match an id. The navigator shows
    such a value as the node it names; `quern owed` implies the rule that it names one.
    None rather than an empty dict for the digest reason given for `convention`.

    `edge` names two of the kind's links, the one it leaves from and the one it goes to:
    a node of this kind is a connection between their targets - a transition between
    two states - and a viewer draws it as an arrow from the first target to the second,
    labelled with the node's name, where it would otherwise draw the node and both its
    links. None for the digest reason above.

    `fields` documents the names a node of this kind is expected to carry in its payload,
    as `params` and `links` document theirs ("held_by: who holds it"). A rule reads the
    names with `declared(kind, 'fields')`. None rather than an empty dict for the digest
    reason above, and so that a kind which says nothing of its payload is told apart from
    one that says its payload has no field.

    `extends` says this entry adds to the kind of the same name that a package beneath it
    defines (a package the entry's package requires, or, for a tree's own entry, a package
    the tree pins): the kind in force is that definition with this entry's params, links,
    fields, refs and operations added to it, this entry's winning for a name both give, and
    its description after the other's. Without it an entry replaces the kind beneath it
    whole, as it always did, so a layer that adds one link to a kind had to state the kind
    again. An entry that extends a kind nothing beneath it defines is refused where the
    composition is strict. None for the digest reason above.

    `replaces` names a kind this entry retires: the base's owner, having judged that two
    kinds of a collection's members said one thing, publishes the base version that keeps
    one and says here which other it stands for. `quern collect` then leaves out the member
    that defined the old name, and `quern rebase` moves a member's rules and examples from
    the old kind to this one, through the gate. None for the digest reason above.
    """

    kind: str
    description: str
    params: dict[str, str] = Field(default_factory=dict)
    links: dict[str, str] = Field(default_factory=dict)
    operations: dict[str, OperationDef] = Field(default_factory=dict)
    convention: bool | None = None
    section: bool | None = None
    messages: Messages | None = None
    refs: dict[str, str] | None = None
    edge: tuple[str, str] | None = None
    fields: dict[str, str] | None = None
    extends: bool | None = None
    replaces: str | None = None


def extended(base: KindDef, ext: KindDef) -> KindDef:
    """`base` with what the entry `ext` adds to it (`KindDef.extends`): the params, links,
    fields, refs and operations of both, `ext`'s for a name both give; `base`'s description
    then `ext`'s; `ext`'s messages and edge when it gives them. What the kind is stays
    `base`'s to say (convention, section), and the result extends further only when `base`
    itself does."""
    def both(a, b):
        return None if a is None and b is None else {**(a or {}), **(b or {})}

    return KindDef(
        kind=base.kind,
        description="\n\n".join(d for d in (base.description, ext.description) if d),
        params=both(base.params, ext.params), links=both(base.links, ext.links),
        operations=both(base.operations, ext.operations),
        convention=base.convention, section=base.section,
        messages=ext.messages if ext.messages is not None else base.messages,
        refs=both(base.refs, ext.refs),
        edge=ext.edge if ext.edge is not None else base.edge,
        fields=both(base.fields, ext.fields), extends=base.extends,
        replaces=ext.replaces if ext.replaces is not None else base.replaces)


def extended_node(base: Node, ext: Node, strict: bool = True, at: str = "") -> Node:
    """`base` with what the node `ext` adds to it (`Node.extends`), as `extended` composes a kind
    with an entry that extends it: the params, payload keys and meta of both, `ext`'s for a name
    both give; each link's targets, `base`'s then `ext`'s not already there; `ext`'s name when it
    gives one; `base`'s kind, which `ext` may repeat and may not change; the children composed
    (`compose`), so a child that extends adds to the child of that id and a child that does not
    stands beside or in place of it. The result extends further only when `base` itself does.
    `at` is the node's path, for the refusals."""
    here = f"{at}/{ext.id}" if at else ext.id
    if ext.kind and base.kind and ext.kind != base.kind:
        raise ValueError(f"'{here}' extends a node of kind '{base.kind}' and says it is a "
                         f"'{ext.kind}': an extension adds to a node and does not re-kind it")
    links = {name: list(targets) for name, targets in base.links.items()}
    for name, targets in ext.links.items():
        held = links.setdefault(name, [])
        held.extend(t for t in targets if t not in held)
    return Node(id=base.id, kind=base.kind or ext.kind, name=ext.name or base.name,
                params={**base.params, **ext.params}, links=links, meta={**base.meta, **ext.meta},
                payload={**base.payload, **ext.payload},
                children=compose(base.children, ext.children, strict=strict, at=here),
                extends=base.extends)


def compose(below: list[Node], above: list[Node], strict: bool = True, at: str = "") -> list[Node]:
    """The nodes `above` laid over the nodes `below`, by id: one that extends adds to the node of its
    id beneath (`extended_node`); one that does not stands in its place, whole, as a kind entry
    without the flag replaces the kind beneath; one whose id nothing beneath has is added after
    them. A node that extends nothing beneath is refused when `strict`, kept as it is when not.
    The order is `below`'s, then the additions in `above`'s order. `at` is the parent's path."""
    out = list(below)
    where = {n.id: i for i, n in enumerate(out)}
    for node in above:
        i = where.get(node.id)
        if i is None:
            if node.extends and strict:
                here = f"{at}/{node.id}" if at else node.id
                raise ValueError(
                    f"'{here}' extends a node that nothing beneath defines: a node that `extends` "
                    "adds to a node a required package's examples or a store's base holds at its "
                    "path, so require the package that defines it or drop the flag")
            where[node.id] = len(out)
            out.append(node)
        elif node.extends:
            out[i] = extended_node(out[i], node, strict=strict, at=at)
        else:
            out[i] = node
    return out


class Rule(BaseModel):
    """A solver defined at runtime and capitalized in the store, like vocabulary.

    `expr` is a boolean expression in the safe rule language (arithmetic,
    comparisons, and/or/not, and geometry functions over realized branches:
    volume(p), bbox_w/d/h(p), z_min/z_max(p), clearance(a, b), param(p, name)).
    Scope: `kind` runs the rule once per node of that kind (its params are in
    scope, `self` is its path); `path` pins it to one branch; neither = global.
    No predefined semantics: the rule carries its own meaning in `description`.
    `messages` is what it says to a person, per language (`Messages`): most often the
    sentence shown where it does not hold.
    """

    name: str
    expr: str
    description: str = ""
    kind: str | None = None
    path: str | None = None
    messages: Messages | None = None


class Demonstration(BaseModel):
    """A contract called on a stated tree state, with the answer it MUST give.

    Rules have examples and counter-examples; solvers had nothing. A contract shipped
    with prose and no worked case is the same vacuity a `1 == 1` rule is — worse, in
    fact, because a gate reading `solve('grounding/untrusted', self) == 0` cannot tell
    a contract that counts guesses from one that returns 0 unconditionally, and the
    gate goes green either way. This is the missing evidence: the state, the call, the
    answer.

    `nodes` is a tree state, not one node, for the same reason a counter-example's is
    — most contracts are relational, and a call staged without what it reads answers
    the wrong question convincingly.

    `args` are the arguments after the tree, exactly as a rule's `solve(name, ...)`
    passes them: the path first for most contracts, then whatever the contract's
    `params_doc` names.

    The answer is `expect` for a contract that counts or measures, `expect_proposals`
    for one that proposes values, `expect_error` for a state it must REFUSE to answer
    for — a substring its complaint has to contain. Refusal is an answer and the one
    most often left to chance: a gate pointed at a node that no longer exists should
    say so, and whether it says so or quietly returns zero is the difference between a
    red gate and a green one that means nothing. Exactly one, because a demonstration
    that states none proves nothing and one that states two is two demonstrations
    wearing one coat.

    `because` names the scenario. It is what the proof log reports and what a later
    reader checks the contract against, and it is how a demonstration set is read as
    what it should be: the scenarios someone anticipated, listed, so the next reader
    can see which ones they did not.
    """

    contract: str
    nodes: list[Node] = Field(default_factory=list)
    args: list[Any] = Field(default_factory=list)
    expect: float | None = None
    # How far the answer may be from `expect`: a worked case taken from a publication is
    # printed to a few digits, and the contract answers with all of them. None (an answer
    # equal to within 1e-9) keeps the digest of every demonstration written before this.
    tolerance: float | None = None
    expect_proposals: list[dict[str, Any]] | None = None
    expect_error: str | None = None
    because: str = ""

    @model_validator(mode="after")
    def _exactly_one_expectation(self) -> "Demonstration":
        stated = (self.expect is not None) + (self.expect_proposals is not None) \
            + (self.expect_error is not None)
        if stated != 1:
            raise ValueError(
                f"demonstration of '{self.contract}' must state exactly one of "
                "`expect` (a number it answers), `expect_proposals` (the values it "
                f"proposes) or `expect_error` (a state it refuses); it states {stated}")
        return self


class PackageRef(BaseModel):
    """A pin on a library package: this tree uses `name` at exactly `version`.
    Frozen deployments stay coherent because the pin, not the library head,
    decides what semantics apply here — a lockfile, one line at a time.

    `sha256`, when present, pins the *content* and not just the name: the digest
    of the package's canonical serialization, checked at resolve time. Versions
    are immutable within one library, but nothing makes two libraries agree —
    ledger@0.1.0 here and ledger@0.1.0 there can be different bytes, and a rule
    whose meaning drifts turns a red gate green silently. A name-only pin trusts
    whichever library it happens to face; a hash-bearing pin notices."""

    name: str
    version: str
    sha256: str | None = None


class Quern(BaseModel):
    """A design tree plus the semantics that give it meaning — vocabulary
    (what kinds are), rules (what must hold) and solvers (code that computes over
    branches, sandboxed), all data, all written through the same API as the tree.
    `packages` pins library packages whose semantics apply here too; the tree's
    own entries always win over package ones.

    `prefer` says which package's definition of a name this tree uses when two
    packages it pins both define that name (a kind, a rule or a calculation) and
    neither requires the other — `{"piece": "furniture-design"}`. Without it such
    a clash is refused rather than settled by pin order (quern.library). Every
    entry must settle a clash that exists; one that settles nothing is refused too.

    A Quern is also the in-memory `TreeStore`: the methods below are the structural
    protocol a scaled store (`quern.store.SqliteStore`) implements with indexes on
    disk. The free functions further down delegate here, so every call site works
    over either — scale is a choice of store, never a change of model."""

    vocabulary: list[KindDef] = Field(default_factory=list)
    rules: list[Rule] = Field(default_factory=list)
    solvers: list["SolverDef"] = Field(default_factory=list)
    packages: list[PackageRef] = Field(default_factory=list)
    prefer: dict[str, str] = Field(default_factory=dict)  # name -> the package whose definition wins
    root: Node = Field(default_factory=lambda: Node(id="tree"))

    def get(self, path: str, depth: int | None = None) -> Node | None:
        """The live node at `path` (mutations stick). `depth` is a hydration hint
        for stores that load lazily; live in-memory nodes are already whole."""
        node = self.root
        for seg in _segs(path):
            node = node.child(seg)
            if node is None:
                return None
        return node

    def set(self, path: str, data: dict[str, Any]) -> Node:
        """Create or update the node at `path`. Given fields replace those fields
        (children included — edit a child by addressing it, not by resending
        lists); missing intermediate nodes are created as bare groups."""
        segs = _segs(path)
        if not segs:
            raise ValueError("the root is not editable — address a child path")
        node = self.root
        for seg in segs[:-1]:
            nxt = node.child(seg)
            if nxt is None:
                nxt = Node(id=seg)
                node.children.append(nxt)
            node = nxt
        leaf = node.child(segs[-1])
        data = _fold_payload(data, leaf.payload if leaf is not None else {})
        if leaf is None:
            leaf = Node(id=segs[-1], **data)
            node.children.append(leaf)
        else:
            patched = leaf.model_copy(update={
                k: _coerce(Node, k, v) for k, v in data.items()})
            node.children[node.children.index(leaf)] = patched
            leaf = patched
        return leaf

    def delete(self, path: str) -> Node:
        segs = _segs(path)
        if not segs:
            raise ValueError("the root is not deletable")
        parent = self.get("/".join(segs[:-1]))
        target = parent.child(segs[-1]) if parent is not None else None
        if target is None:
            raise ValueError(f"no node at '{path}'")
        parent.children.remove(target)
        return target

    def walk(self, under: str = "", kind: str | None = None):
        """(path, node) for the node at `under` (when it is not the root — the
        root is an anchor, not a result) and every node beneath it; with `kind`,
        those of that kind alone, in the same order. A reader after one kind says
        so: a store on disk then reads only those nodes (SqliteStore's kind index)
        where reading every node to keep a few costs the whole tree each time."""
        start = self.get(under)
        if start is None:
            return
        anchor = "/".join(_segs(under))
        if anchor and (kind is None or start.kind == kind):
            yield anchor, start
        for found in _iter_paths(start, anchor):
            if kind is None or found[1].kind == kind:
                yield found

    def paths(self, under: str = "", kind: str | None = None) -> list[str]:
        """The paths `walk(under, kind)` would give, without the nodes: for a reader
        that wants where the nodes are and not what they say, which a store on disk
        answers from its index without reading one."""
        return [p for p, _ in self.walk(under, kind)]

    def children(self, path: str) -> list[str]:
        """Ids of the direct children at `path`, in order ([] when absent)."""
        node = self.get(path)
        return [c.id for c in node.children] if node is not None else []

    def backlinks(self, name: str, target: str) -> list[str]:
        """Paths of every node whose link `name` names `target` — the reverse
        index behind supersession, where-used and lineage invalidation."""
        return sorted(p for p, n in _iter_paths(self.root, "")
                      if target in n.links.get(name, []))

    def find(self, query: str | None = None, kind: str | None = None,
             has_param: str | None = None, links_to: str | None = None,
             under: str = "", current_only: bool = False,
             payload: dict[str, Any] | None = None,
             limit: int = 20) -> list[tuple[str, Node]]:
        """Search the tree instead of walking it — see `find_nodes`."""
        start = self.get(under)
        if start is None:
            return []
        q = query.lower() if query else None
        stale = _superseded_set(self) if current_only else None
        out: list[tuple[str, Node]] = []

        def visit(node: Node, path: str) -> None:
            if len(out) >= limit:
                return
            if path:  # the root is an anchor, not a result
                if ((q is None or q in haystack(node))
                        and (kind is None or node.kind == kind)
                        and (has_param is None or has_param in node.params)
                        and (links_to is None
                             or any(links_to in v for v in node.links.values()))
                        and (payload is None or payload_matches(node, payload))
                        and (stale is None or path not in stale)):
                    out.append((path, node))
            for c in node.children:
                visit(c, f"{path}/{c.id}" if path else c.id)

        visit(start, under.strip("/"))
        return out


class TreeStore(Protocol):
    """The structural contract behind every tree verb: what a thing must expose to
    be navigated, edited, searched and rule-checked. `Quern` satisfies it in memory;
    `quern.store.SqliteStore` satisfies it with indexes on disk. Every free function
    in this module takes either — pass whichever fits the tree's size."""

    vocabulary: list[KindDef]
    rules: list[Rule]
    solvers: list["SolverDef"]
    packages: list[PackageRef]

    def get(self, path: str, depth: int | None = None) -> Node | None: ...
    def set(self, path: str, data: dict[str, Any]) -> Node: ...
    def delete(self, path: str) -> Node: ...
    def walk(self, under: str = "", kind: str | None = None) -> Iterator[tuple[str, Node]]: ...
    def paths(self, under: str = "", kind: str | None = None) -> list[str]: ...
    def children(self, path: str) -> list[str]: ...
    def backlinks(self, name: str, target: str) -> list[str]: ...
    def find(self, query: str | None = None, kind: str | None = None,
             has_param: str | None = None, links_to: str | None = None,
             under: str = "", current_only: bool = False,
             payload: dict[str, Any] | None = None,
             limit: int = 20) -> list[tuple[str, Node]]: ...


# --- path addressing ----------------------------------------------------------
#
# The free functions are the historical (and still canonical) surface; each
# delegates to the TreeStore protocol, so they serve a Quern and a scaled store
# alike. New code may call the methods directly; nothing forces either style.

def get_node(tree: Quern | TreeStore, path: str) -> Node | None:
    return tree.get(path)


def _strings(value: Any) -> Iterator[str]:
    """Every string inside a payload value, however nested. Numbers, booleans and
    None are not prose and are not yielded — "7" should not find a count of 7."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _strings(v)


def haystack(node: Node) -> str:
    """The prose a `query` searches, lower-cased: id, name, kind, meta values, every
    string in the payload (nested lists and dicts included) and every param's
    `source`. Payload and sources joined on 2026-09-05 (#51): an external identifier
    or a definition lives in the payload, and a node that only its payload names
    resolved to nothing — the string a practitioner arrives with is the one that
    was not searched. Both stores search this and nothing else, so they agree."""
    return " ".join([node.id, node.name, node.kind, *node.meta.values(),
                     *_strings(node.payload),
                     *(q.source for q in node.params.values() if q.source)]).lower()


def payload_matches(node: Node, want: dict[str, Any]) -> bool:
    """Does the node's payload hold each named field at one of the stated values?

    The value is matched exactly (a string, a number, a boolean, a nested object),
    or against a list of values, which reads as "any of these" — the two forms
    scoping is written in. A list ALWAYS reads as the alternatives, so a payload
    field that holds a list is not matchable this way; that is the trade, and it is
    the right way round, because scoping by a set of states is what checks do and
    scoping by an exact list is not. Both stores answer through this one function,
    so they cannot disagree; the sqlite store narrows with `json_extract` first and
    then asks here, which only ever drops rows this would reject anyway.

    Top-level payload keys only, and no interpretation: the substrate does not know
    what `state` means, only that a caller named a field and a value. A key the
    payload does not carry reads as None, so `{"state": None}` finds the nodes that
    do not state one — which is the honest reading and the useful one."""
    for key, value in want.items():
        have = node.payload.get(key)
        if isinstance(value, (list, tuple, set)):
            if not any(have == v for v in value):
                return False
        elif have != value:
            return False
    return True


def payload_at(tree: Quern | TreeStore, path: str, field: str, default: Any = None) -> Any:
    """The value at a dotted path in a node's payload — `"state"`, `"record.owner"` —
    for a rule to compare (#45).

    A rule could read params and links and nothing a node's payload holds, so a
    domain whose checks start from a field of the record minted a kind per value of
    it, projected the field into a param when it built the tree, or evaluated the
    check outside quern. This reads the value and hands it to the grammar; what the
    value MEANS is still the domain's, as it is for `payload_matches`.

    A segment that meets a list is applied to every element, and the values come back
    as one flat list: `"steps.owner"` over three steps is the three owners. A field
    the payload does not carry reads as `default` — None unless the rule names one —
    exactly as `payload_matches` reads it, so `payload(self, 'state') == 'Proposed'`
    is false on a node that states nothing rather than an error, and
    `payload(self, 'owner', '') != ''` asks whether one is set."""
    node = tree.get(path, depth=0)
    if node is None:
        return default
    return _walk_payload(node.payload, [s for s in str(field).split(".") if s], default)


def field_at(value: Any, field: str, default: Any = None) -> Any:
    """`payload_at` for a value already in hand — a list element a `some`/`every`
    binding handed the rule: `some(s, payload(self, 'steps'), field(s, 'owner') ==
    'ana')`. The same dotted path, the same mapping over lists, the same default."""
    return _walk_payload(value, [s for s in str(field).split(".") if s], default)


def keys_of(value: Any) -> list[str]:
    """The keys of a mapping, sorted - the links a record holds, the fields of a payload -
    so a rule ranges over what a value carries: `every(l, keys(payload(self, 'links')),
    ...)`. Anything that is not a mapping has none, so a field read with a default
    (`payload(self, 'links', '')`) on a node that states nothing ranges over nothing."""
    return sorted(value) if isinstance(value, dict) else []


def _walk_payload(value: Any, segs: list[str], default: Any) -> Any:
    if not segs:
        return value
    if isinstance(value, list):
        out: list[Any] = []
        for item in value:
            got = _walk_payload(item, segs, default)
            out.extend(got if isinstance(got, list) else [got])
        return out
    if isinstance(value, dict) and segs[0] in value:
        return _walk_payload(value[segs[0]], segs[1:], default)
    return default


def contains(text: Any, part: Any) -> bool:
    """Does `part` occur in `text` — or, over a list, in one of its elements (#60)?

    A rule could compare a string only for equality, so a fixed fragment among
    varying values had no expression, and a param per fragment, set when the tree is
    built, was the only workaround. Over a list an element that is a string is
    searched, and any other element must equal `part`; that is the reading a list of
    payload values wants — `contains(payload(self, 'tags'), 'urgent')`."""
    if isinstance(text, str):
        if not isinstance(part, str):
            raise ValueError("contains: a text is searched for a string")
        return part in text
    if isinstance(text, (list, tuple)):
        return any(contains(t, part) if isinstance(t, str) and isinstance(part, str)
                   else t == part for t in text)
    if text is None:
        return False
    raise ValueError(f"contains: cannot search a {type(text).__name__}")


def find_nodes(tree: Quern | TreeStore, query: str | None = None, kind: str | None = None,
               has_param: str | None = None, links_to: str | None = None,
               under: str = "", current_only: bool = False,
               payload: dict[str, Any] | None = None,
               limit: int = 20, where: str | None = None,
               unjudged: list[str] | None = None) -> list[tuple[str, Node]]:
    """Search the tree instead of walking it: (path, node) pairs matching every
    given filter. `query` is a case-insensitive substring over a node's prose — id,
    name, kind, meta values, the strings in its payload and the sources its params
    cite (see `haystack`); `kind` and `has_param` match exactly; `links_to` matches
    any link target (a path, exact); `payload` matches payload fields exactly —
    `{"state": "Opened"}`, or `{"state": ["Opened", "Proposed"]}` for any of
    several (see `payload_matches`); `under` scopes the search to a branch;
    `current_only` drops nodes some other node supersedes — the "what do we hold
    now?" query. Purely structural — the search knows no more about kinds than the
    tree does; the payload is searched as text by `query` and compared as values by
    `payload`, and interpreted by neither.

    `where` is a condition in the rule grammar, evaluated on each node the other
    filters keep with `self` bound to its path, as a rule bound to a kind is (#75): the
    nodes it holds for are kept. It asks a structural question of the nodes ("which
    have no deadline", "which cite two sources of different standing") without writing
    a rule and reading its failures among every other red. A node the condition reads
    something absent on is not kept, as a rule on it would be absent, and its path is
    appended to `unjudged` when the caller passes a list; a condition that does not
    parse, or fails for another reason, raises ValueError naming the node."""
    if where is None:
        return tree.find(query=query, kind=kind, has_param=has_param,
                         links_to=links_to, under=under, current_only=current_only,
                         payload=payload, limit=limit)
    expr = compile_expr(where)
    env = rule_env(tree)
    out: list[tuple[str, Node]] = []
    for p, n in tree.find(query=query, kind=kind, has_param=has_param,
                          links_to=links_to, under=under, current_only=current_only,
                          payload=payload, limit=sys.maxsize):
        try:
            held = bool(expr.evaluate(env, {"self": p}))
        except Absent:
            if unjudged is not None:
                unjudged.append(p)
            continue
        except Exception as e:
            raise ValueError(f"where: {e} (at '{p}')") from e
        if held:
            out.append((p, n))
            if len(out) >= limit:
                break
    return out


# --- the reserved structural verbs: supersession, lineage and reuse -------------
#
# Three relations the core reads by name, where every other link is opaque data.
# Each answers a question a flat, append-only record cannot without being re-read
# whole: "what do we currently hold?" (supersession), "where did this come from?"
# (lineage) and "what is this an instance of?" (reuse). A node declares them like
# any link; these readers, the `current_only` filter above, and the rule builtins
# (superseded, unsupported, uses, where_used, rollup, tally) are what make them
# load-bearing.

def _superseded_set(tree: Quern) -> set[str]:
    stale: set[str] = set()
    for _, n in _iter_paths(tree.root, ""):
        stale.update(n.links.get(SUPERSEDES, []))
    return stale


def superseders(tree: Quern | TreeStore, path: str) -> list[str]:
    """Paths of nodes that declare (via the reserved `supersedes` link) that they
    replace `path`. Non-empty ⇒ `path` is superseded — no longer current belief."""
    return sorted(tree.backlinks(SUPERSEDES, path))


def is_superseded(tree: Quern | TreeStore, path: str) -> bool:
    """True iff some node supersedes `path`. The current-belief predicate a check or
    query keys on to keep only what still stands."""
    return bool(tree.backlinks(SUPERSEDES, path))


def unsupported(tree: Quern | TreeStore, path: str, rel: str) -> list[str]:
    """Targets of `path`'s `rel` link that no longer stand: superseded, or gone from
    the tree entirely. The symmetric of `is_superseded` — that verb asks whether a
    node still holds, this one asks whether what a node LEANS ON still holds, over
    an arbitrary domain link.

    Structural, like every verb here: the core fixes only that a link is followed
    and its targets tested for currency. What `rel` means — rests_on, licenses,
    refines — is the domain's, and the core reads none of it. Supersession is
    already transitive through this: if B supersedes A and C supersedes B, a node
    resting on A is unsupported, and so is one resting on B.

    Absence counts. A target that resolved yesterday and resolves to nothing today
    was deleted, and a node resting on a hole is in exactly the trouble this verb
    exists to name."""
    node = tree.get(path, depth=0)
    if node is None:
        return []
    return sorted(t for t in node.links.get(rel, [])
                  if tree.get(t, depth=0) is None or is_superseded(tree, t))


def linked(tree: Quern | TreeStore, path: str, rel: str) -> list[str]:
    """Targets of `path`'s `rel` link that resolve — the plain traversal the rule
    grammar lacked (#46: graph domains grew parallel Python checkers because a rule
    could not range over a node's associations at all).

    The mirror of `unsupported`: that verb returns the targets that FAIL, this one
    returns the targets that EXIST, whatever their currency — a rule that wants
    only the living ones says `linked_current`. Structural like every verb here:
    what `rel` means is the domain's, and the core reads none of it. Targets that
    resolve to nothing are dropped, not raised — a dangling link is `unsupported`'s
    finding, and this verb answers what is actually there."""
    node = tree.get(path, depth=0)
    if node is None:
        return []
    return sorted("/".join(_segs(t)) for t in node.links.get(rel, [])
                  if tree.get(t, depth=0) is not None)


def listed(tree: Quern | TreeStore, path: str, rel: str) -> list[str]:
    """`linked`, in the order the node lists its targets: a link whose order is part of
    what it says (the things a passage tells, first to last) is read in that order, where
    `linked` returns the same targets sorted. A target listed twice comes twice, and one
    that resolves to nothing is dropped, both as by `linked`."""
    node = tree.get(path, depth=0)
    if node is None:
        return []
    return ["/".join(_segs(t)) for t in node.links.get(rel, [])
            if tree.get(t, depth=0) is not None]


def link_names(tree: Quern | TreeStore, path: str) -> list[str]:
    """The names of the links a node carries, sorted, whatever they point at: a rule
    ranges over them to ask something of every link the node has (`every(l, links(self),
    dangling(self, l) == 0)`) rather than of the links a vocabulary names."""
    node = tree.get(path, depth=0)
    return sorted(node.links) if node is not None else []


def kind_names(tree: Quern | TreeStore) -> list[str]:
    """The kinds the tree's vocabulary defines, sorted."""
    return sorted({k.kind for k in tree.vocabulary})


def declared(tree: Quern | TreeStore, kind: str, part: str) -> list[str]:
    """The names the vocabulary declares for `kind` under `part` - 'params', 'links' or
    'fields' - sorted: what a node of that kind is expected to carry, for a rule that
    asks whether a node carries anything else. Nothing for a kind the vocabulary does not
    define, for a part it does not state, and for any other `part`."""
    if part not in ("params", "links", "fields"):
        return []
    for k in tree.vocabulary:
        if k.kind == kind:
            return sorted(getattr(k, part) or {})
    return []


def linked_current(tree: Quern | TreeStore, path: str, rel: str) -> list[str]:
    """`linked`, kept to targets that still hold — the form an open-tension rule
    wants: a `contradicts` link to a superseded node is a tension somebody worked,
    and only a link to a CURRENT node is still open."""
    return [t for t in linked(tree, path, rel) if not is_superseded(tree, t)]


def reach(tree: Quern | TreeStore, path: str, rel: str) -> list[str]:
    """Every node reachable from `path` over `rel`, to any depth (#64): the node's own
    targets first, then theirs, each once, cycles cut, and the node itself left out. A
    relation that nests - a member of a group that is part of a larger group - is
    checked one hop deep with `linked`, and the grammar has no recursion to go further.

    Structural like `linked`, which each hop is: what `rel` means is the domain's."""
    return _reach(path, lambda p: linked(tree, p, rel))


def reach_current(tree: Quern | TreeStore, path: str, rel: str) -> list[str]:
    """`reach` over living hops only: each hop is a `linked_current` hop, so past a
    superseded node the relation no longer holds and nothing beyond it is reached."""
    return _reach(path, lambda p: linked_current(tree, p, rel))


def backlinked(tree: Quern | TreeStore, path: str, rel: str) -> list[str]:
    """Paths of the nodes whose `rel` link names `path`: the symmetric read of `linked`,
    who points at me."""
    return sorted(tree.backlinks(rel, "/".join(_segs(path))))


def reach_by(tree: Quern | TreeStore, path: str, *rels: str) -> list[str]:
    """Every node reachable from `path` by any number of steps, each step following one of
    the links named: `reach` over several links, where a chain mixes them. A name written
    `^rel` is followed backwards, from the target of a `rel` link to the node that holds it
    (a `backlinked` hop), so a premise reaches the conclusion of the argument that lists it
    by `'^premise', 'conclusion'`. Variadic, since the grammar has no list literal.

    The order, the cuts and the start are `reach`'s: a node's own hops first, in the order
    the links are named, then theirs, each node once, cycles cut, and the node itself left
    out, also when a cycle comes back to it. Over one forward link it answers what `reach`
    answers. A name no node holds reaches nothing."""
    return _reach(path, _hops(rels, lambda p, r: linked(tree, p, r),
                              lambda p, r: backlinked(tree, p, r)))


def reach_by_current(tree: Quern | TreeStore, path: str, *rels: str) -> list[str]:
    """`reach_by` over living hops only, as `reach_current` is `reach`'s: no hop, forwards
    or backwards, lands on a superseded node, so nothing beyond one is reached."""
    return _reach(path, _hops(
        rels, lambda p, r: linked_current(tree, p, r),
        lambda p, r: [s for s in backlinked(tree, p, r) if not is_superseded(tree, s)]))


def _hops(rels, forward, backward):
    named = [(r[1:], backward) if r.startswith("^") else (r, forward) for r in rels]
    return lambda p: [t for r, follow in named for t in follow(p, r)]


def _reach(path: str, step) -> list[str]:
    start = "/".join(_segs(path))
    seen, out, frontier = {start}, [], [start]
    while frontier:
        nxt = []
        for p in frontier:
            for t in step(p):
                if t not in seen:
                    seen.add(t)
                    out.append(t)
                    nxt.append(t)
        frontier = nxt
    return out


def states(tree: Quern | TreeStore, path: str, name: str) -> bool:
    """Does the node state this param at all — through its `uses` chain, like every
    param read? The floor predicate a declared param implies (`quern owed`): the
    range or tolerance is the domain's to sharpen, but presence is generable, and
    `param()` raising was the only way to ask before this."""
    return name in resolve_params(tree, path)


def dangling(tree: Quern | TreeStore, path: str, rel: str) -> list[str]:
    """Stored targets of `path`'s `rel` link that resolve to nothing — the floor
    predicate a declared link implies. Narrower than `unsupported` on purpose: a
    superseded target is a worked revision, a MISSING one is a broken record, and
    a link vocabulary like `contradicts` legitimately points at superseded nodes
    while never legitimately pointing at holes."""
    node = tree.get(path, depth=0)
    if node is None:
        return []
    return sorted(t for t in node.links.get(rel, []) if tree.get(t, depth=0) is None)


def ref_targets(node: Node, field: str, under: str) -> list[str]:
    """The paths a node's payload names at `field`, each found under `under`: the
    string values at that dotted path, as `payload()` reads them, joined to the branch.
    A value that is not a non-empty string names nothing and is skipped."""
    got = _walk_payload(node.payload, [s for s in str(field).split(".") if s], None)
    values = got if isinstance(got, list) else [got]
    return ["/".join(_segs(under) + _segs(v)) for v in values
            if isinstance(v, str) and _segs(v)]


def payload_refs(tree: Quern | TreeStore, path: str) -> dict[str, list[str]]:
    """The nodes a node names from its payload, by field, as its kind's `refs`
    declares them - whether or not they exist. Empty for a node whose kind declares
    none, so nothing that merely looks like an id is ever read as one."""
    node = tree.get(path, depth=0)
    if node is None or not node.kind:
        return {}
    kd = next((k for k in tree.vocabulary if k.kind == node.kind), None)
    out: dict[str, list[str]] = {}
    for field, under in ((kd.refs or {}) if kd is not None else {}).items():
        targets = ref_targets(node, field, under)
        if targets:
            out[field] = targets
    return out


def dangling_ref(tree: Quern | TreeStore, path: str, field: str, under: str) -> list[str]:
    """The paths a node's payload names at `field` under `under` that resolve to
    nothing - the floor predicate a declared payload reference implies, as `dangling`
    is a declared link's. The branch is an argument, not read off the vocabulary, so a
    rule's verdict depends on the node and the targets it names and nothing else."""
    node = tree.get(path, depth=0)
    if node is None:
        return []
    return sorted(t for t in ref_targets(node, field, under) if tree.get(t, depth=0) is None)


def linked_from(tree: Quern | TreeStore, path: str) -> dict[str, list[str]]:
    """Every (link name -> source paths) that names `path`: the whole reverse index
    at one node, domain links and reserved verbs alike. This is what makes a link
    navigable in BOTH directions — `rests_on` says what this leans on; this says
    what leans on it — without the viewer knowing what any link means."""
    out: dict[str, list[str]] = {}
    for p, n in tree.walk(""):
        for name, targets in n.links.items():
            if path in targets:
                out.setdefault(name, []).append(p)
    return {k: sorted(v) for k, v in sorted(out.items())}


def referenced_from(tree: Quern | TreeStore, path: str) -> dict[str, list[str]]:
    """Every (payload field -> source paths) whose value names `path`, over the fields a
    kind declares name a node (`KindDef.refs`): a source is named by the claims whose
    citations cite it. Kept apart from `linked_from`, so a field never reads as a link of
    the same name - `supersedes` above all, which the core reads."""
    declared = {k.kind: k.refs for k in tree.vocabulary if k.refs}
    out: dict[str, list[str]] = {}
    if not declared:
        return out
    for p, n in tree.walk(""):
        for field, under in declared.get(n.kind, {}).items():
            if path in ref_targets(n, field, under):
                out.setdefault(field, []).append(p)
    return {k: sorted(v) for k, v in sorted(out.items())}


def superseded_paths(tree: Quern | TreeStore) -> list[str]:
    """Every path some node supersedes — the not-current set, in one read, so a
    viewer can dim or drop the archaeology without asking per node."""
    stale: set[str] = set()
    for _, n in tree.walk(""):
        stale.update(n.links.get(SUPERSEDES, []))
    return sorted(p for p in stale if tree.get(p, depth=0) is not None)


def _prose_words(value: Any) -> int:
    if isinstance(value, str):
        return len(value.split())
    if isinstance(value, dict):
        return sum(_prose_words(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return sum(_prose_words(v) for v in value)
    return 0


def said_words(tree: Quern | TreeStore, path: str) -> int:
    """Words one read of `path` shows: its name and payload prose, and the name of
    each child. A reader - a person or a model context - opens a tree one level at a
    time and a child by its path, so this is what a vocabulary's budget rule prices:
    each node's read on its own, never a subtree at once. Structural: the core counts
    words and reads none of them."""
    node = tree.get(path, depth=1)
    if node is None:
        return 0
    return (len((node.name or "").split()) + _prose_words(node.payload)
            + sum(len((c.name or "").split()) for c in node.children))


def lineage(tree: Quern | TreeStore, path: str) -> list[str]:
    """What `path` was derived from: the union of its node-level `derived_from` link
    and the `derived_from` of every value it carries. The traversable half of
    provenance — walk it to find what a change upstream should invalidate."""
    node = tree.get(path, depth=0)
    if node is None:
        return []
    refs = set(node.links.get(DERIVED_FROM, []))
    for q in node.params.values():
        refs.update(q.derived_from)
    return sorted(refs)


# --- the reuse verb: definitions and usages --------------------------------------
#
# A node that links uses->[D] is a *usage* of the definition D: it resolves through
# D (params it does not carry itself, its kind when it has none), and expanding the
# tree descends into D's children in its place. This is the relation a bill of
# materials calls part reuse — one definition, many occurrences — kept a verb: the
# core fixes only *that* resolution reads through the link. What the multiplier
# param is called ('qty', 'strands'), what a definition is ('part', 'detail') stays
# the domain's, passed in as data.

def definition(tree: Quern | TreeStore, path: str) -> str | None:
    """The path `path` resolves through: the first target of its reserved `uses`
    link that exists in the tree (later targets are alternates). None when the node
    has no `uses` link — or none of its targets exist, a dangling reference
    `explode(strict=True)` refuses and a rule can flag."""
    node = tree.get(path, depth=0)
    if node is None:
        return None
    for target in node.links.get(USES, []):
        if tree.get(target, depth=0) is not None:
            return "/".join(_segs(target))
    return None


def users(tree: Quern | TreeStore, path: str) -> list[str]:
    """Paths of every usage of the definition at `path` — where-used, the symmetric
    of `definition`, exactly as `superseders` is the symmetric of a supersession."""
    return sorted(tree.backlinks(USES, path))


def resolve_params(tree: Quern | TreeStore, path: str) -> dict[str, Quantity]:
    """The effective params of a node: its own, then — for names it does not
    carry — its definition's, following `uses` chains cycle-safely. Usage always
    overrides definition: precedence, never merge magic."""
    out: dict[str, Quantity] = {}
    seen: set[str] = set()
    p: str | None = "/".join(_segs(path))
    while p is not None and p not in seen:
        seen.add(p)
        node = tree.get(p, depth=0)
        if node is None:
            break
        for name, q in node.params.items():
            out.setdefault(name, q)
        p = definition(tree, p)
    return out


def _resolved_kind(tree: Quern | TreeStore, path: str) -> str:
    """A node's kind, read through its definition when it declares none itself."""
    seen: set[str] = set()
    p: str | None = "/".join(_segs(path))
    while p and p not in seen:
        seen.add(p)
        node = tree.get(p, depth=0)
        if node is None:
            return ""
        if node.kind:
            return node.kind
        p = definition(tree, p)
    return ""


class Occurrence(BaseModel):
    """One line of the instantiated tree: `node` occurring at the virtual position
    `path`, `factor` deep in multiplicity. The occurrence path is a display/grouping
    key, not an addressable node — usages graft their definition's children under
    their own path, so it names a position that exists only in the expansion."""

    path: str
    node: str
    factor: float = 1.0


def explode(tree: Quern | TreeStore, under: str = "", mult: str | None = None,
            strict: bool = True) -> list[Occurrence]:
    """The instantiated tree: every occurrence at or under `under`, usages expanded
    into their definition's children (after their own — local additions stay).

    `mult` names the multiplier param — the domain's noun ('qty', 'strands'),
    passed as data — whose product down the chain is each occurrence's `factor`;
    a node not carrying it counts 1. Params read through `uses` (usage overrides
    definition). A definition that occurs inside its own expansion is a cycle and
    raises; `strict` also refuses a `uses` link none of whose targets exist —
    a silent hole in the structure is worse than an error (pass False to skip
    the hole and keep going)."""
    out: list[Occurrence] = []

    def visit(node_path: str, occ_path: str, factor: float,
              chain: tuple[str, ...]) -> None:
        node = tree.get(node_path, depth=0)
        if node is None:
            return
        if mult is not None:
            q = resolve_params(tree, node_path).get(mult)
            if q is not None:
                factor *= q.value
        out.append(Occurrence(path=occ_path, node=node_path, factor=factor))
        for cid in tree.children(node_path):
            visit(f"{node_path}/{cid}", f"{occ_path}/{cid}", factor, chain)
        d = definition(tree, node_path)
        if d is None:
            if strict and node.links.get(USES):
                raise ValueError(
                    f"'{node_path}' uses {node.links[USES]} but no target exists — "
                    "fix the reference or explode with strict=False")
            return
        if d in chain:
            raise ValueError(
                "cycle: '" + d + "' occurs inside its own expansion ("
                + " -> ".join((*chain, d)) + ")")
        for cid in tree.children(d):
            visit(f"{d}/{cid}", f"{occ_path}/{cid}", factor, (*chain, d))

    anchor = "/".join(_segs(under))
    if anchor:
        visit(anchor, anchor, 1.0, ())
    else:
        for cid in tree.children(""):
            visit(cid, cid, 1.0, ())
    return out


def rollup(tree: Quern | TreeStore, under: str, mult: str, value: str,
           strict: bool = True) -> float:
    """Σ over the expansion of factor × `value`: each occurrence carrying the
    `value` param (through its definition) contributes it, weighted by the product
    of `mult` down its chain. Both names are the domain's — 'qty' × 'cost' is a
    costed bill, 'qty' × 'mass' a mass rollup. The fold is the verb; the nouns
    are arguments."""
    total = 0.0
    for occ in explode(tree, under, mult=mult, strict=strict):
        q = resolve_params(tree, occ.node).get(value)
        if q is not None:
            total += occ.factor * q.value
    return total


def tally(tree: Quern | TreeStore, under: str, kind: str, mult: str,
          strict: bool = True) -> float:
    """Σ of factor over every occurrence of `kind` (read through definitions) in
    the expansion — "how many of these does the product take?", multiplicities
    multiplied through."""
    total = 0.0
    for occ in explode(tree, under, mult=mult, strict=strict):
        if _resolved_kind(tree, occ.node) == kind:
            total += occ.factor
    return total


# --- traces as data: ordering over event subtrees --------------------------------
#
# A scenario is a subtree whose children are events, and rules quantify over it
# like any other slice — so a behavioral claim ("after checkout, the confirmation
# email precedes the charge") is a rule, its exercising scenario is an example,
# and tree_check is the model checker. These are the ordering verbs that make
# such predicates expressible: structural only — document order and sibling
# order. What an 'event' or a 'scenario' *is* stays vocabulary; the grammar never
# grows a domain noun.

def is_before(tree: Quern | TreeStore, a: str, b: str) -> bool:
    """True iff `a` precedes `b` in document order (pre-order walk) — the trace
    predicate. Sibling events compare by child order; nested ones by the walk.
    A path that names nothing raises: an ordering claim over a hole is a broken
    rule, not a passing one."""
    order = {p: n for n, (p, _) in enumerate(tree.walk(""))}
    for p in (a, b):
        if "/".join(_segs(p)) not in order:
            raise ValueError(f"no node at '{p}'")
    return order["/".join(_segs(a))] < order["/".join(_segs(b))]


def _sibling_paths(tree: Quern | TreeStore, path: str) -> tuple[list[str], int]:
    segs = _segs(path)
    if not segs:
        raise ValueError("the root has no siblings")
    pp = "/".join(segs[:-1])
    sibs = [f"{pp}/{cid}" if pp else cid for cid in tree.children(pp)]
    norm = "/".join(segs)
    if norm not in sibs:
        raise ValueError(f"no node at '{path}'")
    return sibs, sibs.index(norm)


def preceding(tree: Quern | TreeStore, path: str, kind: str | None = None) -> list[str]:
    """The sibling paths before `path`, in order — what already happened when it
    occurred, when the parent is a scenario. `kind` filters, read through
    definitions like `tally` reads it."""
    sibs, i = _sibling_paths(tree, path)
    out = sibs[:i]
    return out if kind is None else [s for s in out
                                     if _resolved_kind(tree, s) == kind]


def following(tree: Quern | TreeStore, path: str, kind: str | None = None) -> list[str]:
    """The sibling paths after `path`, in order — the symmetric of `preceding`."""
    sibs, i = _sibling_paths(tree, path)
    out = sibs[i + 1:]
    return out if kind is None else [s for s in out
                                     if _resolved_kind(tree, s) == kind]


def child_index(tree: Quern | TreeStore, path: str) -> int:
    """`path`'s position among its parent's children — sequence indexing."""
    return _sibling_paths(tree, path)[1]


def child_at(tree: Quern | TreeStore, parent: str, i: int) -> str:
    """The path of the `i`-th child of `parent` — the inverse of `child_index`.
    Out of range raises: indexing past the trace is a broken rule."""
    ids = tree.children(parent)
    i = int(i)
    if not 0 <= i < len(ids):
        raise ValueError(f"no child {i} at '{parent}' ({len(ids)} children)")
    pp = "/".join(_segs(parent))
    return f"{pp}/{ids[i]}" if pp else ids[i]


def semantics_at(tree: Quern | TreeStore, path: str, depth: int | None = None) -> dict[str, Any]:
    """The meaning of a slice of the tree, discovered with the slice itself.

    Returns the vocabulary entries for every kind present at `path` (down to
    `depth`) — operations included, so every read answers "what is this, what
    must hold, what can be computed here" — the rules that apply there, and the
    solvers whose declared `reads` cover the slice. A client learns what it is
    looking at exactly as it navigates, the way an MCP tool carries its own
    description. Nothing global to fetch, nothing to know in advance.
    """
    node = tree.get(path, depth)
    if node is None:
        return {}
    kinds: set[str] = set()

    def collect(n: Node, d: int | None) -> None:
        if n.kind:
            kinds.add(n.kind)
        if d is not None and d <= 0:
            return
        for c in n.children:
            collect(c, None if d is None else d - 1)

    collect(node, depth)
    voc = {k.kind: k.model_dump(exclude_defaults=True)
           for k in tree.vocabulary if k.kind in kinds}
    rules = [r.model_dump(exclude_none=True) for r in tree.rules
             if (r.kind in kinds if r.kind is not None else
                 (r.path or "").startswith(path) or path.startswith(r.path or ""))]
    out: dict[str, Any] = {}
    if voc:
        out["kinds"] = voc
    if rules:
        out["rules"] = rules
    # `reads` and how it runs travel with the name: a solver's scope is the first thing
    # that makes it comprehensible ("what may this see?"), and native-vs-wasm is the
    # distinction the whole compute boundary turns on. Deliberately NOT here: params_doc,
    # fuel and the blob sha. This dict rides on every tree_get, which is the hot path for
    # navigation, so it carries what identifies a solver and not what documents it — the
    # contract detail is a tree_solver call away.
    solvers = [{"name": s.name,
                **({"description": s.description} if s.description else {}),
                "native": s.native, "medium": s.medium, "reads": s.reads}
               for s in tree.solvers if path_allowed(s.reads, path)]
    if solvers:
        out["solvers"] = solvers
    undefined = sorted(k for k in kinds if k not in voc)
    if undefined:
        out["undefined_kinds"] = undefined  # meaning nobody wrote down yet
    return out


def set_node(tree: Quern | TreeStore, path: str, data: dict[str, Any]) -> Node:
    """Create or update the node at `path`. Given fields replace those fields
    (children included — edit a child by addressing it, not by resending lists);
    missing intermediate nodes are created as bare groups."""
    return tree.set(path, data)


def _fold_payload(data: dict[str, Any], base_payload: dict[str, Any]) -> dict[str, Any]:
    """Normalise a set_node body: drop id, and fold legacy top-level payload keys
    (shape/transform) into `payload`, merged over the node's existing payload so a
    partial edit never wipes a sibling key."""
    data = dict(data)
    data.pop("id", None)  # the path names the node; ids inside payloads are noise
    payload = {**base_payload, **(data.pop("payload", None) or {})}
    for k in _LEGACY_PAYLOAD_KEYS:
        if k in data:
            v = data.pop(k)
            if v is None:
                payload.pop(k, None)
            else:
                payload[k] = v
    if payload:
        data["payload"] = payload
    return data


def delete_node(tree: Quern | TreeStore, path: str) -> Node:
    return tree.delete(path)


def _segs(path: str) -> list[str]:
    return [s for s in (path or "").split("/") if s]


def _coerce(model: type[BaseModel], field: str, value: Any) -> Any:
    """Validate one field's payload through the model so dicts become models."""
    if value is None:
        return None
    return model.__pydantic_validator__.validate_assignment(
        model.model_construct(), field, value).__dict__[field]


# --- the rule language: solvers as data, evaluated safely -----------------------
#
# A tiny recursive-descent evaluator instead of eval(): rules come from clients at
# runtime on a multi-tenant server, so they get arithmetic, comparisons, booleans,
# string literals and STRUCTURAL builtins only — path/param/children lookups,
# aggregation over lists, and one bridge to meaning: solve('name', ...). Everything
# that interprets content (geometry included) lives behind solve(), as a solver —
# content in the library, or a registered native implementation of a standard
# contract. The grammar never grows a domain function again.

NATIVE: dict[str, Any] = {}  # name -> callable(tree, *args): standard implementations
NATIVE_SPEC: dict[str, list["Demonstration"]] = {}  # ...and what each must answer
NATIVE_READS: dict[str, tuple] = {}  # ...and, when it says, what it reads: (reads, env)


def register_native(name: str, fn, spec: "list[Demonstration] | tuple" = (), *,
                    reads=None, env: "tuple[str, ...] | list[str]" = (),
                    spawns: bool = False, replaces: bool = False) -> None:
    """Install a first-class implementation of a solver contract. The name is the
    contract (e.g. 'geometry/volume'); the callable takes (tree, *args). Natives
    are an optimisation of content, never a semantics of their own: if a native
    disagrees with the contract's reference module, the native is wrong.

    `spec` is the demonstrations this implementation must satisfy, and it is
    registered HERE — beside the code — rather than carried in the package that
    declares the contract. A native is the host's own code running outside the
    sandbox; if its proof travelled in the package, whoever republished the package
    could soften the proof of code they do not ship. Same asymmetry as the rest of
    the boundary: meaning is data, safety is code, and the evidence for trusted code
    is code-side too. The publish gate reads this registry and refuses a native
    contract it cannot see satisfied.

    A name is one contract. Registering it again from another module is refused unless
    that module says `replaces=True`: two packages that happen to pick the same name
    would otherwise have the last import decide which code answers every rule that
    calls it. The same module registering again (a reload, a re-import) is allowed.

    `reads` lets a check keep the native's answers (quern.cache.NativeCache): a function
    of the call's `(tree, *args)` naming the files and directories the call reads that it
    may not open while it runs - state the process loaded earlier - or None when a call
    cannot say; `quern.cache.OPENS_ONLY` when it reads nothing but the tree and what it
    opens. `env` names the environment variables it reads; `spawns` says the processes it
    starts, and what it reaches on the loopback, read nothing `reads` does not name. Without `reads` the native is called on
    every run.
    """
    held = NATIVE.get(name)
    if (held is not None and not replaces
            and getattr(held, "__module__", None) != getattr(fn, "__module__", None)):
        raise ValueError(
            f"native '{name}' is already registered by {getattr(held, '__module__', '?')}; "
            f"{getattr(fn, '__module__', '?')} may take it over only with replaces=True")
    NATIVE[name] = fn
    if spec:
        NATIVE_SPEC[name] = list(spec)
    if reads is not None:
        NATIVE_READS[name] = (reads, tuple(env), bool(spawns))
    else:
        NATIVE_READS.pop(name, None)


def solve_contract(tree: "Quern | TreeStore", name: str, args: list[Any],
                   solver_runner=None, cache=None) -> Any:
    """The one bridge from an expression to meaning, callable outside one.

    A rule's `solve(...)` and a demonstration's call are the SAME call — natives
    first, then the caller's runner — because a demonstration that proved a contract
    through some other door would prove something no rule ever asks for.
    """
    fn = NATIVE.get(name)
    if fn is not None:
        if cache is not None and name in NATIVE_READS:
            reads, env, spawns = NATIVE_READS[name]
            return cache.answer(tree, name, fn, list(args), reads, env, spawns)
        return fn(tree, *args)
    if solver_runner is not None:
        return solver_runner(tree, name, list(args))
    raise ValueError(f"no implementation for solver '{name}' — register a "
                     "native or install a package that carries it")


def _answer_of(result: Any) -> float | None:
    """The number a contract answered, or None if it answered in another shape."""
    if isinstance(result, bool):
        return float(result)
    if isinstance(result, (int, float)):
        return float(result)
    if isinstance(result, dict) and isinstance(result.get("value"), (int, float)):
        return float(result["value"])
    return None


def _proposals_of(result: Any) -> list[tuple[str, str, float]] | None:
    if not isinstance(result, dict) or not isinstance(result.get("proposals"), list):
        return None
    out = []
    for p in result["proposals"]:
        if not isinstance(p, dict):
            return None
        out.append((str(p.get("path", "")), str(p.get("param", "")),
                    float(p.get("value", 0.0))))
    return sorted(out)


def run_demonstration(dem: "Demonstration", base: "Quern | None" = None,
                      solver_runner=None) -> str | None:
    """Stage the demonstration's tree state, make its call, compare. `None` when the
    contract answered what it must; the discrepancy, in words, when it did not.

    The state is staged ALONE — the demonstration's own nodes and nothing else — so a
    contract has to answer for the case named, and cannot borrow a right answer from
    fixtures that happened to be lying around.
    """
    tree = base.model_copy(deep=True) if base is not None else Quern()
    tree.root.children = [n.model_copy(deep=True) for n in dem.nodes]
    try:
        result = solve_contract(tree, dem.contract, list(dem.args), solver_runner)
    except Exception as e:
        if dem.expect_error is not None:
            if dem.expect_error.lower() in str(e).lower():
                return None
            return (f"expected a refusal mentioning {dem.expect_error!r}, "
                    f"got one saying: {e}")
        return f"the call raised: {e}"
    if dem.expect_error is not None:
        return (f"expected the contract to refuse this state (mentioning "
                f"{dem.expect_error!r}); it answered {result!r}")

    if dem.expect is not None:
        got = _answer_of(result)
        if got is None:
            return (f"expected the number {dem.expect:g} but the contract answered "
                    f"in another shape ({type(result).__name__}) — demonstrate a "
                    "proposing contract with `expect_proposals`")
        within = 1e-9 if dem.tolerance is None else abs(dem.tolerance)
        if abs(got - dem.expect) > within:
            if dem.tolerance is None and f"{dem.expect:g}" != f"{got:g}":
                return f"expected {dem.expect:g}, answered {got:g}"
            # the two would print alike, or a tolerance was stated: every digit of both
            return (f"expected {dem.expect!r} to within {within:g}, answered {got!r} — state the "
                    "answer to its last digit, or the `tolerance` a printed value is given to")
        return None

    want = sorted((str(p.get("path", "")), str(p.get("param", "")),
                   float(p.get("value", 0.0))) for p in (dem.expect_proposals or []))
    got_props = _proposals_of(result)
    if got_props is None:
        return ("expected proposals but the contract did not answer in the "
                f"{{diagnostics, proposals}} shape ({type(result).__name__})")
    if got_props != want:
        return f"expected proposals {want}, got {got_props}"
    return None


def check_demonstrations(spec: "list[Demonstration]", base: "Quern | None" = None,
                         solver_runner=None) -> list[str]:
    """Every failure in `spec`, named by scenario. Empty means the contract holds
    against every case anyone anticipated — which is a claim about the cases, not
    about the contract, and reads honestly only because `because` says what each is."""
    out: list[str] = []
    for dem in spec:
        bad = run_demonstration(dem, base, solver_runner)
        if bad is not None:
            scenario = dem.because or f"args={dem.args!r}"
            out.append(f"{dem.contract} ({scenario}): {bad}")
    return out


class RuleResult(BaseModel):
    """One rule's verdict on one node, and — when the run was traced — what the
    expression read to reach it.

    `reads` is empty unless `run_rules(..., trace=True)`, and it is what makes a red
    actionable: `ok=False` says the rule did not hold, the trace says the evaluation
    saw a `state` of "Assigned" and a date of 2026-10-03. It comes from the evaluator
    that produced the verdict, so a reporter never re-runs the sub-expressions to
    recover the numbers — a second pass over the same grammar is a second grammar,
    and it drifts. On a rule that raised, the trace holds what was read BEFORE the
    exception, which is most of the diagnosis.

    `verdict` says which of four things happened. `holds` and `broken` are the rule's
    answer about the node. `absent` is no answer: a fact the rule reads is not there
    (`Absent`), and a reader that took it for `broken` would blame the node for a gap in
    what was recorded, one that took it for `holds` would pass what nobody checked.
    `error` is the rule's own failure (a typo, a function given the wrong type): the
    rule is what needs fixing, not the node. `ok` is True only when the rule held, so a
    reader that knows only `ok` keeps treating every other case as needing a look;
    `detail` carries the reason for the last two."""

    rule: str
    node: str  # the path the rule ran against ("" = global)
    ok: bool
    verdict: Literal["holds", "broken", "absent", "error"] = "holds"
    detail: str = ""
    reads: list[Read] = Field(default_factory=list)


def run_rules(tree: Quern | TreeStore, path: str = "",
              context: dict[str, Any] | None = None,
              solver_runner=None, rules: str | Iterable[str] | None = None,
              trace: bool = False, cache=None, verdicts=None) -> list[RuleResult]:
    """Evaluate every rule that applies at or under `path`.

    `context` is the caller-supplied evaluation payload (feeds, series windows,
    anything) exposed through ctx('key') — the rules see it and nothing else,
    which is what makes an evaluation deterministic and replayable. solve() runs
    against the NATIVE registry first, then `solver_runner(tree, name, args)` if
    the caller wires one (e.g. to the sandboxed WASM machinery) — the tree is
    handed over because a sandboxed module is fed a *slice*, and a runner that
    could not see the tree could not cut one.

    `rules` narrows the run to the rules named — one name or several. The two
    questions a checker asks are "what is wrong" (every rule, every node) and "is
    this still wrong" (one rule, one node, asked by whoever has just done something
    about it), and the second should cost one rule's reads. A name no rule carries
    raises: an empty green would answer the question with a typo.

    `trace` fills each result's `reads` with every call the expression made. Off by
    default because the trace of a whole tree's check is much larger than its
    verdicts, and the calls that matter are the ones behind a line somebody is
    looking at.

    `cache` (quern.cache.NativeCache) keeps the answers of the natives that say what they
    read, and gives one back while all of it is unchanged; without it every native runs.

    `verdicts` (quern.cache.VerdictCache) keeps each rule's verdict on each node, and gives
    it back while everything the rule read there is unchanged (#69); without it every rule
    is judged on every node. A traced run judges everything."""
    out: list[RuleResult] = []
    if cache is not None:
        cache.begin(tree)
    keep = verdicts if verdicts is not None and not trace else None
    if keep is not None:
        keep.begin(tree, context)
    env = rule_env(tree, context or {}, solver_runner, cache=cache)
    for rule in _selected_rules(tree, rules):
        for node_path, variables in _rule_bindings(tree, rule, path):
            if keep is None:
                out.append(_judge(rule, node_path, variables, env, trace))
                continue
            kept = keep.lookup(rule, node_path, variables)
            if kept is not None:
                out.append(RuleResult(rule=rule.name, node=node_path, ok=kept["ok"],
                                      verdict=kept["verdict"], detail=kept.get("detail")))
                continue
            # judged over a tree that records what the evaluation reaches; a rule that
            # reaches a native is not kept, since what the native read is not seen here
            traced = keep.tracer()
            traced_env = rule_env(traced, context or {}, solver_runner, cache=cache)
            solved: list[bool] = []
            solve = traced_env["solve"]
            traced_env["solve"] = lambda *a: (solved.append(True), solve(*a))[1]
            result = _judge(rule, node_path, variables, traced_env, False)
            keep.keep(rule, node_path, variables, result.verdict, result.ok, result.detail,
                      traced, keepable=not solved)
            out.append(result)
    if keep is not None:
        keep.end()
    return out


def _judge(rule: Rule, node_path: str, variables: Any, env: dict[str, Any],
           trace: bool) -> RuleResult:
    """One rule's verdict on one node."""
    reads: list[Read] | None = [] if trace else None
    try:
        value = compile_expr(rule.expr).evaluate(env, variables, reads)
        return RuleResult(rule=rule.name, node=node_path, ok=bool(value),
                          verdict="holds" if value else "broken", reads=reads or [])
    except Absent as e:
        return RuleResult(rule=rule.name, node=node_path, ok=False,
                          verdict="absent", detail=str(e), reads=reads or [])
    except Exception as e:  # a broken rule must report, not crash the check
        return RuleResult(rule=rule.name, node=node_path, ok=False,
                          verdict="error", detail=str(e), reads=reads or [])


def _selected_rules(tree: Quern | TreeStore,
                    rules: str | Iterable[str] | None) -> list[Rule]:
    """The tree's rules, or the ones named — with an unknown name refused."""
    if rules is None:
        return list(tree.rules)
    wanted = [rules] if isinstance(rules, str) else list(rules)
    known = {r.name for r in tree.rules}
    missing = [n for n in wanted if n not in known]
    if missing:
        raise ValueError(
            f"no rule named {', '.join(repr(n) for n in missing)} in this tree "
            f"({len(known)} registered)")
    return [r for r in tree.rules if r.name in set(wanted)]


def expectations(node: Node) -> dict[str, str]:
    """The reds this node declares it expects, as {rule: why}.

    `meta["expected:<rule>"] = "<why>"`, one key per rule. The key is read; the value is
    prose for whoever is looking at the report, and the core assigns it no meaning — an
    empty one is honoured, because a note that arrived without a reason has still been
    written down by somebody, and silently ignoring it would be the worse failure."""
    return {k[len(EXPECTED) + 1:]: v.strip()
            for k, v in node.meta.items()
            if k.startswith(EXPECTED + ":") and k[len(EXPECTED) + 1:]}


def reckon(tree: Quern | TreeStore, results: Iterable[RuleResult],
           ) -> tuple[list[RuleResult], list[RuleResult], list[str]]:
    """Sort red results into (news, carried, stale) — the whole of what a gate needs.

    A ledger with a permanent red cannot gate on red. Several in this estate ship red
    BY DECISION: a debt is a red carried on purpose, and a gate that admits an ungrounded
    param is a gate doing its job. Exiting non-zero on that means the check fails on every
    run it will ever have, and then nobody can tell a newly-broken ledger from the usual
    one. A gate that has never once passed carries exactly as much signal as one that
    always passes, and the estate has now paid for that lesson twice — a README that
    shipped red and stayed red for ten days because the new red arrived into noise, and a
    target-size check that cried wolf until its readers learned to skip it.

    So the question a gate must ask is not "is anything red" but "is anything red that
    nobody has accounted for". The accounting is the node's own, and it names the rule:
    `meta["expected:nothing-unsound-passes-a-gate"] = "<why>"`.

    That is testimony rather than memory, which is the whole reason it is a note on the
    node and not a baseline file listing yesterday's reds. A baseline says a red was there
    before; it cannot say whether it was ever meant to be, so it launders an accident into
    an expectation the moment it is regenerated, and it is an anonymous line to add when
    you want a red to stop being news. A note has to be attached to the node that is red
    and say why in the ledger's own diff.

    It closes over itself, like the tombstone it is modelled on. An expectation naming a
    rule that is NOT red at that node is STALE and complains — so it cannot be left behind
    as a standing licence once the work is done, and discharging a debt makes the check
    ask you to withdraw the note that excused it. The failure mode of a permission is that
    it outlives its reason; this one cannot.

    Domain-free, as ever: the core knows that a note acknowledges a red. WHAT earns the
    acknowledgement — a debt with an ungrounded param, a gate shipping red as its pitch,
    a probe nobody has run yet — is the vocabulary's business, and none of it is here."""
    results = list(results)
    news: list[RuleResult] = []
    carried: list[RuleResult] = []

    # tree.get("") is the ROOT, and a global rule reports node "". Skipping it would
    # leave a global red with nowhere to be accounted for and therefore permanently
    # fatal, which is the failure this function exists to end, one case narrower.
    for r in results:
        if r.ok:
            continue
        node = tree.get(r.node, depth=0)
        (carried if node is not None and r.rule in expectations(node) else news).append(r)

    # An expectation that no longer matches a red. Reported against the node so the
    # reader can go and delete it, and fatal, because the alternative is a permission
    # nobody ever revisits.
    red_at = {(r.node, r.rule) for r in results if not r.ok}
    # walk("") yields children and not the root, so the root is named separately - an
    # expectation there must go stale like any other, or the one note that can excuse a
    # global red would be the one note that never expires.
    root = tree.get("", depth=0)
    bearers = list(tree.walk("")) + ([("", root)] if root is not None else [])
    stale = [f"{path or '(root)'} expects {rule} to be RED and it is not - the note "
             f"excused a red that is gone, so withdraw it ({why})" if why else
             f"{path or '(root)'} expects {rule} to be RED and it is not - withdraw the note"
             for path, node in bearers
             for rule, why in expectations(node).items()
             if (path, rule) not in red_at]
    return news, carried, sorted(stale)


def _rule_bindings(tree: Quern | TreeStore, rule: Rule, under: str):
    """(path, variables) pairs the rule evaluates against: the node's params by name, and,
    as absent, the params its kind declares that it does not carry."""
    if rule.kind is not None:
        declared = {p for k in tree.vocabulary if k.kind == rule.kind for p in k.params}
        for node_path, node in tree.walk(under, kind=rule.kind):
            variables = Bindings({k: q.value for k, q in node.params.items()},
                                 declared - set(node.params))
            variables["self"] = node_path
            yield node_path, variables
    else:
        target = rule.path or ""
        if _within(target, under) or _within(under, target):
            node = tree.get(target, depth=0)
            variables = ({k: q.value for k, q in node.params.items()}
                         if node is not None else {})
            variables["self"] = target
            yield target, variables


def _within(path: str, under: str) -> bool:
    """Whether `path` is `under` or beneath it, id by id: 'a/b' is beneath 'a', not 'a/bc'."""
    inner, outer = _segs(path), _segs(under)
    return inner[:len(outer)] == outer


def _iter_paths(node: Node, path: str):
    for c in node.children:
        cpath = f"{path}/{c.id}" if path else c.id
        yield cpath, c
        yield from _iter_paths(c, cpath)


def rule_env(tree: Quern | TreeStore, context: dict[str, Any] | None = None,
             solver_runner=None, cache=None) -> dict[str, Any]:
    """Structural builtins + the solve() bridge. Nothing here interprets content: `payload`
    reads a value the domain wrote and `contains` compares text, and what either means is
    still the domain's, reached through `solve`.

    Public because evaluating one expression against a tree is a thing consumers
    do outside `run_rules` — a daemon judging a criterion that lives in a payload,
    a checker asking one question of one node. Before this they staged a copy of
    the tree with a fabricated one-rule rule list to get at the same environment
    (#44). Pair it with `quern.expr.compile_expr`:

        expr = compile_expr(node.payload["expr"])
        value, reads = expr.trace(rule_env(tree, context), {"self": path})
    """
    context = context or {}

    def solve(name: str, *args):
        return solve_contract(tree, name, list(args), solver_runner, cache)

    def nodes(kind: str | None = None, under: str = "") -> list[str]:
        anchor = "/".join(_segs(under))
        return [p for p in tree.paths(under, kind) if p != anchor]

    def params_of(paths, name: str) -> list[float]:
        return [_param_of(tree, p, name) for p in paths]

    def ctx(name: str):
        if name not in context:
            raise Absent(f"nothing named '{name}' in the evaluation context")
        return context[name]

    return {
        "solve": solve,                       # the one bridge to content
        "param": lambda p, name: _param_of(tree, p, name),
        "count": lambda p: len(tree.children(p)),
        "nodes": nodes,                       # structural query: paths by kind/branch
        "params_of": params_of,               # a param across many nodes -> list
        "superseded": lambda p: is_superseded(tree, p),  # current-belief verb
        # ...and the same question asked of what a node leans on, over any link:
        # a count, because a rule wants `== 0` and a diagnostic wants how many.
        "unsupported": lambda p, rel: float(len(unsupported(tree, p, rel))),
        # the link traversals (#46): what a node points at over any link, as
        # paths a rule can count or feed onward — and the current-only form,
        # because a tension superseded away is worked, not open. `backlinked`
        # is the symmetric read: who points at me.
        "linked": lambda p, rel: linked(tree, p, rel),
        "linked_current": lambda p, rel: linked_current(tree, p, rel),
        # ...the same targets in the order the node lists them, and the names of the
        # links a node carries, for a rule over every link it has
        "listed": lambda p, rel: listed(tree, p, rel),
        "links": lambda p: link_names(tree, p),
        # what the vocabulary defines: its kinds, and the names a kind declares
        "kinds": lambda: kind_names(tree),
        "declared": lambda kind, part: declared(tree, kind, part),
        # ...and the same link followed to any depth (#64), for a relation that nests
        "reach": lambda p, rel: reach(tree, p, rel),
        "reach_current": lambda p, rel: reach_current(tree, p, rel),
        "backlinked": lambda p, rel: backlinked(tree, p, rel),
        # ...and any of several links, either way ('^rel' backwards), to any depth
        "reach_by": lambda p, *rels: reach_by(tree, p, *rels),
        "reach_by_current": lambda p, *rels: reach_by_current(tree, p, *rels),
        # the floor verbs (`quern owed` emits rules over these): presence for a
        # declared param, holes for a declared link — counts and booleans a
        # generated rule can carry without guessing at meaning
        "states": lambda p, name: states(tree, p, name),
        "dangling": lambda p, rel: float(len(dangling(tree, p, rel))),
        # ...and the same holes in a payload field a kind declares names nodes (`refs`)
        "dangling_ref": lambda p, field, under: float(len(dangling_ref(tree, p, field, under))),
        # the cost verb: how many words a subtree makes every reader pay. A budget
        # rule (`said_words(self) <= N`) is the one mechanical brake on the way
        # ledgers actually decay - not by lying, by growing.
        "said_words": lambda p: float(said_words(tree, p)),
        "uses": lambda p: definition(tree, p) or "",     # reuse verb: the definition
        "where_used": lambda p: users(tree, p),          # ...and its symmetric
        "rollup": lambda under, mult, value: rollup(tree, under, mult, value),
        "tally": lambda under, kind, mult: tally(tree, under, kind, mult),
        # the trace verbs: ordering over event subtrees, structural only
        "before": lambda a, b: is_before(tree, a, b),
        "preceding": lambda p, kind=None: preceding(tree, p, kind),
        "following": lambda p, kind=None: following(tree, p, kind),
        "index": lambda p: child_index(tree, p),
        "at": lambda parent, i: child_at(tree, parent, i),
        "parent": lambda p: "/".join(_segs(p)[:-1]),
        # a node's kind as it states it ('' for none or no node): `kind(parent(self)) ==
        # 'source'` asks of one node what `some(s, nodes('source'), s == parent(self))`
        # asked of every node of the kind, at each node the rule judges
        "kind": lambda p: _kind_of(tree, p),
        # the payload read (#45) and text containment (#60): a value the domain
        # wrote, at a dotted path, and whether a fragment occurs in it
        "payload": lambda p, field, default=None: payload_at(tree, p, field, default),
        "contains": contains,
        # ...and the same read inside a list element a `some`/`every` binding hands over
        "field": lambda v, f, default=None: field_at(v, f, default),
        "keys": keys_of,                      # ...and the keys of a mapping in hand
        "ctx": ctx,                           # caller-supplied evaluation payload
        "abs": abs, "min": min, "max": max,
        "sum": lambda xs: sum(xs), "len": lambda xs: len(xs),
    }


def _kind_of(tree: Quern | TreeStore, path: str) -> str:
    node = tree.get(path, depth=0)
    return node.kind if node is not None else ""


def _param_of(tree: Quern | TreeStore, path: str, name: str) -> float:
    # a usage resolves params through its definition: own value first, then the
    # `uses` chain — the read half of the reuse verb
    q = resolve_params(tree, path).get(name)
    if q is None:
        raise Absent(f"no param '{name}' at '{path}'")
    return q.value
