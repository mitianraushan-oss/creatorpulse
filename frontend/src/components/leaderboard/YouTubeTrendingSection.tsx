"use client";

import { memo, useEffect, useState, type CSSProperties } from "react";
import { ApiError, api } from "@/lib/api";
import { CONTENT_TYPE_LABEL, PLATFORM_META, formatDate, formatNumber } from "@/lib/format";
import type { TrendingCategory, TrendingRegion, YouTubeTrendingResponse, YouTubeTrendingVideo } from "@/lib/types";
import { CreatorAvatar } from "./CreatorAvatar";

const REGIONS: { value: TrendingRegion; label: string }[] = [
  { value: "IN", label: "India" },
  { value: "US", label: "United States" },
  { value: "GB", label: "United Kingdom" },
  { value: "AU", label: "Australia" },
  { value: "CA", label: "Canada" },
  { value: "PK", label: "Pakistan" },
  { value: "LK", label: "Sri Lanka" },
];

const CATEGORIES: { value: TrendingCategory; label: string }[] = [
  { value: "all", label: "All categories" },
  { value: "sports", label: "Sports" },
  { value: "entertainment", label: "Entertainment" },
  { value: "music", label: "Music" },
  { value: "gaming", label: "Gaming" },
  { value: "news", label: "News & Politics" },
  { value: "people", label: "People & Blogs" },
  { value: "comedy", label: "Comedy" },
  { value: "howto", label: "Howto & Style" },
  { value: "science", label: "Science & Tech" },
];

const YT_COLOR = PLATFORM_META.youtube.color;

const TrendingVideoCard = memo(function TrendingVideoCard({ video }: { video: YouTubeTrendingVideo }) {
  const title = video.title ?? "Untitled";
  return (
    <a
      className="glass hoverable trending-card"
      href={video.permalink ?? undefined}
      target="_blank"
      rel="noopener noreferrer"
      style={{ "--platform": YT_COLOR } as CSSProperties}
    >
      <div className="trending-thumb">
        {video.thumbnail_url ? (
          <img src={video.thumbnail_url} alt={title} loading="lazy" decoding="async" referrerPolicy="no-referrer" />
        ) : (
          <div className="thumb placeholder">No thumbnail</div>
        )}
        <span className="rank-badge overlay-rank">#{video.rank}</span>
        <span className="type-chip">{CONTENT_TYPE_LABEL[video.content_type]}</span>
      </div>
      <div className="trending-body">
        <div className="post-title" title={title}>{title}</div>
        <div className="channel-line">
          <CreatorAvatar name={video.channel_title} url={video.channel_avatar_url} platform="youtube" size={22} />
          <span className="muted ellipsis">{video.channel_title}</span>
        </div>
        <div className="trending-stats">
          <span><strong>{formatNumber(video.views)}</strong> <span className="muted">views</span></span>
          <span className="muted" title="Average views per hour since publishing">
            {formatNumber(video.views_per_hour)}/hr
          </span>
        </div>
        <div className="trending-stats muted">
          <span>{video.engagement_rate === null ? "Likes hidden" : `${video.engagement_rate.toFixed(1)}% engagement`}</span>
          <span>{formatDate(video.published_at).split(",")[0]}</span>
        </div>
      </div>
    </a>
  );
});

interface SelectProps<T extends string> {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (value: T) => void;
}

function Select<T extends string>({ label, value, options, onChange }: SelectProps<T>) {
  return (
    <label className="select-field">
      <span className="sr-only">{label}</span>
      <select className="input" value={value} onChange={(e) => onChange(e.target.value as T)} aria-label={label}>
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    </label>
  );
}

/** YouTube's public "most popular" chart: platform-wide trends, not just the user's own content. */
export function YouTubeTrendingSection({ limit = 12 }: { limit?: number }) {
  const [region, setRegion] = useState<TrendingRegion>("IN");
  const [category, setCategory] = useState<TrendingCategory>("all");
  const [data, setData] = useState<YouTubeTrendingResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loadedKey, setLoadedKey] = useState<string | null>(null);

  const requestKey = `${region}|${category}`;
  const loading = loadedKey !== requestKey;

  useEffect(() => {
    const controller = new AbortController();
    const query = new URLSearchParams({ region, category, limit: String(limit) });
    api
      .get<YouTubeTrendingResponse>(`/dashboard/youtube-trending?${query}`, { signal: controller.signal })
      .then((res) => {
        setData(res);
        setError(null);
      })
      .catch((e: unknown) => {
        if (controller.signal.aborted) return;
        setData(null);
        setError(e instanceof ApiError ? e.message : "Could not load YouTube trending.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadedKey(`${region}|${category}`);
      });
    return () => controller.abort();
  }, [region, category, limit]);

  return (
    <section aria-labelledby="yt-trending-title">
      <div className="toolbar">
        <div>
          <h2 id="yt-trending-title" className="section-title">
            <span style={{ color: YT_COLOR }} aria-hidden="true">{PLATFORM_META.youtube.icon}</span> Trending on YouTube
          </h2>
          <p className="muted" style={{ margin: "4px 0 0" }}>
            YouTube&apos;s public most-popular chart across all creators
            {data && ` · updated ${formatDate(data.fetched_at)}`}
          </p>
        </div>
        <div className="select-row">
          <Select label="Country" value={region} options={REGIONS} onChange={setRegion} />
          <Select label="Category" value={category} options={CATEGORIES} onChange={setCategory} />
        </div>
      </div>

      <div className={`lb-content${loading && data ? " is-loading" : ""}`} aria-busy={loading}>
        {error ? (
          <p className="glass muted lb-empty">{error}</p>
        ) : !data ? (
          <div className="glass skeleton lb-empty" />
        ) : data.videos.length ? (
          <div className="trending-grid">
            {data.videos.map((v) => <TrendingVideoCard key={v.video_id} video={v} />)}
          </div>
        ) : (
          <p className="glass muted lb-empty">{data.note ?? "No trending videos found."}</p>
        )}
      </div>
    </section>
  );
}
