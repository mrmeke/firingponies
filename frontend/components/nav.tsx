"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const PAGES = [
  ["/", "Races"], ["/horses", "Horses"], ["/people", "Jockeys and trainers"], ["/market", "Odds"], ["/news", "News"],
  ["/models", "Models"], ["/backtests", "Backtests"], ["/paper", "Paper betting"], ["/data", "Data"],
] as const;

export function Nav() {
  const path = usePathname();
  return (
    <nav className="nav" aria-label="Main">
      {PAGES.map(([href, label]) => {
        const here = href === "/" ? path === "/" || path.startsWith("/races") : path.startsWith(href);
        return (
          <Link key={href} href={href} aria-current={here ? "page" : undefined}>
            {label}
          </Link>
        );
      })}
    </nav>
  );
}
