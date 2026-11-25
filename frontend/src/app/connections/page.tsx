"use client";

import { useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useEffect, useState } from "react";
import { RequireAuth } from "@/components/RequireAuth";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { PLATFORM_META, formatDate, formatNumber } from "@/lib/format";
import { PLATFORMS, type Connection, type Platform } from "@/lib/types";

const TOKEN_HELP: Record<Platform, string> = {
  youtube: "OAuth access token with youtube.readonly scope (e.g. from Google OAuth Playground).",
  instagram: "Meta user token with instagram_basic, instagram_manage_insights, pages_show_list.",
  facebook: "Meta user token with pages_show_list, pages_read_engagement, read_insights.",
};

function oauthResultMessage(params: URLSearchParams): string | null {
  const status = params.get("status");
  const platform = params.get("platform") as Platform | null;
  if (!status || !platform || !PLATFORM_META[platform]) return null;
  return status === "connected"
    ? `${PLATFORM_META[platform].label} connected successfully.`
    : `${PLATFORM_META[platform].label} connection failed: ${params.get("message") ?? "unknown error"}`;
}

function Connections() {
  const { canEdit } = useAuth();
  const params = useSearchParams();
  const [connections, setConnections] = useState<Connection[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [manual, setManual] = useState<Platform | null>(null);
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const reload = () => setReloadKey((k) => k + 1);
  const notice = message ?? oauthResultMessage(new URLSearchParams(params.toString()));

  useEffect(() => {
    let active = true;
    api
      .get<Connection[]>("/connections")
      .then((c) => active && setConnections(c))
      .catch((e: ApiError) => active && setMessage(e.message));
    return () => {
      active = false;
    };
  }, [reloadKey]);

  async function startOAuth(platform: Platform) {
    try {
      const { authorization_url } = await api.get<{ authorization_url: string }>(`/connections/${platform}/authorize`);
      window.location.assign(authorization_url);
    } catch (e) {
      setMessage((e as ApiError).message);
    }
  }

  async function submitToken(e: FormEvent) {
    e.preventDefault();
    if (!manual) return;
    setBusy(true);
    try {
      await api.post(`/connections/${manual}/token`, { access_token: token });
      setMessage(`${PLATFORM_META[manual].label} connected.`);
      setManual(null);
      setToken("");
      reload();
    } catch (err) {
      setMessage((err as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  async function disconnect(conn: Connection) {
    if (!confirm(`Disconnect ${PLATFORM_META[conn.platform].label}? Historical data for it will be removed.`)) return;
    try {
      await api.delete(`/connections/${conn.id}`);
      reload();
    } catch (e) {
      setMessage((e as ApiError).message);
    }
  }

  return (
    <>
      <h1 className="section-title" style={{ fontSize: 26, marginBottom: 16 }}>Connections</h1>
      {notice && <div className="notice">{notice}</div>}
      <div className="grid cols-3">
        {PLATFORMS.map((platform) => {
          const meta = PLATFORM_META[platform];
          const conn = connections.find((c) => c.platform === platform);
          return (
            <section key={platform} className="card" style={{ borderTop: `3px solid ${meta.color}` }}>
              <div className="card-header">
                <h3 style={{ margin: 0 }}>{meta.label}</h3>
                {conn ? (
                  <span className={`badge ${conn.status === "active" ? "ok" : "bad"}`}>{conn.status}</span>
                ) : (
                  <span className="badge">not connected</span>
                )}
              </div>
              {conn && (
                <>
                  {conn.accounts.map((a) => (
                    <div key={a.id} style={{ display: "flex", gap: 10, alignItems: "center", marginBottom: 8 }}>
                      {a.avatar_url && <img src={a.avatar_url} alt="" width={36} height={36} style={{ borderRadius: "50%" }} />}
                      <div>
                        <div>{a.display_name ?? a.handle ?? a.external_id}</div>
                        <div className="muted">{formatNumber(a.follower_count)} followers · score {a.creator_score ?? "—"}</div>
                      </div>
                    </div>
                  ))}
                  <div className="muted">Last sync: {formatDate(conn.last_synced_at)}</div>
                  {conn.last_error && <div className="error">{conn.last_error}</div>}
                </>
              )}
              {canEdit && (
                <div style={{ display: "flex", gap: 8, marginTop: 14, flexWrap: "wrap" }}>
                  <button className="btn" onClick={() => startOAuth(platform)}>
                    {conn ? "Reconnect" : "Connect"}
                  </button>
                  <button className="btn secondary" onClick={() => setManual(platform)}>Use token</button>
                  {conn && <button className="btn danger" onClick={() => disconnect(conn)}>Disconnect</button>}
                </div>
              )}
            </section>
          );
        })}
      </div>

      {manual && (
        <form className="card" style={{ marginTop: 18 }} onSubmit={submitToken}>
          <h3>Connect {PLATFORM_META[manual].label} with an access token</h3>
          <p className="muted">{TOKEN_HELP[manual]} Tokens are encrypted at rest.</p>
          <input className="input" value={token} onChange={(e) => setToken(e.target.value)} placeholder="Access token" required minLength={10} />
          <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
            <button className="btn" disabled={busy}>{busy ? "Connecting…" : "Connect"}</button>
            <button type="button" className="btn secondary" onClick={() => setManual(null)}>Cancel</button>
          </div>
        </form>
      )}
    </>
  );
}

export default function ConnectionsPage() {
  return (
    <RequireAuth>
      <Suspense fallback={<p className="muted">Loading…</p>}>
        <Connections />
      </Suspense>
    </RequireAuth>
  );
}
