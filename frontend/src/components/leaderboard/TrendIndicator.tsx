import { formatPercent } from "@/lib/format";

interface TrendIndicatorProps {
  value: number | null;
  /** Text shown when there is no earlier period to compare against. */
  emptyLabel?: string;
}

export function TrendIndicator({ value, emptyLabel = "—" }: TrendIndicatorProps) {
  if (value === null) {
    return (
      <span className="trend flat" title="No data for the previous period">
        {emptyLabel}
      </span>
    );
  }
  const direction = value > 0 ? "up" : value < 0 ? "down" : "flat";
  const arrow = direction === "up" ? "▲" : direction === "down" ? "▼" : "■";
  const label = direction === "flat" ? "No change" : `${direction === "up" ? "Up" : "Down"} ${formatPercent(value)}`;
  return (
    <span className={`trend ${direction}`} aria-label={label}>
      <span aria-hidden="true">{arrow}</span> {formatPercent(value)}
    </span>
  );
}
