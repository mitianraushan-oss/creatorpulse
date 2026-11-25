import { PLATFORM_META, formatDate, formatNumber, formatPercent } from "@/lib/format";
import type { PlatformCardData } from "@/lib/types";

export function PlatformCard({ card }: { card: PlatformCardData }) {
  const meta = PLATFORM_META[card.platform];
  const post = card.latest_post;
  const growthClass = card.growth_pct === null ? "" : card.growth_pct >= 0 ? "up" : "down";

  return (
    <section className="card" style={{ borderTop: `3px solid ${meta.color}` }}>
      <div className="card-header">
        <h3 style={{ margin: 0 }}>
          <span style={{ color: meta.color }}>{meta.icon}</span> {meta.label}
        </h3>
        {card.connected ? (
          <span className="badge ok">Score {card.creator_score ?? "—"}</span>
        ) : (
          <span className="badge">Not connected</span>
        )}
      </div>

      {post ? (
        <a href={post.permalink ?? "#"} target="_blank" rel="noopener noreferrer">
          {post.thumbnail_url ? (
            <img className="thumb" src={post.thumbnail_url} alt={post.title ?? "Latest content"} />
          ) : (
            <div className="thumb placeholder">No thumbnail</div>
          )}
          <div className="post-title" title={post.title ?? undefined}>
            {post.title ?? "Untitled"}
          </div>
          <div className="muted">
            <span className="badge">{post.content_type}</span> · {formatDate(post.published_at)}
          </div>
        </a>
      ) : (
        <div className="thumb placeholder">{card.connected ? "No content synced yet" : "Connect to start tracking"}</div>
      )}

      <div className="stats">
        <Stat label="Views" value={formatNumber(card.views)} />
        <Stat label={card.likes_label} value={formatNumber(card.likes)} />
        <Stat label="Comments" value={formatNumber(card.comments)} />
        <Stat label="Growth 24h" value={formatPercent(card.growth_pct)} className={growthClass} />
      </div>
    </section>
  );
}

function Stat({ label, value, className = "" }: { label: string; value: string; className?: string }) {
  return (
    <div className="stat">
      <div className={`value ${className}`}>{value}</div>
      <div className="label">{label}</div>
    </div>
  );
}
