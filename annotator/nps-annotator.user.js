// ==UserScript==
// @name         NPS Tracker live annotator
// @namespace    https://github.com/ai-for-decision/NPS-Tracker
// @version      0.1.0
// @description  While you talk over a RupeeVest or NSE page, highlights the funds and stocks you name and shows their exact numbers from your own tracker (nps serve). Only reads and marks the page you are looking at.
// @match        https://www.rupeevest.com/*
// @match        https://rupeevest.com/*
// @match        https://www.nseindia.com/*
// @grant        GM_xmlhttpRequest
// @connect      127.0.0.1
// @run-at       document-idle
// @noframes
// ==/UserScript==

/*
 * What this script does, and does not do
 * --------------------------------------
 * - Talks only to YOUR tracker on this computer (http://127.0.0.1:8000, started with `nps serve`).
 * - On the RupeeVest / NSE page you are viewing it only reads the visible text and wraps names in a coloured
 *   <mark>. It never clicks, navigates, fills or submits forms, and never sends any request to RupeeVest or NSE.
 * - Numbers on the cards come from the tracker's database (the funds' own monthly disclosures), never from speech.
 *
 * Where speech comes from: a "SpeechSource" (see below). For now there are only placeholders:
 *   - "Type / paste": you type or paste what you said and press Enter.
 *   - "Demo": replays the October 2026 multi-asset video's captions, line by line, at the speed you choose.
 * A real recogniser (Whisper, Vosk, ...) plugs in as one more SpeechSource: see LocalStreamSource at the bottom.
 */

(function () {
  "use strict";

  const API = "http://127.0.0.1:8000/api/annotate";
  const MAX_MARKS = 200;
  const COLOURS = { fund: "rgba(58,116,217,.30)", stock: "rgba(242,183,5,.45)" };
  const RING = { fund: "rgba(58,116,217,.95)", stock: "rgba(242,183,5,.95)" };
  const STATUS_LABEL = { NEW: "New buy", ADD: "Added", TRIM: "Trimmed", EXIT: "Full exit", HOLD: "Held", REENTRY: "Bought back", NA: "First month" };
  const STATUS_COLOUR = { NEW: "#22A861", ADD: "#1F9E8F", TRIM: "#D9820B", EXIT: "#DC3B3B", HOLD: "#5B6B85", REENTRY: "#3A74D9", NA: "#5B6B85" };

  /* ---------------------------------------------------------------------------------------------------------
   * Talking to the tracker. GM_xmlhttpRequest (Tampermonkey) is used so the browser's site-isolation rules
   * don't block calls from the RupeeVest page to your own computer.
   * ------------------------------------------------------------------------------------------------------- */
  function call(method, path, body) {
    return new Promise((resolve, reject) => {
      const req = typeof GM_xmlhttpRequest === "function" ? GM_xmlhttpRequest : null;
      if (!req) { reject(new Error("Tampermonkey's GM_xmlhttpRequest is not available")); return; }
      req({
        method, url: API + path, timeout: 15000,
        headers: body ? { "Content-Type": "application/json" } : {},
        data: body ? JSON.stringify(body) : undefined,
        onload: (r) => {
          let j = null;
          try { j = JSON.parse(r.responseText); } catch (e) { /* not JSON */ }
          if (r.status >= 200 && r.status < 300) resolve(j);
          else reject(new Error((j && typeof j.detail === "string") ? j.detail : `tracker answered ${r.status}`));
        },
        onerror: () => reject(new Error("tracker not reachable: is `nps serve` running?")),
        ontimeout: () => reject(new Error("tracker did not answer in time")),
      });
    });
  }

  /* ---------------------------------------------------------------------------------------------------------
   * SpeechSource interface
   *   id      short name stored in the session log ("typed", "demo", "whisper", ...)
   *   label   shown in the panel
   *   start(emit, ui)  begin listening; call emit({t, text}) once per finished sentence, where t is seconds
   *                    since Start (or the video time for a replay). ui gives access to the panel if needed.
   *   stop()           stop; emit must not be called afterwards.
   * ------------------------------------------------------------------------------------------------------- */

  /** Placeholder 1: type or paste what you said. */
  function TypedSource() {
    let t0 = 0, on = false, box = null, onKey = null;
    return {
      id: "typed", label: "Type / paste what you said",
      start(emit, ui) {
        on = true; t0 = Date.now(); box = ui.typedBox; box.hidden = false; box.value = ""; box.focus();
        onKey = (ev) => {
          if (ev.key === "Enter" && !ev.shiftKey) {
            ev.preventDefault();
            const text = box.value.trim();
            if (on && text) { emit({ t: (Date.now() - t0) / 1000, text }); box.value = ""; }
          }
        };
        box.addEventListener("keydown", onKey);
      },
      stop() { on = false; if (box) { box.removeEventListener("keydown", onKey); box.hidden = true; } },
    };
  }

  /** Placeholder 2: replay the October sample video's captions (served by the tracker) at a chosen speed. */
  function DemoSource(speed) {
    let timers = [], on = false;
    return {
      id: "demo", label: "Demo: October 2026 multi-asset video",
      async start(emit, ui) {
        on = true;
        const s = await call("GET", "/sample");
        if (!on) return;
        const first = s.lines.length ? s.lines[0].t : 0;
        s.lines.forEach((ln, k) => {
          timers.push(setTimeout(() => {
            if (!on) return;
            emit({ t: ln.t, text: ln.text });
            if (k === s.lines.length - 1) ui.finished("Demo finished. Press Stop to save the session.");
          }, ((ln.t - first) / speed) * 1000));
        });
      },
      stop() { on = false; timers.forEach(clearTimeout); timers = []; },
    };
  }

  /* ---------------------------------------------------------------------------------------------------------
   * Page highlighting: wrap names in the text you can see. Leaves forms, inputs, buttons and editable areas alone.
   * ------------------------------------------------------------------------------------------------------- */
  const SKIP = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEXTAREA", "INPUT", "SELECT", "OPTION", "BUTTON", "IFRAME",
                        "CANVAS", "SVG", "MARK", "TITLE", "HEAD", "LABEL"]);
  let hosts = [];

  function escapeRe(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/\s+/g, "\\s+"); }
  const norm = (s) => s.toLowerCase().replace(/\s+/g, " ").trim();

  function clearMarks() {
    document.querySelectorAll("mark.npsa-mark").forEach((m) => {
      const parent = m.parentNode;
      if (!parent) return;
      parent.replaceChild(document.createTextNode(m.textContent), m);
      parent.normalize();
    });
  }

  function highlight(entities, scrollTo) {
    clearMarks();
    const byAlias = new Map();
    for (const e of entities) {
      if (e.kind === "topic") continue;
      for (const a of [e.name, ...(e.aliases || [])]) if (a && a.length >= 3 && !byAlias.has(norm(a))) byAlias.set(norm(a), e);
    }
    if (!byAlias.size) return 0;
    const alts = [...byAlias.keys()].sort((a, b) => b.length - a.length).map(escapeRe);
    const rx = new RegExp("(?<![\\w&])(?:" + alts.join("|") + ")(?![\\w&])", "gi");
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
      acceptNode(n) {
        if (!n.nodeValue || !n.nodeValue.trim()) return NodeFilter.FILTER_REJECT;
        for (let p = n.parentElement; p; p = p.parentElement) {
          if (SKIP.has(p.tagName.toUpperCase()) || p.isContentEditable || hosts.includes(p)) return NodeFilter.FILTER_REJECT;
        }
        return NodeFilter.FILTER_ACCEPT;
      },
    });
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    let count = 0, first = null;
    for (const node of nodes) {
      if (count >= MAX_MARKS) break;
      const text = node.nodeValue;
      rx.lastIndex = 0;
      let m, last = 0, frag = null;
      while ((m = rx.exec(text)) && count < MAX_MARKS) {
        const e = byAlias.get(norm(m[0]));
        if (!e) continue;
        frag = frag || document.createDocumentFragment();
        frag.appendChild(document.createTextNode(text.slice(last, m.index)));
        const mark = document.createElement("mark");
        mark.className = "npsa-mark";
        mark.title = e.name;
        // Background + box-shadow only: no padding, margin or border, so the page layout doesn't move.
        mark.style.cssText = `background:${COLOURS[e.kind]};color:inherit;font:inherit;padding:0;margin:0;` +
                             `border-radius:2px;box-shadow:0 0 0 2px ${RING[e.kind]};`;
        mark.textContent = m[0];
        frag.appendChild(mark);
        first = first || mark;
        last = m.index + m[0].length;
        count++;
      }
      if (frag) {
        frag.appendChild(document.createTextNode(text.slice(last)));
        node.parentNode.replaceChild(frag, node);
      }
    }
    if (first && scrollTo) first.scrollIntoView({ behavior: "smooth", block: "center" });
    return count;
  }

  /* ---------------------------------------------------------------------------------------------------------
   * Cards: numbers exactly as the tracker sends them (already rounded there).
   * ------------------------------------------------------------------------------------------------------- */
  const pct = (x) => (x === null || x === undefined ? "–" : x.toFixed(2) + "%");
  const before = (r) => (r.w_prev === null || r.w_prev === undefined ? (["NEW", "REENTRY"].includes(r.status) ? "not held" : "–") : pct(r.w_prev));
  const cr = (x) => (x === null || x === undefined ? "–" : (x < 0 ? "−" : "+") + "₹" + Math.abs(x).toLocaleString("en-IN", { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + " cr");
  const monthName = (iso) => (iso ? new Date(iso + "T00:00:00").toLocaleDateString("en-IN", { month: "short", year: "numeric" }) : "");
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function row(r, showFund) {
    return `<div class="row"><div class="nm">${esc(showFund ? r.fund : r.holding)}</div>` +
      `<span class="st" style="background:${STATUS_COLOUR[r.status] || "#5B6B85"}">${esc(STATUS_LABEL[r.status] || r.status)}</span>` +
      `<div class="nums">${before(r)} → ${pct(r.w)}</div><div class="cr">${cr(r.flow_cr)}</div></div>`;
  }

  function cardHtml(e) {
    const c = e.card;
    if (!c) return "";
    if (c.type === "fund") {
      if (c.no_data) return `<div class="card"><div class="k">Fund</div><div class="t">${esc(c.fund)}</div><div class="muted">No portfolio loaded for ${monthName(c.month)}.</div></div>`;
      const was = c.aum_prev_cr !== null && c.aum_prev_cr !== undefined ? ` <span class="muted">(was ₹${c.aum_prev_cr.toLocaleString("en-IN")} cr)</span>` : "";
      return `<div class="card"><div class="k">Fund · ${monthName(c.month)} vs ${monthName(c.prev_month)}</div><div class="t">${esc(c.fund)}</div>` +
        `<div class="aum">AUM ₹${c.aum_cr.toLocaleString("en-IN")} cr${was}</div>` +
        `<div class="sub">Biggest moves (% of fund before → now, ₹ at month-end price)</div>` +
        (c.moves.length ? c.moves.slice(0, 4).map((r) => row(r, false)).join("") : `<div class="muted">No buys or sells in stocks, ETFs or REITs.</div>`) + `</div>`;
    }
    const rows = c.rows || [];
    return `<div class="card"><div class="k">Holding · ${monthName(c.month)}</div><div class="t">${esc(c.holding)}</div>` +
      (rows.length ? `<div class="sub">Funds holding it (% of fund before → now, ₹ at month-end price)</div>` +
        rows.slice(0, 5).map((r) => row(r, true)).join("") + (rows.length > 5 ? `<div class="muted">+${rows.length - 5} more funds</div>` : "")
        : `<div class="muted">Not held by these funds this month or last.</div>`) + `</div>`;
  }

  /* ---------------------------------------------------------------------------------------------------------
   * Panel
   * ------------------------------------------------------------------------------------------------------- */
  const CSS = `
    :host { all: initial; }
    * { box-sizing: border-box; font-family: -apple-system, "Segoe UI", Inter, Roboto, sans-serif; }
    .box { background:#0E1726; color:#F4F6FA; border:1px solid #2A3A5A; border-radius:12px; box-shadow:0 8px 30px rgba(0,0,0,.35); font-size:13px; }
    .panel { width:320px; padding:12px; }
    .hd { display:flex; align-items:center; gap:8px; font-weight:700; color:#F2B705; margin-bottom:8px; }
    .hd button { margin-left:auto; }
    label { display:block; color:#9AA7BD; font-size:11px; margin:6px 0 2px; }
    select, input, textarea { width:100%; background:#16223A; color:#F4F6FA; border:1px solid #2A3A5A; border-radius:6px; padding:5px 6px; font-size:13px; }
    .two { display:grid; grid-template-columns:1fr 1fr; gap:8px; }
    .btns { display:flex; gap:8px; margin-top:10px; }
    button { background:#16223A; color:#F4F6FA; border:1px solid #2A3A5A; border-radius:6px; padding:6px 10px; cursor:pointer; font-size:13px; }
    button.go { background:#F2B705; color:#0E1726; border-color:#F2B705; font-weight:700; }
    button:disabled { opacity:.45; cursor:default; }
    .status { margin-top:8px; color:#9AA7BD; min-height:18px; }
    .said { margin-top:6px; color:#F4F6FA; max-height:60px; overflow:auto; }
    .chips span { display:inline-block; margin:4px 4px 0 0; padding:1px 7px; border-radius:10px; background:#16223A; border:1px solid #2A3A5A; font-size:11px; }
    .cards { width:380px; max-height:70vh; overflow:auto; padding:10px; display:flex; flex-direction:column; gap:10px; }
    .card { background:#16223A; border-radius:10px; padding:10px 12px; }
    .k { color:#9AA7BD; font-size:10px; text-transform:uppercase; letter-spacing:.06em; }
    .t { font-weight:700; font-size:15px; margin:2px 0 4px; }
    .aum { font-variant-numeric:tabular-nums; margin-bottom:4px; }
    .sub { color:#9AA7BD; font-size:11px; margin:6px 0 2px; }
    .muted { color:#9AA7BD; }
    .row { display:grid; grid-template-columns:1fr auto; grid-template-areas:"nm cr" "st nums"; gap:1px 8px; padding:5px 0; border-top:1px solid #2A3A5A; font-variant-numeric:tabular-nums; }
    .nm { grid-area:nm; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
    .cr { grid-area:cr; font-weight:700; text-align:right; }
    .nums { grid-area:nums; text-align:right; color:#C9D2E3; }
    .st { grid-area:st; justify-self:start; color:#fff; font-size:10px; font-weight:700; border-radius:8px; padding:1px 6px; }
    [hidden] { display:none !important; }
  `;

  function mount(id, style) {
    const host = document.createElement("div");
    host.id = id;
    host.style.cssText = "position:fixed;z-index:2147483647;" + style;
    document.documentElement.appendChild(host);
    hosts.push(host);
    const root = host.attachShadow({ mode: "open" });
    root.innerHTML = `<style>${CSS}</style>`;
    return root;
  }

  const panelRoot = mount("npsa-panel", "left:16px;bottom:16px;");
  const cardsRoot = mount("npsa-cards", "right:16px;bottom:16px;");
  panelRoot.innerHTML += `
    <div class="box panel">
      <div class="hd">NPS annotator <button id="min" title="Hide or show">–</button></div>
      <div id="body">
        <label>Session title</label><input id="title" maxlength="120">
        <div class="two">
          <div><label>Data month</label><select id="month"></select></div>
          <div><label>Category</label><select id="cat"></select></div>
        </div>
        <label>Speech source</label>
        <select id="src"><option value="typed">Type / paste what you said</option><option value="demo">Demo: October sample video</option></select>
        <div id="speedRow" hidden><label>Demo speed</label>
          <select id="speed"><option value="1">1× (real time)</option><option value="10">10×</option><option value="30" selected>30×</option><option value="100">100×</option></select></div>
        <label><input type="checkbox" id="scroll" checked style="width:auto"> Scroll to the first name found</label>
        <textarea id="typed" rows="2" placeholder="Type what you said, press Enter" hidden></textarea>
        <div class="btns"><button class="go" id="start">Start session</button><button id="stop" disabled>Stop &amp; save</button><button id="dl" hidden>Download log</button></div>
        <div class="status" id="status">Connecting to the tracker…</div>
        <div class="said" id="said"></div>
        <div class="chips" id="chips"></div>
      </div>
    </div>`;
  cardsRoot.innerHTML += `<div class="box cards" id="cards" hidden></div>`;
  const $ = (id) => panelRoot.getElementById(id);
  const cardsEl = cardsRoot.getElementById("cards");

  const ui = {
    typedBox: $("typed"), note: "",
    status(s) { $("status").textContent = s + (this.note ? " · " + this.note : ""); },
    finished(note) { this.note = note; queue.then(() => this.status(this.lastStatus || "")); },
  };
  $("min").onclick = () => { $("body").hidden = !$("body").hidden; };
  $("src").onchange = () => { $("speedRow").hidden = $("src").value !== "demo"; };
  $("title").value = "Live session " + new Date().toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });

  let options = null;
  function fillMonths() {
    const cat = (options.categories || []).find((c) => c.code === $("cat").value);
    $("month").innerHTML = (cat ? cat.months : []).map((m) => `<option value="${m.month.slice(0, 7)}">${monthName(m.month)} · ${m.funds}</option>`).join("");
  }
  call("GET", "/options").then((o) => {
    options = o;
    $("cat").innerHTML = o.categories.map((c) => `<option value="${esc(c.code)}">${esc(c.label)}</option>`).join("");
    if (o.categories.some((c) => c.code === "Multi")) $("cat").value = "Multi";
    fillMonths();
    ui.status("Ready. Tracker connected.");
  }).catch((e) => ui.status("Not connected: " + e.message));
  $("cat").onchange = fillMonths;

  /* ---------------------------------------------------------------------------------------------------------
   * Session
   * ------------------------------------------------------------------------------------------------------- */
  let session = null, source = null, queue = Promise.resolve();

  function onUtterance(u) {
    // One at a time, in the order spoken, so the log stays in order.
    queue = queue.then(async () => {
      if (!session) return;
      let res;
      try {
        res = await call("POST", "/match", { text: u.text, month: session.month, category: session.category });
      } catch (e) { ui.status("Match failed: " + e.message); return; }
      const ents = res.entities;
      session.utterances.push({
        t_seconds: Math.max(0, Math.round(u.t * 10) / 10), text: u.text.slice(0, 4000),
        page_url: location.href.slice(0, 600), page_title: document.title.slice(0, 300),
        entities: ents.map((e) => ({ kind: e.kind, name: e.name, key: e.key, said: e.said, card: e.card })),
      });
      $("said").textContent = res.corrected;
      $("chips").innerHTML = ents.map((e) => `<span>${esc(e.name)}</span>`).join("");
      const named = ents.filter((e) => e.kind !== "topic");
      if (named.length) {
        const n = highlight(named, $("scroll").checked);
        cardsEl.innerHTML = named.slice(0, 3).map(cardHtml).join("");
        cardsEl.hidden = false;
        ui.lastStatus = `${session.utterances.length} lines logged · ${n} mark(s) on this page`;
      } else {
        ui.lastStatus = `${session.utterances.length} lines logged`;
      }
      ui.status(ui.lastStatus);
    });
  }

  $("start").onclick = async () => {
    if (!options) { ui.status("Start `nps serve` first, then reload this page."); return; }
    session = { title: ($("title").value || "Live session").trim().slice(0, 120), month: $("month").value,
                category: $("cat").value, started_at: new Date().toISOString(), source: $("src").value, utterances: [] };
    source = $("src").value === "demo" ? DemoSource(Number($("speed").value)) : TypedSource();
    session.source = source.id;
    $("start").disabled = true; $("stop").disabled = false; $("dl").hidden = true; ui.note = ""; ui.lastStatus = "";
    ui.status(`Listening (${source.label})…`);
    try { await source.start(onUtterance, ui); } catch (e) { ui.status("Could not start: " + e.message); }
  };

  let lastLog = null;
  $("stop").onclick = async () => {
    if (source) source.stop();
    $("stop").disabled = true;
    await queue;
    const s = session;
    session = null;
    ui.note = "";
    $("start").disabled = false;
    clearMarks();
    cardsEl.hidden = true;
    if (!s || !s.utterances.length) { ui.status("Nothing was said, so nothing was saved."); return; }
    lastLog = s;
    try {
      const r = await call("POST", "/sessions", s);
      ui.status(`Saved ${r.utterances} lines as ${r.file}`);
    } catch (e) {
      ui.status("Not saved: " + e.message + ". Use Download log to keep it.");
      $("dl").hidden = false;
    }
  };
  $("dl").onclick = () => {
    if (!lastLog) return;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(lastLog, null, 1)], { type: "application/json" }));
    a.download = "nps-session.json";
    a.click();
  };

  /* ---------------------------------------------------------------------------------------------------------
   * Plugging in a real speech recogniser (later)
   * ---------------------------------------------------------------------------------------------------------
   * Run any open-source recogniser (e.g. whisper.cpp, faster-whisper, Vosk) as a small local program that
   * listens to your microphone and serves finished sentences at http://127.0.0.1:8765/stream as one JSON object
   * per line: {"t": <seconds since it started>, "text": "<what was said>"}. Then:
   *   1. Un-comment LocalStreamSource below.
   *   2. Add <option value="local">Local recogniser</option> to the "Speech source" list in the panel HTML.
   *   3. In the Start handler, pick LocalStreamSource() when the value is "local".
   * Nothing else changes: matching, highlighting, cards and the session log work the same for every source.
   *
   * function LocalStreamSource() {
   *   let req = null, seen = 0;
   *   return {
   *     id: "local-recogniser", label: "Local recogniser (127.0.0.1:8765)",
   *     start(emit) {
   *       req = GM_xmlhttpRequest({
   *         method: "GET", url: "http://127.0.0.1:8765/stream",
   *         onprogress: (r) => {
   *           const lines = r.responseText.split("\n");
   *           for (; seen < lines.length - 1; seen++) {
   *             try { const u = JSON.parse(lines[seen]); if (u.text) emit({ t: u.t, text: u.text }); } catch (e) {}
   *           }
   *         },
   *       });
   *     },
   *     stop() { if (req) req.abort(); },
   *   };
   * }
   */
})();
