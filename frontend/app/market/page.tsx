import type { Metadata } from "next";
import Link from "next/link";
import { Empty, Head, Name, Panel, Tag } from "@/components/bits";
import { get } from "@/lib/api";
import { country, day, moment, none, pct, signed } from "@/lib/format";
import { readChoice, readDay, type Search, toQuery } from "@/lib/params";
import type { Filters, Meta, Move } from "@/lib/types";

export const metadata: Metadata = { title: "Odds" };

export default async function Market({ searchParams }: { searchParams: Search }) {
  const q = await searchParams;
  const [meta, filters] = await Promise.all([get<Meta>("/meta"), get<Filters>("/filters")]);
  const today = meta.now.slice(0, 10);
  const choice = readChoice(q);
  const chosen = readDay(q) ?? (meta.dates.last && meta.dates.last < today ? meta.dates.last : today);
  const [moves, near] = await Promise.all([
    get<Move[]>("/market/moves", { day: chosen, ...toQuery(choice) }),
    get<{ previous: string | null; next: string | null; last_priced: string | null }>("/days", { day: chosen, ...toQuery(choice) }),
  ]);
  const final = moves.some((m) => m.market_is_final);
  const to = (d: string) => `/market?${new URLSearchParams({ day: d, ...(choice.country ? { country: choice.country } : {}) })}`;
  return (
    <>
      <Head title="Odds">
        How win chances implied by the odds moved on {day(chosen)}. Bookmaker margin or takeout is removed first.
      </Head>
      <form className="filters" action="/market" key={chosen + choice.country}>
        <label className="field">Day<input type="date" name="day" defaultValue={chosen} required /></label>
        <label className="field">
          Country
          <select name="country" defaultValue={choice.country ?? ""}>
            <option value="">All</option>
            {filters.countries.map((c) => <option key={c} value={c}>{country(c)}</option>)}
          </select>
        </label>
        <button className="btn">Show odds</button>
        {near.previous && <Link href={to(near.previous)}>Earlier day</Link>}
        {near.next && <Link href={to(near.next)}>Later day</Link>}
      </form>
      <Panel title="Biggest moves" aside={moves.length > 0 && <Tag tone={final ? "good" : "warn"}>{final ? "Against final odds" : "Not final yet"}</Tag>}>
        {moves.length ? (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Horse</th><th>Race</th><th className="r">Early price</th><th className="r">{final ? "Final odds" : "Latest price"}</th>
                  <th className="r">Move</th><th className="r">Model</th><th className="r">Finish</th>
                </tr>
              </thead>
              <tbody>
                {moves.map((m) => (
                  <tr key={`${m.race_id}${m.horse}`} className={m.finish === 1 ? "won" : ""}>
                    <td><Name>{m.horse}</Name></td>
                    <td><Link href={`/races/${m.race_id}`}>{m.track}{m.race_number ? ` ${m.race_number}` : ""}</Link></td>
                    <td className="r" title={m.early_at ? moment(m.early_at) : "Morning line"}>{pct(m.p_early)}</td>
                    <td className="r">{pct(m.p_market)}</td>
                    <td className="r"><b>{signed(m.change)}</b></td>
                    <td className="r">{pct(m.p_win)}</td>
                    <td className="r">{m.has_result ? (m.finish ?? none) : none}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>
            <p>No race on this day has both an early price and a later one.</p>
            {near.last_priced && <p><Link href={to(near.last_priced)}>Go to {day(near.last_priced)}, the latest day that does</Link></p>}
            <p className="small">French races and the March 2019 set do. Korean, British and Irish records hold final odds only.</p>
          </Empty>
        )}
        <p className="small sub">Moves are in percentage points of win chance. No live odds feed is connected, so these are stored prices.</p>
      </Panel>
    </>
  );
}
