/**
 * On the hosted copy (no server) this answers the pages' `/api/...` requests in the browser: market data from the
 * ready-made files, X-ray computed here, saved work and sign-in through Firebase. Pages call fetch("/api/...")
 * exactly as they do against `nps serve`, so they need no changes. Does nothing on the Mac.
 */
import { BASE, HOSTED } from "../base.ts";
import { httpLoader, NotFound, setLoader } from "./files.ts";
import { HttpError, marketGet } from "./market.ts";

type Handler = (path: string, q: URLSearchParams, init: RequestInit | undefined) => Promise<unknown>;
let accountHandler: Handler | null = null;
/** Sign-in and saved work (Firebase) plug in here once configured; see lib/hosted/account.ts. */
export function setAccountHandler(h: Handler) { accountHandler = h; }

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

export async function answer(path: string, q: URLSearchParams, init?: RequestInit): Promise<Response> {
  const method = (init?.method ?? "GET").toUpperCase();
  try {
    if (method === "POST" && path === "/api/lookthrough") {
      const { lookthrough } = await import("./xray.ts");
      return json(await lookthrough(JSON.parse(String(init?.body ?? "{}"))));
    }
    if (method === "GET" && !/^\/api\/(me|portfolios|screens|admin)(\/|$)/.test(path)) {
      try { return json(await marketGet(path, q)); } catch (e) { if (!(e instanceof NotFound)) throw e; }
    }
    if (accountHandler) return json(await accountHandler(path, q, init));
    if (path === "/api/me") return json({ mode: "google", signed_in: false, user: null });
    if (method === "GET" && /^\/api\/(portfolios|screens)$/.test(path)) return json([]);
    return json({ detail: "Sign-in isn't set up on this site yet." }, 401);
  } catch (e) {
    if (e instanceof HttpError) return json({ detail: e.detail }, e.status);
    if (e instanceof NotFound) return json({ detail: e.detail }, 404);
    console.error("hosted api", path, e);
    return json({ detail: "Something went wrong loading this data." }, 500);
  }
}

if (HOSTED && typeof window !== "undefined" && !(window as any).__npsHosted) {
  (window as any).__npsHosted = true;
  const realFetch = window.fetch.bind(window);
  setLoader(httpLoader(BASE, realFetch));
  window.fetch = (input: RequestInfo | URL, init?: RequestInit) => {
    const raw = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const u = new URL(raw, window.location.href);
    let path = u.pathname;
    if (BASE && path.startsWith(BASE + "/")) path = path.slice(BASE.length);
    if (u.origin === window.location.origin && (path.startsWith("/api/") || path.startsWith("/auth/"))) {
      return answer(path, u.searchParams, init);
    }
    return realFetch(input, init);
  };
}
