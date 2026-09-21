using System;
using System.Collections.Generic;

namespace GerberOcr.Desktop;

/// <summary>
/// YuHua 框选相同焊盘：只用闪烁/区域焊盘（不要走线），用框里的整只封装当样板
/// （极性灯珠两脚可以不同尺寸，不可按「相同物料」丢掉一脚），再在整层上按
/// 样板相对位置提取。对齐「提取选择的相同焊盘坐标」：平移 + 180°，不把横向配对转成纵向
/// （90°/斜角度走「提取斜角度相同焊盘」）。中心为焊盘外形 AABB。
/// </summary>
static class PadCluster
{
    /// <summary>YHBomCad.ini CoordinateRange: max mm for two same-size pads of one part.</summary>
    public const double CoordRangeMm = 4.0;
    /// <summary>
    /// Mixed-size lamp LED pin pitch can sit just over CoordinateRange=4
    /// (2mm round + rect ≈ 3.95–5mm). Same-size chips stay at 4mm.
    /// </summary>
    public const double LampPairRangeMm = 5.5;
    /// <summary>
    /// Boxed n≥3 IC/SOIC/button: YuHua uses every boxed net as the footprint.
    /// DS2 SOIC-8 0.66×1.5 hex pads: row gap 5.50mm, max pairwise 6.66mm,
    /// over CoordinateRange=4 so a 4mm cap split 8 pins into two 4-pad (or
    /// 3-pad) CAD boxes and silk U5T never attached.
    /// </summary>
    public const double IcSpanMm = 16.0;
    /// <summary>
    /// Position slop when placing the boxed template. Tighter than AllowableValue=0.2
    /// so a 1.78mm row neighbor is not treated as the 1.90mm pin pitch.
    /// </summary>
    public const double PairTolMm = 0.10;
    /// <summary>GerViewConfig 斜角度误差 0.02°.</summary>
    public const double AngleErrorDeg = 0.02;
    public static List<List<int>> Group(IList<GraphicPad> pads)
    {
        int n = pads.Count;
        var groups = new List<List<int>>();
        if (n == 0)
            return groups;
        var parent = new int[n];
        var rank = new int[n];
        for (int i = 0; i < n; i++)
            parent[i] = i;

        int Find(int a)
        {
            while (parent[a] != a)
            {
                parent[a] = parent[parent[a]];
                a = parent[a];
            }
            return a;
        }

        void Union(int a, int b)
        {
            int ra = Find(a), rb = Find(b);
            if (ra == rb)
                return;
            if (rank[ra] < rank[rb])
                parent[ra] = rb;
            else if (rank[ra] > rank[rb])
                parent[rb] = ra;
            else
            {
                parent[rb] = ra;
                rank[ra]++;
            }
        }

        const double cell = 4.0;
        var grid = new Dictionary<long, List<int>>();
        for (int i = 0; i < n; i++)
        {
            int gx = (int)Math.Floor(pads[i].X / cell);
            int gy = (int)Math.Floor(pads[i].Y / cell);
            long key = ((long)gx << 32) ^ (uint)gy;
            if (!grid.TryGetValue(key, out var bucket))
            {
                bucket = new List<int>();
                grid[key] = bucket;
            }
            bucket.Add(i);
        }

        for (int i = 0; i < n; i++)
        {
            var a = pads[i];
            int gx = (int)Math.Floor(a.X / cell);
            int gy = (int)Math.Floor(a.Y / cell);
            double ai = Math.Max(Math.Abs(a.W) * Math.Abs(a.H), 1e-6);
            for (int dx = -1; dx <= 1; dx++)
            {
                for (int dy = -1; dy <= 1; dy++)
                {
                    long key = ((long)(gx + dx) << 32) ^ (uint)(gy + dy);
                    if (!grid.TryGetValue(key, out var bucket))
                        continue;
                    foreach (int j in bucket)
                    {
                        if (j <= i)
                            continue;
                        var b = pads[j];
                        double dist = Math.Sqrt((a.X - b.X) * (a.X - b.X) + (a.Y - b.Y) * (a.Y - b.Y));
                        if (dist > CoordRangeMm)
                            continue;
                        double aj = Math.Max(Math.Abs(b.W) * Math.Abs(b.H), 1e-6);
                        bool similar =
                            (Math.Min(Math.Abs(a.W), Math.Abs(b.W)) / Math.Max(Math.Abs(a.W), Math.Abs(b.W)) > 0.55
                             && Math.Min(Math.Abs(a.H), Math.Abs(b.H)) / Math.Max(Math.Abs(a.H), Math.Abs(b.H)) > 0.55)
                            || (Math.Min(ai, aj) / Math.Max(ai, aj) > 0.45);
                        double maxdim = Math.Max(Math.Max(Math.Abs(a.W), Math.Abs(a.H)), Math.Max(Math.Abs(b.W), Math.Abs(b.H)));
                        double thresh = 1.15;
                        if (similar)
                            thresh = Math.Min(CoordRangeMm, Math.Max(1.75, maxdim * 1.6 + 0.35));
                        if (dist <= (similar ? thresh : 1.15))
                            Union(i, j);
                    }
                }
            }
        }

        var map = new Dictionary<int, List<int>>();
        for (int i = 0; i < n; i++)
        {
            int r = Find(i);
            if (!map.TryGetValue(r, out var g))
            {
                g = new List<int>();
                map[r] = g;
            }
            g.Add(i);
        }
        groups.AddRange(map.Values);
        return groups;
    }

    public static void Bounds(
        IList<GraphicPad> pads,
        IList<int> idx,
        out double x,
        out double y,
        out double w,
        out double h,
        out double rot)
    {
        PadsObb(pads, idx, out x, out y, out w, out h, out rot);
        rot = PackageRot(idx.Count, w, h, rot);
    }

    /// <summary>
    /// YuHua「应用焊盘中心坐标」: AABB of pad extents, not centroid of
    /// flash centers. Angle is PCA of pad centers (pads_obb / pads_main_angle).
    /// </summary>
    public static void PadsObb(
        IList<GraphicPad> pads,
        IList<int> idx,
        out double x,
        out double y,
        out double w,
        out double h,
        out double rot)
    {
        x = 0;
        y = 0;
        w = 0.4;
        h = 0.4;
        rot = 0;
        if (idx.Count == 0)
            return;
        if (idx.Count == 1)
        {
            var p = pads[idx[0]];
            if (p.Pts == null || p.Pts.Length < 3)
            {
                x = p.X;
                y = p.Y;
                w = Math.Max(Math.Abs(p.W), 0.05);
                h = Math.Max(Math.Abs(p.H), 0.05);
                rot = PadsMainAngle(pads, idx);
                return;
            }
        }
        double minX = 1e18, minY = 1e18, maxX = -1e18, maxY = -1e18;
        var corners = new List<PointD>();
        foreach (int i in idx)
        {
            var p = pads[i];
            if (p.Pts != null && p.Pts.Length >= 3)
            {
                foreach (var pt in p.Pts)
                    corners.Add(pt);
            }
            else
            {
                double hw = Math.Max(Math.Abs(p.W), 0.05) / 2.0;
                double hh = Math.Max(Math.Abs(p.H), 0.05) / 2.0;
                corners.Add(new PointD(p.X - hw, p.Y - hh));
                corners.Add(new PointD(p.X + hw, p.Y - hh));
                corners.Add(new PointD(p.X + hw, p.Y + hh));
                corners.Add(new PointD(p.X - hw, p.Y + hh));
            }
        }
        foreach (var c in corners)
        {
            minX = Math.Min(minX, c.X);
            minY = Math.Min(minY, c.Y);
            maxX = Math.Max(maxX, c.X);
            maxY = Math.Max(maxY, c.Y);
        }
        if (idx.Count == 2)
        {
            // 两脚灯珠坐标在两焊盘中点，不要落在较大圆盘 AABB 上。
            x = (pads[idx[0]].X + pads[idx[1]].X) / 2.0;
            y = (pads[idx[0]].Y + pads[idx[1]].Y) / 2.0;
        }
        else
        {
            x = (minX + maxX) / 2.0;
            y = (minY + maxY) / 2.0;
        }
        rot = PadsMainAngle(pads, idx);
        double rad = rot * Math.PI / 180.0;
        double ca = Math.Cos(rad), sa = Math.Sin(rad);
        double rminX = 1e18, rminY = 1e18, rmaxX = -1e18, rmaxY = -1e18;
        foreach (var c in corners)
        {
            double rx = (c.X - x) * ca + (c.Y - y) * sa;
            double ry = -(c.X - x) * sa + (c.Y - y) * ca;
            rminX = Math.Min(rminX, rx);
            rminY = Math.Min(rminY, ry);
            rmaxX = Math.Max(rmaxX, rx);
            rmaxY = Math.Max(rmaxY, ry);
        }
        w = Math.Max(rmaxX - rminX, 0.05);
        h = Math.Max(rmaxY - rminY, 0.05);
    }

    static double PadsMainAngle(IList<GraphicPad> pads, IList<int> idx)
    {
        int n = idx.Count;
        if (n < 2)
        {
            if (n == 1)
            {
                var p = pads[idx[0]];
                double pw = Math.Abs(p.W), ph = Math.Abs(p.H);
                if (Math.Abs(pw - ph) < 1e-6)
                    return 0;
                return pw >= ph ? 0 : 90;
            }
            return 0;
        }
        double cx = 0, cy = 0;
        foreach (int i in idx)
        {
            cx += pads[i].X;
            cy += pads[i].Y;
        }
        cx /= n;
        cy /= n;
        double sxx = 0, syy = 0, sxy = 0;
        double xmin = pads[idx[0]].X, xmax = xmin, ymin = pads[idx[0]].Y, ymax = ymin;
        foreach (int i in idx)
        {
            double px = pads[i].X, py = pads[i].Y;
            double dx = px - cx, dy = py - cy;
            sxx += dx * dx;
            syy += dy * dy;
            sxy += dx * dy;
            xmin = Math.Min(xmin, px);
            xmax = Math.Max(xmax, px);
            ymin = Math.Min(ymin, py);
            ymax = Math.Max(ymax, py);
        }
        double denom = Math.Max(Math.Max(sxx, syy), 1e-12);
        double ang;
        if (Math.Abs(sxx - syy) / denom < 0.2 && Math.Abs(sxy) < 0.2 * denom)
            ang = (xmax - xmin) >= (ymax - ymin) ? 0.0 : 90.0;
        else
        {
            ang = 0.5 * Math.Atan2(2.0 * sxy, sxx - syy) * 180.0 / Math.PI;
            ang %= 180.0;
            if (ang < 0)
                ang += 180.0;
        }
        double obbCx = (xmin + xmax) / 2.0;
        double obbCy = (ymin + ymax) / 2.0;
        double aMainPos = 0, aMainNeg = 0, aPerpPos = 0, aPerpNeg = 0, aTlBr = 0, aTrBl = 0;
        double rad = ang * Math.PI / 180.0;
        double ca = Math.Cos(rad), sa = Math.Sin(rad);
        double scale = Math.Max(Math.Max(Math.Abs(xmax), Math.Abs(xmin)), Math.Max(Math.Abs(ymax), Math.Abs(ymin)));
        scale = Math.Max(scale, 1.0);
        double projTol = scale * 1e-12;
        foreach (int i in idx)
        {
            var p = pads[i];
            double area = Math.Abs(p.W) * Math.Abs(p.H);
            double dx = p.X - cx, dy = p.Y - cy;
            double projMain = dx * ca + dy * sa;
            if (projMain > projTol)
                aMainPos += area;
            else if (projMain < -projTol)
                aMainNeg += area;
            double projPerp = -dx * sa + dy * ca;
            if (projPerp > projTol)
                aPerpPos += area;
            else if (projPerp < -projTol)
                aPerpNeg += area;
            if (n == 4)
            {
                bool isLeft = p.X < obbCx;
                bool isTop = p.Y > obbCy;
                if ((isLeft && isTop) || (!isLeft && !isTop))
                    aTlBr += area;
                else
                    aTrBl += area;
            }
        }
        double offset = 0;
        bool hasAsym = false;
        if (aMainPos < aMainNeg)
        {
            offset = 180;
            hasAsym = true;
        }
        else if (aMainPos > aMainNeg)
            hasAsym = true;
        else if (aPerpPos < aPerpNeg)
        {
            offset = 180;
            hasAsym = true;
        }
        else if (aPerpNeg < aPerpPos)
            hasAsym = true;
        else if (aMainPos == aMainNeg && n == 4 && aTlBr != aTrBl)
        {
            offset = 180;
            hasAsym = true;
        }
        if (offset == 0 && !hasAsym)
        {
            if (Math.Abs(ang) > 10 && Math.Abs(ang - 90) > 10 && Math.Abs(ang - 180) > 10)
                offset = 180;
        }
        if (offset != 0)
        {
            ang = (ang + offset) % 360.0;
            if (ang < 0)
                ang += 360.0;
        }
        return ang;
    }

    public static long MaterialId(double w, double h)
    {
        double a = Math.Abs(w), b = Math.Abs(h);
        if (a > b)
        {
            double t = a;
            a = b;
            b = t;
        }
        int ia = (int)Math.Round(a / 0.05);
        int ib = (int)Math.Round(b / 0.05);
        return ((long)ia << 32) ^ (uint)ib;
    }

    public static bool SameMaterial(GraphicPad a, GraphicPad b) =>
        MaterialId(a.W, a.H) == MaterialId(b.W, b.H);

    /// <summary>
    /// YuHua extract uses every boxed net as the footprint. Polarized LED
    /// anode/cathode often differ in W/H; dropping the smaller pad made N=1
    /// and put a coordinate on every same-size pad instead of the pair center.
    /// </summary>
    static bool TryFootprintTemplate(
        IList<GraphicPad> layer,
        IList<int> boxed,
        out List<GraphicPad> template,
        out List<int> pool)
    {
        template = new List<GraphicPad>();
        pool = new List<int>();
        var seen = new HashSet<int>();
        foreach (int i in boxed)
        {
            if (i < 0 || i >= layer.Count || !seen.Add(i))
                continue;
            template.Add(layer[i]);
        }
        if (template.Count < 2 || !CompactFootprint(template))
            return false;
        var mats = new HashSet<long>();
        foreach (var p in template)
            mats.Add(MaterialId(p.W, p.H));
        for (int i = 0; i < layer.Count; i++)
        {
            if (mats.Contains(MaterialId(layer[i].W, layer[i].H)))
                pool.Add(i);
        }
        return pool.Count >= template.Count;
    }

    public static List<List<int>> ExtractSame(IList<GraphicPad> layer, IList<int> boxed)
    {
        var outg = new List<List<int>>();
        if (layer == null || boxed == null || boxed.Count == 0 || layer.Count == 0)
            return outg;
        if (TryFootprintTemplate(layer, boxed, out var footprint, out var footPool))
        {
            footprint = ExpandGullwingRow(layer, footPool, footprint);
            return MergeSoicRows(layer, GroupByTemplate(layer, footPool, footprint.Count, footprint));
        }
        int seed = DominantBoxed(layer, boxed);
        if (seed < 0)
            return outg;
        long key = MaterialId(layer[seed].W, layer[seed].H);
        var sameBoxed = new List<int>();
        foreach (int i in boxed)
        {
            if (i < 0 || i >= layer.Count)
                continue;
            if (MaterialId(layer[i].W, layer[i].H) == key)
                sameBoxed.Add(i);
        }
        if (sameBoxed.Count == 0)
            return outg;
        var boxedPads = new List<GraphicPad>(sameBoxed.Count);
        foreach (int i in sameBoxed)
            boxedPads.Add(layer[i]);
        var local = Group(boxedPads);
        int n = InferPadCount(local, boxedPads);
        var template = TemplatePads(boxedPads, local, n);
        var pool = new List<int>();
        for (int i = 0; i < layer.Count; i++)
        {
            if (MaterialId(layer[i].W, layer[i].H) == key)
                pool.Add(i);
        }
        template = ExpandGullwingRow(layer, pool, template);
        n = template == null ? n : template.Count;
        return MergeSoicRows(layer, GroupSameSize(layer, pool, n, template));
    }

    /// <summary>
    /// YuHua「选择相同焊盘」: highlight every pad whose unordered W/H matches
    /// any boxed pad (算法3 MaterialId). This is not ExtractSame — treating a
    /// 3×4 grid as one footprint dropped a leftover column/row (12→9).
    /// Boxed pads are always kept.
    /// </summary>
    public static List<int> SelectSame(IList<GraphicPad> layer, IList<int> boxed)
    {
        var hit = new List<int>();
        if (layer == null || boxed == null || boxed.Count == 0 || layer.Count == 0)
            return hit;
        var mats = new HashSet<long>();
        var keep = new HashSet<int>();
        foreach (int i in boxed)
        {
            if (i < 0 || i >= layer.Count)
                continue;
            mats.Add(MaterialId(layer[i].W, layer[i].H));
            keep.Add(i);
        }
        if (mats.Count == 0)
            return hit;
        for (int i = 0; i < layer.Count; i++)
        {
            if (keep.Contains(i) || mats.Contains(MaterialId(layer[i].W, layer[i].H)))
                hit.Add(i);
        }
        return hit;
    }

    /// <summary>
    /// YuHua「圆形灯板」: always a 2-pin LED template — round pad + elongated
    /// pad. Boxing every 2mm circle used to ExtractOblique as N=1 (coord on
    /// the circle, angle 0). Prefer opposite shape over max copy-count.
    /// </summary>
    public static List<int> ExpandLampTemplate(IList<GraphicPad> layer, IList<int> boxed)
    {
        var picked = new List<int>();
        if (layer == null || boxed == null)
            return picked;
        var seen = new HashSet<int>();
        foreach (int i in boxed)
        {
            if (i < 0 || i >= layer.Count || !seen.Add(i))
                continue;
            picked.Add(i);
        }
        if (picked.Count == 0)
            return picked;
        if (picked.Count == 2 && LampMateShape(layer[picked[0]], layer[picked[1]]))
        {
            if (Dist(layer[picked[0]], layer[picked[1]]) <= LampPairRangeMm)
                return picked;
        }
        int seed = -1;
        foreach (int i in picked)
        {
            if (Roundish(layer[i]))
            {
                seed = i;
                break;
            }
        }
        if (seed < 0)
            seed = picked[0];
        int mate = BestLampMate(layer, seed);
        if (mate < 0)
            return new List<int> { seed };
        return new List<int> { seed, mate };
    }

    static int BestLampMate(IList<GraphicPad> layer, int seed)
    {
        var a = layer[seed];
        bool wantRound = !Roundish(a);
        var cands = new List<int>();
        var dist = new Dictionary<int, double>();
        for (int j = 0; j < layer.Count; j++)
        {
            if (j == seed)
                continue;
            var b = layer[j];
            double d = Dist(a, b);
            if (d > LampPairRangeMm)
                continue;
            if (Roundish(b) != wantRound)
                continue;
            cands.Add(j);
            dist[j] = d;
        }
        if (cands.Count == 0)
        {
            for (int j = 0; j < layer.Count; j++)
            {
                if (j == seed)
                    continue;
                double d = Dist(a, layer[j]);
                if (d > LampPairRangeMm)
                    continue;
                cands.Add(j);
                dist[j] = d;
            }
        }
        if (cands.Count == 0)
            return -1;
        int best = -1;
        int bestN = -1;
        double bestD = LampPairRangeMm + 1;
        bool bestMixed = false;
        foreach (int j in cands)
        {
            bool mixed = !SameMaterial(a, layer[j]);
            var trial = ExtractOblique(layer, new List<int> { seed, j }, 2);
            int n = 0;
            foreach (var g in trial)
            {
                if (g.Count >= 2)
                    n++;
            }
            bool better = n > bestN
                || (n == bestN && mixed && !bestMixed)
                || (n == bestN && mixed == bestMixed && dist[j] < bestD);
            if (!better)
                continue;
            best = j;
            bestN = n;
            bestD = dist[j];
            bestMixed = mixed;
        }
        return best;
    }

    static double Dist(GraphicPad a, GraphicPad b)
    {
        double dx = a.X - b.X, dy = a.Y - b.Y;
        return Math.Sqrt(dx * dx + dy * dy);
    }

    static bool Roundish(GraphicPad p)
    {
        double a = Math.Abs(p.W), b = Math.Abs(p.H);
        double mx = Math.Max(a, b), mn = Math.Max(Math.Min(a, b), 1e-9);
        return mx / mn <= 1.12;
    }

    static bool LampMateShape(GraphicPad a, GraphicPad b) =>
        Roundish(a) != Roundish(b);

    /// <summary>
    /// YuHua 提取斜角度相同焊盘坐标. algo=1: 90° multiples of the boxed
    /// template (0/90/180/270). algo=2: any rotation that maps the template
    /// onto unused same-size pads (斜角度误差 0.02° when snapping).
    /// </summary>
    public static List<List<int>> ExtractOblique(IList<GraphicPad> layer, IList<int> boxed, int algo)
    {
        var outg = new List<List<int>>();
        if (layer == null || boxed == null || boxed.Count == 0 || layer.Count == 0)
            return outg;
        if (TryFootprintTemplate(layer, boxed, out var footprint, out var footPool))
        {
            footprint = ExpandGullwingRow(layer, footPool, footprint);
            return MergeSoicRows(
                layer,
                GroupByOblique(layer, footPool, footprint.Count, footprint, algo <= 1 ? 1 : 2));
        }
        int seed = DominantBoxed(layer, boxed);
        if (seed < 0)
            return outg;
        long key = MaterialId(layer[seed].W, layer[seed].H);
        var sameBoxed = new List<int>();
        foreach (int i in boxed)
        {
            if (i < 0 || i >= layer.Count)
                continue;
            if (MaterialId(layer[i].W, layer[i].H) == key)
                sameBoxed.Add(i);
        }
        if (sameBoxed.Count == 0)
            return outg;
        var boxedPads = new List<GraphicPad>(sameBoxed.Count);
        foreach (int i in sameBoxed)
            boxedPads.Add(layer[i]);
        var local = Group(boxedPads);
        int n = InferPadCount(local, boxedPads);
        var template = TemplatePads(boxedPads, local, n);
        var pool = new List<int>();
        for (int i = 0; i < layer.Count; i++)
        {
            if (MaterialId(layer[i].W, layer[i].H) == key)
                pool.Add(i);
        }
        template = ExpandGullwingRow(layer, pool, template);
        n = template == null ? n : template.Count;
        if (n <= 1)
            return GroupSameSize(layer, pool, n, template);
        if (template == null || template.Count != n)
            return MergeSoicRows(layer, GroupSameSize(layer, pool, n, template));
        return MergeSoicRows(
            layer,
            GroupByOblique(layer, pool, n, template, algo <= 1 ? 1 : 2));
    }

    static List<List<int>> GroupByOblique(
        IList<GraphicPad> pads,
        IList<int> idxs,
        int n,
        IList<GraphicPad> template,
        int algo)
    {
        var groups = new List<List<int>>();
        var used = new HashSet<int>();
        var origin = template[0];
        var offsets = new PointD[n - 1];
        for (int k = 1; k < n; k++)
            offsets[k - 1] = new PointD(template[k].X - origin.X, template[k].Y - origin.Y);
        if (algo == 1)
        {
            foreach (int seed in idxs)
            {
                if (used.Contains(seed) || !SameMaterial(pads[seed], origin))
                    continue;
                var g = MatchTemplateTurns(pads, idxs, used, seed, offsets, template, 4);
                if (g == null)
                    continue;
                foreach (int i in g)
                    used.Add(i);
                groups.Add(g);
            }
            return groups;
        }
        foreach (int seed in idxs)
        {
            if (used.Contains(seed) || !SameMaterial(pads[seed], origin))
                continue;
            var g = MatchTemplateAnyAngle(pads, idxs, used, seed, offsets, template);
            if (g == null)
                continue;
            foreach (int i in g)
                used.Add(i);
            groups.Add(g);
        }
        return groups;
    }

    static List<int>? MatchTemplateTurns(
        IList<GraphicPad> pads,
        IList<int> idxs,
        HashSet<int> used,
        int seed,
        PointD[] offsets,
        IList<GraphicPad> template,
        int turns)
    {
        int n = template.Count;
        for (int t = 0; t < turns; t++)
        {
            double ca = 0, sa = 0;
            if (t == 0) { ca = 1; sa = 0; }
            else if (t == 1) { ca = 0; sa = 1; }
            else if (t == 2) { ca = -1; sa = 0; }
            else { ca = 0; sa = -1; }
            var g = new List<int>(n) { seed };
            var taken = new HashSet<int> { seed };
            bool ok = true;
            for (int k = 0; k < offsets.Length; k++)
            {
                var o = offsets[k];
                double tx = pads[seed].X + ca * o.X - sa * o.Y;
                double ty = pads[seed].Y + sa * o.X + ca * o.Y;
                int hit = NearestUnused(pads, idxs, used, taken, tx, ty, PairTolMm, template[k + 1]);
                if (hit < 0)
                {
                    ok = false;
                    break;
                }
                g.Add(hit);
                taken.Add(hit);
            }
            if (ok)
                return g;
        }
        return null;
    }

    static List<int>? MatchTemplateAnyAngle(
        IList<GraphicPad> pads,
        IList<int> idxs,
        HashSet<int> used,
        int seed,
        PointD[] offsets,
        IList<GraphicPad> template)
    {
        int n = template.Count;
        if (offsets.Length == 0)
            return new List<int> { seed };
        var o0 = offsets[0];
        double tmplLen = Math.Sqrt(o0.X * o0.X + o0.Y * o0.Y);
        if (tmplLen < 1e-9)
            return MatchTemplateTurns(pads, idxs, used, seed, offsets, template, 4);
        double tmplAng = Math.Atan2(o0.Y, o0.X);
        var slot1 = template[1];
        foreach (int j in idxs)
        {
            if (j == seed || used.Contains(j) || !SameMaterial(pads[j], slot1))
                continue;
            double dx = pads[j].X - pads[seed].X;
            double dy = pads[j].Y - pads[seed].Y;
            double len = Math.Sqrt(dx * dx + dy * dy);
            if (Math.Abs(len - tmplLen) > PairTolMm)
                continue;
            double ang = Math.Atan2(dy, dx) - tmplAng;
            double ca = Math.Cos(ang), sa = Math.Sin(ang);
            var g = new List<int>(n) { seed, j };
            var taken = new HashSet<int> { seed, j };
            bool ok = true;
            for (int k = 1; k < offsets.Length; k++)
            {
                var o = offsets[k];
                double tx = pads[seed].X + ca * o.X - sa * o.Y;
                double ty = pads[seed].Y + sa * o.X + ca * o.Y;
                int hit = NearestUnused(pads, idxs, used, taken, tx, ty, PairTolMm, template[k + 1]);
                if (hit < 0)
                {
                    ok = false;
                    break;
                }
                g.Add(hit);
                taken.Add(hit);
            }
            if (ok)
                return g;
        }
        return MatchTemplateTurns(pads, idxs, used, seed, offsets, template, 4);
    }

    public static List<List<int>> GroupSameSize(
        IList<GraphicPad> pads,
        IList<int> idxs,
        int n,
        IList<GraphicPad>? template)
    {
        var groups = new List<List<int>>();
        if (n <= 0 || pads == null || idxs == null || idxs.Count == 0)
            return groups;
        if (n == 1)
        {
            foreach (int i in idxs)
                groups.Add(new List<int> { i });
            return groups;
        }
        if (template != null && template.Count == n)
            return GroupByTemplate(pads, idxs, n, template);
        var pool = new List<int>(idxs);
        while (pool.Count >= n)
        {
            int seedI = pool[0];
            var rest = new List<int>(pool.Count - 1);
            for (int k = 1; k < pool.Count; k++)
                rest.Add(pool[k]);
            rest.Sort((j, k) =>
            {
                double dj = Dist2(pads[seedI], pads[j]);
                double dk = Dist2(pads[seedI], pads[k]);
                int c = dj.CompareTo(dk);
                return c != 0 ? c : j.CompareTo(k);
            });
            var g = new List<int>(n) { seedI };
            for (int t = 0; t < n - 1 && t < rest.Count; t++)
                g.Add(rest[t]);
            groups.Add(g);
            var used = new HashSet<int>(g);
            var next = new List<int>();
            foreach (int j in pool)
            {
                if (!used.Contains(j))
                    next.Add(j);
            }
            pool = next;
        }
        return groups;
    }

    /// <summary>
    /// YuHua 提取选择的相同焊盘坐标: place the boxed footprint by translation
    /// and 180°, never 90°. Nearest-neighbour grouping turns a horizontal 1.90mm
    /// pair into a vertical neighbour of the same pitch.
    /// </summary>
    static List<List<int>> GroupByTemplate(
        IList<GraphicPad> pads,
        IList<int> idxs,
        int n,
        IList<GraphicPad> template)
    {
        var groups = new List<List<int>>();
        var used = new HashSet<int>();
        var origin = template[0];
        var offsets = new PointD[n - 1];
        for (int k = 1; k < n; k++)
            offsets[k - 1] = new PointD(template[k].X - origin.X, template[k].Y - origin.Y);
        foreach (int seed in idxs)
        {
            if (used.Contains(seed) || !SameMaterial(pads[seed], origin))
                continue;
            var g = MatchTemplate(pads, idxs, used, seed, offsets, template);
            if (g == null)
                continue;
            foreach (int i in g)
                used.Add(i);
            groups.Add(g);
        }
        return groups;
    }

    static List<int>? MatchTemplate(
        IList<GraphicPad> pads,
        IList<int> idxs,
        HashSet<int> used,
        int seed,
        PointD[] offsets,
        IList<GraphicPad> template)
    {
        int n = template.Count;
        foreach (double rot in new[] { 1.0, -1.0 })
        {
            var g = new List<int>(n) { seed };
            var taken = new HashSet<int> { seed };
            bool ok = true;
            for (int k = 0; k < offsets.Length; k++)
            {
                var o = offsets[k];
                double tx = pads[seed].X + rot * o.X;
                double ty = pads[seed].Y + rot * o.Y;
                int hit = NearestUnused(pads, idxs, used, taken, tx, ty, PairTolMm, template[k + 1]);
                if (hit < 0)
                {
                    ok = false;
                    break;
                }
                g.Add(hit);
                taken.Add(hit);
            }
            if (ok)
                return g;
        }
        return null;
    }

    static int NearestUnused(
        IList<GraphicPad> pads,
        IList<int> idxs,
        HashSet<int> used,
        HashSet<int> taken,
        double tx,
        double ty,
        double tol,
        GraphicPad? need = null)
    {
        int best = -1;
        double bestD = tol;
        foreach (int j in idxs)
        {
            if (used.Contains(j) || taken.Contains(j))
                continue;
            if (need != null && !SameMaterial(pads[j], need))
                continue;
            double dx = pads[j].X - tx, dy = pads[j].Y - ty;
            double d = Math.Sqrt(dx * dx + dy * dy);
            if (d <= bestD)
            {
                bestD = d;
                best = j;
            }
        }
        return best;
    }

    static int DominantBoxed(IList<GraphicPad> layer, IList<int> boxed)
    {
        var freq = new Dictionary<long, int>();
        int bestI = -1;
        int bestN = -1;
        long bestKey = 0;
        foreach (int i in boxed)
        {
            if (i < 0 || i >= layer.Count)
                continue;
            long id = MaterialId(layer[i].W, layer[i].H);
            freq.TryGetValue(id, out int n);
            n++;
            freq[id] = n;
            if (n > bestN)
            {
                bestN = n;
                bestKey = id;
                bestI = i;
            }
        }
        if (bestI < 0)
            return -1;
        foreach (int i in boxed)
        {
            if (i < 0 || i >= layer.Count)
                continue;
            if (MaterialId(layer[i].W, layer[i].H) == bestKey)
                return i;
        }
        return bestI;
    }

    static int InferPadCount(List<List<int>> local, IList<GraphicPad> boxedPads)
    {
        int boxedCount = boxedPads == null ? 0 : boxedPads.Count;
        int best = 1;
        int bestN = 0;
        if (local != null && local.Count > 0)
        {
            if (local.Count == 1)
                best = Math.Max(1, local[0].Count);
            else
            {
                var freq = new Dictionary<int, int>();
                best = local[0].Count;
                foreach (var g in local)
                {
                    int k = g.Count;
                    freq.TryGetValue(k, out int n);
                    n++;
                    freq[k] = n;
                    if (n > bestN || (n == bestN && k < best))
                    {
                        bestN = n;
                        best = k;
                    }
                }
            }
        }
        else if (boxedCount > 0)
            best = boxedCount;
        if (best <= 1 && boxedCount >= 2 && boxedCount <= 4 && CompactFootprint(boxedPads))
            return boxedCount;
        return Math.Max(1, best);
    }

    static bool Gullwing(GraphicPad p)
    {
        double w = Math.Abs(p.W), h = Math.Abs(p.H);
        double mn = Math.Min(w, h), mx = Math.Max(w, h);
        return mn <= 0.85 && mx / Math.Max(mn, 1e-6) >= 1.65;
    }

    static bool IsSoicRow(IList<GraphicPad> layer, IList<int> idx)
    {
        if (idx == null || idx.Count < 3 || idx.Count > 8)
            return false;
        double minX = 1e18, minY = 1e18, maxX = -1e18, maxY = -1e18;
        for (int k = 0; k < idx.Count; k++)
        {
            int i = idx[k];
            if (i < 0 || i >= layer.Count || !Gullwing(layer[i]))
                return false;
            minX = Math.Min(minX, layer[i].X);
            maxX = Math.Max(maxX, layer[i].X);
            minY = Math.Min(minY, layer[i].Y);
            maxY = Math.Max(maxY, layer[i].Y);
        }
        double spanx = maxX - minX, spany = maxY - minY;
        return (spanx >= 2.8 && spany <= 1.8) || (spany >= 2.8 && spanx <= 1.8);
    }

    static bool RowIsHorizontal(IList<GraphicPad> layer, IList<int> idx)
    {
        double minX = 1e18, minY = 1e18, maxX = -1e18, maxY = -1e18;
        for (int k = 0; k < idx.Count; k++)
        {
            int i = idx[k];
            minX = Math.Min(minX, layer[i].X);
            maxX = Math.Max(maxX, layer[i].X);
            minY = Math.Min(minY, layer[i].Y);
            maxY = Math.Max(maxY, layer[i].Y);
        }
        return (maxX - minX) >= (maxY - minY);
    }

    static double RowCenter(IList<GraphicPad> layer, IList<int> idx, bool alongX)
    {
        double s = 0;
        for (int k = 0; k < idx.Count; k++)
            s += alongX ? layer[idx[k]].X : layer[idx[k]].Y;
        return s / idx.Count;
    }

    /// <summary>
    /// One SOIC row boxed as 3 of 4 pins: add the same-pitch gull-wing on the
    /// line so ExtractSame uses n=4, then MergeSoicRows folds the facing row.
    /// Round 3-pin Q* pads are not gull-wing and stay n=3.
    /// </summary>
    static List<GraphicPad> ExpandGullwingRow(
        IList<GraphicPad> layer,
        IList<int> pool,
        List<GraphicPad> template)
    {
        if (template == null || template.Count < 3 || template.Count >= 8)
            return template;
        for (int i = 0; i < template.Count; i++)
        {
            if (!Gullwing(template[i]))
                return template;
        }
        double minX = template[0].X, maxX = minX, minY = template[0].Y, maxY = minY;
        for (int i = 1; i < template.Count; i++)
        {
            minX = Math.Min(minX, template[i].X);
            maxX = Math.Max(maxX, template[i].X);
            minY = Math.Min(minY, template[i].Y);
            maxY = Math.Max(maxY, template[i].Y);
        }
        bool horiz = (maxX - minX) >= (maxY - minY);
        if (horiz && maxY - minY > 1.8)
            return template;
        if (!horiz && maxX - minX > 1.8)
            return template;
        var along = new List<double>(template.Count);
        for (int i = 0; i < template.Count; i++)
            along.Add(horiz ? template[i].X : template[i].Y);
        along.Sort();
        var gaps = new List<double>();
        for (int i = 1; i < along.Count; i++)
        {
            double g = along[i] - along[i - 1];
            if (g > 0.4)
                gaps.Add(g);
        }
        if (gaps.Count == 0)
            return template;
        gaps.Sort();
        double pitch = gaps[gaps.Count / 2];
        if (pitch < 0.7 || pitch > 2.2)
            return template;
        double line = 0;
        for (int i = 0; i < template.Count; i++)
            line += horiz ? template[i].Y : template[i].X;
        line /= template.Count;
        var expanded = new List<GraphicPad>(template);
        var used = new HashSet<int>();
        foreach (var t in template)
        {
            int best = -1;
            double bestD = 0.15;
            foreach (int i in pool)
            {
                if (i < 0 || i >= layer.Count || used.Contains(i))
                    continue;
                double d = Dist(layer[i], t);
                if (d < bestD)
                {
                    bestD = d;
                    best = i;
                }
            }
            if (best >= 0)
                used.Add(best);
        }
        double start = along[0];
        for (int k = 0; k < 8 && expanded.Count < 8; k++)
        {
            double pos = start + k * pitch;
            bool have = false;
            for (int t = 0; t < expanded.Count; t++)
            {
                double a = horiz ? expanded[t].X : expanded[t].Y;
                if (Math.Abs(a - pos) <= 0.25)
                {
                    have = true;
                    break;
                }
            }
            if (have)
                continue;
            int hit = -1;
            double hitD = 0.35;
            foreach (int i in pool)
            {
                if (i < 0 || i >= layer.Count || used.Contains(i) || !Gullwing(layer[i]))
                    continue;
                if (!SameMaterial(layer[i], template[0]))
                    continue;
                double a = horiz ? layer[i].X : layer[i].Y;
                double b = horiz ? layer[i].Y : layer[i].X;
                if (Math.Abs(a - pos) > 0.25 || Math.Abs(b - line) > 0.40)
                    continue;
                double d = Math.Abs(a - pos);
                if (d < hitD)
                {
                    hitD = d;
                    hit = i;
                }
            }
            if (hit < 0)
                continue;
            used.Add(hit);
            expanded.Add(layer[hit]);
        }
        return expanded;
    }

    /// <summary>
    /// Face-to-face gull-wing rows (gap 4.2–7.5mm) are one SOIC, matching
    /// Python merge_soic_rows so U5T sits on 8 pins instead of two J/Q halves.
    /// </summary>
    public static List<List<int>> MergeSoicRows(IList<GraphicPad> layer, List<List<int>> groups)
    {
        if (layer == null || groups == null || groups.Count < 2)
            return groups;
        var rowAt = new List<int>();
        var rest = new List<List<int>>();
        for (int i = 0; i < groups.Count; i++)
        {
            if (IsSoicRow(layer, groups[i]))
                rowAt.Add(i);
            else
                rest.Add(groups[i]);
        }
        if (rowAt.Count < 2)
            return groups;
        var used = new HashSet<int>();
        var outg = new List<List<int>>();
        for (int a = 0; a < rowAt.Count; a++)
        {
            if (used.Contains(a))
                continue;
            var ga = groups[rowAt[a]];
            bool aH = RowIsHorizontal(layer, ga);
            double aPerp = RowCenter(layer, ga, !aH);
            double aAlong = RowCenter(layer, ga, aH);
            int best = -1;
            double bestGap = 9e9;
            for (int b = a + 1; b < rowAt.Count; b++)
            {
                if (used.Contains(b))
                    continue;
                var gb = groups[rowAt[b]];
                if (gb.Count != ga.Count)
                    continue;
                bool bH = RowIsHorizontal(layer, gb);
                if (aH != bH)
                    continue;
                double gap = Math.Abs(aPerp - RowCenter(layer, gb, !bH));
                double align = Math.Abs(aAlong - RowCenter(layer, gb, bH));
                if (gap < 4.2 || gap > 7.5 || align > 1.2)
                    continue;
                if (gap < bestGap)
                {
                    bestGap = gap;
                    best = b;
                }
            }
            used.Add(a);
            if (best < 0)
            {
                outg.Add(ga);
                continue;
            }
            used.Add(best);
            var merged = new List<int>(ga.Count + groups[rowAt[best]].Count);
            merged.AddRange(ga);
            merged.AddRange(groups[rowAt[best]]);
            outg.Add(merged);
        }
        outg.AddRange(rest);
        return outg;
    }

    static bool CompactFootprint(IList<GraphicPad> pads)
    {
        if (pads == null || pads.Count < 2)
            return false;
        double maxd = 0;
        for (int i = 0; i < pads.Count; i++)
        {
            var a = pads[i];
            for (int j = i + 1; j < pads.Count; j++)
            {
                var b = pads[j];
                double d = Math.Sqrt((a.X - b.X) * (a.X - b.X) + (a.Y - b.Y) * (a.Y - b.Y));
                if (d > maxd)
                    maxd = d;
            }
        }
        // YHBomCad.ini CoordinateRange=4: two boxed same-size pads within 4mm
        // are one footprint. Mixed round+rect lamp LEDs sit at ~4–5.5mm.
        // n≥3 (SOIC/QFP/button): YuHua boxed nets are the whole package.
        double lim = CoordRangeMm;
        if (pads.Count == 2 && !SameMaterial(pads[0], pads[1]))
            lim = LampPairRangeMm;
        else if (pads.Count >= 3)
            lim = IcSpanMm;
        return maxd <= lim + 1e-6;
    }

    static List<GraphicPad> TemplatePads(List<GraphicPad> boxedPads, List<List<int>> local, int n)
    {
        foreach (var g in local)
        {
            if (g.Count != n)
                continue;
            var t = new List<GraphicPad>(n);
            foreach (int i in g)
                t.Add(boxedPads[i]);
            return t;
        }
        if (boxedPads.Count >= n)
        {
            var t = new List<GraphicPad>(n);
            for (int i = 0; i < n; i++)
                t.Add(boxedPads[i]);
            return t;
        }
        return boxedPads;
    }

    static double Dist2(GraphicPad a, GraphicPad b)
    {
        double dx = a.X - b.X, dy = a.Y - b.Y;
        return dx * dx + dy * dy;
    }

    public static bool MatchPadRotation(IList<GraphicPad> pads1, IList<GraphicPad> pads2, double tol)
    {
        if (pads1.Count != pads2.Count)
            return false;
        int n = pads1.Count;
        if (n <= 1)
            return true;
        var a = SortPts(Fingerprint(pads1));
        var b = SortPts(Fingerprint(pads2));
        if (PtsClose(a, b, tol))
            return true;
        // 180° only. 90° would turn a boxed horizontal pair into a vertical pair.
        var flipped = new PointD[n];
        for (int i = 0; i < n; i++)
            flipped[i] = new PointD(-b[i].X, -b[i].Y);
        return PtsClose(a, SortPts(flipped), tol);
    }

    static PointD[] Fingerprint(IList<GraphicPad> pads)
    {
        int n = pads.Count;
        double cx = 0, cy = 0;
        for (int i = 0; i < n; i++)
        {
            cx += pads[i].X;
            cy += pads[i].Y;
        }
        cx /= n;
        cy /= n;
        var pts = new PointD[n];
        for (int i = 0; i < n; i++)
            pts[i] = new PointD(pads[i].X - cx, pads[i].Y - cy);
        return pts;
    }

    static PointD[] SortPts(PointD[] pts)
    {
        var copy = new PointD[pts.Length];
        for (int i = 0; i < pts.Length; i++)
            copy[i] = new PointD(Math.Round(pts[i].X, 3), Math.Round(pts[i].Y, 3));
        Array.Sort(copy, (p, q) =>
        {
            int c = p.X.CompareTo(q.X);
            return c != 0 ? c : p.Y.CompareTo(q.Y);
        });
        return copy;
    }

    static bool PtsClose(PointD[] a, PointD[] b, double tol)
    {
        if (a.Length != b.Length)
            return false;
        for (int i = 0; i < a.Length; i++)
        {
            double dx = a[i].X - b[i].X, dy = a[i].Y - b[i].Y;
            if (Math.Sqrt(dx * dx + dy * dy) >= tol)
                return false;
        }
        return true;
    }

    public static double PackageRot(int padCount, double w, double h, double rot)
    {
        // 2-pin (chip or LED) and lamp quads keep true PCA angle; only snap
        // within 斜角度误差 0.02°. LooksLikeLed ratio 0.55 dropped 2mm+rect
        // OBB (~5.8×2.7, ratio 0.46) onto 0/90 while the pads sat at 45°.
        if (padCount == 2 || LooksLikeLed(padCount, w, h) || LooksLikeLampQuad(padCount, w, h))
            return SnapNearCardinal(rot, AngleErrorDeg);
        return Cardinal(rot);
    }

    static bool LooksLikeLed(int padCount, double width, double height)
    {
        if (padCount != 2)
            return false;
        double span = Math.Max(Math.Abs(width), Math.Abs(height));
        double thin = Math.Min(Math.Abs(width), Math.Abs(height));
        if (thin < 1.15 || span > 6.5)
            return false;
        double ratio = thin / Math.Max(span, 1e-9);
        if (ratio < 0.55 || ratio > 0.88)
            return false;
        return 2.4 <= span && span <= 5.8;
    }

    static bool LooksLikeLampQuad(int padCount, double width, double height)
    {
        if (padCount != 4)
            return false;
        double span = Math.Max(Math.Abs(width), Math.Abs(height));
        double thin = Math.Min(Math.Abs(width), Math.Abs(height));
        if (thin < 2.2 || span < 3.8 || span > 5.8)
            return false;
        if (thin / Math.Max(span, 1e-9) < 0.45)
            return false;
        return true;
    }

    static double SnapNearCardinal(double deg, double err)
    {
        double r = deg % 360.0;
        if (r < 0)
            r += 360.0;
        double[] targets = { 0.0, 90.0, 180.0, 270.0, 360.0 };
        foreach (double target in targets)
        {
            double d = Math.Min(Math.Abs(r - target), Math.Min(Math.Abs(r - target + 360.0), Math.Abs(r - target - 360.0)));
            if (d <= err)
                return target == 360.0 ? 0.0 : target;
        }
        return r;
    }

    static double Cardinal(double deg)
    {
        double r = deg % 360.0;
        if (r < 0)
            r += 360.0;
        double best = 0;
        double bestD = 400;
        foreach (double target in new[] { 0.0, 90.0, 180.0, 270.0 })
        {
            double d = Math.Min(Math.Abs(r - target), 360.0 - Math.Abs(r - target));
            if (d < bestD)
            {
                bestD = d;
                best = target;
            }
        }
        return best;
    }
}
