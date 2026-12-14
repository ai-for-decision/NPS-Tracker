/** Who is using the site: "local" (the operator's own computer, no sign-in) or "google" (hosted). */
export type Role = "member" | "editor" | "admin";
export interface User { id: number; name: string; email: string | null; role: Role; picture: string | null }
export interface Me { mode: "local" | "google"; signed_in: boolean; user: User | null }

const RANK: Record<Role, number> = { member: 0, editor: 1, admin: 2 };
export const atLeast = (me: Me | null, role: Role) => !!me?.user && RANK[me.user.role] >= RANK[role];
import { HOSTED, withBase } from "./base";

export const signInHref = (next: string) => `/auth/login?next=${encodeURIComponent(next)}`;

/** Sign in with Google: on the Mac's server a page visit; on the hosted site Google's sign-in window (Firebase). */
export async function signIn(next: string) {
  if (!HOSTED) { window.location.href = signInHref(next); return; }
  const { signIn: popup } = await import("./hosted/account");
  await popup();
}

export async function signOut() {
  await fetch("/auth/logout", { method: "POST" });
  window.location.href = withBase("/");
}
