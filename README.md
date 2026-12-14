# quern

quern is a Python substrate for trees whose semantics are written in prose, at the node that needs them, while the work is happening. Rules go red on the node that breaks them, and nothing reaches anybody else without the evidence for what it claims.

The claim it rests on: **meaning does not have to be formal to be actionable.**

## Why: knowledge that moves as fast as the work

Designing anything takes three kinds of knowledge — **semantics** (what the things mean), **models** (what must hold between them), **solvers** (what computes over them). Until now you could write them down cheaply, or you could make them actionable. Not both.

Cheap is a document, a spreadsheet, a wiki. A new column, a new heading, a new paragraph costs seconds and needs nobody's agreement — which is why most of what a team knows lives there. What you cannot do is get anything to act on it. A spreadsheet computes over the numbers and knows nothing about what they are: the column name is a string, the rule you had in mind is a comment or nothing at all, and a figure somebody guessed in a meeting sits in a cell that looks exactly like the one that was measured. It travels perfectly well — a spreadsheet is the most effective thing most organisations have for moving knowledge around — but nothing that arrives with it says whether any of it holds.

Actionable meant formal. Give a machine a schema, a type system, an ontology, and it can validate, infer, compute, and exchange with a team on another continent that never met you. The price is the formalizing: the terms have to be settled before anybody uses one, by whoever owns the definitions, and extending them means going back to that owner and waiting.

The shared model is that second road taken as far as it goes — one ontology, one canonical schema, authored up front and handed to everyone else. Sometimes it works, and it is worth being precise about when. SNOMED CT and the Gene Ontology are maintained by permanent institutions over domains whose subject matter exists independently of any project — a disease and a gene are there whether or not you are modelling them today — and both are load-bearing infrastructure for entire fields.

The failures share the opposite shape, and they are not small. HL7 v3 spent a decade building a canonical Reference Information Model for health information; implementers largely would not adopt it, and FHIR exists because the industry needed something it could actually build against. Cyc spent forty years encoding common sense into one consistent ontology and never reached the general reasoning it was for. The Semantic Web's vision of universal linked ontologies produced, in the end, mostly schema.org — small, pragmatic, and nothing like the plan. In each case the ambition was to finish the vocabulary before the work, and in each case the vocabulary was itself part of what was being worked out.

Not because formalism is wrong — a schema that fits its subject is a gift, and the two above are proof of it. Because formalizing had to come **first**, and the work is what teaches you the words. You find the distinction that turns out to matter halfway through; you find the rule you should have had just after something has broken for want of it. A vocabulary that must be finished before the work can only be finished before anyone knows what it is for.

**What changed is not that meaning got cheaper to write down. It is that meaning no longer has to be formal to be actionable.**

A model needs no reduction to structure at all. It reads the sentence a practitioner would have written anyway — *something known-unsound, carried deliberately, with its cost stated rather than forgotten* — and acts on it: finds the nodes that are one, tells you which of them are unpaid, refuses to let one past a gate. Nothing was formalized. So semantics can be prose, and prose can be partial where the work is partial, provisional where the thinking is provisional, invented on the spot and sharpened the next time somebody reads it.

That is why this substrate interprets none of it. What must be mechanical is kept deliberately narrow — whether a value is grounded, whether a rule holds on a node, whether a package demonstrated its claims, what a digest says — and everything that must be *meaningful* stays in language, where it can be argued with and rewritten. So semantics, models and solvers are **authored on the go**, while the design is happening, by the intelligence sitting *at* the work: not centralized in the heads of the people who once specified the system, and not frozen in its code. Meaning is written at the node that needs it, the moment it is needed, and kept.

That buys a new failure, and it is the obvious objection: cheap local meaning is a thousand private vocabularies that never converge — everyone inventing words, nobody able to read anyone else's tree. **The proof gate is the answer to it, and it is the load-bearing part of the design.** Local content costs nothing and binds nobody: invent whatever word the work needs. Leaving the local tree costs evidence.

A rule enters a package only if the package's own examples exercise it and pass, and only if a counter-example staged alone makes it fire — because every rule here passes its examples, and so does `1 == 1`. A contract enters only if it has been shown answering worked cases, at least two of them expecting different answers, since a gate reading `solve(…) == 0` cannot otherwise tell a contract that counts from one that returns zero.

What ships is pinned by digest at an exact version, which answers the other half of how knowledge is shared today. A spreadsheet passed to another team arrives as a copy: no evidence for its rules, and no version anybody can name, so the copy and the original drift apart with nothing anywhere reporting that they have. A pinned package cannot drift silently — the digest either matches or it does not — so adopting one is a fork rather than a negotiation, and the diamond that would force a negotiation is refused at pin time.

So quern does not replace the shared model — it changes what one costs to make and what it costs to be wrong: **small, local, provable and disposable**, in place of central, permanent and therefore unreachable. Innovation and capitalization become organic by design — every endeavor is a research project that is operative on the go, and the boundary between research and operations disappears, because the model you reason with *is* the model you run.

## What quern is

A **Quern** is a tree of nodes, plus the semantics that give it meaning: a vocabulary saying what each kind of node means, rules that must hold over it, and solvers that compute across it. All three are data — registered at runtime, per tree, by whoever designs there — which is why the code can interpret none of them and be mechanics and safety only.

- **A node** carries a free-text `kind`, params where every number is a `Quantity` (its unit, where it came from, and whether it is grounded), named links, an opaque payload, and children.
- **A vocabulary entry** is a name and a paragraph of prose. Nothing parses it.
- **A rule** is one expression in a small safe language, bound to a kind or to a path, which goes red on the exact node that violates it.
- **A solver** is a sandboxed module that *proposes* values, stamped with the hash of the code that produced them, and never writes the tree itself.
- **A package** is all of that, versioned and pinned by digest — and it can only be published through the proof gate.

That is the whole model. [The detail is below](#the-model-in-detail); everything between here and there is what it looks like in use.

## What people build with it

Four trees that sit about as far apart as they can, each the same three ingredients in different clothes — because the domain supplies the words, and the substrate supplies none of them:

- **A design ledger.** Kinds: decision, debt, hypothesis, gate. Rules: a decision names at least one alternative it rejected; a debt names how it is discharged; nothing unsound passes a gate. This is the tree quern keeps about itself, and the one shown below.
- **A research notebook.** Kinds: thesis, kill-criterion, confirming-signal. Rules: a belief carries at least one observation that would falsify it; a conviction is a probability. Contracts compute over a data window, so a criterion is watched rather than remembered.
- **A survey of a place.** Kinds: space, opening, boundary. Every dimension carries whether it was measured or estimated, so a rule can refuse to let anything be cut against a guess, and contracts solve the geometry the measurements leave under-determined.
- **A specification of a running system.** Kinds: promise, and the evidence that enforces it. Rules: a promise claiming to be proven must name what proves it — so a sheet of claims can be checked against the artifacts underneath instead of believed.

None of those vocabularies is quern's, and the substrate knows nothing of any of them. They are shapes, not products: each is a package of kinds, rules and contracts, authored in its own repository and pinned by digest like any other content.

## Read a tree

```bash
git clone https://github.com/xag/quern && cd quern && uv sync
```

The core needs only pydantic and wasmtime. The MCP host and the navigator need one extra: `uv sync --extra host`. Checking a derivation, a proof of a formula, needs another, which brings sympy: `uv sync --extra derivation` (`pip install 'quern[derivation]'`).

The tree most projects meet first is a **design ledger**: the decisions a codebase rests on with the alternatives they rejected, the debts it carries on purpose, the hypotheses still open, and the gates that refuse to go green while a debt is unpaid. Two commands open one, and neither needs any per-project wiring.

**`quern brief`** — one line per claim that still binds:

```bash
uv run quern brief             # the ledger of the current directory
uv run quern brief path/to/project
```

```
quern - ledger brief
[decision]  native-contracts-bypass-the-sandbox  —  A package may ship a first-class contract that does not run in wasm  {2 alternative}
[debt]  a-native-contract-is-unmetered  —  run_native grants no fuel, no memory cap and no clock  !meter  {1 discharge}
[debt]  a-host-tool-runs-on-the-event-loop  —  A CPU-bound tool makes the whole host deaf for its duration  !concurrency  {1 discharge}
[hypothesis]  heavy-compute-is-a-proposer-never-a-judge  —  A contract that is expensive never needs to be authoritative  {1 falsification}
...
[gate]  the-host-surface  —  What quern's MCP host exposes to a caller  admits->a-native-contract-is-unmetered,a-host-tool-runs-on-the-event-loop  RED(nothing-unsound-passes-a-gate)

21 entr(y/ies), ~5546 words of prose.
omitted as no longer current: 1 debt (the tree keeps them; --all shows them).
```

Every marker on a line is read off the node, never annotated by hand. `!meter` names a param that is **not grounded** — the unsound value the entry is carrying, and precisely what a gate reads to refuse. `admits->…` are the node's links, `{2 alternative}` counts its children by kind, and `RED(…)` names the rule failing on it.

Superseded entries are counted away rather than printed, with a trailer saying what was omitted; the tree keeps them and `--all` prints them marked with what superseded them. `--fat` appends each entry's wordcount and sorts by it, heaviest first — the curation view, where the first line is the first thing to tighten.

A tree can be organised in branches. A kind whose definition says `section=True` is a heading and not a claim: the brief prints such a node as `== algorithms  —  The algorithms  (14 entries, 1 RED)` with its entries indented beneath it, sections nest, and `--under algorithms` briefs one branch alone. The navigator opens the same tree folded by its sections, each with its count and its reds, and buckets by kind inside each. A tree with no section kinds reads as one list, as before.

The reds are the ones the project's check recorded. Running every rule is the slow part of a brief - on a ledger of two thousand rules it took 52 s where building the tree took 1 s - and the check runs them all before every commit anyway, so the check keeps that run: `quern.verdicts.record(tree, run_rules(tree), "ledger")` writes `ledger/verdicts.json` (per entry, a digest of what it says and the rules failed on it) and `ledger/brief.txt` (the brief as text, searchable with no build at all). The brief reads them, marks `UNCHECKED` an entry whose words changed since, and says its reds are as recorded; `--fresh` runs every rule, `--write FILE` writes the brief instead of printing it.

Two ways into one chapter, neither running a rule: `quern get <path-or-id>` prints an entry in full - its links, params, payload and its children with their reasons - and `quern find <words>` lists the entries whose path, name or payload carry every word.

A model reads it the same way: `tree_brief` serves exactly this over MCP, with the same flags. It is the table of contents and `tree_get` is the chapter — reading a tree by `tree_get('')` spends its whole history to find the dozen claims that still bind, which is the cost the brief exists to refuse.

A branch whose order is the order of a text is laid out for writing with `tree_layout(under, by)` (`quern.layout.layout`): the leaves beneath `under` become numbered entries in the branch's order, each showing in full the nodes it places (the targets of its `by` link, in the order it lists them), what each links to and what links to each. Every other node referred to is printed where it is referred to, with what it says, the entry that places it and whether that entry comes earlier or later, so an entry is worked on alone and in order with nothing to look up; `entry=N` gives one entry. The sheet is headed by what each field and link it uses means, in the vocabulary's words. Which branch and which link is the vocabulary's to say: the tool reads none of it.

**`quern navigate`** — the same tree in a browser, read-only:

```bash
uv run quern navigate          # serves http://localhost:8765 and opens it
uv run quern navigate path/to/project
```

Outline, kind prose, params with their provenance and grounding, links, and each rule's pass or fail against the node it names. Each rule in the Rules tab says how many nodes it fails on and which, and a rule can be taken out of the red totals while you look at the rest. Any list of children turns into one table per kind, its declared links, params and references as columns, sortable. A condition in the rule grammar — `len(linked(self, 'deadline')) == 0` — lists the nodes of a kind it holds for (`tree_find(where=...)`). The Graph tab draws the links around the open node; a kind that declares `edge=("from", "to")` is drawn as an arrow between those two links' targets, so transitions read as a state machine. On a wide screen the outline and the side panel are sized by dragging the dividers beside them, or with the arrow keys; on a narrow one the panes stack. A payload field a kind declares names a node — `KindDef(refs={"citations.source": "sources"})` — shows as that node's name, opening it, and as its raw value marked missing when no node has that path; `quern owed` implies the rule that it names one. The same view is served in-conversation as an MCP App, where the model browses through exactly the tools you are looking at.

Both rest on **one convention, which is the contract of the commands**: the project keeps its tree in a package `ledger/` — an `__init__.py` beside a `tree.py` — and `tree.py` exposes `build() -> Quern` that takes no arguments and resolves its own registry. A project whose tree lives elsewhere declares it once, in its `pyproject.toml` — `[tool.quern] ledger = "epure/tree.py:build"` — and every command finds it; `--module PATH[:ATTR]` overrides either for one invocation. The convention is the default, not a requirement.

**`quern serve`** — the same tools as an MCP server, over a directory, editable:

```bash
pip install "quern[host]"
quern serve                    # stdio; the tree lives in ./.quern (tree.json + library/)
quern serve path/to/dir --transport streamable-http --port 8000
```

Point any MCP client at it (`{"command": "quern", "args": ["serve", "/path/to/dir"]}`) and it holds every `tree_*` verb and the navigator app over an empty tree: define kinds with `tree_vocabulary` or pin a published vocabulary with `tree_package`, then author. This is the Workspace every hosted domain otherwise writes by hand, for the case where there is no domain yet — a tree, a client, and a first hour. A `Dockerfile` at the root builds the same server with the tree under `/data`. Several processes may share the directory: each call starts from `tree.json` as it is on disk, and a write that another process got in before is refused with `TreeChanged` (repeat it) rather than saved over the other change.

**Checking it** is a separate act from reading it, and it is what makes a ledger worth keeping. `quern check` runs every rule, compares the tree with the roll committed at HEAD so a deleted entry cannot pass unnoticed, rewrites the roll, and records the verdicts the brief reads:

```bash
uv run quern check              # the ledger of the current directory
uv run quern check --rev origin/main   # in CI: compare with the base, not with HEAD
```

It exits 1 when something is unaccounted for: a red no entry expects, an expectation whose red has gone, or an entry that left without a tombstone. A red an entry expects (`meta["expected:<rule>"]`) is printed and passes. A project whose check does more calls `quern.check.check()` from its own script.

This repo's own ledger is **red today, on purpose**: the host's compute boundary carries two open debts, recorded as data a gate can see, refusing to call the surface sound until the work is done. A caveat that fires is the pitch.

## Five minutes

**Author a kind, write a rule** — meaning first, as data:

```python
from quern import KindDef, Node, Quantity, Quern, Rule, run_rules

tree = Quern(
    vocabulary=[KindDef(kind="task",
                        description="A piece of work. Params: spent and budget, in hours.")],
    rules=[Rule(name="never-over-budget", kind="task",
                description="a task's spent hours stay within its budget",
                expr="param(self, 'spent') <= param(self, 'budget')")],
)
```

**Add a node that violates it, and watch the rule fire** — every number is a `Quantity` carrying its unit, where it came from, and whether it is grounded enough to act on:

```python
tree.root.children = [Node(id="migration", kind="task", params={
    "spent": Quantity(value=120, unit="h", provenance="measured", grounded=True,
                      source="the timesheet"),
    # Ungrounded: a figure somebody said, that nobody has checked. It still computes —
    # this is the value a gate refuses to let travel, and what `!budget` marks in a brief.
    "budget": Quantity(value=100, unit="h", provenance="asserted", grounded=False,
                       source="quoted in the kickoff, never agreed"),
})]
for r in run_rules(tree):
    print(("ok " if r.ok else "RED"), r.rule, "@", r.node)
# RED never-over-budget @ migration
```

**Try to publish it, and watch the proof gate refuse** — it asks for referents before anything else: a kind no node is, is a private word, and a rule nothing demonstrates is a claim nobody has to believe:

```python
from quern.library import Library, Package

Library("registry").publish(Package(name="work", version="0.1.0", description="tasks and budgets",
                                    publisher="you", vocabulary=tree.vocabulary,
                                    rules=tree.rules), {})
# ValueError: 1 kind(s) that no example is: task. A word with no referent is what a
#             private vocabulary is made of — ship a node that is one, or mark the
#             entry `convention=True` if nothing ever should be
```

**Add the demonstration, and the same call publishes** — an example the rule passes, and a counter-example it must reject:

```python
from quern.library import CounterExample

agreed = dict(provenance="measured", grounded=True, source="the agreed scope")

Library("registry").publish(Package(
    name="work", version="0.1.0", description="tasks and budgets", publisher="you",
    vocabulary=tree.vocabulary, rules=tree.rules,
    examples=[Node(id="within", kind="task", params={
        "spent": Quantity(value=80, unit="h", **agreed),
        "budget": Quantity(value=100, unit="h", **agreed),
    })],
    counter_examples=[CounterExample(
        rule="never-over-budget", because="a task that spent more than it was given",
        node=Node(id="overrun", kind="task", params={
            "spent": Quantity(value=120, unit="h", **agreed),
            "budget": Quantity(value=100, unit="h", **agreed),
        }))],
), {})
# registry/packages/work/0.1.0.json — versioned, immutable, pinned by digest
```

That is the whole loop: meaning is authored where the work happens, checked where it stands, and only what demonstrates itself becomes something others can build on.

Vocabulary is checked for the one thing about it that is not prose. What a kind *means* is judged by a reader and no gate can pretend otherwise — but whether anything in the package *is* one is mechanical, and that is the failure the gate exists against: a word entering the library with no referent. So every kind must be instantiated by an example, or declare `convention=True` for an entry that names a namespace its contracts hang prose on. The flag is held **both** ways — say a kind is a convention and nothing in the package may be one — because an exemption anyone could flip would read as a check while being none.

A package may add to a kind of a package it requires. An entry that says `extends=True` does not replace the kind of the same name beneath it: the kind in force is that definition with the entry's params, links, fields, refs and operations added, the entry's winning for a name both give, and its description after the other's. Without the flag an entry replaces the kind whole, as before. An entry that extends a kind nothing beneath it defines is refused at the gate. A kind's `fields` name what a node of the kind carries in its payload, as `params` and `links` name theirs.

A package may also complete a **node** another package's examples define, and not only add beside it. A node that says `extends=True` carries only what it adds to the node at its path beneath (`quern.tree.extended_node`, as `extended` composes kinds): the params, payload keys and meta of both, the extension's for a name both give; each link's targets, the base's then the extension's; the extension's name when it gives one; the base's kind, which the extension may repeat and may not change; the children laid over the base's (`compose`: a child that extends adds to the child of its id, one that does not stands beside it or in its place, whole). The gate judges such an example together with the node it extends, so a contribution proves only what it adds and the base's rules judge the whole; an example that extends nothing a required package defines is refused, as a kind entry that extends nothing is. A store over a base (`SqliteStore(path, base=...)`) reads a row that extends laid over the base's row at its path, keeps only the additions in its own file, and answers walks, finds and backlinks with the laid node; a row without the flag replaces the base's whole, as before.

What people write on top of a published package reaches everyone else as a **collection**: a package that holds nothing but `requires`, its members each by exact version and digest, all on one version of the base, so pinning it pins the closure and the lock, the sync and the proof are unchanged. `quern collect <name> <candidates dir> --base base@version` builds its next version: each candidate is published into a scratch library against the base, so the gate runs again whatever its author's machine said; the survivors are then proven together, in the order of their names, each joining only when every member's examples hold under every member's rules, and two unrelated members that define one name are a clash the log reports instead of keeping the first. A candidate that fails either step is left out with why; one whose rules the base now carries with the same words is left out as merged, which is what a merge is here: the base's owner publishes a version that holds the content, and the next collection retires the copy. The collection records who published each member and where the candidate came from, and the registry's `packages/<name>/latest.json` points at it. `--accept NAME` lets a domain put a person's review before the gate. A consumer runs `quern follow <name>` once, and `quern sync` moves its lock to the newest version, still by exact version and digest; what the old version's closure brought in leaves with it. When the base publishes a new version, `quern rebase pkg@version --onto base@version` republishes a contributed package on it, through the gate, from its own examples and counter-examples, reporting every rule that no longer passes, and `collect` names the candidates still on an older base.

What no proof can see is two contributions that agree and say one thing twice: two kinds under two names for one thing, a kind covering part of another, two rules red on the same nodes. Contributors work apart, so this is the normal outcome, and a collection that grows by contribution splits its vocabulary a little with every member. Whether two words mean one thing is a reader's judgment; finding the pairs worth it is mechanical, and `collect` ends its log with them, deciding nothing and leaving no member out: kinds that declare the same names (params, links, fields) or at least half of them, and rules of one scope that are red on the same nodes over every member's examples and counter-examples, identical, one contained in the other, or partly overlapping, each with its counts. `--on DIR` adds the domain's own trees (a Quern as JSON, or a store file), where a member holds a handful of examples and a domain holds the real nodes: the same report over them, the kinds compared by the names their nodes carry. Carrying the judgment out is the base's: a base version whose kind says `replaces="<old kind>"` retires, at the next `collect`, the member that defined the old name when the base also carries its rules on the new kind word for word; the collection records it under `retired`, with the old kind mapped to the new, so a consumer holding nodes of the old kind learns what became of it. `quern rebase` moves a member's rules, examples and counter-examples from a replaced kind to the one that replaces it, drops its own definition of the old kind, and publishes through the gate.

## Every run is recorded

quern declares its nondeterminism boundary — text on disk, the registry listing, solver blobs, `$QUERN_REGISTRY` — and writes one small JSONL *tape* per invocation into `.quern/flight/`. A tape is that run, compressed: replay it and the real code re-executes with the recorded answers fed back, every internal variable observable.

```bash
uv run python -m quern.replay .quern/flight/<tape>.jsonl            # what does it hold?
uv run python -m quern.replay .quern/flight/<tape>.jsonl --call 0   # play it
```

Set `QUERN_FLIGHT=0` to turn it off. It is on by default because a recorder you have to remember to switch on is a recorder that was off on the run that mattered — and the point of a bug report is that nobody knew it was coming.

## The model in detail

Everything above in full. The `Quern` type is the model — vocabulary, rules, solvers, packages, and a `root` node tree — a tree of typed-by-data objects with a vocabulary that rules are written against (the pattern BRMS engines call a "Business Object Model"), generalized so **semantics are data**, not code. The code here is mechanics and safety only; everything that *means* something is content:

- **Nodes**: free-text `kind`, params (every number is a Quantity: `value`, `unit`, `tolerance`, a free-text `provenance` label the domain names, the fixed `grounded` predicate — is this an observation you may act on? — plus `source` and `derived_from` lineage), named links, an opaque payload, children. Path-addressed, partially updatable.
- **Vocabulary**: what kinds mean — prose, registered at runtime, discovered with each node you read (`semantics_at`). An entry that names a namespace rather than a shape a node can have says `convention=True`, which publication holds it to. A kind may also declare `operations` — name → `{contract, description, params_doc, medium}` — binding it to solver contracts that make sense on it, so every read answers "what is this, what must hold, what can be computed here". Capability attaches to what a node *means*, as data: nodes get affordances everywhere the kind appears, the tool surface stays closed, and the core never branches on an operation name.
- **Rules**: a tiny safe expression language (no eval). Builtins are structural (`param`, `nodes`, `params_of`, `count`, `sum`, `len`, `ctx`, `superseded`, `uses`, `where_used`, `rollup`, `tally`, the trace verbs `before`, `preceding`, `following`, `index`, `at`, `parent`, the payload read `payload(node, 'a.b', default)`, text containment `contains(text, part)`, the link traversals `linked(node, rel)` / `linked_current` / `backlinked`, `listed(node, rel)` for the same targets in the order the node lists them, `links(node)` for the names of the links a node carries, `kinds()` and `declared(kind, 'params' | 'links' | 'fields')` for what the vocabulary defines, and `reach(node, rel)` / `reach_current` to any depth, `reach_by(node, rel, '^rel', …)` / `reach_by_current` over any of several links to any depth, a name written `^rel` followed backwards from a link's target to the node that holds it (the node itself left out, as by `reach`, also when a cycle comes back to it: a node is on a cycle when a node it reaches reaches it back, or when it links to itself), the binding forms `some(x, xs, cond)` / `every(x, xs, cond)` over a list's elements and `where(x, xs, cond)`, the elements for which `cond` holds (`some(x, i, xs, cond)` also binds the element's position) with `field(x, 'a.b', default)` to read inside one, `keys(v)` for a mapping's keys, sorted (none for anything else), `let(name, value, body)` to name a value once, arithmetic, comparisons, booleans) plus **one bridge to meaning: `solve('contract', …)`**.
- **Expressions** (`quern.expr`): the rule language is also a first-class object. `compile_expr(src)` parses once into an immutable `Expr`; `Expr.evaluate(rule_env(tree), {"self": path})` runs it against any tree without staging a rule; `Expr.reads` says what the source names before it runs — the functions it calls, the variables it expects, the literal `ctx()` keys a caller must supply, and the numbers and strings it carries. Ask for the trace and every call comes back as data (`RuleResult.reads` under `run_rules(…, trace=True)`): the function, its arguments, the value it returned — so a red is reported with the values behind it rather than re-derived by whoever reports it.
- **Solvers**: sandboxed WASM (wasmtime: fuel + memory caps, zero imports, no clock/net) that *propose* — outputs stamped `derived` with the code hash — and never write the tree. Content-addressed blobs; clients may fetch and run them locally (same artefact, same ABI). The store is medium-general: one `artifact://{sha}` channel serves `wasm` (universal compute), `web` (a self-contained bundle a host renders against a node slice, for the user) and `prose` (a skill an agent follows with the generic verbs) — the medium is data on the descriptor, and only `wasm` output may enter the tree as `derived`. The purity boundary is the point: replayability survives exactly because only the sandboxed, content-addressed medium can propose values. A contract also carries **demonstrations** — the worked cases it must answer, as data — because a gate reading `solve(…) == 0` cannot tell a contract that counts from one that returns zero. A blob's travel in its package; a **native**'s register beside the implementation (`register_native(…, spec=…)`), since a package must not be able to soften the proof of code it does not ship.
- **Library**: versioned, immutable packages `{requires, vocabulary, rules, solvers, examples, counter_examples, demonstrations, derivations}` — publication is proof-gated, once per kind of knowledge that can be checked. Every kind must be instantiated by an example, or declare itself a `convention` — a namespace entry, then held to naming nothing. Every rule must be exercised by the package's own examples and pass (with the `requires` closure staged beneath, so a package proves itself in the semantics it will actually live in) **and** be refused by a counter-example staged alone. Every executable contract must hold against demonstrations — a tree state, the call, the answer it must give — including two that expect *different* answers, since one expected number is satisfied by a contract that returns it and computes nothing. A package extends others by requiring them — exact versions only, no ranges, fork-or-republish over resolver algebra — and a `Quern` pin pulls the whole closure, nearer layers winning; local content always wins over packages. Two versions of one name in a closure is a diamond conflict, refused at pin time. Two packages that define the same kind, rule or calculation name, neither requiring the other, are refused when the tree is composed, unless the tree says which one it uses (`Quern.prefer`, or `tree_package(prefer={name: package})`); a preference that settles no clash is refused too. A native registered under a name another module already holds is refused unless it passes `replaces=True`. A **collection** (`quern.collection`) is a package of nothing but `requires`, everything proven on one version of a base, built by `quern collect`, followed by `quern follow` and `quern sync`, its members brought forward onto a new base by `quern rebase`.
- **Derivations** (`quern.derivation`, extra `quern[derivation]`): a proof of a formula that is verified without trusting whoever gives it. A derivation is data: the module it proves, its arguments, premises (equations sources state, by where each is stated), steps each claiming `left = right` and naming the equations it uses with the symbols they take, and a range per argument. `check(derivation, equations, calc)` holds each step as algebra (the difference of its sides is zero once the equations it uses are put in), requires the last step to rest on a premise and to be an expression of the arguments alone, and then calls the module at 200 points of the range against the formula derived. A package may carry `derivations`, each premise stating its equation as `says`, and the publish gate checks them against the package's own modules, as every install does when it re-runs the gate. It does not prove that a source's equation fits the case, nor that an equation as written is what the source's words mean. Without the extra quern installs and imports as before; a check asked for without it raises ImportError naming the extra.
- **The roll** (`quern.roll`): every rule runs against the tree as it is now, so no rule can see what was *removed*. The roll is the smallest artifact that makes absence mechanical — each node's path, kind, and a digest of what it says, committed beside the tree. A vanished entry, a re-kinded one, or one that quietly no longer says what the record said it did is then a fact in the diff rather than a memory. `audit` is the git-backed gate; `compare(tree, previous)` is the same three findings against any roll a caller kept, which is what a tree mirroring external objects asks on every refresh.
- **Host** (`quern.host`, extra `quern[host]`): registers the generic `tree_*` MCP tools once over a **`Workspace`** — the few seams a domain provides (its live quern, its effective read view, the write guard, persistence, its blob store, its library, its starter vocabulary). One endpoint hosts several domains by resolving a different Workspace per call — same code, separate stores. A server that knows who is calling passes `identify(ctx)` to `register_tree_tools`: the caller then reaches a resolver that takes one argument and an `assert_editable(path, caller)` that takes two, and every node a write makes is stamped `meta.created_by` / `meta.updated_by`.
- **Navigator** (`quern.app_host`, same extra): the Quern is the shared context of codesign, so the human needs the same grip on it as the model. `register_app(mcp, get_ws)` serves it as an **MCP App** (SEP-1865) — a `ui://quern/navigator.html` resource plus a `tree_app` entry tool — and every browse or edit in the UI goes through the **same generic `tree_*` tools** the model uses. `serve_dev(get_ws)` serves the identical HTML on localhost, which is what `quern navigate` runs. Deliberately not geometric: this is the meaning view, and shapes stay a domain concern.

Domains are authored in their own repositories and travel the registry as data. A domain package may be nothing but vocabulary and rules; it may also carry native implementations of its contracts, registered when its Python is imported — a native is an optimisation of content, never a semantics of its own, and a plain `import quern` pulls in no domain at all. The one asymmetry is deliberate: the contracts every gate leans on are authored as content like anything else, while their implementations ship here in `quern.grounding`, because a gate that could be handed its own grounding is not a gate. Meaning is data, safety is code.

The substrate knows nothing of its consumers. A domain lives entirely outside this library — as a package (vocabulary, rules, solvers) plus a `Workspace` embedding `quern` — and domain safety invariants stay in that consumer code. `ledger@0.6.0`, the vocabulary this repo's own brief is written in, is one such package; it is pinned in `quern.lock` like any other content.

Canonical repo: `xag/quern`. Depend on it by git rev, never a range; a consumer that vendors it instead (e.g. via `git subtree` under some `<prefix>`) syncs with:

    git subtree pull --prefix=<prefix> https://github.com/xag/quern main --squash

## License

Apache-2.0 — see [LICENSE](LICENSE).

© 2026 Xavier Grehant
