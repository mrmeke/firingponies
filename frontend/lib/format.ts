const COUNTRIES: Record<string, string> = {
  KOR: "South Korea", FRA: "France", GBR: "Great Britain", IRL: "Ireland", HKG: "Hong Kong", USA: "United States",
  AUS: "Australia", ARE: "UAE", JPN: "Japan", DEU: "Germany", CAN: "Canada", JEY: "Jersey", ZAF: "South Africa",
  ARG: "Argentina", ITA: "Italy", BHR: "Bahrain", BRA: "Brazil", NZL: "New Zealand", CHL: "Chile", SAU: "Saudi Arabia",
  PER: "Peru", SWE: "Sweden", QAT: "Qatar", TUR: "Turkey", URY: "Uruguay", CHE: "Switzerland", DNK: "Denmark",
  NOR: "Norway", CZE: "Czechia", HUN: "Hungary", POL: "Poland", SGP: "Singapore", ESP: "Spain", CHN: "China",
  BEL: "Belgium", GGY: "Guernsey",
};
const DISCIPLINES: Record<string, string> = {
  thoroughbred: "Flat", harness: "Trotting", jumps: "Jumps", pony: "Pony", quarter_horse: "Quarter horse",
  arabian: "Arabian", other: "Other",
};
const OUTCOMES: Record<string, string> = {
  pulled_up: "pulled up", broke_gait: "broke gait", brought_down: "brought down", ran_out: "ran out",
  slipped_up: "slipped up", carried_out: "carried out", left_at_start: "left at start", refused_to_race: "refused",
};
const IMPERIAL = new Set(["USA", "CAN", "GBR", "IRL", "JEY", "GGY"]);

export const none = "–";
export const country = (code: string | null) => (code ? (COUNTRIES[code] ?? code) : "Not stated");
export const discipline = (d: string) => DISCIPLINES[d] ?? d;
export const outcome = (o: string | null) => (o ? (OUTCOMES[o] ?? o.replaceAll("_", " ")) : none);

export function pct(x: number | null | undefined, digits = 1): string {
  if (x == null || !Number.isFinite(x)) return none;
  return `${(x * 100).toFixed(digits)}%`;
}

export function signed(x: number | null | undefined, digits = 1): string {
  if (x == null || !Number.isFinite(x)) return none;
  const v = (x * 100).toFixed(digits);
  return `${Number(v) > 0 ? "+" : ""}${Number(v) === 0 ? (0).toFixed(digits) : v}%`.replace("-", "−");
}

/** Decimal odds: what one unit returns, stake included. */
export function odds(x: number | null | undefined): string {
  if (x == null || !Number.isFinite(x)) return none;
  return x >= 100 ? x.toFixed(0) : x >= 20 ? x.toFixed(1) : x.toFixed(2);
}

export function num(x: number | null | undefined, digits = 0): string {
  if (x == null || !Number.isFinite(x)) return none;
  const v = Number(x.toFixed(digits)) || 0; // no "−0.00"
  return v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits }).replace("-", "−");
}

/** Evenly spaced round numbers that cover a range. */
export function ticks(low: number, high: number, about = 5): number[] {
  if (!(high > low)) return [low];
  const rough = (high - low) / (about - 1);
  const size = 10 ** Math.floor(Math.log10(rough));
  const step = ([1, 2, 2.5, 5, 10].find((m) => m * size >= rough * 0.8) ?? 10) * size;
  const first = Math.floor(low / step + 1e-9);
  const last = Math.ceil(high / step - 1e-9);
  return Array.from({ length: last - first + 1 }, (_, i) => Number(((first + i) * step).toPrecision(12)));
}

/** Miles and furlongs where the sport uses them, metres elsewhere. */
export function distance(yards: number | null, code: string | null): string {
  if (!yards) return none;
  if (!code || !IMPERIAL.has(code)) return `${(Math.round((yards * 0.9144) / 5) * 5).toLocaleString("en-US")} m`;
  const half = Math.round(yards / 110) / 2;
  const miles = Math.floor(half / 8);
  const rest = half - miles * 8;
  const f = `${Math.floor(rest) || ""}${rest % 1 ? "½" : ""}`;
  if (!miles) return `${f}f`;
  return f ? `${miles}m ${f}f` : `${miles}m`;
}

export function clock(seconds: number | null | undefined): string {
  if (seconds == null) return none;
  const tenths = Math.round(seconds * 10);
  const m = Math.floor(tenths / 600);
  return `${m}:${((tenths % 600) / 10).toFixed(1).padStart(4, "0")}`;
}

export function day(iso: string, long = false): string {
  return new Date(`${iso.slice(0, 10)}T12:00:00Z`).toLocaleDateString("en-GB", {
    weekday: long ? "long" : "short", day: "numeric", month: long ? "long" : "short", year: "numeric", timeZone: "UTC",
  });
}

export function shiftDay(iso: string, by: number): string {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + by);
  return d.toISOString().slice(0, 10);
}

/** Track time when the zone is known. When the source leaves the hour uncertain, say so instead of guessing. */
export function postTime(iso: string, zone: string | null, uncertain: boolean): string {
  if (uncertain) return "time not certain";
  const t = new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: zone ?? "UTC" });
  return zone ? t : `${t} UTC`;
}

export function moment(iso: string | null): string {
  if (!iso) return none;
  return `${new Date(iso).toLocaleString("en-GB", {
    day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "UTC",
  })} UTC`;
}

export function money(x: number | null | undefined, currency?: string | null): string {
  if (x == null) return none;
  return `${currency ? `${currency} ` : ""}${Math.round(x).toLocaleString("en-US")}`.replace("-", "−");
}

/** One log-loss comparison in words. Negative differences favour the first model. */
export function verdict(c: { low: number | null; high: number | null }): "better" | "worse" | "no clear difference" | "too few races" {
  if (c.low == null || c.high == null) return "too few races";
  if (c.high < 0) return "better";
  if (c.low > 0) return "worse";
  return "no clear difference";
}
