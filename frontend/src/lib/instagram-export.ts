const USERNAME = /^[A-Za-z0-9._]{1,30}$/;
const PROFILE_URL = /instagram\.com\/(?:_u\/)?([A-Za-z0-9._]{1,30})/gi;
const RESERVED = new Set(["accounts", "explore", "p", "reel", "reels", "stories", "direct", "about", "legal"]);

function addUsername(out: Set<string>, value: string | undefined) {
  const name = value?.trim().replace(/^@/, "").toLowerCase();
  if (name && USERNAME.test(name) && !RESERVED.has(name)) out.add(name);
}

function addFromUrls(out: Set<string>, text: string) {
  for (const match of text.matchAll(PROFILE_URL)) addUsername(out, match[1]);
}

function walkJson(node: unknown, out: Set<string>) {
  if (Array.isArray(node)) {
    node.forEach((n) => walkJson(n, out));
    return;
  }
  if (!node || typeof node !== "object") return;
  const obj = node as Record<string, unknown>;
  // Export entries look like {"title": "user", "string_list_data": [{"href": ".../user", "value": "user"}]}.
  if (Array.isArray(obj.string_list_data)) {
    for (const item of obj.string_list_data as Record<string, unknown>[]) {
      if (typeof item.value === "string") addUsername(out, item.value);
      if (typeof item.href === "string") addFromUrls(out, item.href);
    }
    if (typeof obj.title === "string") addUsername(out, obj.title);
  }
  Object.values(obj).forEach((v) => walkJson(v, out));
}

/**
 * Extract usernames from Instagram's "Download your information" following export
 * (following.json or following.html) or from a pasted list of usernames / profile links.
 */
export function parseFollowingExport(text: string): string[] {
  const out = new Set<string>();
  const trimmed = text.trim();
  if (trimmed.startsWith("{") || trimmed.startsWith("[")) {
    try {
      walkJson(JSON.parse(trimmed), out);
      return [...out].sort();
    } catch {
      // Not valid JSON; fall through to text parsing.
    }
  }
  if (/<html|<a\s/i.test(trimmed)) {
    addFromUrls(out, trimmed);
  } else {
    for (const token of trimmed.split(/[\s,;]+/)) {
      if (token.includes("instagram.com")) addFromUrls(out, token);
      else addUsername(out, token);
    }
  }
  return [...out].sort();
}
