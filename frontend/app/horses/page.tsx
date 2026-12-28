import type { Metadata } from "next";
import Link from "next/link";
import { Empty, Head, Panel } from "@/components/bits";
import { roman } from "@/lib/hangul";
import { get } from "@/lib/api";
import type { Search } from "@/lib/params";

export const metadata: Metadata = { title: "Horses" };

export default async function Horses({ searchParams }: { searchParams: Search }) {
  const { q } = await searchParams;
  const term = (Array.isArray(q) ? q[0] : q)?.trim().slice(0, 60) ?? "";
  const found = term.length >= 2 ? await get<{ id: number; name: string; starts: number }[]>("/horses", { q: term }) : null;
  return (
    <>
      <Head title="Horses">Past runs, prices and ratings for every horse held.</Head>
      <form className="filters" action="/horses">
        <label className="field">
          Name starts with
          <input type="search" name="q" defaultValue={term} minLength={2} maxLength={60} required style={{ width: 280, maxWidth: "100%" }} />
        </label>
        <button className="btn">Find horse</button>
      </form>
      {found && (
        <Panel title={found.length ? `Names starting with “${term}”` : "No match"}>
          {found.length ? (
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Horse</th>
                    <th className="r">Runs held</th>
                  </tr>
                </thead>
                <tbody>
                  {found.map((h) => (
                    <tr key={h.id}>
                      <td>
                        <Link href={`/horses/${h.id}`}>{h.name}</Link> <span className="small sub">{roman(h.name)}</span>
                      </td>
                      <td className="r">{h.starts}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <Empty>
              <p>No horse held has a name starting with that. Korean names are stored as the racing authority writes them.</p>
            </Empty>
          )}
        </Panel>
      )}
    </>
  );
}
