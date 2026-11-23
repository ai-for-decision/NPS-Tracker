"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/", label: "Screener" },
  { href: "/tracker", label: "Holdings tracker" },
  { href: "/moves", label: "Biggest moves" },
  { href: "/analytics", label: "Overlap & metrics" },
];

export function Nav() {
  const path = usePathname();
  return (
    <nav className="flex gap-1 text-sm" aria-label="Main">
      {LINKS.map((l) => {
        const on = l.href === "/" ? path === "/" : path.startsWith(l.href);
        return (
          <Link key={l.href} href={l.href}
            className={`rounded px-2 py-1 ${on ? "bg-accent-soft text-accent" : "text-muted hover:text-fg"}`}
            aria-current={on ? "page" : undefined}>
            {l.label}
          </Link>
        );
      })}
    </nav>
  );
}
