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
