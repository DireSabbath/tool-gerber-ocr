from PIL import Image, ImageDraw, ImageFont
import numpy as np

from gerber_ocr.ocr import match_char, normalize_refdes, REFDES_RE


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
    assert not REFDES_RE.match("")
    assert normalize_refdes("u1") == "U1"
    assert REFDES_RE.match(normalize_refdes("C10"))
    assert not REFDES_RE.match("KR0R")
