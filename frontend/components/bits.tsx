import type { ReactNode } from "react";
import { roman } from "@/lib/hangul";

export function Panel({ title, aside, children, id }: { title?: ReactNode; aside?: ReactNode; children: ReactNode; id?: string }) {
  return (
    <section className="panel" id={id}>
      {title && (
        <div className="panel-head">
          <h2>{title}</h2>
          {aside}
        </div>
      )}
      {children}
    </section>
  );
}

export function Notice({ text }: { text: string }) {
  return (
    <p className="notice" role="note" style={{ maxWidth: "none" }}>
      {text}
    </p>
  );
}

export function Head({ title, children }: { title: ReactNode; children?: ReactNode }) {
  return (
    <header className="head">
      <h1>{title}</h1>
      {children && <p className="sub">{children}</p>}
    </header>
  );
}

/** A name, with a plain reading after it when it is in Korean script. */
export function Name({ children }: { children: string | null | undefined }) {
  const reading = roman(children);
  return reading ? <>{children} <span className="small sub nowrap">{reading}</span></> : <>{children}</>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}

export function Tag({ tone, children }: { tone?: "good" | "warn" | "bad"; children: ReactNode }) {
  return <span className={`tag ${tone ?? ""}`}>{children}</span>;
}

// North American saddlecloths have standard colours. Other countries use different ones, so theirs stay plain.
const CLOTHS: Record<number, [string, string]> = {
  1: ["#c8102e", "#fff"], 2: ["#fff", "#111"], 3: ["#0047a0", "#fff"], 4: ["#ffd100", "#111"], 5: ["#00713d", "#fff"],
  6: ["#111", "#ffd100"], 7: ["#ff7900", "#111"], 8: ["#f5a3c0", "#111"], 9: ["#4fc3d9", "#111"], 10: ["#5b2c83", "#fff"],
  11: ["#8d9093", "#111"], 12: ["#9fd338", "#111"],
};

export function Cloth({ number, country }: { number: string | null; country: string | null }) {
  if (!number) return <span className="muted">–</span>;
  const c = country === "USA" || country === "CAN" ? CLOTHS[Number.parseInt(number, 10)] : undefined;
  return (
    <span className="cloth" style={c && { background: c[0], color: c[1] }}>
      {number}
    </span>
  );
}
