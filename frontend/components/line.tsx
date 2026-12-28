"use client";

import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { ticks } from "@/lib/format";

export type Series = { key: string; label: string; color: "model" | "early" | "final"; dots?: boolean };
type Row = { date: string } & Record<string, string | number | null>;

const when = (d: string, long = false) =>
  new Date(`${d}T12:00:00Z`).toLocaleDateString("en-GB", { day: long ? "numeric" : undefined, month: "short", year: "numeric", timeZone: "UTC" });

/** Time runs along the axis in proportion, so gaps between dates look like gaps. */
export function Lines({ rows, series, digits = 0, zero, label }: { rows: Row[]; series: Series[]; digits?: number; zero?: number; label: string }) {
  const data = rows.map((r) => ({ ...r, t: Date.parse(`${r.date}T12:00:00Z`) }));
  const values = data.flatMap((r) => series.map((s) => (r as Row)[s.key])).filter((v) => typeof v === "number");
  const marks = ticks(Math.min(...values, zero ?? Infinity), Math.max(...values, zero ?? -Infinity));
  const show = (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits }).replace("-", "−");
  return (
    <div className="chart" role="img" aria-label={label}>
      <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 600, height: 270 }}>
        <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--line-soft)" />
          <XAxis dataKey="t" type="number" scale="time" domain={["dataMin", "dataMax"]} tickFormatter={(t) => when(new Date(t).toISOString().slice(0, 10))} tickLine={false} axisLine={{ stroke: "var(--line)" }} minTickGap={60} />
          <YAxis domain={[marks[0], marks.at(-1)!]} ticks={marks} tickFormatter={show} tickLine={false} axisLine={false} width={62} />
          {zero != null && <ReferenceLine y={zero} stroke="var(--ink-3)" strokeDasharray="4 4" />}
          <Tooltip
            isAnimationActive={false}
            cursor={{ stroke: "var(--ink-3)" }}
            content={({ active, payload }) => {
              const row = payload?.[0]?.payload as Row | undefined;
              if (!active || !row) return null;
              return (
                <div className="tip">
                  <b>{when(row.date, true)}</b>
                  {series.map((s) => (
                    <div key={s.key}>
                      {s.label}: {row[s.key] == null ? "–" : show(Number(row[s.key]))}
                    </div>
                  ))}
                </div>
              );
            }}
          />
          {series.map((s) => (
            <Line key={s.key} dataKey={s.key} name={s.label} stroke={`var(--${s.color})`} strokeWidth={2} isAnimationActive={false} connectNulls dot={s.dots ? { r: 4, fill: `var(--${s.color})`, stroke: "var(--surface)", strokeWidth: 2 } : false} activeDot={{ r: 5 }} />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export function Legend({ series }: { series: Series[] }) {
  return (
    <div className="legend">
      {series.map((s) => (
        <span key={s.key}>
          <i style={{ background: `var(--${s.color})`, height: 3, width: 18, verticalAlign: 3 }} />
          {s.label}
        </span>
      ))}
    </div>
  );
}
