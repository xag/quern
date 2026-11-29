"""A proof of a formula, verified without trusting whoever gives it (quern.derivation): a derivation from
equations that sources state, each step checked as algebra, the solver then held to what was derived over a
stated range. A package may carry derivations, and the publish gate, which every install re-runs, checks them
against the package's own modules. The check needs the `derivation` extra (sympy); quern without it imports
as before and says what to install when the check is asked for.
"""

import math
import subprocess
import sys

import pytest

from quern import derivation
from quern.library import CounterExample, Library, Package
from quern.provenance import Quantity
from quern.solver import SolverDef, wasm_of
from quern.tree import Demonstration, KindDef, Node, Rule

HYPOT = """(module (func (export "calc") (param f64 f64) (result f64)
  local.get 0 local.get 0 f64.mul local.get 1 local.get 1 f64.mul f64.add f64.sqrt))"""


def proof(**changes) -> dict:
    """The diagonal of a frame, derived from Pythagoras' theorem as a source states it."""
    d = {"formula": "frame/diagonal", "arguments": ["width", "height"],
         "premises": [{"id": "pythagoras", "from": "sources/geometry/rectangle/diagonal"}],
         "steps": [{"id": "s1", "claim": "result = sqrt(width*width + height*height)",
                    "using": [{"equation": "pythagoras", "with": {"w": "width", "h": "height", "d": "result"}}]}],
         "domain": {"width": [100, 3000], "height": [100, 1000]}}
    return d | changes


STATED = {"sources/geometry/rectangle/diagonal": "d = sqrt(w*w + h*h)"}


def hypot(width, height):
    return math.sqrt(width * width + height * height)


def test_a_derivation_from_a_stated_equation_holds_the_solver_to_the_formula():
    said = derivation.check(derivation.shape(proof(), ["frame/diagonal"]), STATED, hypot)
    assert said.startswith("frame/diagonal: derived in 1 steps from 1 equation(s)")
    assert f"at {derivation.LIMITS['points']} points" in said


def test_a_wrong_derivation_is_refused_with_what_to_correct():
    wrong = {
        "a step that does not follow": (
            proof(steps=[{"id": "s1", "claim": "result = width + height",
                          "using": [{"equation": "pythagoras", "with": {"w": "width", "h": "height", "d": "result"}}]}]),
            "step s1 does not follow"),
        "an equation nothing states": (
            proof(premises=[{"id": "pythagoras", "from": "sources/geometry/rectangle/nothing"}]), "states no equation"),
        "a result that is not of the arguments alone": (
            proof(steps=proof()["steps"] + [{"id": "s2", "claim": "width + other = other + width", "using": []}]),
            "arguments alone"),
        "a function the checker does not know": (
            proof(steps=[{"id": "s1", "claim": "result = nodes(width)", "using": []}]), "nodes"),
    }
    for what, (given, why) in wrong.items():
        with pytest.raises(ValueError, match=why):
            derivation.check(derivation.shape(given, ["frame/diagonal"]), STATED, hypot)
    # the algebra holds, of a formula the solver does not compute: the source states another equation
    with pytest.raises(ValueError, match="the solver answers"):
        derivation.check(derivation.shape(proof(steps=[
            {"id": "s1", "claim": "result = width + height",
             "using": [{"equation": "pythagoras", "with": {"w": "width", "h": "height", "d": "result"}}]}]),
            ["frame/diagonal"]), {"sources/geometry/rectangle/diagonal": "d = w + h"}, hypot)


def test_a_derivation_is_held_to_its_form_and_its_size_before_any_algebra():
    refused = {
        "a solver it may not prove": (proof(formula="frame/area"), "one of its package's solvers"),
        "a range left out": (proof(domain={"width": [100, 3000]}), "height has none"),
        "more steps than a derivation has": (
            proof(steps=[{"id": f"s{i}", "claim": "width = width", "using": []}
                         for i in range(derivation.LIMITS["steps"] + 1)]), "at most"),
        "a premise of another shape": (proof(premises=[{"id": "p"}]), "a premise is"),
        "a key a derivation has not": (proof(proven=True), "a derivation is"),
    }
    for what, (given, why) in refused.items():
        with pytest.raises(ValueError, match=why):
            derivation.shape(given, ["frame/diagonal"])


def test_a_step_is_algebra_and_nothing_else():
    """Each claim is the difference of its two sides brought to zero once the equations it uses are put in:
    an identity needs none, and a step that leans on an equation must name it."""
    eqs = {"p": "y = exp(a*t/(t + b))"}
    ok = {"arguments": ["t1", "t2", "a", "b"], "premises": [{"id": "p", "from": "p"}],
          "steps": [{"id": "one", "claim": "y1 = exp(a*t1/(t1 + b))", "using": [{"equation": "p", "with": {"y": "y1", "t": "t1"}}]},
                    {"id": "two", "claim": "y2 = exp(a*t2/(t2 + b))", "using": [{"equation": "p", "with": {"y": "y2", "t": "t2"}}]},
                    {"id": "ratio", "claim": "y1/y2 = exp(a*(t1/(t1 + b) - t2/(t2 + b)))",
                     "using": [{"equation": "one"}, {"equation": "two"}]}],
          "domain": {"t1": [0, 30], "t2": [0, 30], "a": [17, 18], "b": [240, 245]}}
    said = derivation.check(ok, eqs, lambda t1, t2, a, b: math.exp(a * (t1 / (t1 + b) - t2 / (t2 + b))))
    assert "3 steps" in said
    # a last step that is true of anything proves nothing: it must rest on an equation a source states
    with pytest.raises(ValueError, match="rests on no premise"):
        derivation.check(ok | {"steps": [{"id": "idle", "claim": "t1 + t2 = t2 + t1", "using": []}]}, eqs, lambda *a: 0.0)
    with pytest.raises(ValueError, match="step ratio does not follow"):
        derivation.check(ok | {"steps": ok["steps"][:2] + [ok["steps"][2] | {"using": [{"equation": "one"}]}]}, eqs,
                         lambda *a: 0.0)


def test_a_step_may_name_a_quantity_and_a_formula_still_has_to_rest_on_a_source():
    """A step that gives a name to an expression (a symbol seen nowhere before, with nothing used) is a
    definition: a strip's power, its power per metre times its length. It proves nothing by itself: the last
    step still rests on a premise."""
    eqs = {"p": "power = current * voltage"}
    d = {"arguments": ["per_m", "length", "v"], "premises": [{"id": "law", "from": "p"}],
         "steps": [{"id": "total", "claim": "pw = per_m * length", "using": []},
                   {"id": "i", "claim": "current = pw / v",
                    "using": [{"equation": "law", "with": {"power": "pw", "voltage": "v"}}, {"equation": "total"}]}],
         "domain": {"per_m": [1, 30], "length": [0.1, 5], "v": [5, 24]}}
    with pytest.raises(ValueError, match="arguments alone"):      # the last step still names pw, no argument
        derivation.check(d, eqs, lambda per_m, length, v: per_m * length / v)
    d["steps"].append({"id": "solved", "claim": "current = per_m * length / v", "using": [{"equation": "i"}, {"equation": "total"}]})
    assert "3 steps" in derivation.check(d, eqs, lambda per_m, length, v: per_m * length / v)
    with pytest.raises(ValueError, match="rests on no premise"):
        derivation.check(d | {"steps": [{"id": "total", "claim": "pw = per_m * length", "using": []}]}, eqs, lambda *a: 0.0)
    with pytest.raises(ValueError, match="does not follow"):      # a name already in use is no definition
        derivation.check(d | {"steps": [d["steps"][0], {"id": "again", "claim": "pw = per_m + length", "using": []}]},
                         eqs, lambda *a: 0.0)


def _package(derivations) -> Package:
    def frame(id_: str, limit: float) -> Node:
        return Node(id=id_, kind="frame", params={
            "width": Quantity(value=300, unit="mm"), "height": Quantity(value=400, unit="mm"),
            "limit": Quantity(value=limit, unit="mm")})
    return Package(
        name="bracing", version="1",
        vocabulary=[KindDef(kind="frame", description="a frame braced corner to corner")],
        rules=[Rule(name="a-brace-reaches", kind="frame", expr="solve('frame/diagonal', width, height) <= limit")],
        solvers=[SolverDef(name="frame/diagonal", description="the diagonal of a width and a height")],
        examples=[frame("long-enough", 600)],
        counter_examples=[CounterExample(rule="a-brace-reaches", nodes=[frame("too-short", 450)],
                                         because="a brace shorter than the diagonal")],
        demonstrations=[Demonstration(contract="frame/diagonal", args=[300, 400], expect=500),
                        Demonstration(contract="frame/diagonal", args=[600, 800], expect=1000)],
        derivations=derivations)


def stated(d: dict, says: str = STATED["sources/geometry/rectangle/diagonal"]) -> dict:
    """The derivation as a package carries it: each premise states its equation."""
    return d | {"premises": [p | {"says": says} for p in d["premises"]]}


def test_a_package_carries_its_derivations_and_the_gate_checks_them_with_its_own_module(tmp_path):
    log = Library(tmp_path).publish(_package([stated(proof())]), {"frame/diagonal": wasm_of(HYPOT)})
    assert any(line.startswith("frame/diagonal: derived in 1 steps") for line in log), log


def test_the_gate_refuses_a_derivation_its_module_does_not_compute_or_that_states_no_equation(tmp_path):
    lib = Library(tmp_path)
    # the module answers its demonstrations' two cases only if it is the diagonal: hold the derivation to w + h
    with pytest.raises(ValueError, match="the solver answers"):
        lib.publish(_package([stated(proof(steps=[
            {"id": "s1", "claim": "result = width + height",
             "using": [{"equation": "pythagoras", "with": {"w": "width", "h": "height", "d": "result"}}]}]),
            says="d = w + h")]), {"frame/diagonal": wasm_of(HYPOT)})
    with pytest.raises(ValueError, match="a premise states its equation"):
        lib.publish(_package([proof()]), {"frame/diagonal": wasm_of(HYPOT)})
    with pytest.raises(ValueError, match="one of its package's solvers"):
        lib.publish(_package([stated(proof(formula="frame/area"))]), {"frame/diagonal": wasm_of(HYPOT)})
    assert lib.get("bracing", "1") is None


def test_a_package_without_derivations_keeps_its_digest():
    from quern.library import _canonical

    assert "derivations" not in _canonical(_package(None))


def test_without_the_extra_quern_imports_and_the_check_says_what_to_install(tmp_path):
    """sympy is the derivation extra's: with it hidden, quern and quern.derivation import, a package without
    derivations publishes, and a check asked for says which extra brings it."""
    script = f"""
import sys
sys.modules["sympy"] = None
import quern, quern.derivation, quern.library
try:
    quern.derivation.check({{"formula": "f", "arguments": ["x"], "steps": [{{"id": "s", "claim": "y = x"}}],
                            "domain": {{"x": [0, 1]}}}}, {{}}, lambda x: x)
except ImportError as e:
    print(e)
"""
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert "pip install 'quern[derivation]'" in out.stdout, out.stdout


def test_a_derivation_published_through_the_host_is_checked_by_the_gate(tmp_path):
    """tree_package publish passes derivations to the gate: an assistant in any app on quern gives one."""
    import asyncio
    import base64

    from quern import Quern
    from quern._mcp import call_tool, new_server
    from quern.host import register_tree_tools

    class WS:
        label = "assistant"
        quern = Quern(root=Node(id="root"))
        blob_dir = tmp_path
        library = Library(tmp_path)

        def effective(self):
            return self.quern

        def assert_editable(self, path):
            pass

        def save(self):
            pass

        def starter_vocabulary(self):
            return []

    mcp = new_server("derivations")
    register_tree_tools(mcp, lambda: WS())
    package = _package([stated(proof())]).model_dump(mode="json", exclude_none=True)
    package["solvers"] = [{"name": "frame/diagonal", "description": "the diagonal",
                           "wasm_b64": base64.b64encode(wasm_of(HYPOT)).decode()}]

    def publish(p):
        content, _ = asyncio.run(call_tool(mcp, "tree_package", {"publish": p}))
        return "".join(getattr(c, "text", "") for c in content)

    wrong = package | {"version": "2", "derivations": [stated(proof(steps=[
        {"id": "s1", "claim": "result = width + height",
         "using": [{"equation": "pythagoras", "with": {"w": "width", "h": "height", "d": "result"}}]}]),
        says="d = w + h")]}
    assert "the solver answers" in publish(wrong)
    said = publish(package)
    assert said.startswith("published bracing@1") and "frame/diagonal: derived in 1 steps" in said, said
