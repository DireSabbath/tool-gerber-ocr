from gerber_ocr.gerview import (
    ANGLE_ERROR_DEG,
    ARRAY_ANGLE_ERROR_DEG,
    CHIP_PREFIX,
    F4_ADD_REFDES_AUTO,
    PACKAGE_OPTIMIZE_LED_FIRST,
    SAME_MATERIAL_PAD_ALGO,
    array_angle_ok,
    is_chip_refdes,
    looks_like_led_package,
    looks_like_lamp_quad,
    next_refdes,
    same_material_pad_key,
    snap_angle,
    sort_for_run,
    MES_MACHINES,
    arrange_bom_name,
    board_entry_deg,
)


def test_gerview_config_constants():
    assert CHIP_PREFIX == "LCR"
    assert PACKAGE_OPTIMIZE_LED_FIRST is True
    assert SAME_MATERIAL_PAD_ALGO == 3
    assert ANGLE_ERROR_DEG == 0.02
    assert ARRAY_ANGLE_ERROR_DEG == 0.002
    assert array_angle_ok(0.001)
    assert not array_angle_ok(1.0)


def test_chip_led_and_snap():
    assert is_chip_refdes("R12")
    assert not is_chip_refdes("U1")
    assert looks_like_led_package(pad_count=2, width=3.5, height=2.8)
    assert not looks_like_led_package(pad_count=2, width=1.0, height=0.5)
    assert snap_angle(0.019) == 0.0
    assert same_material_pad_key(0.81, 0.79) == same_material_pad_key(0.80, 0.80)


def test_mes_and_bom_arrange():
    assert MES_MACHINES[0] == "S1NPM"
    assert arrange_bom_name(package="0603", param="10k", tol="5%") == "0603-10k-5%"
    assert board_entry_deg(90) == 90.0


def test_chip_run_order_before_ic():
    from gerber_ocr.match import Placement

    rows = [
        Placement("U1", 0, 0, 0, 8, 5, 5, 1, "g"),
        Placement("R1", 1, 0, 0, 2, 1, 0.5, 1, "g"),
        Placement("LED1", 2, 0, 0, 2, 3.5, 2.8, 1, "g"),
    ]
    ordered = [p.refdes for p in sort_for_run(rows)]
    assert ordered[0] == "R1"
    assert ordered[-1] == "U1"


def test_next_refdes_follows_seed_prefix():
    from gerber_ocr.match import Placement

    assert F4_ADD_REFDES_AUTO is True
    rows = [
        Placement("R1", 0, 0, 0, 2, 1, 0.5, 1, "g"),
        Placement("R2", 1, 0, 0, 2, 1, 0.5, 1, "g"),
        Placement("C1", 2, 0, 0, 2, 1, 0.5, 1, "g"),
    ]
    assert next_refdes(rows, "R2") == "R3"
    assert next_refdes(rows, "C1") == "C2"
    assert next_refdes([], "") == "P1"



def test_skip_sorts_last_and_for_run_omits():
    from gerber_ocr.gerview import for_run, is_skipped, sort_for_run
    from gerber_ocr.match import Placement

    skipped = Placement("R1", 0, 0, 0, 2, 1, 0.5, 1, "g")
    skipped.extra = {"skip": "1"}
    ic = Placement("U1", 1, 0, 0, 8, 5, 5, 1, "g")
    chip = Placement("C1", 2, 0, 0, 2, 1, 0.5, 1, "g")
    assert is_skipped(skipped)
    ordered = [p.refdes for p in sort_for_run([skipped, ic, chip])]
    assert ordered[0] == "C1"
    assert ordered[-1] == "R1"
    assert [p.refdes for p in for_run([skipped, ic, chip])] == ["C1", "U1"]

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
        placements.append(
            Placement("", x, y, 0, 2, 3.5, 2.8, 0, "")
        )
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
