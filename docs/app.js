"use strict";

const $ = id => document.getElementById(id);
const viewConfig = {
  filings: { tab: "Recent filings", note: "Sorted by SEC acceptance time, newest first. All times Eastern.", filter: "All forms", search: "Search company or accession number" },
  guidance: { tab: "Guidance", note: "Full-year revenue ranges extracted from the current public snapshot.", filter: "All revisions", search: "Search company or fiscal year" },
  examples: { tab: "Historical examples", note: "Verified historical examples with the source filings used to compare guidance.", filter: "All revisions", search: "Search company or fiscal year" }
};
const directionText = { up: "Raised", down: "Lowered", unchanged: "Unchanged", range_only: "Range only" };
const basisText = { explicit: "Prior range stated in this filing", observed: "Compared with an earlier filing", range_only: "Current range only" };
const colors = ["#28563f", "#6a8965", "#a0b490", "#c4ceac", "#dddcca"];
const pageSize = 8;
const narrow = matchMedia("(max-width:680px)");
const state = Object.fromEntries(Object.keys(viewConfig).map(key => [key, { query: "", filter: "", page: 0, selected: "" }]));
const dateET = new Intl.DateTimeFormat("en-US", {timeZone:"America/New_York",month:"short",day:"numeric",year:"numeric"});
const clockET = new Intl.DateTimeFormat("en-US", {timeZone:"America/New_York",hour:"numeric",minute:"2-digit",hour12:true});
const units = new Intl.NumberFormat("en-US",{maximumFractionDigits:10});
let data = null;
let current = "filings";
let requestInFlight = false;

function el(tag,text,cls) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (cls) element.className = cls;
  return element;
}
function timeET(text) {
  if (!text || !Number.isFinite(Date.parse(text))) return "Not recorded";
  return dateET.format(new Date(text)) + ", " + clockET.format(new Date(text)) + " ET";
}
function moneyBand(lo,hi) {
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return "Not available";
  const largest = Math.max(Math.abs(lo), Math.abs(hi));
  const [unit, suffix] = largest >= 1e9 ? [1e9, "B"] : largest >= 1e6 ? [1e6, "M"] : largest >= 1e3 ? [1e3, "K"] : [1, ""];
  const amount = value => "$" + units.format(value / unit) + suffix;
  return lo === hi ? amount(lo) : amount(lo) + "–" + amount(hi);
}
function midpointRevision(row) {
  if (![row.old_low,row.old_high,row.low,row.high].every(Number.isFinite)) return "";
  const old = (row.old_low+row.old_high)/2;
  if (old <= 0) return "";
  const pct = 100*((row.low+row.high)/2-old)/old;
  return new Intl.NumberFormat("en-US",{signDisplay:"exceptZero",maximumFractionDigits:2}).format(pct) + "%";
}
function officialLink(url,label,cls) {
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== "https:" || !["www.sec.gov","sec.gov"].includes(parsed.hostname)) return null;
    const a = el("a",label,cls);
    a.href=parsed.href; a.rel="noopener noreferrer"; a.target="_blank";
    return a;
  } catch { return null; }
}
function textRow(dl,name,value) {
  const line=el("div");
  line.append(el("dt",name),el("dd",value)); dl.append(line);
}
function rowId(row) { return current === "filings" ? row.accession : row.id; }

function renderOverview() {
  $("generated-at").textContent = timeET(data.generated_at);
  $("generated-at").dateTime = data.generated_at || "";
  $("generated-at").title = "Last successful SEC poll: " + timeET(data.latest_poll_at);
  const tally = new Map();
  for (const item of data.filings) {
    const form = item.form || "Other";
    tally.set(form,(tally.get(form)||0)+1);
  }
  const groups = [...tally].sort((a,b)=>b[1]-a[1]);
  if (groups.length > 4) groups.splice(4,Infinity,["Other",groups.slice(4).reduce((sum,[,n])=>sum+n,0)]);
  $("filing-total").textContent = data.filings.length;
  const bar=$("distribution-bar"), legend=$("distribution-legend"); bar.replaceChildren(); legend.replaceChildren();
  groups.forEach(([label,count],i)=>{
    const segment=el("span"); segment.style.flex=String(count); segment.style.background=colors[i]; bar.append(segment);
    const li=el("li"), swatch=el("i"); swatch.style.background=colors[i];
    li.append(swatch,document.createTextNode(label+" "+count)); legend.append(li);
  });
  const v=data.validation||{}, metrics=$("metrics");
  metrics.replaceChildren();
  $("validation-note").textContent = Number.isFinite(v.holdout_filings) ? "Tested on "+v.holdout_filings+" held-out earnings releases." : "Tested against held-out earnings releases.";
  for (const [label,n,d] of [["Range precision",v.correct_ranges,v.reported_ranges],["Range recall",v.correct_ranges,v.total_ranges],["Complete revisions identified",v.correct_changes,v.total_changes]]) {
    const cell=el("div"), val=Number.isFinite(n)&&d>0 ? (100*n/d).toFixed(1)+"%" : "—";
    const number=el("dd",val); number.title=n+" / "+d;
    cell.append(el("dt",label),number); metrics.append(cell);
  }
}

function renderFilters() {
  const def=viewConfig[current], cur=state[current], select=$("filter");
  $("workspace-panel").setAttribute("aria-labelledby","tab-"+current);
  for (const name of Object.keys(viewConfig)) {
    const tab=$("tab-"+name);tab.setAttribute("aria-selected",String(name===current));tab.tabIndex=name===current ? 0 : -1;
  }
  $("view-note").textContent=def.note;
  $("search").placeholder=narrow.matches ? "Search" : def.search; $("search").value=cur.query; $("search").setAttribute("aria-label",def.search);
  $("filter-label").textContent=current==="filings"?"Filter by form":"Filter by revision";
  const all=el("option",def.filter);all.value="";select.replaceChildren(all);
  const choices=current==="filings"
    ? [...new Set((data?.filings||[]).map(r=>r.form).filter(Boolean))].sort().map(key=>[key,key])
    : Object.entries(directionText);
  for (const [value,label] of choices) { const opt=el("option",label);opt.value=value;select.append(opt); }
  if (!choices.some(([value])=>value===cur.filter)) cur.filter="";
  select.value=cur.filter;
}
function showDetail(row) {
  const detail=$("inspector");detail.replaceChildren();
  const heading=el("div",undefined,"report-head");
  heading.append(el("span",current==="filings"?"Filing details":current==="examples"?"Historical example":"Guidance details"));
  const back=el("button","Back to list","back-list");back.type="button";back.addEventListener("click",()=>{
    const target=document.querySelector("tr.selected button")||$("search");target.focus();target.scrollIntoView({block:"center"});
  });
  if (row) heading.append(back);
  detail.append(heading);
  if (!row) { detail.append(el("p","Select a record to see the source filing and its details.","muted")); return; }
  detail.append(el("h2",row.company || "Unidentified issuer"));
  const dl=el("dl");detail.append(dl);
  if (current==="filings") {
    textRow(dl,"Form",row.form || "Not recorded");
    textRow(dl,"SEC accepted",timeET(row.accepted_at));
    textRow(dl,"First seen by collector",timeET(row.first_seen_at));
    textRow(dl,"Accession number",row.accession || "Not recorded");
  } else {
    textRow(dl,"Fiscal year","FY "+row.fiscal_year);
    textRow(dl,"Revision",directionText[row.direction]||"Unverified");
    textRow(dl,"Prior range",moneyBand(row.old_low,row.old_high));
    textRow(dl,"Current range",moneyBand(row.low,row.high));
    const change=midpointRevision(row);if (change) textRow(dl,"Midpoint change",change);
    textRow(dl,"Comparison basis",basisText[row.basis] || "Not recorded");
    textRow(dl,"SEC accepted",timeET(row.accepted_at));
    if (row.evidence) {
      const evidence=el("div",undefined,"evidence");
      evidence.append(el("h3","Filing excerpt"),el("blockquote",row.evidence));detail.append(evidence);
    }
  }
  const source=officialLink(row.sec_url,"Read SEC filing","source-btn");if(source) detail.append(source);
  const prior=officialLink(row.prior_sec_url,"Prior SEC filing","prior-link");if(prior) detail.append(prior);
  const issuer = /^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\/(\d+)\//i.exec(row.sec_url || "");
  if (issuer) {
    const link = el("a", "Find this issuer’s stock", "stock-profile-link");
    link.href = "./stocks.html?" + new URLSearchParams({cik:issuer[1], q:row.company || ""});
    detail.append(link);
  }
}
function filteredRows() {
  const cur=state[current], q=cur.query.toLocaleLowerCase().trim();
  return [...data[current]].filter(r=>{
    const filterValue=current==="filings"?r.form:r.direction;
    const words=[r.company,r.accession,r.form,r.fiscal_year, directionText[r.direction]];
    return (!cur.filter||cur.filter===filterValue)&&(!q||words.filter(x=>x!=null).join(" ").toLocaleLowerCase().includes(q));
  }).sort((a,b)=>String(b.accepted_at||"").localeCompare(String(a.accepted_at||"")));
}
function paintList() {
  if (!data) return;
  const rows=filteredRows(),cur=state[current], count=rows.length;
  cur.page=Math.min(cur.page,Math.max(0,Math.ceil(count/pageSize)-1));
  const start=cur.page*pageSize,visible=rows.slice(start,start+pageSize);
  const chosen=visible.find(r=>rowId(r)===cur.selected)||visible[0];cur.selected=chosen?rowId(chosen):"";
  const wrap=$("list-wrap");wrap.replaceChildren();wrap.setAttribute("aria-busy","false");
  function activate(row, moveFocus=false) {
    cur.selected=rowId(row);
    for (const tr of wrap.querySelectorAll("tbody tr")) {
      const selected=tr.dataset.id===cur.selected;tr.classList.toggle("selected",selected);
      tr.querySelector("button").setAttribute("aria-pressed",String(selected));
    }
    showDetail(row);
    if (moveFocus&&narrow.matches) {
      $("inspector").focus({preventScroll:true});$("inspector").scrollIntoView({block:"start"});
    } else $("status").textContent="Selected "+row.company;
  }
  if (visible.length) {
    const table=el("table"),head=el("thead"), hr=el("tr");
    table.setAttribute("aria-label",viewConfig[current].tab);
    for (const title of ["Company",current==="filings"?"Form":"Revision","Accepted (ET)"]) {
      const th=el("th",title);th.scope="col";hr.append(th);
    }
    head.append(hr);const body=el("tbody");
    for (const row of visible) {
      const tr=el("tr"),company=el("td"),tag=el("td"),btn=el("button",row.company||"Unidentified issuer","company-btn");
      const id=rowId(row);tr.dataset.id=id;
      btn.type="button";btn.title=row.company;btn.setAttribute("aria-pressed",String(id===cur.selected));
      btn.setAttribute("aria-controls","inspector");company.append(btn);
      tr.classList.toggle("selected",id===cur.selected);
      tag.append(current==="filings"?el("span",row.form,"label"):el("span",directionText[row.direction]||"Unverified","label "+(directionText[row.direction]?row.direction:"")));
      const accepted = el("td");
      if (row.accepted_at && Number.isFinite(Date.parse(row.accepted_at))) {
        const instant = new Date(row.accepted_at);
        const stamp = el("time",undefined,"table-time");
        stamp.dateTime=row.accepted_at;
        stamp.append(el("span",dateET.format(instant)), el("span",clockET.format(instant)));
        accepted.append(stamp);
      } else accepted.textContent="Not recorded";
      tr.append(company,tag,accepted);
      tr.addEventListener("click",()=>activate(row,true));body.append(tr);
    }
    table.append(head,body);wrap.append(table);
  } else {
    const empty=el("div",undefined,"empty");
    const searching=Boolean(cur.query || cur.filter);
    empty.append(el("strong",searching?"No matching records":current==="guidance"?"No guidance candidates in this snapshot":"No records available"));
    if (searching) empty.append(document.createTextNode("Try a different term or clear the filter."));
    else if (current==="guidance") {
      const examples=el("button","Explore verified historical examples","prior-link");examples.type="button";
      examples.addEventListener("click",()=>{switchTab("examples");$("tab-examples").focus();});empty.append(examples);
    }
    wrap.append(empty);
  }
  $("count").textContent=count ? (start+1)+"–"+(start+visible.length)+" of "+count : "0 records";
  $("prev").disabled=cur.page<=0;$("next").disabled=start+visible.length>=count;showDetail(chosen);
}
function switchTab(key) {
  if (!Object.hasOwn(viewConfig,key)) return;
  current=key;renderFilters();paintList();
}
narrow.addEventListener("change", () => { $("search").placeholder=narrow.matches ? "Search" : viewConfig[current].search; });
for (const tab of document.querySelectorAll("[role=tab]")) {
  tab.addEventListener("click",()=>switchTab(tab.dataset.tab));
  tab.addEventListener("keydown",e=>{
    const keys=Object.keys(viewConfig),i=keys.indexOf(current);
    const next={ArrowRight:keys[(i+1)%keys.length],ArrowLeft:keys[(i+keys.length-1)%keys.length],Home:keys[0],End:keys.at(-1)}[e.key];
    if (next) {e.preventDefault();switchTab(next);$("tab-"+next).focus();}
  });
}
$("search").addEventListener("input",e=>{Object.assign(state[current],{query:e.target.value,page:0});paintList();});
$("filter").addEventListener("change",e=>{Object.assign(state[current],{filter:e.target.value,page:0});paintList();});
$("prev").addEventListener("click",()=>{state[current].page--;paintList();});
$("next").addEventListener("click",()=>{state[current].page++;paintList();});
function markCurrentSection() {
  const nav = document.querySelector(".site-nav");
  const filings = ["#filing-monitor", "#workspace", "#method"].includes(location.hash);
  const rankingsLink = nav.querySelector('a[href$="#rankings"]');
  const filingsLink = nav.querySelector('a[href$="#filing-monitor"]');
  if (!rankingsLink || !filingsLink) return;
  (filings ? rankingsLink : filingsLink).removeAttribute("aria-current");
  (filings ? filingsLink : rankingsLink).setAttribute("aria-current", "location");
}
markCurrentSection();
window.addEventListener("hashchange", markCurrentSection);
const pgHost = location.hostname.match(/^([a-z0-9-]+)\.github\.io$/i), project = location.pathname.split("/")[1];
if (pgHost && /^[a-zA-Z0-9_.-]+$/.test(project)) {
  $("repo-link").href="https://github.com/"+pgHost[1]+"/"+project;
  $("repo-link").hidden=false;
}
async function loadSnapshot() {
  if (requestInFlight) return;
  requestInFlight=true;$("refresh").disabled=true;
  try {
    const response=await fetch("./data/v1/snapshot.json",{cache:"no-cache"});
    if (!response.ok) throw new Error("snapshot");
    const fresh=await response.json();
    if (fresh.schema_version!==1 || !["filings","guidance","examples"].every(k=>Array.isArray(fresh[k]))) throw new Error("format");
    data=fresh;renderOverview();renderFilters();paintList();$("status").className="sr-only";$("status").textContent="Public snapshot loaded.";
  } catch {
    if (!data) {
      $("generated-at").textContent="Unavailable";
      const err=el("div",undefined,"empty");err.append(el("strong","Unable to load the public snapshot"),document.createTextNode("Check your connection and reload the snapshot."));
      $("list-wrap").replaceChildren(err);$("list-wrap").setAttribute("aria-busy","false");showDetail(null);
    }
    $("status").textContent="Refresh failed. Please try again.";
    if (data) $("status").className="refresh-error";
  } finally {requestInFlight=false;$("refresh").disabled=false;}
}
$("refresh").addEventListener("click",loadSnapshot);
loadSnapshot();
