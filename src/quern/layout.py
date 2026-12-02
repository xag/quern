"""A branch laid out as a linear sheet, every reference resolved where it is used.

A tree holds what a text says once and links the rest: a passage names the things it tells,
and each of those names what it supports or answers. To write from it a reader would follow
every link by hand. `layout` follows them: the leaves of a branch become numbered entries in
the branch's order, each entry shows the nodes it places (the targets of one link, in the
order the leaf lists them) in full, and every other node an entry or a placed node refers to
is printed where it is referred to, with the entry that places it and whether that entry
comes earlier or later. An entry can then be worked on alone, in order, with nothing to look
up.

Vocabulary-blind like the brief: which link places is the caller's to say (`by`), and what a
field or a link means is printed from the vocabulary's own words, in a list at the head.
"""

from __future__ import annotations

import json
from typing import Any

from .tree import Node, Quern, TreeStore, linked_from


def entries(tree: Quern | TreeStore, under: str) -> list[str]:
    """The leaves beneath `under`, in the order of the branch: the sheet's entries."""
    return [p for p, n in tree.walk(under) if not n.children and p != "/".join(_segs(under))]


def placements(tree: Quern | TreeStore, under: str, by: str) -> dict[str, int]:
    """Where each node is: an entry at its own number, a node an entry places (a target of
    its `by` link) at the number of the first entry that lists it. Numbers start at 1."""
    where: dict[str, int] = {}
    order = entries(tree, under)
    for i, path in enumerate(order, 1):
        where[path] = i
    for i, path in enumerate(order, 1):
        for t in _targets(tree, tree.get(path, depth=0), by):
            where.setdefault(t, i)
    return where


def layout(tree: Quern | TreeStore, under: str, by: str, entry: int | None = None) -> str:
    """The sheet for the branch at `under`, or its entry number `entry` alone."""
    if tree.get(under) is None:
        return f"no node at '{under}'"
    order = entries(tree, under)
    if not order:
        return f"'{under}' has no leaf beneath it: nothing to lay out"
    if entry is not None and not 1 <= entry <= len(order):
        return f"no entry {entry}: the sheet has entries 1 to {len(order)}"
    where = placements(tree, under, by)
    used: dict[str, set[tuple[str, str]]] = {}
    shown = [entry] if entry is not None else range(1, len(order) + 1)
    body = [_entry(tree, under, by, order, where, i, used) for i in shown]
    head = [f"{len(order)} entries from '{under}', in its order. An entry places the "
            f"targets of its '{by}' link, in the order it lists them; every other node is "
            "shown where it is referred to, with the entry that places it."]
    if entry is None:
        head.append(_legend(tree, used))
    return "\n\n".join(p for p in head + body if p)


# --- one entry -----------------------------------------------------------------

def _entry(tree, under, by, order, where, i, used) -> str:
    path = order[i - 1]
    node = tree.get(path, depth=0)
    out = [f"## Entry {i} of {len(order)}: {path} ({node.kind or 'node'})"]
    for anc in _between(under, path):
        a = tree.get(anc, depth=0)
        first = next(p for p in order if p.startswith(anc + "/"))
        mark = "starts here" if first == path else f"started at entry {where[first]}"
        out.append(f"within {anc} ({a.kind or 'node'}, {mark}): {_said(a, used)}")
    out += _own(node, used)
    for rel in sorted(node.links):
        if rel == by:
            continue
        _use(used, node.kind, "links", rel)
        out.append(f"{rel}:")
        out += [f"  - {_ref(tree, t, where, i, used)}" for t in _targets(tree, node, rel)]
        out += [f"  - {t}: NO SUCH NODE" for t in _missing(tree, node, rel)]
    placed = _targets(tree, node, by)
    if by in node.links:
        _use(used, node.kind, "links", by)
        out.append(f"{by} (placed here, in this order):")
    for n, t in enumerate(placed, 1):
        if where.get(t) != i:
            out.append(f"  {n}. {_ref(tree, t, where, i, used)}")
            continue
        out += _placed(tree, t, by, where, i, used, f"  {n}. ", "     ")
    out += [f"  - {t}: NO SUCH NODE" for t in _missing(tree, node, by)]
    return "\n".join(out)


def _placed(tree, path, by, where, i, used, lead, pad) -> list[str]:
    """A node in full: what it says, what it links to, what links to it, its children."""
    node = tree.get(path, depth=0)
    out = [f"{lead}{path} ({node.kind or 'node'})" + (f" {node.name}" if node.name else "")]
    out += [pad + line for line in _own(node, used)]
    for rel in sorted(node.links):
        _use(used, node.kind, "links", rel)
        out += [f"{pad}{rel} -> {_ref(tree, t, where, i, used)}"
                for t in _targets(tree, node, rel)]
        out += [f"{pad}{rel} -> {t}: NO SUCH NODE" for t in _missing(tree, node, rel)]
    for rel, sources in linked_from(tree, path).items():
        for s in sources:
            if rel == by and where.get(path) == where.get(s):
                continue
            _use(used, tree.get(s, depth=0).kind, "links", rel)
            out.append(f"{pad}<- {rel} of {_ref(tree, s, where, i, used)}")
    for c in node.children:
        child = f"{path}/{c.id}"
        if child not in where:
            out += _placed(tree, child, by, where, i, used, f"{pad}child: ", pad + "  ")
        else:
            out.append(f"{pad}child: {_ref(tree, child, where, i, used)}")
    return out


def _ref(tree, path, where, i, used) -> str:
    """A node referred to: where it is, and what it says, on one line. One this entry
    places or is says nothing here: the entry shows it in full."""
    node = tree.get(path, depth=0)
    at = where.get(path)
    if at is None:
        place = "placed in no entry"
    elif at == i:
        return f"{path} ({node.kind or 'node'}; this entry)"
    else:
        place = f"entry {at}, {'earlier' if at < i else 'later'}"
    return f"{path} ({node.kind or 'node'}; {place}): {_said(node, used)}"


def _own(node: Node, used) -> list[str]:
    """A node's fields and params, a line each."""
    out = []
    for k, v in node.payload.items():
        _use(used, node.kind, "fields", k)
        out.append(f"{k}: {_text(v)}")
    for k, q in node.params.items():
        _use(used, node.kind, "params", k)
        out.append(f"{k}: {_number(q.value)}" + (f" {q.unit}" if getattr(q, "unit", None) else ""))
    return out


def _said(node: Node, used) -> str:
    parts = _own(node, used)
    if node.name:
        parts.insert(0, node.name)
    return "; ".join(parts) if parts else "(says nothing)"


def _legend(tree, used) -> str:
    """What each name the sheet uses means, in the vocabulary's own words."""
    defs = {k.kind: k for k in tree.vocabulary}
    out = []
    for kind in sorted(used):
        d = defs.get(kind)
        if d is None:
            continue
        lines = []
        for part, name in sorted(used[kind]):
            hint = (getattr(d, part) or {}).get(name)
            if hint:
                lines.append(f"  {name}: {hint}")
        if lines:
            out.append(f"{kind}: {d.description}")
            out += lines
    return "# The names used below\n\n" + "\n".join(out) if out else ""


# --- small things ----------------------------------------------------------------

def _use(used, kind, part, name) -> None:
    used.setdefault(kind or "", set()).add((part, name))


def _targets(tree, node, rel) -> list[str]:
    return ["/".join(_segs(t)) for t in node.links.get(rel, [])
            if tree.get(t, depth=0) is not None]


def _missing(tree, node, rel) -> list[str]:
    return [t for t in node.links.get(rel, []) if tree.get(t, depth=0) is None]


def _between(under: str, path: str) -> list[str]:
    """The nodes strictly between `under` and `path`, outermost first."""
    base, segs = _segs(under), _segs(path)
    return ["/".join(segs[:n]) for n in range(len(base) + 1, len(segs))]


def _segs(path: str) -> list[str]:
    return [s for s in path.split("/") if s]


def _text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _number(value: Any) -> str:
    return str(int(value)) if isinstance(value, float) and value == int(value) else str(value)
