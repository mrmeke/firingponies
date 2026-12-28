import type { Metadata } from "next";
import Link from "next/link";
import { Empty, Head, Panel, Tag } from "@/components/bits";
import { get } from "@/lib/api";
import { moment } from "@/lib/format";
import type { News } from "@/lib/types";

export const metadata: Metadata = { title: "News" };

type Weather = {
  track: string; issued_at: string;
  hours: { from: string; temperature_f: number | null; precip_probability: number | null; wind: string | null; summary: string | null }[];
};
const TRUST = { official: ["good", "Official"], reported: [undefined, "Reported"], rumor: ["warn", "Rumour"] } as const;

export default async function NewsPage() {
  const [news, weather] = await Promise.all([get<News>("/news", { limit: 60 }), get<Weather[]>("/weather")]);
  return (
    <>
      <Head title="News">Each claim is marked official, reported or rumour. Claims that disagree are flagged.</Head>
      <div className="split">
        <Panel title="Latest">
          {news.items.length ? (
            <ul className="plain">
              {news.items.map((n) => (
                <li key={n.id}>
                  <a href={n.url}><b>{n.title}</b></a>
                  <span className="small sub">{n.source}, {n.published_at ? moment(n.published_at) : `found ${moment(n.fetched_at)}, publication time not given`}</span>
                  {n.summary && <p>{n.summary}</p>}
                  {n.claims.map((c) => (
                    <div key={c.id} className="small">
                      <Tag tone={TRUST[c.verification][0]}>{TRUST[c.verification][1]}</Tag>{" "}
                      {c.conflicts_with?.length ? <Tag tone="bad">Sources disagree</Tag> : null}{" "}
                      {c.category.replaceAll("_", " ")}
                      {c.subject && <>: {c.horse_id ? <Link href={`/horses/${c.horse_id}`}>{c.subject}</Link> : c.subject}</>}
                      <div className="sub">“{c.evidence}”</div>
                    </div>
                  ))}
                </li>
              ))}
            </ul>
          ) : (
            <Empty>
              <p>{news.feeds_configured ? "The feeds are switched on but nothing has arrived yet." : "No news feed is switched on, so there is nothing to show."}</p>
              <p className="small">Add feeds you may use in <code>FP_NEWS_FEEDS</code> and the worker collects them.</p>
            </Empty>
          )}
        </Panel>
        <Panel title="Weather at the tracks">
          {weather.length ? (
            <ul className="plain">
              {weather.map((w) => (
                <li key={w.track}>
                  <b>{w.track}</b>
                  <span className="small sub">Forecast issued {moment(w.issued_at)}</span>
                  {w.hours.slice(0, 6).map((h) => (
                    <span key={h.from} className="small">
                      {moment(h.from)}: {h.summary}, {h.temperature_f}°F{h.precip_probability != null && `, rain ${h.precip_probability}%`}
                    </span>
                  ))}
                </li>
              ))}
            </ul>
          ) : (
            <Empty><p>No forecast is stored for the next 24 hours. Forecasts cover US tracks with a loaded card.</p></Empty>
          )}
        </Panel>
      </div>
    </>
  );
}
