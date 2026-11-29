"use client";

import { Fragment, ReactNode } from "react";

/** Small Markdown renderer for the content pipeline's own files (headings, tables, lists, bold).
 *  Only renders text as React nodes; never injects HTML. */
export function Markdown({ text }: { text: string }) {
  const lines = text.replace(/\r/g, "").split("\n");
  const out: ReactNode[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (line.startsWith("|")) {
      const rows: string[][] = [];
      while (i < lines.length && lines[i].startsWith("|")) {
        const cells = lines[i].trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
        if (!cells.every((c) => /^:?-+:?$/.test(c))) rows.push(cells);
        i++;
      }
      const [head, ...body] = rows;
      out.push(
        <div key={`t${i}`} className="overflow-auto my-2 rounded-md border border-line">
          <table className="dt dense">
            <thead><tr>{head.map((c, j) => <th key={j} className={j === 0 ? "l" : ""}>{inline(c)}</th>)}</tr></thead>
            <tbody>{body.map((r, k) => <tr key={k}>{r.map((c, j) => <td key={j} className={j === 0 ? "l" : "num"}>{inline(c)}</td>)}</tr>)}</tbody>
          </table>
        </div>);
      continue;
    }
    if (line.startsWith("- ")) {
      const items: string[] = [];
      while (i < lines.length && lines[i].startsWith("- ")) items.push(lines[i++].slice(2));
      out.push(<ul key={`u${i}`} className="list-disc pl-5 my-2 space-y-0.5">{items.map((t, k) => <li key={k}>{inline(t)}</li>)}</ul>);
      continue;
    }
    const h = /^(#{1,3})\s+(.*)$/.exec(line);
    if (h) {
      const cls = h[1].length === 1 ? "text-[16px] font-semibold mt-1 mb-2" : "text-[14px] font-semibold mt-4 mb-1";
      out.push(<div key={`h${i}`} className={cls}>{inline(h[2])}</div>);
    } else if (line.trim()) {
      out.push(<p key={`p${i}`} className="my-1.5 text-muted">{inline(line)}</p>);
    }
    i++;
  }
  return <div className="text-[13px] leading-relaxed">{out}</div>;
}

function inline(s: string): ReactNode {
  const parts = s.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((p, i) => p.startsWith("**") && p.endsWith("**")
    ? <b key={i} className="text-fg">{p.slice(2, -2)}</b> : <Fragment key={i}>{p}</Fragment>);
}
