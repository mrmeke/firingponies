import { num } from "@/lib/format";
import { words } from "@/lib/labels";
import type { Runner } from "@/lib/types";

const GROUPS: [string, [string, number][]][] = [
  ["Speed", [["speed_last", 0], ["speed_recent", 0], ["speed_average", 0], ["speed_peak", 0], ["speed_class_adjusted", 0], ["speed_trend", 1], ["speed_consistency", 1]]],
  ["Class and record", [["strength", 2], ["opposition", 2], ["class_change", 1], ["purse_change", 1], ["official_rating", 0], ["form", 2], ["jockey", 2], ["trainer", 2], ["jockey_trainer", 2], ["sire", 2]]],
  ["Pace", [["pace_early", 0], ["pace_middle", 0], ["pace_late", 0], ["finish_kick", 1], ["running_style", 2], ["pace_pressure", 2], ["pace_suitability", 2], ["sectional_consistency", 1]]],
  ["Suitability", [["distance_suitability", 1], ["surface_suitability", 1], ["going_suitability", 1], ["track_suitability", 1], ["weight_effect", 1], ["post_position", 2]]],
];
// Only where more is plainly better does the leader get marked.
const BETTER = /^(speed_(last|recent|average|peak|class_adjusted|trend)|strength|form|jockey|trainer|jockey_trainer|sire|pace_(early|late)|.*_suitability)$/;
const NOTES: Record<string, string> = {
  Speed: "100 is the average winner at that track and distance.",
  "Class and record": "Records count results above what the field size alone would give, pulled towards zero when there are few runs.",
  Pace: "Only from the horse's own sectional times, never from the leader's. Running style runs from 0, leads, to 1, last.",
  Suitability: "Points of speed figure above the horse's own average under today's conditions.",
};

const count = (n: number) => (n >= 10000 ? `${Math.round(n / 1000)}k` : num(n));

/** Every rating held before the race, a horse per row, with how many runs or cases each one rests on. */
export function Compare({ runners }: { runners: Runner[] }) {
  return (
    <>
      {GROUPS.map(([name, metrics], i) => {
        const held = metrics.filter(([k]) => runners.some((r) => r.own_ratings[k]));
        if (!held.length) return null;
        const best = new Map(
          held.map(([k]) => {
            const v = runners.map((r) => r.own_ratings[k]?.value).filter((x) => x != null);
            return [k, BETTER.test(k) && v.length > 1 && Math.max(...v) > Math.min(...v) ? Math.max(...v) : null];
          }),
        );
        return (
          <details key={name} open={i < 2}>
            <summary>{name}</summary>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Horse</th>
                    {held.map(([k]) => (
                      <th scope="col" key={k} className="r">{words(k)}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {runners.map((r) => (
                    <tr key={r.entry_id}>
                      <th scope="row" className="nowrap">{r.horse}</th>
                      {held.map(([k, digits]) => {
                        const v = r.own_ratings[k];
                        if (!v) return <td key={k} className="r muted">–</td>;
                        const text = num(v.value, digits);
                        return (
                          <td key={k} className="r nowrap" title={v.se != null ? `Standard error ${num(v.se, 2)}` : undefined}>
                            {v.value === best.get(k) ? <b>{text}</b> : text} <span className="muted small">({count(v.n)})</span>
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="small sub">{NOTES[name]}</p>
          </details>
        );
      })}
    </>
  );
}
