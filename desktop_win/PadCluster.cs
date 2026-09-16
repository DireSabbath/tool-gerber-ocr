using System;
using System.Collections.Generic;

namespace GerberOcr.Desktop;

/// <summary>
/// YuHua / SMT-MES 框选相同焊盘：用框里的封装当样板，按相同材料焊盘
/// （W/H 0.05mm 量化）在整层上每 N 颗一组提取坐标。邻近聚类阈值对齐
/// gerber_ocr.pads.cluster_pads，用来从框选推断每只元件的焊盘数。
/// </summary>
static class PadCluster
{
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
                        if (dist > 2.55)
                            continue;
                        double aj = Math.Max(Math.Abs(b.W) * Math.Abs(b.H), 1e-6);
                        bool similar =
                            (Math.Min(Math.Abs(a.W), Math.Abs(b.W)) / Math.Max(Math.Abs(a.W), Math.Abs(b.W)) > 0.55
                             && Math.Min(Math.Abs(a.H), Math.Abs(b.H)) / Math.Max(Math.Abs(a.H), Math.Abs(b.H)) > 0.55)
                            || (Math.Min(ai, aj) / Math.Max(ai, aj) > 0.45);
                        double maxdim = Math.Max(Math.Max(Math.Abs(a.W), Math.Abs(a.H)), Math.Max(Math.Abs(b.W), Math.Abs(b.H)));
                        double thresh = 1.75;
                        if (similar)
                            thresh = Math.Max(1.75, Math.Min(2.45, maxdim * 1.12 + 0.28));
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
        x = 0;
        y = 0;
        w = 0.4;
        h = 0.4;
        rot = 0;
        if (idx.Count == 0)
            return;
        double minX = 1e18, minY = 1e18, maxX = -1e18, maxY = -1e18;
        double sx = 0, sy = 0;
        foreach (int i in idx)
        {
            var p = pads[i];
            sx += p.X;
            sy += p.Y;
            double hw = Math.Max(Math.Abs(p.W), 0.05) / 2.0;
            double hh = Math.Max(Math.Abs(p.H), 0.05) / 2.0;
            minX = Math.Min(minX, p.X - hw);
            minY = Math.Min(minY, p.Y - hh);
            maxX = Math.Max(maxX, p.X + hw);
            maxY = Math.Max(maxY, p.Y + hh);
        }
        x = sx / idx.Count;
        y = sy / idx.Count;
        w = Math.Max(maxX - minX, 0.2);
        h = Math.Max(maxY - minY, 0.2);
        if (idx.Count == 2)
        {
            var a = pads[idx[0]];
            var b = pads[idx[1]];
            rot = Math.Atan2(b.Y - a.Y, b.X - a.X) * 180.0 / Math.PI;
            if (rot < 0)
                rot += 360;
        }
        rot = PackageRot(idx.Count, w, h, rot);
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

    public static List<List<int>> ExtractSame(IList<GraphicPad> layer, IList<int> boxed)
    {
        var outg = new List<List<int>>();
        if (layer == null || boxed == null || boxed.Count == 0 || layer.Count == 0)
            return outg;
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
        int n = InferPadCount(local, sameBoxed.Count);
        var template = TemplatePads(boxedPads, local, n);
        var pool = new List<int>();
        for (int i = 0; i < layer.Count; i++)
        {
            if (MaterialId(layer[i].W, layer[i].H) == key)
                pool.Add(i);
        }
        return GroupSameSize(layer, pool, n, template);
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
        if (template != null && template.Count == n)
        {
            var kept = new List<List<int>>();
            foreach (var g in groups)
            {
                var cand = new List<GraphicPad>(n);
                foreach (int i in g)
                    cand.Add(pads[i]);
                if (MatchPadRotation(template, cand, 0.05))
                    kept.Add(g);
            }
            return kept;
        }
        return groups;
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

    static int InferPadCount(List<List<int>> local, int boxedCount)
    {
        if (local.Count == 0)
            return Math.Max(1, boxedCount);
        if (local.Count == 1)
            return Math.Max(1, local[0].Count);
        var freq = new Dictionary<int, int>();
        int best = local[0].Count;
        int bestN = 0;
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
        return Math.Max(1, best);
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
        double ax0 = a[0].X, ay0 = a[0].Y;
        double r0 = Math.Sqrt(ax0 * ax0 + ay0 * ay0);
        for (int j = 0; j < n; j++)
        {
            double bx = b[j].X, by = b[j].Y;
            if (Math.Abs(Math.Sqrt(bx * bx + by * by) - r0) > tol)
                continue;
            double th = Math.Atan2(by, bx) - Math.Atan2(ay0, ax0);
            double ca = Math.Cos(th), sa = Math.Sin(th);
            var rb = new PointD[n];
            for (int i = 0; i < n; i++)
                rb[i] = new PointD(b[i].X * ca + b[i].Y * sa, -b[i].X * sa + b[i].Y * ca);
            if (PtsClose(a, SortPts(rb), tol))
                return true;
        }
        return false;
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
        if (LooksLikeLed(padCount, w, h) || LooksLikeLampQuad(padCount, w, h))
            return SnapNearCardinal(rot, 0.02);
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
