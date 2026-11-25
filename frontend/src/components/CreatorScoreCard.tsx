"use client";

import { PolarAngleAxis, RadialBar, RadialBarChart, ResponsiveContainer } from "recharts";
import { PLATFORM_META } from "@/lib/format";
import type { CreatorScore, Platform } from "@/lib/types";

function scoreColor(score: number | null): string {
  if (score === null) return "#8b93a7";
  if (score >= 70) return "#2ecc71";
  if (score >= 40) return "#f5a623";
  return "#ff5c5c";
}

export function CreatorScoreCard({ score }: { score: CreatorScore }) {
  const value = score.score ?? 0;
  const color = scoreColor(score.score);
  return (
    <section className="card">
      <h3>Creator Score</h3>
      <div className="score-hero">
        <div style={{ width: 140, height: 140, position: "relative" }}>
          <ResponsiveContainer>
            <RadialBarChart innerRadius="72%" outerRadius="100%" data={[{ value }]} startAngle={90} endAngle={-270}>
              <PolarAngleAxis type="number" domain={[0, 100]} tick={false} />
              <RadialBar dataKey="value" cornerRadius={10} fill={color} background={{ fill: "#1b2030" }} />
            </RadialBarChart>
          </ResponsiveContainer>
          <div style={{ position: "absolute", inset: 0, display: "flex", alignItems: "center", justifyContent: "center" }}>
            <span className="score-number" style={{ color, fontSize: 36 }}>
              {score.score ?? "—"}
            </span>
          </div>
        </div>
        <div style={{ flex: 1 }}>
          {(Object.keys(score.platforms) as Platform[]).map((p) => (
            <div key={p} className="muted" style={{ display: "flex", justifyContent: "space-between" }}>
              <span>{PLATFORM_META[p].label}</span>
              <strong style={{ color: scoreColor(score.platforms[p]) }}>{score.platforms[p] ?? "—"}</strong>
            </div>
          ))}
          <hr style={{ borderColor: "#262c3d" }} />
          {score.components.map((c) => (
            <div key={c.name} className="muted" style={{ display: "flex", justifyContent: "space-between" }}>
              <span style={{ textTransform: "capitalize" }}>
                {c.name} <small>({Math.round(c.weight * 100)}%)</small>
              </span>
              <span>{c.score === null ? "n/a" : c.score}</span>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
