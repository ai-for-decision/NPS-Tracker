"use client";

import { useEffect, useRef, useState } from "react";

export interface StockHit { instrument_id: number; name: string; isin: string; industry: string | null; category: string; holders: number }

/** Search the companies funds hold (same index as Company holders) and pick one: for shares held directly. */
export function StockPicker({ value, label, onPick, testId }: {
  value: { id: string; name: string } | null; label: string; onPick: (h: StockHit) => void; testId?: string;
}) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<StockHit[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const id = setTimeout(() => {
      fetch(`/api/company/search?q=${encodeURIComponent(q)}&universe=all&limit=10`).then((r) => r.json()).then((h) => { setHits(h); setActive(0); });
    }, 120);
    return () => clearTimeout(id);
  }, [q, open]);
  useEffect(() => {
    const close = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  const pick = (h: StockHit) => { onPick(h); setQ(""); setOpen(false); };
  return (
    <div ref={box} className="relative w-full">
      <input value={open ? q : value?.name ?? ""} onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => { setQ(""); setOpen(true); }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(hits.length - 1, a + 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(0, a - 1)); }
          if (e.key === "Enter" && hits[active]) pick(hits[active]);
          if (e.key === "Escape") setOpen(false);
        }}
        placeholder="Search a company, e.g. Infosys" aria-label={label} className="input w-full" data-testid={testId}
        role="combobox" aria-expanded={open} />
      {open && hits.length > 0 && (
        <ul role="listbox" className="pop absolute z-40 mt-1 w-full max-h-72 overflow-auto p-1">
          {hits.map((h, i) => (
            <li key={h.instrument_id} role="option" aria-selected={i === active} onMouseEnter={() => setActive(i)} onMouseDown={() => pick(h)}
              className={`px-2 py-1.5 rounded cursor-pointer ${i === active ? "bg-accent-soft" : ""}`}>
              <span className="block truncate font-medium">{h.name}</span>
              <span className="block text-[11px] text-muted truncate">{h.isin} · {h.industry ?? h.category}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
