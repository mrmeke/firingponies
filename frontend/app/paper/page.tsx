import type { Metadata } from "next";
import Link from "next/link";
import { coolOff, openAccount, setLimit, settle } from "@/app/actions";
import { Empty, Head, Notice, Panel, Tag } from "@/components/bits";
import { ActionForm } from "@/components/forms";
import { get } from "@/lib/api";
import { moment, money, none, num, odds, pct, signed } from "@/lib/format";
import type { Account, Meta } from "@/lib/types";

export const metadata: Metadata = { title: "Paper betting" };

type Audit = { intact: boolean; broken_at: number | null; records: { seq: number; at: string; actor: string; action: string; hash: string }[] };

const LIMITS: Record<string, string> = {
  max_single_stake: "One bet", daily_stake: "Staked in a day", weekly_stake: "Staked in a week", monthly_stake: "Staked in a month",
  daily_loss: "Lost in a day", weekly_loss: "Lost in a week", monthly_loss: "Lost in a month",
};
const STATUS: Record<string, ["good" | "warn" | "bad" | undefined, string]> = {
  open: [undefined, "Open"], won: ["good", "Won"], lost: ["bad", "Lost"], refunded: ["warn", "Refunded"], cancelled: ["warn", "Cancelled"],
};

export default async function Paper() {
  const [accounts, meta, audit] = await Promise.all([get<Account[]>("/accounts"), get<Meta>("/meta"), get<Audit>("/audit", { limit: 20 })]);
  return (
    <>
      <Head title="Paper betting">Practice bets with no money. Nothing here can place a real bet or move funds.</Head>
      <Notice text={meta.notice} />
      {accounts.map((a) => <Ledger key={a.id} a={a} />)}
      <div className="halves stack">
        <Panel title={accounts.length ? "Open another account" : "Open a paper account"}>
          <ActionForm action={openAccount} button="Open account">
            <label className="field">Name<input name="name" required maxLength={80} /></label>
            <label className="field">Starting bank<input type="number" name="bankroll" min={1} max={1000000} step="any" defaultValue={1000} required /></label>
          </ActionForm>
        </Panel>
        <Panel title="Settle finished races">
          <p>Settles open bets whose official result is public.</p>
          <ActionForm action={settle} button="Settle open bets" />
        </Panel>
      </div>
      <Panel title="Audit log" aside={audit.intact ? <Tag tone="good">Unbroken</Tag> : <Tag tone="bad">Broken at record {audit.broken_at}</Tag>}>
        {audit.records.length ? (
          <div className="scroll">
            <table>
              <thead><tr><th className="r">Record</th><th>When</th><th>Who</th><th>What</th><th>Seal</th></tr></thead>
              <tbody>
                {audit.records.map((r) => (
                  <tr key={r.seq}>
                    <td className="r">{r.seq}</td><td className="nowrap">{moment(r.at)}</td><td>{r.actor}</td>
                    <td>{r.action.replaceAll(".", " ").replaceAll("_", " ")}</td><td><code>{r.hash.slice(0, 12)}</code></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <Empty><p>Nothing has been recorded yet.</p></Empty>}
        <p className="small sub">Each record is sealed to the one before it, so a later change shows up as a break.</p>
      </Panel>
    </>
  );
}

function Ledger({ a }: { a: Account }) {
  return (
    <Panel title={a.name} aside={a.cooling_off && <Tag tone="warn">On a break until {moment(a.cooling_off.ends_at)}</Tag>}>
      <div className="figure-row">
        <div><span className="small sub">Bank</span><b>{money(a.balance)}</b><span className="small sub">started at {money(a.starting_bankroll)}</span></div>
        <div><span className="small sub">Return on settled bets</span><b>{a.roi == null ? none : signed(a.roi)}</b><span className="small sub">{money(a.settled_staked)} staked</span></div>
        <div><span className="small sub">Riding on open bets</span><b>{money(a.open_stakes)}</b></div>
      </div>
      <div className="halves stack">
        <div className="stack" style={{ gap: 14 }}>
          <h3>Limits</h3>
          <table>
            <thead><tr><th>Limit</th><th className="r">Used</th><th className="r">Allowed</th><th style={{ width: "30%" }} /></tr></thead>
            <tbody>
              {Object.entries(LIMITS).map(([k, label]) => {
                const max = a.limits[k];
                const used = a.usage[k];
                return (
                  <tr key={k}>
                    <th scope="row">{label}</th>
                    <td className="r">{used == null ? "" : money(used)}</td>
                    <td className="r">{money(max)}</td>
                    <td>{used != null && max > 0 && <div className="bar"><i style={{ width: `${Math.min(100, (used / max) * 100)}%` }} /></div>}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {a.pending_limits.map((p) => (
            <p key={p.kind + p.effective_at} className="small sub">{LIMITS[p.kind]} rises to {money(p.amount)} on {moment(p.effective_at)}.</p>
          ))}
        </div>
        <div className="stack" style={{ gap: 14 }}>
          <h3>Change a limit</h3>
          <p className="small sub">A lower limit applies at once. A higher one waits 24 hours.</p>
          <ActionForm action={setLimit} button="Save limit">
            <input type="hidden" name="account_id" value={a.id} />
            <label className="field">Limit<select name="kind">{Object.entries(LIMITS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            <label className="field">Amount<input type="number" name="amount" min={0} step="any" required /></label>
          </ActionForm>
          <h3>Take a break</h3>
          <p className="small sub">No bets can be recorded until the break ends, and it cannot be shortened.</p>
          <ActionForm action={coolOff} button="Start break">
            <input type="hidden" name="account_id" value={a.id} />
            <label className="field">Length<select name="hours"><option value="24">1 day</option><option value="168">1 week</option><option value="720">30 days</option></select></label>
          </ActionForm>
        </div>
      </div>
      <h3>Bets</h3>
      {a.bets.length ? (
        <div className="scroll">
          <table>
            <thead><tr><th>Race</th><th>Horse</th><th>Pool</th><th className="r">Stake</th><th className="r">Odds then</th><th className="r">Model</th><th>State</th><th className="r">Returned</th></tr></thead>
            <tbody>
              {a.bets.map((b) => (
                <tr key={b.id}>
                  <td><Link href={`/races/${b.race_id}`}>{b.track}{b.race_number ? ` ${b.race_number}` : ""}</Link></td>
                  <td>{b.horse}</td><td>{b.pool}</td><td className="r">{num(b.stake, 2)}</td><td className="r">{odds(b.odds_at_placement)}</td><td className="r">{pct(b.p_model)}</td>
                  <td><Tag tone={STATUS[b.status]?.[0]}>{STATUS[b.status]?.[1] ?? b.status}</Tag></td><td className="r">{num(b.returned, 2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <Empty><p>No bets yet. Record one from the page of a race that has not started.</p></Empty>}
    </Panel>
  );
}
