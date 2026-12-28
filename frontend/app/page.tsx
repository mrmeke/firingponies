import Link from "next/link";
import { Empty, Head, Panel, Tag } from "@/components/bits";
import { get } from "@/lib/api";
import { country, day, discipline, distance, moment, money, postTime } from "@/lib/format";
import { type Choice, link, readChoice, readDay, type Search, toQuery } from "@/lib/params";
import type { Filters, Issue, Meeting, Meta, News, RaceHead, Source } from "@/lib/types";

export default async function Home({ searchParams }: { searchParams: Search }) {
  const q = await searchParams;
  const meta = await get<Meta>("/meta");
  const choice = readChoice(q);
  const args = toQuery(choice);
  const today = meta.now.slice(0, 10);
  const last = meta.dates.last;
  const chosen = readDay(q) ?? (last && last < today ? last : today);
  const [races, near, filters, ahead, sources, issues, news] = await Promise.all([
    get<RaceHead[]>("/races", { day: chosen, ...args }),
    get<{ previous: string | null; next: string | null }>("/days", { day: chosen, ...args }),
    get<Filters>("/filters"),
    get<Meeting[]>("/calendar", { start: today, days: 14, ...args }),
    get<Source[]>("/sources"),
    get<Issue[]>("/quality"),
    get<News>("/news", { limit: 5 }),
  ]);
  const upcoming = ahead.filter((m) => m.last_post > meta.now);
  const meetings = new Map<string, RaceHead[]>();
  for (const r of races) meetings.set(`${r.track_id}`, [...(meetings.get(`${r.track_id}`) ?? []), r]);

  return (
    <>
      <Head title={day(chosen, true)}>
        {chosen === today ? "Today's races." : chosen > today ? "Upcoming races." : "Past races, with results."}{" "}
        {!readDay(q) && chosen !== today && "This is the latest race day held, because none is loaded for today."}
      </Head>
      <FilterBar filters={filters} choice={choice} chosen={chosen} />
      <div className="split">
        <div className="stack">
          <Panel
            title={races.length ? `${races.length} races at ${meetings.size} ${meetings.size === 1 ? "track" : "tracks"}` : "No races"}
            aside={
              <span className="nowrap">
                {near.previous && <Link href={link(near.previous, choice)}>Earlier day</Link>}
                {near.previous && near.next && " · "}
                {near.next && <Link href={link(near.next, choice)}>Later day</Link>}
              </span>
            }
          >
            {!races.length && (
              <Empty>
                <p>No race held on this day matches the filters.</p>
                {near.previous && <Link href={link(near.previous, choice)}>Go to {day(near.previous)}</Link>}
              </Empty>
            )}
            <div>
              {[...meetings.values()].map((list) => (
                <MeetingRow key={list[0].track_id} races={list} />
              ))}
            </div>
          </Panel>
        </div>
        <div className="stack">
          <Panel title="Upcoming races">
            {upcoming.length ? (
              <ul className="plain">
                {upcoming.slice(0, 12).map((m) => (
                  <li key={`${m.date}${m.track_id}`}>
                    <Link href={link(m.date, { track_id: String(m.track_id) })}>{m.track}</Link>
                    <span className="small sub">
                      {country(m.country)}, {day(m.date)}, {m.races} races
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <Empty>
                <p>None are loaded. No connected source publishes cards ahead of time yet.</p>
                <p className="small">
                  Korean cards need a free KRA key. <Link href="/data">See the sources</Link>
                </p>
              </Empty>
            )}
          </Panel>
          <Status sources={sources} issues={issues} />
          <Panel title="News alerts">
            {news.items.length ? (
              <ul className="plain">
                {news.items.map((n) => (
                  <li key={n.id}>
                    <a href={n.url}>{n.title}</a>
                    <span className="small sub">
                      {n.source}, {moment(n.published_at)}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <Empty>
                <p>{news.feeds_configured ? "No news has arrived." : "No news feed is switched on."}</p>
              </Empty>
            )}
          </Panel>
        </div>
      </div>
    </>
  );
}

function MeetingRow({ races }: { races: RaceHead[] }) {
  const [r] = races;
  const kinds = [...new Set(races.map((x) => discipline(x.discipline)))].join(", ");
  return (
    <section className="meeting">
      <div className="meeting-name">
        <h3>{r.track}</h3>
        <span className="sub small">
          {country(r.country)}, {kinds}
        </span>
      </div>
      <div className="races">
        {races.map((x) => (
          <Link key={x.id} href={`/races/${x.id}`} className="race-link">
            <b>
              {x.race_number ? `Race ${x.race_number}` : x.race_class ? sentence(x.race_class) : "Race"}
              {!x.timezone_uncertain && `, ${postTime(x.post_time, x.timezone, false)}`}
            </b>
            <span>
              {distance(x.distance_yards, x.country)}
              {x.surface && ` ${x.surface}`}, {x.runners} {x.runners === 1 ? "runner" : "runners"}
            </span>
            {x.race_number && x.race_class && <span>{sentence(x.race_class)}</span>}
            {x.first_prize != null && <span>{money(x.first_prize, x.currency)} to the winner</span>}
            <span>
              {x.coverage !== "complete" && <Tag tone="warn">Partial field</Tag>}{" "}
              {x.status === "official" ? "Result in" : x.status === "cancelled" ? "Cancelled" : x.open ? "To be run" : "No result"}
            </span>
          </Link>
        ))}
      </div>
    </section>
  );
}

const sentence = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function FilterBar({ filters, choice, chosen }: { filters: Filters; choice: Choice; chosen: string }) {
  const tracks = filters.tracks.filter((t) => !choice.country || t.country === choice.country);
  return (
    <form className="filters" action="/" method="get" key={JSON.stringify([choice, chosen])}>
      <label className="field">
        Day
        <input type="date" name="day" defaultValue={chosen} required />
      </label>
      <Pick label="Country" name="country" value={choice.country} options={filters.countries.map((c) => [c, country(c)])} />
      <Pick label="Track" name="track_id" value={choice.track_id} options={tracks.map((t) => [String(t.id), t.name])} />
      <Pick label="Racing" name="discipline" value={choice.discipline} options={filters.disciplines.map((d) => [d, discipline(d)])} />
      <Pick label="Surface" name="surface" value={choice.surface} options={filters.surfaces.map((s) => [s, sentence(s)])} />
      <Pick label="Class" name="race_class" value={choice.race_class} options={filters.classes.map((c) => [c, sentence(c)])} />
      <label className="field">
        From, metres
        <input type="number" name="min_m" min={0} max={9000} step={100} defaultValue={choice.min_m} />
      </label>
      <label className="field">
        To, metres
        <input type="number" name="max_m" min={0} max={9000} step={100} defaultValue={choice.max_m} />
      </label>
      <button className="btn">Show races</button>
      <Link className="btn plain" href={`/?day=${chosen}`}>
        Clear
      </Link>
    </form>
  );
}

function Pick({ label, name, value, options }: { label: string; name: string; value?: string; options: [string, string][] }) {
  const sorted = [...options].sort((a, b) => a[1].localeCompare(b[1]));
  return (
    <label className="field">
      {label}
      <select name={name} defaultValue={value ?? ""}>
        <option value="">All</option>
        {sorted.map(([v, text]) => (
          <option key={v} value={v}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
}

function Status({ sources, issues }: { sources: Source[]; issues: Issue[] }) {
  const loaded = sources.filter((s) => s.races > 0);
  const fetched = loaded.map((s) => s.last_fetched).filter(Boolean).sort().at(-1) ?? null;
  const critical = issues.filter((i) => i.severity === "critical").length;
  const waiting = sources.filter((s) => s.status === "needs_key").length;
  return (
    <Panel title="Data status" aside={<Link href="/data">All sources</Link>}>
      <dl className="facts">
        <div>
          <dt>Last successful update</dt>
          <dd>{moment(fetched)}</dd>
        </div>
        <div>
          <dt>Sources with races</dt>
          <dd>{loaded.length}</dd>
        </div>
        <div>
          <dt>Waiting for a key</dt>
          <dd>{waiting}</dd>
        </div>
        <div>
          <dt>Critical data issues</dt>
          <dd>{critical}</dd>
        </div>
      </dl>
      <p className="small sub">No live odds feed is connected.</p>
    </Panel>
  );
}
