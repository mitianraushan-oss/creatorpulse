"use client";

import { memo, useCallback, useEffect, useRef, useState, type ChangeEvent, type CSSProperties, type FormEvent } from "react";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { PLATFORM_META, formatDate, formatNumber } from "@/lib/format";
import { parseFollowingExport } from "@/lib/instagram-export";
import type {
  FollowingImportResult,
  WatchedAccount,
  WatchedPost,
  WatchedPostSort,
  WatchlistResponse,
} from "@/lib/types";
import { CreatorAvatar } from "./CreatorAvatar";
import { SegmentedControl, type SegmentOption } from "./SegmentedControl";
import { TrendIndicator } from "./TrendIndicator";

const IG = PLATFORM_META.instagram;
const SORT_OPTIONS: SegmentOption<WatchedPostSort>[] = [
  { value: "views", label: "Most views" },
  { value: "interactions", label: "Most interactions" },
  { value: "engagement", label: "Highest engagement" },
  { value: "recent", label: "Newest" },
];
const FORMAT_LABEL: Record<WatchedPost["format"], string> = { reel: "Reel", video: "Video", carousel: "Carousel", post: "Post" };

function formatPct(value: number | null, digits = 2): string {
  return value === null ? "—" : `${value.toFixed(digits)}%`;
}

const WatchedAccountCard = memo(function WatchedAccountCard({
  account,
  onRemove,
  removing,
}: {
  account: WatchedAccount;
  onRemove?: (account: WatchedAccount) => void;
  removing: boolean;
}) {
  const name = account.display_name ?? account.username;
  const growthTitle = account.growth_window_days ? `Follower change over the last ${account.growth_window_days} days` : "Growth appears after the next refresh";
  return (
    <section className="glass hoverable watch-card" style={{ "--platform": IG.color } as CSSProperties}>
      <div className="watch-card-head">
        <CreatorAvatar name={name} url={account.avatar_url} platform="instagram" size={44} />
        <div className="min-w-0" style={{ flex: 1 }}>
          <div className="creator-name ellipsis" title={name}>{name}</div>
          <a className="muted ellipsis" href={account.profile_url} target="_blank" rel="noopener noreferrer">
            @{account.username}
          </a>
        </div>
        {onRemove && (
          <button
            type="button"
            className="icon-btn"
            aria-label={`Remove @${account.username} from watchlist`}
            title="Remove"
            disabled={removing}
            onClick={() => onRemove(account)}
          >
            ×
          </button>
        )}
      </div>
      <div className="watch-stats">
        <div>
          <div className="value">{formatNumber(account.follower_count)}</div>
          <div className="label">Followers</div>
        </div>
        <div title={growthTitle}>
          <div className="value"><TrendIndicator value={account.follower_growth_pct} emptyLabel="Tracking" /></div>
          <div className="label">
            {account.follower_change === null ? "Growth" : `${account.follower_change >= 0 ? "+" : ""}${formatNumber(account.follower_change)}`}
          </div>
        </div>
        <div title="Average (likes + comments) / followers of recent posts">
          <div className="value">{formatPct(account.avg_engagement_pct)}</div>
          <div className="label">Engagement</div>
        </div>
        <div title="Average views of recent Reels and videos">
          <div className="value">{formatNumber(account.avg_reel_views)}</div>
          <div className="label">Avg views</div>
        </div>
      </div>
      <div className="muted watch-week">
        This week: {account.posts_last_7d} {account.posts_last_7d === 1 ? "post" : "posts"}
        {account.views_last_7d !== null && ` · ${formatNumber(account.views_last_7d)} Reel views`}
      </div>
      {account.last_error && <p className="error watch-error">{account.last_error}</p>}
    </section>
  );
});

const WatchedPostCard = memo(function WatchedPostCard({ post }: { post: WatchedPost }) {
  const name = post.display_name ?? post.username;
  const caption = post.caption?.split("\n")[0] || "Untitled";
  return (
    <a
      className="glass hoverable trending-card"
      href={post.permalink ?? undefined}
      target="_blank"
      rel="noopener noreferrer"
      style={{ "--platform": IG.color } as CSSProperties}
    >
      <div className="trending-thumb square">
        {post.image_url ? (
          <img src={post.image_url} alt={caption} loading="lazy" decoding="async" referrerPolicy="no-referrer" />
        ) : (
          <div className="thumb placeholder">No preview</div>
        )}
        <span className="type-chip">{FORMAT_LABEL[post.format]}</span>
      </div>
      <div className="trending-body">
        <div className="post-title" title={post.caption ?? undefined}>{caption}</div>
        <div className="channel-line">
          <CreatorAvatar name={name} url={post.avatar_url} platform="instagram" size={22} />
          <span className="muted ellipsis">@{post.username}</span>
        </div>
        <div className="trending-stats">
          {post.views !== null ? (
            <span>
              <strong>{formatNumber(post.views)}</strong> <span className="muted">views</span>
            </span>
          ) : (
            <span className="muted" title="Instagram only shares views for Reels and videos">No views (photo)</span>
          )}
          <span>
            <strong>{post.likes === null ? "Hidden" : formatNumber(post.likes)}</strong> <span className="muted">likes</span>
          </span>
        </div>
        <div className="trending-stats muted">
          <span title="(likes + comments) / followers">
            {formatNumber(post.comments)} comments · {formatPct(post.engagement_pct)}
          </span>
          <span>{formatDate(post.published_at).split(",")[0]}</span>
        </div>
      </div>
    </a>
  );
});

/** Benchmark public Instagram business/creator accounts the user doesn't own (via Business Discovery). */
export function InstagramWatchlistSection() {
  const { canEdit } = useAuth();
  const [sort, setSort] = useState<WatchedPostSort>("views");
  const [data, setData] = useState<WatchlistResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [username, setUsername] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    api
      .get<WatchlistResponse>(`/watchlist?sort=${sort}`, { signal: controller.signal })
      .then((res) => {
        setData(res);
        setError(null);
      })
      .catch((e: unknown) => {
        if (!controller.signal.aborted) setError(e instanceof ApiError ? e.message : "Could not load the watchlist.");
      });
    return () => controller.abort();
  }, [sort]);

  const run = useCallback(async (key: string, action: () => Promise<WatchlistResponse | void>) => {
    setBusy(key);
    setError(null);
    setInfo(null);
    try {
      const res = await action();
      if (res) setData(res);
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong.");
      return false;
    } finally {
      setBusy(null);
    }
  }, []);

  async function add(event: FormEvent) {
    event.preventDefault();
    if (!username.trim()) return;
    const ok = await run("add", () => api.post<WatchlistResponse>(`/watchlist?sort=${sort}`, { username }));
    if (ok) setUsername("");
  }

  async function importFollowing(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    const usernames = parseFollowingExport(await file.text());
    if (!usernames.length) {
      setError("No usernames found in that file. Choose following.json (or following.html) from your Instagram export.");
      return;
    }
    let imported = 0;
    const ok = await run("import", async () => {
      imported = (await api.put<FollowingImportResult>("/watchlist/following", { usernames })).imported;
      return api.get<WatchlistResponse>(`/watchlist?sort=${sort}`);
    });
    if (ok) setInfo(`Imported ${imported.toLocaleString()} accounts you follow. Pick one from the search box to watch it.`);
  }

  const remove = useCallback(
    (account: WatchedAccount) =>
      run(`remove-${account.id}`, async () => {
        await api.delete<void>(`/watchlist/${account.id}`);
        return api.get<WatchlistResponse>(`/watchlist?sort=${sort}`);
      }),
    [run, sort],
  );

  const accounts = data?.accounts ?? [];
  const full = data ? accounts.length >= data.max_accounts : false;

  return (
    <section aria-labelledby="ig-watchlist-title">
      <div className="toolbar">
        <div>
          <h2 id="ig-watchlist-title" className="section-title">
            <span style={{ color: IG.color }} aria-hidden="true">{IG.icon}</span> Instagram Watchlist
          </h2>
          <p className="muted" style={{ margin: "4px 0 0" }}>
            Benchmark public business and creator accounts: followers, Reel views, likes and comments.
          </p>
        </div>
        {canEdit && accounts.length > 0 && (
          <button className="btn secondary" onClick={() => run("refresh", () => api.post<WatchlistResponse>(`/watchlist/refresh?sort=${sort}`))} disabled={!!busy}>
            {busy === "refresh" ? "Refreshing…" : "Refresh"}
          </button>
        )}
      </div>

      {canEdit && (
        <>
          <form className="watch-add" onSubmit={add}>
            <input
              className="input"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder={
                data?.following.length
                  ? `Search ${data.following.length.toLocaleString()} accounts you follow, or type any username`
                  : "Instagram username or profile link, e.g. icc"
              }
              aria-label="Instagram username to watch"
              list={data?.following.length ? "ig-following-options" : undefined}
              autoComplete="off"
              disabled={busy === "add" || full}
              maxLength={200}
            />
            {data && data.following.length > 0 && (
              <datalist id="ig-following-options">
                {data.following.map((u) => <option key={u} value={u} />)}
              </datalist>
            )}
            <button className="btn" type="submit" disabled={!!busy || !username.trim() || full} style={{ background: IG.color }}>
              {busy === "add" ? "Looking up…" : "Add"}
            </button>
          </form>
          <div className="watch-import">
            <input ref={fileInput} type="file" accept=".json,.html,.txt,application/json,text/html,text/plain" hidden onChange={importFollowing} />
            <button type="button" className="btn secondary" disabled={!!busy} onClick={() => fileInput.current?.click()}>
              {busy === "import" ? "Importing…" : data?.following_count ? "Re-import following list" : "Import accounts I follow"}
            </button>
            <span className="muted">
              {data?.following_count
                ? `${data.following_count.toLocaleString()} followed accounts imported`
                : "Instagram doesn't share who you follow with apps, so import it from your Instagram data export."}
            </span>
            <details className="watch-help">
              <summary>How do I get the file?</summary>
              <ol>
                <li>In Instagram, open <strong>Accounts Center → Your information and permissions → Download your information</strong>.</li>
                <li>Choose <strong>Some of your information → Followers and following</strong>, format <strong>JSON</strong>, date range <strong>All time</strong>.</li>
                <li>When the download is ready (usually minutes), unzip it and pick <code>connections/followers_and_following/following.json</code> here.</li>
              </ol>
              <p className="muted">Only usernames are read; the file never leaves this app. Personal (non-business) accounts can&apos;t be watched.</p>
            </details>
          </div>
        </>
      )}

      {error && <div className="notice error" role="alert">{error}</div>}
      {info && <div className="notice" role="status">{info}</div>}
      {data?.note && <div className="notice">{data.note}</div>}

      {!data && !error ? (
        <div className="glass skeleton lb-empty" />
      ) : accounts.length === 0 ? (
        <p className="glass muted lb-empty">
          No accounts yet. Add public Instagram business or creator accounts in your niche (for example <strong>icc</strong> or{" "}
          <strong>espncricinfo</strong>) to compare their growth and top posts with yours.
        </p>
      ) : (
        <>
          <div className="watch-grid">
            {accounts.map((a) => (
              <WatchedAccountCard key={a.id} account={a} onRemove={canEdit ? remove : undefined} removing={busy === `remove-${a.id}`} />
            ))}
          </div>

          <div className="toolbar">
            <h3 className="section-title" style={{ fontSize: 17 }}>Top posts this week</h3>
            <SegmentedControl ariaLabel="Sort watched posts" options={SORT_OPTIONS} value={sort} onChange={setSort} />
          </div>
          {data && data.top_posts.length ? (
            <div className="trending-grid">
              {data.top_posts.map((p) => <WatchedPostCard key={p.id} post={p} />)}
            </div>
          ) : (
            <p className="glass muted lb-empty">None of these accounts posted in the last 7 days.</p>
          )}
        </>
      )}
    </section>
  );
}
