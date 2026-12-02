"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { InstagramWatchlistSection } from "@/components/leaderboard/InstagramWatchlistSection";
import { LeaderboardInsightsPanel } from "@/components/leaderboard/LeaderboardInsightsPanel";
import { LeaderboardTable } from "@/components/leaderboard/LeaderboardTable";
import { SegmentedControl, type SegmentOption } from "@/components/leaderboard/SegmentedControl";
import { TopCreatorCard } from "@/components/leaderboard/TopCreatorCard";
import { TrendingContentGrid } from "@/components/leaderboard/TrendingContentGrid";
import { YouTubeTrendingSection } from "@/components/leaderboard/YouTubeTrendingSection";
import { RequireAuth } from "@/components/RequireAuth";
import { ApiError, api } from "@/lib/api";
import { PLATFORM_META, formatDate } from "@/lib/format";
import type { LeaderboardResponse, LeaderboardSort, Platform, PlatformFilter, TrendRange } from "@/lib/types";

const PAGE_SIZE = 25;
const REFRESH_MS = 5 * 60 * 1000;
const SUMMARY_PLATFORMS: Platform[] = ["instagram", "facebook", "youtube"];

const PLATFORM_OPTIONS: SegmentOption<PlatformFilter>[] = [
  { value: "all", label: "All Platforms" },
  ...SUMMARY_PLATFORMS.map((p) => ({ value: p, label: PLATFORM_META[p].label, color: PLATFORM_META[p].color })),
];

const RANGE_OPTIONS: SegmentOption<TrendRange>[] = [
  { value: "24h", label: "Last 24 Hours" },
  { value: "7d", label: "Last 7 Days" },
  { value: "30d", label: "Last 30 Days" },
];

const RANGE_LABEL: Record<TrendRange, string> = { "24h": "24h", "7d": "7 days", "30d": "30 days" };

function Leaderboard() {
  const [platform, setPlatform] = useState<PlatformFilter>("all");
  const [range, setRange] = useState<TrendRange>("24h");
  const [sort, setSort] = useState<LeaderboardSort>("views");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<LeaderboardResponse | null>(null);
  const [loadedKey, setLoadedKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const query = useMemo(() => {
    const params = new URLSearchParams({ range, sort, limit: String(PAGE_SIZE), offset: String(offset) });
    if (platform !== "all") params.set("platform", platform);
    return params.toString();
  }, [platform, range, sort, offset]);
  const requestKey = `${query}#${reloadKey}`;
  const loading = loadedKey !== requestKey;

  useEffect(() => {
    const controller = new AbortController();
    api
      .get<LeaderboardResponse>(`/dashboard/leaderboard?${query}`, { signal: controller.signal })
      .then((res) => {
        setData(res);
        setError(null);
      })
      .catch((e: unknown) => {
        if (!controller.signal.aborted) setError(e instanceof ApiError ? e.message : "Could not load the leaderboard.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadedKey(requestKey);
      });
    return () => controller.abort();
  }, [query, requestKey]);

  useEffect(() => {
    const id = setInterval(() => setReloadKey((k) => k + 1), REFRESH_MS);
    return () => clearInterval(id);
  }, []);

  // Filter changes start from the first page.
  const changePlatform = useCallback((p: PlatformFilter) => { setPlatform(p); setOffset(0); }, []);
  const changeRange = useCallback((r: TrendRange) => { setRange(r); setOffset(0); }, []);
  const changeSort = useCallback((s: LeaderboardSort) => { setSort(s); setOffset(0); }, []);

  const rangeLabel = RANGE_LABEL[range];

  return (
    <div className="lb-page">
      <header className="lb-header">
        <div>
          <h1 className="section-title" style={{ fontSize: 26 }}>Creator Leaderboard</h1>
          <p className="muted" style={{ margin: "4px 0 0" }}>
            Top performing creators ranked by views gained in the last {rangeLabel}
            {data && ` · updated ${formatDate(data.generated_at)}`}
          </p>
        </div>
        <button className="btn secondary" onClick={() => setReloadKey((k) => k + 1)} disabled={loading}>
          {loading ? "Refreshing…" : "Refresh"}
        </button>
      </header>

      <div className="lb-filters">
        <SegmentedControl ariaLabel="Platform" options={PLATFORM_OPTIONS} value={platform} onChange={changePlatform} />
        <SegmentedControl ariaLabel="Time range" options={RANGE_OPTIONS} value={range} onChange={changeRange} />
      </div>

      {error && <div className="notice error" role="alert">{error}</div>}

      <div className={`lb-content${loading && data ? " is-loading" : ""}`}>
        <div className="lb-top-grid">
          {data
            ? SUMMARY_PLATFORMS.map((p) => (
                <TopCreatorCard key={p} platform={p} entry={data.top_by_platform[p]} rangeLabel={rangeLabel} />
              ))
            : SUMMARY_PLATFORMS.map((p) => <div key={p} className="glass skeleton top-card" />)}
        </div>

        <div className="toolbar">
          <h2 className="section-title">Rankings</h2>
          {data && <span className="muted">{data.total.toLocaleString()} creators</span>}
        </div>
        <LeaderboardTable
          entries={data?.entries ?? []}
          sort={sort}
          onSortChange={changeSort}
          total={data?.total ?? 0}
          offset={offset}
          limit={PAGE_SIZE}
          onPageChange={setOffset}
          rangeLabel={rangeLabel}
          loading={loading}
        />

        <div className="toolbar">
          <h2 className="section-title">Your Trending Content</h2>
        </div>
        {data ? <TrendingContentGrid posts={data.trending} /> : <div className="glass skeleton lb-empty" />}
      </div>

      {/* Platform-wide chart: independent of the creator filters and time range above. */}
      {(platform === "all" || platform === "youtube") && <YouTubeTrendingSection />}
      {(platform === "all" || platform === "instagram") && <InstagramWatchlistSection />}

      <div className={`lb-content${loading && data ? " is-loading" : ""}`}>
        <div className="toolbar">
          <h2 className="section-title">AI Insights</h2>
          {data && <span className="badge">{data.insights.model}</span>}
        </div>
        {data ? (
          <LeaderboardInsightsPanel insights={data.insights} rangeLabel={rangeLabel} />
        ) : (
          <div className="glass skeleton lb-empty" />
        )}
      </div>
    </div>
  );
}

export default function LeaderboardPage() {
  return (
    <RequireAuth>
      <Leaderboard />
    </RequireAuth>
  );
}
