"use client";

import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { PLATFORM_META, formatAxisTime, formatNumber } from "@/lib/format";
import type { TrendSeries } from "@/lib/types";

export function TrendChart({ series }: { series: TrendSeries }) {
  const meta = PLATFORM_META[series.platform];
  const data = series.points.map((p) => ({ ...p, label: formatAxisTime(p.timestamp, series.bucket_minutes) }));
  const hasData = series.points.some((p) => p.views > 0);

  return (
    <section className="card">
      <div className="card-header">
        <h3 style={{ margin: 0 }}>{meta.label} trend</h3>
        <span className="muted">{series.range}</span>
      </div>
      {hasData ? (
        <ResponsiveContainer width="100%" height={260}>
          <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="#262c3d" strokeDasharray="3 3" />
            <XAxis dataKey="label" stroke="#8b93a7" fontSize={11} minTickGap={24} />
            <YAxis yAxisId="views" stroke="#8b93a7" fontSize={11} tickFormatter={formatNumber} width={52} />
            <YAxis yAxisId="eng" orientation="right" stroke="#8b93a7" fontSize={11} tickFormatter={formatNumber} width={44} />
            <Tooltip
              contentStyle={{ background: "#141821", border: "1px solid #262c3d", borderRadius: 10 }}
              formatter={(value) => formatNumber(Number(value))}
            />
            <Legend />
            <Line yAxisId="views" type="monotone" dataKey="views" name="Views" stroke={meta.color} strokeWidth={2} dot={false} />
            <Line yAxisId="eng" type="monotone" dataKey="likes" name="Likes" stroke="#2ecc71" dot={false} />
            <Line yAxisId="eng" type="monotone" dataKey="comments" name="Comments" stroke="#f5a623" dot={false} />
          </LineChart>
        </ResponsiveContainer>
      ) : (
        <div className="thumb placeholder" style={{ aspectRatio: "auto", height: 260 }}>
          No data for this range yet
        </div>
      )}
    </section>
  );
}
