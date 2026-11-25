import { PLATFORM_META, formatDate, formatNumber } from "@/lib/format";
import type { Insight } from "@/lib/types";

interface Idea {
  title: string;
  description: string;
  format?: string;
}

export function InsightItem({ insight }: { insight: Insight }) {
  const platform = insight.platform ? PLATFORM_META[insight.platform].label : "All platforms";
  const ideas = (insight.payload.ideas as Idea[] | undefined) ?? [];
  const p = insight.payload as Record<string, number | undefined>;

  return (
    <div className="insight">
      <h4>{insight.title}</h4>
      <div>{insight.summary}</div>
      {insight.insight_type === "prediction" && (
        <div className="stats" style={{ gridTemplateColumns: "repeat(3, 1fr)" }}>
          <div className="stat"><div className="value">{formatNumber(p.current_views)}</div><div className="label">Now</div></div>
          <div className="stat"><div className="value">{formatNumber(p.views_24h)}</div><div className="label">24h forecast</div></div>
          <div className="stat"><div className="value">{formatNumber(p.views_7d)}</div><div className="label">7d forecast</div></div>
        </div>
      )}
      {ideas.length > 0 && (
        <ul className="ideas">
          {ideas.map((idea, i) => (
            <li key={i}>
              <strong>{idea.title}</strong>
              {idea.format && <span className="badge" style={{ marginLeft: 6 }}>{idea.format}</span>}
              <div className="muted">{idea.description}</div>
            </li>
          ))}
        </ul>
      )}
      <div className="muted" style={{ marginTop: 4 }}>
        {platform} · {insight.model ?? "—"} · {formatDate(insight.created_at)}
      </div>
    </div>
  );
}
