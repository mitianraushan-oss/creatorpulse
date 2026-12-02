import type { CSSProperties } from "react";
import { PLATFORM_META, formatNumber } from "@/lib/format";
import type { LeaderboardEntry, Platform } from "@/lib/types";
import { CreatorAvatar } from "./CreatorAvatar";
import { TrendIndicator } from "./TrendIndicator";

interface TopCreatorCardProps {
  platform: Platform;
  entry: LeaderboardEntry | null;
  rangeLabel: string;
}

export function TopCreatorCard({ platform, entry, rangeLabel }: TopCreatorCardProps) {
  const meta = PLATFORM_META[platform];
  return (
    <section className="glass hoverable top-card" style={{ "--platform": meta.color } as CSSProperties}>
      <div className="top-card-label">
        <span className="platform-chip">
          <span aria-hidden="true">{meta.icon}</span> {meta.label}
        </span>
        <span className="muted">Top creator</span>
      </div>

      {entry ? (
        <>
          <div className="top-card-creator">
            <CreatorAvatar name={entry.display_name} url={entry.avatar_url} platform={platform} size={56} />
            <div className="min-w-0">
              <div className="creator-name ellipsis" title={entry.display_name}>{entry.display_name}</div>
              {entry.handle && (
                <div className="muted ellipsis">{entry.handle.startsWith("@") ? entry.handle : `@${entry.handle}`}</div>
              )}
            </div>
          </div>
          <div className="top-card-metric">
            <div>
              <div className="big-number">{formatNumber(entry.views)}</div>
              <div className="muted">views · {rangeLabel}</div>
            </div>
            <TrendIndicator value={entry.growth_pct} emptyLabel="New" />
          </div>
        </>
      ) : (
        <p className="muted top-card-empty">No {meta.label} creators tracked yet.</p>
      )}
    </section>
  );
}
