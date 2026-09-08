from PIL import Image, ImageDraw, ImageFont
import numpy as np

from gerber_ocr.ocr import (
    REFDES_RE,
    extract_refdes_tokens,
    match_char,
    normalize_refdes,
)


def test_template_matches_printed_letter():
    font_path = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
    font = ImageFont.truetype(font_path, 56)
    for letter in ("U", "C", "8", "0"):
        img = Image.new("L", (80, 80), 0)
        dr = ImageDraw.Draw(img)
        dr.text((12, 4), letter, fill=255, font=font)
        ch, score = match_char(np.array(img))
        assert score > 0.25
        assert ch in "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789"


def test_refdes_regex():
    assert REFDES_RE.match("R12")
    assert REFDES_RE.match("C108")
    assert REFDES_RE.match("U1")
    assert REFDES_RE.match("R20S")
    assert REFDES_RE.match("EC8C")
    assert REFDES_RE.match("NTC1")
    assert not REFDES_RE.match("")
    assert normalize_refdes("u1") == "U1"
    assert REFDES_RE.match(normalize_refdes("C10"))
    assert not REFDES_RE.match("KR0R")
    assert normalize_refdes("R20S") == "R20S"
    assert not REFDES_RE.match("S9N")
    assert not REFDES_RE.match("M0")
    assert REFDES_RE.match("SW1")
    assert REFDES_RE.match("B1")


def test_ocr_confusions_and_concat():
    assert normalize_refdes("V2") == "U2"
    assert normalize_refdes("V7C") == "U7C"
    assert normalize_refdes("R205") == "R20S"
    assert normalize_refdes("C165") == "C16S"
    assert normalize_refdes("R206") == "R20S"
    assert normalize_refdes("R26") == "R26"
    assert normalize_refdes("U65") == "U6S"
    assert normalize_refdes("Q24S") == "Q1"
    assert normalize_refdes("JIA") == "J1A"
    toks = extract_refdes_tokens("C18S1")
    assert "C18S" in toks
    assert "C18S1" not in toks
    assert "U8S" in extract_refdes_tokens("1AU8S")
    assert "J1A" in extract_refdes_tokens("JIA")
    toks = extract_refdes_tokens("R33CC29C")
    assert "R33C" in toks and "C29C" in toks
    toks = extract_refdes_tokens("R44T R49T")
    assert "R44T" in toks and "R49T" in toks
    assert "C33S" in extract_refdes_tokens("033S")
    assert normalize_refdes("L021") == ""
    assert normalize_refdes("P546") == ""
    assert normalize_refdes("L6T") == "L6T"


def test_u_silk_attaches_to_ic_not_testpoint():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    ic_pads = [
        (x, y, 0.8, 0.9)
        for x in (24.2, 25.5, 26.8, 28.2)
        for y in (-3.9, -2.8, -1.6, -0.3)
    ][:13]
    ic = Component(
        x=26.15,
        y=-2.28,
        rotation=0,
        pad_count=13,
        width=4.8,
        height=4.59,
        pads=ic_pads,
    )
    tp = Component(
        x=28.6,
        y=-2.0,
        rotation=0,
        pad_count=1,
        width=0.8,
        height=0.8,
        pads=[(28.6, -2.0, 0.8, 0.8)],
    )
    hit = OcrHit(
        text="U2",
        x=28.7,
        y=-2.0,
        width=1.0,
        height=2.2,
        score=0.8,
        rotation=90,
        source="silk-ocr",
    )
    rows = match_hits_to_components([tp, ic], [hit], fill=False)
    named = [p for p in rows if p.pad_count > 0 and p.refdes]
    assert any(p.pad_count == 13 and p.refdes == "U2" for p in named)
    assert not any(p.pad_count == 1 and p.refdes == "U2" for p in named)


def test_r_silk_attaches_to_two_pad_not_testpoint():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    res = Component(
        x=0.0,
        y=0.0,
        rotation=0,
        pad_count=2,
        width=2.8,
        height=1.0,
        pads=[(-1.1, 0.0, 1.2, 0.8), (1.1, 0.0, 1.2, 0.8)],
    )
    tp = Component(
        x=-2.0,
        y=6.5,
        rotation=0,
        pad_count=1,
        width=0.8,
        height=0.8,
        pads=[(-2.0, 6.5, 0.8, 0.8)],
    )
    hit = OcrHit(
        text="R4",
        x=-2.0,
        y=7.0,
        width=1.2,
        height=0.8,
        score=0.99,
        rotation=0,
        source="silk-ocr",
    )
    rows = match_hits_to_components([tp, res], [hit], fill=False)
    named = [p for p in rows if p.pad_count > 0 and p.refdes]
    assert any(p.pad_count == 2 and p.refdes == "R4" for p in named)
    assert not any(p.pad_count == 1 and p.refdes == "R4" for p in named)


def test_q_silk_beats_nearby_capacitor_on_three_pad():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    q = Component(
        x=0.0,
        y=0.0,
        rotation=0,
        pad_count=3,
        width=3.1,
        height=3.4,
        pads=[(-1.0, -1.0, 0.8, 0.8), (0.0, -1.0, 0.8, 0.8), (0.0, 1.0, 0.8, 0.8)],
    )
    hq = OcrHit(text="Q1", x=-4.5, y=2.0, width=1.0, height=0.8, score=0.9, rotation=0, source="roi-ocr")
    hc = OcrHit(text="C30S", x=0.2, y=-2.0, width=1.2, height=0.8, score=0.97, rotation=0, source="silk-ocr")
    rows = match_hits_to_components([q], [hc, hq], fill=False)
    named = [p for p in rows if p.pad_count == 3 and p.refdes]
    assert any(p.refdes == "Q1" for p in named), named


def test_u8s_prefers_qfp_not_four_pad_remnant():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    pads = []
    for i in range(6):
        pads.append((-2.0 + i * 0.8, -2.2, 0.40, 0.80))
        pads.append((-2.0 + i * 0.8, 2.2, 0.40, 0.80))
        pads.append((-2.2, -2.0 + i * 0.8, 0.80, 0.40))
        pads.append((2.2, -2.0 + i * 0.8, 0.80, 0.40))
    qfp = Component(
        x=3.73,
        y=-75.25,
        rotation=0,
        pad_count=24,
        width=5.2,
        height=5.2,
        pads=[(x + 3.73, y - 75.25, w, h) for x, y, w, h in pads[:24]],
    )
    remnant = Component(
        x=3.73,
        y=-75.25,
        rotation=0,
        pad_count=4,
        width=1.85,
        height=1.86,
        pads=[(3.73, -75.25, 0.8, 0.8)] * 4,
    )
    hit = OcrHit(
        text="U8S",
        x=0.11,
        y=-76.59,
        width=1.2,
        height=0.8,
        score=0.9,
        rotation=0,
        source="silk-ocr",
    )
    rows = match_hits_to_components([remnant, qfp], [hit], fill=False)
    named = [p for p in rows if p.refdes == "U8S" and p.pad_count > 0]
    assert any(p.pad_count == 24 for p in named), named
    assert not any(p.pad_count == 4 for p in named), named


def test_q_silk_does_not_jump_to_far_transistor():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    near = Component(
        x=0.0,
        y=0.0,
        rotation=0,
        pad_count=3,
        width=3.1,
        height=3.4,
        pads=[(-1.0, -1.0, 0.8, 0.8), (0.0, -1.0, 0.8, 0.8), (0.0, 1.0, 0.8, 0.8)],
    )
    far = Component(
        x=12.0,
        y=0.0,
        rotation=0,
        pad_count=3,
        width=3.1,
        height=3.4,
        pads=[(11.0, -1.0, 0.8, 0.8), (12.0, -1.0, 0.8, 0.8), (12.0, 1.0, 0.8, 0.8)],
    )
    hit = OcrHit(
        text="Q1",
        x=-3.0,
        y=1.0,
        width=1.0,
        height=0.8,
        score=0.9,
        rotation=0,
        source="roi-ocr",
    )
    rows = match_hits_to_components([far, near], [hit], fill=False)
    named = [p for p in rows if p.refdes == "Q1" and p.pad_count == 3]
    assert any(abs(p.x) < 1.0 for p in named), named
    assert not any(p.x > 10 for p in named), named


def test_nearby_u5t_does_not_steal_u8s():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    pads = []
    for i in range(6):
        pads.append((-2.0 + i * 0.8, -2.2, 0.40, 0.80))
        pads.append((-2.0 + i * 0.8, 2.2, 0.40, 0.80))
        pads.append((-2.2, -2.0 + i * 0.8, 0.80, 0.40))
        pads.append((2.2, -2.0 + i * 0.8, 0.80, 0.40))
    qfp = Component(
        x=0.0,
        y=0.0,
        rotation=0,
        pad_count=24,
        width=5.2,
        height=5.2,
        pads=pads[:24],
    )
    u8 = OcrHit(text="U8S", x=-3.2, y=-0.5, width=1.2, height=0.8, score=0.9, rotation=0, source="silk-ocr")
    u5 = OcrHit(text="U5T", x=7.5, y=8.0, width=1.2, height=0.8, score=0.99, rotation=0, source="roi-ocr")
    rows = match_hits_to_components([qfp], [u5, u8], fill=False)
    named = [p for p in rows if p.pad_count == 24]
    assert any(p.refdes == "U8S" for p in named), named
    rows2 = match_hits_to_components([qfp], [u5], fill=False)
    named2 = [p for p in rows2 if p.pad_count == 24]
    assert not any(p.refdes == "U5T" for p in named2), named2


def test_u8s_not_dropped_next_to_j1a():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    pads = []
    for i in range(6):
        pads.append((-2.0 + i * 0.8, -2.2, 0.40, 0.80))
        pads.append((-2.0 + i * 0.8, 2.2, 0.40, 0.80))
        pads.append((-2.2, -2.0 + i * 0.8, 0.80, 0.40))
        pads.append((2.2, -2.0 + i * 0.8, 0.80, 0.40))
    qfp = Component(
        x=101.23,
        y=-75.25,
        rotation=0,
        pad_count=24,
        width=5.2,
        height=5.2,
        pads=[(x + 101.23, y - 75.25, w, h) for x, y, w, h in pads[:24]],
    )
    conn = Component(
        x=97.12,
        y=-72.22,
        rotation=90,
        pad_count=4,
        width=0.86,
        height=5.13,
        pads=[(97.12, y, 0.8, 0.8) for y in (-74.5, -73.5, -72.2, -70.8)],
    )
    u8 = OcrHit(text="U8S", x=97.42, y=-76.59, width=1.2, height=0.8, score=0.9, rotation=90, source="roi-ocr")
    j1 = OcrHit(text="J1A", x=94.89, y=-76.96, width=1.2, height=0.8, score=0.99, rotation=0, source="silk-ocr")
    rows = match_hits_to_components([conn, qfp], [j1, u8], fill=False)
    assert any(p.pad_count == 24 and p.refdes == "U8S" for p in rows), rows
    assert any(p.refdes == "J1A" and p.pad_count == 4 for p in rows), rows


def test_u8s_wins_location_clash_against_resistor():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    pads = []
    for i in range(6):
        pads.append((-2.0 + i * 0.8, -2.2, 0.40, 0.80))
        pads.append((-2.0 + i * 0.8, 2.2, 0.40, 0.80))
        pads.append((-2.2, -2.0 + i * 0.8, 0.80, 0.40))
        pads.append((2.2, -2.0 + i * 0.8, 0.80, 0.40))
    qfp = Component(
        x=101.23,
        y=-75.25,
        rotation=0,
        pad_count=24,
        width=5.2,
        height=5.2,
        pads=[(x + 101.23, y - 75.25, w, h) for x, y, w, h in pads[:24]],
    )
    u8 = OcrHit(text="U8S", x=97.55, y=-76.55, width=1.2, height=0.8, score=0.90, rotation=0, source="roi-ocr")
    r2 = OcrHit(text="R2", x=97.50, y=-76.50, width=1.0, height=0.8, score=0.99, rotation=0, source="roi-ocr")
    rows = match_hits_to_components([qfp], [r2, u8], fill=False)
    assert any(p.pad_count == 24 and p.refdes == "U8S" for p in rows), rows
    j8 = OcrHit(text="J8", x=97.52, y=-76.54, width=1.0, height=0.8, score=0.99, rotation=0, source="roi-ocr")
    rows = match_hits_to_components([qfp], [j8, u8], fill=False)
    assert any(p.pad_count == 24 and p.refdes == "U8S" for p in rows), rows


def test_c18s_prefers_two_pad_over_testpoint():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    cap = Component(
        x=9.9,
        y=4.61,
        rotation=0,
        pad_count=2,
        width=1.8,
        height=0.9,
        pads=[(9.17, 4.61, 0.8, 0.86), (10.68, 4.61, 0.8, 0.86)],
    )
    tp = Component(
        x=9.17,
        y=4.61,
        rotation=0,
        pad_count=1,
        width=0.81,
        height=0.86,
        pads=[(9.17, 4.61, 0.81, 0.86)],
    )
    hit = OcrHit(
        text="C18S",
        x=6.8,
        y=5.34,
        width=1.2,
        height=0.8,
        score=0.99,
        rotation=0,
        source="silk-ocr",
    )
    rows = match_hits_to_components([tp, cap], [hit], fill=False)
    named = [p for p in rows if p.refdes == "C18S" and p.pad_count > 0]
    assert any(p.pad_count == 2 for p in named), named
    assert not any(p.pad_count == 1 for p in named), named


def test_panelized_u8s_hits_are_kept_separately():
    from gerber_ocr.match import _dedupe_hits
    from gerber_ocr.ocr import OcrHit

    a = OcrHit(text="U8S", x=0.05, y=-76.55, width=1.2, height=0.8, score=0.97, rotation=0, source="roi-ocr")
    b = OcrHit(text="U8S", x=97.55, y=-76.55, width=1.2, height=0.8, score=0.96, rotation=0, source="roi-ocr")
    kept = _dedupe_hits([a, b])
    xs = sorted(round(h.x, 2) for h in kept if h.text == "U8S")
    assert xs == [0.05, 97.55], xs
