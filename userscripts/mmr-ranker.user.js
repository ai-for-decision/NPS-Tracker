// ==UserScript==
// @name         MMR Ranker
// @namespace    https://www.rupeevest.com/
// @version      6.2
// @description  Autofills MMR screener groups using RupeeVest's native controls, shows your chosen columns, then runs the native query once so the original table, sorting, Compare and Download remain intact.
// @match        https://www.rupeevest.com/Mutual-Funds-India/Screener*
// @grant        none
// @run-at       document-idle
// ==/UserScript==

(function(){
"use strict";

// ======================= YOUR COLUMNS: edit these two lists =======================
// Up to 8, RupeeVest's own limit. They appear in RupeeVest's fixed left-to-right order.
// Copy names from the menu below. Example: swap "Mid Cap","Small Cap" for "Avg Market Cap".
const COLUMNS=["1M","3M","6M","1Y","2Y","Turnover","Mid Cap","Small Cap"];

// Always-on RupeeVest columns to hide. Can be "Category" and/or "Rating". Use [] to show both.
const HIDE=["Category","Rating"];

// A group can have its own set: add  columns:["1Y","3Y","Avg Market Cap"]  inside that group's { } below.

// Menu: name you type -> RupeeVest's own name in "Choose Columns"
const MENU={
    "1M":"Return (1 mo)","3M":"Return (3 mo)","6M":"Return (6 mo)","1Y":"Return (1 yr)","2Y":"Return (2 yrs)","3Y":"Return (3 yrs)","5Y":"Return (5 yrs)","10Y":"Return (10 yrs)",
    "Turnover":"Turnover Ratio (%)","Avg Market Cap":"Avg. Market Cap (in ₹ cr)","Large Cap":"Large Cap (%)","Mid Cap":"Mid Cap (%)","Small Cap":"Small Cap (%)","Stocks":"No. of Stocks","Top Sector":"Highest Sector Allocation",
    "AUM":"AUM (in ₹ cr)","Expense Ratio":"Expense Ratio (%)","Exit Load":"Exit Load (%)","Fund Type":"Fund Type","Inception":"Inception Date","Benchmark":"Benchmark Index","NAV":"NAV","52W High":"52 Week High (NAV)","52W Low":"52 Week Low (NAV)",
    "PE":"PE Ratio","PB":"PB Ratio","Alpha":"Alpha","Sharpe":"Sharpe","Sortino":"Sortino","Beta":"Beta","Std Dev":"Standard Deviation",
    "Avg Maturity":"Average Maturity (in yrs)","Mod Duration":"Modified Duration (in yrs)","YTM":"Yield To Maturity (%)"
};
// ==================================================================================

const groups={
    focused:{category:"Equity : Focused",amcs:["Axis Mutual Fund","Invesco Mutual Fund","SBI Mutual Fund","Bandhan Mutual Fund"]},
    largemid:{category:"Equity : Large & Mid Cap",amcs:["Axis Mutual Fund","Bajaj Finserv Mutual Fund"]},
    midcap:{category:"Equity : Mid Cap",amcs:["Axis Mutual Fund","Invesco Mutual Fund","HSBC Mutual Fund"]},
    smallcap:{category:"Equity : Small Cap",amcs:["Axis Mutual Fund","Trust Mutual Fund","Quantum Mutual Fund","Bandhan Mutual Fund"]},
    flexicap:{category:"Equity : Flexi Cap",amcs:["PPFAS Mutual Fund","Helios Mutual Fund"]},
    multiasset:{category:"Hybrid : Multi Asset Allocation",amcs:["Quant Mutual Fund","DSP Mutual Fund","HSBC Mutual Fund"]},
    innovation:{category:"Equity : Thematic",amcs:["Axis Mutual Fund","SBI Mutual Fund","UTI Mutual Fund","Union Mutual Fund", "Bandhan Mutual Fund"]}
};

groups.flexi=groups.flexicap;
groups.lm=groups.largemid;
groups.mid=groups.midcap;
groups.small=groups.smallcap;
groups.multi=groups.multiasset;
groups.innov=groups.innovation;

const groupName=new URLSearchParams(location.search).get("group");
const config=groups[groupName];
if(!config)return;

const norm=text=>String(text||"").replace(/\s+/g," ").trim().toLowerCase();
const checkboxes=()=>Array.from(document.querySelectorAll('input[type="checkbox"]'));

function checkboxTexts(input){
    const values=[];

    if(input.id){
        try{
            const label=document.querySelector(`label[for="${CSS.escape(input.id)}"]`);
            if(label)values.push(label.textContent);
        }catch(e){}
    }

    const label=input.closest("label");
    if(label)values.push(label.textContent);
    if(input.nextElementSibling)values.push(input.nextElementSibling.textContent);
    if(input.previousElementSibling)values.push(input.previousElementSibling.textContent);

    let node=input.parentElement;
    for(let i=0;i<3&&node;i++,node=node.parentElement){
        const text=node.innerText||node.textContent||"";
        if(text.length<=160)values.push(text);
    }

    return [...new Set(values.map(norm).filter(Boolean))];
}

function findCheckbox(text){
    const wanted=norm(text);
    return checkboxes().find(input=>checkboxTexts(input).some(value=>value===wanted||value.startsWith(wanted+" ")))||null;
}

function findMasterNear(text){
    const anchor=findCheckbox(text);
    if(!anchor)return null;

    let node=anchor.parentElement;
    for(let i=0;i<8&&node;i++,node=node.parentElement){
        const candidates=Array.from(node.querySelectorAll('input[type="checkbox"]'));
        const master=candidates.find(input=>input!==anchor&&checkboxTexts(input).some(value=>value==="all"||value==="select all"));
        if(master)return master;
    }
    return null;
}

function lowestCommonAncestor(elements){
    const valid=elements.filter(Boolean);
    if(!valid.length)return null;

    let node=valid[0].parentElement;
    while(node){
        if(valid.every(element=>node.contains(element)))return node;
        node=node.parentElement;
    }
    return null;
}

function categoryContainer(){
    return lowestCommonAncestor([
        findCheckbox(config.category),
        findCheckbox("Equity : Large Cap")
    ]);
}

function clearCategories(){
    const target=findCheckbox(config.category);
    const container=categoryContainer();
    if(!target||!container)return false;

    Array.from(container.querySelectorAll('input[type="checkbox"]'))
        .filter(input=>input.checked&&input!==target)
        .forEach(input=>input.click());

    if(!target.checked)target.click();
    return true;
}

function clearFundHouses(){
    const master=findMasterNear(config.amcs[0]);
    if(!master)return false;

    if(master.checked)master.click();
    else{
        master.click();
        master.click();
    }
    return true;
}

function selectFundHouses(){
    for(const name of config.amcs){
        const input=findCheckbox(name);
        if(!input){
            console.error("MMR: AMC not found:",name);
            return false;
        }
        if(!input.checked)input.click();
    }
    return true;
}

function setFundType(){
    const open=findCheckbox("Open Ended");
    const closed=findCheckbox("Closed Ended");
    const interval=findCheckbox("Interval");
    if(!open)return false;

    if(closed?.checked)closed.click();
    if(interval?.checked)interval.click();
    if(!open.checked)open.click();
    return true;
}

function verifyState(){
    const category=findCheckbox(config.category);
    const open=findCheckbox("Open Ended");
    const amcs=config.amcs.map(name=>findCheckbox(name));

    const state={
        group:groupName,
        category:[config.category,!!category?.checked],
        fundType:["Open Ended",!!open?.checked],
        amcs:config.amcs.map((name,index)=>[name,!!amcs[index]?.checked])
    };

    console.log("MMR final filter state:",state);
    return !!category?.checked&&!!open?.checked&&amcs.every(input=>input?.checked);
}

// Columns: find each one's tick-box by name, then hand RupeeVest the list it draws the table from.
function columnIds(){
    const boxes=Array.from(document.querySelectorAll("input.cbx"));
    const ids=[],problems=[];

    (config.columns||COLUMNS).forEach(name=>{
        const key=Object.keys(MENU).find(item=>norm(item)===norm(name));
        const wanted=norm(key?MENU[key]:name);
        const box=boxes.find(input=>norm(input.closest("label")?.textContent)===wanted);
        if(!box)problems.push(`"${name}" is not a RupeeVest column`);
        else if(!ids.includes(box.id)){
            if(ids.length<8)ids.push(box.id);
            else problems.push(`"${name}" left out: RupeeVest allows 8`);
        }
    });

    if(problems.length)showProblem(problems.join(" · "));
    return ids;
}

function showProblem(text){
    console.error("MMR columns:",text);
    const note=document.createElement("div");
    note.id="mmr-ranker-note";
    note.textContent="MMR Ranker columns: "+text;
    note.title="Click to close";
    note.style.cssText="position:fixed;left:16px;bottom:16px;z-index:99999;max-width:420px;padding:10px 14px;border-radius:8px;background:#7a1f1f;color:#fff;font:13px/1.4 sans-serif;cursor:pointer";
    note.onclick=()=>note.remove();
    document.getElementById("mmr-ranker-note")?.remove();
    document.body.appendChild(note);
}

function applyColumns(){
    if(!Array.isArray(window.column_limit)||typeof window.get_selected_item!=="function"){
        showProblem("RupeeVest changed its column picker, so its own columns are shown");
        return;
    }

    const ids=columnIds();
    if(!ids.length)return;

    const before=window.column_limit;
    window.column_limit=ids;
    // RupeeVest's own redraw skips columns 32-38, so clear anything that was showing first.
    before.forEach(id=>{
        const box=document.getElementById(id);
        if(box)box.checked=false;
        document.querySelectorAll(`#screener_table tr > *:nth-child(${Number(id)})`).forEach(cell=>{cell.style.display="none";});
    });
    window.get_selected_item();
}

function hideFixedColumns(){
    const position={category:3,rating:4};
    const rules=HIDE.map(name=>position[norm(name)]).filter(Boolean).map(n=>`#screener_table tr > *:nth-child(${n}):not([colspan]){display:none!important}`);
    if(!rules.length||document.getElementById("mmr-ranker-style"))return;
    const style=document.createElement("style");
    style.id="mmr-ranker-style";
    style.textContent=rules.join("\n");
    document.head.appendChild(style);
}

// "Reset All" in Choose Columns brings your columns back instead of RupeeVest's.
document.addEventListener("click",event=>{
    if(event.target.closest&&event.target.closest(".reset_column"))setTimeout(applyColumns,0);
});

function runNativeQueryOnce(){
    const nativeQueryRun=window.query_run;
    if(typeof nativeQueryRun!=="function"){
        console.error("MMR: query_run() is not available.");
        return;
    }

    window.query_run=function(){};
    let ok=false;

    try{
        if(!clearCategories()){
            console.error("MMR: Could not reset category.");
            return;
        }
        if(!setFundType()){
            console.error("MMR: Could not set Open Ended.");
            return;
        }
        if(!clearFundHouses()){
            console.error("MMR: Could not reset Fund Houses.");
            return;
        }
        if(!selectFundHouses())return;
        ok=verifyState();
    }finally{
        window.query_run=nativeQueryRun;
    }

    if(!ok){
        console.error("MMR: Filter state verification failed.");
        return;
    }

    hideFixedColumns();
    applyColumns();

    console.log("MMR: Calling native query_run() once for",groupName);
    nativeQueryRun();
}

let attempts=0;
const timer=setInterval(()=>{
    attempts++;

    const ready=
        typeof window.query_run==="function"&&
        !!findCheckbox(config.category)&&
        !!findCheckbox("Equity : Large Cap")&&
        !!findCheckbox("Open Ended")&&
        config.amcs.every(name=>!!findCheckbox(name))&&
        !!findMasterNear(config.amcs[0]);

    if(ready){
        clearInterval(timer);
        console.log("MMR: Controls ready. Preparing",groupName);
        runNativeQueryOnce();
        return;
    }

    if(attempts>=150){
        clearInterval(timer);
        console.error("MMR: Required RupeeVest controls not found.",{
            queryRun:typeof window.query_run==="function",
            category:!!findCheckbox(config.category),
            largeCap:!!findCheckbox("Equity : Large Cap"),
            openEnded:!!findCheckbox("Open Ended"),
            fundHouseMaster:!!findMasterNear(config.amcs[0]),
            amcs:config.amcs.map(name=>[name,!!findCheckbox(name)])
        });
    }
},100);

})();
