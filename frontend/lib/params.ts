export type Search = Promise<Record<string, string | string[] | undefined>>;

const KEYS = ["country", "track_id", "discipline", "surface", "race_class"] as const;

export type Choice = { [K in (typeof KEYS)[number]]?: string } & { min_m?: string; max_m?: string };

const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) || undefined;

export function readDay(q: Record<string, string | string[] | undefined>): string | undefined {
  const d = one(q.day);
  return d && /^\d{4}-\d{2}-\d{2}$/.test(d) && !Number.isNaN(Date.parse(d)) ? d : undefined;
}

export function readChoice(q: Record<string, string | string[] | undefined>): Choice {
  const out: Choice = {};
  for (const k of KEYS) out[k] = one(q[k]);
  for (const k of ["min_m", "max_m"] as const) {
    const v = one(q[k]);
    if (v && /^\d{1,5}$/.test(v)) out[k] = v;
  }
  if (out.track_id && !/^\d+$/.test(out.track_id)) out.track_id = undefined;
  return out;
}

/** Filters as the data service wants them: distances in yards, with a little room for rounding. */
export function toQuery(c: Choice): Record<string, string | number | undefined> {
  const { min_m, max_m, ...rest } = c;
  return {
    ...rest,
    min_yards: min_m ? Math.round(Number(min_m) * 1.0936) - 5 : undefined,
    max_yards: max_m ? Math.round(Number(max_m) * 1.0936) + 5 : undefined,
  };
}

export function link(day: string, c: Choice): string {
  const q = new URLSearchParams({ day });
  for (const [k, v] of Object.entries(c)) if (v) q.set(k, v);
  return `/?${q}`;
}
