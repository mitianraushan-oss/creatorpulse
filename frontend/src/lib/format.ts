import type { ContentType, Platform } from "./types";

export const PLATFORM_META: Record<Platform, { label: string; color: string; icon: string }> = {
  youtube: { label: "YouTube", color: "#ff3b30", icon: "▶" },
  instagram: { label: "Instagram", color: "#d62976", icon: "◎" },
  facebook: { label: "Facebook", color: "#1877f2", icon: "f" },
};

export const CONTENT_TYPE_LABEL: Record<ContentType, string> = {
  video: "Video",
  short: "Short",
  reel: "Reel",
  post: "Post",
  story: "Story",
};

const compact = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });

export function formatNumber(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : compact.format(value);
}

export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(1)}%`;
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function formatAxisTime(iso: string, bucketMinutes: number): string {
  const d = new Date(iso);
  return bucketMinutes < 24 * 60
    ? d.toLocaleString(undefined, { weekday: bucketMinutes > 60 ? "short" : undefined, hour: "2-digit", minute: "2-digit" })
    : d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}
