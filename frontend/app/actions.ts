"use server";

import { revalidatePath } from "next/cache";
import { ApiError, post } from "@/lib/api";

export type Outcome = { ok: boolean; message: string } | null;

async function run(work: () => Promise<unknown>, done: string): Promise<Outcome> {
  try {
    await work();
  } catch (e) {
    return { ok: false, message: e instanceof ApiError ? e.message : "Something went wrong. Nothing was saved." };
  }
  revalidatePath("/", "layout");
  return { ok: true, message: done };
}

const text = (f: FormData, k: string) => String(f.get(k) ?? "").trim();
const amount = (f: FormData, k: string) => {
  const v = Number(text(f, k));
  return text(f, k) !== "" && Number.isFinite(v) ? v : Number.NaN;
};
const bad: Outcome = { ok: false, message: "Enter a number." };

export async function openAccount(_: Outcome, f: FormData): Promise<Outcome> {
  const bankroll = amount(f, "bankroll");
  if (Number.isNaN(bankroll)) return bad;
  return run(() => post("/accounts", { name: text(f, "name"), bankroll }), "Paper account opened.");
}

export async function placeBet(_: Outcome, f: FormData): Promise<Outcome> {
  const stake = amount(f, "stake");
  if (Number.isNaN(stake)) return bad;
  const body = { entry_id: Number(text(f, "entry_id")), pool: text(f, "pool") || "win", stake };
  return run(() => post(`/accounts/${Number(text(f, "account_id"))}/bets`, body), "Paper bet recorded.");
}

export async function setLimit(_: Outcome, f: FormData): Promise<Outcome> {
  const value = amount(f, "amount");
  if (Number.isNaN(value)) return bad;
  const path = `/accounts/${Number(text(f, "account_id"))}/limits`;
  return run(() => post(path, { kind: text(f, "kind"), amount: value }), "Saved. Lower limits apply now; higher ones after a wait.");
}

export async function coolOff(_: Outcome, f: FormData): Promise<Outcome> {
  const hours = amount(f, "hours");
  if (Number.isNaN(hours)) return bad;
  return run(() => post(`/accounts/${Number(text(f, "account_id"))}/cooling-off`, { hours }), "Break started. No bets until it ends.");
}

export async function settle(): Promise<Outcome> {
  return run(() => post("/settle"), "Open bets with a public result are settled.");
}
