// ==UserScript==
// @name         MMR MF Holdings
// @namespace    https://www.rupeevest.com/
// @version      3.0
// @description  Auto loader, watermark, stock price, holding value, share change, weight change, debt hover, cash hover, generic hover, compact numbers, name trim, NSE 30-day change and contribution to the fund
// @match        https://www.rupeevest.com/Mutual-Fund-Portfolio-Tracker*
// @grant        GM_xmlhttpRequest
// @grant        GM_getValue
// @grant        GM_setValue
// @grant        unsafeWindow
// @connect      nseindia.in
// @connect      nseindia.com
// @run-at       document-idle
// ==/UserScript==

(function () {
    'use strict';

    const funds = {
        focused1: { id: 15557, name: "Axis Focused" },
        focused2: { id: 45058, name: "Invesco Focused" },
        focused3: { id: 2817, name: "SBI Focused" },
        focused4: { id: 2896, name: "Bandhan Focused" },
        lm1: { id: 38080, name: "Axis Large & Mid Cap" },
        lm2: { id: 48063, name: "Bajaj Finserv Large & Mid Cap" },
        mid1: { id: 13049, name: "Axis Midcap" },
        mid2: { id: 2259, name: "Invesco Midcap" },
        mid3: { id: 611, name: "HSBC Midcap" },
        small1: { id: 21651, name: "Axis Small Cap" },
        small2: { id: 48991, name: "TrustMF Small Cap" },
        small3: { id: 48248, name: "Quantum Small Cap" },
        small4: { id: 42342, name: "Bandhan Small Cap" },
        flexi1: { id: 21520, name: "Parag Parikh Flexi Cap" },
        flexi2: { id: 48299, name: "Helios Flexi Cap" },
        multi1: { id: 869, name: "Quant Multi Asset" },
        multi2: { id: 48206, name: "DSP Multi Asset" },
        innovation1: { id: 44315, name: "Axis Innovation" },
        innovation2: { id: 48899, name: "SBI Innovative Opportunities" },
        innovation3: { id: 48238, name: "UTI Innovation" },
        innovation4: { id: 45727, name: "Union Innovation" },
        innovation5: { id: 48656, name: "Bandhan Innovation" },

    };

    const params = new URLSearchParams(window.location.search);
    const group = params.get("group");
    if (!group) return;

    const fund = funds[group];
    if (!fund) {
        console.log("MMR: Unknown group:", group);
        return;
    }

    const code = fund.id;
    const displayName = fund.name;

    // With GM_* granted, the script runs apart from the page: reach the page's own functions through this.
    const page = typeof unsafeWindow !== "undefined" ? unsafeWindow : window;

    function parseNumber(text) {
        if (text === null || text === undefined) return null;
        const cleaned = String(text).replace(/,/g, "").trim();
        if (!cleaned || cleaned === "-" || cleaned === "—" || /^n\/?a$/i.test(cleaned)) return null;
        const match = cleaned.match(/[-+]?\d*\.?\d+/);
        if (!match) return null;
        const value = parseFloat(match[0]);
        return Number.isFinite(value) ? value : null;
    }

    function parseShares(text) {
        const value = parseNumber(text);
        return value === null ? null : Math.round(value);
    }

    function parseAUM(text) {
        if (!text) return null;
        const cleaned = String(text).replace(/,/g, "");
        const match = cleaned.match(/₹\s*([\d.]+)\s*\(Cr\.?\)/i) || cleaned.match(/AUM\s*[:\-]?\s*₹?\s*([\d.]+)\s*(Cr|Crore|L|Lakh)?/i);
        if (!match) return null;
        let value = parseFloat(match[1]);
        if (!Number.isFinite(value)) return null;
        const unit = (match[2] || "Cr").toLowerCase();
        if (unit === "l" || unit === "lakh") value *= 100000;
        else value *= 10000000;
        return value;
    }

    function formatIndianNumber(value, decimals = 0) {
        return Number(value).toLocaleString("en-IN", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
    }

    function formatCompactNumber(value) {
        if (value === null || value === undefined || !Number.isFinite(value)) return "—";
        const sign = value > 0 ? "+" : value < 0 ? "-" : "";
        const abs = Math.abs(value);
        if (abs >= 1000000000) return sign + (abs / 1000000000).toFixed(2).replace(/\.00$/, "") + "B";
        if (abs >= 1000000) return sign + (abs / 1000000).toFixed(2).replace(/\.00$/, "") + "M";
        if (abs >= 1000) return sign + (abs / 1000).toFixed(2).replace(/\.00$/, "") + "K";
        return sign + formatIndianNumber(abs);
    }

    function formatHoldingValue(value) {
        if (value === null || value === undefined || !Number.isFinite(value)) return "—";
        const abs = Math.abs(value);
        if (abs >= 10000000) return "₹" + formatIndianNumber(abs / 10000000, 2) + " Cr";
        if (abs >= 100000) return "₹" + formatIndianNumber(abs / 100000, 2) + " L";
        return "₹" + formatIndianNumber(abs, 0);
    }

    function formatPP(value) {
        if (value === null || !Number.isFinite(value)) return "—";
        return (value > 0 ? "+" : "") + value.toFixed(2) + " pp";
    }

    function changeInfo(current, previous) {
        if (current !== null && previous === null) return { isNew: true, abs: current, pct: null, absText: null, pctText: "NEW" };
        if (current === null || previous === null) return { isNew: false, abs: null, pct: null, absText: "—", pctText: "—" };
        const abs = current - previous;
        const pct = previous !== 0 ? (abs / previous) * 100 : null;
        return { isNew: false, abs, pct, absText: abs > 0 ? "+" + abs : String(abs), pctText: pct === null ? "—" : (pct > 0 ? "+" : "") + pct.toFixed(1) + "%" };
    }

    function shareChange(current, previous) {
        if (current !== null && previous === null) return { text: "NEW (" + formatCompactNumber(current) + ")", raw: null };
        const change = changeInfo(current, previous);
        if (change.abs === null) return { text: "—", raw: null };
        return { text: change.pctText + " (" + formatCompactNumber(change.abs) + ")", raw: change.pct };
    }

    function weightChange(current, previous) {
        if (current !== null && previous === null) return { text: "NEW", raw: null };
        if (current === null || previous === null) return { text: "—", raw: null };
        const change = current - previous;
        return { text: formatPP(change), raw: change };
    }

    function valueColor(raw, text) {
        if (text && text.startsWith("NEW")) return "#7CFC8A";
        if (raw > 0) return "#7CFC8A";
        if (raw < 0) return "#FF7B7B";
        return "#fff";
    }

    function truncateName(text, maxLength = 30) {
        const clean = String(text || "").replace(/\s+/g, " ").trim();
        return clean.length > maxLength ? clean.slice(0, maxLength - 1).trimEnd() + "…" : clean;
    }

    function createFundWatermark() {
        const existing = document.getElementById("mmr-fund-watermark");
        if (existing) existing.remove();

        let companyHeader = null;

        document.querySelectorAll("th").forEach(th => {
            if (th.textContent.trim().toLowerCase() === "company") companyHeader = th;
        });

        if (!companyHeader) {
            console.log("MMR: Company column not found");
            return;
        }

        const companyRect = companyHeader.getBoundingClientRect();
        const watermark = document.createElement("div");

        watermark.id = "mmr-fund-watermark";
        watermark.textContent = displayName.toUpperCase();

        Object.assign(watermark.style, {
            position: "fixed",
            left: companyRect.right + "px",
            top: "55%",
            transform: "translateY(-50%)",
            writingMode: "vertical-rl",
            textOrientation: "mixed",
            fontSize: "30px",
            fontWeight: "700",
            letterSpacing: "2px",
            color: "#343a40",
            opacity: "0.20",
            pointerEvents: "none",
            userSelect: "none",
            zIndex: "1000",
            whiteSpace: "nowrap",
            lineHeight: "1",
            margin: "0",
            padding: "0"
        });

        document.body.appendChild(watermark);
        console.log("MMR: Vertical watermark created:", displayName);
    }

    let popup = null;
    let svg = null;

    function ensurePopup() {
        if (popup) return;

        popup = document.createElement("div");
        popup.id = "mmr-price-popup";

        Object.assign(popup.style, {
            position: "fixed",
            zIndex: "999999",
            pointerEvents: "none",
            background: "rgba(30,30,30,0.94)",
            color: "#fff",
            padding: "8px 12px",
            borderRadius: "5px",
            boxShadow: "0 3px 12px rgba(0,0,0,.25)",
            fontFamily: "-apple-system,BlinkMacSystemFont,\"Segoe UI\",Roboto,Arial,sans-serif",
            fontSize: "12px",
            lineHeight: "1.45",
            whiteSpace: "nowrap",
            display: "none",
            minWidth: "95px"
        });

        document.body.appendChild(popup);

        svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        svg.id = "mmr-price-connector";

        Object.assign(svg.style, {
            position: "fixed",
            left: "0",
            top: "0",
            width: "100vw",
            height: "100vh",
            pointerEvents: "none",
            zIndex: "999998",
            overflow: "visible"
        });

        document.body.appendChild(svg);
    }

    function hidePopup() {
        if (popup) popup.style.display = "none";
        if (svg) svg.innerHTML = "";
    }

    function drawConnector(cell) {
        if (!popup || !svg) return;

        svg.innerHTML = "";

        const cellRect = cell.getBoundingClientRect();
        const popupRect = popup.getBoundingClientRect();
        const line = document.createElementNS("http://www.w3.org/2000/svg", "line");

        line.setAttribute("x1", cellRect.right - 3);
        line.setAttribute("y1", cellRect.bottom);
        line.setAttribute("x2", popupRect.left + 6);
        line.setAttribute("y2", popupRect.top + 6);
        line.setAttribute("stroke", "rgba(255,255,255,.45)");
        line.setAttribute("stroke-width", "1.2");
        line.setAttribute("stroke-dasharray", "3 3");

        svg.appendChild(line);
    }

    function positionPopup(cell) {
        const rect = cell.getBoundingClientRect();
        let left = rect.right + 10;
        let top = rect.bottom + 8;

        if (left + popup.offsetWidth > window.innerWidth - 8) {
            left = rect.left - popup.offsetWidth - 10;
        }

        if (top + popup.offsetHeight > window.innerHeight - 8) {
            const aboveTop = rect.top - popup.offsetHeight - 8;
            top = aboveTop >= 8 ? aboveTop : window.innerHeight - popup.offsetHeight - 8;
        }

        if (top < 8) top = 8;

        popup.style.left = left + "px";
        popup.style.top = top + "px";

        drawConnector(cell);
    }

    function showStockPopup(cell, month, price, holdingValue, previousHolding, sharesMM, weightMM) {
        ensurePopup();
        const priceHTML = price !== null ? `<div style="text-align:center;font-size:12px;font-weight:600;opacity:.72;margin-bottom:4px;">₹${price.toLocaleString("en-IN", { maximumFractionDigits: 0 })}</div>` : "";
        const holdingHTML = holdingValue !== null ? `<div style="display:flex;justify-content:space-between;gap:18px;"><span style="opacity:.7;">Holding</span><strong>${formatHoldingValue(holdingValue)}</strong></div>` : "";
        const holdingChange = holdingValue !== null && previousHolding !== null ? holdingValue - previousHolding : null;
        const holdingChangeHTML = holdingChange !== null ? `<div style="display:flex;justify-content:space-between;gap:18px;"><span style="opacity:.7;">Change</span><strong style="color:${holdingChange > 0 ? "#7CFC8A" : holdingChange < 0 ? "#FF7B7B" : "#fff"};">${holdingChange > 0 ? "+" : holdingChange < 0 ? "-" : ""}${formatHoldingValue(Math.abs(holdingChange))}</strong></div>` : "";
        popup.innerHTML = `${priceHTML}${holdingHTML}${holdingChangeHTML}<div style="border-top:1px solid rgba(255,255,255,.18);padding-top:5px;margin-top:5px;"><div style="display:flex;justify-content:space-between;gap:18px;"><span style="opacity:.7;">Shares</span><strong style="color:${valueColor(sharesMM.raw, sharesMM.text)};">${sharesMM.text}</strong></div><div style="display:flex;justify-content:space-between;gap:18px;"><span style="opacity:.7;">Weight</span><strong style="color:${valueColor(weightMM.raw, weightMM.text)};">${weightMM.text}</strong></div></div><div style="text-align:center;margin-top:6px;padding-top:5px;border-top:1px solid rgba(255,255,255,.18);font-size:11px;opacity:.65;">${month}</div>`;
        popup.style.display = "block";
        positionPopup(cell);
    }

    function showGenericPopup(cell, label, month, valueText, changeText, changeRaw, pctText, pctRaw, footer) {
        ensurePopup();

        const valueHTML = valueText ? `<div style="display:flex;justify-content:space-between;gap:20px;"><span style="opacity:.7;">${label === "AUM" ? "Value" : label}</span><strong>${valueText}</strong></div>` : "";
        const changeHTML = changeText ? `<div style="display:flex;justify-content:space-between;gap:20px;"><span style="opacity:.7;">Change</span><strong style="color:${valueColor(changeRaw, changeText)};">${changeText}</strong></div>` : "";
        const pctHTML = pctText ? `<div style="display:flex;justify-content:space-between;gap:20px;"><span style="opacity:.7;">Change %</span><strong style="color:${valueColor(pctRaw, pctText)};">${pctText}</strong></div>` : "";

        popup.innerHTML = `<div style="font-weight:700;margin-bottom:5px;max-width:240px;overflow:hidden;text-overflow:ellipsis;" title="${label.replace(/"/g, "&quot;")}">${label}</div><div style="text-align:center;font-size:11px;opacity:.65;margin-bottom:5px;">${month}</div><div style="border-top:1px solid rgba(255,255,255,.18);padding-top:5px;">${valueHTML}${changeHTML}${pctHTML}</div>${footer ? `<div style="text-align:center;margin-top:6px;padding-top:5px;border-top:1px solid rgba(255,255,255,.18);font-size:11px;opacity:.65;">${footer}</div>` : ""}`;

        popup.style.display = "block";
        positionPopup(cell);
    }

    function getMonthGroups(table) {
        const headerRows = table.querySelectorAll("thead tr");
        if (!headerRows.length) return { groups: [], secondHeaders: [] };
        const topHeader = headerRows[0];
        const secondHeader = headerRows.length > 1 ? headerRows[1] : null;
        const groups = [];
        let columnIndex = 0;
        Array.from(topHeader.children).forEach(cell => {
            const text = cell.textContent.trim();
            const match = text.match(/([A-Z][a-z]{2}-\d{2})/);
            const span = cell.colSpan || 1;
            if (match) groups.push({ month: match[1], start: columnIndex, span, aum: parseAUM(text), headerCell: cell });
            columnIndex += span;
        });
        return { groups, secondHeaders: secondHeader ? Array.from(secondHeader.children) : [] };
}

    function addShareHoverPopups() {
        document.getElementById("mmr-price-popup")?.remove();
        document.getElementById("mmr-price-connector")?.remove();

        popup = null;
        svg = null;

        const tables = document.querySelectorAll("table");
        let targetTable = null;

        for (const table of tables) {
            const text = table.innerText.toLowerCase();

            if (text.includes("company") && text.includes("no. of shares") && text.includes("% of aum")) {
                targetTable = table;
                break;
            }
        }

        if (!targetTable) {
            console.log("MMR: Holdings table not found");
            return null;
        }

        const { groups: monthHeaders } = getMonthGroups(targetTable);

        if (!monthHeaders.length) return targetTable;

        targetTable.querySelectorAll("tbody tr").forEach(row => {
            const cells = Array.from(row.children);

            if (cells.length < 1 + monthHeaders.length * 2) return;

            for (let monthIndex = 0; monthIndex < monthHeaders.length; monthIndex++) {
                const monthInfo = monthHeaders[monthIndex];
                const percentIndex = 1 + monthIndex * 2;
                const shareIndex = percentIndex + 1;
                const previousPercentIndex = percentIndex + 2;
                const previousShareIndex = shareIndex + 2;
                const percentCell = cells[percentIndex];
                const shareCell = cells[shareIndex];

                if (!shareCell) continue;

                const shares = parseShares(shareCell.textContent);
                const percent = percentCell ? parseNumber(percentCell.textContent) : null;
                const aum = monthInfo.aum;
                const holdingValue = percent !== null && aum !== null ? aum * percent / 100 : null;
                const price = shares !== null && shares > 0 && holdingValue !== null ? holdingValue / shares : null;
                const hasPrevious = monthIndex + 1 < monthHeaders.length;
                const previousPercentCell = hasPrevious ? cells[previousPercentIndex] : null;
                const previousShareCell = hasPrevious ? cells[previousShareIndex] : null;
                const previousPercent = previousPercentCell ? parseNumber(previousPercentCell.textContent) : null;
                const previousShares = previousShareCell ? parseShares(previousShareCell.textContent) : null;
                const previousAUM = monthIndex + 1 < monthHeaders.length ? monthHeaders[monthIndex + 1].aum : null;
                const previousHolding = previousPercent !== null && previousAUM !== null ? previousAUM * previousPercent / 100 : null;
                const sharesMM = hasPrevious ? shareChange(shares, previousShares) : { text: "—", raw: null };
                const weightMM = hasPrevious ? weightChange(percent, previousPercent) : { text: "—", raw: null };
                const listenerKey = "mmrHover" + monthIndex;

                if (shareCell.dataset[listenerKey]) continue;

                shareCell.dataset[listenerKey] = "1";

                shareCell.addEventListener("mouseenter", () => {
                    if (price === null && holdingValue === null && sharesMM.text === "—" && weightMM.text === "—") return;
                    showStockPopup(shareCell, monthInfo.month, price, holdingValue, previousHolding, sharesMM, weightMM);
                });

                shareCell.addEventListener("mouseleave", hidePopup);
            }
        });

        window.addEventListener("scroll", hidePopup, { passive: true });
        console.log("MMR: Share hover popup loaded");

        return targetTable;
    }

    function addAUMSummaryHover(stockTable) {
    if (!stockTable) return;
    const tables = document.querySelectorAll("table");
    tables.forEach(table => {
        const { groups } = getMonthGroups(table);
        if (!groups.length) return;
        groups.forEach((group, index) => {
            const cell = group.headerCell;
            const previousGroup = groups[index + 1];
            if (!cell || cell.dataset.mmrAumHover === "1") return;
            cell.dataset.mmrAumHover = "1";
            cell.addEventListener("mouseenter", () => {
                const current = group.aum;
                const previous = previousGroup ? previousGroup.aum : null;
                const change = changeInfo(current, previous);
                const changeText = change.abs === null ? "—" : (change.abs > 0 ? "+" : change.abs < 0 ? "-" : "") + formatIndianNumber(Math.abs(change.abs) / 10000000, 1) + " Cr";
                const pctText = change.pct === null ? "—" : change.pctText;
                const changeColor = change.abs > 0 ? "#7CFC8A" : change.abs < 0 ? "#FF7B7B" : "#fff";
                const pctColor = change.pct > 0 ? "#7CFC8A" : change.pct < 0 ? "#FF7B7B" : "#fff";
                ensurePopup();
                popup.innerHTML = `<div style="font-weight:700;margin-bottom:5px;">AUM</div><div style="text-align:center;font-size:11px;opacity:.65;margin-bottom:5px;">${group.month}</div><div style="border-top:1px solid rgba(255,255,255,.18);padding-top:5px;"><div style="display:flex;justify-content:space-between;gap:20px;"><span style="opacity:.7;">Value</span><strong>₹${formatIndianNumber(current / 10000000, 1)} Cr</strong></div><div style="display:flex;justify-content:space-between;gap:20px;"><span style="opacity:.7;">Change</span><strong style="color:${changeColor};">${changeText}</strong></div><div style="display:flex;justify-content:space-between;gap:20px;"><span style="opacity:.7;">Change %</span><strong style="color:${pctColor};">${pctText}</strong></div></div>${previousGroup ? `<div style="text-align:center;margin-top:6px;padding-top:5px;border-top:1px solid rgba(255,255,255,.18);font-size:11px;opacity:.65;">vs ${previousGroup.month}</div>` : ""}`;
                popup.style.display = "block";
                positionPopup(cell);
            });
            cell.addEventListener("mouseleave", hidePopup);
        });
    });
        console.log("MMR: AUM month-on-month hover popups loaded");
    }

    function isStockTable(table) {
        const text = table.innerText.toLowerCase();
        return text.includes("company") && text.includes("no. of shares") && text.includes("% of aum");
    }

    function isAUMTable(table) {
        const text = table.innerText.toLowerCase();
        return text.includes("aum") && !text.includes("company") && !text.includes("instrument");
    }

    function addGenericTableHovers(stockTable) {
        document.querySelectorAll("table").forEach(table => {
            if (table === stockTable || isAUMTable(table)) return;

            const { groups, secondHeaders } = getMonthGroups(table);

            if (groups.length < 2) return;

            const tableText = table.innerText.toLowerCase();

            table.querySelectorAll("tbody tr").forEach(row => {
                const cells = Array.from(row.children);
                const fullLabel = cells[0] ? cells[0].textContent.replace(/\s+/g, " ").trim() : "";
                const label = truncateName(fullLabel, 30);

                if (!label) return;

                for (let monthIndex = 0; monthIndex < groups.length; monthIndex++) {
                    const groupInfo = groups[monthIndex];
                    const previousGroup = groups[monthIndex + 1];
                    const span = groupInfo.span;

                    for (let offset = 0; offset < span; offset++) {
                        const currentIndex = groupInfo.start + offset;
                        const previousIndex = previousGroup ? previousGroup.start + offset : -1;
                        const cell = cells[currentIndex];

                        if (!cell || cell === cells[0]) continue;

                        const previousCell = previousIndex >= 0 ? cells[previousIndex] : null;
                        const current = parseNumber(cell.textContent);
                        const previous = previousCell ? parseNumber(previousCell.textContent) : null;

                        if (current === null) continue;

                        const subHeader = secondHeaders[offset] ? secondHeaders[offset].textContent.trim().toLowerCase() : "";
                        const isPercentAUM = subHeader.includes("% of aum") || subHeader.includes("% aum") || tableText.includes("% of aum");
                        const isPrice = /price|nav/.test(subHeader);
                        const currentHolding = isPercentAUM && groupInfo.aum !== null ? groupInfo.aum * current / 100 : null;
                        const change = previousGroup ? changeInfo(current, previous) : changeInfo(null, null);

                        let valueText = null;
                        let changeText = null;
                        let changeRaw = null;
                        let pctText = null;
                        let pctRaw = null;

                        if (isPercentAUM) {
                            valueText = currentHolding !== null ? formatHoldingValue(currentHolding) : "—";

                            if (change.isNew) {
                                changeText = "NEW (" + current.toFixed(2) + " pp)";
                            } else if (change.abs !== null) {
                                changeText = formatPP(change.abs);
                                changeRaw = change.abs;
                                pctText = change.pctText;
                                pctRaw = change.pct;
                            }
                        } else if (isPrice) {
                            valueText = "₹" + formatIndianNumber(current, 2);
                        } else {
                            valueText = formatIndianNumber(current, 2);
                        }

                        if (!isPercentAUM && change.abs !== null) {
                            if (isPrice) {
                                changeText = (change.abs > 0 ? "+₹" : "-₹") + formatIndianNumber(Math.abs(change.abs), 2);
                            } else {
                                changeText = formatCompactNumber(change.abs);
                            }

                            changeRaw = change.abs;
                            pctText = change.pctText;
                            pctRaw = change.pct;
                        }

                        if (change.isNew && !isPercentAUM) {
                            changeText = "NEW (" + formatCompactNumber(current) + ")";
                        }

                        const key = "mmrGenericHover" + monthIndex + "_" + offset;

                        if (cell.dataset[key]) continue;

                        cell.dataset[key] = "1";

                        cell.addEventListener("mouseenter", () => {
                            showGenericPopup(cell, label, groupInfo.month, valueText, changeText, changeRaw, pctText, pctRaw, previousGroup ? "vs " + previousGroup.month : "");
                        });

                        cell.addEventListener("mouseleave", hidePopup);
                    }
                }
            });
        });

        console.log("MMR: Generic table hover popups loaded");
    }

    /* ------------------------------------------------------------------ *
     * Last 30 days: NSE price change + contribution to the fund
     *   Contribution (pp) = latest disclosed % of AUM x 30-day price change
     * ------------------------------------------------------------------ */
    const NSE_HOSTS = ["https://www.nseindia.in", "https://www.nseindia.com"];
    const NSE_PAGE = "/market-data/live-equity-market";
    const NSE_MARKET = "/api/NextApi/apiClient/marketWatchApi?functionName=getIndicesData&symbol=" + encodeURIComponent("NIFTY TOTAL MKT"); // ~750 stocks in one call
    const NSE_QUOTE = "/api/NextApi/apiClient/GetQuoteApi?functionName=";
    const NSE_GAP_MS = 2000;          // at most one NSE request every 2 seconds
    const BIG_MOVE = 35;              // |30D| at or above this: hover says to check for a split / bonus / demerger
    const MIN = 60 * 1000, HOUR = 60 * MIN;
    const GREEN = "#0a7d32", RED = "#d32f2f", GREY = "#999";
    const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
    const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    const signed = (value, decimals = 2) => {
        const text = Math.abs(value).toFixed(decimals);
        return (Number(text) === 0 ? "" : value > 0 ? "+" : "−") + text;
    };
    const nameKey = s => String(s || "").toLowerCase().replace(/&/g, " and ").replace(/\b(the|limited|ltd)\b/g, " ").replace(/[^a-z0-9]/g, "");
    const shortName = s => String(s || "").replace(/\s+(limited|ltd)\.?\s*$/i, "").trim();

    function cacheGet(key) {
        const saved = GM_getValue(key);
        return saved && Date.now() < saved.exp ? saved.data : null;
    }

    function cacheSet(key, data, ttl) {
        GM_setValue(key, { exp: Date.now() + ttl, data });
    }

    function gmGet(url, json = true) {
        return new Promise((resolve, reject) => {
            GM_xmlhttpRequest({
                method: "GET",
                url,
                timeout: 30000,
                headers: { Accept: json ? "application/json, text/plain, */*" : "text/html", Referer: new URL(url).origin + NSE_PAGE },
                onload: r => {
                    if (r.status !== 200) return reject(new Error("NSE HTTP " + r.status));
                    if (!json) return resolve(r.responseText);
                    try { resolve(JSON.parse(r.responseText)); } catch (e) { reject(new Error("NSE did not return data")); }
                },
                onerror: () => reject(new Error("could not reach NSE")),
                ontimeout: () => reject(new Error("NSE timed out"))
            });
        });
    }

    let nextNseSlot = 0;

    async function pacedGet(url, json = true) {
        const start = Math.max(Date.now(), nextNseSlot);
        nextNseSlot = start + NSE_GAP_MS;
        if (start > Date.now()) await sleep(start - Date.now());
        return gmGet(url, json);
    }

    // Same route as the PIT script: your browser's own NSE session, .in first, then .com.
    let nseBase = NSE_HOSTS[0];

    async function nse(path) {
        let lastError;
        for (const base of [nseBase, ...NSE_HOSTS.filter(h => h !== nseBase)]) {
            for (let attempt = 0; attempt < 2; attempt++) {
                try {
                    const data = await pacedGet(base + path);
                    nseBase = base;
                    return data;
                } catch (e) {
                    lastError = e;
                    if (attempt === 0) { try { await pacedGet(base + NSE_PAGE, false); } catch (_) { /* retry anyway */ } }
                }
            }
        }
        throw lastError;
    }

    // { since: "9 Nov", pct: { SYMBOL: 30-day % } }
    async function nseMarket(force) {
        const cached = force ? null : cacheGet("nse30:market");
        if (cached) return cached;
        const json = await nse(NSE_MARKET);
        const stocks = ((json && json.data && json.data.data) || []).filter(x => x && x.series);
        const pct = {};
        stocks.forEach(x => { if (typeof x.perChange30d === "number") pct[x.symbol] = x.perChange30d; });
        if (Object.keys(pct).length < 300) throw new Error("NSE returned no 30-day data");
        const [d, m] = String((stocks.find(x => x.date30dAgo) || {}).date30dAgo || "").split("-");
        const data = { since: d && m ? Number(d) + " " + m : "30 days ago", pct, at: Date.now() };
        cacheSet("nse30:market", data, 30 * MIN);
        return data;
    }

    // For a stock outside the Nifty Total Market list: its own quote page's one-month change.
    // NSE writes 0 where it has no history, so 0 from here means "no data".
    async function nseSingle(symbol) {
        const saved = cacheGet("nse30:one:" + symbol);
        if (saved) return saved.pct;
        const oneMonth = async series => {
            const json = await nse(NSE_QUOTE + "getYearwiseData&symbol=" + encodeURIComponent(symbol + series + "N"));
            return Array.isArray(json) && json[0] ? json[0].one_month_chng_per : undefined;
        };
        let value = await oneMonth("EQ");
        if (value === undefined) {
            const meta = await nse(NSE_QUOTE + "getMetaData&symbol=" + encodeURIComponent(symbol));
            const series = meta && meta.activeSeries && meta.activeSeries[0];
            if (series && series !== "EQ") value = await oneMonth(series);
        }
        const pct = typeof value === "number" && value !== 0 ? value : null;
        cacheSet("nse30:one:" + symbol, { pct }, 6 * HOUR);
        return pct;
    }

    // RupeeVest's own list: "Name | BSE code | NSE symbol", keyed by the code in each company link.
    async function rvSymbols() {
        const cached = cacheGet("rv:symbols");
        if (cached) return cached;
        const r = await fetch("/mf_stock_portfolio/get_search_data_stock", { credentials: "same-origin", headers: { "X-Requested-With": "XMLHttpRequest" } });
        if (!r.ok) throw new Error("RupeeVest stock list HTTP " + r.status);
        const json = await r.json();
        const map = { code: {}, name: {} };
        (json.stock_data_search || []).forEach(x => {
            const symbol = (String(x.stock_search || "").split("|")[2] || "").trim();
            if (!symbol) return;
            map.code[x.fincode] = symbol;
            map.name[nameKey(x.compname)] = symbol;
        });
        if (!Object.keys(map.code).length) throw new Error("RupeeVest stock list is empty");
        cacheSet("rv:symbols", map, 24 * HOUR);
        return map;
    }

    function contributionOf(row) {
        return row.weight !== null && row.pct !== null ? row.weight * row.pct / 100 : null;
    }

    function paintRow(row, scale) {
        const contribution = contributionOf(row);
        const color = v => v > 0 ? GREEN : v < 0 ? RED : "#333";

        row.pctCell.textContent = row.pending ? "…" : row.pct === null ? "—" : signed(row.pct) + "%";
        row.pctCell.style.color = row.pct === null ? GREY : color(row.pct);
        row.pctCell.setAttribute("data-order", row.pct === null ? "" : row.pct);

        row.conCell.setAttribute("data-order", contribution === null ? "" : contribution);
        row.conCell.style.color = contribution === null ? GREY : color(contribution);
        if (contribution === null) {
            row.conCell.textContent = row.pending ? "…" : "—";
            return;
        }
        // Small bar growing left (-) or right (+) from the middle; the biggest mover fills its half.
        const width = scale > 0 ? Math.abs(contribution) / scale * 50 : 0;
        const side = contribution < 0 ? "right" : "left";
        row.conCell.innerHTML = `<strong>${signed(contribution)}</strong><div style="position:relative;height:4px;margin-top:2px;background:#eee;"><div style="position:absolute;top:0;height:4px;${side}:50%;width:${width.toFixed(1)}%;background:${color(contribution)};"></div></div>`;
    }

    function paintRows(rows) {
        const scale = Math.max(0, ...rows.map(r => Math.abs(contributionOf(r) ?? 0)));
        rows.forEach(r => paintRow(r, scale));
    }

    function showContributionPopup(cell, row, info) {
        const line = (label, value, color = "#fff") => `<div style="display:flex;justify-content:space-between;gap:18px;"><span style="opacity:.7;">${label}</span><strong style="color:${color};">${value}</strong></div>`;
        const contribution = contributionOf(row);
        let body;
        if (row.pending) body = "Fetching from NSE…";
        else if (row.pct === null) body = esc(row.reason || "No 30-day price on NSE");
        else {
            body = line("30-day price", signed(row.pct) + "%", valueColor(row.pct));
            if (contribution === null) body += line("Weight", "not held in " + info.month);
            else {
                body += line("Weight (" + info.month + ")", row.weight.toFixed(2) + "%");
                body += line("Contribution", signed(contribution) + " pp", valueColor(contribution));
                if (info.aum !== null) body += line("≈ ₹ effect", (contribution < 0 ? "−" : "+") + formatHoldingValue(info.aum * contribution / 100), valueColor(contribution));
            }
            if (Math.abs(row.pct) >= BIG_MOVE) body += `<div style="margin-top:5px;color:#FFD27B;">Large move: check for a split, bonus or demerger</div>`;
        }
        ensurePopup();
        popup.innerHTML = `<div style="font-weight:700;margin-bottom:5px;">${esc(truncateName(row.name, 30))}</div>${body}<div style="text-align:center;margin-top:6px;padding-top:5px;border-top:1px solid rgba(255,255,255,.18);font-size:11px;opacity:.65;">NSE · ${row.single ? "one-month change" : "since " + esc(info.since)}</div>`;
        popup.style.display = "block";
        positionPopup(cell);
    }

    function contributionBar(table) {
        let bar = document.getElementById("mmr-30d-bar");
        if (!bar) {
            bar = document.createElement("div");
            bar.id = "mmr-30d-bar";
            bar.style.cssText = "margin:6px 0;padding:6px 10px;background:#f6f9fc;border-left:4px solid #2d94e7;font-size:12px;line-height:1.6;color:#333;";
        }
        const anchor = table.closest(".dataTables_wrapper") || table;
        if (bar.nextElementSibling !== anchor) anchor.before(bar);
        return bar;
    }

    function paintBar(table, rows, info) {
        const held = rows.filter(r => r.weight !== null);
        const priced = held.filter(r => r.pct !== null);
        const sum = (list, fn) => list.reduce((total, r) => total + fn(r), 0);
        const total = sum(priced, contributionOf);
        const ranked = priced.slice().sort((a, b) => contributionOf(b) - contributionOf(a));
        const up = ranked.filter(r => contributionOf(r) > 0).slice(0, 3);
        const down = ranked.filter(r => contributionOf(r) < 0).slice(-3).reverse();
        const tag = (r, color) => `<span style="white-space:nowrap;">${esc(shortName(r.name))} <strong style="color:${color};">${signed(contributionOf(r))}</strong></span>`;
        const pending = held.filter(r => r.pending).length;
        const unpriced = held.filter(r => r.pct === null && !r.pending);
        const at = new Date(info.at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

        const bar = contributionBar(table);
        bar.innerHTML =
            `<div><strong>Last 30 days (since ${esc(info.since)}):</strong> stocks added <strong style="font-size:14px;color:${total < 0 ? RED : GREEN};">${signed(total)} pp</strong> to the fund ` +
            `<span style="color:#777;" title="Contribution = ${esc(info.month)} weight x NSE 30-day price change. Assumes holdings have not changed since ${esc(info.month)}. Leaves out dividends, cash, debt and other non-equity holdings.">(estimate ⓘ)</span> · ` +
            `covers ${sum(priced, r => r.weight).toFixed(1)}% of AUM, out of ${sum(held, r => r.weight).toFixed(1)}% in stocks` +
            (pending ? ` · <span style="color:#777;">fetching ${pending} more…</span>` : "") +
            (unpriced.length ? ` · <span style="color:#777;border-bottom:1px dotted #999;" title="${esc(unpriced.map(r => r.name + " (" + r.weight.toFixed(2) + "%): " + (r.reason || "no price")).join("\n"))}">${unpriced.length} without a price</span>` : "") +
            ` · <span style="color:#777;">NSE ${esc(at)}</span> <a href="#" data-mmr30="refresh" style="font-size:12px;">Refresh</a></div>` +
            (up.length ? `<div><span style="color:${GREEN};">▲ Helped:</span> ${up.map(r => tag(r, GREEN)).join(" · ")}</div>` : "") +
            (down.length ? `<div><span style="color:${RED};">▼ Hurt:</span> ${down.map(r => tag(r, RED)).join(" · ")}</div>` : "");
    }

    function barMessage(table, html) {
        contributionBar(table).innerHTML = html;
    }

    // Adds the two cells to every row. The site's table plugin is re-started around it so that
    // sorting and searching work on the new columns too.
    function addContributionCells(table, info) {
        const $ = page.jQuery;
        let order = [[1, "desc"]], search = "", live = false;
        try {
            live = !!($ && $.fn.dataTable && $.fn.dataTable.isDataTable(table));
            if (live) {
                const api = $(table).DataTable();
                order = Array.from(api.order(), o => [o[0], o[1]]);
                search = api.search();
                api.destroy();
            }
        } catch (e) { live = false; console.log("MMR: table plugin not restarted:", e.message); }

        const cellStyle = "text-align:right !important;white-space:nowrap;";
        const [top, sub] = table.querySelectorAll("thead tr");
        const groupHead = document.createElement("th");
        groupHead.colSpan = 2;
        groupHead.innerHTML = `Last 30 days<br><span class="m1aum">since ${esc(info.since)}</span>`;
        top.appendChild(groupHead);
        // The site holds every two-column group at 200px, which would squeeze Company: let them shrink.
        top.querySelectorAll("th[colspan='2']").forEach(th => {
            th.style.setProperty("min-width", "0", "important");
            th.style.setProperty("width", "160px", "important");
        });
        sub.querySelectorAll("th").forEach(th => { th.style.width = ""; });
        top.children[0].style.width = "";
        ["30D change", "Contribution (pp)"].forEach(text => {
            const th = document.createElement("th");
            th.textContent = text;
            sub.appendChild(th);
        });

        const rows = [];
        table.querySelectorAll("tbody tr").forEach(tr => {
            if (tr.children.length < 3) return;
            const link = tr.children[0].querySelector("a[href*='Mutual-Fund-Holdings/']");
            const row = {
                name: tr.children[0].textContent.replace(/\s+/g, " ").trim(),
                code: link ? (link.getAttribute("href").match(/Mutual-Fund-Holdings\/(\d+)/i) || [])[1] : null,
                weight: parseNumber(tr.children[info.weightCol].textContent),
                pct: null, pending: false, reason: ""
            };
            row.pctCell = document.createElement("td");
            row.conCell = document.createElement("td");
            [row.pctCell, row.conCell].forEach(cell => {
                cell.style.cssText = cellStyle;
                cell.addEventListener("mouseenter", () => showContributionPopup(cell, row, info));
                cell.addEventListener("mouseleave", hidePopup);
                tr.appendChild(cell);
            });
            rows.push(row);
        });

        const startPlugin = () => {
            if (!live) return;
            try {
                // Numbers sort as numbers; rows with no figure always stay at the bottom.
                const blank = v => (v === "" || v === null ? 1 : 0);
                const types = $.fn.dataTable.ext.type.order;
                types["mmr-num-asc"] = (a, b) => blank(a) - blank(b) || a - b;
                types["mmr-num-desc"] = (a, b) => blank(a) - blank(b) || b - a;
                $(table).DataTable({
                    paging: false, ordering: true, info: true, searching: true, order, search: { search },
                    autoWidth: false,
                    columnDefs: [{ targets: [-1, -2], type: "mmr-num", orderSequence: ["desc", "asc"] }]
                });
                const box = document.querySelector("#" + table.id + "_filter input");
                if (box) box.placeholder = "Search Here";
            } catch (e) { live = false; console.log("MMR: could not restart the table plugin:", e.message); }
        };

        const refreshPlugin = () => {
            if (!live) return;
            try { $(table).DataTable().rows().invalidate("dom").draw(false); } catch (e) { console.log("MMR: sort refresh failed:", e.message); }
        };

        return { rows, startPlugin, refreshPlugin };
    }

    let contributionRun = 0;
    const decorated = new WeakMap(); // table -> { rows, info, refreshPlugin }

    async function addContribution(table, force = false) {
        if (!table) return;
        const run = ++contributionRun;
        const stale = () => run !== contributionRun || !table.isConnected;
        const { groups } = getMonthGroups(table);
        if (!groups.length) return;

        let state = decorated.get(table);
        if (!state) barMessage(table, "Loading NSE 30-day prices…");

        let market, symbols;
        try {
            [market, symbols] = await Promise.all([nseMarket(force), rvSymbols()]);
        } catch (e) {
            if (stale()) return;
            console.log("MMR: 30-day data failed:", e.message);
            barMessage(table, `30-day contribution not available: <strong>${esc(e.message)}</strong>. Open <a href="${nseBase + NSE_PAGE}" target="_blank" rel="noopener" style="font-size:12px;">NSE’s market page</a> once in this browser, then <a href="#" data-mmr30="refresh" style="font-size:12px;">try again</a>.`);
            return;
        }
        if (stale()) return;

        const info = { since: market.since, at: market.at, month: groups[0].month, aum: groups[0].aum, weightCol: groups[0].start };
        const first = !state;
        if (first) {
            state = { info, ...addContributionCells(table, info) };
            decorated.set(table, state);
        } else Object.assign(state.info, info);
        const rows = state.rows;

        rows.forEach(row => {
            row.symbol = (row.code && symbols.code[row.code]) || symbols.name[nameKey(row.name)] || null;
            const pct = row.symbol ? market.pct[row.symbol] : undefined;
            row.pct = pct === undefined ? null : pct;
            row.single = false;
            row.reason = row.symbol ? "" : "Not matched to an NSE stock";
            row.pending = row.pct === null && !!row.symbol && row.weight !== null;
        });

        const repaint = () => { paintRows(rows); paintBar(table, rows, state.info); };
        paintRows(rows);
        if (first) state.startPlugin(); else state.refreshPlugin();
        paintBar(table, rows, state.info);
        if (document.getElementById("mmr-fund-watermark")) createFundWatermark(); // column widths moved
        console.log("MMR: 30-day contribution added");

        const queue = rows.filter(r => r.pending).sort((a, b) => b.weight - a.weight);
        for (const row of queue) {
            try {
                row.pct = await nseSingle(row.symbol);
                row.single = true;
                if (row.pct === null) row.reason = "NSE has no one-month change for " + row.symbol;
            } catch (e) {
                row.reason = "NSE request failed (" + e.message + ")";
            }
            row.pending = false;
            if (stale()) return;
            repaint();
        }
        if (queue.length) state.refreshPlugin();
    }

    document.addEventListener("click", event => {
        const link = event.target.closest && event.target.closest("[data-mmr30='refresh']");
        if (!link) return;
        event.preventDefault();
        addContribution(document.getElementById("stock_ret_data_1"), true);
    });

    let resizeTimer = null;

    window.addEventListener("resize", () => {
        clearTimeout(resizeTimer);

        resizeTimer = setTimeout(() => {
            if (document.getElementById("mmr-fund-watermark")) createFundWatermark();
            hidePopup();
        }, 150);
    });

    function setupPage() {
        createFundWatermark();

        const holdingsTable = addShareHoverPopups();

        addAUMSummaryHover(holdingsTable);
        addGenericTableHovers(holdingsTable);
        addContribution(holdingsTable);
    }

    const equityTable = () => document.getElementById("stock_ret_data_1");

    // RupeeVest redraws the table whenever another fund is loaded: set the new one up too.
    function watchForNewTable(current) {
        const box = document.getElementById("main_table_data");
        if (!box) return;
        let timer = null;
        new MutationObserver(() => {
            const table = equityTable();
            if (!table || table === current) return;
            current = table;
            clearTimeout(timer);
            timer = setTimeout(setupPage, 300);
        }).observe(box, { childList: true });
    }

    const startedAt = Date.now();

    const waitForFunction = setInterval(() => {
        if (typeof page.genrate_tracker !== "function") return;

        // RupeeVest first loads a random default fund. Let it finish, so it cannot replace ours afterwards.
        if (!equityTable() && Date.now() - startedAt < 8000) return;

        clearInterval(waitForFunction);

        const defaultTable = equityTable();

        console.log("MMR: Calling genrate_tracker:", code);
        page.genrate_tracker(code);

        const calledAt = Date.now();

        const waitForFund = setInterval(() => {
            const fundName = document.getElementById("name_fund");
            const searchBox = document.getElementById("srch-term");
            const table = equityTable();
            const ready = table && table !== defaultTable && table.classList.contains("dataTable");

            if (!fundName || !searchBox || fundName.innerText.trim() === "") return;
            if (!ready && Date.now() - calledAt < 20000) return;

            clearInterval(waitForFund);
            watchForNewTable(ready ? table : defaultTable);

            if (!ready) {
                console.log("MMR: The fund's table did not load");
                return;
            }

            setTimeout(() => {
                searchBox.scrollIntoView({
                    behavior: "instant",
                    block: "start"
                });

                window.scrollBy(0, -8);

                setupPage();
            }, 300);
        }, 100);
    }, 200);
})();
