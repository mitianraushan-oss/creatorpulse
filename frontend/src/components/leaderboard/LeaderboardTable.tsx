"use client";

import { memo, type CSSProperties } from "react";
import { PLATFORM_META, formatNumber } from "@/lib/format";
import type { LeaderboardEntry, LeaderboardSort } from "@/lib/types";
import { CreatorAvatar } from "./CreatorAvatar";
import { TrendIndicator } from "./TrendIndicator";

interface LeaderboardTableProps {
  entries: LeaderboardEntry[];
  sort: LeaderboardSort;
  onSortChange: (sort: LeaderboardSort) => void;
  total: number;
  offset: number;
  limit: number;
  onPageChange: (offset: number) => void;
  rangeLabel: string;
  loading?: boolean;
}

const SORTABLE: { key: LeaderboardSort; label: (range: string) => string }[] = [
  { key: "views", label: (r) => `Views (${r})` },
  { key: "growth", label: () => "Growth" },
  { key: "engagement", label: () => "Engagement" },
  { key: "posts", label: () => "Posts" },
];

function formatEngagement(value: number | null): string {
  return value === null ? "—" : `${value.toFixed(value >= 10 ? 1 : 2)}%`;
}

const LeaderboardRow = memo(function LeaderboardRow({ entry, rangeLabel }: { entry: LeaderboardEntry; rangeLabel: string }) {
  const meta = PLATFORM_META[entry.platform];
  return (
    <tr style={{ "--platform": meta.color } as CSSProperties}>
      <td data-label="Rank">
        <span className={`rank-badge${entry.rank <= 3 ? ` rank-${entry.rank}` : ""}`}>{entry.rank}</span>
      </td>
      <td data-label="Creator" className="creator-cell">
        <CreatorAvatar name={entry.display_name} url={entry.avatar_url} platform={entry.platform} size={36} />
        <div className="min-w-0">
          <div className="creator-name ellipsis" title={entry.display_name}>{entry.display_name}</div>
          {entry.follower_count !== null && <div className="muted">{formatNumber(entry.follower_count)} followers</div>}
        </div>
      </td>
      <td data-label="Platform">
        <span className="platform-chip">
          <span aria-hidden="true">{meta.icon}</span> {meta.label}
        </span>
      </td>
      <td data-label={`Views (${rangeLabel})`} className="num strong">{formatNumber(entry.views)}</td>
      <td data-label="Growth" className="num"><TrendIndicator value={entry.growth_pct} /></td>
      <td data-label="Engagement" className="num">{formatEngagement(entry.engagement_rate)}</td>
      <td data-label="Posts" className="num">{entry.posts.toLocaleString()}</td>
    </tr>
  );
});

export function LeaderboardTable({
  entries,
  sort,
  onSortChange,
  total,
  offset,
  limit,
  onPageChange,
  rangeLabel,
  loading = false,
}: LeaderboardTableProps) {
  const from = total === 0 ? 0 : offset + 1;
  const to = Math.min(offset + limit, total);

  return (
    <section className="glass lb-table-card" aria-busy={loading}>
      <div className="lb-table-scroll">
        <table className="lb-table">
          <thead>
            <tr>
              <th scope="col">Rank</th>
              <th scope="col">Creator</th>
              <th scope="col">Platform</th>
              {SORTABLE.map((col) => (
                <th key={col.key} scope="col" className="num" aria-sort={sort === col.key ? "descending" : "none"}>
                  <button type="button" className={`sort-btn${sort === col.key ? " active" : ""}`} onClick={() => onSortChange(col.key)}>
                    {col.label(rangeLabel)} <span aria-hidden="true">{sort === col.key ? "↓" : "↕"}</span>
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {entries.length ? (
              entries.map((e) => <LeaderboardRow key={e.account_id} entry={e} rangeLabel={rangeLabel} />)
            ) : (
              <tr className="empty-row">
                <td colSpan={7} className="muted">
                  {loading ? "Loading creators…" : "No creators match this filter yet."}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {total > limit && (
        <div className="lb-pagination">
          <span className="muted">
            {from}–{to} of {total.toLocaleString()} creators
          </span>
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn secondary" disabled={offset === 0 || loading} onClick={() => onPageChange(Math.max(offset - limit, 0))}>
              Previous
            </button>
            <button className="btn secondary" disabled={to >= total || loading} onClick={() => onPageChange(offset + limit)}>
              Next
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
