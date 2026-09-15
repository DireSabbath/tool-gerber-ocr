import pytest

from gerber_ocr.gerview import looks_like_lamp_quad

from gerber_ocr.pads import (
    _split_round_discretes,
    _component_from_pads,
    merge_single_pad_pairs,
    merge_lamp_quads,
    drop_nested_components,
    split_round_quads,
    Component,
)


def test_split_round_blob_into_two_pad_parts():
    pads = [
        (5.89, 11.44, 0.80, 0.80),
        (5.89, 12.89, 0.80, 0.80),
        (7.43, 11.39, 0.86, 0.81),
        (7.43, 12.90, 0.85, 0.85),
        (9.03, 11.37, 0.85, 0.85),
        (9.03, 12.88, 0.86, 0.81),
        (7.47, 14.57, 0.80, 0.80),
        (7.47, 16.02, 0.80, 0.80),
        (9.02, 14.53, 0.86, 0.81),
        (9.02, 16.04, 0.85, 0.85),
        (10.45, 14.58, 0.80, 0.80),
        (10.45, 16.03, 0.80, 0.80),
        (11.84, 14.58, 0.80, 0.80),
        (11.84, 16.03, 0.80, 0.80),
    ]
    clusters = _split_round_discretes(pads, [list(range(len(pads)))])
    sizes = sorted(len(g) for g in clusters)
    assert sizes.count(2) == 7, sizes
    assert 14 not in sizes


def test_compact_u2_module_not_split():
    pads = [
        (24.15, -3.94, 0.80, 1.05),
        (25.48, -3.94, 0.80, 1.05),
        (26.83, -3.94, 0.80, 1.05),
        (28.15, -3.94, 0.80, 1.05),
        (24.84, -2.76, 1.01, 0.88),
        (26.15, -2.76, 1.01, 0.88),
        (27.46, -2.76, 1.01, 0.88),
        (24.84, -1.56, 1.01, 0.93),
        (26.15, -1.56, 1.01, 0.93),
        (27.46, -1.56, 1.01, 0.93),
        (24.84, -0.33, 1.01, 0.93),
        (26.15, -0.33, 1.01, 0.93),
        (27.46, -0.33, 1.01, 0.93),
    ]
    clusters = _split_round_discretes(pads, [list(range(len(pads)))])
    assert clusters == [list(range(13))], clusters


def test_connector_row_not_split():
    pads = [(i * 1.27, 0.0, 0.80, 0.80) for i in range(8)]
    clusters = _split_round_discretes(pads, [list(range(8))])
    assert clusters == [list(range(8))]


def test_merge_stray_singles_into_capacitor():
    a = Component(
        x=9.17,
        y=4.61,
        rotation=0,
        pad_count=1,
        width=0.81,
        height=0.86,
        pads=[(9.17, 4.61, 0.81, 0.86)],
    )
    b = Component(
        x=10.68,
        y=4.61,
        rotation=0,
        pad_count=1,
        width=0.81,
        height=0.86,
        pads=[(10.68, 4.61, 0.81, 0.86)],
    )
    tp = Component(
        x=0.0,
        y=20.0,
        rotation=0,
        pad_count=1,
        width=1.6,
        height=1.3,
        pads=[(0.0, 20.0, 1.6, 1.3)],
    )
    out = merge_single_pad_pairs([a, b, tp])
    twos = [c for c in out if c.pad_count == 2]
    ones = [c for c in out if c.pad_count == 1]
    assert len(twos) == 1
    assert len(ones) == 1
    assert abs(twos[0].x - 9.925) < 0.05


@pytest.mark.gerber_data
def test_ds2_is_not_radial_array():
    from pathlib import Path
    from gerber_ocr.pipeline import run_pipeline
    from gerber_ocr.match import _is_radial_array

    ds2 = run_pipeline(Path("/workspace/DS2L02196A"), do_ocr=False, cad=False)
    assert not _is_radial_array(ds2.components)
    lv = run_pipeline(Path("/workspace/111"), do_ocr=False, cad=False)
    assert _is_radial_array(lv.components)


def test_drop_nested_qfp_thermal_cluster():
    qfp_pads = [(x, y, 0.4, 0.8) for x in (0.0, 1.0, 2.0, 3.0, 4.0, 5.0) for y in (0.0, 5.0)]
    qfp_pads += [(0.0, y, 0.8, 0.4) for y in (1.0, 2.0, 3.0, 4.0)]
    qfp_pads += [(5.0, y, 0.8, 0.4) for y in (1.0, 2.0, 3.0, 4.0)]
    qfp = _component_from_pads(qfp_pads, "paste")
    nested = _component_from_pads(
        [(2.5, 2.5, 0.8, 0.8), (3.2, 2.5, 0.8, 0.8), (2.5, 3.2, 0.8, 0.8), (3.2, 3.2, 0.8, 0.8)],
        "paste",
    )
    outside = _component_from_pads([(-3.0, 2.5, 0.8, 0.8), (-3.0, 4.0, 0.8, 0.8)], "paste")
    out = drop_nested_components([nested, qfp, outside])
    assert any(c.pad_count >= 12 for c in out)
    assert any(c.pad_count == 2 for c in out)
    assert not any(c.pad_count == 4 and abs(c.x - nested.x) < 0.2 for c in out)


def test_peel_0805_from_soic_row_and_merge_u5t():
    from gerber_ocr.pads import peel_stray_from_soic_rows, merge_soic_rows

    row_a = [
        (5.95, 21.82, 0.66, 1.5),
        (7.22, 21.82, 0.66, 1.5),
        (8.49, 21.82, 0.66, 1.5),
        (9.76, 21.82, 0.66, 1.5),
        (11.32, 22.78, 1.3, 0.9),
    ]
    row_b = [
        (5.95, 27.28, 0.66, 1.5),
        (7.22, 27.28, 0.66, 1.5),
        (8.49, 27.28, 0.66, 1.5),
        (9.76, 27.28, 0.66, 1.5),
    ]
    mixed = _component_from_pads(row_a, "paste")
    other = _component_from_pads(row_b, "paste")
    peeled = peel_stray_from_soic_rows([mixed, other])
    assert any(c.pad_count == 4 for c in peeled)
    assert any(c.pad_count == 1 for c in peeled)
    merged = merge_soic_rows(peeled)
    eights = [c for c in merged if c.pad_count == 8]
    assert len(eights) == 1, [(c.pad_count, c.width, c.height) for c in merged]
    assert abs(eights[0].x - 7.855) < 0.2
    assert abs(eights[0].y - 24.55) < 0.3


def test_merge_large_resistor_singles():
    a = Component(
        x=-28.90,
        y=-111.99,
        rotation=0,
        pad_count=1,
        width=1.83,
        height=1.83,
        pads=[(-28.90, -111.99, 1.83, 1.83)],
    )
    b = Component(
        x=-27.65,
        y=-108.96,
        rotation=0,
        pad_count=1,
        width=1.83,
        height=1.83,
        pads=[(-27.65, -108.96, 1.83, 1.83)],
    )
    out = merge_single_pad_pairs([a, b])
    twos = [c for c in out if c.pad_count == 2]
    assert len(twos) == 1, out
    assert abs(twos[0].x + 28.275) < 0.1


@pytest.mark.gerber_data
def test_ds2_pad_layer_and_ec_bodies():
    from pathlib import Path
    from gerber_ocr.pipeline import run_pipeline

    ds2 = run_pipeline(Path("/workspace/DS2L02196A"), do_ocr=False, cad=False)
    assert all(c.source in ("paste", "silk-body", "pads") for c in ds2.components)
    assert sum(1 for c in ds2.components if c.pad_count == 2) >= 80
    assert sum(1 for c in ds2.components if c.pad_count == 3) >= 8
    assert sum(1 for c in ds2.components if c.pad_count == 24) >= 6
    assert sum(1 for c in ds2.components if c.pad_count == 8) >= 6
    assert sum(1 for c in ds2.components if c.pad_count == 6) >= 6
    assert any(abs(c.x - 9.92) < 0.3 and abs(c.y - 4.61) < 0.3 and c.pad_count == 2 for c in ds2.components)
    bodies = [c for c in ds2.components if c.source == "silk-body" and c.pad_count == 2]
    assert len(bodies) >= 6
    assert any(abs(c.x - 26.67) < 0.2 and abs(c.y - 30.07) < 0.3 for c in bodies)


def test_split_l_shaped_and_grid_quads():
    l_pads = [
        (-0.84, 3.071, 0.8, 0.8),
        (-2.29, 3.071, 0.8, 0.8),
        (-2.32, 1.721, 0.8, 0.8),
        (-2.32, 0.271, 0.8, 0.8),
    ]
    grid_pads = [
        (3.946, 21.4, 0.85, 0.85),
        (2.44, 21.401, 0.81, 0.86),
        (3.92, 22.83, 0.8, 0.8),
        (2.47, 22.83, 0.8, 0.8),
    ]
    conn = _component_from_pads([(i * 1.27, 0.0, 0.8, 0.8) for i in range(4)], "paste")
    out = split_round_quads(
        [_component_from_pads(l_pads, "paste"), _component_from_pads(grid_pads, "paste"), conn]
    )
    twos = [c for c in out if c.pad_count == 2]
    assert len(twos) == 4, [(c.pad_count, c.width, c.height) for c in out]
    assert any(c.pad_count == 4 and max(c.width, c.height) >= 3.5 for c in out)


def test_merge_electrolytic_singles_just_over_3_6mm():
    a = Component(
        x=69.819,
        y=6.870,
        rotation=0,
        pad_count=1,
        width=1.65,
        height=1.60,
        pads=[(69.819, 6.870, 1.65, 1.60)],
    )
    b = Component(
        x=73.421,
        y=6.870,
        rotation=0,
        pad_count=1,
        width=1.65,
        height=1.60,
        pads=[(73.421, 6.870, 1.65, 1.60)],
    )
    out = merge_single_pad_pairs([a, b])
    twos = [c for c in out if c.pad_count == 2]
    assert len(twos) == 1, [(c.pad_count, c.x, c.y) for c in out]
    assert abs(twos[0].x - (69.819 + 73.421) / 2) < 0.05


def test_split_compact_led_quad_not_connector():
    from gerber_ocr.pads import _split_compact_pad_groups

    pads = [
        (0.0, 0.0, 1.4, 1.4),
        (1.4, 0.0, 1.4, 1.4),
        (0.1, 2.2, 2.2, 2.3),
        (1.5, 2.3, 2.2, 2.3),
    ]
    groups = _split_compact_pad_groups(pads, [list(range(4))])
    assert sorted(len(g) for g in groups) == [2, 2], groups


def test_connector_row_not_split_by_compact_rule():
    from gerber_ocr.pads import _split_compact_pad_groups

    pads = [(i * 1.27, 0.0, 0.85, 0.85) for i in range(4)]
    groups = _split_compact_pad_groups(pads, [list(range(4))])
    assert groups == [list(range(4))], groups

def test_merge_lamp_quads_joins_two_pairs():
    pads = [
        (0.0, 0.0, 1.5, 1.5),
        (2.8, 0.0, 1.5, 1.5),
        (0.0, 2.6, 1.5, 1.5),
        (2.8, 2.6, 1.5, 1.5),
    ]
    a = _component_from_pads(pads[:2], "paste")
    b = _component_from_pads(pads[2:], "paste")
    out = merge_lamp_quads([a, b])
    fours = [c for c in out if c.pad_count == 4]
    assert len(fours) == 1, [(c.pad_count, c.width, c.height) for c in out]
    assert looks_like_lamp_quad(pad_count=4, width=fours[0].width, height=fours[0].height)

def test_merge_lamp_quads_skips_111_neighbor_span():
    pads = [
        (0.0, 0.0, 0.9, 0.9),
        (1.6, 0.0, 0.9, 0.9),
        (0.0, 6.5, 0.9, 0.9),
        (1.6, 6.5, 0.9, 0.9),
    ]
    a = _component_from_pads(pads[:2], "paste")
    b = _component_from_pads(pads[2:], "paste")
    out = merge_lamp_quads([a, b])
    assert all(c.pad_count == 2 for c in out), [(c.pad_count, c.width, c.height) for c in out]
