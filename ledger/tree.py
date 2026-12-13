"""quern's own ledger — the substrate finally taking its own medicine.

quern has shipped `ledger@0.1.0` for other projects to pin since #20, and kept no ledger
itself. This is that, and the first slice is the one that hurt: **the compute boundary**.

The story is short. `register_native` lets a package ship a first-class implementation of
a contract, and `run_native` calls it directly rather than inside the wasm runtime. That
decision is *right* — the sandbox exists to contain code the host did not write, and a
native contract is the host's own code. It is recorded below with the alternatives it
rejected, because it should not be re-litigated.

What is recorded below it is what the decision did NOT argue for, and got anyway. "Trusted"
came, silently, to mean two further things:

- **unmetered.** A wasm solver is granted fuel and a memory cap and cannot outstay its
  welcome. `run_native` grants nothing: `fn(tree, path, **(params or {}))`. And `tree_solve`
  splats the CALLER's params straight into the contract, so whatever cost knob a contract
  exposes is turned by whoever is on the wire, with no ceiling anywhere in the host.
- **unmovable.** A wasm module is portable — the host already hands it out at
  `solver://<sha>` precisely so a client can run the same ABI itself. Native code cannot
  leave the process. The most expensive contract a domain can write is therefore the one
  contract that is forbidden to run anywhere but on the host.

And the host runs it on the event loop. The MCP tools are sync `def`s, and the server calls
a sync tool directly — no thread offload — so for the whole duration of a CPU-bound native
contract the process serves nothing else: no other request, no stream, no socket.

None of this is a bug in any one contract. It is the shape of the boundary, and the
hypothesis at the end is the load-bearing claim about how to fix it.

A later, unrelated slice sits near the end: the read-only navigator (`quern navigate`)
and the one decision it rests on — that it depends on no vocabulary of its own, only on
the ledger-package convention, because `build()` hands back a tree with its semantics
already composed in.

The last slice is the other half of the estate's day-one practice, arriving late and for the
same reason the first one did: quern shipped the ledger to everyone else and instrumented
nothing of its own. It now declares a nondeterminism boundary and records every CLI run. The
decision worth reading twice is the second — where the seam goes — because the obvious answer
produced a tape that looked healthy and could not be played, and only running a replay said so.
"""

from __future__ import annotations

import os
from pathlib import Path

import quern.grounding  # noqa: F401 — the natives; the package itself arrives by pin
from quern import SUPERSEDES, Quern, Node, Quantity
from quern.library import consume

_ROOT = Path(__file__).resolve().parents[1]


def _unsound(value: float, unit: str, note: str) -> Quantity:
    """A debt's params carry the unsound value and are NOT grounded — that is the whole
    mechanism: `grounding/*` can see them, and therefore so can a gate."""
    return Quantity(value=value, unit=unit, provenance="unreviewed", grounded=False,
                    source=note)


def build() -> Quern:
    """quern's ledger, with ledger@0.1.0's semantics staged beneath it."""
    # The channel of #19 exists now, and the substrate is its own consumer: the ledger
    # arrives by pin — quern.lock, digest and all — never published from source. This is
    # the line the tempdir pattern occupied in every other project, discharged. The
    # sibling checkout is the fleet's registry convention; $QUERN_REGISTRY overrides.
    lib, refs = consume(_ROOT, os.environ.get("QUERN_REGISTRY",
                                              _ROOT.parent / "quern-registry"))
    quern = Quern(packages=[next(r for r in refs if r.name == "ledger")])
    quern = lib.effective(quern)

    quern.root.children = [
        Node(
            id="the-fleets-owings-are-computed-never-authored",
            kind="decision",
            name="`quern estate` reads what a directory of projects owes itself out of their "
                 "own ledgers, and a project it cannot read is reported rather than skipped",
            payload={
                "why":
                    "A fleet accumulates work faster than any one project's brief shows, and "
                    "the reflex is to keep a list of it — a bucket, a roadmap, a scratch "
                    "ledger spanning the projects. That list is precisely the memory a "
                    "ledger exists to replace. It drifts the first time a debt is discharged "
                    "and nobody edits it, and then two records disagree with nothing to say "
                    "which is right. Every project already states what it owes, in a kind "
                    "built to carry it, beside the decision that incurred it. So the "
                    "cross-project view authors nothing: it walks a directory, runs each "
                    "ledger's own brief, and collects the debts still open and the entries a "
                    "rule holds red. Discharge a debt and it leaves the roll-up because it "
                    "left the ledger, which is the only way a roll-up stays true.",
                "note":
                    "Each ledger is read IN ITS OWN ENVIRONMENT, and that is the whole "
                    "difficulty: a ledger imports its project's code, projects do not share "
                    "a venv, and one of them cannot depend on quern at all (a package quern "
                    "depends on cannot depend back). Hence a short list of invocations tried "
                    "in order, and the module form before any console script — `uv run "
                    "quern` finds an executable on PATH when the project's own environment "
                    "has none, so a project that cannot answer appears to answer, through "
                    "whichever quern the CALLER had. It was caught doing that. The caller's "
                    "VIRTUAL_ENV is dropped for the same reason. Silence is the failure this "
                    "is built against: an unread ledger is printed under its own heading, "
                    "the exit status is non-zero, and the heading says in words that these "
                    "are not projects with nothing owed.",
            },
            children=[
                Node(id="a-cross-project-bucket-ledger", kind="alternative",
                     name="Author one temporary ledger spanning the sessions and the projects",
                     payload={"why":
                              "It is the obvious answer and it is a second source of truth. "
                              "The entries would be copies, the copies would go stale, and "
                              "the stale one would be the one anybody reads — a list is "
                              "easier to open than fifteen repositories, which is exactly "
                              "why it would be believed after it stopped being true. What "
                              "was actually missing was never a place to write things down; "
                              "it was a way to read what had been."}),
                Node(id="one-invocation-for-every-project", kind="alternative",
                     name="Require every project to answer the same command",
                     payload={"why":
                              "There is no such command. A project that cannot depend on "
                              "quern still has a ledger and still owes things, and demanding "
                              "uniformity would either exclude it from the fleet's view or "
                              "force a dependency cycle to keep it visible. The tool bends "
                              "instead, and reports which way it had to bend."}),
            ],
        ),
        Node(
            id="native-contracts-bypass-the-sandbox",
            kind="decision",
            name="A package may ship a first-class contract that does not run in wasm",
            payload={"why":
                     "The wasm sandbox exists to contain code the host did not write: a "
                     "user may register a solver, and a rule may be extended without a "
                     "deploy, so the runtime must grant an unknown module nothing but "
                     "memory and fuel. A NATIVE contract is the opposite case — it is the "
                     "host's own code, shipped by a package the host installed. Containing "
                     "it against itself buys nothing, and it costs the effective tree: a "
                     "native contract sees the whole of it, where wasm sees only the slice "
                     "at `path`. Rules need that, because a rule predicate IS a contract.",
                     "note":
                     "Sound about ISOLATION, and it is not the isolation that went wrong. "
                     "What it never argued for — and silently licensed — is metering and "
                     "portability. See the two debts below."},
            children=[
                Node(id="compile-every-contract-to-wasm", kind="alternative",
                     name="Force every contract, native or not, through the wasm runtime",
                     payload={"why":
                              "Would make the host's own code pay the cost of being "
                              "contained against itself, and would put a compile step "
                              "between a package and its own semantics — a rule could not "
                              "be evaluated without a toolchain. Rejected for the RULE "
                              "path, and it remains the right answer for the expensive "
                              "PROPOSER path (see the hypothesis)."}),
                Node(id="no-native-contracts", kind="alternative",
                     name="Every contract is a wasm blob; the host implements none",
                     payload={"why":
                              "A rule predicate is a contract. Forbidding native ones means "
                              "no package can define what its own kinds MEAN without "
                              "shipping a binary, which is most of the substrate's promise."}),
            ],
        ),

        Node(
            id="a-native-contract-is-unmetered",
            kind="debt",
            name="run_native grants no fuel, no memory cap and no clock",
            params={"meter": _unsound(
                0, "fuel",
                "run_solver: cfg.consume_fuel, store.set_fuel(fuel), memory_mb. "
                "run_native: `fn(tree, path, **(params or {}))` — and that is all of it.")},
            payload={"note":
                     "The sandbox's runaway guard is the fuel limit, and the native path "
                     "goes around the sandbox, so it goes around the guard. Worse, the cost "
                     "knobs are CALLER-supplied: tree_solve splats its `params` dict into "
                     "the contract, and the host clamps nothing. A contract whose search "
                     "space is exponential in its input therefore has no bound at all, and "
                     "the bound it needs cannot be written by the contract — a contract "
                     "that meters itself is a contract that can forget to.",
                     "found": "2026-07-13, from a consumer whose heaviest contract could be "
                              "asked, over the wire, for a trillion units of work."},
            children=[Node(
                id="meter-the-native-path", kind="discharge",
                name="run_native takes a ceiling the way run_solver takes fuel, and the "
                     "host clamps caller params before they reach any contract",
                payload={"who": "anyone who can change quern's solver boundary — the "
                                "competence is knowing what a contract may be asked for, "
                                "not who is asking"})],
        ),

        Node(
            id="a-host-tool-runs-on-the-event-loop",
            kind="debt",
            name="A CPU-bound tool makes the whole host deaf for its duration",
            params={"concurrency": _unsound(
                0, "request",
                "The MCP surface's tools are sync `def`s, and a sync tool is invoked "
                "directly: `if fn_is_async: return await fn(...) else: return fn(...)`. "
                "No thread offload. Requests served while one computes: zero.")},
            payload={"note":
                     "This is what turns an expensive contract from a slow answer into an "
                     "outage: for as long as it computes, the process serves no other "
                     "request, no stream and no socket. It is also why streaming progress "
                     "out of a long contract cannot work as a fix — the loop that would "
                     "emit the progress is the loop being blocked.",
                     "found": "2026-07-13, alongside the meter."},
            children=[Node(
                id="offload-the-compute-tools", kind="discharge",
                name="The compute-bearing host tools become async and run the contract on "
                     "a worker thread",
                payload={"who": "anyone who can change quern's host surface"})],
        ),

        Node(
            id="heavy-compute-is-a-proposer-never-a-judge",
            kind="hypothesis",
            name="A contract that is expensive never needs to be authoritative",
            payload={"claim":
                     "Contracts divide cleanly in two, and the division predicts where they "
                     "must run.\n\n"
                     "A JUDGE decides whether a write is legal — it is what a rule calls, "
                     "and its verdict gates the tree. It must run on the host, because a "
                     "caller cannot be trusted to mark its own homework, and anything the "
                     "host gates on (a release, a cut, a trade) is only as good as the "
                     "judge being the host's. Judges are cheap: they evaluate a predicate "
                     "against a state that is already fixed.\n\n"
                     "A PROPOSER computes something and hands back PROPOSALS. The host "
                     "writes none of them: the caller applies what it accepts with a "
                     "tree_set that the judges then check anyway. So a proposer needs no "
                     "authority whatsoever — and it is proposers, not judges, that search. "
                     "If this holds, the expensive path never needs host compute at all: "
                     "compile it to wasm and it runs in the CALLER's process, on the "
                     "caller's clock, where a long search costs nobody anything and the "
                     "meter is somebody else's problem. The host already offers exactly "
                     "this — a client may fetch solver://<sha> and run the same ABI — and "
                     "the only reason the expensive contract cannot take the offer is that "
                     "being native is what makes it unmovable.",
                     "note":
                     "This is the claim that decides whether quern ever needs real compute "
                     "capacity (a job queue, workers, a scheduler) or merely a meter and a "
                     "way out. Everything above is a mitigation; this is the exit."},
            children=[Node(
                id="an-expensive-judge", kind="falsification",
                name="A domain appears with a contract that is BOTH expensive AND "
                     "authoritative",
                payload={"claim":
                         "A contract whose verdict gates a write, a payment or a cut — so "
                         "it cannot be delegated to the caller — and which is nonetheless "
                         "not cheap. A rule predicate that must search, or evaluate over a "
                         "long series, rather than check a fixed state. If one exists, the "
                         "host cannot push its cost outward and must schedule real compute, "
                         "and this hypothesis is dead rather than merely inconvenient.",
                         "cadence": "at each new domain, and at any rule whose predicate "
                                    "calls a contract that searches"})],
        ),

        Node(
            id="the-red-ledger-ships-red",
            kind="decision",
            name="quern goes public with its own gate visibly red — deliberately, not "
                 "by accident",
            payload={
                "rationale":
                    "The pitch of this substrate is that a caveat can FIRE: debts are "
                    "data, gates lean on grounding, and nothing unsound passes. A repo "
                    "that scrubbed its ledger green before flipping public would be "
                    "refuting its own thesis in the launch commit — the first thing a "
                    "stranger should meet is `ledger.check` exiting 1 on the compute "
                    "boundary, with the two debts named and their discharge conditions "
                    "attached, because that is the product behaving as designed. The "
                    "red is not an admission bolted on for honesty points; it is the "
                    "demonstration.",
                "consequence":
                    "The README says it out loud ('red today, on purpose'), CONTRIBUTING "
                    "repeats the discharge discipline, and the go/no-go for the flip "
                    "does not wait on the compute-boundary work — the two are unrelated, "
                    "and coupling them would hold the launch hostage to engineering it "
                    "does not need.",
            },
            children=[
                Node(id="alt-green-before-flipping", kind="alternative",
                     name="Discharge the compute-boundary debts first, flip public green",
                     payload={"why":
                              "Ties the flip to unrelated engineering and, worse, "
                              "launches a ledger whose gates have never been seen red — "
                              "indistinguishable, to a stranger, from decoration."}),
                Node(id="alt-hide-the-ledger", kind="alternative",
                meta={"amended": "18517c6ea31b wording only: aphorism replaced with a plain statement, claim unchanged"},
                     name="Keep the ledger private and ship a README caveat instead",
                     payload={"why":
                              "A README caveat triggers no check — the exact pathology this "
                              "substrate exists to refuse, reintroduced at the front door of "
                              "the repo that argues against it."}),
            ],
        ),

        Node(
            id="the-gate-fails-on-unaccounted-red-not-on-red",
            kind="decision",
            meta={"amended": "eeb7f54c2d34 wording only: aphorism replaced with a plain statement, claim unchanged"},
            name="A red the ledger accounts for is not a failure: the gate exits 1 on red "
                 "nobody expected, and on an expectation whose red has gone",
            links={"rests_on": ["the-red-ledger-ships-red"]},
            payload={
                "rationale":
                    "Shipping red by decision and gating on red are not compatible, and for a "
                    "year this repo did both: `ledger-gate` failed on EVERY run in its recorded "
                    "history. A check that has never once passed carries the same information "
                    "as one that always does — none — so a genuinely broken ledger arrives amid "
                    "the noise and looks routine. That is not hypothetical here: "
                    "flight-recorder's README gate shipped red on 2026-08-03 and stayed red for "
                    "ten days, because nobody could see a new red inside the old one. The exit "
                    "code was carrying two claims at once — 'something is unsound' and "
                    "'something is WRONG' — and only the second is a gate's business. The first "
                    "is the ledger's content.",
                "consequence":
                    "`reckon` sorts red into news, carried and stale. A red is carried "
                    "when the node it fires at names the rule in "
                    "meta['expected:<rule>'] — testimony where it is red, not a baseline "
                    "file listing yesterday's reds. That distinction is the design: a "
                    "baseline records that a red was there, never that it was meant to "
                    "be, so it launders an accident into an expectation the moment it is "
                    "regenerated, and it is an anonymous line to add when you want a red "
                    "to stop being news. The note is refused the moment its rule goes "
                    "green (`stale`, and fatal), so it cannot outlive its reason — "
                    "discharging a debt makes the check ask you to withdraw the licence "
                    "that excused it. Carried reds are still printed on a passing run, "
                    "marked red*.",
                "note":
                    "This REVISES the consequence clause of the decision it rests on, "
                    "which said a stranger's first meeting should be `ledger.check` "
                    "exiting 1. It is now `red* the-host-surface` at the top of a passing "
                    "report. The substance is untouched — the red still ships, still "
                    "shows, and is still not scrubbed — but the demonstration moved from "
                    "the exit code to the report, because the exit code had to be freed "
                    "to mean something a gate can act on. Left standing rather than "
                    "edited: a correction travels by supersession.",
            },
            children=[
                Node(id="a-committed-baseline-of-expected-reds", kind="alternative",
                     name="Record the red set in a file and fail when it differs",
                     payload={"why":
                              "Memory instead of testimony. It says a red was there "
                              "before, not that anyone meant it — and since it is "
                              "regenerated mechanically, the first run after an accident "
                              "adopts the accident. Hiding a red costs one anonymous line "
                              "in a generated file, where the note costs an edit to the "
                              "node that is red, in the ledger's own diff, with a reason "
                              "attached."}),
                Node(id="reds-a-gate-admits-are-expected", kind="alternative",
                     name="Derive the expectation from the tree: a red under a gate's "
                          "`admits` is the system working",
                     payload={"why":
                              "Confuses a red of an expected KIND with a red that was "
                              "expected. Every gate red in this estate is of that kind, "
                              "including the ones that are news — so it would excuse the "
                              "whole class and gate on nothing, which is where this "
                              "started."}),
                Node(id="two-exit-codes", kind="alternative",
                     name="Exit 1 for red-as-designed, 2 for red-that-is-new; CI keys on 2",
                     payload={"why":
                              "Still needs to know which reds are designed, so it answers "
                              "the reporting question and leaves the actual one open. And "
                              "it makes every other caller — a hook, a human, a script "
                              "wiring this into something else — learn a private "
                              "convention to ask 'did this pass'."}),
            ],
        ),

        Node(
            id="the-history-ships-as-is",
            kind="decision",
            name="The public flip keeps the full git history — scrubbed and found clean, "
                 "no fresh root needed",
            params={
                "findings": Quantity(
                    value=0, unit="finding", provenance="verified", grounded=True,
                    source="full-depth scan over all 47 commits, 2026-07-17: token/key "
                           "patterns (AWS, GitHub, Slack, OpenAI, private keys, "
                           "password/secret assignments) zero hits; the only emails in "
                           "history are the public git identities; no local paths, no "
                           "personal names, no real-usage data in tests or fixtures"),
            },
            payload={
                "rationale":
                    "The issue reserved a fresh-root release for a dirty history. The "
                    "scan came back clean — the repo has carried synthetic fixtures from "
                    "the start — so the history's forty-seven commits of recorded "
                    "decisions are an asset a squash would destroy for nothing.",
            },
            children=[
                Node(id="alt-fresh-root", kind="alternative",
                     name="One squashed initial commit for the public release",
                     payload={"why":
                              "The right call when history is dirty — rewrite gymnastics "
                              "are worse — but a clean history squashed loses the "
                              "provenance of every decision for no gain."}),
            ],
        ),

        Node(
            id="the-navigator-is-vocabulary-blind",
            kind="decision",
            name="quern navigate serves whatever build() composed, and depends on no "
                 "vocabulary of its own",
            payload={
                "rationale":
                    "The read-only navigator (`quern navigate <project>`) renders any "
                    "project's ledger with no per-project wiring. It rests on ONE "
                    "convention, which is its whole contract: a project's ledger is the "
                    "package `ledger/` whose `tree.py` exposes an argument-free "
                    "`build() -> Quern`. build() calls `lib.effective(...)`, so the pinned "
                    "vocabulary package (ledger@, or any domain's) is already folded into "
                    "the tree it returns — kinds, prose and rules and all. The navigator "
                    "therefore supplies nothing: its starter_vocabulary is empty, and it "
                    "wraps the composed tree in a read-only Workspace that refuses every "
                    "write. Meaning arrives pre-resolved; the viewer stays domain-agnostic "
                    "and renders any vocabulary unchanged.",
                "note":
                    "The dependency runs one way: a project pins a vocabulary and resolves "
                    "it; the navigator consumes the result and never learns which package "
                    "it was. Because the ledger is a PACKAGE, `tree.py` may `from . import` "
                    "its siblings, so the loader imports `ledger.tree` as a package, not as "
                    "a lone file.",
            },
            children=[
                Node(id="alt-navigator-loads-tree-as-a-lone-file", kind="alternative",
                     name="Load ledger/tree.py by file path, with no package context",
                     payload={"why":
                              "The first cut, and it worked only for ledgers that import "
                              "nothing local. A real ledger is a package and its tree.py "
                              "does `from . import strategy`; loaded as a lone file it has "
                              "no __package__ and the relative import fails. The loader "
                              "must import it AS the package `ledger.tree`."}),
                Node(id="alt-navigator-needs-per-project-wiring", kind="alternative",
                     name="Each project wires its own Workspace and serves the navigator",
                     payload={"why":
                              "Defeats the point — one command against any ledgered repo, "
                              "no wiring. And it would make the viewer carry a live "
                              "Workspace or vocabulary it does not need: build() already "
                              "returns a composed tree, so a read-only wrapper is enough."}),
            ],
        ),

        Node(
            id="the-server-is-the-workspace-nobody-should-have-to-write",
            kind="decision",
            name="quern serve is a standalone MCP server over one directory - tree.json "
                 "beside a library/ - so the tree_* tools can be used without writing a "
                 "host",
            links={"rests_on": ["the-navigator-is-vocabulary-blind"]},
            payload={
                "rationale":
                    "Until 2026-09-06 `pip install quern[host]` bought a library: the "
                    "generic verbs existed, and every server exposing them was a domain's "
                    "own Workspace - its store, its read view, its write guard, its "
                    "persistence. That is the right shape for a domain, and it meant there "
                    "was no server for anyone with a client and no domain. The gap was "
                    "found from outside: a public listing described quern as an MCP server, "
                    "and the listing's checker asked for a server that starts and answers "
                    "introspection, which did not exist. `quern serve DIR` is the "
                    "Workspace such a user would otherwise have to write: a pydantic Quern "
                    "loaded from tree.json, written whole and atomically on every commit, "
                    "a Library beside it for packages and blobs, every tree_* verb and the "
                    "navigator app registered over it, stdio by default. Like the "
                    "navigator it supplies no vocabulary: an empty tree's first act is "
                    "tree_vocabulary or tree_package.",
                "note":
                    "The store is a JSON file and not the SQLite store, on purpose: the "
                    "host's transactional commit snapshots and restores an in-memory "
                    "Quern (model_copy / _restore), and the scaled store has no such "
                    "seam yet. A tree too large for one file is a domain with a store of "
                    "its own, which writes its Workspace as the scaled hosts do. The "
                    "CLI's flight recording stays off in the container (QUERN_FLIGHT=0): "
                    "a server holds its one `run` call open for its whole life, which is "
                    "a tape of nothing finished.",
            },
            children=[
                Node(id="alt-stay-a-library", kind="alternative",
                     name="Keep quern[host] a library and let every user write a Workspace",
                     payload={"why":
                              "It is what shipped, and it left the first hour of any new "
                              "user as an hour of plumbing before the first node - and a "
                              "listing that called quern a server with nothing behind the "
                              "claim. A generic Workspace is forty lines; not shipping it "
                              "saved nothing."}),
                Node(id="alt-serve-over-sqlite", kind="alternative",
                     name="Back the standalone server with quern.store.SqliteStore",
                     payload={"why":
                              "Scales further, and the host cannot commit over it today: "
                              "commit_changes snapshots a Quern to roll back a batch that "
                              "went red, and a store on disk needs a transaction where the "
                              "model needs a copy. When the host grows that seam the "
                              "server can offer both; the JSON file is not a ceiling on the "
                              "design, only on one directory."}),
            ],
        ),

        Node(
            id="the-roll-digests-what-an-entry-says",
            kind="decision",
            name="The roll records a digest of every node's words — name, payload, and "
                 "each param's bare value — and nothing else",
            meta={"amended": "1daeb595ec52 wording only: the incident is described "
                             "without naming the consumer it happened in. The claim, "
                             "the rejected alternatives and the scope are unchanged."},
            payload={
                "rationale":
                    "Path and kind catch the rare erasures: deletion and re-kinding. The "
                    "common one keeps the id and rewrites the words — a consumer rewrote "
                    "a debt's premise in place and the check reported zero removals, "
                    "which is the incident that prompted this. So the roll now digests "
                    "what each entry SAYS, and `rewritten` fires when it changes. The correction "
                    "channel is supersession; a wording-only edit is acknowledged in the "
                    "node's own meta (`amended: <digest> <why>`), which excuses exactly "
                    "one content state and goes stale the moment the words move again.",
                "scope":
                    "Deliberately outside the digest: a param's grounding (provenance, "
                    "`grounded`, source) — discharging a debt is the one in-place act "
                    "the record sanctions, and its trace belongs to provenance; `meta`, "
                    "which is where the acknowledgement itself lives; and links, which "
                    "are lifecycle — a gate's `admits` grows with every release, and "
                    "digesting links would make routine growth indistinguishable from "
                    "erasure. A link quietly deleted to dodge a red rule is therefore "
                    "still invisible to the roll; that window is open, known, and "
                    "narrower than the one this closed.",
            },
            children=[
                Node(id="alt-digest-load-bearing-fields", kind="alternative",
                     name="Digest only named load-bearing payload keys (rationale, why, "
                          "claim)",
                     meta={"amended": "3f415985ae75 wording only: the same rewrite, "
                                      "described without the consumer's commit hash. "
                                      "The refutation is unchanged."},
                     payload={"why":
                              "Refuted by the incident it was meant to catch: the rewrite "
                              "moved `why_this_is_the_load_bearing_one` and a "
                              "discharge's `who` — authors name payload keys freely, so "
                              "any fixed list is a list of places NOT to write the lie. "
                              "And the list would be domain vocabulary hard-coded into a "
                              "domain-free module, or one more knob in every consumer's "
                              "check."}),
                Node(id="alt-an-amendment-kind", kind="alternative",
                     name="A new `amendment` node kind acknowledging each rewrite",
                     payload={"why":
                              "A third mechanism to remember, minted the very week the "
                              "apparatus was called 'a problem rather than a help'. The "
                              "acknowledgement needs no node: the amended entry itself "
                              "can carry it in meta, self-describing and self-expiring, "
                              "with tombstones' property — visible in the diff — for "
                              "free."}),
            ],
        ),

        Node(
            id="an-entry-moved-with-its-words-is-a-move",
            kind="decision",
            name="An entry that left its path and sits at one new path with the same id, kind "
                 "and words is reported as moved, and not as gone",
            links={"rests_on": ["the-roll-digests-what-an-entry-says"]},
            payload={
                "rationale":
                    "The roll exists to see an entry leave the record or say something else. "
                    "A ledger re-arranged under new branches does neither: every entry is "
                    "still there saying what it said, and reading each one as a deletion "
                    "fails every check until the author tombstones entries that never left. "
                    "With the digest on the roll, sameness is a fact, so the move is computed "
                    "and named (`compare(...)['moved']`) rather than excused by hand.",
                "scope":
                    "A move that also rewords, re-kinds or renames is no move and stays a "
                    "deletion. Two candidate places for one entry are no move, since which "
                    "one it became would be a guess. An entry recorded before digests cannot "
                    "be shown unchanged and stays a deletion.",
            },
            children=[
                Node(id="alt-tombstone-every-moved-entry", kind="alternative",
                     name="Tombstone each moved entry at its old path",
                     payload={"why":
                              "A tombstone says an entry left on purpose; these did not leave. "
                              "The record would then claim dozens of retractions that never "
                              "happened, and the structure a ledger most needs to grow (its "
                              "branches) would cost a tombstone per entry each time."}),
                Node(id="alt-roll-by-id", kind="alternative",
                     name="Key the roll by id instead of path",
                     payload={"why":
                              "Ids are unique only among siblings, so a roll by id cannot tell "
                              "two entries of the same id apart, and a move would stop being "
                              "visible at all. The path stays the key; a move is read off it."}),
            ],
        ),

        Node(
            id="the-working-set-is-computed",
            kind="decision",
            meta={"amended": "e3f6e7facd56 the owner had the sentence on said_words removed: it described the code, and was false once said_words counted one read"},
            name="Reading a ledger costs one line per current claim: the brief drops "
                 "what is superseded, and the tree keeps it",
            payload={
                "rationale":
                    "A ledger pays for itself only if reading it is cheaper than "
                    "re-deriving it, and by default every session paid the whole "
                    "history to find the dozen claims that still bind. `quern brief` "
                    "renders the working set - kind, id, name, links, ungrounded "
                    "params, red rules, one line each - and counts the archaeology "
                    "away instead of spending it. Depth is on demand: brief, then "
                    "tree_get, then source. The same seam serves the navigator: "
                    "tree_get now carries the reverse link index (`linked_from`) and "
                    "the not-current set, so every relation is navigable both ways "
                    "and the stale is dimmed, with the viewer still vocabulary-blind.",
            },
            children=[
                Node(id="alt-summarize-with-a-model", kind="alternative",
                     name="Have a model summarize the ledger on demand",
                     payload={"why":
                              "Costs the tokens it claims to save, differs run to "
                              "run, and drifts from the tree - a summary nothing can "
                              "check is prose again, which is the pathology this "
                              "substrate exists to abolish. The brief is computed, "
                              "deterministic, and asserts nothing the tree does not."}),
                Node(id="alt-keep-ledgers-small-by-writing-less", kind="alternative",
                     name="Solve reading cost by recording less history",
                     payload={"why":
                              "Throws away the record to save the reader, when the "
                              "cost was never keeping history - it was READING it by "
                              "default. Superseded entries and refuted hypotheses are "
                              "the part a later reader most needs to not re-litigate; "
                              "they should cost a trailer line, not their prose."}),
            ],
        ),

        Node(
            id="the-brief-reads-the-checks-verdicts",
            kind="decision",
            name="The brief reads the reds a project's check recorded instead of running every "
                 "rule, and marks UNCHECKED an entry changed since; get and find open one entry "
                 "or the entries naming something, with no rule run",
            links={"rests_on": ["the-working-set-is-computed"]},
            payload={
                "rationale":
                    "On a ledger of 2,238 rules the brief took 52 s, where building the tree "
                    "took 1 s: it ran every rule, proofs included, to mark the reds the "
                    "project's check had computed before the last commit anyway. "
                    "quern.verdicts.record writes that run beside the ledger - per entry a "
                    "digest of what it says and its failed rules, and the brief as text - so "
                    "the brief costs the build, and a reader can search the text with no "
                    "build at all. An entry whose words changed since is marked, not shown "
                    "green. A red that moved because code or tapes outside the ledger moved "
                    "is the check's to find: the brief says its reds are as recorded, and "
                    "--fresh runs every rule.",
            },
            children=[
                Node(id="alt-cache-by-the-whole-trees-digest", kind="alternative",
                     name="Reuse the verdicts only while the whole tree is unchanged",
                     payload={"why":
                              "One edited entry would send every brief back to the "
                              "minute-long run until the next check, which is the session "
                              "that reads the ledger most."}),
                Node(id="alt-run-only-the-cheap-rules", kind="alternative",
                     name="Run only the rules that are quick in the brief",
                     payload={"why":
                              "A red the brief left out is shown green, and which rules "
                              "are cheap is a property of each project, not of quern."}),
            ],
        ),

        Node(
            id="the-dev-bridge-is-the-tool-surface-not-a-copy-of-it",
            kind="decision",
            name="serve_dev registers the real tree_* tools and calls them; it no longer "
                 "re-implements the verbs it serves",
            payload={
                "rationale":
                    "The navigator runs over two transports — an MCP App, where the page "
                    "calls the genuine tools, and a localhost dev server for a plain "
                    "browser. The dev server used to answer `POST /rpc` from a hand-written "
                    "`_dispatch` that re-implemented each verb against the Workspace. Two "
                    "implementations of one surface, and the drift was not hypothetical: "
                    "`tree_solver` was added to the host and was simply ABSENT over HTTP, so "
                    "a panel that worked for the model hit 'unknown tool' in the browser; "
                    "and the two slice builders pruned differently, so the UI's "
                    "'has children' test answered differently depending which tool it "
                    "asked. Both were found by using the thing, which is the expensive way.\n\n"
                    "`serve_dev` now builds an in-process FastMCP, registers the real tools "
                    "on it, and dispatches into them. A verb the model can call is a verb "
                    "the browser can call, by construction rather than by diligence. What "
                    "remains transport-specific is one envelope adapter, which is the only "
                    "thing that ever differed honestly.",
                "note":
                    "The collapse exposed a bug in the OTHER direction, which is the "
                    "argument for it: FastMCP gives a `-> str` tool an output schema of "
                    "`{result: string}` and sends that wrapper as structuredContent, so over "
                    "a REAL MCP host the page — which reads `.text` — got nothing. The Check "
                    "tab rendered raw JSON and the outline's RED markers never appeared, in "
                    "the transport nobody was testing. `norm()` unwraps it now. Two "
                    "implementations do not merely drift; they make one of them the only one "
                    "anybody exercises.",
            },
            children=[
                Node(id="alt-keep-a-hand-written-bridge", kind="alternative",
                     name="Keep _dispatch and add the missing verbs to it as they appear",
                     payload={"why":
                              "The status quo, and it is a standing tax paid by whoever adds "
                              "a tool — payable in a place they have no reason to look, with "
                              "a failure that shows up only in the transport they did not "
                              "run. Every instance of this drift so far was found by a user, "
                              "not a test."}),
                Node(id="alt-drop-the-dev-server", kind="alternative",
                     name="Serve the navigator only as an MCP App and delete serve_dev",
                     payload={"why":
                              "Removes the duplication by removing the capability, and the "
                              "capability earns its keep: verifying the UI in a plain browser "
                              "is how it gets tested at all, and it needs no Apps-capable "
                              "client. Note which transport had the undetected bug — the one "
                              "this alternative would have kept."}),
            ],
        ),

        Node(
            id="tree-solver-reads-the-effective-tree-writes-the-stored-one",
            kind="decision",
            name="tree_solver inspects the effective tree and authors the stored one — the "
                 "two are not the same tree",
            payload={
                "rationale":
                    "A solver reaches a tree two ways: authored into it (tree_solver register, "
                    "landing in the writable stored tree) or pinned from a package (arriving "
                    "in the effective tree, immutable). Every semantics slice lists BOTH — "
                    "`semantics_at` reads effective — but tree_solver's inspect and list paths "
                    "read only `ws.quern`, the stored tree. So a package-pinned solver was "
                    "shown in a slice and then, asked about itself, answered 'no artifact'. "
                    "The read paths now consult effective, and the caller can inspect any "
                    "solver it can see. The write paths — register, remove — still act on "
                    "`ws.quern` alone, because a pin is content addressed by digest and this "
                    "verb has no business editing it; removing a pinned solver says so rather "
                    "than failing blankly.",
                "note":
                    "Surfaced by the navigator's Solvers panel: its 'how to call' fetches a "
                    "descriptor on click (the manual this substrate keeps off the navigation "
                    "path), and every solver it could show was pinned, so every fetch missed. "
                    "The dev bridge mirrors the same read-only shape.",
            },
            children=[
                Node(id="alt-tree-solver-stays-on-the-stored-tree", kind="alternative",
                     name="Keep tree_solver entirely on ws.quern; pinned solvers are "
                          "inspected some other way",
                     payload={"why":
                              "Leaves the tool that names itself the solver surface unable to "
                              "describe most solvers in a tree, and invents a second inspect "
                              "path for the pinned majority. The read/write split is the "
                              "smaller seam: one verb, two trees, each for the thing it is "
                              "for — authoring writes what is editable, inspection reads what "
                              "is there."}),
            ],
        ),

        Node(
            id="a-slice-says-what-may-run-on-it-not-how-to-call-it",
            kind="decision",
            name="Solvers reach the viewer with their scope and how they run; the contract "
                 "detail stays off the navigation path",
            payload={
                "rationale":
                    "`semantics_at` had composed solvers into every slice since it existed, "
                    "and the navigator destructured `{kinds, rules, undefined_kinds}` and "
                    "dropped them — so the viewer rendered two of the three things the host "
                    "hands it, and no project's solvers were visible anywhere in the UI. "
                    "That is a plain contradiction of the navigator's own claim to serve "
                    "whatever build() composed. There is now a Solvers tab.\n\n"
                    "Making it useful meant deciding what a solver's ENTRY is, versus its "
                    "manual. `reads` and native-vs-wasm are the entry: they answer what a "
                    "solver may see and where it runs, which is what makes it comprehensible "
                    "at a glance and, for native, is the exact distinction the compute "
                    "boundary turns on. `params_doc`, `fuel` and the blob sha are the manual "
                    "— and this dict rides on EVERY tree_get, which is the hot path for "
                    "navigation. Paying for documentation on every click to save one "
                    "tree_solver call is the wrong trade, so the manual is fetched, never "
                    "carried.",
                "note":
                    "A consequence worth stating because it reads as a bug: the host lists a "
                    "solver where it may RUN, filtering by `reads`, so one scoped to a branch "
                    "is absent at the root and appears on the way down. The empty state "
                    "distinguishes 'none reads this branch' from 'none exist' — the panel is "
                    "the only place a reader could tell those apart.",
            },
            children=[
                Node(id="alt-send-the-whole-solver-descriptor", kind="alternative",
                     name="Put the full SolverDef in every slice — params_doc, fuel, blob",
                     payload={"why":
                              "The tempting completeness, paid on every navigation click by "
                              "every consumer, to spare a caller one tree_solver. A slice's "
                              "semantics are for ORIENTATION; the moment they become "
                              "documentation they are a payload nobody reads and everybody "
                              "transfers."}),
                Node(id="alt-leave-solvers-out-of-the-viewer", kind="alternative",
                     name="Keep the viewer to kinds and rules; solvers are an authoring concern",
                     payload={"why":
                              "The status quo, and it was silent rather than deliberate — "
                              "nothing recorded a choice, the field was simply not "
                              "destructured. And it is false on its own terms: a rule "
                              "predicate may CALL a solver (this ledger's own gate does), so "
                              "a reader who cannot see solvers cannot see why a gate is red."}),
            ],
        ),

        Node(
            id="the-outline-groups-by-kind-and-refuses-to-nest-by-link",
            kind="decision",
            name="The navigator's outline buckets top-level entries by kind and carries the "
                 "brief's markers — and never nests by links",
            payload={
                "rationale":
                    "A ledger is a WIDE, SHALLOW tree: quern's own is 14 entries over 21 "
                    "children and exactly zero grandchildren, so the outline pane could "
                    "draw at most one level of indentation and correctly rendered a long "
                    "flat list. Faithful, and the least informative axis available — the "
                    "structure a ledger actually carries is in its LINKS (supersedes, "
                    "rests_on, admits), a graph laid over a deliberately flat index.\n\n"
                    "Two changes, both vocabulary-blind. Kinds become collapsible groups, "
                    "which is the only grouping a flat tree has and turns forty rows into "
                    "four. And each row now carries what the CLI brief has always put on "
                    "its line — `!ungrounded` params and RED rules — so the outline stops "
                    "being strictly less informative than the one-liner it mirrors.",
                "note":
                    "Group order is first-appearance, never alphabetical: authoring order "
                    "is information in a roughly chronological record, and re-sorting would "
                    "be a vocabulary-blind viewer asserting a precedence among kinds it is "
                    "forbidden to know. Rule verdicts come from parsing tree_check's report, "
                    "which is the weak seam — tree_get says nothing about red, and making it "
                    "would cost a full rule evaluation on every navigation.",
            },
            children=[
                Node(id="alt-nest-the-outline-by-rests-on", kind="alternative",
                     name="Give the outline real depth by nesting entries under what they "
                          "rest on",
                     payload={"why":
                              "The tempting one, and it forces a graph into a tree. Links "
                              "cycle, and one entry can be named by several — so a node "
                              "either appears many times or is silently dropped under one "
                              "arbitrary parent. An outline that duplicates or hides nodes "
                              "to look deeper is an outline that lies about the shape of "
                              "the record. Depth is the wrong instrument; the link panel "
                              "already navigates the graph in both directions."}),
                Node(id="alt-put-red-in-tree-get", kind="alternative",
                     name="Return rule verdicts from tree_get so the outline need parse "
                          "nothing",
                     payload={"why":
                              "Cleaner to consume and wrong to pay for: tree_get is the "
                              "navigation primitive, called on every click, and folding "
                              "run_rules into it would make browsing cost a check on a "
                              "tree whose rules may call solvers. The verdicts are fetched "
                              "once and refreshed when the user runs one."}),
            ],
        ),

        Node(
            id="the-navigator-shows-what-an-entry-says",
            kind="decision",
            name="The navigator shows a node's payload as a document read from its JSON "
                 "shapes, and offers no edit the workspace would refuse",
            links={"rests_on": ["the-navigator-is-vocabulary-blind"]},
            payload={
                "rationale":
                    "The navigator is the link people get when someone shares a tree with "
                    "them, and they open an entry for what it says: a decision's rationale, "
                    "an alternative's why. The page used to print the payload as one JSON "
                    "block with no wrapping and a height cap, under params, meta and edit "
                    "buttons that took as much room, so a reader scrolled sideways to read a "
                    "sentence and could not click a URL inside it.\n\n"
                    "The payload is now laid out from its shape alone. A long string is "
                    "prose with its URLs as links; short scalars share one line; a list of "
                    "short values is chips, any other list bullets; an object holding a "
                    "`url` is one link labelled by its first string with a space. Children "
                    "show with their payload, so a decision's alternatives read with their "
                    "why on the decision itself. A folder (a section kind, or a node with "
                    "children and nothing of its own) opens as the list of its entries. The "
                    "outline shows names. The raw JSON and the meta stay one click away.\n\n"
                    "The slice asks the workspace's own guard whether the node can be "
                    "written and says `writable: false` when it refuses, so a read-only "
                    "page shows no control that fails on click.",
                "note":
                    "`url` is the one key the page reads by name. It is a link convention, "
                    "like a URL inside a string, not a word of any vocabulary.",
            },
            children=[
                Node(id="alt-renderers-per-kind", kind="alternative",
                     name="Let each vocabulary register a renderer for its kinds",
                     payload={"why":
                              "Every consumer would ship page code beside its vocabulary, "
                              "and the viewer would have to know which kinds it is "
                              "showing, which the-navigator-is-vocabulary-blind forbids. "
                              "The JSON shapes already say what is prose, what is a list "
                              "and what is a link."}),
                Node(id="alt-keep-the-json-block", kind="alternative",
                     name="Keep the payload as formatted JSON and only wrap its lines",
                     payload={"why":
                              "Wrapping fixes the sideways scroll and nothing else: quotes, "
                              "keys and escaped newlines stay between the reader and the "
                              "sentence, URLs stay unclickable, and alternatives still "
                              "have to be opened one by one."}),
            ],
        ),

        Node(
            id="the-working-set-is-a-tool-not-only-a-command",
            kind="decision",
            name="tree_brief puts the brief on the model surface, and returns the rendered "
                 "lines rather than structured data",
            payload={
                "rationale":
                    "The brief was reachable only from the CLI, so the one reader whose "
                    "cost the decision beneath this was written about — a model context — "
                    "was the one reader who could not get it. A model on the MCP surface "
                    "had to `tree_find(current_only=True)` and then `tree_get` each hit: "
                    "more round-trips and more tokens than the argument for the brief "
                    "implies. `tree_brief` is the same `brief()`, resolved over the "
                    "workspace's EFFECTIVE tree like every other read verb.\n\n"
                    "It returns TEXT, unlike tree_get and tree_find. The line is the "
                    "artifact: kind, path, name, links, ungrounded params and red rules, "
                    "already composed into the one line a reader pays for. Handing back "
                    "the same facts as JSON would ship the assembly instructions instead "
                    "of the assembly, and cost more tokens to say less — which is the "
                    "precise failure the brief exists to avoid.",
                "note":
                    "Scope held deliberately narrow: no `under` parameter. `brief()` walks "
                    "top-level entries, and giving the tool a branch scope means changing "
                    "what the brief IS, which is a bigger question than exposing it.",
            },
            children=[
                Node(id="alt-brief-returns-structured-output", kind="alternative",
                     name="Return matches as JSON, like tree_get and tree_find",
                     payload={"why":
                              "Consistent with its neighbours and wrong for this verb. The "
                              "brief's value is the RENDERING — one line, already reduced; "
                              "a model handed the fields back would have to re-render them "
                              "to read them, paying twice for the reduction that was the "
                              "point."}),
                Node(id="alt-leave-the-brief-on-the-cli", kind="alternative",
                     name="Leave it a CLI command; models can compose tree_find and tree_get",
                     payload={"why":
                              "That composition is what the brief was built to replace, and "
                              "it costs a round-trip per entry. Leaving it CLI-only serves "
                              "the human reader while the argument for it was written about "
                              "the model one."}),
            ],
        ),

        Node(
            id="the-substrate-records-its-own-runs",
            kind="decision",
            name="quern declares a nondeterminism boundary and records every CLI run, "
                 "on by default",
            payload={
                "rationale":
                    "The estate's practice is to name the boundary as a project's first "
                    "artifact and record from commit one, so a bug is replayed rather than "
                    "re-derived. quern had shipped the ledger half of that practice to "
                    "every other project and kept neither half itself — a survey found it "
                    "among the repos with a ledger and no recorder. The boundary is "
                    "`src/quern/boundary.py`; `quern.replay` plays a tape back.\n\n"
                    "Recording is ON by default (`QUERN_FLIGHT=0` opts out) because a "
                    "recorder that must be remembered is a recorder that was off on the run "
                    "that mattered — and the tapes cost a few KB into `.quern/`, which is "
                    "already ignored as the synced-package cache.",
                "note":
                    "The boundary turned out to be four things, and naming what is ABSENT "
                    "was the more useful half: quern reads no clock and draws no randomness. "
                    "Identity here is a content digest, never a timestamp or a nonce, which "
                    "is exactly why a pin is reproducible. A clock read appearing in this "
                    "codebase is a design event before it is a recording gap.",
            },
            children=[
                Node(id="alt-flight-recorder-as-a-dev-dependency", kind="alternative",
                     name="Depend on the recorder in the dev group and record only in tests",
                     payload={"why":
                              "Recording that happens only in development is recording that "
                              "is absent from every run a user could report — which is the "
                              "one population of runs nobody can reproduce by hand. It is a "
                              "runtime dependency for the same reason the practice exists."}),
                Node(id="alt-no-recorder-quern-is-deterministic", kind="alternative",
                     name="Skip it: quern is nearly a pure function over a directory",
                     payload={"why":
                              "True, and it is the argument FOR instrumenting rather than "
                              "against — a boundary this narrow costs four declarations and "
                              "makes every run replayable. 'Deterministic given its inputs' "
                              "is precisely the claim a tape lets somebody check, and the "
                              "inputs are a directory another tool wrote."}),
            ],
        ),

        Node(
            id="the-boundary-sits-at-text-not-at-the-package-api",
            kind="decision",
            name="The seam is `read_text`/`write_text`, not `Library.get`/`publish` — a tape "
                 "may hold only what it can represent",
            payload={
                "rationale":
                    "The first cut wrapped the obvious API: `Library.get`, `Library.publish`, "
                    "`read_lock`, `write_lock`. It recorded, the counts were right, and every "
                    "result on the tape was `{\"__opaque__\": \"PackageRef(...)\"}` — because "
                    "the format holds primitives and containers, and a pydantic model is "
                    "neither. Such a tape replays the repr STRING into code expecting an "
                    "object. It would have looked healthy and reproduced nothing.\n\n"
                    "One level down the world's answer is a JSON string, which the tape holds "
                    "exactly. Feed it back and `model_validate_json` — quern's own code — "
                    "rebuilds what it built the first time. This is the cardinal rule read "
                    "carefully: parsing is not the boundary, it is the code under test, and "
                    "recording it hides the thing a replay exists to re-run.\n\n"
                    "The same reasoning moved the recorded CALL from the five `_cmd_*` verbs "
                    "to `run(argv)`. A verb takes an `argparse.Namespace`, opaque for the same "
                    "reason; an argv is a list of strings. So the tape now holds literally the "
                    "command that was typed, and parsing happens inside the replay.",
                "consequence":
                    "`read_text` returns `str | None` with the existence check folded in — "
                    "absence is an ANSWER, and a boundary that recorded only contents would "
                    "send a replay back to the real filesystem to ask whether a file was "
                    "there. `tests/test_flight.py` pins all of it by PLAYING a tape rather "
                    "than inspecting its shape: it asserts no result is opaque and that a "
                    "recorded `quern brief` replays bit-for-bit.",
            },
            children=[
                Node(id="alt-record-the-package-api", kind="alternative",
                     name="Record `Library.get`/`publish` — the meaningful-looking seam",
                     payload={"why":
                              "Refuted by running it: every result recorded as an opaque "
                              "repr, so the tape was unreplayable while every count on it "
                              "looked correct. The failure is silent, which is what makes it "
                              "worth a ledger entry rather than a comment."}),
                Node(id="alt-teach-the-recorder-about-pydantic", kind="alternative",
                     name="Serialize models by teaching the tape a pydantic codec",
                     payload={"why":
                              "Puts quern's type system inside a library whose whole doctrine "
                              "is that it knows no semantics, to record something quern can "
                              "already rebuild from the text it was parsed out of. The fix "
                              "belongs at the seam, not in the recorder."}),
            ],
        ),

        Node(
            id="a-solver-blob-records-opaquely",
            kind="debt",
            name="wasm blobs cross the boundary as bytes, and the tape cannot hold bytes",
            params={"replayable": _unsound(
                0, "effect",
                "`solver_blob` is declared in the boundary and records as "
                "{\"__opaque__\": \"<repr>\"} — the tape format represents str, not bytes. "
                "Text effects: fully replayable. Blob effects: zero.")},
            payload={"note":
                     "Every text path through quern replays bit-for-bit; a run that loads a "
                     "solver does not, because the recorded blob replays as a repr string "
                     "rather than a module. Narrow today — `brief`, `pin`, `sync` and "
                     "`navigate` touch no blob — and it will stop being narrow the moment a "
                     "solver bug is the one somebody needs to replay.",
                     "found": "2026-07-19, while proving the first tape replayable; the same "
                              "opacity that condemned the package-API seam, in the one place "
                              "moving the seam cannot fix it, because bytes are what the "
                              "world actually hands over."},
            children=[Node(
                id="record-blobs-by-digest", kind="discharge",
                name="Record a blob as its sha256 and let replay load the content from the "
                     "content-addressed store the digest already names",
                payload={"who": "anyone who can change quern's boundary declaration — the "
                                "content is immutable and already keyed by that hash, so "
                                "the tape needs to carry the key, not the bytes"})],
        ),

        Node(
            id="every-checkable-claim-ships-with-its-proof",
            kind="decision",
            name="Publication refuses a rule with no counter-example, and a contract "
                 "with no demonstrations",
            payload={"why":
                     "The proof gate is what answers the objection against authoring "
                     "meaning locally at all — that cheap semantics is a thousand private "
                     "vocabularies nobody can trust. It was not carrying that weight. An "
                     "unrefuted rule published with a log line, and a solver published on "
                     "its prose alone: the same vacuity twice. A gate reading "
                     "`solve('grounding/untrusted', self) == 0` cannot tell a contract "
                     "that counts guesses from one that returns 0, and reads green either "
                     "way. Every rule now needs the node it must refuse; every executable "
                     "contract needs demonstrations, at least two expecting DIFFERENT "
                     "answers, which is what tells a computation from a constant.",
                     "consequence":
                     "Cost nothing in the registry - every published package already had "
                     "full counter-example coverage, so the discipline existed and only "
                     "the enforcement was missing. It cost the test fixtures, which is "
                     "the tell: the toy packages were the ones skipping the proof."},
            children=[
                Node(id="alt-keep-the-warning-in-the-proof-log", kind="alternative",
                     name="Leave it as it was: a log line counting the rules that carry "
                          "no counter-example",
                     payload={"why":
                              "A warning is read by whoever already cares, and a package "
                              "that skipped the proof is precisely one whose log nobody "
                              "reads. It also made the README false, which is how it was "
                              "found."}),
                Node(id="alt-the-package-carries-a-natives-proof", kind="alternative",
                     name="Let the package declaring a native contract ship that "
                          "contract's demonstrations, like a blob's",
                     payload={"why":
                              "Symmetric, and wrong for the reason a gate cannot be handed "
                              "its own grounding: a native is the host's own code running "
                              "outside the sandbox, and whoever republished the package "
                              "could soften the proof of code they do not ship. The spec "
                              "registers beside the implementation; a package may ADD "
                              "scenarios, never replace them."}),
            ],
        ),

        Node(
            id="a-kind-may-ship-with-nothing-that-is-one",
            kind="debt",
            name="Vocabulary is the one kind of knowledge publication still takes on "
                 "trust",
            params={"demonstrated": _unsound(
                0, "kind",
                "Nothing requires a package's kinds to appear in its own examples: a "
                "word can enter the library with no referent.")},
            payload={"note":
                     "Prose genuinely cannot be gated - a reader judges what a kind "
                     "MEANS. But whether any example IS a node of that kind is "
                     "mechanical, and it goes unchecked, so the failure the whole gate "
                     "exists to prevent - inventing words - is the one it does not "
                     "catch. Not closed now because grounding@ ships a kind that is "
                     "explicitly a convention pack and not a node kind at all; requiring "
                     "an instance would mean authoring a lie to satisfy a gate.",
                     "found": "2026-08-01, while making the other two obligations bind."},
            children=[Node(
                id="let-a-kind-say-it-is-a-convention", kind="discharge",
                name="Give KindDef a way to declare itself a convention rather than a "
                     "node kind, then require an instance of every kind that is not",
                payload={"who":
                         "anyone adding the field to KindDef - the check is a few lines "
                         "once a kind can say which sort it is, and the only reason it "
                         "is not written is that today it would refuse a package that "
                         "is correct"})],
        ),

        Node(
            id="a-kind-is-a-word-something-is",
            kind="decision",
            name="A package's kinds must be instantiated by its own examples, and a "
                 "namespace entry says so and is held to naming nothing",
            links={SUPERSEDES: ["a-kind-may-ship-with-nothing-that-is-one"]},
            payload={"why":
                     "The debt above was right that a kind's MEANING cannot be gated - "
                     "prose is judged by a reader. It was wrong that this left nothing "
                     "to check. Whether anything in the package IS one is mechanical, "
                     "and it is precisely the failure the gate exists against: a word "
                     "entering the library with no referent. KindDef gains `convention`, "
                     "for an entry that names a namespace its contracts hang prose on. "
                     "The flag is held BOTH ways - a kind that is not a convention must "
                     "be instantiated, a kind that says it is one must be instantiated "
                     "by nothing - because an exemption anybody could flip would read "
                     "as a check while being none.",
                     "consequence":
                     "Measured before it was written: of the packages in the registry "
                     "carrying vocabulary, all but the namespace-only ones already "
                     "complied, so the flag is not a workaround for the check but the "
                     "shape the content already had. Versions are immutable, so the "
                     "packages that predate the field are republished rather than "
                     "edited, and every tree pinning the old ones repins when it takes "
                     "this revision of the substrate. That cost is the doctrine working, "
                     "not a surprise: exact versions, fork-or-republish, no ranges."},
            children=[
                Node(id="alt-infer-the-convention-from-an-empty-shape", kind="alternative",
                meta={"amended": "543897afd042 wording only: aphorism replaced with a plain statement, claim unchanged"},
                     name="Treat a kind that declares no params, no links and no "
                          "operations, and that nothing instantiates, as a namespace",
                     payload={"why":
                              "Needs no new field and would have cost no republication. "
                              "Rejected because it is inference, and it excuses exactly the "
                              "case being caught: a real node kind that happens to document "
                              "nothing would be silently forgiven, which is a check that cannot "
                              "catch the thing it exists for."}),
                Node(id="alt-let-a-counter-example-count-as-an-instance", kind="alternative",
                     name="Accept a kind demonstrated only by the node a rule must reject",
                     payload={"why":
                              "A defect is not a referent. A kind whose only appearance "
                              "in the package is the thing a rule refuses has never been "
                              "shown sound, and sound is what a consumer of the "
                              "vocabulary is being handed."}),
                Node(id="alt-a-flag-that-only-exempts", kind="alternative",
                     name="Let `convention=True` simply switch the check off for that kind",
                     payload={"why":
                              "The obvious shape, and the reason the debt sat open: it "
                              "makes the gate advisory for anyone willing to type the "
                              "flag. Holding the claim both ways costs nothing and makes "
                              "the declaration falsifiable."}),
            ],
        ),

        Node(
            id="the-recorder-is-upstream-and-the-circle-is-not-closed",
            kind="decision",
            name="quern depends on the recorder at runtime, and the recorder's own checkout "
                 "therefore cannot install quern - which is correct, not a defect",
            links={"rests_on": ["the-substrate-records-its-own-runs"]},
            payload={"why":
                     "The decision above makes recording a runtime dependency: a recorder that "
                     "only runs in development is absent from the run somebody reports. That "
                     "puts xag-flight-recorder under quern permanently, and in exactly ONE "
                     "checkout - the recorder's own - the dependency comes back around. uv "
                     "needs one URL per distribution and is offered two, the editable root and "
                     "quern's git pin, so it refuses. Nothing is wrong. A recorder cannot "
                     "record itself, any more than an eye can see itself: the recorder is the "
                     "sensory system, this substrate is the cortex, and the arrow points one "
                     "way. The resolver error is that fact arriving as a diagnostic.",
                     "consequence":
                     "The recorder keeps its own quern-authored ledger and runs the check OUT "
                     "of its project environment, where the root package is not installed and "
                     "there is nothing to collide with. It costs that repo one unusual command "
                     "and costs this one nothing. Recorded here rather than there because the "
                     "constraint is created by THIS package's dependency, and a reader who "
                     "meets the error will look for its cause upstream."},
            children=[
                Node(id="alt-make-the-recorder-an-extra", kind="alternative",
                     name="Ship recording as an optional extra so nothing depends on it by "
                          "default",
                     payload={"why":
                              "Dissolves the circle completely, and guts the reason for it. "
                              "Recording that a consumer opts into is recording that was off "
                              "on the run that mattered - the same argument that makes "
                              "QUERN_FLIGHT default to on. Trading the guarantee for a "
                              "resolver's convenience in one checkout is the wrong way round."}),
                Node(id="alt-delete-the-recorders-ledger", kind="alternative",
                     name="Let the recorder drop its design ledger, since it cannot install "
                          "the thing that checks it",
                     payload={"why":
                              "It is not a stub: it carries that project's six-runtime "
                              "decisions with the alternatives they rejected, behind gates "
                              "that can go red. Deleting a record to silence a resolver is the "
                              "trade this whole substrate exists to refuse."}),
                Node(id="alt-declare-a-workspace-member", kind="alternative",
                     name="Point the recorder's dependency at its own workspace member so uv "
                          "sees one source",
                     payload={"why":
                              "Tried, and it does not work: this package's git pin travels "
                              "inside its metadata, so no source declaration downstream can "
                              "outrank it. The variant uv does accept resolves by dropping "
                              "quern from the group entirely - a green command that installs "
                              "nothing, which is worse than the error it replaced."}),
            ],
        ),

        Node(
            id="the-host-surface",
            kind="gate",
            name="What quern's MCP host exposes to a caller",
            links={"admits": ["a-native-contract-is-unmetered",
                              "a-host-tool-runs-on-the-event-loop"]},
            # The prose below says this is red on purpose; this says it to the CHECK, by
            # rule name, so a SECOND red arriving here is news instead of more of the
            # same. It is refused the moment the two debts are discharged and the rule
            # goes green — the note cannot outlive its reason and become a licence.
            meta={"expected:nothing-unsound-passes-a-gate":
                  "the two debts it admits are ungrounded, which is this gate doing its job"},
            payload={"note":
                     "RED, and correctly so. The host today hands any caller an unmetered "
                     "compute path that blocks the process it runs in. It goes green when "
                     "the two debts below it are discharged by doing the work — not by "
                     "editing this file."},
        ),

        Node(
            id="the-breadth-is-on-the-record",
            kind="decision",
            name="What each adopter domain demanded of the substrate, and what each "
                 "worked around, surveyed across eleven repos and written down here — "
                 "with every workaround filed as an issue instead of bending a domain",
            payload={
                "why":
                    "2026-08-19. The breadth existed but the record did not, and "
                    "external adoption of one adopter's vocabulary (craft-laws) must "
                    "not freeze a core the other domains still pull on. What the "
                    "domains demanded and GOT, without forking the core: invest — "
                    "payload exprs as path-pinned rules over time-series windows; "
                    "home — provenance as a cut gate, derived branches, an evidence "
                    "integrator; geometry — relational contracts with refusal "
                    "demonstrations; epure — a prover landing grounded artifacts a "
                    "gate refuses; vigil — cadenced criteria with gap as an outcome; "
                    "assay — ledger@'s gate refusing an ungrounded verdict from a "
                    "vocabulary it never met; mindmap — a live writer with "
                    "current-belief projection; transponder — a gate red on purpose. "
                    "Vocabulary, packages, natives, gates and Quantity carried all of "
                    "it: the domain-neutrality argument, checkable here.",
                "worked_around":
                    "Seven walls, each hit by more than one domain, each filed with "
                    "its receipts: exprs not first-class (#44), payload unreadable by "
                    "the grammar (#45), links untraversable (#46), natives by import "
                    "side effect with implementations outside the digest (#47), no "
                    "exported gate runner (#48), refusal-swallowing in-process "
                    "publish (#49), kindless intermediates silently unbinding rules "
                    "(#50). Already carried, so unfiled: the unmetered blocking "
                    "native, and convention=True as the admission that event streams "
                    "have no typed home.",
                "weakest":
                    "mindmap: no pin, no lock, no registry, no ledger, swallowed "
                    "publish failures, central checks outside the substrate. Its own "
                    "loudest demand is #46 — link traversal — and that, not an "
                    "interface-law analogy, is the deepening it is owed next.",
            },
            children=[
                Node(id="alt-survey-from-memory", kind="alternative",
                     name="Write the breadth argument from what the maintainer recalls",
                     payload={"why":
                              "Memory produced the situation being corrected. Three "
                              "readers swept the repos; every claim carries a "
                              "file-level receipt in the issue it points to."}),
                Node(id="alt-fix-instead-of-file", kind="alternative",
                meta={"amended": "4eab374bcb6e wording only: aphorism replaced with a plain statement, claim unchanged"},
                     name="Fix the seven walls in one pass instead of filing them",
                     payload={"why":
                              "Each is a substrate release with a pin cascade across a dozen "
                              "adopters; seven at once turns a survey into an incident."}),
                Node(id="alt-bend-the-domains", kind="alternative",
                     name="Ask the domains to restate their demands in what the "
                          "grammar already says",
                     payload={"why":
                              "The freeze this survey exists to prevent: the census "
                              "shows the other domains already paying that tax."}),
            ],
        ),

        Node(
            id="the-obvious-predicates-are-computed-never-remembered",
            kind="decision",
            meta={"amended": "448633e1f876 the founder pushed back twice the "
                             "same day: first the floor tier became generated, "
                             "then the schema set stopped being a judgment "
                             "call - the grammar verb table joined the "
                             "metamodel as the second walked denominator"},
            name="`quern owed` derives the expected-predicate matrix from a "
                 "vocabulary - every declared param and link implies its obvious "
                 "rule - and computes which cells the rules cover, with the owed "
                 "remainder named",
            links={"rests_on": ["the-breadth-is-on-the-record"]},
            payload={
                "why":
                    "The obvious laws are exactly the ones nobody writes down. "
                    "Every adopter that authored them stopped somewhere with no "
                    "record of the stop: invest ruled its thesis params and left "
                    "noise-band's k unread; mindmap ruled a claim's confidence "
                    "and left four links unread. A KindDef already DECLARES the "
                    "shape, so the expectation is generable: a K states its p, "
                    "what a K's L points at still stands. The matrix generates "
                    "the EXPECTATION and deliberately not the rules - an "
                    "existence check is free but a range or a link's meaning is "
                    "the domain's. Amended the same day, on the founder's push: "
                    "the FLOOR half of every owed cell IS generable without "
                    "guessing — presence for a param (states), no holes for a "
                    "link (dangling == 0) — so floor() emits those as rule data "
                    "with the refuting node each must reject, for owed cells "
                    "only, and an authored rule retires its floor at "
                    "regeneration. Only the sharpening (ranges, tolerances, "
                    "meanings) stays authored. And the generator is held "
                    "complete against TWO enumerable denominators, both walked "
                    "by tests: the metamodel (every KindDef field mapped to a "
                    "predicate family or exempted with its reason) proves every "
                    "declaration is read, and the grammar's own verb table "
                    "(every env verb a floor the generator emits, or an "
                    "exemption with its reason) proves the schema set is not a "
                    "judgment call - what a declaration can imply is bounded by "
                    "what the grammar can ask, and a verb landing in the "
                    "grammar breaks the generator until its floor is decided "
                    "out loud. Outside both denominators sits what is neither "
                    "declared nor expressible; that rim is named, never "
                    "enumerated - refusal (epure's totality) and the census "
                    "against external corpora are its instruments. Coverage is "
                    "by mention over expr source, "
                    "legitimate in the core that owns the grammar (#44's day "
                    "makes it an AST walk). First runs: mindmap 2/7, invest 4/9 "
                    "- and assay answers 'nothing is implied', a finding about "
                    "its kinds declaring shape in prose instead of data.",
            },
            children=[
                Node(id="alt-generate-the-rules", kind="alternative",
                     name="Emit the missing rules themselves, not the worklist",
                     payload={"why":
                              "Existence checks alone would go green while the "
                              "range, tolerance or meaning stays unstated - "
                              "green that means nothing, minted at scale."}),
                Node(id="alt-leave-it-to-authors", kind="alternative",
                     name="Trust each package author to enumerate their own "
                          "obvious rules",
                     payload={"why":
                              "The survey shows every author stopping somewhere "
                              "silently; a computed denominator is the same "
                              "cure coverage was for surfaces and strings."}),
            ],
        ),

        Node(
            id="the-weakest-domains-demand-lands-first",
            kind="decision",
            name="The grammar learns to traverse links — linked, linked_current, "
                 "backlinked — because the weakest live domain's own loudest demand "
                 "(#46) comes before any interface-law analogy",
            links={"rests_on": ["the-breadth-is-on-the-record"]},
            payload={
                "why":
                    "mindmap's open-tension check lived in a parallel Python engine "
                    "whose findings cannot go red in tree_check and cannot travel "
                    "with a package — because no rule could range over a node's "
                    "links at all. Three verbs in the unsupported shape close the "
                    "core of it: linked (targets that resolve — dangling stays "
                    "unsupported's finding), linked_current (a tension superseded "
                    "away is worked, not open), backlinked (who points at me). Each "
                    "is driven through run_rules in its tests, because a verb the "
                    "grammar cannot reach is not an answer to #46. Deliberately NOT "
                    "closed: reading a link's meaning, list comprehension in exprs, "
                    "and self-reference tests — the issue stays open for what a "
                    "second consumer actually demands.",
            },
            children=[
                Node(id="alt-a-links-native", kind="alternative",
                     name="Ship link traversal as a native contract in a package",
                     payload={"why":
                              "A native is host code a consumer must install and "
                              "import; a traversal is structural, exactly what the "
                              "env's own verbs are for — unsupported already "
                              "follows links there."}),
                Node(id="alt-wait-for-a-second-consumer", kind="alternative",
                     name="Leave #46 unimplemented until a second domain demands it",
                     payload={"why":
                              "Two domains already did: mindmap's parallel checker "
                              "and epure's relation demoted to a child node. The "
                              "second consumer clause now governs what MORE #46 "
                              "gets, not whether it starts."}),
            ],
        ),

        Node(
            id="a-rule-binds-a-list-element",
            kind="decision",
            name="`some(x, xs, cond)` and `every(x, xs, cond)` bind a name to each element "
                 "of a list, and `field(x, 'a.b')` reads inside one (#45's last case)",
            links={"rests_on": ["a-rule-reads-the-payload"]},
            payload={
                "why":
                    "A path mapped over a list answers each fact about the list on its "
                    "own, so 'a step owned by ana' and 'a step tagged urgent' both hold "
                    "on a plan where no step is both. Stating the pair needs the same "
                    "element under both facts, which is a binding. The forms parse as "
                    "calls and the evaluator binds the name instead of looking up a "
                    "function, so no syntax was added and no environment can shadow "
                    "them; `reads` leaves the bound name out of the names a caller must "
                    "supply and the forms out of the functions an environment must "
                    "provide. Every element is evaluated, as both sides of `and`/`or` "
                    "are, so a rule whose later elements raise stays red.",
            },
            children=[
                Node(id="alt-a-fixed-shape-matcher", kind="alternative",
                     name="A builtin taking a list path and field/value pairs that "
                          "must all match on one element",
                     payload={"why":
                              "Equality only, a fixed number of facts, and a second "
                              "small language in its arguments. A binding reuses the "
                              "whole grammar on the element: containment, comparison, "
                              "nesting."}),
                Node(id="alt-short-circuit-the-quantifier", kind="alternative",
                     name="Stop at the first element that decides the answer",
                     payload={"why":
                              "Would make an element that raises after the deciding "
                              "one invisible, which is the change "
                              "the-grammar-is-an-object-not-a-private-parser refused "
                              "for `and`/`or`; the same evidence would be needed."}),
            ],
        ),

        Node(
            id="a-rule-quantifies-over-the-elements-a-condition-keeps",
            kind="decision",
            name="`where(x, xs, cond)` is the list of the elements of `xs` for which `cond` "
                 "holds, a binding form like `some` and `every`: a rule that judges only some "
                 "of a node's links quantifies over those",
            links={"rests_on": ["a-rule-binds-a-list-element",
                                "the-grammar-is-an-object-not-a-private-parser"]},
            payload={
                "decided_on": "2026-11-17",
                "the_owner": "Now fix the identified issues",
                "why":
                    "furniture-design's rules on a joint's seat read a connector's limits "
                    "through the joint's `uses`; a joint held by screws names a material "
                    "there, which states none of them, and came out absent, so a screwed "
                    "piece was non-compliant. A guard written with `or` cannot pass such a "
                    "joint over, because both sides are evaluated and the side it guards "
                    "reads what the screws lack. Quantifying over the links the condition "
                    "keeps reads nothing of the others, and changes no answer an existing "
                    "rule gives.",
            },
            children=[
                Node(id="alt-short-circuit-or", kind="alternative",
                     name="Make `or` short-circuit, so the guard stops the read",
                     payload={"why":
                              "Refused by the-grammar-is-an-object-not-a-private-parser: it "
                              "would turn green every rule whose right half raises today."}),
                Node(id="alt-a-kind-filter-verb", kind="alternative",
                     name="A verb keeping the paths of one kind, `of_kind(paths, kind)`",
                     payload={"why":
                              "One fact only; a binding filters by any condition the grammar "
                              "can state, the way `some` and `every` already do."}),
                Node(id="alt-the-rule-on-the-connector", kind="alternative",
                     name="Judge from the connector, over the joints that link it "
                          "(`backlinked`)",
                     payload={"why":
                              "The red would name the connector, not the joint the person "
                              "has to change."}),
            ],
        ),

        Node(
            id="a-kind-declares-the-payload-fields-that-name-nodes",
            kind="decision",
            name="A kind's `refs` maps a payload field (a dotted path, read as `payload()` "
                 "reads it) to the branch its value names a node under; the navigator shows "
                 "such a value as that node, and `quern owed` implies `dangling_ref(self, "
                 "field, branch) == 0` for it (#72)",
            links={"rests_on": ["the-navigator-is-vocabulary-blind",
                                "the-obvious-predicates-are-computed-never-remembered"]},
            payload={
                "decided_on": "2026-11-19",
                "the_owner": "Address the new quern issues",
                "why":
                    "Trees refer to nodes from the payload as well as through links: a "
                    "citation's `source` is the id of a node under `sources/`. A reader "
                    "saw the id as typed and searched for each one. The declaration sits "
                    "on the kind beside its `links`, so the navigator reads it the way it "
                    "reads any kind's declarations and still knows no vocabulary. The "
                    "slice carries each named node's name and kind, or null where it is "
                    "missing. The rule takes the branch as an argument and never reads the "
                    "vocabulary, so a kept verdict depends on the node and the nodes it "
                    "names, not on the whole tree.",
            },
            children=[
                Node(id="alt-link-any-string-that-matches-an-id", kind="alternative",
                     name="Show as a link any payload string that matches an existing id",
                     payload={"why":
                              "Short or common ids would be linked where nothing was meant, "
                              "and a missing target could never be told from plain text."}),
                Node(id="alt-dangling-reads-the-vocabulary", kind="alternative",
                     name="Let `dangling(self, name)` also check a field the kind declares "
                          "under `refs`",
                     payload={"why":
                              "The verb would read the vocabulary, which the verdict cache "
                              "counts as reading the whole tree, so every generated "
                              "dangling rule would be judged again after any write."}),
            ],
        ),

        Node(
            id="a-viewer-reads-the-verdicts-as-data",
            kind="decision",
            name="`tree_verdicts(path)` gives every rule's verdict at or under a path as data "
                 "- rule, node, the node's name, verdict, detail - with each judging rule's "
                 "text from the effective tree, and the slice counts the kinds beneath it "
                 "(`kinds_under`); a page counting reds by rule reads these, not "
                 "tree_check's printed report (#74, #75)",
            links={"rests_on": ["the-outline-groups-by-kind-and-refuses-to-nest-by-link"]},
            payload={
                "decided_on": "2026-11-19",
                "the_owner": "Address the new quern issues",
                "why":
                    "Counting reds by rule, naming the nodes a rule fails on and letting a "
                    "reader set a rule aside needs, per verdict, the node's name and, per "
                    "rule, its text; the printed report carries neither, drops a rule that "
                    "names no node, and lists only the stored rules where the check runs "
                    "the effective ones. The outline decision called parsing that report "
                    "the weak seam; the page now reads data. The verdicts are still "
                    "fetched apart from tree_get, for the reason that decision gives.",
            },
            children=[
                Node(id="alt-parse-more-reports", kind="alternative",
                     name="Parse tree_check, tree_rule and tree_vocabulary's printed reports",
                     payload={"why":
                              "Three parsers over text written for people, one of them "
                              "listing the stored rules only, so a pinned package's rule "
                              "would have a verdict and no text."}),
            ],
        ),

        Node(
            id="a-kind-may-be-an-edge",
            kind="decision",
            name="A kind's `edge` names two of its links, the end it leaves and the end it "
                 "goes to: a node of that kind is a connection between their targets, and "
                 "the navigator's graph draws it as an arrow between them labelled with its "
                 "name; a slice carries the meaning of every kind it names (#76)",
            links={"rests_on": ["the-navigator-is-vocabulary-blind"]},
            payload={
                "decided_on": "2026-11-19",
                "the_owner": "Transitions as nodes?",
                "why":
                    "A neighbourhood graph drew a state's transitions as vertices around "
                    "it, so the states a transition joins sat two hops away and the state "
                    "machine the tree describes could not be seen. The navigator knows no "
                    "vocabulary, so it cannot tell a transition from any other node; the "
                    "kind says it, as it says which links it declares and which payload "
                    "fields name nodes. A state's slice names the transitions linking to it "
                    "and now carries their kind's definition, so the page reads the two "
                    "ends without a read per kind.",
            },
            children=[
                Node(id="alt-guess-from-link-names", kind="alternative",
                     name="Draw as an edge any node with exactly a `from` and a `to` link",
                     payload={"why":
                              "A guess from link names, which the-navigator-is-vocabulary-"
                              "blind forbids, and wrong for a node that happens to have both."}),
            ],
        ),

        Node(
            id="the-reader-sets-the-side-panels-widths",
            kind="decision",
            name="On a wide screen the outline and the side panel each have a divider the "
                 "reader drags, or moves with the arrow keys, to set the panel's width; a "
                 "double-click or Enter puts the default back, the centre keeps 360 px, and "
                 "the widths are kept in the browser",
            links={"rests_on": ["the-navigator-shows-what-an-entry-says"]},
            payload={
                "decided_on": "2026-11-19",
                "the_owner": "Could the user adjust the width of the left and right panels on "
                             "desktop; then: These are simple dividers",
                "why":
                    "A dragged divider is how VS Code, Zed, Spectrum's split view and Apple's "
                    "split views let a reader size a pane, and WAI-ARIA's window splitter "
                    "gives it a keyboard and a screen-reader value. Two known gaps are kept: "
                    "no way to set a width by a single click without dragging (WCAG 2.2 SC "
                    "2.5.7, the keys not counting for it) and a 7 px target under SC 2.5.8's "
                    "24 px, as VS Code's 4 px divider has; the owner asked for simple dividers. "
                    "Below 820 px, which includes a chat client's frame, the panes stack and "
                    "there is nothing to size.",
            },
            children=[
                Node(id="alt-a-widen-toggle", kind="alternative",
                     name="A button on each panel switching it between two fixed widths",
                     payload={"why": "The reader cannot choose the width the graph or a wide table needs."}),
                Node(id="alt-collapse-only", kind="alternative",
                     name="A button hiding a panel to give the centre its room",
                     payload={"why": "Gives the centre room but never widens a panel."}),
            ],
        ),

        Node(
            id="the-navigator-shows-reds-by-rule-tables-conditions-and-a-graph",
            kind="decision",
            name="The navigator counts reds by rule in the Rules tab, with a checkbox that "
                 "takes a rule out of every red total; turns a list of children into one "
                 "table per kind; asks a condition from a filter row on the list; draws the "
                 "links around the open node in a Graph tab; and stacks its panes on a "
                 "narrow screen (#73, #74, #75, #76)",
            links={"rests_on": ["the-navigator-shows-what-an-entry-says",
                                "a-viewer-reads-the-verdicts-as-data"]},
            payload={
                "decided_on": "2026-11-19",
                "the_owner": "Ok go",
                "why":
                    "Two alternatives each were drawn on the real page over an example tree, "
                    "reviewed in five research rounds and by two blind testers, and played "
                    "on a phone; the owner said go on the recommended ones. The Rules tab is "
                    "where #74 itself put the counts. One table per kind keeps each table to "
                    "its kind's own columns. The filter sits where the list it replaces is. "
                    "The graph in the side panel follows the node open in the centre, as a "
                    "local graph does, and is the only one of the two that fits a 760 px "
                    "chat frame. The owner reads on a phone, where the three panes crushed "
                    "the content to a few characters. In the graph a link's name runs along "
                    "its edge, a payload reference is dashed and an edge kind is an "
                    "unlabelled arrow: the owner objected to the relation repeated in node "
                    "labels.",
            },
            children=[
                Node(id="alt-reds-in-the-check-tab", kind="alternative",
                     name="Group the Check tab's report by rule instead",
                     payload={"why": "Moves the report the Check tab printed; the Rules tab already lists the rules."}),
                Node(id="alt-one-table-for-all-children", kind="alternative",
                     name="One table for all children, in child order, with a Kind column",
                     payload={"why": "Cells of other kinds' columns read \"—\", and a later kind's columns are pushed off to the right."}),
                Node(id="alt-condition-in-the-rules-tab", kind="alternative",
                     name="Ask the condition from the Rules tab, beside the rule expressions",
                     payload={"why": "A 320 px panel, away from the list the results stand for."}),
                Node(id="alt-graph-in-the-centre", kind="alternative",
                     name="Draw the graph in the centre, switched with the document",
                     payload={"why": "140 px wide in a 760 px chat frame; the document and the picture cannot be read together."}),
            ],
        ),

        Node(
            id="a-search-keeps-the-nodes-a-condition-holds-for",
            kind="decision",
            name="`tree_find(where=...)` keeps the nodes a condition in the rule grammar "
                 "holds for, `self` bound to each, read-only; a node it reads something "
                 "absent on is not kept, and a condition that fails otherwise is an error "
                 "(#75)",
            links={"rests_on": ["the-grammar-is-an-object-not-a-private-parser",
                                "the-host-can-be-asked-one-question"]},
            payload={
                "decided_on": "2026-11-19",
                "the_owner": "Address the new quern issues",
                "why":
                    "The questions a reader brings to a tree are structural (which state "
                    "has no deadline, which claim cites sources that disagree), and the "
                    "only way to ask one was to write a rule and read its failures among "
                    "every other red. The condition is a rule's expression evaluated the "
                    "way a kind rule is, so it says nothing a rule could not, and the "
                    "other filters narrow the nodes it is asked of. The limit counts kept "
                    "nodes.",
            },
            children=[
                Node(id="alt-a-saved-view-kind", kind="alternative",
                     name="Save a condition in the tree as a named view",
                     payload={"why":
                              "It needs a kind quern would define for every tree, and no "
                              "reader has asked to keep one yet; the condition is a "
                              "string the caller can keep."}),
            ],
        ),

        Node(
            id="a-rule-reads-the-payload",
            kind="decision",
            name="The grammar reads a node's payload at a dotted path and asks whether a "
                 "text contains a fragment; what either value means stays the domain's "
                 "(#45, #60)",
            links={"rests_on": ["the-breadth-is-on-the-record"]},
            payload={
                "why":
                    "A rule could read params and links and nothing the payload holds, "
                    "so a check that starts from a field of the record had three ways "
                    "out, all seen in adopters: mint a kind per value of the field "
                    "(assay's proof-verdict, with a rule duplicated verbatim across the "
                    "two kinds), project the field into a param when the tree is built "
                    "(which works for a lifecycle state and for nothing else), or "
                    "evaluate the check outside quern, where it never reaches the "
                    "package gate. `payload(node, 'a.b', default)` returns the value; "
                    "a segment that meets a list maps over its elements; an absent "
                    "field reads as the default, None unless named, as tree_find's "
                    "payload filter already reads it. `contains(text, part)` is the "
                    "comparison a fixed fragment among varying values needs, and over "
                    "a list it searches the elements.",
                "note":
                    "Several facts about the same list element ('a step owned by ana "
                    "that is also urgent') are not a mapped path's to state, since it "
                    "loses which element a value came from: see a-rule-binds-a-list-"
                    "element.",
            },
            meta={"amended": "24bb64dbb3e6 the binding forms now carry what this note "
                             "said was not covered; the claim itself is unchanged"},
            children=[
                Node(id="alt-a-kind-per-value", kind="alternative",
                     name="Keep the payload unreadable and let a domain mint a kind "
                          "per value of the field it scopes by",
                     payload={"why":
                              "What assay did, and it costs every reader two kinds to "
                              "ask for and every rule written once per kind. The "
                              "payload being the domain's is an argument about what "
                              "a value MEANS, and reading one decides nothing about "
                              "that."}),
                Node(id="alt-project-into-params", kind="alternative",
                     name="Have domains copy the fields a rule needs into params at "
                          "build time",
                     payload={"why":
                              "A param is a number with provenance; a state name, a "
                              "description or a list of objects is none of those, "
                              "and the projection fixes at build time which fields "
                              "and fragments a rule may ever ask about."}),
            ],
        ),

        Node(
            id="the-grammar-is-an-object-not-a-private-parser",
            kind="decision",
            name="The rule grammar moves into `quern.expr` with a public compile, "
                 "evaluate and inspect API, and the evaluator reports what it read "
                 "(#44, #52)",
            links={"rests_on": ["the-breadth-is-on-the-record"]},
            payload={
                "why":
                    "An expr was a string a caller could only hand to run_rules, so "
                    "everything else about one had to be recovered from its source "
                    "text. Four adopters did that, four ways: one imported the "
                    "private _tokenize and froze it by pin, two read what an "
                    "expression needs (its ctx keys, a numeric bound) back out with "
                    "regular expressions, and two staged a throwaway copy of a tree "
                    "with a one-rule rule list to evaluate an expression that was "
                    "sitting in a payload. Every one of those is a second reader of "
                    "the grammar, and a second reader drifts. compile_expr gives an "
                    "immutable object, cached by source, that evaluates against a "
                    "public rule_env and answers `reads` before it runs. The same "
                    "move answers the other half: the evaluator can record every "
                    "call it makes, so a RuleResult carries what the expression saw "
                    "and a red arrives with the values behind it instead of asking "
                    "its reporter to re-evaluate the sub-expressions and hope.",
                "note":
                    "Folded in because every adopter had patched them locally: "
                    "`true`/`false` are literals rather than names an environment "
                    "must bind, and an integer literal stays an integer.",
            },
            children=[
                Node(id="alt-publish-the-private-functions", kind="alternative",
                     name="Make _tokenize and _parse_or public as they stand",
                     payload={"why":
                              "They evaluate WHILE parsing, so there is no parsed "
                              "form to inspect and no way to compile once and run "
                              "many times. Blessing them would have frozen the "
                              "shape that caused the problem, and left the regexes "
                              "in place because there was still nothing to ask."}),
                Node(id="alt-a-reporter-re-evaluates", kind="alternative",
                     name="Let whoever reports a red re-evaluate the sub-expressions "
                          "to recover the values",
                     payload={"why":
                              "That is a second evaluator over the same grammar, "
                              "written in the reporter's dialect, and it can "
                              "disagree with the verdict it is explaining. The "
                              "trace comes from the evaluation that produced the "
                              "answer or it is not evidence."}),
                Node(id="alt-short-circuit-while-we-are-here", kind="alternative",
                     name="Make `and`/`or` short-circuit while the parser is being "
                          "moved",
                     payload={"why":
                              "It is what those words mean everywhere else, and it "
                              "would silently turn green every rule whose right "
                              "half raises today - each of which is red now, and "
                              "some of which are red on purpose. A change to what "
                              "existing rules ANSWER needs its own evidence, not a "
                              "refactor's coat-tails."}),
            ],
        ),

        Node(
            id="the-host-can-be-asked-one-question",
            kind="decision",
            name="tree_check takes a rule filter and prints what that rule read, "
                 "tree_find matches payload fields by value, and tree_roll serves "
                 "the roll and its comparison (#53, #54, #55)",
            links={"rests_on": ["the-breadth-is-on-the-record"]},
            payload={
                "why":
                    "A checker asks two questions, and the host could only answer "
                    "the first. `What is wrong` is every rule over every node. `Is "
                    "this still wrong` is one rule at one node, asked by the person "
                    "looking at the line who has just done something about it, and "
                    "it should cost that rule's reads. The same narrowness is "
                    "missing from the other two verbs: scoping is nearly always a "
                    "payload field's value, and a tree that mirrors external "
                    "objects asks on every refresh what left scope and what was "
                    "rewritten in place. All three were reachable in Python and "
                    "not over MCP, so the client either read the whole tree back "
                    "and re-derived the answer, or staged a copy of the tree to "
                    "narrow what ran.",
            },
            children=[
                Node(id="alt-run-everything-and-filter", kind="alternative",
                     name="Leave the narrowing to the caller: run every rule and "
                          "drop the lines about other rules",
                     payload={"why":
                              "It is what they did, and on a store of any size the "
                              "cost is the whole tree's reads to answer about one "
                              "node. The staged-copy workaround it drove is the "
                              "same one #44 records."}),
                Node(id="alt-a-substring-is-close-enough", kind="alternative",
                     name="Let the prose query stand in for scoping by state",
                     payload={"why":
                              "query='Opened' also matches a description that "
                              "carries the word, and 'any of these' cannot be said "
                              "at all. A scope that is nearly right is worse than "
                              "none, because it reads as a scope."}),
                Node(id="alt-the-roll-stays-a-gate-concern", kind="alternative",
                     name="Keep the roll where it is: read out of git by a gate",
                     payload={"why":
                              "A mirror holds its own previous roll and has no "
                              "revision to name. Reading git is one caller of the "
                              "comparison, not the comparison - so the three "
                              "findings became data and `audit` became its "
                              "git-backed wrapper."}),
            ],
        ),

        Node(
            id="a-kind-may-be-a-section",
            kind="decision",
            name="A kind declared `section` is a branch of the tree and not a claim: "
                 "the brief prints it as a heading with its entries beneath, `--under` "
                 "reads one branch, and the navigator opens a tree folded by them",
            links={"rests_on": ["the-host-can-be-asked-one-question"]},
            payload={
                "why":
                    "A ledger past a hundred entries stops being one list. The estate's "
                    "largest was reorganised into branches on 2026-09-12 - algorithms, "
                    "corpus, games, the client, the languages, the product - and the "
                    "brief showed ten lines, one per branch, because it only ever "
                    "listed the root's children; the navigator showed the same ten "
                    "under one kind header. Structure the tree carries has to reach "
                    "the readers, and the substrate is the one place both readers "
                    "share. The flag is on the KindDef, so it travels with a "
                    "vocabulary as data and no reader has to guess which nodes are "
                    "headings. None by default, so a published package's digest does "
                    "not move.",
            },
            children=[
                Node(id="alt-a-depth-flag-on-the-brief", kind="alternative",
                     name="Give the brief a --depth and let the reader choose how far "
                          "down to list",
                     payload={"why":
                              "Depth is not structure. A decision's alternatives sit at "
                              "the same depth as a branch's entries, and a brief at "
                              "depth 2 would list every rejected alternative as an "
                              "entry. What is a heading is a fact about the kind, not "
                              "about how deep it sits."}),
                Node(id="alt-guess-the-headings", kind="alternative",
                     name="Treat a node with no links, no params and many children as "
                          "a heading",
                     payload={"why":
                              "A guess that is right on one ledger is wrong on the next, "
                              "and it reads as a rule. The vocabulary is where meaning "
                              "lives; a heading is meaning."}),
            ],
        ),

        Node(
            id="the-brief-reads-the-checks-verdicts-2",
            kind="decision",
            name="The brief reads the reds a project's check recorded, kept with the check's "
                 "other caches in .quern/check, which a project ignores; it marks UNCHECKED an "
                 "entry changed since, and with no recorded check it runs the rules",
            links={SUPERSEDES: ["the-brief-reads-the-checks-verdicts"],
                   "rests_on": ["the-working-set-is-computed"]},
            payload={
                "rationale":
                    "What the brief reads is unchanged: the verdicts of the check's last run, "
                    "per entry a digest of what it says and its failed rules, and the brief as "
                    "text beside them, so a brief costs the build and the text is searched "
                    "with no build. What changed is where they live. Written beside the "
                    "ledger they were committed, and every check rewrote them: a commit "
                    "carried them whatever it was about, and a rebase across two runs "
                    "stopped on a conflict in files no one wrote. They are a cache of a run, "
                    "and .quern/check is where a project's caches already go ignored; the "
                    "roll stays committed, because the removal audit reads it from git. "
                    "Verdicts recorded beside the ledger by an older check are still read.",
            },
            children=[
                Node(id="alt-merge-driver", kind="alternative",
                     name="Keep them committed and give git a merge driver that keeps "
                          "either side",
                     payload={"why":
                              "A driver is git configuration every clone must install, "
                              "and a rebase that kept either side would commit a brief "
                              "that matches neither tree until the next check."}),
            ],
        ),

        Node(
            id="a-natives-answer-is-kept-while-what-it-read-is-unchanged",
            kind="decision",
            name="A check may keep a native's answer and give it back while every subtree it "
                 "reached, every file it opened or declared and the code it runs are "
                 "unchanged; a native that does not say what it reads is called every time",
            links={"rests_on": ["the-brief-reads-the-checks-verdicts-2"]},
            payload={
                "rationale":
                    "A check runs every rule on every run, and what costs is the natives the "
                    "rules reach: proofs, sweeps of witnesses, derivations over source files. "
                    "A run made while editing changes one entry or one file, and nearly every "
                    "native answers what it answered last time. quern.cache.NativeCache keeps "
                    "each answer with the reads of the run that gave it - the digest of every "
                    "subtree the native reached through the tree it was handed, the size and "
                    "time of every file it opened and every directory it listed (the "
                    "interpreter's audit hook), the files it declares for state the process "
                    "loaded before the call, the identity of quern's code and of the native's "
                    "package - and gives it back only when all of them are as they were. "
                    "Correct exactly when the native is a function of what it read, which "
                    "registering `reads` asserts; a call that writes outside the cache, "
                    "starts a process or opens a connection is not kept, nor a refusal. A "
                    "check that must not trust an earlier run calls run_rules without one.",
            },
            children=[
                Node(id="alt-whole-tree-digest", kind="alternative",
                     name="Keep every verdict while the whole tree and the code are unchanged",
                     payload={"why":
                              "One edited entry or one edited file sends every native back "
                              "to the run, which is the run made while editing."}),
                Node(id="alt-declared-reads-only", kind="alternative",
                     name="Key each native on the reads it declares, and observe nothing",
                     payload={"why":
                              "A declaration that forgets one file keeps a stale verdict "
                              "with nothing to show it; what a call opens is seen, and only "
                              "what it cannot be seen reading is declared."}),
                Node(id="alt-observed-reads-only", kind="alternative",
                     name="Observe what each native opens, and ask it to declare nothing",
                     payload={"why":
                              "A native that uses what an earlier one loaded - a parsed "
                              "module, data held in memory - opens nothing, and its verdict "
                              "would be kept on inputs it never showed."}),
            ],
        ),

        Node(
            id="the-host-carries-the-caller-to-the-workspace",
            kind="decision",
            name="A host given `identify(ctx)` hands the caller to a resolver that takes one "
                 "argument and a guard that takes two, and stamps each node a write makes "
                 "with `meta.created_by` / `meta.updated_by`; what a caller is stays the "
                 "embedding server's (#70)",
            payload={
                "why":
                    "A host that authenticates each request could pass the identity only "
                    "through ambient state, and every write was anonymous. Each tool takes "
                    "the MCP request context, which both SDK majors inject, and the caller "
                    "is read from it once per call. The new arguments are given only to a "
                    "resolver or guard whose signature takes them, so every existing "
                    "workspace keeps working. A refusal reaches the caller as a "
                    "`ToolError`, the one exception MCP 2.x reports with its message.",
            },
            children=[
                Node(id="alt-a-contextvar-the-workspace-reads", kind="alternative",
                     name="Set the caller in a context variable the workspace reads",
                     payload={"why": "That is the ambient state the issue names; a "
                                     "workspace would depend on how the host runs."}),
                Node(id="alt-a-hosted-service", kind="alternative",
                     name="Ship a hosted server with sign-in, HTTP routing and storage",
                     payload={"why": "The issue as rewritten asks for the two seams a "
                                     "consumer had to step outside the host for, not a "
                                     "service; sign-in is the organisation's."}),
            ],
        ),

        Node(
            id="a-directory-store-refuses-a-write-that-lost-the-race",
            kind="decision",
            name="DirectoryWorkspace starts each call from tree.json as it is on disk and "
                 "saves under a file lock only over the version it read; a write that lost "
                 "the race is refused with TreeChanged, never saved over the other (#70)",
            links={"rests_on": ["the-server-is-the-workspace-nobody-should-have-to-write"]},
            payload={
                "why":
                    "Two processes over one directory each wrote their own copy and one "
                    "change was lost without an error. The tree stays one readable file. "
                    "The host's commit snapshots the in-memory tree and mutates it in "
                    "place, so the tree is reloaded only between calls, in the resolver "
                    "`fresh`, never in the middle of a write. Held by a test of two "
                    "processes writing at once that fails without the check.",
            },
            children=[
                Node(id="alt-hold-the-lock-for-the-whole-write", kind="alternative",
                     name="Take the lock when a write starts and release it on save",
                     payload={"why": "A write refused by the commit gate never saves, and "
                                     "its lock would block every other process until "
                                     "this one's next call."}),
                Node(id="alt-reload-on-every-read-of-the-tree", kind="alternative",
                     name="Reload inside the `quern` property whenever the file changed",
                     payload={"why": "Would swap the tree object under a commit that holds "
                                     "a snapshot of it, and save the other process's tree "
                                     "with this write missing."}),
            ],
        ),

        Node(
            id="a-rules-verdict-is-kept-while-what-it-read-is-unchanged",
            kind="decision",
            name="run_rules may keep a rule's verdict on a node while the digest of every "
                 "node its evaluation reached, the answer of every backlink query it asked, "
                 "its bound params, the context and quern's code are unchanged; a rule that "
                 "reaches `solve` is judged every time (#69)",
            links={"rests_on": ["a-natives-answer-is-kept-while-what-it-read-is-unchanged"]},
            payload={
                "why":
                    "A write touches one node and every rule was judged again on every "
                    "node. quern.cache.VerdictCache records what each evaluation reached "
                    "and gives the verdict back while all of it is as it was; the host's "
                    "after-write checks keep one per workspace, and a write's reply names "
                    "the reds it made on other nodes. Held by a test that a cached run "
                    "answers what a fresh one does over 300 random writes.",
            },
            children=[
                Node(id="alt-rejudge-the-written-node", kind="alternative",
                     name="Judge again only the rules bound to the node written",
                     payload={"why": "The node a write turns red is often not the node "
                                     "written: a new link moves its target's verdict."}),
                Node(id="alt-a-backlink-reads-the-whole-tree", kind="alternative",
                     name="Count a backlink query as a read of the whole tree, as the "
                          "native cache does",
                     payload={"why": "Nearly every rule asks `superseded(self)`, which is "
                                     "a backlink query, so nothing would be kept."}),
                Node(id="alt-keep-verdicts-that-reach-a-native", kind="alternative",
                     name="Keep the verdict of a rule that calls `solve`",
                     payload={"why": "What a native read is not seen here; the native "
                                     "cache keeps its answer on its own evidence."}),
            ],
        ),

        Node(
            id="a-link-is-followed-to-any-depth-over-living-hops",
            kind="decision",
            name="`reach(node, rel)` follows a link to any depth, own targets first, each "
                 "once, cycles cut, the node left out; `reach_current` takes only hops "
                 "`linked_current` would (#64)",
            links={"rests_on": ["the-weakest-domains-demand-lands-first"]},
            payload={
                "why":
                    "A relation that nests (a member of a group part of a larger group) "
                    "was checked one hop deep, and a client two groups down came out red. "
                    "The verb is structural like `linked`: what the link means stays the "
                    "domain's. A superseded node ends the walk in `reach_current`, since "
                    "past it the relation no longer holds.",
            },
            children=[
                Node(id="alt-a-depth-argument", kind="alternative",
                     name="`linked(node, rel, depth)` with a fixed number of hops",
                     payload={"why": "A fixed depth is the limit the issue removes; the "
                                     "domain does not know how deep its groups nest."}),
                Node(id="alt-filter-reach-by-currency", kind="alternative",
                     name="`reach_current` as `reach` with superseded nodes dropped from "
                          "the answer",
                     payload={"why": "A member reached only through a superseded group "
                                     "would still count as inside the larger one."}),
            ],
        ),

        Node(
            id="a-rule-names-a-value-and-a-position",
            kind="decision",
            name="`let(name, value, body)` names a value once, and `some`/`every` take "
                 "`(x, i, xs, cond)` to bind an element's position; both are binding "
                 "forms of the grammar (#65, #66)",
            links={"rests_on": ["a-rule-binds-a-list-element"]},
            payload={
                "why":
                    "A rule stating one condition over several pairs pasted it per pair "
                    "(1,081 characters and 19 `linked` calls for a one-sentence rule), and "
                    "a list's order, the only record of which try came last when dates "
                    "tie, was invisible. Both parse as calls the evaluator binds, so no "
                    "syntax is added and no environment can shadow them; `let` evaluates "
                    "its value once and the trace shows it once.",
            },
            children=[
                Node(id="alt-named-expressions-on-the-rule", kind="alternative",
                     name="A `defs` field on Rule holding named sub-expressions",
                     payload={"why": "The name would live away from the expression, and "
                                     "a package format change for what one binding form "
                                     "covers."}),
                Node(id="alt-a-position-verb", kind="alternative",
                     name="`position(x, xs)` returning where an element sits",
                     payload={"why": "Two equal elements make it ambiguous; the binding "
                                     "knows which element it handed over."}),
                Node(id="alt-a-sequence-field-in-the-data", kind="alternative",
                     name="Record a `seq` number in every list element",
                     payload={"why": "Copies into the data what the list already says, "
                                     "the move #45 was opened against."}),
            ],
        ),

        Node(
            id="pypi-releases-publish-with-a-quern-only-token",
            kind="decision",
            name="The release workflow publishes to PyPI with a token restricted to the quern "
                 "project, held in the repo secret PYPI_TOKEN",
            payload={
                "rationale":
                    "Every version on main reaches PyPI through .github/workflows/release.yml. "
                    "The token in the secret is the account token with a ProjectName caveat "
                    "naming quern, added offline: PyPI refused it for another project "
                    "(403, project-scoped token is not valid) and accepted it for quern. A "
                    "leak can publish quern and nothing else. A new token restricted the same "
                    "way replaces it; the account token never goes into the repo.",
            },
            children=[
                Node(id="alt-trusted-publishing", kind="alternative",
                     name="PyPI trusted publishing: the workflow gets a credential per run "
                          "and nothing is stored",
                     payload={"why":
                              "It is turned on only through a form on pypi.org behind the "
                              "owner's login and 2FA, which the agent that releases cannot "
                              "reach. The first release under it, 0.1.2, failed for want of "
                              "that form and was published by hand."}),
                Node(id="alt-account-token", kind="alternative",
                     name="Store the account-wide token as the secret",
                     payload={"why":
                              "A leak through any step the workflow runs would publish to "
                              "every package on the account."}),
                Node(id="alt-publish-by-hand", kind="alternative",
                     name="No automatic release; publish each version by hand",
                     payload={"why":
                              "A release done by hand is a step that gets skipped, and each "
                              "skip leaves consumers pinning a git rev."}),
            ],
        ),
        Node(
            id="a-name-two-packages-define-is-settled-by-a-stated-relation",
            kind="decision",
            name="When two packages a tree pins define one name (a kind, a rule or a calculation), "
                 "composition refuses it unless one requires the other (the extender wins) or the tree "
                 "says which it uses (Quern.prefer); a native registered again from another module is "
                 "refused unless it says replaces=True",
            payload={
                "decided_on": "2026-11-11",
                "the_owner": "We should better handle clashes between names, they will happen again as more "
                             "people use quern and contribute packages. Quern should have a solution by "
                             "design.",
                "rationale":
                    "Pin order used to decide, silently. Two packages both defining kind `piece` and a "
                    "rule `sound`: the second's meaning and its failing rule vanished and the run stayed "
                    "green. A clash is now named at composition, where the tree and its preferences are "
                    "known; locking and syncing only move bytes and leave it there. A preference that "
                    "settles nothing is refused, as a stale expectation is.",
            },
            children=[
                Node(id="alt-qualified-names", kind="alternative",
                     name="Qualify every name with its package (furniture-design:piece), imported under aliases",
                     payload={"why": "No clash could happen, but every tree, rule and package in the estate "
                                     "would be rewritten, and the owner chose refusal."}),
                Node(id="alt-both", kind="alternative",
                     name="Refuse by default and also allow qualified names",
                     payload={"why": "Two ways to name one kind, for a case `prefer` already covers."}),
                Node(id="alt-keep-pin-order", kind="alternative",
                     name="Keep the first package pinned winning",
                     payload={"why": "A failing rule disappears without a word."}),
            ],
        ),
        Node(
            id="the-ledger-check-is-querns",
            kind="decision",
            name="The ledger check is `quern check` (quern.check): a project runs it instead "
                 "of carrying its own copy, and a project whose check does more calls "
                 "check() from its own script",
            links={"rests_on": ["the-brief-reads-the-checks-verdicts-2"]},
            payload={
                "decided_on": "2026-11-11",
                "rationale":
                    "On 2026-11-11, 22 projects carried a ledger/check.py in 13 versions: the "
                    "same rules run, the same roll comparison, the same exit code, each copy "
                    "drifting alone. The brief reads the verdicts a project's check records, "
                    "and one copy of the 22 recorded them. Every part the script used was "
                    "already quern's (run_rules, reckon, roll.audit, NativeCache, verdicts), "
                    "so the script is quern's too.",
            },
            children=[
                Node(id="alt-each-project-keeps-its-copy", kind="alternative",
                     name="Each project keeps its own ledger/check.py",
                     payload={"why":
                              "Thirteen versions of one script, and a fix to one reaches none "
                              "of the others; that is how 21 of 22 never recorded verdicts."}),
                Node(id="alt-a-template-to-copy", kind="alternative",
                     name="Publish the script as a template each project copies at inception",
                     payload={"why":
                              "A copy drifts from the day it is made; the drift was the "
                              "problem."}),
            ],
        ),

        Node(
            id="a-vocabulary-says-whole-sentences-per-language",
            kind="decision",
            name="What a kind or a rule says to people lives on it, as `messages`: per language, "
                 "whole sentences in Fluent syntax whose blanks take only an entry's own text or a "
                 "number; publication holds every language of an item to the same messages with "
                 "the same blanks",
            payload={
                "decided_on": "2026-11-12",
                "the_owner": "this would only work for labels, not for sentences where multiple "
                             "terms are stuck together ... ok",
                "why": "A reader of a ledger (furniture's notes) had written the words for "
                       "ledger@'s kinds and rules as a table in its own code, in one language, "
                       "gluing terms into sentences: 'remplacé par' agrees with a debt and not with "
                       "a decision. A table beside the vocabulary drifts from it, and every reader "
                       "writes its own. Whole sentences owned by the item they speak of leave "
                       "agreement to whoever writes them, and Fluent's selectors carry plural and "
                       "gender. The field is None by default and left out of the canonical form, "
                       "so no published package changes digest.",
            },
            children=[
                Node(id="alt-a-name-per-language", kind="alternative",
                     name="Give each kind and rule one name per language and let readers compose",
                     payload={"why": "Composition builds one language's grammar into the reader's "
                                     "code; the owner turned it down for exactly that."}),
                Node(id="alt-words-in-each-reader", kind="alternative",
                     name="Leave the words to each app that shows a ledger",
                     payload={"why": "One table per app, each drifting from the vocabulary."}),
                Node(id="alt-format-in-quern", kind="alternative",
                     name="Ship a formatter (fluent.runtime) in quern",
                     payload={"why": "It brings Babel to every install; quern checks the patterns "
                                     "(fluent.syntax only) and a reader formats them."}),
            ],
        ),

        Node(
            id="a-reader-after-one-kind-asks-the-walk-for-it",
            kind="decision",
            name="`walk(under, kind=...)` gives the nodes of one kind alone, in document order, on every "
                 "TreeStore; code that wants one kind of node asks for it there and never walks every node "
                 "to keep a few. A kind rule's bindings, the rule grammar's `nodes(kind, under)` and the "
                 "certificate's criteria and levels read this way, and the certificate reads through the "
                 "protocol (no `tree.root`), so it runs on a store on disk",
            payload={
                "decided_on": "2026-11-16",
                "the_owner": "Then memory management must be handled at the level of quern",
                "why": "An adopter (furniture) judges each piece in a tree that mounts 7,559 nodes of "
                       "knowledge, 50 MB as live objects in every process that holds it, on a 512 MB "
                       "server. On SqliteStore the same judgement held 5 MB and gave the same findings, "
                       "but took 8.2 s where memory took 0.2 s: each rule and calculation walked the "
                       "whole tree to keep the nodes of one kind, and a store on disk parses every node "
                       "it yields (152,736 nodes parsed for one piece). The kind is a column with an "
                       "index; a walk that names it parses only those rows.",
                "measured": "2026-11-16, a bench's piece with its knowledge: tree in memory +50.7 MB, "
                            "on SqliteStore +4.8 MB, same findings, calculations and reds.",
            },
            children=[
                Node(id="alt-cache-the-nodes-a-store-read", kind="alternative",
                     name="Keep in the store the nodes it has parsed",
                     payload={"why": "After one whole walk the cache is the tree in memory again, which "
                                     "is what the store is opened to avoid."}),
                Node(id="alt-readers-call-find", kind="alternative",
                     name="Leave walk as it is and have readers call find(kind=...)",
                     payload={"why": "find answers a search (a limit, ranked matches); a rule needs every "
                                     "node of the kind under a path, in document order, which is a walk."}),
            ],
        ),

        Node(
            id="a-store-reads-a-shared-base-in-place",
            kind="decision",
            name="SqliteStore(path, base=...) reads another store's file beneath its own rows and never "
                 "writes it: the base is attached read-only and immutable, reads go through views of the "
                 "store's rows then the base's it neither rewrote nor deleted (a deleted base row is kept "
                 "as gone), and writes name the store's own tables. It answers every verb as a copy of the "
                 "base would, so trees that share what they are judged against open that one file and "
                 "never copy it",
            payload={
                "decided_on": "2026-11-16",
                "the_owner": "\"copy the knowledge file\" Where? On the client? If on the server, I hope we "
                             "mutualize / leave it",
                "why": "A consumer that judges many trees against the same large knowledge copied the whole "
                       "store file for each, only to write a few nodes into it: disk, time and page cache per "
                       "tree growing with the knowledge, not with what the tree changed. Over a base, a tree's "
                       "own file holds what it set, and every process reads one file the system caches once.",
                "measured": "2026-11-16, a bench's piece beside 7,559 nodes of knowledge (15 MB): the judgement "
                            "is byte-identical; the first one takes 0.18 s for 0.36 s with the copy, later ones "
                            "0.11 s both.",
            },
            links={"rests_on": ["a-node-read-is-changed-by-set-never-in-place"]},
            children=[
                Node(id="alt-copy-the-file", kind="alternative",
                     name="Copy the store's file for each tree that writes into it",
                     payload={"why": "What it was: each copy costs the whole knowledge for a few changed nodes."}),
                Node(id="alt-an-overlay-in-python", kind="alternative",
                     name="An overlay TreeStore in Python over two stores",
                     payload={"why": "Every walk, find and backlink would merge two result sets by hand; SQLite's "
                                     "views give the same answers through the queries the store already has."}),
            ],
        ),

        Node(
            id="a-node-read-is-changed-by-set-never-in-place",
            kind="decision",
            name="A node a TreeStore gave is changed by `set()`, never by changing the object: SqliteStore "
                 "keeps the last 1,024 rows it read, parsed, drops them at any write, and gives a copy of "
                 "the node alone whose params, links and payload are the kept row's. `paths(under, kind)` "
                 "gives where nodes are without reading them, and a row is validated as it is parsed, in "
                 "one pass",
            payload={
                "decided_on": "2026-11-16",
                "the_owner": "Yes, don't hesitate to aggressively make quern more efficient",
                "why": "Judging one piece on SqliteStore read 5,699 nodes one by one, most of them the same "
                       "few (resolve_params and definition read a node and its definition at every param), "
                       "and each read parsed its row twice (json, then the model): 1.08 s where the tree in "
                       "memory took 0.26 s. The grammar's nodes(kind, under) parsed every node of the kind "
                       "to keep its path. With the rows kept, paths() and one-pass parsing the same "
                       "judgement takes 0.21 s with the same findings.",
                "measured": "2026-11-16, a bench's piece beside 7,559 nodes of knowledge: 1.08 s, then 0.69 s "
                            "(paths, one pass), then 0.21 s (rows kept).",
            },
            links={"rests_on": ["a-reader-after-one-kind-asks-the-walk-for-it"]},
            children=[
                Node(id="alt-give-the-kept-node-itself", kind="alternative",
                     name="Give the kept node itself, as a tree in memory gives its live node",
                     payload={"why": "A change made in place would show to later readers and never reach "
                                     "the file: neither the tree in memory's behaviour nor a store's."}),
                Node(id="alt-keep-every-row", kind="alternative",
                     name="Keep every row read, without a bound",
                     payload={"why": "After a walk of the tree that is the tree in memory again."}),
            ],
        ),

        Node(
            id="a-verb-reads-only-what-it-answers-of",
            kind="decision",
            name="A verb of the rule grammar reads the node it answers of and nothing under it (`get(path, "
                 "depth=0)`: payload, linked, unsupported, dangling, lineage, the certificate's subject, a "
                 "red's expectations), and `kind(p)` gives a node's own kind, so a rule asks of one node what "
                 "it asked of every node of a kind. SqliteStore reads a branch in one query over its path "
                 "range, not one query per node",
            payload={
                "decided_on": "2026-11-16",
                "the_owner": "Yes, don't hesitate to aggressively make quern more efficient",
                "why": "An adopter's whole-tree check (7,559 nodes, 5,811 of them clauses under shop sources "
                       "of up to 888) took 108 s in memory and 363 s on SqliteStore. `payload(parent(self), "
                       "...)` read each clause's source with all its clauses, one query each; and with no way "
                       "to ask a kind, the rules wrote `some(s, nodes('source'), s == parent(self))`, every "
                       "source at every clause.",
            },
            links={"rests_on": ["a-reader-after-one-kind-asks-the-walk-for-it"]},
            children=[
                Node(id="alt-memoise-nodes-in-rule-env", kind="alternative",
                     name="Keep the answers of nodes() for the length of a run",
                     payload={"why": "It hides the quadratic shape of a rule rather than giving the rule "
                                     "the question it means, and a tree changed during the run would be read stale."}),
            ],
        ),

        Node(
            id="a-certificate-is-what-the-trees-standards-say",
            kind="decision",
            name="Certification is run, not written: `quern.certify.certificate(tree, path)` reads the "
                 "`criterion` nodes of the subject's kind (the rules each names, what it measures) and "
                 "the `level` nodes (the criteria a use requires), runs those rules on the subject and "
                 "beneath it, and answers with each criterion held or its reds and each level reached "
                 "or what blocks it. The runner knows no domain; a standard is a package's rules and "
                 "the criteria and levels a tree holds, so a better standard changes every certificate "
                 "it applies to and no code that reads them. A contract may register an explainer "
                 "beside its native, so a red that is a count names what it counted. grounding gains "
                 "thinly_witnessed (the params resting on fewer independent observations than asked, "
                 "through lineage of any depth, over refs that agree) and disagreeing",
            payload={
                "decided_on": "2026-11-15",
                "the_owner": "Rething the whole certification process based on that idea, that "
                             "certification is based on a set of standards and rules enforced by other "
                             "knowledge models. This way, knowledge models can improve and certification "
                             "with it, without changing the code",
                "why": "An adopter (furniture) had written what certified means for a tool in its own "
                       "code: which uses, how many documents, what agrees. Each new criterion was a "
                       "code change in the app, and the same question about a piece or its "
                       "instructions would have been written again beside it. Rules already judge; "
                       "what was missing was a way for data to say which rules a use requires, and "
                       "one runner that reads it.",
                "not_yet": "The meaning of criterion and level is to be published as certification@ "
                           "(the ledger repo); the two grounding contracts are to be added to "
                           "grounding@'s descriptors there.",
            },
            children=[
                Node(id="alt-each-adopter-writes-its-grade", kind="alternative",
                     name="Leave grading to each adopter's code",
                     payload={"why": "What it was: the standard could not improve without the code, "
                                     "and no two adopters graded the same way."}),
                Node(id="alt-a-field-on-the-rule", kind="alternative",
                     name="Give Rule a field naming its criterion and level",
                     payload={"why": "A rule would then belong to one standard; as nodes, two "
                                     "standards can require the same rule for different uses, and "
                                     "the grouping is itself in the tree, checked like the rest."}),
                Node(id="alt-a-score", kind="alternative",
                     name="Answer with a score",
                     payload={"why": "A number hides which use is reached and what blocks the next; "
                                     "the levels reached and the reds are the grade."}),
            ],
        ),
        Node(
            id="certification-is-authored-beside-its-reader",
            kind="decision",
            name="certification@, the kinds criterion and level and the two rules that keep them well "
                 "formed, is authored in quern as quern.certification, beside quern.certify which reads "
                 "them, and published from there to the public registry. A package that holds standards "
                 "requires certification@ (its PackageRef, PACKAGE's name and version and digest) and "
                 "takes its kinds and rules from quern.certification; it neither copies nor redefines them",
            links={"rests_on": ["a-certificate-is-what-the-trees-standards-say"]},
            payload={
                "decided_on": "2026-11-16",
                "the_owner": "If it's generic, why insist on putting it in furniture design, when the issue "
                             "even asks for it in a generic package, and we discussed that too? (Earlier: "
                             "\"Native quern?\")",
                "why": "It names no domain and is read by quern's own code, so every adopter of certificates "
                       "needs it, and an adopter is a Python package installed from an index or from git. "
                       "Authored in the private ledger repo, an adopter could pin its published JSON but "
                       "install it from nowhere, so the first adopter carried a copy of it (xag/quern#71, "
                       "xag/furniture-design#2).",
            },
            children=[
                Node(id="alt-the-ledger-repo", kind="alternative",
                     name="Author it in the ledger repo beside ledger@, grounding@ and notebook@",
                     payload={"why": "That repo is private and installs nowhere: each adopter then "
                                     "carries a copy of the package."}),
                Node(id="alt-a-copy-in-each-adopter", kind="alternative",
                     name="Each adopter carries the published JSON in its own package",
                     payload={"why": "Done once, in furniture-design; the owner: \"utterly stupid\"."}),
                Node(id="alt-a-repo-of-its-own", kind="alternative",
                     name="A public repo of its own for the package",
                     payload={"why": "A second thing to install and pin beside quern, for two kinds only "
                                     "quern's code reads."}),
            ],
        ),
        Node(
            id="certification-travels-the-registry-like-grounding",
            kind="decision",
            name="certification@ is not authored in quern: like grounding@, it is authored outside quern "
                 "and published to the public registry (xag/quern-registry), from which a tree pins it by "
                 "digest. quern ships only the code that reads it (quern.certify)",
            links={"rests_on": ["a-certificate-is-what-the-trees-standards-say"],
                   "supersedes": ["certification-is-authored-beside-its-reader"]},
            payload={
                "decided_on": "2026-11-16",
                "the_owner": "when you say quern, you mean quern-registry? ... didn't you say it didn't "
                             "belong there? ... I'm talking about quern registry",
                "why": "The issue (xag/quern#71) asked for the package \"in the standard library, as "
                       "grounding@ is\", which is the public registry. Moving it into quern broke quern's "
                       "own rule that a plain import of quern brings in no package, for a reason found "
                       "after the move.",
            },
            children=[
                Node(id="alt-authored-in-quern", kind="alternative",
                     name="Author it in quern as quern.certification",
                     payload={"why": "Done in 0.1.7 and undone in 0.1.8; the owner meant the registry."}),
            ],
        ),
        Node(
            id="an-installed-package-requires-a-registry-package-by-its-pin",
            kind="decision",
            name="Python code that builds on a registry package gets it with quern.library.require(ref): by "
                 "its pin, digest included, from a cache (QUERN_CACHE, else ~/.cache/quern/library) when it "
                 "holds that content, else synced into it with the proof re-run, from the registry given, else "
                 "$QUERN_REGISTRY, else the public registry over HTTPS (RemoteLibrary). It never carries a "
                 "copy of the package. Text over HTTP enters through library.fetch_text, on the boundary",
            links={"rests_on": ["certification-travels-the-registry-like-grounding"]},
            payload={
                "decided_on": "2026-11-16",
                "the_owner": "\"quern gives an installed Python package no way to load a pinned package from "
                             "a registry.\" Fix this. And remove the copies, find a way, only keep it in "
                             "quern registry.",
                "why": "consume() serves a project checkout: it reads the checkout's quern.lock and syncs from "
                       "a registry directory into the checkout's .quern/library. A package installed from an "
                       "index or from git has neither, so the first one that needed certification@ carried a "
                       "copy of it, then quern did.",
            },
            children=[
                Node(id="alt-a-copy-in-the-package", kind="alternative",
                     name="The package carries the registry package's JSON",
                     payload={"why": "A copy of something the registry already holds; the owner: \"savage "
                                     "duplication\"."}),
                Node(id="alt-consume-from-the-installed-package", kind="alternative",
                     name="Ship a quern.lock and a .quern/library inside the installed package and consume() it",
                     payload={"why": "The synced library is a copy of the registry's content in the package."}),
            ],
        ),
        Node(
            id="a-collection-is-a-package-of-requires-proven-together",
            kind="decision",
            name="What people write on top of a published package reaches everyone as a collection: a "
                 "package of nothing but requires, its members by exact version and digest, all on one "
                 "version of the base, built by `quern collect` from a directory of candidates, each put "
                 "through the gate again against the base, then proven together in the order of their "
                 "names, a candidate that fails either step left out with why and one whose rules the base "
                 "carries with the same words left out as merged. The registry points at the newest version "
                 "(packages/<name>/latest.json); `quern follow` makes a lock move to it at `quern sync`, "
                 "still exact; `quern rebase` republishes a member on a new version of its base "
                 "(quern.collection)",
            links={"rests_on": ["an-installed-package-requires-a-registry-package-by-its-pin"]},
            payload={
                "decided_on": "2026-12-14",
                "the_owner": "the general question of capitalization on contributed packages ... How to "
                             "merge a package into another or publish both and have them work together "
                             "(xag/quern#77)",
                "why": "A package could extend another and prove itself against it, and nothing came after: "
                       "the contribution sat in its author's library, a consumer got only what it pinned, "
                       "and a new version of the base left every package written on the old one behind. One "
                       "adopter built all three answers in its own code, carried by its tickets; a second "
                       "asked the same question from the start. Only the carrier was the domain's. A "
                       "collection needs no new package type: the gate already admits a package that holds "
                       "only requires, and a pin of it pins the closure through the lock, the sync and the "
                       "proof as they are. Proving the members together is the part a single gate cannot "
                       "do: `effective` kept the first rule of a given name and dropped the others without "
                       "a word, so two contributors who picked one name were found by whoever noticed the "
                       "missing rule; here the clash, and an example of one member that another member's "
                       "rule refuses, are a reason in the log.",
                "not_yet": "Extending a node another package defines, the first point of #77, where a path "
                           "already defined is refused: a collection makes packages that add beside each "
                           "other work together; it does not let one complete another's node. Who may "
                           "contribute stays the domain's: `collect` reads a directory and an accepted list.",
            },
            children=[
                Node(id="alt-each-domain-builds-its-own", kind="alternative",
                     name="Leave gathering, re-proving and republishing to each adopter's code",
                     payload={"why": "Done once; only the choice of carrier was specific to the domain, "
                                     "and the second adopter would have written the rest again."}),
                Node(id="alt-a-collection-type-in-the-registry", kind="alternative",
                     name="A new artifact kind in the registry, an index listing members",
                     payload={"why": "A second thing to pin, sync and verify, beside a package that "
                                     "already says the same with its requires and travels every door."}),
                Node(id="alt-a-range-in-the-lock", kind="alternative",
                     name="Let the lock say `name@latest` or a version range",
                     payload={"why": "A lock that leaves a version open is not a lock: the pointer lives "
                                     "in the registry, and moving to it rewrites exact entries."}),
                Node(id="alt-keep-the-first-rule-of-a-name", kind="alternative",
                     name="Compose the members as `effective` did, the first rule of a name winning",
                     payload={"why": "The failing rule of the second contributor vanished and the run "
                                     "stayed green; the clash is what the log must say."}),
            ],
        ),
    ]
    return quern
