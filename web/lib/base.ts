/** Where the site lives. Empty on the Mac (`nps serve`); "/NPS-Tracker" on GitHub Pages. */
export const BASE = process.env.NEXT_PUBLIC_BASE_PATH ?? "";
/** True on the hosted copy (GitHub Pages + Firebase): no server, data comes from ready-made files. */
export const HOSTED = process.env.NEXT_PUBLIC_HOSTED === "1";
/** A link inside the site, with the base path added (Next's <Link> does this itself; plain <a> and redirects don't). */
export const withBase = (path: string) => (path.startsWith("/") && !path.startsWith("//") ? BASE + path : path);
