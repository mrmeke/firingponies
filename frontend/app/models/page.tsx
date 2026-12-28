import type { Metadata } from "next";
import Link from "next/link";
import { Empty, Head, Notice, Panel, Tag } from "@/components/bits";
import { Calibration } from "@/components/calibration";
import { Runs, title } from "@/components/runs";
import { Legend, Lines, type Series } from "@/components/line";
import { get } from "@/lib/api";
import { country, day, num, pct, verdict } from "@/lib/format";
import { model } from "@/lib/labels";
import type { Search } from "@/lib/params";
import type { Backtest, Comparison, Meta, MonitorDay } from "@/lib/types";

export const metadata: Metadata = { title: "Models" };

export default async function Models({ searchParams }: { searchParams: Search }) {
  const { id } = await searchParams;
  const [runs, meta] = await Promise.all([get<Backtest[]>("/backtests"), get<Meta>("/meta")]);
  const b = runs.find((x) => String(x.id) === id) ?? runs[0];
  if (!b) {
    return (
      <>
        <Head title="Models" />
        <Notice text={meta.notice} />
        <Panel><Empty><p>No model has been tested yet. Run <code>fp validate</code>.</p></Empty></Panel>
      </>
    );
  }
  const m = b.model_metrics;
  const days = await get<MonitorDay[]>(`/models/${b.config.model_run_id}/monitor`);
  const months = byMonth(days);
  const priced = months.some((x) => x.early_price != null);
  const lines: Series[] = [
    { key: "model", label: "Model", color: "model" },
    ...(priced ? [{ key: "early_price", label: "Price before the race", color: "early" } as Series] : []),
  ];
  const early = Object.keys(m.models).some((k) => k.startsWith("early_price") || k.startsWith("morning_line"));
  const scores = Object.entries(m.models).filter(([k]) => early || !k.startsWith("fundamental:"));
  const loss = (s: (typeof scores)[number][1]) => s.log_loss_priced ?? s.log_loss;
  const best = m.comparisons[`prerace:ensemble vs ${m.baseline}`];
  const market = m.comparisons["prerace:ensemble vs final_market"];
  const simple = m.comparisons["prerace:ensemble vs prerace:logistic"];
  // Tracks last, the busiest twelve of each split, and nothing too small to judge.
  const splits = Object.entries(m.segments)
    .sort((a, c) => Number(a[0] === "track") - Number(c[0] === "track"))
    .map(([k, rows]) => [k, rows.filter((x) => x.low != null).slice(0, 12)] as const);
  const important = b.config.importance?.gbm ?? [];
  const top = Math.max(...important.map((x) => x.share), 0.0001);
  return (
    <>
      <Head title="Models">How well the forecasts did on races the models had not seen.</Head>
      <Notice text={meta.notice} />
      <Runs runs={runs} current={b.id} path="/models" />
      <Panel title={title(b)} aside={<Link href={`/backtests?id=${b.id}`}>Betting results</Link>}>
        <p className="sub">
          {num(m.races)} races on {num(m.track_days)} track days, {day(m.from)} to {day(m.to)}. Every forecast used only what was known before its race.
        </p>
        <dl className="facts">
          <Answer label={`Against ${model(m.baseline).toLowerCase()}`} c={best} />
          <Answer label="Against plain logistic regression" c={simple} />
          <Answer label="Against the final odds" c={market} />
        </dl>
        <p className="small sub">
          Figures are log loss differences per race with 95% intervals. Below zero is better. Final odds come too late to bet on.
        </p>
      </Panel>
      <Panel title="Model against model">
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Forecast</th><th className="r">Log loss</th><th className="r">Brier score</th><th className="r">Calibration error</th>
                <th className="r">Calibration slope</th><th className="r">Top pick wins</th><th>Against logistic</th>
              </tr>
            </thead>
            <tbody>
              {scores.sort((a, c) => loss(a[1]) - loss(c[1])).map(([k, s]) => {
                const v = k.startsWith("prerace:") ? m.vs_logistic[k.slice(8)] : undefined;
                return (
                  <tr key={k}>
                    <th scope="row">{model(k)}</th>
                    <td className="r">{num(loss(s), 4)}</td>
                    <td className="r">{num(s.brier, 4)}</td>
                    <td className="r">{num(s.calibration_error, 4)}</td>
                    <td className="r">{k === "equal" ? "–" : num(s.calibration_slope, 2)}</td>
                    <td className="r">{pct(s.top_pick_win_rate)}</td>
                    <td className="nowrap">{v ? <Verdict c={v} /> : ""}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="small sub">Lower log loss, Brier score and calibration error are better. A slope of 1 is ideal; below 1 is overconfident.</p>
      </Panel>
      <div className="halves stack">
        <Panel title="Calibration">
          <Calibration bins={m.models["prerace:ensemble"].calibration} />
        </Panel>
        <Panel title="What the LightGBM model relies on">
          {important.length ? (
            <div className="scroll">
              <table>
                <thead><tr><th>Input</th><th className="r">Share</th><th style={{ width: "40%" }}><span className="muted">of total</span></th></tr></thead>
                <tbody>
                  {important.slice(0, 12).map((x) => (
                    <tr key={x.feature}>
                      <th scope="row">{x.label ?? x.feature.replaceAll("_", " ")}</th>
                      <td className="r">{pct(x.share)}</td>
                      <td><div className="bar"><i style={{ width: `${(x.share / top) * 100}%` }} /></div></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <Empty><p>Not stored for this run.</p></Empty>}
        </Panel>
      </div>
      <Panel title="Accuracy over time" aside={lines.length > 1 && <Legend series={lines} />}>
        {months.length > 1 ? (
          <>
            <Lines rows={months} series={lines} digits={2} label="Average log loss per month, lower is better" />
            <p className="small sub">
              Average log loss per month; lower is better.{priced && " Both lines use only races with a price."} Months with bigger fields score higher for everyone.
            </p>
            <details>
              <summary>Show as a table</summary>
              <div className="scroll">
                <table>
                  <thead><tr><th>Month</th><th className="r">Races</th>{lines.map((l) => <th key={l.key} className="r">{l.label}</th>)}</tr></thead>
                  <tbody>
                    {months.map((x) => (
                      <tr key={x.date}>
                        <td>{day(x.date).slice(-8)}</td>
                        <td className="r">{num(x.races)}</td>
                        {lines.map((l) => <td key={l.key} className="r">{num(x[l.key as "model"], 4)}</td>)}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </>
        ) : <Empty><p>Fewer than two months of scored races.</p></Empty>}
      </Panel>
      <Panel title="By kind of race">
        <div className="scroll">
          <table>
            <thead><tr><th>Split</th><th>Group</th><th className="r">Races</th><th>Ensemble against {model(m.baseline).toLowerCase()}</th></tr></thead>
            <tbody>
              {splits.flatMap(([split, rows]) =>
                rows.map((x) => (
                  <tr key={split + x.value}>
                    <th scope="row">{split.charAt(0).toUpperCase() + split.slice(1).replaceAll("_", " ")}</th>
                    <td>{split === "country" ? country(x.value) : x.value}</td>
                    <td className="r">{num(x.races)}</td>
                    <td className="nowrap"><Verdict c={x} /></td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
        <p className="small sub">Groups with at least 30 races. With this many comparisons, a few will look good by luck.</p>
      </Panel>
    </>
  );
}

function Answer({ label, c }: { label: string; c?: Comparison }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{c ? <Verdict c={c} /> : <span className="muted">Not tested, no such prices</span>}</dd>
    </div>
  );
}

function Verdict({ c }: { c: Comparison }) {
  const v = verdict(c);
  const tone = v === "better" ? "good" : v === "worse" ? "bad" : undefined;
  const f = (x: number | null) => (x == null ? "–" : `${x > 0 ? "+" : ""}${num(x, 3)}`);
  return (
    <>
      <Tag tone={tone}>{v.charAt(0).toUpperCase() + v.slice(1)}</Tag>{" "}
      <span className="small sub">{f(c.diff)}{c.low != null && ` (${f(c.low)} to ${f(c.high)})`}</span>
    </>
  );
}

type Month = { date: string; races: number; model: number | null; early_price: number | null };

/** Where prices exist, the model's line uses the same priced races, so the two can be compared. */
function byMonth(days: MonitorDay[]): Month[] {
  const some = days.some((d) => d.early_price != null);
  const sums = new Map<string, { n: number; m: number; e: number }>();
  for (const d of days) {
    const n = some ? d.priced_races : d.races;
    if (!n) continue;
    const k = `${d.date.slice(0, 7)}-15`;
    const s = sums.get(k) ?? { n: 0, m: 0, e: 0 };
    sums.set(k, { n: s.n + n, m: s.m + n * ((some ? d.model_priced : d.model) ?? 0), e: s.e + n * (d.early_price ?? 0) });
  }
  return [...sums].map(([date, s]) => ({ date, races: s.n, model: s.m / s.n, early_price: some ? s.e / s.n : null }));
}
