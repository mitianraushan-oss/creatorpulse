import { memo, type CSSProperties } from "react";
import { CONTENT_TYPE_LABEL, PLATFORM_META, formatNumber } from "@/lib/format";
import type { TrendingPost } from "@/lib/types";
import { TrendIndicator } from "./TrendIndicator";

function ViralScore({ score }: { score: number }) {
  const tier = score >= 70 ? "hot" : score >= 40 ? "warm" : "cool";
  return (
    <div className={`viral-score ${tier}`} title="Momentum vs. the creator's other posts, engagement and growth">
      <div className="viral-score-head">
        <span>Viral score</span>
        <strong>{score}</strong>
      </div>
      <div className="viral-meter" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={score} aria-label="Viral score">
        <span style={{ width: `${score}%` }} />
      </div>
    </div>
  );
}

const TrendingCard = memo(function TrendingCard({ post }: { post: TrendingPost }) {
  const meta = PLATFORM_META[post.platform];
  const title = post.title ?? "Untitled";
  return (
    <a
      className="glass hoverable trending-card"
      href={post.permalink ?? undefined}
      target="_blank"
      rel="noopener noreferrer"
      style={{ "--platform": meta.color } as CSSProperties}
    >
      <div className="trending-thumb">
        {post.thumbnail_url ? (
          <img src={post.thumbnail_url} alt={title} loading="lazy" decoding="async" referrerPolicy="no-referrer" />
        ) : (
          <div className="thumb placeholder">No thumbnail</div>
        )}
        <span className="platform-chip overlay">
          <span aria-hidden="true">{meta.icon}</span> {meta.label}
        </span>
        <span className="type-chip">{CONTENT_TYPE_LABEL[post.content_type]}</span>
      </div>
      <div className="trending-body">
        <div className="post-title" title={title}>{title}</div>
        <div className="muted ellipsis">{post.creator_name}</div>
        <div className="trending-stats">
          <span><strong>{formatNumber(post.views)}</strong> <span className="muted">views</span></span>
          <TrendIndicator value={post.growth_pct} emptyLabel="New" />
        </div>
        <ViralScore score={post.viral_score} />
      </div>
    </a>
  );
});

export function TrendingContentGrid({ posts }: { posts: TrendingPost[] }) {
  if (!posts.length) {
    return <p className="glass muted lb-empty">No content gained views in this period yet.</p>;
  }
  return (
    <div className="trending-grid">
      {posts.map((p) => <TrendingCard key={p.post_id} post={p} />)}
    </div>
  );
}
