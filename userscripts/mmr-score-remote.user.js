// ==UserScript==
// @name         MMR Score Remote
// @namespace    https://www.rupeevest.com/
// @version      1.0
// @description  Hotkeys on RupeeVest that put the fund's score on the OBS overlay (NPS Tracker must be running).
// @match        https://www.rupeevest.com/Mutual-Fund-Portfolio-Tracker*
// @match        https://www.rupeevest.com/Mutual-Funds-India/Screener*
// @grant        GM_xmlhttpRequest
// @connect      127.0.0.1
// @run-at       document-idle
// ==/UserScript==

// Option (Alt) + S  score card of the fund on this page
// Option (Alt) + N  next: the card, then its right / wrong calls one by one
// Option (Alt) + B  ranking of the category
// Option (Alt) + C  who caught it: best sector and stocks
// Option (Alt) + H  hide
(function () {
    "use strict";
    const KEYS = { KeyS: "card", KeyN: "next", KeyB: "board", KeyC: "caught", KeyH: "hide" };
    const group = new URLSearchParams(location.search).get("group") || "";

    function problem(text) { // only when something failed, so nothing extra shows up in a recording
        const el = document.createElement("div");
        el.textContent = "Score: " + text;
        el.style.cssText = "position:fixed;left:16px;bottom:16px;z-index:99999;padding:8px 12px;border-radius:8px;background:#7a1f1f;color:#fff;font:13px sans-serif";
        document.body.appendChild(el);
        setTimeout(() => el.remove(), 4000);
    }

    document.addEventListener("keydown", (e) => {
        const key = KEYS[e.code];
        if (!key || !e.altKey || e.ctrlKey || e.metaKey) return;
        e.preventDefault();
        GM_xmlhttpRequest({
            method: "POST", url: "http://127.0.0.1:8000/api/overlay/key", timeout: 8000,
            headers: { "Content-Type": "application/json" }, data: JSON.stringify({ key, group }),
            onload: (r) => { if (r.status !== 200) { let d = ""; try { d = JSON.parse(r.responseText).detail; } catch (_) {} problem(d || "error " + r.status); } },
            onerror: () => problem("the NPS Tracker app is not running"),
            ontimeout: () => problem("the NPS Tracker app did not answer"),
        });
    }, true);
})();
