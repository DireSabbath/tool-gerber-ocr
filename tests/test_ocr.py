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
