"""quern.store — scale as a choice of store, never a change of model.

`SqliteStore` is the `TreeStore` protocol on disk: the same verbs `Quern` answers
by walking live objects, answered here by indexes — path ranges for walks, a
kind column for kind queries, a link table for backlinks (supersession,
where-used, lineage invalidation). Every free function in `quern.tree` (and so
every rule evaluation, every solver slice, every host tool) accepts either; a
consumer opens a store instead of loading a Quern and nothing else changes.

The store is structural only, like the search: it persists nodes, params, links
and payloads without reading any of them, and holds the tree's semantics
(vocabulary, rules, solvers, package pins) as one small document — semantics
stay conversation-sized even when the tree does not. Node edits commit
immediately, each in its own transaction; semantics edits are in-memory lists
(exactly a Quern's) persisted by `save()`, matching the Workspace pattern.

SQLite in WAL mode carries the honest concurrency story this buys: snapshot
reads, one writer. Multi-user change workflow stays consumer code — the
substrate stores; it does not arbitrate.
"""

from __future__ import annotations

import json
import sqlite3
from collections import OrderedDict
from pathlib import Path
from typing import Any, Iterator

import re

from .solver import SolverDef
from .tree import (
    extended_node,
    Quern,
    KindDef,
    Node,
    PackageRef,
    Rule,
    _coerce,
    _fold_payload,
    _segs,
    haystack,
    payload_matches,
)

_READ_KEPT = 1024   # rows a store keeps parsed (SqliteStore.get)

# after '/' in ASCII: `path >= p || '/' AND path < p || '0'` is the subtree range
_AFTER_SLASH = "0"

# A payload key plain enough to write into a JSON path without quoting it. Anything
# else is filtered in Python instead — the narrowing is an optimisation, and one
# that guessed at escaping would be a wrong answer rather than a slow one.
_PLAIN_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS nodes (
    path   TEXT PRIMARY KEY,   -- slash path from the root
    parent TEXT NOT NULL,      -- '' for top-level nodes
    pos    INTEGER NOT NULL,   -- sibling order
    okey   TEXT NOT NULL,      -- materialized preorder key (zero-padded pos chain)
    kind   TEXT NOT NULL DEFAULT '',
    doc    TEXT NOT NULL       -- the node, JSON, children omitted (rows are the tree)
);
CREATE INDEX IF NOT EXISTS nodes_parent ON nodes(parent, pos);
CREATE INDEX IF NOT EXISTS nodes_kind   ON nodes(kind);
CREATE INDEX IF NOT EXISTS nodes_okey   ON nodes(okey);
CREATE TABLE IF NOT EXISTS links (
    src    TEXT NOT NULL,      -- node path declaring the link
    name   TEXT NOT NULL,
    target TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS links_name_target ON links(name, target);
CREATE INDEX IF NOT EXISTS links_src ON links(src);
CREATE TABLE IF NOT EXISTS semantics (
    id  INTEGER PRIMARY KEY CHECK (id = 1),
    doc TEXT NOT NULL          -- vocabulary/rules/solvers/packages, one document
);
CREATE TABLE IF NOT EXISTS gone (
    path TEXT PRIMARY KEY      -- a base's row this store deleted (SqliteStore(base=...))
);
"""

# Over a base, the names the reads use are views: the store's own rows, then the base's rows
# it neither rewrote nor deleted. Writes name main.nodes and main.links, so without a base
# they reach the same tables the reads do.
_LAYERED = """
CREATE TEMP VIEW nodes AS
    SELECT path, parent, pos, okey, kind, doc FROM main.nodes
    UNION ALL
    SELECT path, parent, pos, okey, kind, doc FROM base.nodes AS b
    WHERE NOT EXISTS (SELECT 1 FROM main.nodes AS m WHERE m.path = b.path)
      AND NOT EXISTS (SELECT 1 FROM main.gone AS g WHERE g.path = b.path);
CREATE TEMP VIEW links AS
    SELECT src, name, target FROM main.links
    UNION ALL
    SELECT src, name, target FROM base.links AS b
    WHERE NOT EXISTS (SELECT 1 FROM main.nodes AS m WHERE m.path = b.src)
      AND NOT EXISTS (SELECT 1 FROM main.gone AS g WHERE g.path = b.src);
"""


class SqliteStore:
    """A `TreeStore` backed by one SQLite file. Open it where the tree lives;
    pass it wherever a `Quern` goes.

    `base` is another store's file this one reads beneath its own rows and never writes:
    the store answers as a copy of the base would, with what was set and deleted in it,
    while the base is read in place, by any number of stores at once (opened read-only and
    immutable, so it must not change while they are open). A store's own file then holds
    only what it changed, and ":memory:" keeps that in the process."""

    def __init__(self, path: Path | str, base: Path | str | None = None) -> None:
        self._db = sqlite3.connect(str(path), uri=True)
        self._read: OrderedDict[str, Node | None] = OrderedDict()   # rows last read, parsed
        self._db.executescript(_SCHEMA)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        self._base = base is not None
        if self._base:
            self._db.execute("ATTACH DATABASE ? AS base",
                             (Path(base).resolve().as_uri() + "?mode=ro&immutable=1",))
            self._db.executescript(_LAYERED)
        row = self._db.execute("SELECT doc FROM main.semantics WHERE id=1").fetchone()
        if row is None and self._base:
            row = self._db.execute("SELECT doc FROM base.semantics WHERE id=1").fetchone()
        doc = json.loads(row[0]) if row else {}
        self.vocabulary: list[KindDef] = [
            KindDef.model_validate(k) for k in doc.get("vocabulary", [])]
        self.rules: list[Rule] = [
            Rule.model_validate(r) for r in doc.get("rules", [])]
        self.solvers: list[SolverDef] = [
            SolverDef.model_validate(s) for s in doc.get("solvers", [])]
        self.packages: list[PackageRef] = [
            PackageRef.model_validate(p) for p in doc.get("packages", [])]

    def close(self) -> None:
        self._db.close()

    def save(self) -> None:
        """Persist the semantics lists (node edits persist as they happen)."""
        doc = json.dumps({
            "vocabulary": [k.model_dump(exclude_defaults=True) for k in self.vocabulary],
            "rules": [r.model_dump(exclude_none=True) for r in self.rules],
            "solvers": [s.model_dump() for s in self.solvers],
            "packages": [p.model_dump() for p in self.packages],
        })
        with self._db:
            self._db.execute(
                "INSERT INTO main.semantics (id, doc) VALUES (1, ?) "
                "ON CONFLICT (id) DO UPDATE SET doc=excluded.doc", (doc,))

    # --- the TreeStore protocol ---------------------------------------------

    def get(self, path: str, depth: int | None = None) -> Node | None:
        anchor = "/".join(_segs(path))
        if not anchor:
            root = Node(id="tree")
            root.children = self._hydrate_children("", depth)
            return root
        # The rows last read are kept parsed (a rule resolving params reads the same few
        # nodes over and over) and dropped at any write. What is returned is a copy of the
        # node alone: its params, links and payload are the kept row's, so a node read is
        # changed by set(), never in place.
        if anchor in self._read:
            kept = self._read[anchor]
            self._read.move_to_end(anchor)
        else:
            row = self._db.execute(
                "SELECT doc FROM nodes WHERE path=?", (anchor,)).fetchone()
            kept = self._laid(anchor, row[0]) if row is not None else None
            self._read[anchor] = kept
            if len(self._read) > _READ_KEPT:
                self._read.popitem(last=False)
        if kept is None:
            return None
        children = (self._hydrate_children(anchor, None if depth is None else depth - 1)
                    if depth is None or depth > 0 else [])
        return kept.model_copy(update={"children": children})

    def set(self, path: str, data: dict[str, Any]) -> Node:
        segs = _segs(path)
        if not segs:
            raise ValueError("the root is not editable — address a child path")
        self._read.clear()
        with self._db:
            parent = ""
            for seg in segs[:-1]:
                child = f"{parent}/{seg}" if parent else seg
                if not self._exists(child):
                    self._insert(parent, Node(id=seg), shallow=True)
                parent = child
            leaf_path = "/".join(segs)
            # An own row that extends the base's is patched as written, its additions only; a
            # set that says `extends` where the store has no row of its own writes the additions
            # alone over the base's node, which a read lays them over (_laid). Its children are
            # set one by one, beside the base's, where a plain set replaces them.
            own = self._own_node(leaf_path)
            extending = (own.extends if own is not None else bool(data.get("extends"))) \
                and self._base_node(leaf_path) is not None
            existing = own if extending else self._row_node(leaf_path)
            data = _fold_payload(
                data, existing.payload if existing is not None else {})
            if existing is None and not extending:
                node = Node(id=segs[-1], **data)
                self._insert(parent, node)
                return self.get(leaf_path)
            if existing is None:
                patched = Node(id=segs[-1], **data)
            else:
                patched = existing.model_copy(update={
                    k: _coerce(Node, k, v) for k, v in data.items()})
            self._write_row(leaf_path, patched)
            if "children" in data and extending:
                for child in patched.children:
                    self.set(f"{leaf_path}/{child.id}", child.model_dump(exclude={"id"}))
            elif "children" in data:
                self._delete_range(leaf_path)
                for pos, child in enumerate(patched.children):
                    self._insert(leaf_path, child, pos=pos)
        return self.get(leaf_path)

    def delete(self, path: str) -> Node:
        segs = _segs(path)
        if not segs:
            raise ValueError("the root is not deletable")
        anchor = "/".join(segs)
        node = self.get(anchor)
        if node is None:
            raise ValueError(f"no node at '{path}'")
        self._read.clear()
        with self._db:
            self._delete_range(anchor)
            self._db.execute("DELETE FROM main.nodes WHERE path=?", (anchor,))
            self._db.execute("DELETE FROM main.links WHERE src=?", (anchor,))
            if self._base:
                self._db.execute("INSERT OR IGNORE INTO main.gone (path) "
                                 "SELECT path FROM base.nodes WHERE path=?", (anchor,))
        return node

    def walk(self, under: str = "", kind: str | None = None) -> Iterator[tuple[str, Node]]:
        anchor = "/".join(_segs(under))
        of_kind, args = (" AND kind=?", (kind,)) if kind is not None else ("", ())
        if anchor:
            row = self._db.execute(
                "SELECT doc, kind FROM nodes WHERE path=?", (anchor,)).fetchone()
            if row is None:
                return
            if kind is None or row[1] == kind:
                yield anchor, self._laid(anchor, row[0])
            rows = self._db.execute(
                "SELECT path, doc FROM nodes WHERE path >= ? AND path < ?"
                + of_kind + " ORDER BY okey", (anchor + "/", anchor + _AFTER_SLASH, *args))
        else:
            rows = self._db.execute(
                "SELECT path, doc FROM nodes WHERE 1" + of_kind + " ORDER BY okey", args)
        for p, doc in rows:
            yield p, self._laid(p, doc)

    def paths(self, under: str = "", kind: str | None = None) -> list[str]:
        anchor = "/".join(_segs(under))
        of_kind, args = (" AND kind=?", (kind,)) if kind is not None else ("", ())
        if not anchor:
            rows = self._db.execute("SELECT path FROM nodes WHERE 1" + of_kind + " ORDER BY okey", args)
            return [p for (p,) in rows]
        rows = self._db.execute(
            "SELECT path FROM nodes WHERE (path = ? OR (path >= ? AND path < ?))" + of_kind
            + " ORDER BY okey", (anchor, anchor + "/", anchor + _AFTER_SLASH, *args))
        return [p for (p,) in rows]

    def children(self, path: str) -> list[str]:
        anchor = "/".join(_segs(path))
        rows = self._db.execute(
            "SELECT path FROM nodes WHERE parent=? ORDER BY pos", (anchor,))
        return [p.rsplit("/", 1)[-1] for (p,) in rows]

    def backlinks(self, name: str, target: str) -> list[str]:
        rows = self._db.execute(
            "SELECT src FROM links WHERE name=? AND target=?", (name, target))
        return sorted(p for (p,) in rows)

    def find(self, query: str | None = None, kind: str | None = None,
             has_param: str | None = None, links_to: str | None = None,
             under: str = "", current_only: bool = False,
             payload: dict[str, Any] | None = None,
             limit: int = 20) -> list[tuple[str, Node]]:
        """Same contract as `Quern.find`, index-narrowed: `kind` hits its column,
        `current_only` its link index, `payload` reads the doc column with
        json_extract so scoping by a field's value stays in SQLite; the rest
        filters the narrowed rows."""
        anchor = "/".join(_segs(under))
        if anchor and not self._exists(anchor):
            return []
        where, args = [], []
        if kind is not None:
            where.append("kind=?")
            args.append(kind)
        if anchor:
            where.append("(path=? OR (path >= ? AND path < ?))")
            args += [anchor, anchor + "/", anchor + _AFTER_SLASH]
        for clause, params in _payload_clauses(payload):
            where.append(clause)
            args += params
        sql = "SELECT path, doc FROM nodes"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY okey"
        q = query.lower() if query else None
        stale = (set(t for (t,) in self._db.execute(
            "SELECT DISTINCT target FROM links WHERE name='supersedes'"))
            if current_only else None)
        out: list[tuple[str, Node]] = []
        for p, doc in self._db.execute(sql, args):
            if len(out) >= limit:
                break
            n = self._laid(p, doc)
            if ((q is None or q in haystack(n))
                    and (has_param is None or has_param in n.params)
                    and (links_to is None
                         or any(links_to in v for v in n.links.values()))
                    and (payload is None or payload_matches(n, payload))
                    and (stale is None or p not in stale)):
                out.append((p, n))
        return out

    # --- moving whole trees ---------------------------------------------------

    def ingest(self, tree: Quern) -> None:
        """Load a Quern into the store — nodes, semantics and all. The store must
        be empty: this is a migration, not a merge."""
        if self._db.execute("SELECT 1 FROM nodes LIMIT 1").fetchone():
            raise ValueError("the store already holds a tree — ingest into a "
                             "fresh one, or edit through set()")
        self._read.clear()
        with self._db:
            for pos, child in enumerate(tree.root.children):
                self._insert("", child, pos=pos)
        self.vocabulary = [k.model_copy(deep=True) for k in tree.vocabulary]
        self.rules = [r.model_copy(deep=True) for r in tree.rules]
        self.solvers = [s.model_copy(deep=True) for s in tree.solvers]
        self.packages = [p.model_copy(deep=True) for p in tree.packages]
        self.save()

    def snapshot(self) -> Quern:
        """The whole store as an in-memory Quern — for export, diffing, or a
        consumer API that expects the model. On a large tree this is the one
        deliberately expensive call here."""
        return Quern(vocabulary=[k.model_copy(deep=True) for k in self.vocabulary],
                   rules=[r.model_copy(deep=True) for r in self.rules],
                   solvers=[s.model_copy(deep=True) for s in self.solvers],
                   packages=[p.model_copy(deep=True) for p in self.packages],
                   root=self.get(""))

    # --- rows ------------------------------------------------------------------

    def _exists(self, path: str) -> bool:
        return self._db.execute(
            "SELECT 1 FROM nodes WHERE path=?", (path,)).fetchone() is not None

    def _row_node(self, path: str) -> Node | None:
        row = self._db.execute(
            "SELECT doc FROM nodes WHERE path=?", (path,)).fetchone()
        return self._laid(path, row[0]) if row else None

    def _own_node(self, path: str) -> Node | None:
        """The store's own row at `path`, as written, composed with nothing."""
        row = self._db.execute(
            "SELECT doc FROM main.nodes WHERE path=?", (path,)).fetchone()
        return _node_of(path, row[0]) if row else None

    def _base_node(self, path: str) -> Node | None:
        row = self._db.execute(
            "SELECT doc FROM base.nodes WHERE path=?", (path,)).fetchone() if self._base else None
        return _node_of(path, row[0]) if row else None

    def _laid(self, path: str, doc: str) -> Node:
        """The node a row keeps, laid over the base's row at its path when it `extends` it
        (`quern.tree.extended_node`): the store's row carries only what it adds, and a read
        answers with the base's node and the additions. Children are rows of their own, so
        they lie beside each other through the views, as `compose` lays them."""
        node = _node_of(path, doc)
        if node.extends and self._base:
            base = self._base_node(path)
            if base is not None:
                return extended_node(base, node, strict=False, at=path.rpartition("/")[0])
        return node

    def _hydrate_children(self, path: str, depth: int | None) -> list[Node]:
        """The nodes under `path`, `depth` levels down (all of them for None), as a tree: read in
        one query over the path range in document order, where a query per node made reading a
        branch of 888 nodes 889 queries."""
        if depth is not None and depth < 0:
            return []
        if path:
            rows = self._db.execute(
                "SELECT path, parent, doc FROM nodes WHERE path >= ? AND path < ? ORDER BY okey",
                (path + "/", path + _AFTER_SLASH))
        else:
            rows = self._db.execute("SELECT path, parent, doc FROM nodes ORDER BY okey")
        top = path.count("/") + 1 if path else 0   # the slashes in a child's path
        held: dict[str, Node] = {}
        out: list[Node] = []
        for p, parent, doc in rows:
            if depth is not None and p.count("/") - top > depth:
                continue
            node = self._laid(p, doc)
            held[p] = node
            if parent == path:
                out.append(node)
            else:
                up = held.get(parent)
                if up is not None:
                    up.children.append(node)
        return out

    def _next_pos(self, parent: str) -> int:
        (pos,) = self._db.execute(
            "SELECT COALESCE(MAX(pos), -1) + 1 FROM nodes WHERE parent=?",
            (parent,)).fetchone()
        return pos

    def _okey(self, parent: str, pos: int) -> str:
        if parent:
            (pokey,) = self._db.execute(
                "SELECT okey FROM nodes WHERE path=?", (parent,)).fetchone()
        else:
            pokey = ""
        return f"{pokey}/{pos:08d}"

    def _insert(self, parent: str, node: Node, pos: int | None = None,
                shallow: bool = False) -> None:
        path = f"{parent}/{node.id}" if parent else node.id
        if pos is None:
            pos = self._next_pos(parent)
        self._db.execute(
            "INSERT INTO main.nodes (path, parent, pos, okey, kind, doc) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (path, parent, pos, self._okey(parent, pos), node.kind, _doc_of(node)))
        self._write_links(path, node)
        if not shallow:
            for cpos, child in enumerate(node.children):
                self._insert(path, child, pos=cpos)

    def _write_row(self, path: str, node: Node) -> None:
        # A base's row is rewritten as a row of the store's own, in the same place. A row that
        # extends the base's keeps the base's kind in its column and the links of both in the
        # index, so a walk by kind and a backlink answer as a read of the laid node does.
        laid = self._laid(path, _doc_of(node)) if node.extends else node
        self._db.execute(
            "INSERT INTO main.nodes (path, parent, pos, okey, kind, doc) "
            "SELECT path, parent, pos, okey, ?, ? FROM nodes WHERE path=? "
            "ON CONFLICT (path) DO UPDATE SET kind=excluded.kind, doc=excluded.doc",
            (laid.kind, _doc_of(node), path))
        self._write_links(path, laid)

    def _write_links(self, path: str, node: Node) -> None:
        self._db.execute("DELETE FROM main.links WHERE src=?", (path,))
        self._db.executemany(
            "INSERT INTO main.links (src, name, target) VALUES (?, ?, ?)",
            [(path, name, "/".join(_segs(t)))
             for name, targets in node.links.items() for t in targets])

    def _delete_range(self, anchor: str) -> None:
        """Drop every row strictly under `anchor` (not the anchor itself)."""
        lo, hi = anchor + "/", anchor + _AFTER_SLASH
        self._db.execute(
            "DELETE FROM main.links WHERE src >= ? AND src < ?", (lo, hi))
        self._db.execute(
            "DELETE FROM main.nodes WHERE path >= ? AND path < ?", (lo, hi))
        if self._base:
            self._db.execute("INSERT OR IGNORE INTO main.gone (path) "
                             "SELECT path FROM base.nodes WHERE path >= ? AND path < ?", (lo, hi))


def _payload_clauses(payload: dict[str, Any] | None,
                     ) -> list[tuple[str, list[Any]]]:
    """SQL that narrows rows by payload field, for the fields SQLite can compare.

    `json_extract(doc, '$.payload.state') = 'Opened'` is the whole trick: the store
    keeps each node as one JSON document, so scoping by a field's value never has to
    hydrate a node into Python to find out it did not match. Strings and numbers
    only, and only under a plain key — every other shape (a nested object, a
    boolean, a key needing quotes) is left to `payload_matches` on the rows that
    survive. That is safe in the one direction that matters: this can only drop rows
    the matcher would drop too, and the matcher has the last word on the rest."""
    if not payload:
        return []
    out: list[tuple[str, list[Any]]] = []
    for key, value in payload.items():
        if not _PLAIN_KEY.match(key):
            continue
        values = list(value) if isinstance(value, (list, tuple, set)) else [value]
        if not values or not all(
                isinstance(v, (str, int, float)) and not isinstance(v, bool)
                for v in values):
            continue
        holes = ", ".join("?" for _ in values)
        out.append((f"json_extract(doc, '$.payload.{key}') IN ({holes})", values))
    return out


def _doc_of(node: Node) -> str:
    """The node as its row keeps it: what differs from the defaults, and every param's `grounded`
    as it stands. A Quantity read without `grounded` takes it from its provenance label, so a
    value stated grounded under a label that is not (a published figure someone found printed)
    would come back a guess if the default True were left out with the other defaults."""
    doc = node.model_dump(mode="json", exclude={"children"}, exclude_defaults=True)
    for name, q in node.params.items():
        doc["params"][name]["grounded"] = q.grounded
    return json.dumps(doc, ensure_ascii=False)


def _node_of(path: str, doc: str) -> Node:
    """The node a row keeps, read in one pass (the row's JSON validated as it is parsed)."""
    node = Node.model_validate_json(doc)
    name = path.rsplit("/", 1)[-1]
    if node.id != name:
        node.id = name
    return node


__all__ = ["SqliteStore"]
