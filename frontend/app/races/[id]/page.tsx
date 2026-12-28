import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { placeBet } from "@/app/actions";
import { Cloth, Empty, Head, Name, Panel, Tag } from "@/components/bits";
import { roman } from "@/lib/hangul";
import { Chances } from "@/components/chances";
import { Compare } from "@/components/compare";
import { ActionForm } from "@/components/forms";
import { find, get } from "@/lib/api";
import { clock, country, day, discipline, distance, moment, money, none, num, odds, outcome, pct, postTime, signed } from "@/lib/format";
import { model } from "@/lib/labels";
import type { Account, Factor, Race, Runner } from "@/lib/types";

type Sim = {
  simulations: number; standard_error: number;
  exactas: { first: string; second: string; probability: number; fair_odds: number }[];
};
type Quote = { horse: string; entry_id: number; kind: string; decimal_odds: number; at: string; time_imputed: boolean; provider: string };
type Props = { params: Promise<{ id: string }> };

const load = async (params: Props["params"]) => {
  const { id } = await params;
  return /^\d+$/.test(id) ? find<Race>(`/races/${id}`) : null;
};

const name = (r: Race) => `${r.track}${r.race_number ? `, race ${r.race_number}` : ""}`;

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const r = await load(params).catch(() => null);
  return { title: r ? name(r) : "Race" };
}

export default async function RacePage({ params }: Props) {
  const r = await load(params);
  if (!r) notFound();
  const [sim, quotes, accounts] = await Promise.all([
    find<Sim>(`/races/${r.id}/simulation`),
    get<Quote[]>(`/races/${r.id}/odds`),
    r.open ? get<Account[]>("/accounts") : Promise.resolve([]),
  ]);
  const forecast = r.entries.some((e) => e.p_win != null);
  const order = [...r.entries].sort((a, b) =>
    r.results_public ? (a.finish ?? 99) - (b.finish ?? 99) : (Number.parseInt(a.program_number ?? "", 10) || 99) - (Number.parseInt(b.program_number ?? "", 10) || 99),
  );
  const complete = r.entries.length ? r.entries.reduce((s, e) => s + e.completeness, 0) / r.entries.length : 0;
  const about = [discipline(r.discipline), distance(r.distance_yards, r.country), r.surface, r.going && `going ${r.going}`, r.race_class].filter(Boolean);

  return (
    <>
      <Head title={name(r)}>
        {day(r.date, true)}, {postTime(r.post_time, r.timezone, r.timezone_uncertain)}. {country(r.country)}.{" "}
        <Link href={`/?day=${r.date}&track_id=${r.track_id}`}>Whole card</Link>
      </Head>
      <Panel>
        <p>{about.join(", ")}</p>
        <dl className="facts">
          <Fact label="State">{r.results_public ? <Tag tone="good">Confirmed result</Tag> : r.open ? <Tag>To be run</Tag> : <Tag tone="warn">No result yet</Tag>}</Fact>
          <Fact label="Runners">{r.entries.length}</Fact>
          <Fact label="Field">{r.coverage === "complete" ? "Complete" : <Tag tone="warn">Partial, not used by the models</Tag>}</Fact>
          <Fact label="Card details filled">{pct(complete, 0)}</Fact>
          {r.first_prize != null && <Fact label="To the winner">{money(r.first_prize, r.currency)}</Fact>}
          {r.win_pool != null && <Fact label="Win pool">{money(r.win_pool, r.currency)}</Fact>}
          <Fact label="Win takeout">
            {pct(r.takeout, 1)} {r.takeout_basis !== "published" && <span className="muted small">{r.takeout_basis}</span>}
          </Fact>
          {r.weather && <Fact label="Weather">{r.weather}</Fact>}
        </dl>
      </Panel>

      <Panel title="Chance of winning" aside={forecast && <span className="small sub">Forecast made {moment(r.prediction_as_of)}</span>}>
        {forecast ? (
          <Chances runners={r.entries} />
        ) : (
          <Empty>
            <p>
              {r.prediction_pending
                ? "The forecast for this race is not due yet."
                : "No model has made a forecast for this race. Models only forecast races with a complete field, after enough history."}
            </p>
          </Empty>
        )}
      </Panel>

      <Panel title={r.results_public ? "Result and racecard" : "Racecard"}>
        <Card r={r} rows={order} forecast={forecast} />
        <p className="small sub">
          Odds are decimal: 4.00 returns 4 for a stake of 1. {r.entries.some((e) => e.edge != null) && "Edge is the model's expected return at the price before the race. It is an estimate, not a profit."}
        </p>
      </Panel>

      <Panel title="Horses side by side" aside={<span className="small sub">Runs behind each rating in brackets</span>}>
        {r.entries.some((e) => Object.keys(e.own_ratings).length) ? (
          <Compare runners={order} />
        ) : (
          <Empty>
            <p>No ratings are stored for this race. The database keeps the last 45 days of each source; the export files hold them all.</p>
          </Empty>
        )}
      </Panel>

      {forecast && (
        <div className="halves stack">
          <Panel title="What moved the forecast">
            <Reasons runners={r.entries} />
          </Panel>
          <Panel title="What each model says">
            <Models runners={r.entries} />
          </Panel>
        </div>
      )}

      <div className="halves stack">
        {sim && (
          <Panel title="Likeliest first and second">
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>First</th>
                    <th>Second</th>
                    <th className="r">Chance</th>
                    <th className="r">Fair odds</th>
                  </tr>
                </thead>
                <tbody>
                  {sim.exactas.slice(0, 8).map((x) => (
                    <tr key={x.first + x.second}>
                      <td>{x.first}</td>
                      <td>{x.second}</td>
                      <td className="r">{pct(x.probability)}</td>
                      <td className="r">{odds(x.fair_odds)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="small sub">
              From {num(sim.simulations)} simulated races, give or take {pct(sim.standard_error, 2)}.
            </p>
          </Panel>
        )}
        <Panel title="Changes and non-runners">
          {r.scratched.length || r.changes.length ? (
            <ul className="plain">
              {r.scratched.map((x) => (
                <li key={x.horse}>
                  <b>{x.horse} does not run</b>
                  {x.scratched_at && <span className="small sub">Known {moment(x.scratched_at)}</span>}
                </li>
              ))}
              {r.changes.map((c) => (
                <li key={`${c.field}${c.known_at}${c.new}`}>
                  <span>
                    {c.field.replaceAll("_", " ")}: {c.old ?? none} to <b>{c.new ?? none}</b>
                  </span>
                  <span className="small sub">
                    {c.source_url ? <a href={c.source_url}>{c.source}</a> : c.source}, {moment(c.known_at)}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <Empty>
              <p>None recorded.</p>
            </Empty>
          )}
        </Panel>
        {r.open && <BetSlip accounts={accounts} runners={order} />}
      </div>

      <Quotes quotes={quotes} />
      <Published r={r} />
    </>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function Card({ r, rows, forecast }: { r: Race; rows: Runner[]; forecast: boolean }) {
  const has = (f: (e: Runner) => unknown) => rows.some((e) => f(e) != null);
  const done = r.results_public;
  const line = has((e) => e.morning_line);
  const live = has((e) => e.live_odds);
  const cols: [string, boolean, boolean, (e: Runner) => React.ReactNode][] = [
    ["Finish", done, true, (e) => (e.has_result ? (e.finish ?? outcome(e.outcome)) : none)],
    ["No.", has((e) => e.program_number), false, (e) => <Cloth number={e.program_number} country={r.country} />],
    ["Horse", true, false, (e) => (
      <>
        <Link href={`/horses/${e.horse_id}`}>{e.horse}</Link> <span className="small sub">{roman(e.horse)}</span>
        <div className="small sub">{[e.age && `${e.age}yo`, e.sex, e.sire && `by ${e.sire}`].filter(Boolean).join(" ")}</div>
      </>
    )],
    ["Jockey and trainer", has((e) => e.jockey ?? e.trainer), false, (e) => (
      <>
        {e.jockey ? <Name>{e.jockey}</Name> : none}
        <div className="small sub"><Name>{e.trainer}</Name></div>
      </>
    )],
    ["Draw", has((e) => e.post_position), true, (e) => num(e.post_position)],
    ["Weight, lb", has((e) => e.weight_lbs), true, (e) => num(e.weight_lbs)],
    ["Body, kg", has((e) => e.body_weight_kg), true, (e) => (
      <span className="nowrap">
        {num(e.body_weight_kg)}
        {e.body_weight_change_kg != null && <span className="small sub"> ({e.body_weight_change_kg > 0 ? "+" : ""}{num(e.body_weight_change_kg)})</span>}
      </span>
    )],
    ["Official rating", has((e) => e.official_rating), true, (e) => num(e.official_rating)],
    ["Model", forecast, true, (e) => <b>{pct(e.p_win)}</b>],
    ["Top three", forecast, true, (e) => pct(e.p_show, 0)],
    ["Expected place", has((e) => e.expected_rank), true, (e) => num(e.expected_rank, 1)],
    ["Fair odds", forecast, true, (e) => odds(e.fair_odds)],
    ["Morning line", line, true, (e) => odds(e.morning_line)],
    ["Before the race", live, true, (e) => <span title={moment(e.live_odds_at)}>{odds(e.live_odds)}</span>],
    ["Edge", has((e) => e.edge), true, (e) => signed(e.edge, 0)],
    ["Final odds", has((e) => e.final_odds), true, (e) => odds(e.final_odds)],
    ["Time", has((e) => e.finish_time_s), true, (e) => clock(e.finish_time_s)],
    ["Speed figure", has((e) => e.run_ratings.figure), true, (e) => num(e.run_ratings.figure?.value)],
  ];
  const shown = cols.filter((c) => c[1]);
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {shown.map(([label, , right]) => (
              <th key={label} className={right ? "r" : ""}>
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((e) => (
            <tr key={e.entry_id} className={done && e.finish === 1 ? "won" : ""}>
              {shown.map(([label, , right, cell]) => (
                <td key={label} className={right ? "r" : ""}>
                  {cell(e)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Reasons({ runners }: { runners: Runner[] }) {
  const top = [...runners].sort((a, b) => (b.p_win ?? 0) - (a.p_win ?? 0)).slice(0, 5);
  const label = (f: Factor) => (f.feature === "is_female" ? "Sex" : f.feature === "live_logit" ? "Price before the race" : (f.factor ?? f.feature ?? ""));
  if (!top.some((e) => e.factors.length)) return <Empty><p>No breakdown was stored with this forecast.</p></Empty>;
  return (
    <>
      <ul className="plain">
        {top.map((e) => (
          <li key={e.entry_id}>
            <b><Name>{e.horse}</Name></b>
            <span className="small">
              {e.factors.slice(0, 4).map((f, i) => (
                <span key={label(f)}>
                  {i > 0 && ", "}
                  {label(f)} <span className={(f.effect ?? 0) > 0 ? "good-t" : "bad-t"}>{(f.effect ?? 0) > 0 ? "helps" : "hurts"}</span>
                </span>
              ))}
            </span>
          </li>
        ))}
      </ul>
      <p className="small sub">Taken from the Bayesian model, largest effect first. They describe the model, not causes.</p>
    </>
  );
}

function Models({ runners }: { runners: Runner[] }) {
  const top = [...runners].sort((a, b) => (b.p_win ?? 0) - (a.p_win ?? 0)).slice(0, 4);
  const keys = Object.keys(top[0]?.components ?? {}).filter((k) => k.startsWith("prerace:") || k === "record_rescaled").sort();
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>Model</th>
            {top.map((e) => (
              <th key={e.entry_id} className="r">
                {e.horse}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Ensemble</th>
            {top.map((e) => (
              <td key={e.entry_id} className="r">
                <b>{pct(e.p_win)}</b>
              </td>
            ))}
          </tr>
          {keys.map((k) => (
            <tr key={k}>
              <th scope="row">{model(k)}</th>
              {top.map((e) => (
                <td key={e.entry_id} className="r">
                  {pct(e.components[k])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function BetSlip({ accounts, runners }: { accounts: Account[]; runners: Runner[] }) {
  return (
    <Panel title="Record a paper bet">
      {accounts.length ? (
        <ActionForm action={placeBet} button="Record paper bet">
          <label className="field">
            Account
            <select name="account_id">{accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>
          </label>
          <label className="field">
            Horse
            <select name="entry_id">{runners.map((e) => <option key={e.entry_id} value={e.entry_id}>{[e.program_number, e.horse, roman(e.horse)].filter(Boolean).join(" ")}</option>)}</select>
          </label>
          <label className="field">
            Pool
            <select name="pool">
              <option value="win">Win</option>
              <option value="place">Place</option>
              <option value="show">Show</option>
            </select>
          </label>
          <label className="field">
            Stake
            <input type="number" name="stake" min={1} step="any" required />
          </label>
        </ActionForm>
      ) : (
        <Empty>
          <p>Open a paper account first. No real money is involved.</p>
          <Link href="/paper">Go to paper betting</Link>
        </Empty>
      )}
    </Panel>
  );
}

const KINDS: Record<string, string> = { morning_line: "Morning line", indicative: "Price before the race", final: "Final odds" };

function Quotes({ quotes }: { quotes: Quote[] }) {
  if (!quotes.length) return null;
  return (
    <Panel title="Every price held">
      <details>
        <summary>Show {quotes.length} prices with their times</summary>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Horse</th>
                <th>Kind</th>
                <th className="r">Odds</th>
                <th>Taken at</th>
                <th>Source</th>
              </tr>
            </thead>
            <tbody>
              {quotes.map((x) => (
                <tr key={`${x.entry_id}${x.kind}${x.at}`}>
                  <td>{x.horse}</td>
                  <td>{KINDS[x.kind] ?? x.kind}</td>
                  <td className="r">{odds(x.decimal_odds)}</td>
                  <td>
                    {moment(x.at)} {x.time_imputed && <Tag>estimated time</Tag>}
                  </td>
                  <td>{x.provider}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </Panel>
  );
}

function Published({ r }: { r: Race }) {
  const rows = r.entries.flatMap((e) => e.ratings.map((x) => ({ ...x, horse: e.horse })));
  if (!rows.length && !r.race_ratings.length) return null;
  return (
    <Panel title="Ratings published by others">
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Horse</th>
              <th>Source</th>
              <th>Rating</th>
              <th className="r">Value</th>
              <th>Published</th>
            </tr>
          </thead>
          <tbody>
            {[...rows, ...r.race_ratings.map((x) => ({ ...x, horse: "Whole race" }))].map((x) => (
              <tr key={`${x.horse}${x.source}${x.metric}`}>
                <td>{x.horse}</td>
                <td>{x.source_url ? <a href={x.source_url}>{x.source}</a> : x.source}</td>
                <td>{x.metric}</td>
                <td className="r">{num(x.value)}</td>
                <td>{x.published_before_race ? "Before the race" : <Tag tone="warn">After the race</Tag>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="small sub">Shown for reference. No model uses them.</p>
    </Panel>
  );
}
