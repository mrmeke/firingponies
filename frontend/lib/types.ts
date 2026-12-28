export type Meta = {
  now: string; real_now: string; replay: boolean; notice: string; decision_minutes_before_post: number;
  dates: { first: string | null; last: string | null }; live_card_feed: boolean;
};
export type Meeting = {
  date: string; track_id: number; track: string; country: string | null; races: number; first_post: string;
  last_post: string; runners: number; disciplines: string[];
};
export type RaceHead = {
  id: number; track_id: number; track: string; country: string | null; date: string; race_number: number | null;
  post_time: string; timezone: string | null; timezone_uncertain: boolean; discipline: string; coverage: string;
  surface: string | null; distance_yards: number | null; going: string | null; race_class: string | null;
  class_level: number | null; restrictions: string | null; purse: number | null; first_prize: number | null;
  currency: string | null; actual_start: string | null; runners: number; status: string; open: boolean; provider: string;
};
export type Own = Record<string, { value: number; se: number | null; n: number }>;
export type Published = {
  source: string; metric: string; value: number; published_before_race: boolean; public_from: string;
  source_url: string | null; notes: string | null;
};
export type Factor = { factor?: string; feature?: string; effect?: number };
export type Runner = {
  entry_id: number; horse_id: number; horse: string; program_number: string | null; post_position: number | null;
  age: number | null; sex: string | null; weight_lbs: number | null; official_rating: number | null;
  body_weight_kg: number | null; body_weight_change_kg: number | null; sire: string | null; equipment: string | null;
  medication: string | null; jockey: string | null; trainer: string | null; own_ratings: Own; run_ratings: Own;
  expected_rank: number | null; completeness: number; morning_line: number | null; live_odds: number | null;
  live_odds_at: string | null; final_odds: number | null; p_morning_line: number | null; p_live: number | null;
  p_final: number | null; p_win: number | null; p_win_low: number | null; p_win_high: number | null;
  p_place: number | null; p_show: number | null; components: Record<string, number>; factors: Factor[];
  fair_odds: number | null; edge: number | null; edge_basis: string | null; finish: number | null;
  outcome: string | null; finish_time_s: number | null; beaten_lengths: number | null; has_result: boolean;
  ratings: Published[];
};
export type Race = RaceHead & {
  weather: string | null; entries: Runner[]; race_ratings: Published[];
  scratched: { horse: string; scratched_at: string | null }[];
  changes: { field: string; old: string | null; new: string | null; known_at: string; source: string; source_url: string | null }[];
  win_pool: number | null; takeout: number; takeout_basis: "published" | "measured" | "assumed"; results_public: boolean;
  prediction_as_of: string | null; prediction_pending: boolean;
};
export type Filters = {
  countries: string[]; tracks: { id: number; name: string; country: string | null; races: number }[];
  disciplines: string[]; surfaces: string[]; classes: string[];
};
export type Source = {
  key: string; name: string; url: string | null; licence: string; coverage: string; status: string; status_label: string;
  status_detail: string | null; switched_on: boolean; races: number; last_race: string | null; last_fetched: string | null;
  reliability: number | null; cost: string | null; authorisation: string | null;
};
export type Issue = {
  check: string; severity: "critical" | "warning" | "info"; provider: string; affected: number;
  detail: string; detected_at: string;
};
export type Move = {
  race_id: number; track: string; country: string | null; race_number: number | null; horse: string; early_kind: string;
  early_at: string | null; p_early: number; p_market: number; market_is_final: boolean; p_win: number | null;
  change: number; finish: number | null; has_result: boolean;
};
export type Start = {
  race_id: number; date: string; track: string; country: string | null; race_number: number | null; discipline: string;
  coverage: string; surface: string | null; distance_yards: number | null; going: string | null; race_class: string | null;
  field_size: number | null; weight_lbs: number | null; official_rating: number | null; jockey: string | null;
  finish: number | null; outcome: string | null; has_result: boolean; finish_time_s: number | null;
  morning_line: number | null; early_price: number | null; final_price: number | null; own_ratings: Own; ratings: Published[];
};
export type Horse = {
  id: number; name: string; sire: string | null; dam: string | null; damsire: string | null; birth_year: number | null;
  starts: Start[];
};
export type Person = {
  id: number; name: string; starts: number; wins: number; top_three: number; win_rate: number; expected_wins: number;
  last_ride: string;
};
export type Comparison = { diff: number; low: number | null; high: number | null; races?: number };
export type Bin = { low: number; high: number; n: number; predicted: number; observed: number; se: number };
export type Score = {
  races: number; log_loss: number; log_loss_priced?: number; brier: number; calibration: Bin[]; calibration_error: number;
  calibration_slope: number; r2_vs_equal_chance: number; top_pick_win_rate: number;
};
export type Metrics = {
  from: string; to: string; races: number; races_priced?: number; track_days: number; baseline: string;
  models: Record<string, Score>; comparisons: Record<string, Comparison>; vs_logistic: Record<string, Comparison>;
  segments: Record<string, { value: string; races: number; diff: number; low: number; high: number }[]>;
  rank_correlation: number;
};
export type Strategy = {
  bets: number; races?: number; achievable: boolean; description: string; roi?: number; roi_low?: number; roi_high?: number;
  max_drawdown?: number; longest_losing_run?: number; win_rate?: number; bankroll?: number; bankroll_gone_on?: string | null;
  bets_for_5_points?: number | null; equity?: { date: string; balance: number }[];
};
export type Backtest = {
  id: number; name: string; created_at: string; fingerprint: string; model_metrics: Metrics;
  strategies: Record<string, Strategy>; warnings: string[]; notice: string;
  config: {
    breed: string; provider: string | null; discipline?: string; stage?: string; final_look?: number | null; takeout: number;
    model_run_id: number; importance?: Record<string, { feature: string; label?: string; share: number }[]>;
    weights?: Record<string, Record<string, number>>; protocol: { final_from: string | null };
  };
};
export type Bet = {
  race_id: number; date: string; horse: string; stake: number; p_model: number | null; decision_odds: number | null;
  settled_odds: number | null; returned: number; payout_source: string;
};
export type MonitorDay = { date: string; races: number; model: number; priced_races: number; model_priced: number | null; early_price: number | null };
export type Account = {
  id: number; name: string; starting_bankroll: number; balance: number; open_stakes: number; settled_staked: number;
  settled_returned: number; roi: number | null; limits: Record<string, number>;
  pending_limits: { kind: string; amount: number; effective_at: string }[]; usage: Record<string, number>;
  cooling_off: { ends_at: string; reason: string; automatic: boolean } | null;
  bets: {
    id: number; race_id: number; track: string; race_number: number | null; post_time: string; horse: string; pool: string;
    stake: number; placed_at: string; odds_at_placement: number | null; odds_kind: string | null; p_model: number | null;
    status: string; returned: number | null; payout_source: string | null;
  }[];
};
export type News = {
  feeds_configured: number;
  items: {
    id: number; url: string; source: string; official_source: boolean; title: string; summary: string | null;
    published_at: string | null; fetched_at: string;
    claims: {
      id: number; category: string; subject: string | null; horse_id: number | null; asserts: boolean;
      verification: "official" | "reported" | "rumor"; evidence: string; conflicts_with: number[] | null;
    }[];
  }[];
};
