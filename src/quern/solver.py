"""Solvers as data: client-submitted code, run in a sandbox, answering in proposals.

A solver is a WebAssembly module stored as a content-addressed blob and described
by a `SolverDef` in the tree — name, prose contract, and the branch prefixes it is
allowed to read (its *capabilities*: no declaration, no access; never the whole
tree by right). The runtime grants it nothing but memory and fuel: no filesystem,
no network, no clock. It cannot mutate the tree — it returns *diagnostics* (free
text) and *proposals* (param values), each proposal stamped `derived` with the
solver's identity, and the caller decides what to apply with an ordinary tree_set.
The server never learns what the solver means; it meters it and files its output.

The blob store is medium-general: one content-addressed channel serves every
capability an artifact can carry — `wasm` (universal compute, the ABI below),
`web` (a self-contained HTML/JS bundle a host renders against a node slice, for
a human), `prose` (instructions for an agent working with the generic verbs).
The medium is data on the descriptor (`SolverDef.medium`); the store neither
knows nor cares. One rule is code, because it is the purity boundary: only
`wasm` output may enter the tree as `derived` — `web` and `prose` return
experience and guidance, never values. Whatever a user does in a web bundle
comes back through tree_set under the host's guard, stamped as user input.

ABI (deliberately tiny, any guest language can meet it):
    (export "memory")  a linear memory
    (export "alloc")   (func (param $len i32) (result i32)) — guest allocator
    (export "run")     (func (param $ptr i32) (param $len i32) (result i64))
The host writes the input JSON at alloc(len); `run` returns (ptr << 32) | len of
the output JSON in guest memory. Input: {"path", "slice", "params"}. Output:
{"diagnostics": [str], "proposals": [{"path", "param", "value", "note"?}]}.

A second, smaller ABI, for a contract that is one calculation over numbers:
    (export "calc")    (func (param f64)* (result f64))
The caller gives the numbers and gets the number back: a rule reads the tree with the
structural builtins and passes what it read, `solve('name', param(self, 'a'), 2.5)`,
so the module needs no memory, no JSON and no view of the tree at all. A module
exporting `calc` is run this way, whatever else it exports. It can be written by hand
in the WebAssembly text format (`wasm_of` takes either form).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

DEFAULT_FUEL = 500_000_000        # ~ a fraction of a second of pure compute
DEFAULT_MEMORY_MB = 64
MAX_WASM_BYTES = 8 * 2**20
MAX_OUTPUT_BYTES = 4 * 2**20


class SolverDef(BaseModel):
    """One artifact's descriptor — the content itself lives in the blob store, or,
    for a standard contract, in a first-class native implementation registered
    under the same name (`native=True`, no blob). `medium` names what the blob
    carries — 'wasm' is the only medium the core executes (and the only one whose
    output may enter the tree as `derived`); 'web' and 'prose' are served
    verbatim for hosts and agents to interpret."""

    name: str
    description: str = ""
    blob: str = ""  # sha256 of the content; empty for native contracts
    medium: str = "wasm"
    native: bool = False
    reads: list[str] = Field(default_factory=list)  # branch prefixes it may see
    params_doc: dict[str, str] = Field(default_factory=dict)
    fuel: int = DEFAULT_FUEL


ArtifactDef = SolverDef  # the descriptor generalized past compute; one store, one shape


class SolverError(ValueError):
    """Anything that stops a run: bad module, trap, fuel out, bad output."""


# --- content-addressed blob store ----------------------------------------------
#
# Medium-agnostic: the hash is the identity whatever the content. New blobs are
# stored bare (`{sha}`); `{sha}.wasm` is read too, so stores that predate the
# generalization keep serving without migration.

def _blob_path(blob_dir: Path, sha: str) -> Path | None:
    # legacy name first: stores that predate the generalization keep their exact
    # semantics, tamper-refusal on the .wasm copy included
    for name in (f"{sha}.wasm", sha):
        if (blob_dir / name).exists():
            return blob_dir / name
    return None


def save_blob(blob_dir: Path, data: bytes) -> str:
    if len(data) > MAX_WASM_BYTES:
        raise SolverError(f"artifact too large ({len(data)} bytes > {MAX_WASM_BYTES})")
    sha = hashlib.sha256(data).hexdigest()
    blob_dir.mkdir(parents=True, exist_ok=True)
    if _blob_path(blob_dir, sha) is None:
        (blob_dir / sha).write_bytes(data)
    return sha


def load_blob(blob_dir: Path, sha: str) -> bytes:
    path = _blob_path(blob_dir, sha)
    if path is None:
        raise SolverError(f"no blob {sha[:12]}… in the store")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != sha:
        raise SolverError(f"blob {sha[:12]}… fails its own hash — refusing to run it")
    return data


# --- capabilities ----------------------------------------------------------------

def path_allowed(reads: list[str], path: str) -> bool:
    """Segment-aware prefix check: 'foo' allows 'foo/bar', not 'foobar'."""
    want = [s for s in path.split("/") if s]
    for r in reads:
        have = [s for s in r.split("/") if s]
        if want[:len(have)] == have:
            return True
    return False


# --- the sandboxed run ------------------------------------------------------------

def run_solver(wasm: bytes, payload: dict[str, Any],
               fuel: int = DEFAULT_FUEL, memory_mb: int = DEFAULT_MEMORY_MB) -> dict[str, Any]:
    """Execute one solver call and validate its answer. Raises SolverError."""
    import wasmtime

    cfg = wasmtime.Config()
    cfg.consume_fuel = True
    engine = wasmtime.Engine(cfg)
    try:
        module = wasmtime.Module(engine, wasm)
    except Exception as e:
        raise SolverError(f"not a valid wasm module: {e}") from e

    store = wasmtime.Store(engine)
    store.set_limits(memory_size=memory_mb * 2**20)
    store.set_fuel(fuel)

    linker = wasmtime.Linker(engine)  # nothing linked in: no imports, no ambient world
    try:
        instance = linker.instantiate(store, module)
    except Exception as e:
        raise SolverError(f"instantiation failed (imports are not provided): {e}") from e

    exports = instance.exports(store)
    memory, alloc, run = exports.get("memory"), exports.get("alloc"), exports.get("run")
    if memory is None or alloc is None or run is None:
        raise SolverError("module must export 'memory', 'alloc' and 'run'")

    data = json.dumps(payload).encode("utf-8")
    try:
        ptr = alloc(store, len(data))
        memory.write(store, data, ptr)
        packed = run(store, ptr, len(data))
    except wasmtime.Trap as e:
        raise SolverError(f"solver trapped (out of fuel or faulted): {e}") from e

    out_ptr, out_len = (packed >> 32) & 0xFFFFFFFF, packed & 0xFFFFFFFF
    if out_len > MAX_OUTPUT_BYTES:
        raise SolverError(f"output too large ({out_len} bytes)")
    try:
        raw = bytes(memory.read(store, out_ptr, out_ptr + out_len))
        out = json.loads(raw.decode("utf-8"))
    except Exception as e:
        raise SolverError(f"output is not valid JSON: {e}") from e
    return _validate_output(out)


CALC = "calc"


def wasm_of(source: bytes | str) -> bytes:
    """A module's bytes from either form it is written in: the binary, or the text
    format (WAT), which is compiled. Raises SolverError on text that does not compile."""
    if isinstance(source, bytes) and source[:4] == b"\0asm":
        return source
    import wasmtime

    text = source.decode("utf-8") if isinstance(source, bytes) else source
    try:
        return bytes(wasmtime.wat2wasm(text))
    except Exception as e:
        raise SolverError(f"not WebAssembly text that compiles: {e}") from e


def _wasmtime():
    """The wasmtime runtime, or None inside a browser's Python (Pyodide), which has the
    browser's own WebAssembly and no wasmtime."""
    import sys

    if sys.platform == "emscripten":
        return None
    import wasmtime
    return wasmtime


def _browser_calc(wasm: bytes, numbers: list[float]) -> float:
    """`calc` run by the browser's WebAssembly, in a browser's Python: the same module and
    the same answer. A browser meters nothing, so there is no fuel here: the page that
    runs a module is the one that waits for it."""
    import math

    import js
    from pyodide.ffi import to_js

    try:
        instance = js.WebAssembly.Instance.new(js.WebAssembly.Module.new(to_js(wasm)))
        out = float(getattr(instance.exports, CALC)(*numbers))
    except Exception as e:  # noqa: BLE001 - the browser's reason is the answer
        raise SolverError(f"calc failed: {e}") from e
    if not math.isfinite(out):
        raise SolverError(f"calc answered {out}, which is not a finite number")
    return out


def is_calc(wasm: bytes) -> bool:
    """Whether a module answers by the numeric ABI: it exports a function `calc`."""
    wasmtime = _wasmtime()
    if wasmtime is None:
        import js
        from pyodide.ffi import to_js

        try:
            exports = js.WebAssembly.Module.exports(js.WebAssembly.Module.new(to_js(wasm)))
        except Exception as e:  # noqa: BLE001
            raise SolverError(f"not a valid wasm module: {e}") from e
        return any(e.name == CALC and e.kind == "function" for e in exports)

    try:
        module = wasmtime.Module(wasmtime.Engine(), wasm)
    except Exception as e:
        raise SolverError(f"not a valid wasm module: {e}") from e
    return any(e.name == CALC and isinstance(e.type, wasmtime.FuncType) for e in module.exports)


def run_calc(wasm: bytes, args: list[Any], fuel: int = DEFAULT_FUEL,
             memory_mb: int = DEFAULT_MEMORY_MB) -> float:
    """Call a module's `calc` with numbers and return the number it answers, under the
    same fuel and memory as `run_solver`. Raises SolverError: an argument that is not a
    number, a count of arguments the function does not take, a trap, or an answer that
    is not a finite number."""
    import math

    wasmtime = _wasmtime()
    numbers = []
    for a in args:
        if isinstance(a, bool) or not isinstance(a, (int, float)):
            raise SolverError(f"calc takes numbers; {a!r} is not one")
        numbers.append(float(a))
    if wasmtime is None:
        return _browser_calc(wasm, numbers)
    cfg = wasmtime.Config()
    cfg.consume_fuel = True
    engine = wasmtime.Engine(cfg)
    try:
        module = wasmtime.Module(engine, wasm)
    except Exception as e:
        raise SolverError(f"not a valid wasm module: {e}") from e
    store = wasmtime.Store(engine)
    store.set_limits(memory_size=memory_mb * 2**20)
    store.set_fuel(fuel)
    try:
        instance = wasmtime.Linker(engine).instantiate(store, module)
    except Exception as e:
        raise SolverError(f"instantiation failed (imports are not provided): {e}") from e
    calc = instance.exports(store).get(CALC)
    if not isinstance(calc, wasmtime.Func):
        raise SolverError("module must export a function 'calc'")
    kind = calc.type(store)
    if any(str(p) != "f64" for p in kind.params) or [str(r) for r in kind.results] != ["f64"]:
        raise SolverError("calc takes f64 numbers and answers one f64")
    if len(kind.params) != len(numbers):
        raise SolverError(f"calc takes {len(kind.params)} number(s); {len(numbers)} given")
    try:
        out = calc(store, *numbers)
    except wasmtime.Trap as e:
        raise SolverError(f"solver trapped (out of fuel or faulted): {e}") from e
    except Exception as e:
        raise SolverError(f"calc failed: {e}") from e
    if not math.isfinite(out):
        raise SolverError(f"calc answered {out}, which is not a finite number")
    return float(out)


def _validate_output(out: Any) -> dict[str, Any]:
    if not isinstance(out, dict):
        raise SolverError("output must be an object")
    diagnostics = out.get("diagnostics", [])
    proposals = out.get("proposals", [])
    if (not isinstance(diagnostics, list)
            or not all(isinstance(d, str) for d in diagnostics)):
        raise SolverError("diagnostics must be a list of strings")
    if not isinstance(proposals, list):
        raise SolverError("proposals must be a list")
    clean = []
    for p in proposals:
        if (not isinstance(p, dict) or not isinstance(p.get("path"), str)
                or not isinstance(p.get("param"), str)
                or not isinstance(p.get("value"), (int, float))):
            raise SolverError(f"bad proposal (need path/param/value): {p}")
        lineage = p.get("derived_from")
        if lineage is not None and (not isinstance(lineage, list) or
                                    not all(isinstance(d, str) for d in lineage)):
            raise SolverError(f"derived_from must be a list of node paths: {p}")
        clean.append({"path": p["path"], "param": p["param"],
                      "value": float(p["value"]),
                      **({"note": p["note"]} if isinstance(p.get("note"), str) else {}),
                      **({"derived_from": list(lineage)} if lineage else {})})
    return {"diagnostics": list(diagnostics), "proposals": clean}


def stamp(proposals: list[dict[str, Any]], solver_name: str, blob_sha: str,
          path: str) -> list[dict[str, Any]]:
    """Attach the ready-to-apply Quantity to each proposal: provenance 'derived'
    (never grounded — only as good as its inputs), source naming the exact code and
    slice that produced it, and `derived_from` carrying the lineage as machine-usable
    data — auditable, and invalidatable the day the inputs change. A solver that
    names the exact nodes a value was computed from (per-proposal `derived_from`)
    gets that finer lineage kept; one that says nothing gets the input slice."""
    src = f"solver {solver_name}@{blob_sha[:8]} on '{path}'"
    return [{**p, "quantity": {"value": p["value"], "provenance": "derived",
                               "grounded": False, "source": src,
                               "derived_from": p.get("derived_from") or [path],
                               **({"note": p["note"]} if "note" in p else {})}}
            for p in proposals]


def run_native(fn, tree, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Execute a native contract the way `run_solver` executes wasm: same output
    validation, so a native answering in {diagnostics, proposals} is
    indistinguishable from a module — and a scalar contract (the common rule
    predicate, `f(tree, path) -> float`) is wrapped as one diagnostic plus a
    `value`, so the same channel serves both shapes. Raises SolverError."""
    try:
        out = fn(tree, path, **(params or {}))
    except SolverError:
        raise
    except Exception as e:
        raise SolverError(f"native contract failed: {e}") from e
    if isinstance(out, dict):
        return _validate_output(out)
    if isinstance(out, (int, float, bool)):
        return {"diagnostics": [f"{path or '(root)'}: {float(out):g}"],
                "proposals": [], "value": float(out)}
    raise SolverError("native output must be {diagnostics, proposals} or a number")
