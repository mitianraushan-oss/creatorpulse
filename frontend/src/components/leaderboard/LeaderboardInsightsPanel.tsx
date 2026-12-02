import Link from "next/link";
import { CONTENT_TYPE_LABEL, PLATFORM_META, formatNumber, formatPercent } from "@/lib/format";
import type { LeaderboardInsights } from "@/lib/types";

interface LeaderboardInsightsPanelProps {
  insights: LeaderboardInsights;
  rangeLabel: string;
}

export function LeaderboardInsightsPanel({ insights, rangeLabel }: LeaderboardInsightsPanelProps) {
  const { top_category: category, fastest_growing: fastest, opportunities } = insights;
  return (
    <div className="insights-grid">
      <section className="glass hoverable insight-tile">
        <div className="insight-icon" aria-hidden="true">🏆</div>
        <h3>Most viewed category</h3>
        {category ? (
          <>
            <div className="big-number">
              {category.platform ? `${PLATFORM_META[category.platform].label} ` : ""}
              {category.content_type === "story" ? "Stories" : `${CONTENT_TYPE_LABEL[category.content_type]}s`}
            </div>
            <p className="muted">
              {category.share_pct.toFixed(0)}% of views in the last {rangeLabel} ({formatNumber(category.views)} views across{" "}
              {category.posts} {category.posts === 1 ? "post" : "posts"}).
            </p>
          </>
        ) : (
          <p className="muted">Not enough view data in this period.</p>
        )}
      </section>

      <section className="glass hoverable insight-tile">
        <div className="insight-icon" aria-hidden="true">🚀</div>
        <h3>Fastest growing creator</h3>
        {fastest ? (
          <>
            <div className="big-number ellipsis" title={fastest.creator_name}>{fastest.creator_name}</div>
            <p className="muted">
              <span className={fastest.growth_pct >= 0 ? "up" : "down"}>{formatPercent(fastest.growth_pct)}</span> views on{" "}
              {PLATFORM_META[fastest.platform].label} vs. the previous {rangeLabel}.
            </p>
          </>
        ) : (
          <p className="muted">Growth appears once there is history for the previous {rangeLabel}.</p>
        )}
      </section>

      <section className="glass hoverable insight-tile insight-wide">
        <div className="insight-icon" aria-hidden="true">💡</div>
        <h3>Recommended content opportunities</h3>
        {opportunities.length ? (
          <ul className="ideas">
            {opportunities.map((tip) => <li key={tip}>{tip}</li>)}
          </ul>
        ) : (
          <p className="muted">No standout opportunities right now. Keep posting consistently.</p>
        )}
        <Link href="/insights" className="muted">More AI content ideas →</Link>
      </section>
    </div>
  );
}
