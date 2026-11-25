"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { CreatorScoreCard } from "@/components/CreatorScoreCard";
import { InsightItem } from "@/components/InsightItem";
import { PlatformCard } from "@/components/PlatformCard";
import { RequireAuth } from "@/components/RequireAuth";
import { TrendChart } from "@/components/TrendChart";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { CreatorScore, DashboardOverview, Insight, SyncReport, TrendRange, TrendSeries } from "@/lib/types";

const RANGES: { key: TrendRange; label: string }[] = [
  { key: "24h", label: "24 Hours" },
  { key: "7d", label: "7 Days" },
  { key: "30d", label: "30 Days" },
];

function Dashboard() {
  const { canEdit } = useAuth();
  const [overview, setOverview] = useState<DashboardOverview | null>(null);
  const [trends, setTrends] = useState<TrendSeries[]>([]);
  const [score, setScore] = useState<CreatorScore | null>(null);
  const [insights, setInsights] = useState<Insight[]>([]);
  const [range, setRange] = useState<TrendRange>("24h");
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const reload = () => setReloadKey((k) => k + 1);

  useEffect(() => {
    let active = true;
    Promise.all([
      api.get<DashboardOverview>("/dashboard/overview"),
      api.get<CreatorScore>("/dashboard/creator-score"),
      api.get<Insight[]>("/insights?insight_type=performance_summary&limit=3"),
    ])
      .then(([o, s, i]) => {
        if (!active) return;
        setOverview(o);
        setScore(s);
        setInsights(i);
      })
      .catch((e: ApiError) => active && setMessage(e.message));
    return () => {
      active = false;
    };
  }, [reloadKey]);

  useEffect(() => {
    let active = true;
    api
      .get<TrendSeries[]>(`/dashboard/trends?range=${range}`)
      .then((t) => active && setTrends(t))
      .catch((e: ApiError) => active && setMessage(e.message));
    return () => {
      active = false;
    };
  }, [range, reloadKey]);

  // Keep the dashboard fresh while open; the scheduler syncs every 30 minutes server-side.
  useEffect(() => {
    const id = setInterval(() => setReloadKey((k) => k + 1), 5 * 60 * 1000);
    return () => clearInterval(id);
  }, []);

  async function syncNow() {
    setBusy("sync");
    try {
      const report = await api.post<SyncReport>("/connections/sync");
      setMessage(
        `Synced ${report.posts_updated} items across ${report.accounts} accounts` +
          (report.errors.length ? ` — ${report.errors.join("; ")}` : ""),
      );
      reload();
    } catch (e) {
      setMessage((e as ApiError).message);
    } finally {
      setBusy(null);
    }
  }

  async function generateInsights() {
    setBusy("ai");
    try {
      await api.post<Insight[]>("/insights/generate", {});
      reload();
      setMessage("AI insights updated.");
    } catch (e) {
      setMessage((e as ApiError).message);
    } finally {
      setBusy(null);
    }
  }

  const anyConnected = overview?.cards.some((c) => c.connected);

  return (
    <>
      <div className="toolbar" style={{ marginTop: 0 }}>
        <h1 className="section-title" style={{ fontSize: 26 }}>Dashboard</h1>
        {canEdit && (
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn secondary" onClick={generateInsights} disabled={!!busy || !anyConnected}>
              {busy === "ai" ? "Analyzing…" : "Generate AI insights"}
            </button>
            <button className="btn" onClick={syncNow} disabled={!!busy || !anyConnected}>
              {busy === "sync" ? "Syncing…" : "Sync now"}
            </button>
          </div>
        )}
      </div>

      {message && <div className="notice">{message}</div>}
      {overview && !anyConnected && (
        <div className="notice">
          No platforms connected yet. <Link href="/connections" style={{ color: "#7c5cff" }}>Connect an account</Link> to start tracking.
        </div>
      )}

      <div className="grid cols-3">
        {overview?.cards.map((card) => <PlatformCard key={card.platform} card={card} />)}
      </div>

      <div className="toolbar">
        <h2 className="section-title">Trends</h2>
        <div className="tabs">
          {RANGES.map((r) => (
            <button key={r.key} className={range === r.key ? "active" : ""} onClick={() => setRange(r.key)}>
              {r.label}
            </button>
          ))}
        </div>
      </div>
      <div className="grid cols-2">
        {trends.map((s) => <TrendChart key={s.platform} series={s} />)}
      </div>

      <div className="toolbar">
        <h2 className="section-title">Performance</h2>
        <Link href="/insights" className="muted">All insights →</Link>
      </div>
      <div className="grid cols-2">
        {score && <CreatorScoreCard score={score} />}
        <section className="card">
          <h3>AI summary</h3>
          {insights.length ? (
            insights.map((i) => <InsightItem key={i.id} insight={i} />)
          ) : (
            <p className="muted">No insights yet. Sync your accounts and click “Generate AI insights”.</p>
          )}
        </section>
      </div>
    </>
  );
}

export default function HomePage() {
  return (
    <RequireAuth>
      <Dashboard />
    </RequireAuth>
  );
}
