using System;
using System.Collections.Generic;

namespace GerberOcr.Desktop;

/// <summary>
/// Cluster boxed graphic pads into component footprints (2-pin C/R, QFP, …).
/// Thresholds follow gerber_ocr.pads.cluster_pads.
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
    }
}
