import { pct, ticks } from "@/lib/format";
import type { Runner } from "@/lib/types";

/** Model range and market prices on one scale, a row per runner. The racecard table below holds the same numbers. */
export function Chances({ runners }: { runners: Runner[] }) {
  const early = (r: Runner) => r.p_live ?? r.p_morning_line;
  const live = runners.some((r) => r.p_live != null);
  const hasEarly = runners.some((r) => early(r) != null);
  const hasFinal = runners.some((r) => r.p_final != null);
  const top = Math.max(0.1, ...runners.flatMap((r) => [r.p_win_high ?? r.p_win ?? 0, early(r) ?? 0, r.p_final ?? 0]));
  const marks = ticks(0, Math.min(1, top));
  const max = marks.at(-1)!;
  const at = (p: number) => `${Math.min(100, (p / max) * 100)}%`;
  const rows = [...runners].sort((a, b) => (b.p_win ?? 0) - (a.p_win ?? 0));
  return (
    <div style={{ display: "grid", gap: 12, ["--step" as string]: `${100 / (marks.length - 1)}%` }}>
      <div className="legend">
        <span><i className="k-model" />Model</span>
        <span><i className="k-range" />Model, 90% range</span>
        {hasEarly && <span><i className="k-early" />{live ? "Price before the race" : "Morning line"}</span>}
        {hasFinal && <span><i className="k-final" />Final odds</span>}
      </div>
      <div className="chances">
        {rows.map((r) => {
          const e = early(r);
          const text = [
            `${r.horse}: model ${pct(r.p_win)}`,
            r.p_win_low != null && `range ${pct(r.p_win_low)} to ${pct(r.p_win_high)}`,
            e != null && `${live ? "before the race" : "morning line"} ${pct(e)}`,
            r.p_final != null && `final ${pct(r.p_final)}`,
          ].filter(Boolean).join(", ");
          return (
            <div className="chance" key={r.entry_id} title={text}>
              <span className="chance-name">{r.horse}</span>
              <span className="track" role="img" aria-label={text}>
                {r.p_win_low != null && r.p_win_high != null && (
                  <i className="range" style={{ left: at(r.p_win_low), right: `calc(100% - ${at(r.p_win_high)})` }} />
                )}
                {r.p_final != null && <i className="dot final" style={{ left: at(r.p_final) }} />}
                {e != null && <i className="dot early" style={{ left: at(e) }} />}
                {r.p_win != null && <i className="dot model" style={{ left: at(r.p_win) }} />}
              </span>
              <b className="r">{pct(r.p_win)}</b>
            </div>
          );
        })}
        <div className="chance" aria-hidden>
          <span />
          <span className="chance-axis">
            {marks.map((x) => (
              <span key={x} style={{ left: at(x) }}>{pct(x, 0)}</span>
            ))}
          </span>
          <span />
        </div>
      </div>
    </div>
  );
}
