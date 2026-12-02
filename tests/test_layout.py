"""A branch laid out as a linear sheet (`quern.layout`): the leaves of a branch as numbered
entries in its order, each showing in full the nodes it places and, for every other node it
refers to, what that node says and whether the entry that places it comes earlier or later.

The laws are stated over every telling of three passages that each list up to two of two
points in either order (125 tellings), with a link between the points in each direction or
none, and not on one telling drawn by hand: where a point is shown in full, and which way
every reference to it points, are what a reader of one entry relies on without the others.
"""

import itertools

from quern import KindDef, Node, Quern
from quern.layout import entries, layout, placements

POINTS = ["content/a", "content/b"]
LISTS = [[], ["content/a"], ["content/b"], ["content/a", "content/b"], ["content/b", "content/a"]]


def telling(lists, link=None) -> Quern:
    """Three passages in a branch, each telling the points in `lists`; `link` is a
    (from, to) pair of points joined by `supports`."""
    points = [Node(id=p.split("/")[1], kind="point", payload={"text": f"TEXT-{p[-1]}"},
                   links={"supports": [link[1]]} if link and link[0] == p else {})
              for p in POINTS]
    passages = [Node(id=f"p{i}", kind="passage", payload={"purpose": f"PURPOSE-{i}"},
                     links={"tells": told} if told else {})
                for i, told in enumerate(lists, 1)]
    return Quern(root=Node(id="tree", children=[
        Node(id="content", children=points), Node(id="telling", children=passages)]))


def every_telling():
    for lists in itertools.product(LISTS, repeat=3):
        for link in [None, (POINTS[0], POINTS[1]), (POINTS[1], POINTS[0])]:
            yield lists, link


def blocks(sheet: str) -> dict[int, str]:
    """The sheet cut at its entry headings: number -> that entry's lines."""
    parts = sheet.split("\n\n## Entry ")[1:]
    return {int(p.split(" ", 1)[0]): "## Entry " + p for p in parts}


def test_a_point_is_in_full_where_it_is_first_told_and_nowhere_else():
    seen = 0
    for lists, link in every_telling():
        tree = telling(lists, link)
        where = placements(tree, "telling", "tells")
        sheet = blocks(layout(tree, "telling", "tells"))
        seen += 1
        assert sorted(sheet) == [1, 2, 3]
        for p in POINTS:
            first = next((i for i, told in enumerate(lists, 1) if p in told), None)
            assert where.get(p) == first
            for i, block in sheet.items():
                in_full = f"\n     text: TEXT-{p[-1]}" in block
                assert in_full == (i == first), (lists, link, p, i)
    assert seen == 375


def test_every_reference_says_which_way_the_point_lies():
    for lists, link in every_telling():
        tree = telling(lists, link)
        where = placements(tree, "telling", "tells")
        for i, block in blocks(layout(tree, "telling", "tells")).items():
            for p in POINTS:
                for line in block.splitlines():
                    if f"{p} (point; " not in line:
                        continue
                    at = where.get(p)
                    if at is None:
                        assert "placed in no entry" in line
                    elif at == i:
                        assert "this entry" in line
                    else:
                        assert f"entry {at}, {'earlier' if at < i else 'later'}" in line
                    # a point shown from elsewhere carries what it says
                    assert at == i or f"TEXT-{p[-1]}" in line


def test_an_entry_alone_is_the_same_entry_of_the_whole_sheet():
    for lists, link in every_telling():
        tree = telling(lists, link)
        whole = blocks(layout(tree, "telling", "tells"))
        for i in (1, 2, 3):
            alone = blocks(layout(tree, "telling", "tells", entry=i))
            assert alone == {i: whole[i]}


def test_the_points_come_in_the_order_the_passage_lists_them():
    tree = telling([["content/b", "content/a"], [], []])
    block = blocks(layout(tree, "telling", "tells"))[1]
    assert block.index("1. content/b") < block.index("2. content/a")


def test_a_point_shows_what_it_links_to_and_what_links_to_it():
    tree = telling([["content/a"], ["content/b"], []], link=(POINTS[0], POINTS[1]))
    sheet = blocks(layout(tree, "telling", "tells"))
    assert "supports -> content/b (point; entry 2, later): text: TEXT-b" in sheet[1]
    assert "<- supports of content/a (point; entry 1, earlier): text: TEXT-a" in sheet[2]


def test_the_entries_are_the_leaves_in_the_branch_order_under_their_groups():
    tree = telling([["content/a"], [], []])
    group = Node(id="g", kind="passage", payload={"purpose": "GROUP"}, children=[
        Node(id="in1", kind="passage"), Node(id="in2", kind="passage")])
    tree.root.child("telling").children.insert(1, group)
    assert entries(tree, "telling") == ["telling/p1", "telling/g/in1", "telling/g/in2",
                                        "telling/p2", "telling/p3"]
    sheet = blocks(layout(tree, "telling", "tells"))
    assert "within telling/g (passage, starts here): purpose: GROUP" in sheet[2]
    assert "within telling/g (passage, started at entry 2): purpose: GROUP" in sheet[3]
    assert "within" not in sheet[4]


def test_a_link_to_no_node_is_said():
    tree = telling([["content/a", "content/gone"], [], []])
    assert "content/gone: NO SUCH NODE" in layout(tree, "telling", "tells")


def test_the_head_says_what_each_name_used_means_in_the_vocabulary_words():
    tree = telling([["content/a"], [], []])
    tree.vocabulary = [
        KindDef(kind="point", description="One point.", fields={"text": "the point, plainly"},
                links={"supports": "never used here"}),
        KindDef(kind="passage", description="A stretch.", links={"tells": "what it tells"})]
    sheet = layout(tree, "telling", "tells")
    head = sheet.split("\n\n## Entry ")[0]
    assert "point: One point.\n  text: the point, plainly" in head
    assert "  tells: what it tells" in head
    assert "never used here" not in head
    assert "The names used" not in layout(tree, "telling", "tells", entry=1)


def test_what_cannot_be_laid_out_is_said():
    tree = telling([[], [], []])
    assert layout(tree, "nowhere", "tells") == "no node at 'nowhere'"
    assert "no entry 4" in layout(tree, "telling", "tells", entry=4)
    assert "nothing to lay out" in layout(tree, "telling/p1", "tells")
