"use client";

import { type ReactNode, useActionState } from "react";
import type { Outcome } from "@/app/actions";

export function ActionForm({ action, button, children }: {
  action: (state: Outcome, data: FormData) => Promise<Outcome>;
  button: string;
  children?: ReactNode;
}) {
  const [state, submit, busy] = useActionState(action, null);
  return (
    <form action={submit} style={{ display: "grid", gap: 8 }}>
      <div className="form-row">
        {children}
        <button className="btn" disabled={busy}>
          {busy ? "Saving" : button}
        </button>
      </div>
      <p role="status" className={`small ${state ? (state.ok ? "good-t" : "bad-t") : ""}`}>
        {state?.message}
      </p>
    </form>
  );
}
