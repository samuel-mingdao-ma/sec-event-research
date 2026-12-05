"use strict";

const $ = id => document.getElementById(id);
const viewConfig = {
  filings: { tab: "最近公告", note: "按 SEC 受理时间排列，时间均为美东时间。", filter: "全部表单", search: "搜索公司或申报编号" },
  guidance: { tab: "营收指引", note: "当前公开快照中，已提取全年营收区间的公司披露。", filter: "全部方向", search: "搜索公司或财年" },
  examples: { tab: "历史样例", note: "选自历史验证集的已核对样例，以前后公告还原指引变化。", filter: "全部方向", search: "搜索公司或财年" }
};
const directionText = { up: "上调", down: "下调", unchanged: "持平", range_only: "仅有现值" };
const basisText = { explicit: "本篇明确列出前值", observed: "与较早收录的公告比较", range_only: "仅有当前区间" };
const colors = ["#28563f", "#6a8965", "#a0b490", "#c4ceac", "#dddcca"];
const pageSize = 8;
const state = Object.fromEntries(Object.keys(viewConfig).map(key => [key, { query: "", filter: "", page: 0, selected: "" }]));
const et = new Intl.DateTimeFormat("zh-CN", { timeZone: "America/New_York", hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
const units = new Intl.NumberFormat("zh-CN",{maximumFractionDigits:10});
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
  if (!text || !Number.isFinite(Date.parse(text))) return "未记录";
  return et.format(new Date(text)).replaceAll("/",".");
}
function moneyBand(lo,hi) {
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return "未提供";
  const unit = Math.max(Math.abs(lo),Math.abs(hi)) >= 1e8 ? 1e8 : 1e4;
  const suffix = unit === 1e8 ? " 亿美元" : " 万美元";
  if (lo === hi) return units.format(lo/unit) + suffix;
  return units.format(lo/unit) + " – " + units.format(hi/unit) + suffix;
}
function midpointRevision(row) {
  if (![row.old_low,row.old_high,row.low,row.high].every(Number.isFinite)) return "";
  const old = (row.old_low+row.old_high)/2;
  if (old <= 0) return "";
  const pct = 100*((row.low+row.high)/2-old)/old;
  return new Intl.NumberFormat("zh-CN",{signDisplay:"exceptZero",maximumFractionDigits:2}).format(pct) + "%";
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
  $("generated-at").textContent = timeET(data.generated_at) + " ET";
  $("generated-at").dateTime = data.generated_at || "";
  $("generated-at").title = "采集最近一次成功轮询：" + timeET(data.latest_poll_at) + " ET";
  const tally = new Map();
  for (const item of data.filings) {
    const form = item.form || "其他";
    tally.set(form,(tally.get(form)||0)+1);
  }
  const groups = [...tally].sort((a,b)=>b[1]-a[1]);
  if (groups.length > 4) groups.splice(4,Infinity,["其他",groups.slice(4).reduce((sum,[,n])=>sum+n,0)]);
  $("filing-total").textContent = data.filings.length;
  const bar=$("distribution-bar"), legend=$("distribution-legend"); bar.replaceChildren(); legend.replaceChildren();
  groups.forEach(([label,count],i)=>{
    const segment=el("span"); segment.style.flex=String(count); segment.style.background=colors[i]; bar.append(segment);
    const li=el("li"), swatch=el("i"); swatch.style.background=colors[i];
    li.append(swatch,document.createTextNode(label+" "+count)); legend.append(li);
  });
  const v=data.validation||{}, metrics=$("metrics");
  metrics.replaceChildren();
  $("validation-note").textContent = Number.isFinite(v.holdout_filings) ? "冻结规则后，在 "+v.holdout_filings+" 份留出业绩公告中核验。" : "以留出业绩公告核验全年营收区间及变动方向。";
  for (const [label,n,d] of [["区间精确率",v.correct_ranges,v.reported_ranges],["区间召回率",v.correct_ranges,v.total_ranges],["变动完整命中率",v.correct_changes,v.total_changes]]) {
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
  $("search").placeholder=def.search; $("search").value=cur.query; $("search").setAttribute("aria-label",def.search);
  $("filter-label").textContent=current==="filings"?"筛选表单":"筛选指引方向";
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
  heading.append(el("span",current==="filings"?"公告详情":current==="examples"?"历史样例详情":"营收指引详情"));
  const back=el("button","返回列表","back-list");back.type="button";back.addEventListener("click",()=>{
    const target=document.querySelector("tr.selected button")||$("search");target.focus();target.scrollIntoView({block:"center"});
  });
  if (row) heading.append(back);
  detail.append(heading);
  if (!row) { detail.append(el("p","选择一条记录即可查看原文和相关数据。","muted")); return; }
  detail.append(el("h2",row.company || "发行人未识别"));
  const dl=el("dl");detail.append(dl);
  if (current==="filings") {
    textRow(dl,"表单",row.form || "未记录");
    textRow(dl,"SEC 受理",timeET(row.accepted_at)+" ET");
    textRow(dl,"本机首次发现",timeET(row.first_seen_at)+" ET");
    textRow(dl,"申报编号",row.accession || "未记录");
  } else {
    textRow(dl,"适用财年","FY "+row.fiscal_year);
    textRow(dl,"变化",directionText[row.direction]||"待核验");
    textRow(dl,"上次区间",moneyBand(row.old_low,row.old_high));
    textRow(dl,"本次区间",moneyBand(row.low,row.high));
    const change=midpointRevision(row);if (change) textRow(dl,"中点变化",change);
    textRow(dl,"前值依据",basisText[row.basis] || "未记录");
    textRow(dl,"SEC 受理",timeET(row.accepted_at)+" ET");
    if (row.evidence) {
      const evidence=el("div",undefined,"evidence");
      evidence.append(el("h3","披露原文摘录"),el("blockquote",row.evidence));detail.append(evidence);
    }
  }
  const source=officialLink(row.sec_url,"查看 SEC 原文","source-btn");if(source) detail.append(source);
  const prior=officialLink(row.prior_sec_url,"上次披露原文","prior-link");if(prior) detail.append(prior);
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
    if (moveFocus&&matchMedia("(max-width:680px)").matches) {
      $("inspector").focus({preventScroll:true});$("inspector").scrollIntoView({block:"start"});
    } else $("status").textContent="已选择 "+row.company;
  }
  if (visible.length) {
    const table=el("table"),head=el("thead"), hr=el("tr");
    table.setAttribute("aria-label",viewConfig[current].tab);
    for (const title of ["公司",current==="filings"?"表单":"变动","SEC 受理 · ET"]) {
      const th=el("th",title);th.scope="col";hr.append(th);
    }
    head.append(hr);const body=el("tbody");
    for (const row of visible) {
      const tr=el("tr"),company=el("td"),tag=el("td"),btn=el("button",row.company||"发行人未识别","company-btn");
      const id=rowId(row);tr.dataset.id=id;
      btn.type="button";btn.title=row.company;btn.setAttribute("aria-pressed",String(id===cur.selected));
      btn.setAttribute("aria-controls","inspector");company.append(btn);
      tr.classList.toggle("selected",id===cur.selected);
      tag.append(current==="filings"?el("span",row.form,"label"):el("span",directionText[row.direction]||"待核验","label "+(directionText[row.direction]?row.direction:"")));
      tr.append(company,tag,el("td",timeET(row.accepted_at)));
      tr.addEventListener("click",()=>activate(row,true));body.append(tr);
    }
    table.append(head,body);wrap.append(table);
  } else {
    const empty=el("div",undefined,"empty");
    const searching=Boolean(cur.query || cur.filter);
    empty.append(el("strong",searching?"没有匹配的记录":current==="guidance"?"本批公告暂无营收指引候选":"暂无记录"));
    if (searching) empty.append(document.createTextNode("试着更换关键词或清除筛选条件。"));
    else if (current==="guidance") {
      const examples=el("button","浏览已核对的历史样例","prior-link");examples.type="button";
      examples.addEventListener("click",()=>{switchTab("examples");$("tab-examples").focus();});empty.append(examples);
    }
    wrap.append(empty);
  }
  $("count").textContent=count?("第 "+(start+1)+"–"+(start+visible.length)+" 条，共 "+count+" 条"):"共 0 条";
  $("prev").disabled=cur.page<=0;$("next").disabled=start+visible.length>=count;showDetail(chosen);
}
function switchTab(key) {
  if (!Object.hasOwn(viewConfig,key)) return;
  current=key;renderFilters();paintList();
}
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
    data=fresh;renderOverview();renderFilters();paintList();$("status").textContent="公开快照已载入";
  } catch {
    if (!data) {
      $("generated-at").textContent="暂不可用";
      const err=el("div",undefined,"empty");err.append(el("strong","未能载入公开快照"),document.createTextNode("请检查网络后重新载入。"));
      $("list-wrap").replaceChildren(err);$("list-wrap").setAttribute("aria-busy","false");showDetail(null);
    }
    $("status").textContent="刷新失败，请稍后重试";
    if (data) $("status").className="refresh-error";
  } finally {requestInFlight=false;$("refresh").disabled=false;}
}
$("refresh").addEventListener("click",loadSnapshot);
loadSnapshot();
