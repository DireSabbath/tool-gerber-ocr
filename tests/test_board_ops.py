from gerber_ocr.board_ops import (
    delete_empty_refdes,
    invert_selected,
    mark_duplicate_refdes,
    select_same_kind,
)
from gerber_ocr.match import Placement


def _p(name, n=2, w=1.0, h=0.5):
    pads = [(0, 0, 0.5, 0.4), (1, 0, 0.5, 0.4)] if n == 2 else [(i * 0.5, 0, 0.4, 1.0) for i in range(n)]
    return Placement(name, 0, 0, 0, n, w, h, 1, "", pads=pads)


def test_invert_and_same_kind():
    items = [_p("R1"), _p("R2"), _p("U1", n=8, w=5, h=5)]
    assert invert_selected(items, {0}) == {1, 2}
    assert select_same_kind(items, 0) == {0, 1}


def test_delete_empty_and_dup():
    items = [_p("R1"), _p(""), _p("R1")]
    kept = delete_empty_refdes(items)
    assert [p.refdes for p in kept] == ["R1", "R1"]
    n = mark_duplicate_refdes(kept)
    assert n == 2
    assert kept[0].match == "重复位号"
