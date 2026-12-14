/**
 * Sign-in and saved work on the hosted site, through Firebase (Google's free hosted database with Google sign-in).
 * Answers the same /api/me, /api/portfolios, /api/screens and /api/admin/(users|audit) requests as the server on the
 * Mac, in the same shapes, so the pages work unchanged. Who may read or change what is enforced by Firebase itself
 * (deploy/firebase/firestore.rules), not by this code: a visitor can't bypass it by editing the page.
 *
 * Data: users/{uid} (profile, role, on/off), users/{uid}/portfolios|screens/{id}, audit/{id} (admin history).
 * Admins: emails listed in the Firestore document config/admins (set in the Firebase console, never in the repo).
 */
import { initializeApp, type FirebaseApp } from "firebase/app";
import {
  deleteUser, getAuth, GoogleAuthProvider, reauthenticateWithPopup, signInWithPopup, signOut as fbSignOut, type Auth, type User,
} from "firebase/auth";
import {
  collection, deleteDoc, doc, getDoc, getDocs, getFirestore, limit, orderBy, query, serverTimestamp, setDoc, Timestamp,
  updateDoc, where, writeBatch, type Firestore,
} from "firebase/firestore";
import { BASE } from "../base.ts";
import { HttpError } from "./market.ts";

type Role = "member" | "editor" | "admin";
interface Profile { name: string; email: string; picture: string | null; role: Role; disabled: boolean; created_at?: Timestamp; last_login_at?: Timestamp }

let ready: Promise<{ app: FirebaseApp; auth: Auth; db: Firestore } | null> | null = null;

/** Firebase, set up from the site's public config file (firebase-config.json); null if the site has none yet. */
function fb() {
  ready ??= (async () => {
    const r = await fetch(`${BASE}/firebase-config.json`).catch(() => null);
    if (!r?.ok) return null;
    const app = initializeApp(await r.json());
    const auth = getAuth(app);
    await auth.authStateReady();
    return { app, auth, db: getFirestore(app) };
  })();
  return ready;
}

const iso = (t: unknown) => (t instanceof Timestamp ? t.toDate().toISOString().replace("T", " ").slice(0, 19) : t ? String(t) : null);
const RANK: Record<Role, number> = { member: 0, editor: 1, admin: 2 };

async function profile(db: Firestore, u: User): Promise<Profile | null> {
  const s = await getDoc(doc(db, "users", u.uid));
  return s.exists() ? (s.data() as Profile) : null;
}

/** After Google sign-in: make or refresh your profile; take the admin role if your email is on the admin list. */
async function ensureProfile(db: Firestore, u: User) {
  const ref = doc(db, "users", u.uid);
  const p = await profile(db, u);
  const fields = { name: u.displayName || u.email || "Someone", picture: u.photoURL ?? null, last_login_at: serverTimestamp() };
  if (!p) await setDoc(ref, { ...fields, email: u.email, role: "member", disabled: false, created_at: serverTimestamp() });
  else if (!p.disabled) await updateDoc(ref, fields);
  if (p?.disabled) return;
  if (p?.role !== "admin") await updateDoc(ref, { role: "admin" }).catch(() => {});  // allowed only for listed admins
}

/** Opens Google's sign-in window; reloads the page once signed in. */
export async function signIn() {
  const f = await fb();
  if (!f) { alert("Sign-in isn't set up on this site yet."); return; }
  const cred = await signInWithPopup(f.auth, new GoogleAuthProvider()).catch((e) => {
    if (e?.code !== "auth/popup-closed-by-user" && e?.code !== "auth/cancelled-popup-request") alert(`Sign-in didn't work: ${e?.message ?? e}`);
    return null;
  });
  if (!cred) return;
  await ensureProfile(f.db, cred.user);
  window.location.reload();
}

export async function signOut() {
  const f = await fb();
  if (f) await fbSignOut(f.auth);
}

// ------------------------------------------------------------------ the /api requests
async function viewer() {
  const f = await fb();
  const u = f?.auth.currentUser ?? null;
  const p = f && u ? await profile(f.db, u) : null;
  return { f, u, p: p && !p.disabled ? p : null };
}

async function signedIn() {
  const v = await viewer();
  if (!v.f || !v.u || !v.p) throw new HttpError(401, "Sign in with Google to save.");
  return v as { f: NonNullable<typeof v.f>; u: User; p: Profile };
}

async function atLeast(role: Role) {
  const v = await signedIn();
  if (RANK[v.p.role] < RANK[role]) throw new HttpError(403, "Not allowed.");
  return v;
}

const mine = (v: { f: { db: Firestore }; u: User }, kind: string) => collection(v.f.db, "users", v.u.uid, kind);
/** Same name = same saved item (the server's rule): the document id comes from the name (and page). */
const idFor = (...parts: string[]) => Array.from(new TextEncoder().encode(parts.join("\u0000")), (b) => b.toString(16).padStart(2, "0")).join("").slice(0, 300);
const body = (init?: RequestInit) => { try { return JSON.parse(String(init?.body ?? "{}")); } catch { return {}; } };

async function normaliseItems(items: unknown) {
  // the X-ray's own rules (nps/assets.py), so a saved portfolio always opens in the X-ray
  const { normaliseForSave } = await import("./xray.ts");
  return normaliseForSave(items);
}

async function audit(v: { f: { db: Firestore }; u: User; p: Profile }, action: string, targetId: string, before: unknown, after: unknown) {
  return { ref: doc(collection(v.f.db, "audit")), data: { at: serverTimestamp(), actor_uid: v.u.uid, actor_name: v.p.name, actor_email: v.p.email,
    action, target_type: "user", target_id: targetId, before, after, note: null, undone_at: null, undone_by: null } };
}

export async function handle(path: string, q: URLSearchParams, init?: RequestInit): Promise<unknown> {
  const method = (init?.method ?? "GET").toUpperCase();
  const seg = path.split("/").filter(Boolean);  // ["api", ...]

  if (path === "/auth/logout") { await signOut(); return { ok: true }; }
  if (path === "/api/me" && method === "GET") {
    const v = await viewer();
    return { mode: "google", signed_in: !!v.p, user: v.p && v.u ? { id: v.u.uid, name: v.p.name, email: v.p.email, role: v.p.role, picture: v.p.picture } : null };
  }
  if (path === "/api/me/export") {
    const v = await signedIn();
    const [ps, ss] = await Promise.all([getDocs(mine(v, "portfolios")), getDocs(mine(v, "screens"))]);
    return { account: { name: v.p.name, email: v.p.email, role: v.p.role, created_at: iso(v.p.created_at), last_login_at: iso(v.p.last_login_at) },
             portfolios: ps.docs.map((d) => ({ name: d.data().name, items: d.data().items })),
             screens: ss.docs.map((d) => ({ page: d.data().page, name: d.data().name, rule: d.data().rule })) };
  }
  if (path === "/api/me" && method === "DELETE") {
    if (body(init).confirm !== "DELETE") throw new HttpError(400, 'Type DELETE to confirm.');
    const v = await signedIn();
    for (const kind of ["portfolios", "screens", "watchlists"]) for (const d of (await getDocs(mine(v, kind))).docs) await deleteDoc(d.ref);
    await deleteDoc(doc(v.f.db, "users", v.u.uid));
    await deleteUser(v.u).catch(async (e) => {
      if (e?.code !== "auth/requires-recent-login") throw e;
      await reauthenticateWithPopup(v.u, new GoogleAuthProvider());
      await deleteUser(v.u);
    });
    return { deleted: true };
  }

  // saved portfolios (X-ray) and saved screens (screener / tracker rules)
  if (seg[1] === "portfolios" || seg[1] === "screens") {
    const kind = seg[1];
    if (method === "GET") {
      const v = await viewer();
      if (!v.p || !v.u || !v.f) return [];
      const qs = kind === "screens" ? query(mine({ f: v.f, u: v.u }, kind), where("page", "==", q.get("page") ?? "screener")) : mine({ f: v.f, u: v.u }, kind);
      const docs = (await getDocs(qs)).docs.map((d) => ({ id: d.id, ...d.data() } as any)).sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
      return kind === "portfolios" ? docs.map((d) => ({ id: d.id, name: d.name, items: d.items })) : docs.map((d) => ({ id: d.id, name: d.name, rule: d.rule }));
    }
    const v = await signedIn();
    if (method === "DELETE" && seg[2]) {
      const ref = doc(mine(v, kind), seg[2]);
      if (!(await getDoc(ref)).exists()) throw new HttpError(404, "Not Found");
      await deleteDoc(ref);
      return { deleted: seg[2] };
    }
    if (method === "POST") {
      const b = body(init);
      const name = String(b.name ?? "").trim().slice(0, 100);
      if (kind === "portfolios") {
        const items = await normaliseItems(b.items);
        if (!name) throw new HttpError(400, "name and at least one item are required");
        const id = idFor(name);
        await setDoc(doc(mine(v, kind), id), { name, items, updated_at: serverTimestamp() });
        return { id };
      }
      const page = String(b.page || "screener").slice(0, 40);
      if (!name || !b.rule || typeof b.rule !== "object" || Array.isArray(b.rule) || JSON.stringify(b.rule).length > 20_000)
        throw new HttpError(400, "name and rule are required");
      const id = idFor(page, name);
      await setDoc(doc(mine(v, kind), id), { name, page, rule: b.rule, updated_at: serverTimestamp() });
      return { id };
    }
  }

  // admin: people, roles, on/off switch, change history with undo
  if (seg[1] === "admin" && (seg[2] === "users" || seg[2] === "audit")) {
    const v = await atLeast("admin");
    const db = v.f.db;
    if (seg[2] === "users" && method === "GET") {
      const docs = (await getDocs(collection(db, "users"))).docs;
      return docs.map((d) => {
        const p = d.data() as Profile;
        return { id: d.id, name: p.name, email: p.email, role: p.role, disabled: !!p.disabled, created_at: iso(p.created_at),
                 last_login_at: iso(p.last_login_at), portfolios: null, screens: null };
      }).sort((a, b) => String(a.created_at ?? "").localeCompare(String(b.created_at ?? "")));
    }
    if (seg[2] === "users" && method === "POST" && seg[3] && (seg[4] === "role" || seg[4] === "disabled")) {
      const uid = seg[3];
      if (uid === v.u.uid) throw new HttpError(400, "You can't change your own account here.");
      const ref = doc(db, "users", uid);
      const cur = await getDoc(ref);
      if (!cur.exists()) throw new HttpError(404, "No such person.");
      const b = body(init);
      const field = seg[4] === "role" ? "role" : "disabled";
      const value = field === "role" ? String(b.role) : !!b.disabled;
      if (field === "role" && !(value as string in RANK)) throw new HttpError(400, "role must be one of member, editor, admin");
      const a = await audit(v, field === "role" ? "user.role" : "user.disable", uid, { [field]: cur.data()[field] }, { [field]: value });
      const batch = writeBatch(db);
      batch.update(ref, { [field]: value });
      batch.set(a.ref, a.data);
      await batch.commit();
      return { ok: true };
    }
    if (seg[2] === "audit" && method === "GET") {
      const rows = (await getDocs(query(collection(db, "audit"), orderBy("at", "desc"), limit(200)))).docs;
      return rows.map((d) => {
        const x = d.data();
        return { id: d.id, at: iso(x.at), actor: x.actor_name ?? "(deleted account)", actor_email: x.actor_email, action: x.action,
                 target_type: x.target_type, target_id: x.target_id, before: x.before, after: x.after, note: x.note,
                 undone_at: iso(x.undone_at), can_undo: ["user.role", "user.disable"].includes(x.action) && !x.undone_at };
      });
    }
    if (seg[2] === "audit" && method === "POST" && seg[3] && seg[4] === "undo") {
      const ref = doc(db, "audit", seg[3]);
      const s = await getDoc(ref);
      if (!s.exists()) throw new HttpError(404, "Not Found");
      const x = s.data();
      if (x.undone_at || !["user.role", "user.disable"].includes(x.action)) throw new HttpError(400, "This change can't be undone.");
      const target = doc(db, "users", x.target_id);
      const a = await audit(v, "undo", x.target_id, x.after, x.before);
      const batch = writeBatch(db);
      batch.update(target, x.before);
      batch.update(ref, { undone_at: serverTimestamp(), undone_by: v.u.uid });
      batch.set(a.ref, { ...a.data, note: `undid ${x.action}` });
      await batch.commit();
      return { ok: true };
    }
  }
  if (seg[1] === "admin") throw new HttpError(404, "That part of Admin works only in the app on the Mac.");
  throw new HttpError(404, "Not available on the online site");
}
