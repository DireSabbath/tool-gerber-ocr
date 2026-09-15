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
    assert normalize_refdes("C211R") == ""
    assert normalize_refdes("C80") == "C8C"
    assert normalize_refdes("C10") == "C10"
    assert normalize_refdes("C21I") == "C21T"
    assert normalize_refdes("C211") == "C21T"
    assert normalize_refdes("R269") == "R26S"
    assert normalize_refdes("C309") == "C30S"
    assert normalize_refdes("C189") == "C18S"
    assert normalize_refdes("T315A") == ""
    assert normalize_refdes("L250V") == ""
    assert normalize_refdes("JIB") == "J1B"
    assert "J1B" in extract_refdes_tokens("JIB")
    assert normalize_refdes("J1B") == "J1B"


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


def test_f_silk_on_led_pair_becomes_r():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    led = Component(
        x=0.0,
        y=0.0,
        rotation=120,
        pad_count=2,
        width=5.17,
        height=3.46,
        pads=[(-1.2, 0.0, 2.4, 2.4), (1.2, 0.0, 2.4, 2.4)],
    )
    hit = OcrHit(
        text="F2",
        x=0.2,
        y=1.0,
        width=1.0,
        height=0.8,
        score=0.9,
        rotation=15,
        source="silk-ocr",
    )
    rows = match_hits_to_components([led], [hit], fill=False)
    named = [p for p in rows if p.pad_count == 2 and p.refdes]
    assert any(p.refdes == "R2" for p in named), named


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


def test_ec8c_prefers_large_body_not_nearby_c8c():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    cap = Component(
        x=23.33,
        y=-16.65,
        rotation=90,
        pad_count=2,
        width=0.86,
        height=2.33,
        pads=[(23.33, -15.89, 0.85, 0.85), (23.33, -17.40, 0.86, 0.81)],
    )
    body = Component(
        x=26.67,
        y=-16.23,
        rotation=0,
        pad_count=2,
        width=5.20,
        height=5.35,
        pads=[(26.67, -17.4, 1.15, 1.15), (26.67, -15.0, 1.15, 1.15)],
        source="silk-body",
    )
    ec = OcrHit(text="EC8C", x=26.80, y=-12.98, width=2.8, height=1.2, score=0.98, rotation=0, source="silk-ocr")
    c8 = OcrHit(text="C8C", x=23.19, y=-14.56, width=1.2, height=0.8, score=0.71, rotation=0, source="silk-ocr")
    rows = match_hits_to_components([cap, body], [ec, c8], fill=False)
    assert any(p.refdes == "EC8C" and abs(p.x - 26.67) < 0.2 for p in rows), rows
    assert any(p.refdes == "C8C" and abs(p.x - 23.33) < 0.2 for p in rows), rows


def test_j1b_on_vertical_connector_becomes_j1a():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    vert = Component(
        x=97.12,
        y=-25.92,
        rotation=90,
        pad_count=4,
        width=0.86,
        height=5.13,
        pads=[(97.12, y, 0.8, 0.8) for y in (-28.2, -27.2, -25.9, -24.5)],
    )
    horiz = Component(
        x=99.61,
        y=25.26,
        rotation=0,
        pad_count=4,
        width=5.05,
        height=0.80,
        pads=[(x, 25.26, 0.8, 0.8) for x in (97.5, 98.8, 100.1, 101.4)],
    )
    j1b_v = OcrHit(text="J1B", x=94.9, y=-27.0, width=1.2, height=0.8, score=0.9, rotation=0, source="silk-ocr")
    j1b_h = OcrHit(text="J1B", x=97.0, y=26.0, width=1.2, height=0.8, score=0.9, rotation=0, source="silk-ocr")
    rows = match_hits_to_components([vert, horiz], [j1b_v, j1b_h], fill=False)
    assert any(p.refdes == "J1A" and abs(p.x - 97.12) < 0.2 for p in rows), rows
    assert any(p.refdes == "J1B" and abs(p.x - 99.61) < 0.2 for p in rows), rows
    j1a_h = OcrHit(text="J1A", x=97.0, y=26.0, width=1.2, height=0.8, score=0.9, rotation=0, source="silk-ocr")
    j1a_v = OcrHit(text="J1A", x=94.9, y=-27.0, width=1.2, height=0.8, score=0.9, rotation=0, source="silk-ocr")
    rows = match_hits_to_components([vert, horiz], [j1a_v, j1a_h], fill=False)
    assert any(p.refdes == "J1A" and abs(p.x - 97.12) < 0.2 for p in rows), rows
    assert any(p.refdes == "J1B" and abs(p.x - 99.61) < 0.2 for p in rows), rows


def test_ntc_prefers_small_two_pad_not_electrolytic():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    ntc = Component(
        x=77.04,
        y=9.48,
        rotation=90,
        pad_count=2,
        width=2.79,
        height=1.5,
        pads=[(77.04, 8.5, 1.4, 1.4), (77.04, 10.5, 1.4, 1.4)],
    )
    ec = Component(
        x=71.62,
        y=6.87,
        rotation=0,
        pad_count=2,
        width=5.15,
        height=1.6,
        pads=[(69.8, 6.87, 1.6, 1.6), (73.4, 6.87, 1.6, 1.6)],
    )
    hit = OcrHit(text="NTC1", x=80.31, y=2.59, width=2.5, height=1.0, score=0.9, rotation=0, source="silk-ocr")
    rows = match_hits_to_components([ec, ntc], [hit], fill=False)
    named = [p for p in rows if p.refdes == "NTC1" and p.pad_count > 0]
    assert any(abs(p.x - 77.04) < 0.2 for p in named), named
    assert not any(abs(p.x - 71.62) < 0.2 and p.refdes == "NTC1" for p in rows)


def test_panel_merges_r20_and_r20s():
    from gerber_ocr.match import Placement, reconcile_panel_refdes

    def pl(name, x, y, match):
        return Placement(
            refdes=name,
            x=x,
            y=y,
            rotation=90,
            pad_count=2,
            width=2.25,
            height=0.8,
            score=0.9,
            match=match,
            ocr_text=name,
        )

    rows = []
    for i, name in enumerate(("U8S", "Q1", "J1A", "C18S")):
        for col in (0.0, 97.5):
            for row in (0.0, -46.3, -92.6):
                rows.append(
                    Placement(
                        refdes=name,
                        x=col + i,
                        y=row,
                        rotation=0,
                        pad_count=8,
                        width=5.2,
                        height=5.2,
                        score=0.9,
                        match="silk-ocr",
                        ocr_text=name,
                    )
                )
    coords = [
        (-0.38, 18.97, "R20S", "roi-ocr"),
        (97.12, 18.97, "R20S", "silk-ocr"),
        (-0.38, -27.33, "R20", "roi-ocr"),
        (97.12, -27.33, "R20", "roi-ocr"),
        (-0.38, -73.63, "R20S", "roi-ocr"),
        (97.12, -73.63, "R20", "roi-ocr"),
    ]
    for x, y, name, match in coords:
        rows.append(pl(name, x, y, match))
    reconcile_panel_refdes(rows)
    r20 = [p for p in rows if abs(p.width - 2.25) < 0.01 and p.pad_count == 2]
    assert all(p.refdes == "R20S" for p in r20), [(p.refdes, p.match, p.x, p.y) for p in r20]
    assert len(r20) == 6


def test_geom_panel_marks_namesake_as_panel_ocr():
    from gerber_ocr.match import Placement, reconcile_panel_refdes

    rows = []
    for i, name in enumerate(("U8S", "C18S", "J1A", "R20S")):
        for col in (0.0, 97.5):
            for row in (0.0, -46.3, -92.6):
                rows.append(
                    Placement(
                        refdes=name,
                        x=col + 10 + i,
                        y=row,
                        rotation=0,
                        pad_count=8,
                        width=5.2,
                        height=5.2,
                        score=0.9,
                        match="silk-ocr",
                        ocr_text=name,
                    )
                )
    ys = (29.27, -17.03, -63.33)
    xs = (8.96, 106.46)
    n = 0
    for x in xs:
        for y in ys:
            n += 1
            rows.append(
                Placement(
                    refdes=f"Q{n}",
                    x=x,
                    y=y,
                    rotation=180,
                    pad_count=3,
                    width=3.55,
                    height=0.85,
                    score=0.3,
                    match="自动-几何",
                )
            )
    reconcile_panel_refdes(rows)
    q = [p for p in rows if p.pad_count == 3]
    assert len(q) == 6
    assert all(p.refdes == "Q1" for p in q)
    assert all(p.match == "panel-ocr" for p in q)


def test_b2c_on_switch_becomes_b2():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    btn = Component(
        x=130.61,
        y=31.38,
        rotation=180,
        pad_count=6,
        width=7.34,
        height=2.57,
        pads=[
            (131.6, 32.2, 0.8, 0.8),
            (130.3, 30.7, 0.8, 0.8),
            (128.8, 30.7, 0.8, 0.8),
            (131.6, 30.7, 0.8, 0.8),
            (127.3, 30.6, 1.3, 0.9),
            (133.3, 30.6, 1.3, 0.9),
        ],
    )
    hit = OcrHit(text="B2C", x=130.4, y=27.68, width=1.2, height=0.8, score=0.57, rotation=270, source="silk-ocr")
    rows = match_hits_to_components([btn], [hit], fill=False)
    assert any(p.refdes == "B2" and p.pad_count == 6 for p in rows), rows


def test_r2_does_not_take_tall_connector():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    conn = Component(
        x=-0.38,
        y=-72.22,
        rotation=90,
        pad_count=4,
        width=0.86,
        height=5.13,
        pads=[(-0.38, y, 0.8, 0.8) for y in (-74.5, -73.5, -72.2, -70.8)],
    )
    r2 = OcrHit(text="R2", x=-0.40, y=-72.0, width=1.0, height=0.8, score=0.99, rotation=0, source="roi-ocr")
    rows = match_hits_to_components([conn], [r2], fill=False)
    named = [p for p in rows if p.pad_count == 4 and p.refdes]
    assert not any(p.refdes == "R2" for p in named), named


def test_u5t_attaches_to_soic8_not_qfp():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    soic_pads = [(x, 21.82, 0.66, 1.5) for x in (5.95, 7.22, 8.49, 9.76)]
    soic_pads += [(x, 27.28, 0.66, 1.5) for x in (5.95, 7.22, 8.49, 9.76)]
    soic = Component(
        x=7.85,
        y=24.55,
        rotation=0,
        pad_count=8,
        width=4.47,
        height=6.96,
        pads=soic_pads,
    )
    qfp_pads = []
    for i in range(6):
        qfp_pads.append((-2.0 + i * 0.8, -2.2, 0.40, 0.80))
        qfp_pads.append((-2.0 + i * 0.8, 2.2, 0.40, 0.80))
        qfp_pads.append((-2.2, -2.0 + i * 0.8, 0.80, 0.40))
        qfp_pads.append((2.2, -2.0 + i * 0.8, 0.80, 0.40))
    qfp = Component(
        x=3.73,
        y=17.35,
        rotation=0,
        pad_count=24,
        width=5.2,
        height=5.2,
        pads=[(x + 3.73, y + 17.35, w, h) for x, y, w, h in qfp_pads[:24]],
    )
    u5 = OcrHit(text="U5T", x=11.0, y=25.2, width=1.2, height=0.8, score=0.9, rotation=0, source="roi-ocr")
    u8 = OcrHit(text="U8S", x=0.1, y=16.0, width=1.2, height=0.8, score=0.9, rotation=0, source="silk-ocr")
    rows = match_hits_to_components([soic, qfp], [u5, u8], fill=False)
    assert any(p.pad_count == 8 and p.refdes == "U5T" for p in rows), rows
    assert any(p.pad_count == 24 and p.refdes == "U8S" for p in rows), rows


def test_b2_prefers_six_pad_button_not_two_pad():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    btn = Component(
        x=33.33,
        y=30.95,
        rotation=0,
        pad_count=6,
        width=7.30,
        height=2.38,
        pads=[(33.33 + i, 30.95, 0.8, 0.8) for i in range(6)],
    )
    cap = Component(
        x=30.91,
        y=28.89,
        rotation=0,
        pad_count=2,
        width=2.89,
        height=1.60,
        pads=[(30.2, 28.89, 0.8, 0.8), (31.6, 28.89, 0.8, 0.8)],
    )
    hit = OcrHit(text="B2", x=33.3, y=30.9, width=1.2, height=0.8, score=0.98, rotation=0, source="silk-ocr")
    rows = match_hits_to_components([cap, btn], [hit], fill=False)
    assert any(p.refdes == "B2" and p.pad_count == 6 for p in rows), rows
    assert not any(p.refdes == "B2" and p.pad_count == 2 for p in rows), rows


def test_ec2_beats_r9_on_large_through_hole_pair():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    body = Component(
        x=71.62,
        y=6.87,
        rotation=0,
        pad_count=2,
        width=5.25,
        height=1.60,
        pads=[(69.82, 6.87, 1.65, 1.60), (73.42, 6.87, 1.65, 1.60)],
    )
    ec = OcrHit(text="EC2", x=71.05, y=4.21, width=2.0, height=1.1, score=0.99, rotation=0, source="silk-ocr")
    r9 = OcrHit(text="R9", x=71.6, y=6.9, width=1.2, height=0.8, score=0.99, rotation=0, source="silk-ocr")
    rows = match_hits_to_components([body], [r9, ec], fill=False)
    assert any(p.refdes == "EC2" and p.pad_count == 2 for p in rows), rows
    assert not any(p.refdes == "R9" and p.pad_count == 2 for p in rows), rows


def test_ec_silk_does_not_take_testpoint():
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.ocr import OcrHit
    from gerber_ocr.pads import Component

    tp = Component(
        x=172.8,
        y=-106.1,
        rotation=0,
        pad_count=1,
        width=1.03,
        height=1.03,
        pads=[(172.8, -106.1, 1.03, 1.03)],
    )
    body = Component(
        x=94.83,
        y=-8.98,
        rotation=0,
        pad_count=2,
        width=4.65,
        height=4.65,
        pads=[(94.83, -9.8, 1.15, 1.15), (94.83, -8.2, 1.15, 1.15)],
        source="silk-body",
    )
    hit = OcrHit(text="EC1", x=94.8, y=-8.9, width=2.0, height=1.1, score=0.99, rotation=0, source="silk-ocr")
    rows = match_hits_to_components([tp, body], [hit], fill=False)
    assert any(p.refdes == "EC1" and p.pad_count == 2 for p in rows), rows
    assert not any(p.refdes == "EC1" and p.pad_count == 1 for p in rows), rows


def test_panel_reconcile_copies_majority_silk_name():
    from gerber_ocr.match import Placement, reconcile_panel_refdes

    def pl(name, x, y, match, n=4, w=5.05, h=0.8, score=0.9):
        return Placement(
            refdes=name,
            x=x,
            y=y,
            rotation=0,
            pad_count=n,
            width=w,
            height=h,
            score=score,
            match=match,
            ocr_text=name,
        )

    rows = []
    # 用 4 个位号撑起 97.5 × 46.3 拼板节距
    for i, name in enumerate(("U8S", "Q1", "J1A", "C18S")):
        for col in (0.0, 97.5):
            for row in (0.0, -46.3):
                rows.append(pl(name, col + i, row, "silk-ocr", n=8, w=5.2, h=5.2))
    rows.append(pl("J1B", 99.6, 25.3, "silk-ocr"))
    rows.append(pl("J1B", 99.6, -67.3, "silk-ocr"))
    rows.append(pl("J5", 2.1, 25.3, "自动-几何"))
    rows.append(pl("J13", 2.1, -21.0, "自动-几何"))
    # 4.65mm 本体因 round(x,1) 银行家舍入会拆组，应仍并成 EC1
    rows.append(pl("EC1", 94.8299, -8.9795, "silk-ocr", n=2, w=4.6497, h=4.65))
    rows.append(pl("EC1", 94.8299, -55.2797, "silk-ocr", n=2, w=4.6497, h=4.65))
    rows.append(pl("EC2", -2.6698, -8.9795, "自动-几何", n=2, w=4.6502, h=4.65))
    rows.append(pl("EC3", -2.6698, -55.2797, "自动-几何", n=2, w=4.6502, h=4.65))
    reconcile_panel_refdes(rows)
    j1b = [p for p in rows if p.refdes == "J1B" and abs(p.width - 5.05) < 0.01]
    assert len(j1b) >= 4, [(p.refdes, p.match, p.x, p.y) for p in rows if p.pad_count == 4]
    ec1 = [p for p in rows if p.refdes == "EC1" and p.pad_count == 2]
    assert len(ec1) >= 4, [(p.refdes, p.match, p.width, p.x) for p in rows if p.pad_count == 2]


def test_panel_reconcile_copies_unique_silk_once():
    from gerber_ocr.match import Placement, reconcile_panel_refdes

    def pl(name, x, y, match, n=4, w=5.05, h=0.8, score=0.9):
        return Placement(
            refdes=name,
            x=x,
            y=y,
            rotation=0,
            pad_count=n,
            width=w,
            height=h,
            score=score,
            match=match,
            ocr_text=name,
        )

    rows = []
    for i, name in enumerate(("U8S", "Q1", "J1A", "C18S")):
        for col in (0.0, 97.5):
            for row in (0.0, -46.3, -92.6):
                rows.append(pl(name, col + i, row, "silk-ocr", n=8, w=5.2, h=5.2))
    rows.append(pl("J1B", 99.6, 25.3, "silk-ocr"))
    rows.append(pl("J5", 2.1, 25.3, "自动-几何"))
    rows.append(pl("J13", 99.6, -21.0, "自动-几何"))
    rows.append(pl("J18", 2.1, -21.0, "自动-几何"))
    rows.append(pl("J22", 99.6, -67.3, "自动-几何"))
    rows.append(pl("J9", 2.1, -67.3, "自动-几何"))
    reconcile_panel_refdes(rows)
    j1b = [p for p in rows if p.refdes == "J1B" and abs(p.width - 5.05) < 0.01]
    assert len(j1b) >= 6, [(p.refdes, p.match, p.x, p.y) for p in rows if abs(p.width - 5.05) < 0.01]


def test_panel_geom_unifies_same_slot():
    from gerber_ocr.match import Placement, reconcile_panel_refdes

    def pl(name, x, y, match="自动-几何", n=4, w=4.48, h=1.4):
        return Placement(
            refdes=name,
            x=x,
            y=y,
            rotation=0,
            pad_count=n,
            width=w,
            height=h,
            score=0.3,
            match=match,
            ocr_text="",
        )

    rows = []
    for i, name in enumerate(("U8S", "Q1", "C18S", "R20S")):
        for col in (0.0, 97.5):
            for row in (0.0, -46.3, -92.6):
                rows.append(
                    Placement(
                        refdes=name,
                        x=col + i,
                        y=row,
                        rotation=0,
                        pad_count=8,
                        width=5.2,
                        height=5.2,
                        score=0.9,
                        match="silk-ocr",
                        ocr_text=name,
                    )
                )
    rows.append(pl("J12", 10.0, 25.3))
    rows.append(pl("J13", 107.5, 25.3))
    rows.append(pl("J20", 10.0, -21.0))
    rows.append(pl("J21", 107.5, -21.0))
    rows.append(pl("J4", 10.0, -67.3))
    rows.append(pl("J5", 107.5, -67.3))
    reconcile_panel_refdes(rows)
    names = [p.refdes for p in rows if abs(p.width - 4.48) < 0.01]
    assert len(set(names)) == 1, names
    assert names[0] == "J12"
    assert len(names) == 6

