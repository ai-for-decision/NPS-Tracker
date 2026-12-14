"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useApp } from "@/components/AppShell";
import { Card, Empty, ErrorBox, PageHeader, Segmented } from "@/components/ui";
import { atLeast, type Role } from "@/lib/me";
import { HOSTED } from "@/lib/base";
import { SignInLink } from "@/components/SignIn";

interface Run { id: number; job: string; status: string; started_at: string; finished_at: string | null; summary: Record<string, unknown> }
interface Status { runs: Run[]; open_quarantine: number; people: number; sessions: number; data_version: string; mode: string;
  cache: { entries: number; bytes: number; hits: number; misses: number; not_modified: number } | null }
interface Person { id: number; name: string; email: string; role: Role; disabled: boolean; created_at: string; last_login_at: string | null; portfolios: number; screens: number }
interface Held { id: number; source: string; reason: string; created_at: string; resolved_at: string | null; file: { url: string; bytes: number; sha256: string } | null }
interface Change { id: number; at: string; actor: string; actor_email: string | null; action: string; target_type: string; target_id: string;
  before: Record<string, unknown> | null; after: Record<string, unknown> | null; note: string | null; undone_at: string | null; can_undo: boolean }

type Tab = "status" | "data" | "files" | "upload" | "people" | "history";

async function call<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init);
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.detail ?? `HTTP ${r.status}`);
  return body as T;
}
const post = (url: string, body: unknown) => call(url, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
const when = (s: string | null) => (s ? new Date(s.replace(" ", "T") + (s.includes("+") || s.endsWith("Z") ? "" : "Z")).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "—");

function AdminInner() {
  const { me } = useApp();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const tab = (params.get("tab") as Tab) || (HOSTED ? "data" : "status");
  const setTab = (t: Tab) => router.replace(`${pathname}?tab=${t}`);
  if (!me) return null;
  if (!atLeast(me, "editor")) {
    return <div className="card p-6 max-w-lg">{me.signed_in ? "This page is for editors and admins." : <>Please <SignInLink next="/admin" className="text-accent underline">sign in</SignInLink> first.</>}</div>;
  }
  const isAdmin = atLeast(me, "admin");
  // online, data updates run on GitHub's servers: the Data updates tab starts them and shows how they went
  const tabs: { value: Tab; label: string }[] = [
    ...(HOSTED ? [{ value: "data" as Tab, label: "Data updates" }, { value: "files" as Tab, label: "Held-back files" }]
      : [{ value: "status" as Tab, label: "Status" }, { value: "files" as Tab, label: "Held-back files" }, { value: "upload" as Tab, label: "Upload files" }]),
    ...(isAdmin ? [{ value: "people" as Tab, label: "People" }, { value: "history" as Tab, label: "Change history" }] : []),
  ];
  return (
    <div>
      <PageHeader title="Admin" subtitle="Data runs, held-back files, uploads, people and every change, with undo">
        <Segmented label="Section" value={tab} onChange={setTab} options={tabs} />
      </PageHeader>
      {tab === "status" && !HOSTED && <StatusTab />}
      {tab === "data" && HOSTED && <DataUpdatesTab />}
      {tab === "files" && <FilesTab />}
      {tab === "upload" && !HOSTED && <UploadTab />}
      {tab === "people" && isAdmin && <PeopleTab myId={me.user!.id} />}
      {tab === "history" && isAdmin && <HistoryTab />}
    </div>
  );
}

function useLoad<T>(url: string): [T | null, string | null, () => void] {
  const [d, setD] = useState<T | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(() => { setErr(null); call<T>(url).then(setD).catch((e) => setErr(String(e.message))); }, [url]);
  useEffect(load, [load]);
  return [d, err, load];
}

function StatusTab() {
  const [s, err, load] = useLoad<Status>("/api/admin/status");
  if (err) return <ErrorBox error={err} onRetry={load} />;
  if (!s) return null;
  const c = s.cache;
  return (
    <div className="grid lg:grid-cols-[minmax(0,1fr)_18rem] gap-4 items-start">
      <Card title="Recent runs" pad={false}>
        <table className="dt" data-testid="runs">
          <thead><tr><th className="l">Job</th><th className="l">Started</th><th className="l">Result</th><th className="l">Details</th></tr></thead>
          <tbody>{s.runs.map((r) => (
            <tr key={r.id}><td className="l">{r.job}</td><td className="l whitespace-nowrap">{when(r.started_at)}</td>
              <td className={`l ${r.status === "ok" ? "text-pos" : r.status === "failed" ? "text-neg" : "text-warn"}`}>{r.status}</td>
              <td className="l text-[12px] text-muted max-w-[32rem] truncate" title={JSON.stringify(r.summary)}>{Object.entries(r.summary).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.length : String(v)}`).join(" · ")}</td></tr>))}</tbody>
        </table>
      </Card>
      <Card title="Right now">
        <dl className="text-[13px] grid grid-cols-[1fr_auto] gap-y-1">
          <dt className="text-muted">Held-back files</dt><dd className="num">{s.open_quarantine}</dd>
          <dt className="text-muted">People with accounts</dt><dd className="num">{s.people}</dd>
          <dt className="text-muted">Signed-in sessions</dt><dd className="num">{s.sessions}</dd>
          {c && <><dt className="text-muted">Answers kept in memory</dt><dd className="num">{c.entries} · {(c.bytes / 1048576).toFixed(1)} MB</dd>
            <dt className="text-muted">Served from memory</dt><dd className="num">{c.hits + c.not_modified} of {c.hits + c.not_modified + c.misses}</dd></>}
          <dt className="text-muted">Mode</dt><dd>{s.mode === "google" ? "hosted, Google sign-in" : "this computer only"}</dd>
        </dl>
      </Card>
    </div>
  );
}

const REPO = process.env.NEXT_PUBLIC_REPO || "ai-for-decision/NPS-Tracker";
interface GhRun { created_at: string; status: string; conclusion: string | null; event: string; html_url: string }
interface Pending { houses: { amc: string; page: string; why: string; waiting: number }[] }

/** Online: data updates run on GitHub's servers every night at 22:00 IST; these buttons open the GitHub pages that
 *  start one, take an uploaded file, or rebuild the site (a site with no server can't hold the key to do it itself). */
function DataUpdatesTab() {
  const { dataAsOf } = useApp();
  const [runs] = useLoad<GhRun[]>("/api/admin/refresh-runs");
  const [s] = useLoad<Status>("/api/admin/status");
  const [pending] = useLoad<Pending>("/api/mf/pending");
  const gh = (path: string) => `https://github.com/${REPO}/${path}`;
  const actions = [
    { title: "Update data now", href: gh("actions/workflows/refresh-data.yml"), body: "Runs the nightly update straight away (about 20–40 minutes, then the website rebuilds itself). On the page that opens, press “Run workflow”, then the green “Run workflow”." },
    { title: "Upload a fund house's file", href: gh("upload/main/inbox"), body: "For fund houses that block automatic downloads. Drag the spreadsheet in, exactly as published, and press “Commit changes”. The next update checks and loads it." },
    { title: "Rebuild the website", href: gh("actions/workflows/site.yml"), body: "Only needed if a rebuild failed. Press “Run workflow”, then the green “Run workflow”." },
  ];
  const result = (r: GhRun) => r.status !== "completed" ? "running" : r.conclusion === "success" ? "ok" : r.conclusion ?? "—";
  const waiting = (pending?.houses ?? []).filter((h) => h.waiting > 0);
  return (
    <div className="space-y-4">
      <Card title="Update the data">
        <p className="text-[13px] text-muted mb-3">Data as of <b className="text-fg">{dataAsOf ?? "—"}</b>. The data updates itself every night at 22:00 IST on GitHub&apos;s servers; nothing needs a computer to be on. These buttons open GitHub: you need to be signed in to GitHub with access to this project.</p>
        <div className="grid md:grid-cols-3 gap-3">{actions.map((a) => (
          <a key={a.title} href={a.href} target="_blank" rel="noreferrer" className="card p-3 hover:border-accent block" data-testid="gh-action">
            <div className="font-medium text-accent">{a.title} ↗</div><div className="text-[12px] text-muted mt-1">{a.body}</div></a>))}</div>
      </Card>
      <div className="grid lg:grid-cols-2 gap-4 items-start">
        <Card title="Last data updates" pad={false}>
          <table className="dt" data-testid="gh-runs"><thead><tr><th className="l">Started</th><th className="l">How</th><th className="l">Result</th><th /></tr></thead>
            <tbody>{(runs ?? []).map((r) => (
              <tr key={r.html_url}><td className="l whitespace-nowrap">{when(r.created_at)}</td><td className="l">{r.event === "schedule" ? "nightly" : r.event === "workflow_dispatch" ? "by hand" : r.event}</td>
                <td className={`l ${result(r) === "ok" ? "text-pos" : result(r) === "running" ? "text-warn" : "text-neg"}`}>{result(r)}</td>
                <td className="l"><a className="text-accent" href={r.html_url} target="_blank" rel="noreferrer">details ↗</a></td></tr>))}</tbody></table>
          {runs && runs.length === 0 && <Empty>No updates have run on GitHub yet.</Empty>}
        </Card>
        <Card title="Files to upload this month" pad={false}>
          <div className="px-4 py-2 text-[13px] text-muted border-b border-line">Fund houses whose files can&apos;t be downloaded automatically and still have funds waiting.</div>
          <table className="dt"><tbody>{waiting.map((h) => (
            <tr key={h.amc}><td className="l"><a className="text-accent" href={h.page} target="_blank" rel="noreferrer">{h.amc} ↗</a><div className="text-[12px] text-muted">{h.why}</div></td>
              <td className="num whitespace-nowrap">{h.waiting} waiting</td></tr>))}</tbody></table>
          {pending && waiting.length === 0 && <Empty>Nothing waiting.</Empty>}
        </Card>
      </div>
      {s && <Card title="What the last update did" pad={false}>
        <table className="dt"><thead><tr><th className="l">Job</th><th className="l">Started</th><th className="l">Result</th><th className="l">Details</th></tr></thead>
          <tbody>{s.runs.map((r) => (
            <tr key={r.id}><td className="l">{r.job}</td><td className="l whitespace-nowrap">{when(r.started_at)}</td>
              <td className={`l ${r.status === "ok" ? "text-pos" : r.status === "failed" ? "text-neg" : "text-warn"}`}>{r.status}</td>
              <td className="l text-[12px] text-muted max-w-[32rem] truncate" title={JSON.stringify(r.summary)}>{Object.entries(r.summary).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.length : String(v)}`).join(" · ")}</td></tr>))}</tbody></table>
        <div className="px-4 py-2 text-[12px] text-muted">{s.open_quarantine} file(s) held back: see the Held-back files tab.</div>
      </Card>}
    </div>
  );
}

function FilesTab() {
  const [rows, err, load] = useLoad<Held[]>("/api/admin/quarantine");
  const [note, setNote] = useState<Record<number, string>>({});
  const [msg, setMsg] = useState<string | null>(null);
  if (err) return <ErrorBox error={err} onRetry={load} />;
  if (!rows) return null;
  const open = rows.filter((r) => !r.resolved_at);
  const resolve = async (r: Held) => {
    try { await post(`/api/admin/quarantine/${r.id}/resolve`, { note: note[r.id] ?? "" }); setMsg(`Closed #${r.id}. You can undo it in Change history.`); load(); }
    catch (e) { setMsg(String((e as Error).message)); }
  };
  return (
    <Card title={`Held back: ${open.length} open`} pad={false}>
      <div className="px-4 py-2 text-[13px] text-muted border-b border-line">{HOSTED && <>As of the last data update. </>}A file is held back when it fails a check (empty file, changed layout, weights that don&apos;t add up). Closing one only records that someone looked at it and why; it never loads the file. To load data, fix the cause or upload the right file.</div>
      {msg && <div className="px-4 py-2 text-[13px] border-b border-line" role="status">{msg}</div>}
      <table className="dt" data-testid="held-files">
        <thead><tr><th className="l">Source</th><th className="l">Why</th><th className="l">Since</th><th className="l">{HOSTED ? "Next step" : "Close with a reason"}</th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.id} className={r.resolved_at ? "opacity-50" : ""}>
            <td className="l whitespace-nowrap">{r.source}{r.file && <div className="text-[11px] text-muted truncate max-w-[14rem]" title={r.file.url}>{r.file.url}</div>}</td>
            <td className="l text-[13px] max-w-[30rem]">{r.reason}</td>
            <td className="l whitespace-nowrap text-[12px]">{when(r.created_at)}</td>
            <td className="l">{r.resolved_at ? <span className="text-[12px] text-muted">closed {when(r.resolved_at)}</span> : HOSTED ? (
              <span className="text-[12px] text-muted">Checked again in every nightly update; upload a corrected file if the fund house fixed it.</span>) : (
              <div className="flex gap-2"><input className="input w-56" placeholder="e.g. site sent an empty file" aria-label={`Reason for #${r.id}`}
                value={note[r.id] ?? ""} onChange={(e) => setNote({ ...note, [r.id]: e.target.value })} />
                <button className="btn" disabled={!(note[r.id] ?? "").trim()} onClick={() => resolve(r)}>Close</button></div>)}</td>
          </tr>))}</tbody>
      </table>
      {rows.length === 0 && <Empty>Nothing held back.</Empty>}
    </Card>
  );
}

function UploadTab() {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const upload = async (f: File) => {
    setBusy(true); setErr(null); setResult(null);
    try { setResult(await call(`/api/admin/inbox?filename=${encodeURIComponent(f.name)}`, { method: "PUT", body: f })); }
    catch (e) { setErr(String((e as Error).message)); }
    finally { setBusy(false); }
  };
  const list = (v: unknown) => (Array.isArray(v) && v.length ? v.join("; ") : "none");
  return (
    <Card title="Upload a monthly portfolio file">
      <p className="text-[13px] text-muted max-w-2xl">For fund houses that don&apos;t allow automatic downloads (Axis, Kotak, Canara Robeco, ICICI Prudential, Bandhan…): download the monthly portfolio file from their website and upload it here. It goes through the same checks as every other file. The fund is identified from inside the file, not its name.</p>
      <label className="btn btn-primary mt-3 cursor-pointer">{busy ? "Checking and loading…" : "Choose a spreadsheet"}
        <input type="file" accept=".xls,.xlsx,.xlsm,.xlsb" className="sr-only" disabled={busy} data-testid="upload-input"
          onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} /></label>
      {err && <div className="text-neg text-[13px] mt-3">{err}</div>}
      {result && (
        <div className="text-[13px] mt-3 space-y-1" role="status">
          <div><b>{String(result.file)}</b>: {String(result.status)}</div>
          <div>Loaded: {list(result.loaded)}</div>
          <div>Already loaded: {list(result.already_loaded)}</div>
          <div className={Array.isArray(result.errors) && result.errors.length ? "text-neg" : ""}>Needs attention: {list(result.errors)}</div>
        </div>
      )}
    </Card>
  );
}

function PeopleTab({ myId }: { myId: number }) {
  const [rows, err, load] = useLoad<Person[]>("/api/admin/users");
  const [msg, setMsg] = useState<string | null>(null);
  if (err) return <ErrorBox error={err} onRetry={load} />;
  if (!rows) return null;
  const act = async (url: string, body: unknown, done: string) => {
    try { await post(url, body); setMsg(done); load(); } catch (e) { setMsg(String((e as Error).message)); }
  };
  return (
    <Card title={`${rows.length} ${rows.length === 1 ? "person" : "people"}`} pad={false}>
      <div className="px-4 py-2 text-[13px] text-muted border-b border-line">Members save their own portfolios. Editors can also close held-back files and upload files. Admins can do everything. Emails listed in the server&apos;s admin setting are always admin.</div>
      {msg && <div className="px-4 py-2 text-[13px] border-b border-line" role="status">{msg}</div>}
      <table className="dt" data-testid="people">
        <thead><tr><th className="l">Name</th><th className="l">Joined</th><th className="l">Last sign-in</th><th>Saved</th><th className="l">Role</th><th className="l">Account</th></tr></thead>
        <tbody>{rows.map((p) => (
          <tr key={p.id} className={p.disabled ? "opacity-50" : ""}>
            <td className="l"><div className="font-medium">{p.name}</div><div className="text-[11px] text-muted">{p.email}</div></td>
            <td className="l text-[12px] whitespace-nowrap">{when(p.created_at)}</td>
            <td className="l text-[12px] whitespace-nowrap">{when(p.last_login_at)}</td>
            <td className="num">{p.portfolios + p.screens}</td>
            <td className="l">{p.id === myId ? p.role : (
              <select className="input" aria-label={`Role of ${p.name}`} value={p.role}
                onChange={(e) => act(`/api/admin/users/${p.id}/role`, { role: e.target.value }, `${p.name} is now ${e.target.value}.`)}>
                {(["member", "editor", "admin"] as Role[]).map((r) => <option key={r}>{r}</option>)}</select>)}</td>
            <td className="l">{p.id !== myId && <button className="btn" onClick={() => act(`/api/admin/users/${p.id}/disabled`, { disabled: !p.disabled }, `${p.name} ${p.disabled ? "switched back on" : "switched off and signed out"}.`)}>{p.disabled ? "Switch on" : "Switch off"}</button>}</td>
          </tr>))}</tbody>
      </table>
      {rows.length === 0 && <Empty>No one has signed in yet.</Empty>}
    </Card>
  );
}

const ACTION: Record<string, string> = { "user.role": "Changed role", "user.disable": "Switched account", "quarantine.resolve": "Closed held-back file", "inbox.upload": "Uploaded file", undo: "Undid a change" };

function HistoryTab() {
  const [rows, err, load] = useLoad<Change[]>("/api/admin/audit");
  const [msg, setMsg] = useState<string | null>(null);
  if (err) return <ErrorBox error={err} onRetry={load} />;
  if (!rows) return null;
  const fmt = (o: Record<string, unknown> | null) => (o ? Object.entries(o).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") || "none" : String(v)}`).join(" · ") : "");
  return (
    <Card title="Every change, newest first" pad={false}>
      {msg && <div className="px-4 py-2 text-[13px] border-b border-line" role="status">{msg}</div>}
      <table className="dt" data-testid="history">
        <thead><tr><th className="l">When</th><th className="l">Who</th><th className="l">What</th><th className="l">Before → after</th><th className="l">Why</th><th /></tr></thead>
        <tbody>{rows.map((c) => (
          <tr key={c.id} className={c.undone_at ? "opacity-50" : ""}>
            <td className="l text-[12px] whitespace-nowrap">{when(c.at)}</td>
            <td className="l text-[13px]">{c.actor}</td>
            <td className="l text-[13px]">{ACTION[c.action] ?? c.action} <span className="text-muted">{c.target_type} {c.target_id}</span></td>
            <td className="l text-[12px] max-w-[24rem]">{fmt(c.before)}{c.before && c.after ? " → " : ""}{fmt(c.after)}</td>
            <td className="l text-[12px] text-muted max-w-[16rem]">{c.note}</td>
            <td className="l">{c.undone_at ? <span className="text-[12px] text-muted">undone</span> : c.can_undo &&
              <button className="btn" onClick={async () => { try { await post(`/api/admin/audit/${c.id}/undo`, {}); setMsg("Undone."); load(); } catch (e) { setMsg(String((e as Error).message)); } }}>Undo</button>}</td>
          </tr>))}</tbody>
      </table>
      {rows.length === 0 && <Empty>No changes yet.</Empty>}
    </Card>
  );
}

export default function AdminPage() {
  return <Suspense><AdminInner /></Suspense>;
}
