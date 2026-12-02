export type Platform = "youtube" | "instagram" | "facebook";
export type ContentType = "video" | "short" | "reel" | "post" | "story";
export type Role = "admin" | "creator" | "viewer";
export type TrendRange = "24h" | "7d" | "30d";

export const PLATFORMS: Platform[] = ["youtube", "instagram", "facebook"];

export interface User {
  id: string;
  email: string;
  full_name: string | null;
  role: Role;
  is_active: boolean;
  timezone: string;
  alert_email_enabled: boolean;
  views_alert_threshold: number | null;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: "bearer";
  expires_in: number;
}

export interface Post {
  id: string;
  platform: Platform;
  content_type: ContentType;
  external_id: string;
  title: string | null;
  thumbnail_url: string | null;
  permalink: string | null;
  published_at: string;
  latest_views: number;
  latest_likes: number;
  latest_comments: number;
  latest_shares: number | null;
  growth_rate: number | null;
  views_per_hour: number | null;
  creator_score: number | null;
  last_synced_at: string | null;
}

export interface PlatformCardData {
  platform: Platform;
  connected: boolean;
  latest_post: Post | null;
  views: number;
  likes: number;
  comments: number;
  growth_pct: number | null;
  creator_score: number | null;
  likes_label: string;
}

export interface DashboardOverview {
  creator_score: number | null;
  cards: PlatformCardData[];
  generated_at: string;
}

export interface TrendPoint {
  timestamp: string;
  views: number;
  likes: number;
  comments: number;
}

export interface TrendSeries {
  platform: Platform;
  range: TrendRange;
  bucket_minutes: number;
  points: TrendPoint[];
}

export interface CreatorScore {
  score: number | null;
  platforms: Record<Platform, number | null>;
  components: { name: string; value: number | null; weight: number; score: number | null }[];
}

export type InsightType = "performance_summary" | "prediction" | "posting_recommendation" | "content_ideas";

export interface Insight {
  id: string;
  platform: Platform | null;
  post_id: string | null;
  insight_type: InsightType;
  title: string;
  summary: string;
  payload: Record<string, unknown>;
  model: string | null;
  created_at: string;
}

export interface SocialAccount {
  id: string;
  platform: Platform;
  external_id: string;
  handle: string | null;
  display_name: string | null;
  avatar_url: string | null;
  follower_count: number | null;
  creator_score: number | null;
}

export interface Connection {
  id: string;
  platform: Platform;
  status: "active" | "expired" | "error" | "revoked";
  token_expires_at: string | null;
  last_synced_at: string | null;
  last_error: string | null;
  accounts: SocialAccount[];
}

export interface SyncReport {
  connections: number;
  accounts: number;
  posts_updated: number;
  snapshots_created: number;
  alerts_triggered: number;
  errors: string[];
}

export interface Alert {
  id: string;
  post_id: string;
  alert_type: "views_threshold" | "viral_growth" | "engagement_drop";
  message: string;
  delivered: boolean;
  triggered_at: string;
}

export type LeaderboardSort = "views" | "growth" | "engagement" | "posts";
export type PlatformFilter = Platform | "all";

export interface LeaderboardEntry {
  rank: number;
  account_id: string;
  platform: Platform;
  display_name: string;
  handle: string | null;
  avatar_url: string | null;
  follower_count: number | null;
  /** Views gained during the selected range. */
  views: number;
  /** Change vs. the previous period of the same length; null when there is no earlier data. */
  growth_pct: number | null;
  /** (likes + comments + shares) / views, as a percentage. */
  engagement_rate: number | null;
  /** Posts published during the selected range. */
  posts: number;
}

export interface TrendingPost {
  post_id: string;
  account_id: string;
  creator_name: string;
  platform: Platform;
  content_type: ContentType;
  title: string | null;
  thumbnail_url: string | null;
  permalink: string | null;
  views: number;
  growth_pct: number | null;
  /** 0–100 momentum score. */
  viral_score: number;
}

export interface LeaderboardInsights {
  top_category: {
    content_type: ContentType;
    platform: Platform | null;
    views: number;
    share_pct: number;
    posts: number;
  } | null;
  fastest_growing: {
    account_id: string;
    creator_name: string;
    platform: Platform;
    growth_pct: number;
  } | null;
  opportunities: string[];
  model: string;
}

export interface LeaderboardResponse {
  range: TrendRange;
  platform: Platform | null;
  sort: LeaderboardSort;
  total: number;
  limit: number;
  offset: number;
  top_by_platform: Record<Platform, LeaderboardEntry | null>;
  entries: LeaderboardEntry[];
  trending: TrendingPost[];
  insights: LeaderboardInsights;
  generated_at: string;
}

export type TrendingRegion = "IN" | "US" | "GB" | "AU" | "CA" | "PK" | "LK";
export type TrendingCategory =
  | "all" | "sports" | "music" | "gaming" | "entertainment" | "news" | "people" | "comedy" | "howto" | "science";

export interface YouTubeTrendingVideo {
  rank: number;
  video_id: string;
  title: string | null;
  channel_id: string;
  channel_title: string;
  channel_avatar_url: string | null;
  thumbnail_url: string | null;
  permalink: string | null;
  content_type: ContentType;
  published_at: string;
  duration_seconds: number | null;
  views: number;
  likes: number;
  comments: number;
  /** Average views per hour since publishing. */
  views_per_hour: number | null;
  /** (likes + comments) / views as a %; null when the channel hides likes. */
  engagement_rate: number | null;
}

export interface YouTubeTrendingResponse {
  region: TrendingRegion;
  category: TrendingCategory;
  fetched_at: string;
  videos: YouTubeTrendingVideo[];
  note: string | null;
}

export type WatchedPostSort = "views" | "interactions" | "engagement" | "recent";

export interface WatchedAccount {
  id: string;
  platform: Platform;
  username: string;
  display_name: string | null;
  avatar_url: string | null;
  profile_url: string;
  follower_count: number | null;
  media_count: number | null;
  /** Followers gained over growth_window_days; null until there is history. */
  follower_change: number | null;
  follower_growth_pct: number | null;
  growth_window_days: number | null;
  /** Mean (likes + comments) / followers of recent posts, %. */
  avg_engagement_pct: number | null;
  /** Mean views of recent Reels/videos (photos have no public views). */
  avg_reel_views: number | null;
  /** Total views of Reels/videos published in the last 7 days. */
  views_last_7d: number | null;
  posts_last_7d: number;
  last_synced_at: string | null;
  last_error: string | null;
}

export interface WatchedPost {
  id: string;
  account_id: string;
  username: string;
  display_name: string | null;
  avatar_url: string | null;
  format: "reel" | "video" | "carousel" | "post";
  caption: string | null;
  image_url: string | null;
  permalink: string | null;
  published_at: string;
  /** null when the account hides like counts. */
  likes: number | null;
  comments: number | null;
  /** Public play count; only Reels/videos have one. */
  views: number | null;
  engagement_pct: number | null;
}

export interface WatchlistResponse {
  platform: Platform;
  accounts: WatchedAccount[];
  top_posts: WatchedPost[];
  max_accounts: number;
  /** Imported followed usernames not yet on the watchlist. */
  following: string[];
  following_count: number;
  note: string | null;
  generated_at: string;
}

export interface FollowingImportResult {
  imported: number;
  skipped: number;
}
