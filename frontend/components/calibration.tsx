import { num, pct, ticks } from "@/lib/format";
import type { Bin } from "@/lib/types";

const W = 420;
const H = 300;
const L = 44;
const B = 34;

/** Forecast chance against how often it happened. On the diagonal is perfect. The table holds the same numbers. */
export function Calibration({ bins }: { bins: Bin[] }) {
  const marks = ticks(0, Math.min(1, Math.max(...bins.flatMap((b) => [b.predicted, b.observed + 2 * b.se]))));
  const top = marks.at(-1)!;
  const x = (v: number) => L + (v / top) * (W - L - 12);
  const y = (v: number) => H - B - (Math.max(0, Math.min(top, v)) / top) * (H - B - 10);
  return (
    <>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Forecast chance against how often it happened" style={{ width: "100%", maxWidth: 560 }}>
        {marks.map((t) => (
          <g key={t} fill="var(--ink-3)" fontSize="12">
            <line x1={L} x2={W - 12} y1={y(t)} y2={y(t)} stroke="var(--line-soft)" />
            <text x={L - 7} y={y(t) + 4} textAnchor="end">{pct(t, 0)}</text>
            <text x={x(t)} y={H - B + 17} textAnchor="middle">{pct(t, 0)}</text>
          </g>
        ))}
        <line x1={x(0)} y1={y(0)} x2={x(top)} y2={y(top)} stroke="var(--ink-3)" strokeDasharray="4 4" />
        <text x={(L + W) / 2} y={H - 2} textAnchor="middle" fontSize="12" fill="var(--ink-2)">Forecast chance</text>
        {bins.map((b) => (
          <g key={b.low}>
            <title>{`Forecast ${pct(b.predicted)}, won ${pct(b.observed)} of ${num(b.n)}`}</title>
            <line x1={x(b.predicted)} x2={x(b.predicted)} y1={y(b.observed - 1.96 * b.se)} y2={y(b.observed + 1.96 * b.se)} stroke="var(--model)" strokeWidth="2" opacity=".45" />
            <circle cx={x(b.predicted)} cy={y(b.observed)} r="4.5" fill="var(--model)" stroke="var(--surface)" strokeWidth="2" />
          </g>
        ))}
      </svg>
      <p className="small sub">Dots are how often horses with that forecast won, with 95% ranges. The dashed line is perfect.</p>
      <details>
        <summary>Show as a table</summary>
        <table>
          <thead><tr><th>Forecast</th><th className="r">Runners</th><th className="r">Average forecast</th><th className="r">Won</th></tr></thead>
          <tbody>
            {bins.map((b) => (
              <tr key={b.low}>
                <td>{pct(b.low, 0)} to {pct(b.high, 0)}</td><td className="r">{num(b.n)}</td><td className="r">{pct(b.predicted)}</td><td className="r">{pct(b.observed)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </>
  );
}
