"use client";

import { useState } from "react";
import Link from "next/link";
import { useApp } from "@/components/AppShell";
import { Card, PageHeader } from "@/components/ui";
import { signInHref, signOut } from "@/lib/me";

export default function AccountPage() {
  const { me } = useApp();
  const [confirm, setConfirm] = useState("");
  const [err, setErr] = useState<string | null>(null);
  if (!me) return null;
  if (me.mode === "local") return <div className="card p-6 max-w-lg">This copy runs on your own computer: there are no accounts, and everything stays in its local database.</div>;
  if (!me.user) return <div className="card p-6 max-w-lg">Please <a className="text-accent underline" href={signInHref("/account")}>sign in</a> to see your data.</div>;
  const del = async () => {
    setErr(null);
    const r = await fetch("/api/me", { method: "DELETE", headers: { "content-type": "application/json" }, body: JSON.stringify({ confirm }) });
    if (!r.ok) { setErr((await r.json()).detail ?? "Could not delete"); return; }
    window.location.href = "/";
  };
  return (
    <div className="max-w-2xl space-y-4">
      <PageHeader title="Your data" subtitle={<>Signed in as {me.user.name} ({me.user.email}). <Link className="underline" href="/privacy">How your data is used</Link></>} />
      <Card title="Download everything you saved">
        <p className="text-[13px] text-muted">Your portfolios, saved screens, watchlists and alerts, as one file.</p>
        <a className="btn mt-3" href="/api/me/export" download>Download my data</a>
      </Card>
      <Card title="Delete your account">
        <p className="text-[13px] text-muted">Deletes your account and everything you saved, straight away. This can&apos;t be undone. You can sign in again later as a new member.</p>
        <div className="flex gap-2 mt-3">
          <input className="input w-48" aria-label="Type DELETE to confirm" placeholder="Type DELETE" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
          <button className="btn text-neg disabled:opacity-50" disabled={confirm !== "DELETE"} onClick={del} data-testid="delete-account">Delete my account</button>
        </div>
        {err && <div className="text-neg text-[13px] mt-2">{err}</div>}
      </Card>
      <button className="btn" onClick={signOut}>Sign out</button>
    </div>
  );
}
