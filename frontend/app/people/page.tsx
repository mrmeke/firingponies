import type { Metadata } from "next";
import { Empty, Head, Name, Panel } from "@/components/bits";
import { get } from "@/lib/api";
import { country, day, discipline, num, pct } from "@/lib/format";
import type { Search } from "@/lib/params";
import type { Filters, Person } from "@/lib/types";

export const metadata: Metadata = { title: "Jockeys and trainers" };

const PERIODS = { "90": "Last 90 days", "365": "Last year", "1095": "Last three years" };

export default async function People({ searchParams }: { searchParams: Search }) {
  const q = await searchParams;
  const one = (k: string) => (Array.isArray(q[k]) ? q[k][0] : q[k]) || undefined;
  const role = one("role") === "trainer" ? "trainer" : "jockey";
  const days = one("days") && one("days")! in PERIODS ? one("days")! : "365";
  const filters = await get<Filters>("/filters");
  const where = filters.countries.includes(one("country") ?? "") ? one("country") : undefined;
  const kind = filters.disciplines.includes(one("discipline") ?? "") ? one("discipline") : undefined;
  const people = await get<Person[]>("/people", { role, days, country: where, discipline: kind, limit: 50 });
  return (
    <>
      <Head title="Jockeys and trainers">Most wins first, against what their field sizes alone would give.</Head>
      <form className="filters" action="/people" key={`${role}${days}${where}${kind}`}>
        <label className="field">
          Show
          <select name="role" defaultValue={role}>
            <option value="jockey">Jockeys and drivers</option>
            <option value="trainer">Trainers</option>
          </select>
        </label>
        <label className="field">
          Period
          <select name="days" defaultValue={days}>
            {Object.entries(PERIODS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label className="field">
          Country
          <select name="country" defaultValue={where ?? ""}>
            <option value="">All</option>
            {filters.countries.map((c) => <option key={c} value={c}>{country(c)}</option>)}
          </select>
        </label>
        <label className="field">
          Racing
          <select name="discipline" defaultValue={kind ?? ""}>
            <option value="">All</option>
            {filters.disciplines.map((d) => <option key={d} value={d}>{discipline(d)}</option>)}
          </select>
        </label>
        <button className="btn">Show</button>
      </form>
      <Panel title={role === "jockey" ? "Jockeys and drivers" : "Trainers"}>
        {people.length ? (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Name</th><th className="r">Rides</th><th className="r">Wins</th><th className="r">Win rate</th>
                  <th className="r">Wins expected by chance</th><th className="r">Wins against chance</th><th className="r">First three</th><th>Last ride</th>
                </tr>
              </thead>
              <tbody>
                {people.map((p) => (
                  <tr key={p.id}>
                    <td><Name>{p.name}</Name></td>
                    <td className="r">{num(p.starts)}</td>
                    <td className="r">{num(p.wins)}</td>
                    <td className="r">{pct(p.win_rate)}</td>
                    <td className="r">{num(p.expected_wins, 1)}</td>
                    <td className="r">{num(p.wins / p.expected_wins, 2)}×</td>
                    <td className="r">{pct(p.top_three / p.starts, 0)}</td>
                    <td className="nowrap">{day(p.last_ride)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty><p>Nobody matches. The source may not name jockeys or trainers for these races.</p></Empty>
        )}
        <p className="small sub">
          Good horses go to good jockeys, so a high rate is not skill alone. Complete fields only.
        </p>
      </Panel>
    </>
  );
}
