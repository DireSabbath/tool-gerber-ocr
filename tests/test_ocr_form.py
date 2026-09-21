from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CS = ROOT / "desktop_win"
MAIN = (CS / "MainForm.cs").read_text(encoding="utf-8")
BOARD = (CS / "BoardPanel.cs").read_text(encoding="utf-8")
OCR = (CS / "OcrForm.cs").read_text(encoding="utf-8")
STRINGS = (CS / "Strings.cs").read_text(encoding="utf-8")
CLUSTER = (CS / "PadCluster.cs").read_text(encoding="utf-8")


def test_ocr_form_matches_yuhua_dialog():
    assert (CS / "OcrForm.cs").is_file()
    assert "class OcrForm" in OCR
    assert "Gv.OcrTitle" in OCR
    assert "Gv.PrevF1" in OCR
    assert "Gv.NextF2" in OCR
    assert "Gv.AutoMark" in OCR
    assert "Gv.RefdesLabel" in OCR
    assert "_auto.Checked = true" in OCR
    assert "CheckedChanged" in OCR
    assert "ShowLabels = _auto.Checked" in OCR
    assert "KickOcr" in OCR
    assert "Keys.F1" in OCR
    assert "Keys.F2" in OCR
    assert "BorrowPreview" in OCR
    assert "Dock = DockStyle.Bottom" in OCR
    assert "TrackBar _zoomBar" in OCR
    assert "Orientation.Vertical" in OCR
    assert "TickStyle.None" in OCR
    assert "_zoomBar.Width = 16" in OCR
    assert "SetScaleKeepCenter" in OCR
    assert "void SetScaleKeepCenter" in BOARD
    assert "KeepWorldUnderClient" in BOARD[BOARD.find("void SetScaleKeepCenter") :]
    assert STRINGS.count("位号OCR实时校正") == 1
    assert "自动标注" in STRINGS
    assert "上一个(F1)" in STRINGS
    assert "下一个(F2)" in STRINGS


def test_auto_mark_runs_silk_ocr_on_existing_coords():
    assert "item(file, Gv.OcrMenu, OpenOcrForm)" in MAIN
    assert "bar.Items.Add(ocr)" in MAIN
    assert "ocr.Click" in MAIN
    assert "void OpenOcrForm()" in MAIN
    assert "bool StartSilkOcr" in MAIN
    assert "finished?.Invoke()" in MAIN
    assert "Action? finished = null" in MAIN
    open_ocr = MAIN[MAIN.find("void OpenOcrForm") : MAIN.find("bool StartSilkOcr")]
    assert "Gv.NeedExtract" in open_ocr
    assert "_board.Parts.Count == 0" in open_ocr
    assert "dlg.BeginOcr()" in open_ocr
    assert open_ocr.find("BeginOcr") < open_ocr.find("ShowDialog")
    silk = MAIN[MAIN.find("bool StartSilkOcr") : MAIN.find("void PaintLayerSubItem")]
    assert "stage=ocr" in silk
    assert "ApplyPlcLive" in silk
    assert "live:" in silk
    assert "SilkOcrGerberPath" in MAIN
    kick = OCR[OCR.find("void KickOcr") : OCR.find("void OnAutoChanged")]
    assert "_startAutoOcr" in kick
    assert "SyncListNames" in kick
    assert "失败" in kick
    assert "未找到丝印层" in (ROOT / "gerber_ocr" / "__main__.py").read_text(encoding="utf-8")
    assert "public void BeginOcr()" in OCR
    auto = OCR[OCR.find("void OnAutoChanged") : OCR.find("void OnViewSel")]
    assert "ShowLabels = _auto.Checked" in auto
    assert "_src.ShowLabels = _auto.Checked" in auto
    assert "if (_auto.Checked && !_ocrDone)" in auto


def test_keep_one_panel_and_delete_selected():
    assert "int DeleteSelectedParts()" in BOARD
    assert "int KeepSelectedParts()" in BOARD
    assert "Parts.RemoveAll(p => p.Selected)" in BOARD
    assert "Parts.RemoveAll(p => !p.Selected)" in BOARD
    assert "Gv.DeleteSel" in MAIN
    assert "Gv.KeepOnePanel" in MAIN
    assert "Gv.ExtractPads" in MAIN
    assert "只保留选中拼板" in STRINGS
    assert "选焊盘提坐标" in STRINGS
    assert "框选一块拼板" in STRINGS
    assert "void DeleteSelParts()" in MAIN
    assert "void KeepSelParts()" in MAIN
    assert "void ExtractPadsFromSelection()" in MAIN
    assert "Keys.Delete" in MAIN[MAIN.find("ProcessCmdKey") :]
    ctx = MAIN[MAIN.find("ContextMenuStrip BoardContext") : MAIN.find("void OnToolFlash")]
    assert "m.Opening" in ctx
    assert "Gv.ExtractPads" in ctx
    assert "RightDragged" in MAIN
    assert "public bool RightDragged" in BOARD


def test_pad_cluster_groups_nearby_same_size():
    assert "static class PadCluster" in CLUSTER
    assert "CoordRangeMm = 4.0" in CLUSTER
    assert "LampPairRangeMm = 5.5" in CLUSTER
    assert "IcSpanMm = 16.0" in CLUSTER
    assert "MergeSoicRows" in CLUSTER
    assert "ExpandGullwingRow" in CLUSTER
    assert "FormatPadsXy" in MAIN
    assert "SilkOcrGerberPath" in MAIN
    assert "padCount == 2" in CLUSTER[CLUSTER.find("PackageRot") :]
    assert "dist > CoordRangeMm" in CLUSTER
    assert "maxdim * 1.6 + 0.35" in CLUSTER
    assert "similar ? thresh : 1.15" in CLUSTER
    assert "PadCluster.Group" in MAIN
    assert "PadCluster.Bounds" in MAIN
    assert "PadCluster.ExtractSame" in MAIN
    assert "0.05" in CLUSTER
    assert "ExtractSame" in CLUSTER
    assert "ExpandLampTemplate" in CLUSTER
    assert "选择相同焊盘" in CLUSTER
    assert "圆形灯板" in CLUSTER
    assert "sx / idx.Count" not in CLUSTER
    assert "(minX + maxX) / 2.0" in CLUSTER
    assert "void PadsObb(" in CLUSTER
    assert "PadsMainAngle" in CLUSTER
    assert "CompactFootprint" in CLUSTER
    assert "PairTolMm = 0.10" in CLUSTER
    assert "GroupByTemplate" in CLUSTER
    assert "TryFootprintTemplate" in CLUSTER
    assert "不把横向配对转成纵向" in CLUSTER
    assert "never 90" in CLUSTER

    pads = [
        _Pad(0.0, 0.0, 0.6, 0.7),
        _Pad(1.1, 0.0, 0.6, 0.7),
        _Pad(20.0, 20.0, 0.6, 0.7),
    ]
    groups = _group(pads)
    sizes = sorted(len(g) for g in groups)
    assert sizes == [1, 2]


def test_notched_chip_pads_pair_at_190mm():
    """YuHua blue box: 1.3×0.9 notched pads 1.90mm apart are one 2-pin part."""
    pads = [
        _Pad(0.0, 0.0, 1.3, 0.9),
        _Pad(0.0, 1.90, 1.3, 0.9),
        _Pad(20.0, 0.0, 1.3, 0.9),
        _Pad(20.0, 1.90, 1.3, 0.9),
    ]
    groups = _group(pads)
    assert sorted(len(g) for g in groups) == [2, 2]
    same = _extract_same(pads, boxed=[0, 1])
    assert len(same) == 2
    assert all(len(g) == 2 for g in same)
    assert all(_pair_axis(pads, g) == "V" for g in same)


def test_boxed_horizontal_pair_does_not_go_vertical():
    """YuHua 提取选择的相同焊盘坐标: keep the boxed axis, do not 90°-pair."""
    pads = [
        _Pad(0.0, 0.0, 0.9, 1.3),
        _Pad(1.90, 0.0, 0.9, 1.3),
        _Pad(0.0, 4.0, 1.3, 0.9),
        _Pad(0.0, 5.90, 1.3, 0.9),
        _Pad(10.0, 0.0, 0.9, 1.3),
        _Pad(11.90, 0.0, 0.9, 1.3),
    ]
    same = _extract_same(pads, boxed=[0, 1])
    assert len(same) == 2
    used = sorted(i for g in same for i in g)
    assert used == [0, 1, 4, 5]
    assert all(_pair_axis(pads, g) == "H" for g in same)


def test_notched_2x2_follows_boxed_axis_not_nearest():
    """Side-by-side vertical 1.3×0.9 chips: 1.78mm row is closer than 1.90mm pins."""
    pads = [
        _Pad(0.0, 0.0, 1.3, 0.9),
        _Pad(0.0, 1.90, 1.3, 0.9),
        _Pad(1.78, 0.0, 1.3, 0.9),
        _Pad(1.78, 1.90, 1.3, 0.9),
        _Pad(20.0, 0.0, 1.3, 0.9),
        _Pad(20.0, 1.90, 1.3, 0.9),
    ]
    vert = _extract_same(pads, boxed=[0, 1])
    assert len(vert) == 3
    assert all(_pair_axis(pads, g) == "V" for g in vert)
    horiz = _extract_same(pads, boxed=[0, 2])
    assert len(horiz) == 2
    assert all(_pair_axis(pads, g) == "H" for g in horiz)
    used_h = sorted(i for g in horiz for i in g)
    assert used_h == [0, 1, 2, 3]


class _Pad:
    def __init__(self, x, y, w, h):
        self.X, self.Y, self.W, self.H = x, y, w, h


def _group(pads):
    """Mirror PadCluster.Group thresholds for nearby similar pads."""
    n = len(pads)
    parent = list(range(n))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i, a in enumerate(pads):
        ai = max(abs(a.W) * abs(a.H), 1e-6)
        for j in range(i + 1, n):
            b = pads[j]
            dist = ((a.X - b.X) ** 2 + (a.Y - b.Y) ** 2) ** 0.5
            if dist > 4.0:
                continue
            aj = max(abs(b.W) * abs(b.H), 1e-6)
            similar = (
                min(abs(a.W), abs(b.W)) / max(abs(a.W), abs(b.W)) > 0.55
                and min(abs(a.H), abs(b.H)) / max(abs(a.H), abs(b.H)) > 0.55
            ) or (min(ai, aj) / max(ai, aj) > 0.45)
            maxdim = max(abs(a.W), abs(a.H), abs(b.W), abs(b.H))
            thresh = 1.15
            if similar:
                thresh = min(4.0, max(1.75, maxdim * 1.6 + 0.35))
            if dist <= (thresh if similar else 1.15):
                union(i, j)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())


def _material_id(w, h):
    a, b = abs(w), abs(h)
    if a > b:
        a, b = b, a
    return (round(a / 0.05), round(b / 0.05))


def _pair_axis(pads, g):
    a, b = pads[g[0]], pads[g[1]]
    return "H" if abs(a.X - b.X) >= abs(a.Y - b.Y) else "V"


def _footprint_template(pads, boxed):
    """YuHua extract: every boxed net is the footprint, mixed W/H allowed."""
    seen = set()
    idx = []
    for i in boxed:
        if i < 0 or i >= len(pads) or i in seen:
            continue
        seen.add(i)
        idx.append(i)
    tmpl = [pads[i] for i in idx]
    if len(tmpl) < 2:
        return None
    maxd = 0.0
    for i, a in enumerate(tmpl):
        for b in tmpl[i + 1 :]:
            maxd = max(maxd, ((a.X - b.X) ** 2 + (a.Y - b.Y) ** 2) ** 0.5)
    lim = 4.0
    if len(tmpl) == 2 and _material_id(tmpl[0].W, tmpl[0].H) != _material_id(tmpl[1].W, tmpl[1].H):
        lim = 5.5
    elif len(tmpl) >= 3:
        lim = 16.0
    if maxd > lim + 1e-6:
        return None
    mats = {_material_id(p.W, p.H) for p in tmpl}
    pool = [i for i, p in enumerate(pads) if _material_id(p.W, p.H) in mats]
    if len(pool) < len(tmpl):
        return None
    return tmpl, pool


def _group_by_template(pads, idxs, n, template, pair_tol=0.10):
    """Mirror PadCluster.GroupByTemplate: translation + 180°, never 90°."""
    origin = template[0]
    seed_mat = _material_id(origin.W, origin.H)
    offsets = [(template[k].X - origin.X, template[k].Y - origin.Y) for k in range(1, n)]
    slot_mat = [_material_id(template[k].W, template[k].H) for k in range(1, n)]
    used = set()
    groups = []
    for seed in idxs:
        if seed in used:
            continue
        if _material_id(pads[seed].W, pads[seed].H) != seed_mat:
            continue
        matched = None
        for rot in (1.0, -1.0):
            g = [seed]
            taken = {seed}
            ok = True
            for k, (ox, oy) in enumerate(offsets):
                tx = pads[seed].X + rot * ox
                ty = pads[seed].Y + rot * oy
                hit = None
                best = pair_tol
                want = slot_mat[k]
                for j in idxs:
                    if j in used or j in taken:
                        continue
                    if _material_id(pads[j].W, pads[j].H) != want:
                        continue
                    d = ((pads[j].X - tx) ** 2 + (pads[j].Y - ty) ** 2) ** 0.5
                    if d <= best:
                        best = d
                        hit = j
                if hit is None:
                    ok = False
                    break
                g.append(hit)
                taken.add(hit)
            if ok:
                matched = g
                break
        if matched is None:
            continue
        used.update(matched)
        groups.append(matched)
    return groups


def _group_same_size(pads, idxs, n, template=None):
    """Mirror PadCluster.GroupSameSize: template placement, else nearest N."""
    if n <= 0 or not idxs:
        return []
    if n == 1:
        return [[i] for i in idxs]
    if template is not None and len(template) == n:
        return _group_by_template(pads, idxs, n, template)
    pool = list(idxs)
    groups = []
    while len(pool) >= n:
        seed = pool[0]
        rest = pool[1:]
        rest.sort(
            key=lambda j: (
                (pads[seed].X - pads[j].X) ** 2 + (pads[seed].Y - pads[j].Y) ** 2,
                j,
            )
        )
        take = rest[: n - 1]
        g = [seed] + take
        groups.append(g)
        used = set(g)
        pool = [j for j in pool if j not in used]
    return groups


def _select_same(pads, boxed):
    """Mirror PadCluster.SelectSame: all pads matching any boxed MaterialId."""
    mats = {_material_id(pads[i].W, pads[i].H) for i in boxed}
    return [i for i, p in enumerate(pads) if _material_id(p.W, p.H) in mats]


def _roundish(p):
    mx, mn = max(abs(p.W), abs(p.H)), max(min(abs(p.W), abs(p.H)), 1e-9)
    return mx / mn <= 1.12


def _expand_lamp_template(pads, boxed):
    """Mirror PadCluster.ExpandLampTemplate: round↔elongated 2-pin LED."""
    from tests.test_yuhua_align import _extract_oblique

    seen = []
    for i in boxed:
        if i < 0 or i >= len(pads) or i in seen:
            continue
        seen.append(i)
    if not seen:
        return seen
    if len(seen) == 2 and _roundish(pads[seen[0]]) != _roundish(pads[seen[1]]):
        a, b = pads[seen[0]], pads[seen[1]]
        if ((a.X - b.X) ** 2 + (a.Y - b.Y) ** 2) ** 0.5 <= 5.5:
            return seen
    seed = next((i for i in seen if _roundish(pads[i])), seen[0])
    a = pads[seed]
    want_round = not _roundish(a)
    cands = []
    for j, b in enumerate(pads):
        if j == seed:
            continue
        d = ((a.X - b.X) ** 2 + (a.Y - b.Y) ** 2) ** 0.5
        if d > 5.5:
            continue
        if _roundish(b) != want_round:
            continue
        cands.append((j, d, _material_id(a.W, a.H) != _material_id(b.W, b.H)))
    if not cands:
        for j, b in enumerate(pads):
            if j == seed:
                continue
            d = ((a.X - b.X) ** 2 + (a.Y - b.Y) ** 2) ** 0.5
            if d <= 5.5:
                cands.append((j, d, _material_id(a.W, a.H) != _material_id(b.W, b.H)))
    if not cands:
        return [seed]
    best = None
    best_n = -1
    best_d = 9e9
    best_mixed = False
    for j, d, mixed in cands:
        trial = _extract_oblique(pads, boxed=[seed, j], algo=2)
        n = sum(1 for g in trial if len(g) >= 2)
        better = n > best_n or (n == best_n and mixed and not best_mixed) or (
            n == best_n and mixed == best_mixed and d < best_d
        )
        if not better:
            continue
        best, best_n, best_d, best_mixed = j, n, d, mixed
    if best is None:
        return [seed]
    return [seed, best]


def _gullwing(p):
    w, h = abs(p.W), abs(p.H)
    mn, mx = min(w, h), max(w, h)
    return mn <= 0.85 and mx / max(mn, 1e-6) >= 1.65


def _expand_gullwing_row(pads, pool, template):
    if template is None or not (3 <= len(template) < 8):
        return template
    if any(not _gullwing(p) for p in template):
        return template
    xs = [p.X for p in template]
    ys = [p.Y for p in template]
    horiz = (max(xs) - min(xs)) >= (max(ys) - min(ys))
    if horiz and max(ys) - min(ys) > 1.8:
        return template
    if not horiz and max(xs) - min(xs) > 1.8:
        return template
    along = sorted(xs if horiz else ys)
    gaps = [along[i] - along[i - 1] for i in range(1, len(along)) if along[i] - along[i - 1] > 0.4]
    if not gaps:
        return template
    gaps.sort()
    pitch = gaps[len(gaps) // 2]
    if not (0.7 <= pitch <= 2.2):
        return template
    line = sum(ys if horiz else xs) / len(template)
    expanded = list(template)
    used = set()
    for t in template:
        best, best_d = None, 0.15
        for i in pool:
            if i in used:
                continue
            d = ((pads[i].X - t.X) ** 2 + (pads[i].Y - t.Y) ** 2) ** 0.5
            if d < best_d:
                best, best_d = i, d
        if best is not None:
            used.add(best)
    start = along[0]
    k = 0
    while k < 8 and len(expanded) < 8:
        pos = start + k * pitch
        k += 1
        if any(abs((p.X if horiz else p.Y) - pos) <= 0.25 for p in expanded):
            continue
        hit, hit_d = None, 0.35
        for i in pool:
            if i in used or not _gullwing(pads[i]):
                continue
            if _material_id(pads[i].W, pads[i].H) != _material_id(template[0].W, template[0].H):
                continue
            a = pads[i].X if horiz else pads[i].Y
            b = pads[i].Y if horiz else pads[i].X
            if abs(a - pos) > 0.25 or abs(b - line) > 0.40:
                continue
            d = abs(a - pos)
            if d < hit_d:
                hit, hit_d = i, d
        if hit is None:
            continue
        used.add(hit)
        expanded.append(pads[hit])
    return expanded


def _is_soic_row(pads, idx):
    if not (3 <= len(idx) <= 8):
        return False
    if any(not _gullwing(pads[i]) for i in idx):
        return False
    xs = [pads[i].X for i in idx]
    ys = [pads[i].Y for i in idx]
    spanx, spany = max(xs) - min(xs), max(ys) - min(ys)
    return (spanx >= 2.8 and spany <= 1.8) or (spany >= 2.8 and spanx <= 1.8)


def _merge_soic_rows(pads, groups):
    if not groups or len(groups) < 2:
        return groups
    rows, rest = [], []
    for g in groups:
        (rows if _is_soic_row(pads, g) else rest).append(g)
    if len(rows) < 2:
        return groups
    used = set()
    out = []
    for i, ga in enumerate(rows):
        if i in used:
            continue
        axs = [pads[k].X for k in ga]
        ays = [pads[k].Y for k in ga]
        a_h = max(axs) - min(axs) >= max(ays) - min(ays)
        a_perp = sum(ays) / len(ays) if a_h else sum(axs) / len(axs)
        a_along = sum(axs) / len(axs) if a_h else sum(ays) / len(ays)
        best = None
        for j in range(i + 1, len(rows)):
            if j in used:
                continue
            gb = rows[j]
            if len(gb) != len(ga):
                continue
            bxs = [pads[k].X for k in gb]
            bys = [pads[k].Y for k in gb]
            b_h = max(bxs) - min(bxs) >= max(bys) - min(bys)
            if a_h != b_h:
                continue
            b_perp = sum(bys) / len(bys) if b_h else sum(bxs) / len(bxs)
            b_along = sum(bxs) / len(bxs) if b_h else sum(bys) / len(bys)
            gap, align = abs(a_perp - b_perp), abs(a_along - b_along)
            if gap < 4.2 or gap > 7.5 or align > 1.2:
                continue
            if best is None or gap < best[0]:
                best = (gap, j)
        used.add(i)
        if best is None:
            out.append(ga)
            continue
        used.add(best[1])
        out.append(ga + rows[best[1]])
    out.extend(rest)
    return out


def _extract_same(pads, boxed):
    """Mirror PadCluster.ExtractSame: boxed nets are the footprint, mixed W/H ok."""
    foot = _footprint_template(pads, boxed)
    if foot is not None:
        template, pool = foot
        template = _expand_gullwing_row(pads, pool, template)
        return _merge_soic_rows(pads, _group_by_template(pads, pool, len(template), template))
    freq = {}
    seed = boxed[0]
    best = -1
    for i in boxed:
        key = _material_id(pads[i].W, pads[i].H)
        freq[key] = freq.get(key, 0) + 1
        if freq[key] > best:
            best = freq[key]
            seed = i
            best_key = key
    same_boxed = [i for i in boxed if _material_id(pads[i].W, pads[i].H) == best_key]
    boxed_pads = [pads[i] for i in same_boxed]
    local = _group(boxed_pads)
    if len(local) <= 1:
        n = max(1, len(same_boxed) if len(local) == 0 else len(local[0]))
    else:
        sizes = [len(g) for g in local]
        n = min(set(sizes), key=lambda k: (-sizes.count(k), k))
    if n <= 1 and 2 <= len(boxed_pads) <= 4:
        maxd = 0.0
        for i, a in enumerate(boxed_pads):
            for b in boxed_pads[i + 1 :]:
                maxd = max(maxd, ((a.X - b.X) ** 2 + (a.Y - b.Y) ** 2) ** 0.5)
        if maxd <= 4.0 + 1e-6:
            n = len(boxed_pads)
    pool = [i for i, p in enumerate(pads) if _material_id(p.W, p.H) == best_key]
    template = None
    for g in local:
        if len(g) == n:
            template = [boxed_pads[i] for i in g]
            break
    if template is None and len(boxed_pads) >= n:
        template = boxed_pads[:n]
    if template is not None:
        template = _expand_gullwing_row(pads, pool, template)
        n = len(template)
    return _merge_soic_rows(pads, _group_same_size(pads, pool, n, template))


def test_extract_same_pads_fills_other_panel():
    pads = [
        _Pad(0.0, 0.0, 0.5, 0.4),
        _Pad(1.2, 0.0, 0.5, 0.4),
        _Pad(20.0, 0.0, 0.5, 0.4),
        _Pad(21.2, 0.0, 0.5, 0.4),
        _Pad(40.0, 0.0, 1.2, 1.2),
    ]
    groups = _extract_same(pads, boxed=[0, 1])
    assert len(groups) == 2
    assert all(len(g) == 2 for g in groups)
    used = sorted(i for g in groups for i in g)
    assert used == [0, 1, 2, 3]


def test_boxed_085_pads_at_221mm_are_one_two_pin() -> None:
    """YHBomCad CoordinateRange=4: DS2 0.85mm paste pads 2.21mm apart are one part."""
    pads = [
        _Pad(9.030, 11.374, 0.85, 0.85),
        _Pad(7.430, 12.897, 0.85, 0.85),
        _Pad(9.030, 31.374, 0.85, 0.85),
        _Pad(7.430, 32.897, 0.85, 0.85),
        _Pad(40.0, 40.0, 0.85, 0.85),
    ]
    groups = _extract_same(pads, boxed=[0, 1])
    assert all(len(g) == 2 for g in groups)
    used = sorted(i for g in groups for i in g)
    assert used == [0, 1, 2, 3]


def test_boxed_16mm_pads_at_355mm_are_one_two_pin() -> None:
    pads = [
        _Pad(0.0, 0.0, 1.6, 1.6),
        _Pad(3.55, 0.0, 1.6, 1.6),
        _Pad(20.0, 0.0, 1.6, 1.6),
        _Pad(23.55, 0.0, 1.6, 1.6),
    ]
    groups = _extract_same(pads, boxed=[0, 1])
    assert len(groups) == 2
    assert all(len(g) == 2 for g in groups)


def test_polarized_led_mixed_pad_sizes_are_one_part() -> None:
    """YuHua boxed nets are the footprint: LED anode/cathode may differ in size."""
    pads = [
        _Pad(0.0, 0.0, 1.2, 1.2),
        _Pad(2.0, 0.0, 0.7, 0.7),
        _Pad(20.0, 0.0, 1.2, 1.2),
        _Pad(22.0, 0.0, 0.7, 0.7),
        _Pad(0.0, 20.0, 1.2, 1.2),
        _Pad(0.0, 22.0, 0.7, 0.7),
        _Pad(40.0, 40.0, 1.2, 1.2),
    ]
    groups = _extract_same(pads, boxed=[0, 1])
    assert all(len(g) == 2 for g in groups)
    used = sorted(i for g in groups for i in g)
    assert used == [0, 1, 2, 3]
    from gerber_ocr.pad_geom import pads_obb

    ox, oy, _w, _h, _a = pads_obb(
        [(pads[i].X, pads[i].Y, pads[i].W, pads[i].H) for i in groups[0]]
    )
    assert abs(ox - 1.0) < 0.3
    assert abs(oy - 0.0) < 0.3


def test_extract_same_ignores_other_pad_size():
    pads = [
        _Pad(0.0, 0.0, 0.5, 0.4),
        _Pad(1.2, 0.0, 0.5, 0.4),
        _Pad(0.0, 3.0, 1.6, 0.6),
        _Pad(2.0, 3.0, 1.6, 0.6),
        _Pad(4.0, 3.0, 1.6, 0.6),
        _Pad(6.0, 3.0, 1.6, 0.6),
    ]
    groups = _extract_same(pads, boxed=[0, 1])
    assert len(groups) == 1
    assert sorted(groups[0]) == [0, 1]
    ic = _extract_same(pads, boxed=[2, 3, 4, 5])
    assert len(ic) == 1
    assert sorted(ic[0]) == [2, 3, 4, 5]


def _ds2_soic8(dx=0.0, dy=0.0):
    xs = [5.95, 7.22, 8.49, 9.76]
    top = [_Pad(x + dx, 27.28 + dy, 0.66, 1.5) for x in xs]
    bot = [_Pad(x + dx, 21.82 + dy, 0.66, 1.5) for x in xs]
    return top + bot


def test_boxed_soic8_stays_eight_pads_not_two_rows():
    """DS2 U5T: 0.66×1.5 hex, 1.27mm pitch, 5.50mm row gap. 4mm cap used to split 4+4."""
    pads = _ds2_soic8() + _ds2_soic8(dx=97.5)
    groups = _extract_same(pads, boxed=list(range(8)))
    assert len(groups) == 2, groups
    assert all(len(g) == 8 for g in groups), groups
    used = sorted(i for g in groups for i in g)
    assert used == list(range(16))


def test_boxed_soic_one_row_merges_facing_row():
    pads = _ds2_soic8() + _ds2_soic8(dx=97.5)
    groups = _extract_same(pads, boxed=[0, 1, 2, 3])
    assert all(len(g) == 8 for g in groups), groups
    assert len(groups) == 2


def test_boxed_soic_three_pads_expand_then_merge():
    """Marquee 3 of 4 pins on a SOIC row still becomes the 8-pin package."""
    pads = _ds2_soic8() + _ds2_soic8(dx=97.5)
    groups = _extract_same(pads, boxed=[0, 1, 2])
    assert all(len(g) == 8 for g in groups), groups


def test_round_q3_rows_are_not_merged_as_soic():
    pads = [
        _Pad(0.0, 0.0, 0.8, 0.8),
        _Pad(1.27, 0.0, 0.8, 0.8),
        _Pad(2.54, 0.0, 0.8, 0.8),
        _Pad(0.0, 5.5, 0.8, 0.8),
        _Pad(1.27, 5.5, 0.8, 0.8),
        _Pad(2.54, 5.5, 0.8, 0.8),
        _Pad(20.0, 0.0, 0.8, 0.8),
        _Pad(21.27, 0.0, 0.8, 0.8),
        _Pad(22.54, 0.0, 0.8, 0.8),
        _Pad(20.0, 5.5, 0.8, 0.8),
        _Pad(21.27, 5.5, 0.8, 0.8),
        _Pad(22.54, 5.5, 0.8, 0.8),
    ]
    groups = _extract_same(pads, boxed=[0, 1, 2])
    assert all(len(g) == 3 for g in groups), groups
    assert len(groups) == 4
