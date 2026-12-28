/** Plain names for the keys the data service uses. */
export const MODELS: Record<string, string> = {
  equal: "Equal chances", record: "Past record", record_rescaled: "Past record, rescaled",
  morning_line: "Morning line", morning_line_rescaled: "Morning line, rescaled",
  early_price: "Price before the race", early_price_rescaled: "Price before the race, rescaled",
  final_market: "Final odds", final_market_rescaled: "Final odds, rescaled", market_blend: "Ensemble plus final odds",
  logistic: "Logistic regression", ensemble: "Ensemble", bayes: "Bayesian logistic", hierarchical: "Hierarchical Bayes",
  gbm: "LightGBM", xgboost: "XGBoost", catboost: "CatBoost", rank: "Race-level ranking", forest: "Random forest",
};

export function model(key: string): string {
  const [set, name] = key.includes(":") ? key.split(":") : ["", key];
  const label = MODELS[name] ?? name.replaceAll("_", " ");
  return set === "fundamental" ? `${label}, no prices` : label;
}

export const STRATEGIES: Record<string, string> = {
  top_pick: "Model's top pick", edge_flat: "Value bets, flat stakes", edge_kelly: "Value bets, quarter Kelly",
  lookahead_edge: "Value bets at final odds", bench_every_runner: "Every runner", bench_ml_favourite: "Early favourite",
  bench_final_favourite: "Final favourite",
};

/** The data service writes strategy keys at the start of a warning. */
export const plain = (text: string) => text.replace(/^([a-z_]+): the/, (_, k) => `${STRATEGIES[k] ?? k}: the`);
export const about = (text: string) => {
  const s = text.replace(/^(Not achievable|Benchmark): /, "").replace("FINAL", "final");
  return s.charAt(0).toUpperCase() + s.slice(1);
};

export const METRICS: Record<string, string> = {
  figure: "Speed figure", class_adjusted: "Class-adjusted speed", strength: "Strength", early: "Early pace", late: "Late pace",
  speed_last: "Speed, last run", speed_average: "Speed, average", speed_recent: "Speed, recent runs", speed_peak: "Speed, best",
  speed_consistency: "Speed, run-to-run spread", speed_trend: "Speed, trend per run", speed_class_adjusted: "Speed, class-adjusted",
  distance_suitability: "Suits the distance", surface_suitability: "Suits the surface", going_suitability: "Suits the going",
  track_suitability: "Suits the track", weight_effect: "Weight change effect", pace_early: "Early pace", pace_late: "Late pace",
  finish_kick: "Finishing kick", running_style: "Running style", sectional_consistency: "Late pace, spread",
  pace_pressure: "Pace pressure", pace_suitability: "Suits the likely pace", opposition: "Past opposition",
  field_strength: "Field strength", class_change: "Class change", purse_change: "Prize change", official_rating: "Official rating",
  jockey: "Jockey's record", trainer: "Trainer's record", jockey_trainer: "Jockey with trainer", sire: "Sire's record",
  post_position: "Start position", pace_middle: "Middle pace",
};

export const words = (key: string) => {
  const s = METRICS[key] ?? key.replaceAll("_", " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
};
