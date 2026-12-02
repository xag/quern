"""quern.host — the reusable MCP host: one `tree_*` surface over any Workspace.

The generic Business Object Model tools (navigate, author, check, solve, package)
are the same verbs whatever the domain. This module registers them once against a
`Workspace` — the few seams a domain must provide: its live quern, its effective read
view (its own derived overlays plus pinned library packages), the guard on which
branches are writable, persistence, its solver blob store, its library, and its
starter vocabulary. A consumer provides the first Workspace; a second domain is the
next. One endpoint can host several by resolving a different Workspace per call — the
same code, no shared datastore.

Rendering is a domain concern, not a generic verb: a spatial domain draws PNGs of
shapes, a mind map draws a graph. So verbs like `tree_render` and `tree_measure` are
registered by the DOMAIN's own host module, alongside this one and shipped with the
domain — quern carries no geometry, and the generic surface here stays geometry-free.
(Geometry reaches the tree the way every domain does: as a package, through the rule
language's one bridge, `solve('geometry/…', …)`.)

Importing this needs the MCP SDK: install `quern[host]`.
"""

from __future__ import annotations

import base64
import inspect
import json
from pathlib import Path
from typing import Any, Callable, Protocol

from ._mcp import Context, Server, ToolError

from . import (brief as briefmod, layout as layoutmod, library as librarymod, roll as rollmod,
               solver as solvermod, tree as treemod)
from .library import Library
from .tree import Quern, KindDef


class Workspace(Protocol):
    """One domain's live Quern plus the seams the generic tools need. A resolver
    hands the host the caller's active Workspace (or an error string) per call.

    The caller reaches the workspace (#70): when the host is given an `identify`, the
    value it returns for a request is handed to a resolver that takes one argument and to
    an `assert_editable(path, caller)` that takes two, and stamped on every node a write
    makes (`meta.created_by`, `meta.updated_by`). What a caller is - a login, a token's
    subject - is the embedding server's and the workspace's; the host only carries it. A
    resolver of no argument and a one-argument guard are called as before."""

    label: str

    @property
    def quern(self) -> Quern: ...
    def effective(self) -> Quern: ...              # read view: overlays + packages
    def assert_editable(self, path: str) -> None: ...
    def save(self) -> None: ...
    @property
    def blob_dir(self) -> Path: ...
    @property
    def library(self) -> Library: ...
    def starter_vocabulary(self) -> list[KindDef]: ...   # domain default kinds


Resolver = Callable[..., "Workspace | str"]
Identify = Callable[[Any], Any]


def _takes(fn: Callable, n: int) -> bool:
    """Whether `fn` can be called with `n` positional arguments."""
    try:
        params = list(inspect.signature(fn).parameters.values())
    except (TypeError, ValueError):
        return False
    if any(p.kind is p.VAR_POSITIONAL for p in params):
        return True
    return sum(p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD) for p in params) >= n


def resolve(get_ws: Resolver, caller: Any = None) -> "Workspace | str":
    """The caller's workspace: `get_ws(caller)` for a resolver that takes the caller."""
    return get_ws(caller) if _takes(get_ws, 1) else get_ws()


def guard(ws: "Workspace", path: str, caller: Any = None) -> None:
    """The workspace's write guard, told who is writing when it takes the caller."""
    if _takes(ws.assert_editable, 2):
        ws.assert_editable(path, caller)
    else:
        ws.assert_editable(path)


def _refusing(ws: "Workspace", path: str, caller: Any) -> None:
    """The guard, its refusal raised as a `ToolError` so the caller reads the reason on
    either MCP major (2.x reports any other exception without its message)."""
    try:
        guard(ws, path, caller)
    except PermissionError as e:
        raise ToolError(str(e)) from e


def write_node(ws: "Workspace", path: str, node: dict[str, Any], caller: Any = None) -> None:
    """`set_node` on the live tree, stamped with the caller: `updated_by` on every write,
    `created_by` when the write makes the node, and kept when a write replaces `meta`."""
    before = ws.quern.get(path)
    created = before.meta.get("created_by") if before is not None else None
    treemod.set_node(ws.quern, path, node)
    if caller is None:
        return
    after = ws.quern.get(path)
    if before is None:
        after.meta["created_by"] = str(caller)
    elif created is not None:
        after.meta["created_by"] = created
    after.meta["updated_by"] = str(caller)

_MAX_REPORTED = 8

# How much of one read's value a check report shows. A trace exists to put the value
# behind a red in front of its reader; a contract that answers with a hundred paths
# would bury the line it was meant to explain.
_MAX_READ_CHARS = 120


def _short(value: Any) -> str:
    """One read's argument or answer, rendered for a report line and truncated."""
    text = json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= _MAX_READ_CHARS else text[:_MAX_READ_CHARS - 1] + "…"


def _relevant(node: str, path: str) -> bool:
    """Does a rule that ran at `node` speak about a write to `path`?

    Two ways it can. It ran on the written branch itself (or something under it), or it
    ran on a branch that CONTAINS the write — a survey-wide rule about how rooms fit
    together has plenty to say about the room you just moved. A rule that ran somewhere
    else entirely is somebody else's business.
    """
    return (node == path or node.startswith(f"{path}/")
            or path.startswith(f"{node}/") or node == "")


# The verdicts each workspace's checks keep, in memory for the life of this process (#69):
# a write is followed by a check, and a write touches one node, so the check judges again
# only the rules whose reads that node moved. Keyed by the workspace's label, because a
# host resolves its workspace on every call; a kept verdict is checked against the tree
# it is asked about, so a stale key costs a judgement, never a wrong answer.
_VERDICTS: dict[str, Any] = {}


def _verdicts(ws: "Workspace"):
    from .cache import VerdictCache
    return _VERDICTS.setdefault(getattr(ws, "label", ""), VerdictCache(None))


def _broke(ws: "Workspace", path: str) -> str:
    """What the write just broke, said at the moment it breaks.

    A tree whose semantics are data is exactly the kind of tree where a write should
    tell you what it violated. Without this the rules are a thing you must remember to
    ask about — and "must remember" is how a survey ends up with nine dimensionless
    openings and nothing in the loop to contradict it. A workspace with no rules sees no
    change: this says nothing when there is nothing to say.
    """
    verdicts = _verdicts(ws)
    try:
        results = treemod.run_rules(ws.effective(), "", verdicts=verdicts)
    except Exception:  # a broken rule must never make a write look like it failed
        return " Render it with tree_render to see the result."
    # what the write turned red elsewhere counts too: a new link moves its target's verdict
    moved = {(rule, node) for rule, node, _, after in verdicts.moved if after != "holds"}
    failed = [r for r in results if not r.ok
              and (_relevant(r.node, path) or (r.rule, r.node) in moved)]
    if not failed:
        return " Render it with tree_render to see the result."
    lines = [f"  FAIL {r.rule}" + (f" @ {r.node}" if r.node else "")
             + (f" ({r.detail})" if r.detail else "")
             for r in failed[:_MAX_REPORTED]]
    if len(failed) > _MAX_REPORTED:
        lines.append(f"  …and {len(failed) - _MAX_REPORTED} more — tree_check for all.")
    return "\n" + "\n".join(lines)


def _red_set(ws: "Workspace") -> dict[str, str]:
    """Every failing rule of the effective tree, keyed 'rule@node' -> detail. The unit
    the commit gate compares: not pass/fail counts, the named set — so a commit is
    judged by which reds it creates, never by arithmetic that could cancel out."""
    results = treemod.run_rules(ws.effective(), "", verdicts=_verdicts(ws))
    return {(f"{r.rule}@{r.node}" if r.node else r.rule): (r.detail or "")
            for r in results if not r.ok}


def _restore(live: Quern, snapshot: Quern) -> None:
    """Roll a Quern back to a deep-copied snapshot, in place — the object identity the
    Workspace holds must survive the rollback, so fields are reassigned, not the tree."""
    live.root = snapshot.root
    live.vocabulary = snapshot.vocabulary
    live.rules = snapshot.rules
    live.solvers = snapshot.solvers
    live.packages = snapshot.packages


def commit_changes(ws: "Workspace", changes: list[dict[str, Any]],
                   acknowledge: list[str] | None = None,
                   caller: Any = None) -> dict[str, Any]:
    """Apply a change-set transactionally under the one invariant of authoring:
    **the committed tree's red set never changes silently.**

    A draft may be incomplete (a decision before its alternatives is red by rule), so
    the gate judges the change-set as a whole, not each keystroke. Green stays green;
    a change-set that would CREATE reds is refused — every write rolled back, nothing
    saved — unless each new red is acknowledged by name in `acknowledge`. Deliberate
    reds are this estate's own practice (a gate shipped red is a caveat that fires),
    so the guard forbids drift, never honesty: acknowledged reds commit, and the
    acknowledgment is recorded on the root's meta where a later reader finds it.

    Atomic throughout: one refused or failing change rolls back the whole set.
    """
    ack = set(acknowledge or [])
    try:
        before = _red_set(ws)
    except Exception as e:
        raise ValueError(f"the rules cannot be evaluated, so no commit can be "
                         f"judged: {e}") from e
    snapshot = ws.quern.model_copy(deep=True)
    try:
        for change in changes:
            op = change.get("op", "set")
            path = change["path"]
            guard(ws, path, caller)
            if op == "set":
                write_node(ws, path, change.get("node") or {}, caller)
            elif op == "delete":
                treemod.delete_node(ws.quern, path)
            else:
                raise ValueError(f"unknown op '{op}' — a change is "
                                 "{op: set|delete, path, node?}")
        after = _red_set(ws)
    except Exception:
        _restore(ws.quern, snapshot)
        raise
    new = {k: v for k, v in after.items() if k not in before}
    refused = sorted(k for k in new if k not in ack)
    if refused:
        _restore(ws.quern, snapshot)
        return {"committed": False,
                "refused": [{"red": k, "detail": new[k]} for k in refused],
                "hint": "this change-set would create the red(s) above. Fix the "
                        "change, or commit deliberately by naming each in "
                        "acknowledge=[...] — the acknowledgment is recorded."}
    if new:
        seen = ws.quern.root.meta.get("acknowledged-reds")
        have = list(seen) if isinstance(seen, list) else []
        ws.quern.root.meta["acknowledged-reds"] = sorted({*have, *new})
    ws.save()
    return {"committed": True, "changes": len(changes),
            "reds_before": sorted(before), "reds_after": sorted(after),
            "acknowledged": sorted(new)}


def register_tree_tools(mcp: Server, get_ws: Resolver,
                        identify: Identify | None = None) -> None:
    """Register the tree_* tools and the solver:// resource on `mcp`, each acting
    on the Workspace `get_ws()` returns for the current caller.

    `identify`, supplied by the embedding server, turns the request a tool serves (the
    MCP `Context`) into the caller; see `Workspace` for where the caller goes."""

    def at(ctx: Any) -> tuple[Any, Any]:
        caller = identify(ctx) if identify is not None and ctx is not None else None
        return resolve(get_ws, caller), caller

    @mcp.tool()
    def tree_set(path: str, node: dict[str, Any],
            ctx: Context | None = None) -> str:
        """Create or update the node at `path` (e.g. 'wardrobe/frame'). Fields given
        replace those fields; missing intermediates become plain groups. A node:
        {kind, name, params: {name: {value, unit, provenance, tolerance, source}},
        links: {name: [paths]}, meta, payload, children}. Geometry lives in payload:
        {shape: box {size:[w,d,h]} | prism {polygon, height} | cylinder {diameter,
        height} | mesh {uri} | union|difference|intersection over children,
        transform: {translate:[x,y,z] mm, rotate_z_deg}}. Numeric shape args may
        name a param from any ancestor — so a shape written in terms of its params
        follows them when they are corrected, and cannot disagree with them.
        Declare what a kind MEANS with tree_vocabulary.

        The write answers with any rule it broke — on the branch itself or on one
        that contains it. Treat that as the verdict: it is the same thing tree_check
        would tell you, said at the moment you caused it."""
        ws, caller = at(ctx)
        if isinstance(ws, str):
            return ws
        _refusing(ws, path, caller)
        write_node(ws, path, node, caller)
        ws.save()
        return f"set '{path}'." + _broke(ws, path)

    @mcp.tool(structured_output=True)
    def tree_get(path: str = "", depth: int | None = None, kinds: bool = False,
            ctx: Context | None = None) -> dict[str, Any]:
        """Read the Quern at `path` (default: whole tree), pruned to `depth` levels if
        given. Each slice arrives with its own semantics: the kinds present (with
        the operations they afford — full contract at operation://{kind}/{name}),
        the rules that apply, the solvers whose reads cover the slice. A workspace
        may expose derived branches (recomputed from their source on every read) —
        inspect and link to them, don't edit. `kinds` adds `kinds_under`: the kinds
        beneath the node at any depth, with how many of each (a walk of the branch,
        so asked for, not sent on every read)."""
        ws, caller = at(ctx)
        if isinstance(ws, str):
            return {"error": ws}
        return slice_at(ws, path, depth, caller, kinds=kinds)

    @mcp.tool(structured_output=True)
    def tree_find(query: str | None = None, kind: str | None = None,
                  has_param: str | None = None, links_to: str | None = None,
                  under: str = "", current_only: bool = False,
                  payload: dict[str, Any] | None = None,
                  limit: int = 20, where: str | None = None,
            ctx: Context | None = None) -> dict[str, Any]:
        """Search the Quern instead of walking it — when the user names an element,
        locate it in one call. `query` is a case-insensitive substring over a
        node's prose — id, name, kind, meta, every string in its payload and the
        sources its params cite — so the external identifier, definition or
        field name a user arrives with resolves to its node without knowing the
        path; `kind`/`has_param` match exactly; `links_to` finds every node
        referencing a path; `payload` matches payload FIELDS by value —
        {"state": "Opened"}, or {"state": ["Opened", "Proposed"]} for any of
        several — which is how you scope by state without a substring also
        matching the word in a description; `under` scopes to a branch;
        `current_only` drops nodes another node supersedes (the "what do we hold
        now?" query); `where` is a condition in the rule grammar, with `self` the
        node it is asked of — `kind == 'state'` nodes where
        `len(linked(self, 'deadline')) == 0` — keeping the nodes it holds for,
        read-only, without writing a rule; `unjudged` counts the nodes it read
        something absent on. Returns paths + a one-line summary each;
        then tree_get the one you meant. Purely structural."""
        ws, caller = at(ctx)
        if isinstance(ws, str):
            return {"error": ws}
        unjudged: list[str] = []
        try:
            # one past the limit, so `truncated` says there IS more, not that the limit was met
            hits = treemod.find_nodes(ws.effective(), query=query, kind=kind,
                                      has_param=has_param, links_to=links_to,
                                      under=under, current_only=current_only,
                                      payload=payload, limit=limit + 1, where=where,
                                      unjudged=unjudged)
        except ValueError as e:
            return {"error": str(e)}
        truncated = len(hits) > limit
        hits = hits[:limit]
        return {"matches": [
            {"path": p, "kind": n.kind or None, "name": n.name or None,
             "shape": (n.payload.get("shape") or {}).get("op"),
             "params": sorted(n.params) or None,
             "links": {k: v for k, v in n.links.items()} or None}
            for p, n in hits],
            "truncated": truncated,
            # the nodes `where` read something absent on: an empty answer then says whether
            # nothing matched or nothing could be judged; on a truncated answer, of the
            # nodes judged before the search stopped
            **({"unjudged": len(unjudged)} if where is not None else {})}

    @mcp.tool()
    def tree_brief(all: bool = False, fat: bool = False, under: str = "",
            ctx: Context | None = None) -> str:
        """The working set — one line per current entry: kind, path, name, the links
        it declares, the params still ungrounded, the rules red on it; under headings
        where the tree has sections (a kind declared `section`), `under=PATH` for one
        branch alone.
        START HERE on an unfamiliar tree. This is the table of contents and tree_get
        is the chapter: reading a tree by tree_get('') costs its whole history to
        find the dozen claims that still bind, which is the cost this exists to
        refuse. What is settled is counted in a trailer rather than spent on —
        `all=True` shows superseded entries instead of omitting them, `fat=True`
        appends each entry's word count and sorts by it (the curation view: the
        first line is the first thing to tighten). Vocabulary-blind, like every
        verb here — kinds are labels, and nothing in it knows what a debt is."""
        ws, caller = at(ctx)
        if isinstance(ws, str):
            return ws
        return briefmod.brief(ws.effective(), all=all, fat=fat, under=under)

    @mcp.tool()
    def tree_layout(under: str, by: str, entry: int | None = None,
            ctx: Context | None = None) -> str:
        """A branch laid out as a linear sheet to work through in order. The leaves
        beneath `under` become numbered entries in the branch's order; each entry
        shows in full the nodes it places - the targets of its `by` link, in the order
        it lists them - with what each links to and what links to each; every other
        node referred to is printed where it is referred to, with what it says, the
        entry that places it, and whether that entry comes earlier or later. Nothing
        is left to look up: an entry can be worked on alone. `entry=N` gives entry N
        alone; without it the whole sheet, headed by what each field and link used
        means in the vocabulary's words. Reads only; vocabulary-blind - which branch
        and which link are for the tree's vocabulary to say."""
        ws, caller = at(ctx)
        if isinstance(ws, str):
            return ws
        return layoutmod.layout(ws.effective(), under, by, entry)

    @mcp.tool()
    def tree_delete(path: str,
            ctx: Context | None = None) -> str:
        """Delete the node at `path`, with its whole branch."""
        ws, caller = at(ctx)
        if isinstance(ws, str):
            return ws
        _refusing(ws, path, caller)
        node = treemod.delete_node(ws.quern, path)
        ws.save()
        out = f"deleted '{path}' ({len(node.children)} children went with it)"
        # What you delete can break what remains — a room that other rooms still claim to
        # adjoin, a boundary a design is still scribed to. The parent hears about it.
        broke = _broke(ws, "/".join(treemod._segs(path)[:-1]))
        return out + (broke if broke.startswith("\n") else "")

    @mcp.tool(structured_output=True)
    def tree_commit(changes: list[dict[str, Any]],
                    acknowledge: list[str] | None = None,
            ctx: Context | None = None) -> dict[str, Any]:
        """Apply a change-set — [{op: 'set'|'delete', path, node?}] — atomically,
        under authoring's one invariant: the committed tree's red set never changes
        silently. Green stays green; a set that would CREATE reds is refused whole
        (nothing written) and returns them by name; commit deliberately by naming
        each in `acknowledge` — the acknowledgment is recorded on the root. Use
        this over bare tree_set when a change should stand or fall with its
        consequences; drafts that are legitimately incomplete belong in one
        change-set with what completes them."""
        ws, caller = at(ctx)
        if isinstance(ws, str):
            return {"error": ws}
        try:
            return commit_changes(ws, changes, acknowledge, caller)
        except Exception as e:
            return {"error": str(e)}

    @mcp.tool()
    def tree_vocabulary(kind: str | None = None, description: str | None = None,
                        params: dict[str, str] | None = None,
                        links: dict[str, str] | None = None,
                        operations: dict[str, dict[str, Any]] | None = None,
            ctx: Context | None = None) -> str:
        """The tree's semantics, as data. No arguments: list every kind defined
        (stored + pinned packages + the domain's starter kinds). With kind +
        description: define or refine what that kind means, and optionally what its
        params/links stand for and what `operations` it affords — name:
        {contract, description, params_doc, medium}, binding the kind to a solver
        contract that makes sense on it (fetch the full contract at
        operation://{kind}/{name}, execute with tree_solve). Nothing branches on
        kinds — they mean exactly what this vocabulary says."""
        ws, caller = at(ctx)
        if isinstance(ws, str):
            return ws
        voc = ws.quern.vocabulary
        if kind is None:
            have = {k.kind for k in ws.effective().vocabulary}
            merged = [*ws.effective().vocabulary,
                      *(k for k in ws.starter_vocabulary() if k.kind not in have)]
            return "\n".join(f"[{k.kind}] {k.description}"
                             + (f" params: {k.params}" if k.params else "")
                             + (f" links: {k.links}" if k.links else "")
                             + (f" operations: {sorted(k.operations)}"
                                if k.operations else "") for k in merged)
        if description is None:
            entry = next((k for k in voc if k.kind == kind), None)
            return (f"[{entry.kind}] {entry.description} params: {entry.params} "
                    f"links: {entry.links}"
                    + (f" operations: {sorted(entry.operations)}"
                       if entry.operations else "")
                    ) if entry else f"kind '{kind}' is not defined."
        ops = ({name: treemod.OperationDef.model_validate(o)
                for name, o in operations.items()}
               if operations is not None else None)
        entry = next((k for k in voc if k.kind == kind), None)
        if entry is None:
            voc.append(KindDef(kind=kind, description=description,
                               params=params or {}, links=links or {},
                               operations=ops or {}))
        else:
            entry.description = description
            if params is not None:
                entry.params = params
            if links is not None:
                entry.links = links
            if ops is not None:
                entry.operations = ops
        ws.save()
        return f"defined kind '{kind}'"

    @mcp.tool()
    def tree_rule(name: str | None = None, expr: str | None = None,
                  description: str = "", kind: str | None = None,
                  path: str | None = None, remove: bool = False,
            ctx: Context | None = None) -> str:
        """The tree's checks, as data. No arguments: list the rules. With name +
        expr: register one — a boolean expression whose builtins are STRUCTURAL only
        (param, nodes, params_of, count, sum/len/abs/min/max, ctx, superseded,
        unsupported(p, rel) — how many of what p leans on via `rel` are superseded
        or gone, so a rule can ask whether a claim's supports still stand —
        uses/where_used, the reuse folds rollup(under, mult, value) /
        tally(under, kind, mult) — mult/value name params, data not schema —
        the trace verbs over event subtrees: before(a, b) document order,
        preceding/following(p, kind?) earlier/later siblings, index(p),
        at(parent, i), parent(p) — so a scenario whose children are events is
        checkable ('the confirmation email precedes the charge') — and
        and/or/not) plus one bridge to meaning: solve('contract', args…), e.g.
        solve('geometry/bbox_h', 'pieces/x'). Contracts come from packages. Scope
        with `kind` (per node of that kind; its params + `self` in scope) or `path`;
        neither = global. Rules run in tree_check; `remove` deletes one."""
        ws, caller = at(ctx)
        if isinstance(ws, str):
            return ws
        rules = ws.quern.rules
        if name is None:
            if not rules:
                return "no rules yet — register one with name + expr."
            return "\n".join(f"[{r.name}] {r.expr}"
                             + (f" (kind={r.kind})" if r.kind else "")
                             + (f" (path={r.path})" if r.path else "")
                             + (f" — {r.description}" if r.description else "")
                             for r in rules)
        existing = next((r for r in rules if r.name == name), None)
        if remove:
            if existing is None:
                return f"no rule '{name}'"
            rules.remove(existing)
            ws.save()
            return f"removed rule '{name}'"
        if expr is None:
            return f"[{existing.name}] {existing.expr}" if existing else f"no rule '{name}'"
        new = treemod.Rule(name=name, expr=expr, description=description,
                           kind=kind, path=path)
        if existing is None:
            rules.append(new)
        else:
            rules[rules.index(existing)] = new
        ws.save()
        return f"registered rule '{name}' — it will run in tree_check"

    @mcp.tool()
    def tree_check(path: str = "", rule: str | list[str] | None = None,
            ctx: Context | None = None) -> str:
        """Run every applicable rule at or under `path` — the domain's data checks.
        Structural only; domain summaries (e.g. geometry's bounding box / volume via
        tree_measure) are registered by the domain's own tools, not here.

        `rule` narrows the run to the rule(s) named. That is the "is this still
        wrong?" question — one rule, one node, asked after doing something about it
        — and it costs that rule's reads instead of the whole tree's. Naming a rule
        also prints what each evaluation READ: every param, solve, linked and ctx
        call with its arguments and the value it returned, so a red arrives with the
        values behind it. A name no rule carries is an error, never an empty pass."""
        ws, caller = at(ctx)
        if isinstance(ws, str):
            return ws
        try:
            results = treemod.run_rules(ws.effective(), path, rules=rule,
                                        trace=rule is not None)
        except ValueError as e:
            return str(e)
        if not results:
            return ("no rules apply — register some with tree_rule." if rule is None
                    else f"no node in scope for {rule} at '{path}'.")
        lines = []
        for r in results:
            state = {"holds": "PASS", "broken": "FAIL", "absent": "ABSENT", "error": "ERROR"}[r.verdict]
            where = f" @ {r.node}" if r.node else ""
            detail = f" ({r.detail})" if r.detail else ""
            lines.append(f"{state} {r.rule}{where}{detail}")
            for read in r.reads:
                args = ", ".join(_short(a) for a in read.args)
                lines.append(f"     {read.call}({args}) -> {_short(read.value)}")
        return "\n".join(lines)

    @mcp.tool(structured_output=True)
    def tree_verdicts(path: str = "", ctx: Context | None = None) -> dict[str, Any]:
        """Every rule's verdict at or under `path`, as data, for a viewer that marks and
        counts reds: each verdict with the rule, the node ('' for a rule that names no
        node), the node's name, the verdict (holds, broken, absent, error) and its
        detail; and each rule that gave one, with its kind, path, description and
        expression, from the effective tree (pinned packages' rules included). The
        report tree_check prints, without a parser between it and a page."""
        ws, caller = at(ctx)
        if isinstance(ws, str):
            return {"error": ws}
        tree = ws.effective()
        # with the kept verdicts the commit gate keeps: a read after a write judges again
        # only what the write moved
        results = treemod.run_rules(tree, path, verdicts=_verdicts(ws))
        names: dict[str, str | None] = {}
        for r in results:
            if r.node and r.node not in names:
                n = tree.get(r.node, depth=0)
                names[r.node] = (n.name or None) if n is not None else None
        judged = {r.rule for r in results}
        return {
            "verdicts": [{"rule": r.rule, "node": r.node, "name": names.get(r.node),
                          "verdict": r.verdict, "detail": r.detail or None} for r in results],
            "rules": [{"name": r.name, "kind": r.kind, "path": r.path,
                       "description": r.description or None, "expr": r.expr}
                      for r in tree.rules if r.name in judged],
        }

    @mcp.tool(structured_output=True)
    def tree_roll(against: list[dict[str, Any]] | None = None,
                  excused: list[str] | None = None,
            ctx: Context | None = None) -> dict[str, Any]:
        """What the tree holds now, as {path, kind, digest} per node — and, given a
        roll you kept from last time, what changed since.

        Every rule runs against the tree as it is, so no rule can see what was
        REMOVED: a deleted node is not red, it is absent. The roll is what makes
        absence and silent rewriting mechanical. Keep the `roll` this returns; hand
        it back as `against` on the next read and you get `vanished` (on the roll,
        no longer here), `rewritten` (still here, still its kind, no longer saying
        what it said — the digest covers name, payload and each param's value, and
        deliberately not grounding or meta, so re-reading an unchanged record is not
        a change) and `rekinded` (here, under a different kind).

        `excused` spares paths whose removal was intended, and spares their whole
        subtree. The comparison is against the roll you hold, never against git —
        a gate diffing a committed roll is `quern.roll.audit`, not this."""
        ws, caller = at(ctx)
        if isinstance(ws, str):
            return {"error": ws}
        tree = ws.effective()
        out: dict[str, Any] = {"roll": rollmod.roll(tree)}
        if against is not None:
            out.update(rollmod.compare(tree, against, excused or []))
        return out

    @mcp.tool()
    def tree_solver(name: str | None = None, description: str = "",
                    wasm_b64: str | None = None, reads: list[str] | None = None,
                    params_doc: dict[str, str] | None = None,
                    medium: str = "wasm", remove: bool = False,
            ctx: Context | None = None) -> str:
        """The tree's artifacts, as data — capabilities you submit, stored by
        content hash and served from artifact://{sha}. No arguments: list them.
        With name + wasm_b64 (base64 of the content, whatever the medium): register
        one. `medium` says what the content is — 'wasm' (default): sandboxed
        compute; ABI: export 'memory', 'alloc(len)->ptr',
        'run(ptr,len)->(ptr<<32|len)'; input JSON {path, slice, params}; output
        {diagnostics:[str], proposals:[{path, param, value, note?}]}; run it with
        tree_solve (fuel + memory only: no filesystem, network or imports), and it
        never writes the tree — it proposes, you apply with tree_set. 'web': a
        self-contained HTML/JS bundle a host renders against a node slice, for the
        user. 'prose': instructions an agent follows with the generic verbs. Only
        wasm output may enter the tree as derived — the other media serve
        experience and guidance, never values. `reads` declares the only branch
        prefixes wasm may see."""
        ws, caller = at(ctx)
        if isinstance(ws, str):
            return ws
        # A READ sees the effective tree — pinned package solvers included, which is most
        # of them and the only way to inspect one you did not author. A WRITE (register,
        # remove) acts on ws.quern, the writable stored tree: a pin is immutable content,
        # not something this verb may edit. Confusing the two is what made `tree_solver`
        # answer "no artifact" for a solver plainly listed in the same slice's semantics.
        listed = ws.effective().solvers
        writable = ws.quern.solvers
        if name is None:
            if not listed:
                return "no artifacts yet — register one with name + wasm_b64."
            return "\n".join(f"[{s.name}]"
                             + (f" ({s.medium})" if s.medium != "wasm" else "")
                             + f" {s.blob[:12]}… reads: {', '.join(s.reads) or '(nothing)'}"
                             + (f" — {s.description}" if s.description else "") for s in listed)
        if remove:
            existing = next((s for s in writable if s.name == name), None)
            if existing is None:
                return (f"no solver '{name}' in the writable tree"
                        + (" — it is pinned from a package, which this cannot remove"
                           if any(s.name == name for s in listed) else ""))
            writable.remove(existing)
            ws.save()
            return f"removed solver '{name}' (its blob stays in the content store)"
        existing = next((s for s in writable if s.name == name), None)
        if wasm_b64 is None:
            shown = existing or next((s for s in listed if s.name == name), None)
            if shown is None:
                return f"no artifact '{name}'"
            origin = "" if existing is not None else " (pinned from a package)"
            # `medium` describes a BLOB; a native has none, so naming it there would print
            # the contradictory "(wasm) native". Say what runs — native, or the blob's medium.
            how = "native" if shown.native else f"{shown.medium} blob {shown.blob[:12]}…"
            return (f"[{shown.name}] {how}{origin} "
                    f"reads: {shown.reads} params: {shown.params_doc} — {shown.description}"
                    + (f" (content: artifact://{shown.blob})" if shown.blob else ""))
        try:
            content = base64.b64decode(wasm_b64, validate=True)
        except Exception:
            return "wasm_b64 is not valid base64"
        try:
            sha = solvermod.save_blob(ws.blob_dir, content)
        except solvermod.SolverError as e:
            return str(e)
        new = solvermod.SolverDef(name=name, description=description, blob=sha,
                                  medium=medium, reads=reads or [],
                                  params_doc=params_doc or {})
        if existing is None:
            writable.append(new)
        else:
            writable[writable.index(existing)] = new
        ws.save()
        if medium == "wasm":
            return (f"registered solver '{name}' @ {sha[:12]}… reading "
                    f"{reads or '(nothing)'} — invoke it with tree_solve, or fetch "
                    f"artifact://{sha} to run it client-side")
        return (f"registered {medium} artifact '{name}' @ {sha[:12]}… — serve it "
                f"from artifact://{sha}; it proposes no values (only wasm does)")

    @mcp.resource("solver://{sha}", name="Solver module", mime_type="application/wasm")
    def solver_module(sha: str) -> bytes:
        """A solver's code, by content hash — for clients that run solvers
        THEMSELVES. Fetch it, execute it in your own sandbox with the ABI
        (memory/alloc/run, JSON in and out), and apply the proposals you accept with
        tree_set, stamped provenance='derived', source 'solver <name>@<sha8>
        (client-run)'. The hash IS the identity: what you fetched is what everyone
        else runs. (artifact://{sha} is the same store's general channel, media
        beyond wasm included.)"""
        ws = resolve(get_ws)
        if isinstance(ws, str):
            raise ValueError(ws)
        return librarymod.solver_blob(ws.blob_dir, ws.library, sha)

    @mcp.resource("artifact://{sha}", name="Artifact",
                  mime_type="application/octet-stream")
    def artifact_content(sha: str) -> bytes:
        """Any stored artifact, by content hash — the one distribution channel
        for every medium: wasm modules (run under the ABI), web bundles (render
        against a node slice, for the user), prose skills (read and follow with
        the generic verbs). The medium is data on the descriptor that names this
        hash (tree_solver, or the package that ships it). Only wasm output may
        enter the tree as derived; whatever a user does in a web bundle comes
        back through tree_set, stamped as user input."""
        ws = resolve(get_ws)
        if isinstance(ws, str):
            raise ValueError(ws)
        return librarymod.solver_blob(ws.blob_dir, ws.library, sha)

    @mcp.resource("operation://{kind}/{name}", name="Operation contract",
                  mime_type="application/json")
    def operation_contract(kind: str, name: str) -> str:
        """The full contract behind an operation a slice's semantics surfaced:
        the operation's binding plus the solver descriptor its `contract` resolves
        to in this workspace (None when nothing provides it yet). Execute through
        the existing verb — tree_solve(contract, path) — or fetch the module at
        solver://{sha} and run it client-side."""
        ws = resolve(get_ws)
        if isinstance(ws, str):
            raise ValueError(ws)
        eff = ws.effective()
        have = {k.kind for k in eff.vocabulary}
        merged = [*eff.vocabulary,
                  *(k for k in ws.starter_vocabulary() if k.kind not in have)]
        entry = next((k for k in merged if k.kind == kind), None)
        if entry is None or name not in entry.operations:
            raise ValueError(f"no operation '{name}' on kind '{kind}'")
        op = entry.operations[name]
        solver = next((s for s in eff.solvers if s.name == op.contract), None)
        return json.dumps({"kind": kind, "operation": name, **op.model_dump(),
                           "solver": solver.model_dump() if solver else None})

    @mcp.tool(structured_output=True)
    def tree_solve(name: str, path: str = "", params: dict[str, Any] | None = None,
            ctx: Context | None = None) -> dict[str, Any]:
        """Run a registered solver on a branch it may read — sandboxed wasm, or a
        native contract a package ships (native contracts see the effective tree;
        wasm sees only the slice at `path`). Returns diagnostics and proposals —
        each proposal carries a ready-to-apply Quantity stamped provenance='derived'
        with the solver's identity, so a computed number is distinguishable from a
        measured one. Nothing is written: apply the proposals you accept with
        tree_set. Clients may instead fetch a wasm module at solver://<sha> and run
        the same ABI locally."""
        ws, caller = at(ctx)
        if isinstance(ws, str):
            return {"error": ws}
        effective = ws.effective()
        solver = next((s for s in effective.solvers if s.name == name), None)
        if solver is None:
            return {"error": f"no solver '{name}' — register it with tree_solver "
                             "or install a package that carries it"}
        if not solvermod.path_allowed(solver.reads, path):
            return {"error": f"solver '{name}' declared reads {solver.reads} — "
                             f"'{path}' is outside them"}
        node = treemod.get_node(effective, path)
        if node is None:
            return {"error": f"no node at '{path}'"}
        if solver.native:
            # A first-class implementation of the contract (register_native),
            # declared by a package with native=True. Until now these were
            # reachable only from inside rule expressions — an agent could be
            # judged by a contract it could never ask. Same output validation and
            # the same stamp as wasm: trusted server code is still compute, and
            # its output is still only as good as its inputs.
            fn = treemod.NATIVE.get(solver.name)
            if fn is None:
                return {"error": f"'{name}' is a native contract this server does "
                                 "not implement — nothing registered under that name"}
            try:
                out = solvermod.run_native(fn, effective, path, params)
            except solvermod.SolverError as e:
                return {"error": str(e)}
            return {"solver": name, "blob": "native",
                    "diagnostics": out["diagnostics"],
                    **({"value": out["value"]} if "value" in out else {}),
                    "proposals": solvermod.stamp(out["proposals"], name, "native", path)}
        if solver.medium != "wasm":  # the purity boundary: only compute proposes values
            return {"error": f"'{name}' is a {solver.medium} artifact, not compute — "
                             "only wasm output may enter the tree as derived. Fetch "
                             f"artifact://{solver.blob} and interpret it host-side."}
        try:
            wasm = librarymod.solver_blob(ws.blob_dir, ws.library, solver.blob)
            if solvermod.is_calc(wasm):   # the numeric ABI: params {"args": [numbers]}
                value = solvermod.run_calc(wasm, list((params or {}).get("args") or []),
                                           fuel=solver.fuel)
                return {"solver": name, "blob": solver.blob[:12], "value": value,
                        "diagnostics": [], "proposals": []}
            out = solvermod.run_solver(
                wasm, {"path": path, "slice": node.model_dump(exclude_none=True),
                       "params": params or {}}, fuel=solver.fuel)
        except solvermod.SolverError as e:
            return {"error": str(e)}
        return {"solver": name, "blob": solver.blob[:12],
                "diagnostics": out["diagnostics"],
                "proposals": solvermod.stamp(out["proposals"], name, solver.blob, path)}

    @mcp.tool()
    def tree_package(name: str | None = None, install: str | None = None,
                     uninstall: str | None = None,
                     publish: dict[str, Any] | None = None,
                     prefer: dict[str, str] | None = None,
            ctx: Context | None = None) -> str:
        """The semantic package library — capitalized vocabulary, rules and solvers,
        shared across every account on this server. No arguments: list the library
        and this workspace's pins. install='name@version' pins a package — its whole
        dependency closure applies (its requires, transitively), your own entries
        always winning; a broken closure (missing dep, two versions of one name) is
        refused at pin time, and so is a name (kind, rule or solver) two pinned
        packages both define when neither requires the other. prefer={name: package}
        says which package's definition this workspace uses for such a name, alone or
        with install; an entry that settles no clash is refused. The pin records the package's content digest, so it
        keeps meaning these exact semantics even against another library. uninstall removes the pin. publish submits {name,
        version, description, requires: [{name, version}], vocabulary, rules,
        solvers: [{name, description, reads, wasm_b64, medium: wasm|web|prose}],
        examples, counter_examples: [{rule, nodes, because}], demonstrations:
        [{contract, nodes, args, expect (and tolerance) | expect_proposals | expect_error, because}],
        derivations: [{formula, arguments, premises: [{id, from, says}], steps: [{id, claim,
        using: [{equation, with}]}], domain, tolerance}] (proofs of a calc module's formula, checked
        with quern's derivation extra)}. Publishing is proof-gated: every rule must be exercised by the
        package's own examples and pass — examples run with the requires closure
        staged beneath, so extending packages prove themselves in the semantics
        they will live in; every wasm solver must meet the ABI (web/prose
        artifacts are stored content-addressed, served from artifact://{sha},
        never executed). requires pin exact versions of already-published
        packages. Versions are immutable — ship a new one to evolve."""
        ws, caller = at(ctx)
        if isinstance(ws, str):
            return ws
        lib = ws.library
        if publish is not None:
            try:
                blobs: dict[str, bytes] = {}
                defs = []
                for s in publish.get("solvers") or []:
                    if "wasm_b64" in s:
                        blobs[s["name"]] = base64.b64decode(s["wasm_b64"], validate=True)
                    defs.append(solvermod.SolverDef(
                        name=s["name"], description=s.get("description", ""),
                        blob=s.get("blob", ""), medium=s.get("medium", "wasm"),
                        reads=s.get("reads", []),
                        params_doc=s.get("params_doc", {})))
                pkg = librarymod.Package(
                    name=publish["name"], version=publish["version"],
                    description=publish.get("description", ""), publisher=ws.label,
                    requires=[treemod.PackageRef.model_validate(r)
                              for r in publish.get("requires", [])],
                    vocabulary=[KindDef.model_validate(k) for k in publish.get("vocabulary", [])],
                    rules=[treemod.Rule.model_validate(r) for r in publish.get("rules", [])],
                    solvers=defs,
                    examples=[treemod.Node.model_validate(n) for n in publish.get("examples", [])],
                    counter_examples=[librarymod.CounterExample.model_validate(c)
                                      for c in publish.get("counter_examples", [])],
                    demonstrations=[treemod.Demonstration.model_validate(d)
                                    for d in publish["demonstrations"]]
                    if publish.get("demonstrations") else None,
                    derivations=publish.get("derivations") or None)
                proof = lib.publish(pkg, blobs)
            except Exception as e:
                return f"not published: {e}"
            return (f"published {pkg.name}@{pkg.version} — proof: "
                    + "; ".join(proof or ["no rules, no solvers — pure vocabulary"]))
        if install is not None:
            if "@" not in install:
                return "install takes 'name@version' — see the list for versions"
            pname, version = install.rsplit("@", 1)
            pkg = lib.get(pname, version)
            if pkg is None:
                return f"no {pname}@{version} in the library"
            pins = ws.quern.packages
            trial = [p for p in pins if p.name != pname]
            # The pin records the digest of what was actually inspected, so the
            # name keeps meaning these bytes even against a different library.
            trial.append(treemod.PackageRef(
                name=pname, version=version,
                sha256=librarymod.package_digest(pkg)))
            chosen = {**ws.quern.prefer, **(prefer or {})}
            try:  # refuse a broken closure or an unsettled clash at pin time, not on first read
                lib.resolve(Quern(packages=trial, prefer=chosen))
            except ValueError as e:
                return f"not pinned: {e}"
            pins[:] = trial
            ws.quern.prefer = chosen
            ws.save()
            return (f"pinned {pname}@{version} "
                    f"(sha256:{trial[-1].sha256[:12]}…) — its semantics (and its "
                    "requires' closure) apply here now, yours winning")
        if prefer is not None:
            chosen = {**ws.quern.prefer, **prefer}
            try:
                lib.resolve(Quern(packages=ws.quern.packages, prefer=chosen))
            except ValueError as e:
                return f"not preferred: {e}"
            ws.quern.prefer = chosen
            ws.save()
            return "this workspace now uses " + ", ".join(
                f"{p}'s '{n}'" for n, p in sorted(prefer.items()))
        if uninstall is not None:
            pins = ws.quern.packages
            before = len(pins)
            pins[:] = [p for p in pins if p.name != uninstall]
            if len(pins) == before:
                return f"no pin on '{uninstall}'"
            # a preference that no longer settles a clash would make the tree refused
            still = librarymod.clashing_names(ws.quern, lib.resolve(ws.quern, strict=False))
            ws.quern.prefer = {n: p for n, p in ws.quern.prefer.items()
                               if n in still and p != uninstall}
            ws.save()
            return f"unpinned '{uninstall}'"
        if name is not None:
            entries = [(v, lib.get(name, v)) for v in dict(lib.list()).get(name, [])]
            if not entries:
                return f"no package '{name}' in the library"
            return "\n".join(
                f"{name}@{v} — {pkg.description or '(no description)'} "
                f"[{len(pkg.vocabulary)} kinds, {len(pkg.rules)} rules, "
                f"{len(pkg.solvers)} solvers, {len(pkg.examples)} examples] "
                f"by {pkg.publisher or '?'}"
                + (" requires: " + ", ".join(f"{r.name}@{r.version}"
                                             for r in pkg.requires)
                   if pkg.requires else "")
                + f"\n  sha256:{librarymod.package_digest(pkg)}"
                for v, pkg in entries)
        listing = lib.list()
        pins = {p.name: p.version for p in ws.quern.packages}
        lines = []
        for pname, versions in listing:
            mark = f" — pinned @{pins[pname]}" if pname in pins else ""
            missing = (" (PIN DANGLES: version absent)"
                       if pname in pins and pins[pname] not in versions else "")
            lines.append(f"[{pname}] versions: {', '.join(versions)}{mark}{missing}")
        for pname, version in pins.items():
            if pname not in dict(listing):
                lines.append(f"[{pname}] PIN DANGLES: @{version} pinned but the "
                             "package is not in the library")
        if not any("PIN DANGLES" in line for line in lines):
            try:  # the transitive hole a per-pin check misses: requires + diamonds
                lib.resolve(ws.quern)
            except ValueError as e:
                lines.append(f"CLOSURE BROKEN: {e}")
        return "\n".join(lines) if lines else \
            "the library is empty — publish the first package with publish={...}"


def slice_at(ws: "Workspace", path: str = "",
             depth: int | None = None, caller: Any = None,
             kinds: bool = False) -> dict[str, Any]:
    """One slice of a workspace's effective tree, with the semantics and the relational
    envelope that make it readable on its own.

    Module-level and public because it has two callers that must not drift: `tree_get`,
    and the navigator's `tree_app` entry tool, which is the same read plus a label. They
    had a slice builder each, and the copies had already diverged in how they pruned —
    one dropped the children past `depth`, the other left a count in their place, so the
    UI's "has children" test answered differently depending on which tool it asked.
    """
    composed = ws.effective()
    node = treemod.get_node(composed, path)
    if node is None:
        return {"error": f"no node at '{path}'"}
    data = node.model_dump(exclude_none=True)
    if depth is not None:
        _prune(data, depth)
    semantics = treemod.semantics_at(composed, path, depth)
    if semantics:
        data["semantics"] = semantics
    # The relational envelope: what names this node (links are navigable in both
    # directions), and which paths are no longer current belief - so a viewer can dim
    # the archaeology without a second round-trip.
    if path:
        rev = treemod.linked_from(composed, path)
        if rev:
            data["linked_from"] = rev
        cited = treemod.referenced_from(composed, path)
        if cited:
            data["referenced_from"] = cited
    stale = treemod.superseded_paths(composed)
    if stale:
        data["superseded"] = stale
    # On request, the kinds beneath the node at any depth, with how many of each: what a
    # viewer offers to ask about the branch, where the semantics carry two levels only.
    if kinds:
        under: dict[str, int] = {}
        anchor = "/".join(s for s in path.split("/") if s)
        for p, n in composed.walk(path):
            if n.kind and p != anchor:
                under[n.kind] = under.get(n.kind, 0) + 1
        data["kinds_under"] = under
    # Every node the slice names - its link targets, the sources linking or referring here, and the
    # payload fields a kind declares name a node (KindDef.refs) - with its name and kind,
    # or None where no node has that path, so a viewer shows each as what it is without
    # a read per name.
    named = _targets(composed, path, depth,
                     {**(data.get("linked_from") or {}), **(data.get("referenced_from") or {})})
    if named:
        data["targets"] = named
        # ...and what each named kind means, so a viewer reads a target's kind as it reads
        # the slice's own (an edge kind's ends, above all) without a read per kind
        kinds = data.setdefault("semantics", {}).setdefault("kinds", {})
        for k in {t["kind"] for t in named.values() if t and t.get("kind")} - set(kinds):
            kd = next((v for v in composed.vocabulary if v.kind == k), None)
            if kd is not None:
                kinds[k] = kd.model_dump(exclude_defaults=True)
    # Whether this node can be written here, asked of the workspace's own guard, so a
    # viewer offers no edit it would refuse. A guard refuses with PermissionError.
    try:
        guard(ws, path, caller)
    except PermissionError:
        data["writable"] = False
    return data


def _targets(tree: Any, path: str, depth: int | None,
             linked_from: dict[str, list[str]]) -> dict[str, Any]:
    """Every node the slice at `path` names, down to the depth whose links and payloads
    it carries, with that node's name and kind, or None where it is missing."""
    out: dict[str, Any] = {}
    declared = {k.kind: k.refs for k in tree.vocabulary if k.refs}

    def name(t: str) -> None:
        if t not in out:
            n = tree.get(t, depth=0)
            out[t] = None if n is None else {"name": n.name or None, "kind": n.kind or None}

    for sources in linked_from.values():
        for t in sources:
            name(t)
    reach = depth
    anchor = "/".join(s for s in path.split("/") if s)
    for p, node in tree.walk(path):
        rel = p[len(anchor):].lstrip("/") if anchor else p
        if reach is not None and len([s for s in rel.split("/") if s]) > reach:
            continue
        for targets in node.links.values():
            for t in targets:
                name("/".join(s for s in t.split("/") if s))
        for field, under in declared.get(node.kind, {}).items():
            for t in treemod.ref_targets(node, field, under):
                name(t)
    return out


def _prune(data: dict[str, Any], depth: int) -> None:
    kids = data.get("children") or []
    if depth <= 0 and kids:
        # the next level by kind and name: what a reader needs to choose a child to
        # open by its path, and what `said_words` counts of it
        data["children"] = [{k: c[k] for k in ("id", "kind", "name") if k in c}
                            for c in kids]
        return
    for c in kids:
        _prune(c, depth - 1)
