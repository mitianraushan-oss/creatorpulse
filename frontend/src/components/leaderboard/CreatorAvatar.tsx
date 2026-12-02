"use client";

import { memo, useState } from "react";
import { PLATFORM_META } from "@/lib/format";
import type { Platform } from "@/lib/types";

interface CreatorAvatarProps {
  name: string;
  url: string | null;
  platform: Platform;
  size?: number;
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return (parts.length > 1 ? parts[0][0] + parts[parts.length - 1][0] : name.slice(0, 2)).toUpperCase();
}

/** Profile picture with a platform-colored ring; falls back to initials when the CDN URL is missing or expired. */
export const CreatorAvatar = memo(function CreatorAvatar({ name, url, platform, size = 40 }: CreatorAvatarProps) {
  const [failed, setFailed] = useState(false);
  const color = PLATFORM_META[platform].color;
  const style = { width: size, height: size, borderColor: color, fontSize: Math.round(size * 0.38) };

  if (!url || failed) {
    return (
      <span className="avatar avatar-fallback" style={{ ...style, background: `${color}33` }} aria-label={name}>
        {initials(name)}
      </span>
    );
  }
  return (
    <img
      className="avatar"
      style={style}
      src={url}
      alt={name}
      width={size}
      height={size}
      loading="lazy"
      decoding="async"
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
    />
  );
});
