"""quern.app_host — the semantic navigator: registration, dispatch, HTML."""

import anyio

from quern import Quern, KindDef, Node, Rule, design_target
from quern.app_host import (APP_MIME, APP_URI, _bridge_tools, _dispatch, app_html,
                            register_app)
from quern.library import Library


class WS:
    label = "test-ws"

    def __init__(self, tmp):
        self._quern = Quern(
            vocabulary=[KindDef(kind="thing", description="a thing means this")],
            rules=[Rule(name="x-positive", kind="thing",
                        expr="param(self, 'x') > 0")],
            root=Node(id="root", children=[
                Node(id="a", kind="thing", name="Alpha",
                     params={"x": design_target(1, unit="")},
                     children=[Node(id="b", kind="thing", name="Beta",
                                    params={"x": design_target(2, unit="")})]),
            ]),
        )
        self._dir = tmp
        self.saved = 0

    @property
    def quern(self):
        return self._quern

    def effective(self):
        return self._quern

    def assert_editable(self, path):
        pass

    def save(self):
        self.saved += 1

    @property
    def blob_dir(self):
        return self._dir

    @property
    def library(self):
        return Library(self._dir)

    def starter_vocabulary(self):
        return []


def test_html_ships_and_drives_the_generic_verbs():
    html = app_html()
    # Reads go through the generic read verbs; every WRITE goes through the commit
    # gate — the app deliberately never calls bare tree_set/tree_delete, so a write
    # cannot change the committed red set silently.
    for verb in ("tree_app", "tree_get", "tree_find", "tree_check",
                 "tree_commit", "callServerTool", "/rpc"):
        assert verb in html
    for bare in ('call("tree_set"', 'call("tree_delete"'):
        assert bare not in html, "a write slipped past the commit gate"


def test_register_app_wires_tool_meta_and_resource(tmp_path):
    from quern._mcp import new_server

    mcp = new_server("t")
    ws = WS(tmp_path)
    register_app(mcp, lambda: ws)

    tools = anyio.run(mcp.list_tools)
    tool = next(t for t in tools if t.name == "tree_app")
    assert tool.meta["ui"]["resourceUri"] == APP_URI

    resources_ = anyio.run(mcp.list_resources)
    res = next(r for r in resources_ if str(r.uri) == APP_URI)
    # The wire name: 2.x spells the attribute mime_type, 1.x mimeType.
    assert res.model_dump(by_alias=True)["mimeType"] == APP_MIME


def test_dispatch_covers_the_app_surface(tmp_path):
    ws = WS(tmp_path)
    mcp = _bridge_tools(lambda: ws)

    root = _dispatch(mcp, "tree_app", {})["structuredContent"]
    assert root["label"] == "test-ws"
    assert root["semantics"]["kinds"]["thing"]["description"]

    got = _dispatch(mcp, "tree_get", {"path": "a", "depth": 1})["structuredContent"]
    assert got["name"] == "Alpha"
    # one level: the children by id, kind and name, to open each by its path
    level = _dispatch(mcp, "tree_get", {"path": "a", "depth": 0})["structuredContent"]
    assert [c["id"] for c in level["children"]] == ["b"]
    assert all(set(c) <= {"id", "kind", "name"} for c in level["children"])

    hits = _dispatch(mcp, "tree_find", {"query": "beta"})["structuredContent"]
    assert [h["path"] for h in hits["matches"]] == ["a/b"]

    _dispatch(mcp, "tree_set", {"path": "a", "node": {"name": "Alpha2"}})
    assert ws.saved == 1
    assert ws.quern.get("a").name == "Alpha2"

    check = _dispatch(mcp, "tree_check", {})["content"][0]["text"]
    assert "PASS x-positive @ a" in check

    _dispatch(mcp, "tree_delete", {"path": "a/b"})
    assert ws.quern.get("a/b") is None

    bad = _dispatch(mcp, "tree_get", {"path": "nope"})["structuredContent"]
    assert "error" in bad


def test_the_bridge_serves_every_tool_the_model_can_call(tmp_path):
    """The regression the collapse exists to make impossible.

    The dev bridge used to re-implement the verbs by hand, so a tool added to the host
    was simply missing over HTTP — `tree_solver` was, and the navigator's own panel hit
    "unknown tool" while the same call worked for the model. Now the bridge IS the tool
    surface, and this asserts the two can no longer disagree about what exists."""
    ws = WS(tmp_path)
    mcp = _bridge_tools(lambda: ws)
    names = [t.name for t in anyio.run(mcp.list_tools)]

    assert "tree_app" in names  # the app's own entry tool, registered alongside
    for expected in ("tree_get", "tree_find", "tree_set", "tree_delete", "tree_check",
                     "tree_brief", "tree_layout", "tree_solver", "tree_solve", "tree_vocabulary",
                     "tree_rule", "tree_commit", "tree_package", "tree_roll"):
        assert expected in names, f"{expected} is callable by the model and not by the UI"

    # And each is genuinely reachable through the bridge, not merely listed.
    for name in ("tree_brief", "tree_solver"):
        out = _dispatch(mcp, name, {})
        assert "error" not in out.get("structuredContent", {}), f"{name} did not answer"


def test_a_text_tool_reaches_the_page_as_text(tmp_path):
    """`-> str` tools are given a {result: string} output schema by the server, and that
    wrapper is what a real MCP host delivers. The page reads `.text`, so the envelope
    unwraps it — otherwise the Check tab renders raw JSON and the outline's RED markers
    silently never appear (which is exactly what the MCP path did)."""
    ws = WS(tmp_path)
    mcp = _bridge_tools(lambda: ws)

    out = _dispatch(mcp, "tree_check", {})
    assert "structuredContent" not in out
    assert out["content"][0]["text"].startswith(("PASS", "FAIL", "no rules"))


def test_register_app_declares_the_ui_extension_capability(tmp_path):
    """SEP-1865: a server serving ui:// resources MUST declare the extension in
    its initialize capabilities - a spec-conforming host that never hears it
    ignores every _meta.ui and renders nothing, silently. (Found the hard way:
    the navigator negotiated fine and never rendered.)"""
    from quern._mcp import new_server

    from quern._mcp import capabilities
    from quern.app_host import UI_EXTENSION, declare_ui_capability

    ws = WS(tmp_path)
    mcp = new_server("test")
    register_app(mcp, lambda: ws)
    declare_ui_capability(mcp)  # idempotent: a second app may declare again
    dumped = capabilities(mcp)
    assert dumped["extensions"][UI_EXTENSION] == {"mimeTypes": [APP_MIME]}


def test_the_outline_opens_a_tree_by_its_sections():
    """A kind declared `section` reaches the page through the slice's semantics, and the
    outline folds the tree by those nodes before it buckets anything by kind."""
    html = app_html()
    assert "sectionKinds" in html and "d.section" in html
    assert "tsecthead" in html


def test_a_declared_payload_reference_shows_as_the_node_it_names():
    """#72: the slice's `targets` (each named node's name, or null) reaches the page, and a
    payload value at a field the kind declares under `refs` is drawn by refChip - the
    node's name opening it, or the value as written, marked missing."""
    html = app_html()
    assert "refNames = d.targets" in html
    assert "function refChip" in html and "refmissing" in html
    assert "refsOf(n.kind)" in html and "refsOf(c.kind)" in html


def test_the_page_reads_verdicts_as_data_and_counts_reds_by_rule():
    """#74: the page reads tree_verdicts, not tree_check's printed report, lists each rule
    with the nodes it fails on, and lets the reader take a rule out of the red totals."""
    html = app_html()
    assert 'call("tree_verdicts"' in html
    assert "/^FAIL" not in html, "no parser of the printed report is left"
    assert "Count in red totals" in html and "function redOf" in html and "Not counted: " in html


def test_the_children_show_as_a_table_per_kind_and_a_condition_lists_nodes():
    """#73 and #75: a List/Table switch on each list of children, one table per kind, and
    a filter row asking tree_find a rule-grammar condition over the open branch."""
    html = app_html()
    assert 'aria-label="Show as"' in html and "function tablesFor" in html
    assert 'call("tree_find", { kind, where: cond, under: current.path' in html


def test_the_graph_draws_an_edge_kind_as_an_arrow_and_lives_in_the_side_panel():
    """#76: a Graph tab beside the others; a node whose kind declares `edge` is drawn as an
    arrow between its ends; a link's name runs along its edge."""
    html = app_html()
    assert 'data-tab="graphtab">Graph</button>' in html
    assert "d.edge" in html and "function drawGraph" in html


def test_the_side_panels_have_dividers_that_set_their_widths():
    """The outline and the side panel each have a divider, a focusable separator with its
    value, whose width lives in a CSS variable so the narrow layout's width: auto still wins."""
    html = app_html()
    assert html.count('role="separator"') == 2 and 'aria-label="Outline width"' in html
    assert "var(--tree-w, 300px)" in html and "var(--side-w, 320px)" in html
    assert "ResizeObserver" in html, "the graph is drawn again to its panel's new width"


def test_the_page_stacks_its_panes_on_a_narrow_screen():
    html = app_html()
    assert "@media (max-width: 820px)" in html and "outlinetoggle" in html


def test_every_link_the_page_builds_from_data_is_a_web_address():
    """A ledger is read by people who did not write it. A `javascript:` url in a payload,
    made a link, runs in the reader's page with its bridge to the workspace - so every
    href built from a value takes that value from an expression that admits http(s) only.
    Checked over the page's source: each `href="${esc(name)}"` names a variable whose
    defining line matches the http(s) pattern."""
    import re
    html = app_html()
    names = set(re.findall(r'href="\$\{esc\((\w+)\)\}"', html))
    assert names, "the page builds no link from data - this law has nothing to read"
    for name in names:
        defs = [line for line in html.splitlines()
                if re.search(rf"\b(const|let)\s+[^;]*\b{name}\b\s*=|\(\s*{name}\s*,|\(\s*\(?{name}\b", line)]
        assert any("https?:" in line for line in defs), (
            f"href built from `{name}`, whose definition admits any scheme")


def test_a_writable_workspace_slice_carries_no_writable_flag(tmp_path):
    """Only a refusal is reported, so every existing host keeps its edit controls."""
    from quern.host import slice_at
    assert "writable" not in slice_at(WS(tmp_path), "a")
