import type { Metadata } from "next";
import Link from "next/link";
import { Empty, Head, Notice, Panel, Tag } from "@/components/bits";
import { Lines } from "@/components/line";
import { Runs, title } from "@/components/runs";
import { get } from "@/lib/api";
import { day, money, num, odds, pct, signed } from "@/lib/format";
import { about, plain, STRATEGIES } from "@/lib/labels";
import type { Search } from "@/lib/params";
import type { Backtest, Bet, Meta, Strategy } from "@/lib/types";

export const metadata: Metadata = { title: "Backtests" };

export default async function Backtests({ searchParams }: { searchParams: Search }) {
  const q = await searchParams;
  const [runs, meta] = await Promise.all([get<Backtest[]>("/backtests"), get<Meta>("/meta")]);
  const b = runs.find((x) => String(x.id) === q.id) ?? runs[0];
  if (!b) {
    return (
      <>
        <Head title="Backtests" />
        <Notice text={meta.notice} />
        <Panel><Empty><p>No backtest is stored. Run <code>fp validate</code>.</p></Empty></Panel>
      </>
    );
  }
  const run = Object.entries(b.strategies).filter(([, s]) => s.bets);
  const idle = Object.entries(b.strategies).filter(([, s]) => !s.bets);
  const picked = run.find(([k]) => k === q.strategy)?.[0] ?? run.find(([k]) => k === "top_pick")?.[0] ?? run[0]?.[0];
  const s = picked ? b.strategies[picked] : null;
  const bets = picked ? await get<Bet[]>(`/backtests/${b.id}/bets`, { strategy: picked, limit: 30 }) : [];
  const m = b.model_metrics;
  return (
    <>
      <Head title="Backtests">What betting on the forecasts would have returned, at official payouts where they exist and final prices elsewhere.</Head>
      <Notice text={meta.notice} />
      <Runs runs={runs} current={b.id} path="/backtests" />
      <Panel title={title(b)} aside={<Link href={`/models?id=${b.id}`}>Forecast accuracy</Link>}>
        <p className="sub">
          {num(m.races)} races, {day(m.from)} to {day(m.to)}. {b.config.stage === "final"
            ? `Locked final test, look number ${b.config.final_look}.`
            : `Development period. ${b.config.protocol.final_from ? `Races from ${day(b.config.protocol.final_from)} are held back.` : ""}`}
        </p>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Strategy</th><th className="r">Bets</th><th className="r">Return on stakes</th><th className="r">95% range</th><th className="r">Bets won</th>
                <th className="r">Worst fall</th><th className="r">Longest losing run</th><th>Could you have done it?</th>
              </tr>
            </thead>
            <tbody>
              {run.map(([k, x]) => (
                <tr key={k}>
                  <th scope="row">
                    <Link href={`/backtests?id=${b.id}&strategy=${k}`} aria-current={k === picked ? "true" : undefined}>{STRATEGIES[k] ?? k}</Link>
                    <div className="small sub" style={{ fontWeight: 400 }}>{about(x.description)}</div>
                  </th>
                  <td className="r">{num(x.bets)}</td>
                  <td className="r"><b className={(x.roi ?? 0) < 0 ? "bad-t" : ""}>{signed(x.roi)}</b></td>
                  <td className="r nowrap">{signed(x.roi_low)} to {signed(x.roi_high)}</td>
                  <td className="r">{pct(x.win_rate)}</td>
                  <td className="r">{money(x.max_drawdown)}</td>
                  <td className="r">{num(x.longest_losing_run)}</td>
                  <td>{x.achievable ? "Yes" : <Tag tone="warn">No, needs final odds</Tag>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {idle.length > 0 && (
          <p className="small sub">No bets: {idle.map(([k]) => (STRATEGIES[k] ?? k).toLowerCase()).join(", ")}. These need a price from before the race.</p>
        )}
      </Panel>
      {b.warnings.length > 0 && (
        <Panel title="Read this first">
          <ul className="plain">{b.warnings.map((w) => <li key={w}>{plain(w)}</li>)}</ul>
        </Panel>
      )}
      {s && picked && <Curve name={STRATEGIES[picked] ?? picked} s={s} />}
      {bets.length > 0 && (
        <Panel title={`Latest bets, ${(STRATEGIES[picked!] ?? picked!).toLowerCase()}`}>
          <div className="scroll">
            <table>
              <thead>
                <tr><th>Date</th><th>Horse</th><th className="r">Stake</th><th className="r">Model</th><th className="r">Odds seen</th><th className="r">Final odds</th><th className="r">Returned</th><th>Payout</th></tr>
              </thead>
              <tbody>
                {bets.map((x) => (
                  <tr key={`${x.race_id}${x.horse}`} className={x.returned > 0 ? "won" : ""}>
                    <td className="nowrap"><Link href={`/races/${x.race_id}`}>{day(x.date)}</Link></td>
                    <td>{x.horse}</td><td className="r">{num(x.stake, 2)}</td><td className="r">{pct(x.p_model)}</td>
                    <td className="r">{odds(x.decision_odds)}</td><td className="r">{odds(x.settled_odds)}</td><td className="r">{num(x.returned, 2)}</td>
                    <td>{x.payout_source === "refund" ? "Refunded" : x.returned === 0 ? "Lost" : x.payout_source === "official" ? "Official dividend" : "Worked out from final odds"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </>
  );
}

function Curve({ name, s }: { name: string; s: Strategy }) {
  const rows = s.equity ?? [];
  if (rows.length < 2) return null;
  return (
    <Panel title={`Bank over time, ${name.toLowerCase()}`}>
      <Lines rows={rows} series={[{ key: "balance", label: "Bank", color: "model" }]} zero={s.bankroll} label={`Paper bank over time for ${name}`} />
      <p className="small sub">
        Starts at {money(s.bankroll)}, the dashed line.
        {s.bankroll_gone_on && ` The bank was gone on ${day(s.bankroll_gone_on)}; the line goes on so the full loss shows.`}
        {s.bets_for_5_points != null && ` About ${num(s.bets_for_5_points)} bets like these are needed to know the return within 5 points; there are ${num(s.bets)}.`}
      </p>
    </Panel>
  );
}
