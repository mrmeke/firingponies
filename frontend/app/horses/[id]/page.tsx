import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Empty, Head, Name, Panel, Tag } from "@/components/bits";
import { Lines } from "@/components/line";
import { find } from "@/lib/api";
import { clock, country, day, distance, none, num, odds, outcome, pct } from "@/lib/format";
import type { Horse } from "@/lib/types";

type Props = { params: Promise<{ id: string }> };

const load = async (params: Props["params"]) => {
  const { id } = await params;
  return /^\d+$/.test(id) ? find<Horse>(`/horses/${id}`) : null;
};

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: (await load(params).catch(() => null))?.name ?? "Horse" };
}

export default async function HorsePage({ params }: Props) {
  const h = await load(params);
  if (!h) notFound();
  const starts = [...h.starts].reverse(); // latest first
  const done = starts.filter((s) => s.has_result);
  const wins = done.filter((s) => s.finish === 1).length;
  const placed = done.filter((s) => s.finish != null && s.finish <= 3).length;
  const rated = h.starts.filter((s) => s.own_ratings.figure).map((s) => ({ date: s.date, figure: s.own_ratings.figure.value }));
  const family = [h.birth_year && `Born ${h.birth_year}`, h.sire && `by ${h.sire}`, h.dam && `out of ${h.dam}`, h.damsire && `by ${h.damsire}`].filter(Boolean);
  const has = (f: (s: Horse["starts"][number]) => unknown) => h.starts.some((s) => f(s) != null);
  return (
    <>
      <Head title={<Name>{h.name}</Name>}>{family.length ? `${family.join(" ")}.` : "Pedigree not given by the source."}</Head>
      <Panel>
        <dl className="facts">
          <div><dt>Runs held</dt><dd>{done.length}</dd></div>
          <div><dt>Wins</dt><dd>{wins}{done.length > 0 && ` (${pct(wins / done.length, 0)})`}</dd></div>
          <div><dt>First three</dt><dd>{placed}</dd></div>
          <div><dt>Last run</dt><dd>{done[0] ? day(done[0].date) : none}</dd></div>
        </dl>
        <p className="small sub">Counts only the runs in this database, which may not be the whole career.</p>
      </Panel>
      <Panel title="Speed figures">
        {rated.length > 1 ? (
          <>
            <Lines rows={rated} series={[{ key: "figure", label: "Speed figure", color: "model", dots: true }]} label={`Speed figures of ${h.name} over time`} />
            <p className="small sub">100 is the average winner at that track and distance. The table below holds the same numbers.</p>
          </>
        ) : (
          <Empty><p>Fewer than two rated runs in the last year, so there is no line to draw.</p></Empty>
        )}
      </Panel>
      <Panel title="Past runs">
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Date</th><th>Track</th><th>Race</th><th className="r">Finish</th>
                {has((s) => s.finish_time_s) && <th className="r">Time</th>}
                {rated.length > 0 && <th className="r">Speed figure</th>}
                {has((s) => s.weight_lbs) && <th className="r">Weight, lb</th>}
                <th>Jockey</th>
                {has((s) => s.morning_line) && <th className="r">Morning line</th>}
                {has((s) => s.early_price) && <th className="r">Before the race</th>}
                <th className="r">Final odds</th>
              </tr>
            </thead>
            <tbody>
              {starts.map((s) => (
                <tr key={s.race_id} className={s.finish === 1 ? "won" : ""}>
                  <td className="nowrap"><Link href={`/races/${s.race_id}`}>{day(s.date)}</Link></td>
                  <td>{s.track}<div className="small sub">{country(s.country)}</div></td>
                  <td>
                    {[distance(s.distance_yards, s.country), s.surface, s.going].filter(Boolean).join(", ")}
                    <div className="small sub">{s.race_class} {s.coverage !== "complete" && <Tag tone="warn">Partial field</Tag>}</div>
                  </td>
                  <td className="r nowrap">{s.has_result ? (s.finish ? `${s.finish}${s.field_size ? ` of ${s.field_size}` : ""}` : outcome(s.outcome)) : none}</td>
                  {has((x) => x.finish_time_s) && <td className="r">{clock(s.finish_time_s)}</td>}
                  {rated.length > 0 && <td className="r">{num(s.own_ratings.figure?.value)}</td>}
                  {has((x) => x.weight_lbs) && <td className="r">{num(s.weight_lbs)}</td>}
                  <td>{s.jockey ?? none}</td>
                  {has((x) => x.morning_line) && <td className="r">{odds(s.morning_line)}</td>}
                  {has((x) => x.early_price) && <td className="r">{odds(s.early_price)}</td>}
                  <td className="r">{odds(s.final_price)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </>
  );
}
