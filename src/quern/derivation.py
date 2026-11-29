"""A proof of a formula, verified without trusting whoever gives it: a derivation from equations that
sources state, each step checked as algebra, and the solver then held to what was derived.

The check needs sympy, which quern's `derivation` extra brings (`pip install 'quern[derivation]'`);
quern without it installs and imports as before, and asking for the check without it says what to install.

A derivation is data:

    {"formula": the solver it proves, "arguments": the names of the solver's numbers, in its order,
     "premises": [{"id", "from": where the equation it starts from is stated, a path as the caller names it}],
     "steps": [{"id", "claim": "left = right", "using": [{"equation": a premise's or an earlier step's
                id, "with": {symbol: expression}}]}],
     "domain": {argument: [from, to]}, "tolerance": how close the solver must be, relative (1e-6)}

In a package (`Package.derivations`) a premise also states its equation, `says`, since a package carries
no tree to find it in; the publish gate checks each derivation against the package's own module, and
so does every install, which re-runs the gate.

An equation is written in the rule language's arithmetic (+ - * /, numbers, names) with exp, log, sqrt
and pow. A step holds when the difference of its two sides is zero once each equation it uses is put
in: an equation used is first rewritten by its `with` (its symbols replaced), must then read
`symbol = expression`, and that symbol is replaced by the expression in the claim. A step that uses
nothing is an identity, or a definition when its left side is a name not used before (it names its
right side, and proves nothing by itself). The last step must rest on a premise, through the steps it
uses, and its right side must be an expression of the arguments alone: its left side says, in the
premises' symbols, what quantity that is, its right side is the formula derived, and the solver must
answer that formula at LIMITS["points"] points of the domain. Nothing here knows what any symbol means.

What this does not prove: that the equations a source states fit the case at hand, nor that an
equation as written here is what the source's words mean; that is the caller's to establish. Whether a
derivation makes a formula proven is the caller's standard to say.
"""

from __future__ import annotations

import re
from typing import Any, Callable

# What a derivation is held to: refused past them.
LIMITS = {"premises": 12, "steps": 40, "equation_characters": 400, "points": 200}
EXTRA = "pip install 'quern[derivation]'"
_FUNCTIONS = ("exp", "log", "sqrt", "pow")
_EQUALS = re.compile(r"(?<![<>=!])=(?!=)")


def _sympy():
    """sympy, or an ImportError that says which extra brings it."""
    try:
        import sympy
    except ImportError as e:
        raise ImportError(f"checking a derivation needs sympy, which quern's derivation extra brings: {EXTRA}") from e
    return sympy


def _sides(equation: str, where: str) -> tuple[str, str]:
    if not isinstance(equation, str) or len(equation) > LIMITS["equation_characters"]:
        raise ValueError(f"{where}: an equation is text of at most {LIMITS['equation_characters']} characters")
    parts = _EQUALS.split(equation)
    if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
        raise ValueError(f"{where}: {equation!r} is not one equation, left = right")
    return parts[0], parts[1]


def _expression(text: str, where: str, positive: set[str]):
    """`text` as a symbolic expression, parsed by the rule language's own parser: numbers exact, names as
    real symbols (positive when their domain is), + - * / and exp, log, sqrt, pow. Nothing is evaluated."""
    sympy = _sympy()
    from .expr import Binary, Call, Lit, Unary, Var, compile_expr

    def of(term):
        if isinstance(term, Lit) and isinstance(term.value, (int, float)) and not isinstance(term.value, bool):
            return sympy.Rational(str(term.value))
        if isinstance(term, Var):
            return sympy.Symbol(term.name, positive=True) if term.name in positive else sympy.Symbol(term.name, real=True)
        if isinstance(term, Unary) and term.op == "-":
            return -of(term.operand)
        if isinstance(term, Binary) and term.op in ("+", "-", "*", "/"):
            a, b = of(term.left), of(term.right)
            return a + b if term.op == "+" else a - b if term.op == "-" else a * b if term.op == "*" else a / b
        if isinstance(term, Call) and term.fn in _FUNCTIONS:
            args = [of(a) for a in term.args]
            if term.fn == "pow" and len(args) == 2:
                return args[0] ** args[1]
            if term.fn != "pow" and len(args) == 1:
                return {"exp": sympy.exp, "log": sympy.log, "sqrt": sympy.sqrt}[term.fn](args[0])
            raise ValueError(f"{where}: {term.fn} takes {'two numbers' if term.fn == 'pow' else 'one number'}")
        what = term.fn if isinstance(term, Call) else getattr(term, "op", None) or repr(getattr(term, "value", term))
        raise ValueError(f"{where}: {what} is not arithmetic a derivation is written in "
                         f"(+ - * /, numbers, names, {', '.join(_FUNCTIONS)})")
    try:
        return of(compile_expr(text.strip()).term)
    except ValueError as e:
        raise ValueError(str(e) if str(e).startswith(where) else f"{where}: {text.strip()!r} does not parse: {e}") from e


def shape(d, solvers: list[str]) -> dict:
    """A derivation as it is given, checked for its form and its size, not yet for its algebra: `solvers`
    are the names of the solvers it may prove. Needs no sympy."""
    keys = {"formula", "arguments", "premises", "steps", "domain", "tolerance"}
    if not isinstance(d, dict) or set(d) - keys or not {"formula", "arguments", "steps", "domain"} <= set(d):
        raise ValueError("a derivation is {formula, arguments, premises, steps, domain, tolerance}")
    name = d["formula"]
    if name not in solvers:
        raise ValueError(f"a derivation proves one of its package's solvers ({', '.join(solvers) or 'it has none'}), "
                         f"not {name!r}")
    args = d["arguments"]
    if not isinstance(args, list) or not all(isinstance(a, str) and a.isidentifier() for a in args):
        raise ValueError(f"{name}: arguments are the names of the solver's numbers, in its order")
    premises, steps = d.get("premises") or [], d["steps"]
    if not isinstance(premises, list) or len(premises) > LIMITS["premises"]:
        raise ValueError(f"{name}: a derivation has at most {LIMITS['premises']} premises")
    if not isinstance(steps, list) or not steps or len(steps) > LIMITS["steps"]:
        raise ValueError(f"{name}: a derivation has at least one step and at most {LIMITS['steps']}")
    for p in premises:
        if not isinstance(p, dict) or set(p) != {"id", "from"} or not all(isinstance(v, str) for v in p.values()):
            raise ValueError(f'{name}: a premise is {{"id", "from": where the equation it starts from is stated}}')
    for s in steps:
        if (not isinstance(s, dict) or set(s) - {"id", "claim", "using"} or not isinstance(s.get("id"), str)
                or not isinstance(s.get("claim"), str) or not isinstance(s.get("using") or [], list)):
            raise ValueError(f'{name}: a step is {{"id", "claim": "left = right", "using": [{{"equation": an id, '
                             '"with": {symbol: expression}}]}')
    domain = d["domain"]
    for a in args:
        r = domain.get(a) if isinstance(domain, dict) else None
        if (not isinstance(r, list) or len(r) != 2 or not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                                              for v in r) or r[0] > r[1]):
            raise ValueError(f"{name}: domain gives each argument its range, [from, to]; {a} has none")
    return {"formula": name, "arguments": args, "premises": premises, "steps": steps,
            "domain": {a: [float(domain[a][0]), float(domain[a][1])] for a in args},
            "tolerance": float(d.get("tolerance") or 1e-6)}


def check(d: dict, equations: dict[str, str], calc: Callable[..., float]) -> str:
    """Verify one derivation: `equations` are the equations sources state, by the path a premise names;
    `calc(*numbers)` is the solver. Returns a line saying what was verified; ValueError with the step that
    does not follow, or the point where the solver answers another number, and what to correct;
    ImportError naming the extra when sympy is not installed."""
    import math
    import random

    sympy = _sympy()

    name, args = d.get("formula", "the formula"), list(d["arguments"])
    positive = {a for a in args if d["domain"][a][0] > 0}

    def equation(text: str, where: str):
        left, right = _sides(text, where)
        return _expression(left, where, positive), _expression(right, where, positive)

    held: dict[str, tuple] = {}
    rests: dict[str, bool] = {}     # by equation, whether it rests on a premise
    for p in d.get("premises") or []:
        stated = equations.get(p["from"])
        if not stated:
            raise ValueError(f"{name}: premise {p['id']}: {p['from']} states no equation")
        held[p["id"]] = equation(stated, f"{name}: premise {p['id']}")
        rests[p["id"]] = True
    last = None
    named = set(args)       # the names in use so far: the arguments, and every symbol of an earlier step
    for s in d["steps"]:
        where = f"{name}: step {s['id']}"
        left, right = equation(s["claim"], where)
        if (not s.get("using") and left.is_Symbol and str(left) not in named
                and left not in right.free_symbols):
            # it gives a name to an expression: a definition, which claims nothing and rests on nothing
            held[s["id"]], rests[s["id"]], last = (left, right), False, (s["id"], left, right)
            named |= {str(x) for x in right.free_symbols} | {str(left)}
            continue
        named |= {str(x) for x in left.free_symbols | right.free_symbols}
        gap = left - right
        for used in s.get("using") or []:
            if not isinstance(used, dict) or used.get("equation") not in held:
                raise ValueError(f"{where}: it uses {used.get('equation') if isinstance(used, dict) else used!r}, which "
                                 f"is no premise and no earlier step ({', '.join(held) or 'none'})")
            a, b = held[used["equation"]]
            put = {sympy.Symbol(k, positive=True) if k in positive else sympy.Symbol(k, real=True):
                   _expression(str(v), f"{where}: with {k}", positive) for k, v in (used.get("with") or {}).items()}
            a, b = a.subs(put, simultaneous=True), b.subs(put, simultaneous=True)
            if not a.is_Symbol:
                raise ValueError(f"{where}: equation {used['equation']}, once its `with` is put in, must read "
                                 "symbol = expression to be used; rewrite it in a step of its own first")
            gap = gap.subs(a, b)
        left_over = sympy.simplify(gap)
        if left_over != 0 and gap.equals(0) is not True:
            raise ValueError(f"{where} does not follow: with the equations it uses put in, left - right comes to "
                             f"{left_over} and not to 0. Correct the claim, or name in `using` the equation it leans on")
        held[s["id"]] = (left, right)
        rests[s["id"]] = any(rests.get(u["equation"]) for u in s.get("using") or [])
        last = (s["id"], left, right)
    sid, left, right = last
    extra = sorted(str(x) for x in right.free_symbols if str(x) not in args)
    if extra:
        raise ValueError(f"{name}: the right side of the last step, {sid}, must be an expression of the arguments alone "
                         f"({', '.join(args)}); it still holds {', '.join(extra)}")
    if not rests[sid]:
        raise ValueError(f"{name}: the last step, {sid}, rests on no premise: it must use an equation a source states, "
                         "or a step that does")
    derived = sympy.lambdify([sympy.Symbol(a, positive=True) if a in positive else sympy.Symbol(a, real=True)
                              for a in args], right, "math")
    rng = random.Random(0)
    for _ in range(LIMITS["points"]):
        point = [rng.uniform(*d["domain"][a]) for a in args]
        at = ", ".join(f"{a}={v:.6g}" for a, v in zip(args, point))
        try:
            want = float(derived(*point))
        except Exception as e:  # noqa: BLE001 - outside where the formula is defined
            raise ValueError(f"{name}: the derived formula has no value at {at} ({e}): narrow the domain") from e
        got = float(calc(*point))
        if not math.isfinite(want) or abs(got - want) > float(d.get("tolerance") or 1e-6) * max(1.0, abs(want)):
            raise ValueError(f"{name}: at {at} the derivation gives {want!r} and the solver answers {got!r}: the "
                             "solver does not compute the formula derived. Correct the one that is wrong")
    return (f"{name}: derived in {len(d['steps'])} steps from {len(d.get('premises') or [])} equation(s); the solver "
            f"answers the derived formula at {LIMITS['points']} points of its domain")


def in_package(d: Any, calcs: dict[str, Callable[..., float]]) -> str:
    """Check one derivation a package carries: each premise states its equation (`says`) beside `from`,
    and `calcs` are the package's modules of the numeric ABI, by name, each called with numbers. The line
    `check` returns; ValueError as `check`, or for a premise that states no equation."""
    premises = d.get("premises") if isinstance(d, dict) else None
    equations, bare = {}, []
    for p in premises if isinstance(premises, list) else []:
        if not isinstance(p, dict) or not isinstance(p.get("says"), str) or not p["says"].strip():
            raise ValueError(f'{d.get("formula", "the formula")}: in a package a premise states its equation: '
                             '{"id", "from", "says": "left = right"}')
        equations[str(p.get("from"))] = p["says"]
        bare.append({k: v for k, v in p.items() if k != "says"})
    shaped = shape(d | {"premises": bare} if isinstance(premises, list) else d, sorted(calcs))
    return check(shaped, equations, calcs[shaped["formula"]])
