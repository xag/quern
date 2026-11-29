"""The numeric ABI: a module that exports `calc` takes numbers and answers a number.

A contract that is one calculation over numbers needs no memory, no JSON and no view of
the tree: the rule reads the tree and passes what it read. These hold that such a module
is run under the same fuel as any other, that a package's rule calling it is proven with
the module answering, and that a module written as text is the same module.
"""

import pytest

from quern.library import CounterExample, Library, Package
from quern.provenance import Quantity
from quern.solver import SolverDef, SolverError, is_calc, run_calc, wasm_of
from quern.tree import Demonstration, KindDef, Node, Rule

HYPOT = """(module (func (export "calc") (param f64 f64) (result f64)
  local.get 0 local.get 0 f64.mul local.get 1 local.get 1 f64.mul f64.add f64.sqrt))"""
FOREVER = '(module (func (export "calc") (result f64) (loop $l (br $l)) f64.const 0))'
NOT_A_NUMBER = '(module (func (export "calc") (result f64) f64.const 0 f64.const 0 f64.div))'


def test_a_module_written_as_text_answers_a_number():
    wasm = wasm_of(HYPOT)
    assert wasm[:4] == b"\0asm" and wasm_of(wasm) == wasm
    assert is_calc(wasm)
    assert run_calc(wasm, [3, 4]) == 5.0


def test_text_that_does_not_compile_is_refused():
    with pytest.raises(SolverError, match="does not compile|not WebAssembly text"):
        wasm_of("(module (func (export")


def test_calc_is_held_to_its_arguments_its_fuel_and_a_finite_answer():
    wasm = wasm_of(HYPOT)
    with pytest.raises(SolverError, match="takes 2 number"):
        run_calc(wasm, [3])
    with pytest.raises(SolverError, match="takes numbers"):
        run_calc(wasm, [3, "pieces/x"])
    with pytest.raises(SolverError, match="trapped"):
        run_calc(wasm_of(FOREVER), [], fuel=100_000)
    with pytest.raises(SolverError, match="not a finite number"):
        run_calc(wasm_of(NOT_A_NUMBER), [])


def _package(expr: str = "solve('brace/diagonal', width, height) <= limit") -> Package:
    def frame(id_: str, limit: float) -> Node:
        return Node(id=id_, kind="frame", params={
            "width": Quantity(value=3, unit="m"), "height": Quantity(value=4, unit="m"),
            "limit": Quantity(value=limit, unit="m")})
    return Package(
        name="bracing", version="1",
        vocabulary=[KindDef(kind="frame", description="a frame braced corner to corner")],
        rules=[Rule(name="a-brace-reaches", kind="frame", expr=expr)],
        solvers=[SolverDef(name="brace/diagonal", description="the diagonal of a width and a height")],
        examples=[frame("long-enough", 6)],
        counter_examples=[CounterExample(rule="a-brace-reaches", nodes=[frame("too-short", 4.5)],
                                         because="a brace shorter than the diagonal")],
        demonstrations=[Demonstration(contract="brace/diagonal", args=[3, 4], expect=5),
                        Demonstration(contract="brace/diagonal", args=[6, 8], expect=10)])


def test_a_rule_calling_the_packages_own_module_is_proven_with_it(tmp_path):
    log = Library(tmp_path).publish(_package(), {"brace/diagonal": wasm_of(HYPOT)})
    assert any("a-brace-reaches @ too-short" in line for line in log)
    assert any("contract 'brace/diagonal': 2 demonstration(s) hold" in line for line in log)


def test_a_module_that_does_not_answer_its_demonstration_is_refused(tmp_path):
    wrong = '(module (func (export "calc") (param f64 f64) (result f64) local.get 0 local.get 1 f64.add))'
    with pytest.raises(ValueError, match="fails on the package's own example|not refuted|fails its own"):
        Library(tmp_path).publish(_package(), {"brace/diagonal": wasm_of(wrong)})


def test_a_worked_case_printed_to_a_few_digits_is_demonstrated_within_its_tolerance(tmp_path):
    """A publication prints a diagonal as 5.83; the module answers 5.830951894845301. The demonstration says
    how close the printed value is, and a value stated bare must be the answer to its last digit: the refusal
    prints both in full, where it printed them rounded to the same digits."""
    from quern.tree import check_demonstrations
    from quern.library import _blob_runner
    from quern.solver import save_blob

    runner = _blob_runner({"brace/diagonal": SolverDef(name="brace/diagonal", blob=save_blob(tmp_path, wasm_of(HYPOT)))},
                          tmp_path)
    printed = Demonstration(contract="brace/diagonal", args=[3, 5], expect=5.83, tolerance=0.005)
    assert check_demonstrations([printed], None, runner) == []
    [bare] = check_demonstrations([Demonstration(contract="brace/diagonal", args=[3, 5], expect=5.83095)], None,
                                  runner)
    assert "expected 5.83095 to within 1e-09, answered 5.830951894845301" in bare
    assert "tolerance" not in Demonstration(contract="x", args=[], expect=1).model_dump_json(exclude_none=True)
