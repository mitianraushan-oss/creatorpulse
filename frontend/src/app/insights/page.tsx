"use client";

import { useEffect, useState } from "react";
import { InsightItem } from "@/components/InsightItem";
import { RequireAuth } from "@/components/RequireAuth";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { PLATFORM_META, formatDate } from "@/lib/format";
import { PLATFORMS, type Alert, type Insight, type InsightType, type Platform } from "@/lib/types";

const SECTIONS: { type: InsightType; label: string }[] = [
  { type: "performance_summary", label: "Performance summary" },
  { type: "prediction", label: "Predictions" },
  { type: "posting_recommendation", label: "Best time to post" },
  { type: "content_ideas", label: "Content ideas" },
];

function Insights() {
  const { canEdit } = useAuth();
  const [platform, setPlatform] = useState<Platform | "all">("all");
  const [insights, setInsights] = useState<Insight[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let active = true;
    const query = platform === "all" ? "" : `&platform=${platform}`;
    Promise.all([api.get<Insight[]>(`/insights?limit=40${query}`), api.get<Alert[]>("/alerts?limit=20")])
      .then(([i, a]) => {
        if (!active) return;
        setInsights(i);
        setAlerts(a);
      })
      .catch((e: ApiError) => active && setError(e.message));
    return () => {
      active = false;
    };
  }, [platform, reloadKey]);

  async function generate() {
    setBusy(true);
    setError(null);
    try {
      await api.post("/insights/generate", platform === "all" ? {} : { platform });
      setReloadKey((k) => k + 1);
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  // Show only the newest insight of each type per platform.
  const latest = new Map<string, Insight>();
  for (const i of insights) {
    const key = `${i.platform}-${i.insight_type}`;
    if (!latest.has(key)) latest.set(key, i);
  }
  const visible = Array.from(latest.values());

  return (
    <>
      <div className="toolbar" style={{ marginTop: 0 }}>
        <h1 className="section-title" style={{ fontSize: 26 }}>AI Insights</h1>
        <div style={{ display: "flex", gap: 8 }}>
          <div className="tabs">
            {(["all", ...PLATFORMS] as const).map((p) => (
              <button key={p} className={platform === p ? "active" : ""} onClick={() => setPlatform(p)}>
                {p === "all" ? "All" : PLATFORM_META[p].label}
              </button>
            ))}
          </div>
          {canEdit && (
            <button className="btn" onClick={generate} disabled={busy}>
              {busy ? "Analyzing…" : "Regenerate"}
            </button>
          )}
        </div>
      </div>
      {error && <div className="notice error">{error}</div>}

      <div className="grid cols-2">
        {SECTIONS.map((section) => {
          const items = visible.filter((i) => i.insight_type === section.type);
          return (
            <section key={section.type} className="card">
              <h3>{section.label}</h3>
              {items.length ? items.map((i) => <InsightItem key={i.id} insight={i} />) : <p className="muted">Nothing yet.</p>}
            </section>
          );
        })}
      </div>

      <section className="card" style={{ marginTop: 18 }}>
        <h3>Recent alerts</h3>
        {alerts.length ? (
          <table>
            <thead>
              <tr><th>When</th><th>Type</th><th>Message</th><th>Email</th></tr>
            </thead>
            <tbody>
              {alerts.map((a) => (
                <tr key={a.id}>
                  <td>{formatDate(a.triggered_at)}</td>
                  <td><span className="badge">{a.alert_type.replace(/_/g, " ")}</span></td>
                  <td>{a.message}</td>
                  <td>{a.delivered ? "sent" : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="muted">No alerts triggered yet.</p>
        )}
      </section>
    </>
  );
}

export default function InsightsPage() {
  return (
    <RequireAuth>
      <Insights />
    </RequireAuth>
  );
}
