from gerber_ocr.gerview import (
    ANGLE_ERROR_DEG,
    ARRAY_ANGLE_ERROR_DEG,
    CHIP_PREFIX,
    COORDINATE_RANGE_MM,
    PACKAGE_OPTIMIZE_LED_FIRST,
    SAME_MATERIAL_PAD_ALGO,
    array_angle_ok,
    is_chip_refdes,
    looks_like_led_package,
    looks_like_lamp_quad,
    same_material_pad_key,
    snap_angle,
)


def test_gerview_config_constants():
    assert CHIP_PREFIX == "LCR"
    assert PACKAGE_OPTIMIZE_LED_FIRST is True
    assert SAME_MATERIAL_PAD_ALGO == 3
    assert COORDINATE_RANGE_MM == 4.0
    assert ANGLE_ERROR_DEG == 0.02
    assert ARRAY_ANGLE_ERROR_DEG == 0.002
    assert array_angle_ok(0.001)
    assert not array_angle_ok(1.0)


def test_chip_led_and_snap():
    assert is_chip_refdes("R12")
    assert not is_chip_refdes("U1")
    assert looks_like_led_package(pad_count=2, width=3.5, height=2.8)
    assert looks_like_led_package(pad_count=2, width=5.17, height=3.46)
    assert not looks_like_led_package(pad_count=2, width=1.0, height=0.5)
    assert not looks_like_led_package(pad_count=2, width=5.35, height=5.20)
    assert snap_angle(0.019) == 0.0
    from gerber_ocr.gerview import cardinal_angle

    assert cardinal_angle(8.0) == 0.0
    assert cardinal_angle(95.0) == 90.0
    assert cardinal_angle(170.0) == 180.0
    assert cardinal_angle(260.0) == 270.0
    assert same_material_pad_key(0.81, 0.79) == same_material_pad_key(0.80, 0.80)


def test_lamp_quad_not_111_neighbor_pairs():
    assert looks_like_lamp_quad(pad_count=4, width=4.9, height=4.4)
    assert not looks_like_lamp_quad(pad_count=4, width=6.6, height=4.2)
    assert not looks_like_lamp_quad(pad_count=4, width=2.3, height=2.26)
    assert not looks_like_lamp_quad(pad_count=2, width=4.9, height=4.4)
    assert not looks_like_led_package(pad_count=2, width=1.0, height=0.5)


def test_radial_fill_unmatched_tiny_pad_is_tp_not_fid():
    from gerber_ocr.match import Placement, fill_unmatched
    from gerber_ocr.pads import Component

    comps = []
    placements = []
    for i in range(48):
        ang = i * 0.13
        x, y = 20.0 * __import__("math").cos(ang), 20.0 * __import__("math").sin(ang)
        comps.append(Component(x=x, y=y, rotation=0, pad_count=2, width=3.5, height=2.8))
        placements.append(Placement("", x, y, 0, 2, 3.5, 2.8, 0, ""))
    tiny = Placement("", 0.0, 0.0, 0, 1, 1.0, 1.0, 0, "")
    hole = Placement("", 1.0, 1.0, 0, 1, 5.0, 5.0, 0, "")
    placements.extend([tiny, hole])
    comps.extend(
        [
            Component(x=0, y=0, rotation=0, pad_count=1, width=1.0, height=1.0),
            Component(x=1, y=1, rotation=0, pad_count=1, width=5.0, height=5.0),
        ]
    )
    fill_unmatched(placements, comps)
    assert tiny.refdes.startswith("TP"), tiny.refdes
    assert hole.refdes.startswith("H"), hole.refdes
    assert placements[0].refdes.startswith("LED")
