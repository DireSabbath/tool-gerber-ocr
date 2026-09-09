from gerber_ocr.ocr import _ocr_workers, _roi_wanted_prefixes, _token_matches_wanted
from gerber_ocr.pads import Component


def test_ocr_workers_are_capped():
    assert 1 <= _ocr_workers() <= 8


def test_roi_wanted_prefixes_by_footprint():
    q = Component(x=0, y=0, rotation=0, pad_count=3, width=1.2, height=1.2, pads=[])
    assert _roi_wanted_prefixes(q) == ("Q",)
    u = Component(x=0, y=0, rotation=0, pad_count=24, width=8, height=8, pads=[])
    assert _roi_wanted_prefixes(u) == ("U",)
    j = Component(x=0, y=0, rotation=0, pad_count=4, width=6.0, height=1.2, pads=[])
    assert _roi_wanted_prefixes(j) == ("J",)
    assert _token_matches_wanted("Q1", ("Q",))
    assert not _token_matches_wanted("R20S", ("Q",))
