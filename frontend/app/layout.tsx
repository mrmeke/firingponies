import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import "@fontsource-variable/archivo/standard.css";
import "./globals.css";
import { Nav } from "@/components/nav";
import { get } from "@/lib/api";
import { moment } from "@/lib/format";
import type { Meta } from "@/lib/types";

export const dynamic = "force-dynamic";
export const metadata: Metadata = {
  title: { default: "Firing Ponies", template: "%s · Firing Ponies" },
  description: "Horse racing research. Paper betting only.",
};

export default async function Layout({ children }: { children: ReactNode }) {
  const meta = await get<Meta>("/meta").catch(() => null);
  return (
    <html lang="en">
      <body>
        {meta?.replay && (
          <div className="replay">
            Replaying the past. The clock reads {moment(meta.now)}, and later results are hidden.
          </div>
        )}
        <header className="masthead">
          <div className="masthead-in">
            <Link href="/" className="brand">
              Firing Ponies
            </Link>
            <Nav />
          </div>
        </header>
        <main className="page">{children}</main>
        <footer className="foot">Research and paper betting only. This platform cannot place a real bet.</footer>
      </body>
    </html>
  );
}
