"""`reach_by(node, rel, ...)` and `keys(value)`: two things a rule could not say.

`reach` follows one link forwards and `backlinked` takes one step backwards, so a chain
that mixes links, or goes back along one of them, had no expression: a premise reaches the
conclusion of the argument that lists it only by going back along `premise` to the argument
and forward along `conclusion`. `reach_by` follows any of the links it names, to any depth,
a name written `^rel` from the target of a `rel` link to the node that holds it.

`keys` lists a mapping's keys, so a rule can range over the links or fields a record
actually holds rather than over the names a model defines.

The agreement with `reach` is stated over every graph of three nodes and one link, not on a
few drawn by hand, because it is the claim that lets a rule written with `reach` be
rewritten with `reach_by` without its verdict moving.
"""

import itertools

import pytest

from quern import (Quern, Rule, compile_expr, reach, reach_by, reach_by_current,
                   rule_env, run_rules, set_node)
from quern.cache import VerdictCache

# --- agreement with `reach` ---------------------------------------------------

THREE = ["a", "b", "c"]


def every_graph_of_three():
    """Each of the 2**9 ways the three nodes can hold `to` links, self-links included."""
    pairs = list(itertools.product(THREE, THREE))
    for held in itertools.product((False, True), repeat=len(pairs)):
        t = Quern()
        for n in THREE:
            set_node(t, n, {"kind": "n", "links": {
                "to": [b for (a, b), h in zip(pairs, held) if h and a == n]}})
        yield t


def test_reach_by_one_forward_link_is_reach_on_every_graph_of_three_nodes():
    """Order included, and the start left out exactly where `reach` leaves it out: also
    when a cycle comes back to it."""
    graphs = 0
    for t in every_graph_of_three():
        graphs += 1
        for n in THREE:
            assert reach_by(t, n, "to") == reach(t, n, "to")
    assert graphs == 512


# --- one argument: a premise, the argument that lists it, its conclusion -------

def argument() -> Quern:
    t = Quern()
    set_node(t, "s1", {"kind": "statement"})
    set_node(t, "s2", {"kind": "statement"})
    set_node(t, "s3", {"kind": "statement", "links": {"supports": ["s1"]}})
    set_node(t, "a1", {"kind": "argument",
                       "links": {"premise": ["s1"], "conclusion": ["s2"]}})
    return t


def test_a_name_written_with_a_caret_is_followed_backwards():
    t = argument()
    assert reach_by(t, "s1", "^premise") == ["a1"]
    assert reach_by(t, "s1", "^supports") == ["s3"]
    assert reach_by(t, "s1", "premise") == []


def test_a_chain_goes_back_to_the_argument_and_on_to_its_conclusion():
    t = argument()
    assert reach_by(t, "s1", "^premise", "conclusion") == ["a1", "s2"]
    assert reach_by(t, "s3", "supports", "^premise", "conclusion") == ["s1", "a1", "s2"]


def test_a_cycle_is_cut_and_the_start_left_out_as_reach_leaves_it():
    t = argument()
    set_node(t, "s2", {"kind": "statement", "links": {"supports": ["s1"]}})
    assert reach_by(t, "s1", "supports", "^premise", "conclusion") == ["a1", "s2"]
    # every node on the cycle reaches the others, and none of them itself
    assert reach_by(t, "s2", "supports", "^premise", "conclusion") == ["s1", "a1"]


def test_an_unknown_name_or_no_name_reaches_nothing():
    t = argument()
    assert reach_by(t, "s1", "nothing") == []
    assert reach_by(t, "s1", "^nothing") == []
    assert reach_by(t, "s1") == []
    assert reach_by(t, "no-such-node", "^premise", "conclusion") == []


def test_reach_by_current_takes_no_hop_to_a_superseded_node_either_way():
    """As `reach_current`: past a superseded node the relation no longer holds."""
    t = argument()
    set_node(t, "a2", {"kind": "argument", "links": {"supersedes": ["a1"]}})
    assert reach_by_current(t, "s1", "^premise", "conclusion") == []
    assert reach_by(t, "s1", "^premise", "conclusion") == ["a1", "s2"]
    set_node(t, "s1b", {"kind": "statement", "links": {"supersedes": ["s1"]}})
    assert reach_by_current(t, "s3", "supports") == []
    assert reach_by_current(t, "s1", "^supports") == ["s3"]


CIRCLE = ("not some(t, reach_by(self, 'supports', '^premise', 'conclusion'), "
          "some(u, reach_by(t, 'supports', '^premise', 'conclusion'), u == self))")


def test_a_statement_on_a_circle_of_supports_and_arguments_is_red_through_the_grammar():
    """The start is left out, so a node on a cycle is one that some node it reaches reaches
    back."""
    t = argument()
    t.rules = [Rule(name="no-circle", kind="statement", expr=CIRCLE)]
    assert all(r.ok for r in run_rules(t))
    set_node(t, "s2", {"kind": "statement", "links": {"supports": ["s1"]}})
    red = sorted(r.node for r in run_rules(t) if not r.ok)
    assert red == ["s1", "s2"]


def test_a_new_backward_link_moves_a_kept_verdict():
    """A backward hop is a backlink query, recorded as `backlinked`'s is, so a verdict the
    cache kept is judged again when another node starts to hold the link."""
    t, cache = argument(), VerdictCache(None)
    t.rules = [Rule(name="concludes", kind="statement",
                    expr="len(reach_by(self, '^premise', 'conclusion')) > 0")]
    first = {r.node: r.ok for r in run_rules(t, verdicts=cache)}
    assert first["s3"] is False
    set_node(t, "a2", {"kind": "argument",
                       "links": {"premise": ["s3"], "conclusion": ["s2"]}})
    second = {r.node: r.ok for r in run_rules(t, verdicts=cache)}
    assert second["s3"] is True


def test_reads_and_trace_treat_reach_by_as_they_treat_reach():
    expr = compile_expr("len(reach_by(self, 'supports', '^premise', 'conclusion')) > 0")
    assert expr.reads.functions == ("len", "reach_by")
    assert expr.reads.strings == ("supports", "^premise", "conclusion")
    value, reads = expr.trace(rule_env(argument()), {"self": "s3"})
    assert value is True
    assert [(r.call, r.args, r.value) for r in reads if r.call == "reach_by"] == [
        ("reach_by", ["s3", "supports", "^premise", "conclusion"], ["s1", "a1", "s2"])]


# --- keys ---------------------------------------------------------------------

def record() -> Quern:
    t = Quern()
    set_node(t, "r", {"kind": "record", "payload": {
        "links": {"supports": ["x"], "attacks": ["y"]}, "fields": {}, "name": "r"}})
    return t


@pytest.mark.parametrize("src, expected", [
    ("keys(payload(self, 'links'))", ["attacks", "supports"]),
    ("keys(payload(self, 'fields'))", []),
    ("keys(payload(self, 'name'))", []),
    ("keys(payload(self, 'absent', ''))", []),
    ("keys(payload(self, 'links.supports'))", []),
])
def test_keys_lists_a_mappings_keys_sorted_and_nothing_for_anything_else(src, expected):
    assert compile_expr(src).evaluate(rule_env(record()), {"self": "r"}) == expected


def test_a_rule_ranges_over_the_links_a_record_holds():
    t = record()
    t.rules = [Rule(name="known-links", kind="record",
                    expr="every(l, keys(payload(self, 'links')), l == 'supports')")]
    assert [r.ok for r in run_rules(t)] == [False]
