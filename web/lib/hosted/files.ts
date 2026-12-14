/** Reading the hosted site's data files (written by `nps site build`, see nps/site.py). */

/** File-name-safe id for a scheme key: its UTF-8 bytes as hex. Same as nps/site.py hexkey(). */
export function hexkey(schemeKey: string): string {
  return Array.from(new TextEncoder().encode(schemeKey), (b) => b.toString(16).padStart(2, "0")).join("");
}

export class NotFound extends Error {
  detail: string;
  constructor(detail = "Not Found") { super(detail); this.detail = detail; }
}

type Loader = (rel: string) => Promise<unknown>;
let loader: Loader | null = null;
const cache = new Map<string, Promise<unknown>>();

/** Where files come from: the browser fetches `${base}/data/<rel>`; tests read them from disk. */
export function setLoader(l: Loader) { loader = l; cache.clear(); }

export function httpLoader(base: string, realFetch: typeof fetch): Loader {
  return async (rel) => {
    const r = await realFetch(`${base}/data/${rel}`);
    if (r.status === 404) throw new NotFound();
    if (!r.ok) throw new Error(`HTTP ${r.status} for ${rel}`);
    return r.json();
  };
}

/** One data file, parsed; each file is fetched once per page load. */
export function data<T = any>(rel: string): Promise<T> {
  if (!loader) throw new Error("hosted data loader not set");
  let p = cache.get(rel);
  if (!p) {
    p = loader(rel);
    p.catch(() => cache.delete(rel));  // a failed fetch may be retried later
    cache.set(rel, p);
  }
  return p as Promise<T>;
}

/** Like data() but undefined when the file doesn't exist. */
export async function maybe<T = any>(rel: string): Promise<T | undefined> {
  try { return await data<T>(rel); } catch (e) { if (e instanceof NotFound) return undefined; throw e; }
}
