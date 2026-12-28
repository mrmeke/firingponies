import { num } from "@/lib/format";
import type { Backtest } from "@/lib/types";

export const title = (b: Backtest) => {
  const kinds: Record<string, string> = { thoroughbred: "Flat", trotter: "Trotting", standardbred: "Harness", jeju: "Jeju pony", arabian: "Arabian" };
  const where: Record<string, string> = { kra: "Korea", pmu_history: "France", world_results: "Britain and Ireland", ohenery: "2019 set" };
  const kind = b.config.discipline === "jumps" ? "Jumps" : (kinds[b.config.breed.split(" ")[0]] ?? b.config.breed);
  return `${where[b.config.provider ?? ""] ?? b.config.provider ?? "All sources"}, ${kind.toLowerCase()}${b.config.stage === "final" ? " (final test)" : ""}`;
};

export function Runs({ runs, current, path }: { runs: Backtest[]; current: number; path: string }) {
  if (runs.length < 2) return null;
  return (
    <form className="filters" action={path} key={current}>
      <label className="field">
        Test
        <select name="id" defaultValue={current} style={{ maxWidth: 420 }}>
          {runs.map((x) => <option key={x.id} value={x.id}>{title(x)}, {num(x.model_metrics.races)} races, run {x.created_at.slice(0, 10)}</option>)}
        </select>
      </label>
      <button className="btn">Show</button>
    </form>
  );
}

