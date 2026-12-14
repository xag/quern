"""The channel's verbs: publish (authoring repo → registry), pin (registry →
lockfile) and sync (registry → local cache); and for what people write on top of a
published package, collect (candidates → a collection in the registry), follow (the
lockfile moves to a collection's newest version at the next sync) and rebase (a
contributed package republished on a new version of its base).

A registry is nothing but a published Library — a directory whose layout
`Library` already owns (`packages/<name>/<version>.json + blobs/`). Git moves
that directory around; this CLI never runs git, because git is transport, not
identity: identity is the content digest in the pin, and it is checked at every
door. The consumer's `quern.lock` records the flattened closure — name, version,
sha256 — and `sync` materializes exactly those bytes into a local Library, the
one the tempdir-publish pattern always expected to exist. Publication into any
library goes through `publish` and its proof gate, on the publisher's machine
AND again on the consumer's: a registry is trusted for transport, not for
validation.

Where the registry lives is a convention, not a mechanism: pass --registry or
set QUERN_REGISTRY; anyone can root another, and a fork is a directory copy.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# `library` is imported as a MODULE, and reached through it below, because the flight
# recorder wraps a boundary by setting the attribute on the module it was handed: a name
# bound here by `from .library import ...` would keep pointing at the unwrapped original,
# and its calls would silently never be recorded. Today's boundary sits one level deeper
# (read_text/write_text), so nothing imported here is wrapped — but the discipline is what
# keeps that true by accident rather than by luck the next time the boundary moves.
# `Library` may come by value: the recorder patches methods on the class object itself,
# which every reference already shares.
from . import library
from .library import Library, Package, lock_refs
from .library import sync as sync_libraries
from .tree import PackageRef

LOCK_DEFAULT = "quern.lock"
CACHE_DEFAULT = ".quern/library"
FLIGHT_DEFAULT = ".quern/flight"


def _registry(args: argparse.Namespace) -> Library:
    root = args.registry or os.environ.get("QUERN_REGISTRY")
    if not root:
        sys.exit("no registry: pass --registry DIR or set QUERN_REGISTRY")
    root = Path(root)
    if not root.exists():
        sys.exit(f"registry '{root}' does not exist")
    return Library(root)


def _load_package(spec: str) -> Package:
    """A package to publish: a serialized artifact (`pkg.json`), or the object an
    authoring module builds (`path/to/semantics.py:PACKAGE`, `mymod:PACKAGE`)."""
    if spec.endswith(".json"):
        return Package.model_validate_json(Path(spec).read_text(encoding="utf-8"))
    if ":" not in spec:
        sys.exit(f"'{spec}' is neither a .json artifact nor a module:ATTR spec")
    modpart, attr = spec.rsplit(":", 1)
    if modpart.endswith(".py"):
        import importlib.util
        mspec = importlib.util.spec_from_file_location("_quern_authoring", modpart)
        if mspec is None or mspec.loader is None:
            sys.exit(f"cannot load '{modpart}'")
        mod = importlib.util.module_from_spec(mspec)
        mspec.loader.exec_module(mod)
    else:
        import importlib
        mod = importlib.import_module(modpart)
    pkg = getattr(mod, attr, None)
    if not isinstance(pkg, Package):
        sys.exit(f"'{spec}' is not a quern.library.Package")
    return pkg


def _cmd_publish(args: argparse.Namespace) -> None:
    lib = _registry(args)
    pkg = _load_package(args.package)
    blobs: dict[str, bytes] = {}
    for pair in args.blob or []:
        if "=" not in pair:
            sys.exit(f"--blob takes name=file, got '{pair}'")
        name, file = pair.split("=", 1)
        blobs[name] = Path(file).read_bytes()
    try:
        proof = lib.publish(pkg, blobs)
    except Exception as e:
        sys.exit(f"not published: {e}")
    print(f"published {pkg.name}@{pkg.version}")
    for line in proof:
        print(f"  {line}")


def _cmd_pin(args: argparse.Namespace) -> None:
    lib = _registry(args)
    lock = Path(args.lock)
    pins = {r.name: r for r in library.read_lock(lock)}
    for spec in args.packages:
        if "@" not in spec:
            sys.exit(f"pin takes name@version, got '{spec}'")
        name, version = spec.rsplit("@", 1)
        pins[name] = PackageRef(name=name, version=version)
    try:  # re-lock the whole set: the closure is flattened, every entry hashed
        refs = lock_refs(lib, list(pins.values()))
    except ValueError as e:
        sys.exit(f"not pinned: {e}")
    library.write_lock(lock, refs, follow=library.read_follow(lock))
    for r in refs:
        print(f"{r.name}@{r.version} sha256:{r.sha256}")
    print(f"locked {len(refs)} package(s) in {lock}")


def _cmd_sync(args: argparse.Namespace) -> None:
    lib = _registry(args)
    lock = Path(args.lock)
    if library.read_follow(lock):
        from .collection import move_followed
        try:
            for line in move_followed(lib, lock):
                print(f"  followed {line}")
        except Exception as e:
            sys.exit(f"not synced: {e}")
    refs = library.read_lock(lock)
    if not refs:
        sys.exit(f"nothing to sync: {lock} is missing or empty — pin something first")
    dest = Library(Path(args.dest))
    try:
        log = sync_libraries(lib, dest, refs)
    except Exception as e:
        sys.exit(f"not synced: {e}")
    for line in log:
        print(f"  {line}")
    print(f"{len(log)} package(s) in {dest.root}")


def _name_at_version(spec: str, what: str) -> tuple[str, str]:
    if "@" not in spec:
        sys.exit(f"{what} takes name@version, got '{spec}'")
    name, version = spec.rsplit("@", 1)
    return name, version


def _cmd_collect(args: argparse.Namespace) -> None:
    from .collection import collect
    lib = _registry(args)
    name, version = _name_at_version(args.base, "--base")
    try:
        log = collect(lib, args.name, PackageRef(name=name, version=version),
                      Path(args.candidates), accepted=args.accept, version=args.version,
                      publisher=args.publisher or "", on=[Path(d) for d in args.on or []])
    except Exception as e:
        sys.exit(f"not collected: {e}")
    for line in log:
        print(f"  {line}")


def _cmd_follow(args: argparse.Namespace) -> None:
    from .collection import follow
    names = follow(Path(args.lock), args.name)
    print(f"{Path(args.lock)} follows {', '.join(names)}: `quern sync` moves it to the newest")


def _cmd_rebase(args: argparse.Namespace) -> None:
    from .collection import rebase
    lib = _registry(args)
    name, version = _name_at_version(args.package, "rebase")
    onto, onto_version = _name_at_version(args.onto, "--onto")
    try:
        log = rebase(lib, name, version, PackageRef(name=onto, version=onto_version),
                     new_version=args.version)
    except Exception as e:
        sys.exit(f"not rebased: {e}")
    for line in log:
        print(f"  {line}")


def _cmd_navigate(args: argparse.Namespace) -> None:
    from .navigate import serve
    serve(args.project, module=args.module, port=args.port,
          open_browser=not args.no_browser)


def _cmd_serve(args: argparse.Namespace) -> None:
    try:
        from .serve import serve
    except ImportError as e:
        sys.exit(f"the server needs the host extra - install quern[host] "
                 f"(the MCP SDK is missing: {e})")
    serve(args.dir, transport=args.transport, host=args.host, port=args.port)


def _cmd_brief(args: argparse.Namespace) -> None:
    from pathlib import Path

    from . import verdicts
    from .brief import brief
    from .navigate import load_build, project_label
    root = Path(args.project).resolve()
    tree = load_build(root, args.module)()
    # The reds the project's check recorded (quern.verdicts), unless asked to run every
    # rule: running them is the slow part of a brief, and the check runs them anyway.
    kept = None if args.fresh else verdicts.load(tree, root / args.verdicts)
    if kept is None and not args.fresh and args.verdicts == verdicts.DEFAULT_DIR:
        kept = verdicts.load(tree, root / "ledger")   # where a check recorded them before
    text = f"{project_label(root)} - ledger brief\n" + brief(
        tree, all=args.all, fat=args.fat, under=args.under, verdicts=kept)
    if args.write:
        Path(args.write).write_text(text + "\n", encoding="utf-8")
        print(f"brief written to {args.write}")
        return
    print(text)


def _cmd_check(args: argparse.Namespace) -> int:
    from pathlib import Path

    from .check import check
    from .navigate import load_build, project_label
    root = Path(args.project).resolve()
    return check(root, load_build(root, args.module), rev=args.rev, roll=args.roll,
                 cache_dir=args.verdicts, fresh=args.fresh,
                 title=f"{project_label(root)} - ledger brief")


def _cmd_get(args: argparse.Namespace) -> None:
    from pathlib import Path

    from .lookup import get
    from .navigate import load_build
    tree = load_build(Path(args.project).resolve(), args.module)()
    print(get(tree, args.entry))


def _cmd_find(args: argparse.Namespace) -> None:
    from pathlib import Path

    from .lookup import find
    from .navigate import load_build
    tree = load_build(Path(args.project).resolve(), args.module)()
    print(find(tree, args.words, superseded=args.all, limit=args.limit))


def _cmd_estate(args: argparse.Namespace) -> int:
    from pathlib import Path

    from . import estate
    root = Path(args.directory).resolve()
    readings = estate.survey(root, timeout=args.timeout)
    print(estate.as_json(readings) if args.json else estate.render(readings))
    # a project whose ledger did not answer is not a project with nothing owed, and a caller
    # that only reads the exit code has to be told the difference
    return 1 if any(not r.ok for r in readings) else 0


def _cmd_owed(args: argparse.Namespace) -> None:
    from pathlib import Path

    from .navigate import load_target, project_label
    from .owed import floor, report
    root = Path(args.project).resolve()
    target = load_target(root, args.module)
    # a build() callable yields a tree; --module may also name a Package —
    # both carry .vocabulary and .rules, which is all the matrix reads
    obj = target() if callable(target) else target
    vocab, rules = list(obj.vocabulary or []), list(obj.rules or [])
    if args.emit:
        import json
        gen, refuters = floor(vocab, rules)
        print(json.dumps({
            "rules": [r.model_dump(exclude_none=True) for r in gen],
            "counter_examples": [
                {"rule": name, "node": n.model_dump(exclude_defaults=True)}
                for name, n in refuters],
        }, indent=1, ensure_ascii=False))
        return
    print(f"{project_label(root)} - implied predicates, computed from the "
          "vocabulary")
    print(report(vocab, rules))


def _utf8_streams() -> None:
    """The help text, the briefs and the proof lines all carry en-dashes and
    arrows; Windows consoles default to cp1252, which cannot encode them, so
    `quern --help` died inside argparse before it could print a word. Encode
    UTF-8 and replace what the terminal cannot render: a mojibake arrow still
    tells the reader what the command does, a UnicodeEncodeError does not."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


_armed = False


def _record() -> None:
    """Arm the flight recorder over this invocation: one tape per CLI run, the command as
    the call, under `.quern/flight`.

    `install` wraps every public function this module defines — `run`, which is the one that
    matters, and `main`, which is merely along for the ride. Arming is guarded because a
    process may call `main` many times (the test suite does), and re-patching an already
    patched boundary each time would stack wrappers on wrappers; the recorder is explicit
    that idempotence is the caller's business, so this is the caller minding it.

    On by default, because a recorder that must be remembered is a recorder that is off on
    the run that mattered. `QUERN_FLIGHT=0` opts out for anyone who wants a CLI that writes
    nothing but what it was asked to write."""
    global _armed
    if _armed or os.environ.get("QUERN_FLIGHT", "1").lower() in ("0", "off", "false", "no"):
        return
    _armed = True
    try:
        from flight_recorder import install

        from .boundary import boundary
        install(boundary(), sys.modules[__name__], directory=FLIGHT_DEFAULT)
    except Exception:
        # Never let instrumentation break the tool it instruments. A missing or broken
        # recorder costs a tape; it must not cost the user their `quern sync`.
        pass


def run(argv: list[str]) -> None:
    """The whole command, taking the ARGV and nothing else — which is what makes the tape
    worth having.

    The obvious shape was to record the `_cmd_*` verbs, and it does not work: each takes an
    `argparse.Namespace`, an object the tape can only hold as `{"__opaque__": "Namespace(…)"}`
    and can only replay as that repr STRING. The recording would look healthy and reproduce
    nothing. A list of strings, by contrast, the tape holds exactly — so `run` is the seam,
    parsing happens INSIDE the replayed code where it belongs, and the recorded call is
    literally the command the user typed."""
    parser = argparse.ArgumentParser(
        prog="quern",
        description="packages travel as data: publish, pin, sync, collect, follow, rebase; "
                    "navigate a ledger; serve a tree")
    parser.add_argument("--registry", help="registry directory (or $QUERN_REGISTRY)")
    parser.add_argument("--natives", action="append", metavar="MODULE",
                        help="module to import for its register_native side "
                             "effects (repeatable) — native contracts are host "
                             "code and travel as Python, never in the artifact; "
                             "the proof gate needs them in-process to re-run")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("publish", help="authoring repo → registry, proof-gated")
    p.add_argument("package", help="pkg.json, path/to/module.py:ATTR, or module:ATTR")
    p.add_argument("--blob", action="append", metavar="NAME=FILE",
                   help="solver blob to store content-addressed (repeatable)")
    p.set_defaults(func=_cmd_publish)

    p = sub.add_parser("pin", help="record name@version + digest in the lockfile")
    p.add_argument("packages", nargs="+", metavar="name@version")
    p.add_argument("--lock", default=LOCK_DEFAULT)
    p.set_defaults(func=_cmd_pin)

    p = sub.add_parser("sync", help="materialize the lockfile into a local library")
    p.add_argument("--lock", default=LOCK_DEFAULT)
    p.add_argument("--dest", default=CACHE_DEFAULT)
    p.set_defaults(func=_cmd_sync)

    p = sub.add_parser("collect", help="build the next version of a collection, everything "
                                       "proven on a base, from a directory of candidate "
                                       "packages, and point the registry's latest at it")
    p.add_argument("name", help="the collection's name")
    p.add_argument("candidates", help="directory of candidate packages, one .json each")
    p.add_argument("--base", required=True, metavar="name@version",
                   help="the base every member must require, at this version")
    p.add_argument("--accept", action="append", metavar="NAME",
                   help="a candidate name a person accepted (repeatable); with any given, "
                        "candidates of other names are left out")
    p.add_argument("--version", help="the collection's version (default: the next after latest)")
    p.add_argument("--publisher", help="recorded on the collection")
    p.add_argument("--on", action="append", metavar="DIR",
                   help="a directory of the domain's trees (*.json Quern, *.db store) over which "
                        "the members that say one thing twice are looked for (repeatable)")
    p.set_defaults(func=_cmd_collect)

    p = sub.add_parser("follow", help="record in the lockfile that `quern sync` moves it to "
                                      "the newest version of a collection")
    p.add_argument("name", help="the collection's name")
    p.add_argument("--lock", default=LOCK_DEFAULT)
    p.set_defaults(func=_cmd_follow)

    p = sub.add_parser("rebase", help="republish a package on a new version of its base, "
                                      "through the gate")
    p.add_argument("package", metavar="name@version", help="the published package to move")
    p.add_argument("--onto", required=True, metavar="name@version", help="the base's new version")
    p.add_argument("--version", help="the republished version (default: the next after the "
                                     "package's)")
    p.set_defaults(func=_cmd_rebase)

    p = sub.add_parser("estate", help="every ledger under a directory: what is owed and "
                                      "what is red, across the fleet")
    p.add_argument("directory", nargs="?", default="..",
                   help="directory holding the projects (default: the parent of this one)")
    p.add_argument("--json", action="store_true")
    p.add_argument("--timeout", type=float, default=300.0,
                   help="seconds to allow one project's brief (default: 300)")
    p.set_defaults(func=_cmd_estate)

    p = sub.add_parser("brief", help="one line per current ledger entry - the working "
                                     "set, not the archaeology")
    p.add_argument("project", nargs="?", default=".",
                   help="project root holding ledger/tree.py (default: current dir)")
    p.add_argument("--module", metavar="PATH[:ATTR]",
                   help="override the build entry (default: <project>/ledger/tree.py:build)")
    p.add_argument("--all", action="store_true",
                   help="include superseded entries instead of counting them away")
    p.add_argument("--fat", action="store_true",
                   help="sort by said_words, heaviest first - the curation view")
    p.add_argument("--under", default="", metavar="PATH",
                   help="brief one branch: the entries beneath this path")
    p.add_argument("--fresh", action="store_true",
                   help="run every rule for the reds, instead of reading the ones the "
                        "project's check recorded")
    p.add_argument("--verdicts", default=".quern/check", metavar="DIR",
                   help="where the check recorded its verdicts, under the project "
                        "(default: .quern/check, else ledger)")
    p.add_argument("--write", metavar="FILE", help="write the brief to FILE instead of printing it")
    p.set_defaults(func=_cmd_brief)

    p = sub.add_parser("check", help="run a project's ledger: the rules, the roll, and "
                                     "exit 1 on anything unaccounted for")
    p.add_argument("project", nargs="?", default=".",
                   help="project root holding ledger/tree.py (default: current dir)")
    p.add_argument("--module", metavar="PATH[:ATTR]",
                   help="override the build entry (default: <project>/ledger/tree.py:build)")
    p.add_argument("--rev", default=None,
                   help="the revision whose committed roll the tree is compared with "
                        "(default: $LEDGER_ROLL_REV, else HEAD; CI names its base)")
    p.add_argument("--roll", default="ledger/roll.json",
                   help="the roll's path under the project (default: ledger/roll.json)")
    p.add_argument("--verdicts", default=".quern/check", metavar="DIR",
                   help="where the natives' kept answers, the verdicts and the brief are "
                        "written, under the project (default: .quern/check)")
    p.add_argument("--fresh", action="store_true",
                   help="run every native, keeping no answer from an earlier run")
    p.set_defaults(func=_cmd_check)

    p = sub.add_parser("get", help="one entry in full, by its path or its id")
    p.add_argument("entry", help="the entry's path, or its id alone")
    p.add_argument("project", nargs="?", default=".",
                   help="project root holding ledger/tree.py (default: current dir)")
    p.add_argument("--module", metavar="PATH[:ATTR]",
                   help="override the build entry (default: <project>/ledger/tree.py:build)")
    p.set_defaults(func=_cmd_get)

    p = sub.add_parser("find", help="the entries whose path, name or payload carry every word")
    p.add_argument("words", nargs="+")
    p.add_argument("--project", default=".",
                   help="project root holding ledger/tree.py (default: current dir)")
    p.add_argument("--module", metavar="PATH[:ATTR]",
                   help="override the build entry (default: <project>/ledger/tree.py:build)")
    p.add_argument("--all", action="store_true", help="include superseded entries")
    p.add_argument("--limit", type=int, default=40, help="most lines to print (default: 40)")
    p.set_defaults(func=_cmd_find)

    p = sub.add_parser("owed", help="the expected-predicate matrix: what the "
                                    "vocabulary implies, and which cells no rule "
                                    "covers")
    p.add_argument("project", nargs="?", default=".",
                   help="project root holding ledger/tree.py (default: current dir)")
    p.add_argument("--module", metavar="PATH[:ATTR]",
                   help="override the build entry; ATTR may be a build() or a "
                        "Package (default: <project>/ledger/tree.py:build)")
    p.add_argument("--emit", action="store_true",
                   help="emit the generated floor for every owed cell, as JSON "
                        "rule data with the refuting node each rule must reject "
                        "— presence and resolution only; sharpening stays the "
                        "domain's")
    p.set_defaults(func=_cmd_owed)

    p = sub.add_parser("navigate", help="serve a project's ledger in the read-only navigator")
    p.add_argument("project", nargs="?", default=".",
                   help="project root holding ledger/tree.py (default: current dir)")
    p.add_argument("--module", metavar="PATH[:ATTR]",
                   help="override the build entry (default: <project>/ledger/tree.py:build)")
    p.add_argument("--port", type=int, default=8765, help="localhost port (default: 8765)")
    p.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    p.set_defaults(func=_cmd_navigate)

    p = sub.add_parser("serve", help="an MCP server exposing the tree_* tools over one "
                                     "directory (tree.json + library/), editable")
    p.add_argument("dir", nargs="?", default=".quern",
                   help="directory holding tree.json and library/ (default: .quern; "
                        "created if missing)")
    p.add_argument("--transport", choices=["stdio", "streamable-http", "sse"],
                   default="stdio", help="MCP transport (default: stdio)")
    p.add_argument("--host", default="127.0.0.1", help="bind address for the HTTP "
                                                        "transports (default: 127.0.0.1)")
    p.add_argument("--port", type=int, default=8000, help="port for the HTTP transports "
                                                          "(default: 8000)")
    p.set_defaults(func=_cmd_serve)

    args = parser.parse_args(argv)
    import importlib
    for module in args.natives or []:
        importlib.import_module(module)
    # a command that returns a code means it; the rest return None and exit 0 as before
    code = args.func(args)
    if code:
        raise SystemExit(code)


def main(argv: list[str] | None = None) -> None:
    """The process entry: set the streams up, arm the recorder, then hand the argv to `run`.

    Nothing here is recorded — it IS the recording apparatus, and a tape of the code that
    starts the tape would be a curiosity rather than evidence."""
    _utf8_streams()
    _record()
    run(sys.argv[1:] if argv is None else list(argv))


if __name__ == "__main__":
    main()
