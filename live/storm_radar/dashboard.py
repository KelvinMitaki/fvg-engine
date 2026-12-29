"""Self-contained local HTML dashboard renderer for Storm Radar."""
from __future__ import annotations

import json
from typing import Any


_CSS = r"""
:root{
  --bg:#0b0f17; --panel:#111827; --panel2:#151e2e; --line:#243044;
  --text:#e6edf7; --muted:#8fa3bf; --accent:#4da3ff; --accent2:#7c5cff;
  --ok:#3ad29f; --warn:#ffb020; --bad:#ff5c5c; --info:#69b7ff;
  --calm:#3ad29f; --normal:#69b7ff; --storm:#ff5c5c;
  --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font-family:var(--sans);font-size:13px}
a{color:var(--accent)}
header{position:sticky;top:0;z-index:10;background:rgba(11,15,23,.96);backdrop-filter:blur(8px);border-bottom:1px solid var(--line);padding:10px 16px}
.hrow{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
h1{font-size:17px;margin:0;letter-spacing:.2px}
h2{font-size:14px;margin:0 0 8px 0}
h3{font-size:12px;margin:0 0 6px 0;color:var(--muted);text-transform:uppercase;letter-spacing:.6px}
.sub{color:var(--muted);font-size:12px;overflow-wrap:anywhere}
.badge{display:inline-flex;align-items:center;gap:5px;padding:2px 8px;border-radius:999px;border:1px solid var(--line);background:var(--panel2);font-size:11px;white-space:nowrap}
.badge.ok{border-color:#1f6b55;color:var(--ok)}
.badge.warn{border-color:#7a5a12;color:var(--warn)}
.badge.bad{border-color:#7a2525;color:var(--bad)}
.badge.info{border-color:#28527a;color:var(--info)}
.badge.big{font-size:12px;padding:3px 10px}
.badge.readonly{border-color:#3b5bdb;color:#9db7ff;font-weight:700}
main{padding:12px 16px 40px;max-width:1600px;margin:0 auto}
section{margin-bottom:12px}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.grid{display:grid;gap:10px}
.grid>*{min-width:0}
.cols2{grid-template-columns:repeat(2,minmax(0,1fr))}
.cols3{grid-template-columns:repeat(3,minmax(0,1fr))}
.cols4{grid-template-columns:repeat(4,minmax(0,1fr))}
@media(max-width:1100px){.cols4{grid-template-columns:repeat(2,minmax(0,1fr))}.cols3{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:900px){.cols2{grid-template-columns:1fr}}
@media(max-width:700px){.cols2,.cols3,.cols4{grid-template-columns:1fr}}
.kv{display:grid;grid-template-columns:auto 1fr;gap:3px 10px;font-size:12px}
.kv .k{color:var(--muted)}
.nums{font-family:var(--mono);font-variant-numeric:tabular-nums}
td .nums{white-space:nowrap}
.levels-table{table-layout:fixed}
.levels-table th,.levels-table td{overflow-wrap:anywhere;word-break:break-word}
.muted{color:var(--muted)}
.small{font-size:11px}
.tight{margin:0;padding:0;list-style:none}
.alert-list{display:flex;flex-direction:column;gap:4px}
.alert{padding:5px 8px;border-radius:6px;border-left:3px solid var(--line);background:var(--panel2);font-size:12px}
.alert.high{border-left-color:var(--bad)}
.alert.medium{border-left-color:var(--warn)}
.alert.info{border-left-color:var(--info)}
.sym-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:8px}
.sym-card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:9px 10px;cursor:pointer;transition:border-color .12s, transform .12s}
.sym-card:hover{border-color:#3b5a85}
.sym-card.selected{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent) inset}
.sym-head{display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin-bottom:5px}
.sym-name{font-weight:700;font-size:14px}
.sym-card .row{display:flex;justify-content:space-between;gap:8px;margin:2px 0;font-size:12px}
.pill{display:inline-block;padding:1px 7px;border-radius:999px;font-size:11px;font-weight:600}
.pill.Calm{background:#123a2e;color:var(--calm)}
.pill.Normal{background:#173352;color:var(--normal)}
.pill.Stormy{background:#4a1d1d;color:var(--storm)}
.pill.NA{background:#2a3140;color:var(--muted)}
table{width:100%;border-collapse:collapse;font-size:12px}
th,td{padding:4px 6px;border-bottom:1px solid #1e293b;text-align:left;vertical-align:top}
th{color:var(--muted);font-weight:600;font-size:11px;text-transform:uppercase;letter-spacing:.3px;position:sticky;top:0;background:var(--panel)}
.table-wrap{max-height:520px;overflow:auto;border:1px solid #1e293b;border-radius:8px}
tr.clickable{cursor:pointer}
tr.clickable:hover{background:#162033}
tr.selected{background:#17263e}
.tag{display:inline-block;padding:1px 6px;border-radius:4px;background:#1d283a;border:1px solid #2b3c57;font-size:10px;margin:1px 2px 1px 0;white-space:normal}
.tag.green{border-color:#1f6b55;color:var(--ok)}
.tag.blue{border-color:#28527a;color:var(--info)}
.tag.orange{border-color:#7a5a12;color:var(--warn)}
.tag.red{border-color:#7a2525;color:var(--bad)}
.tag.purple{border-color:#4b3a8a;color:#b9a7ff}
.split{display:flex;gap:10px;flex-wrap:wrap}
.split>*{flex:1 1 280px;min-width:0}
input,select,button{background:var(--panel2);color:var(--text);border:1px solid var(--line);border-radius:6px;padding:5px 7px;font-size:12px;font-family:var(--sans)}
button{cursor:pointer}
button.primary{background:#1d4ed8;border-color:#2563eb;color:#fff;font-weight:600}
button:hover{filter:brightness(1.08)}
.calc-grid{display:grid;grid-template-columns:repeat(4,minmax(120px,1fr));gap:8px;align-items:end}
@media(max-width:700px){.calc-grid{grid-template-columns:repeat(2,1fr)}}
.field{display:flex;flex-direction:column;gap:3px;min-width:0}
.field label{font-size:11px;color:var(--muted)}
.field input,.field select{width:100%;min-width:0}
.plan-box{margin-top:8px;background:#0d1420;border:1px dashed #2b3c57;border-radius:8px;padding:8px;font-family:var(--mono);font-size:12px;white-space:pre-wrap}
.warn-list{margin:4px 0 0;padding-left:18px;color:var(--warn);font-size:11px}
.filters{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:6px}
.filters button.active{border-color:var(--accent);color:var(--accent)}
.footer{margin-top:16px;color:var(--muted);font-size:11px;line-height:1.5}
.live-dot{width:8px;height:8px;border-radius:50%;background:var(--ok);display:inline-block}
.live-dot.offline{background:var(--bad)}
.hidden{display:none!important}
.scroll-x{overflow-x:auto}
.progress{height:6px;background:#1a2434;border-radius:99px;overflow:hidden;margin-top:4px}
.progress>div{height:100%;background:var(--accent);width:0%}
"""

_JS = r"""
const $ = (s, el=document) => el.querySelector(s);
const $$ = (s, el=document) => Array.from(el.querySelectorAll(s));
const esc = (v) => String(v==null?"":v).replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = (v, d=2) => {
  if(v===null||v===undefined||Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  return n.toLocaleString(undefined,{minimumFractionDigits:d,maximumFractionDigits:d});
};
const fmtPrice = (v, digits) => {
  if(v===null||v===undefined||Number.isNaN(Number(v))) return "—";
  return Number(v).toFixed(Math.max(0, Math.min(8, Number(digits)||0)));
};
const fmtLot = (lot, step) => {
  if(lot===null||lot===undefined||Number.isNaN(Number(lot))) return "—";
  let n = Number(lot);
  const st = Number(step)||0.01;
  let dec = 0; let x = st;
  while(x < 1 && dec < 8){ x *= 10; dec++; }
  return n.toFixed(Math.min(8, Math.max(0, dec)));
};
const fmtAge = (sec) => {
  if(sec===null||sec===undefined) return "—";
  sec = Number(sec);
  if(sec < 90) return Math.round(sec)+"s";
  if(sec < 5400) return (sec/60).toFixed(1)+"m";
  return (sec/3600).toFixed(1)+"h";
};
const fmtDur = (min) => {
  if(min===null||min===undefined) return "—";
  min = Math.round(Number(min));
  const s = min < 0 ? "-" : ""; min = Math.abs(min);
  if(min >= 1440) return s+Math.floor(min/1440)+"d "+Math.floor((min%1440)/60)+"h";
  if(min >= 60) return s+Math.floor(min/60)+"h "+(min%60)+"m";
  return s+min+"m";
};
const sevClass = (s) => s==="high"?"bad":(s==="medium"?"warn":(s==="info"?"info":"ok"));
const qLevelClass = (l) => l==="crit"?"bad":(l==="warn"?"warn":"ok");
const moodClass = (m) => (["Calm","Normal","Stormy"].includes(m)?m:"NA");
const riskClass = (label) => label==="High"?"red":(label==="Medium"?"orange":(label==="Low"?"green":"blue"));
const stateColor = (st) => {
  if(st==="fresh") return "green";
  if(st==="first_touch") return "blue";
  if(st==="wicked") return "orange";
  if(st==="broken") return "red";
  if(st==="reclaimed"||st==="reclaimed_outside") return "purple";
  return "blue";
};

let STATE = window.__STATE__ || {};
let SELECTED = localStorage.getItem("storm_selected") || null;
let LEVEL_FILTER = "all";
let SELECTED_LEVEL_ID = null;
let CALC = {side:"long", entry:null, mult:null, risk:null};
let isHttp = location.protocol === "http:" || location.protocol === "https:";
let lastPoll = 0;

function setSelected(sym){
  SELECTED = sym; SELECTED_LEVEL_ID = null;
  CALC = {side:"long", entry:null, mult:CALC.mult, risk:CALC.risk};
  try{ localStorage.setItem("storm_selected", sym); }catch(e){}
  if(location.protocol !== "file:"){
    history.replaceState(null, "", "#"+encodeURIComponent(sym));
  }
  render();
}
function selectedSymbol(){
  const list = STATE.symbols || [];
  if(SELECTED && list.some(s=>s.logical===SELECTED)) return list.find(s=>s.logical===SELECTED);
  const hash = decodeURIComponent((location.hash||"").replace("#",""));
  if(hash && list.some(s=>s.logical===hash)) { SELECTED = hash; return list.find(s=>s.logical===hash); }
  if(list.length) { SELECTED = list[0].logical; return list[0]; }
  return null;
}

function renderHeader(){
  const f = STATE.feed || {};
  const clocks = STATE.clocks || {};
  const fx = clocks.fx || {};
  const idx = clocks.index || {};
  const fl = f.level || "crit";
  const st = f.status || {};
  const alerts = STATE.alerts || [];
  const nHigh = alerts.filter(a=>a.severity==="high").length;
  const nMed = alerts.filter(a=>a.severity==="medium").length;
  const connected = st.connected===true || st.connected===1 || st.connected==="1";
  const el = $("#header");
  el.innerHTML = `
    <div class="hrow">
      <h1>Storm Radar + Level Monitor</h1>
      <span class="badge readonly">READ-ONLY</span>
      <span class="badge ${fl==="ok"?"ok":(fl==="warn"?"warn":"bad")}">feed: ${esc(fl.toUpperCase())} · ${esc(fmtAge(f.heartbeat_age_sec))}</span>
      <span class="badge ${connected?"ok":"bad"}">terminal: ${connected?"connected":"disconnected"}</span>
      <span class="badge info">NY ${esc(fx.ny_hhmm||"—")} · ${esc(fx.weekday||"")} · ${esc((fx.session||"").toUpperCase())}</span>
      <span class="badge ${fx.in_rollover?"warn":"info"}">rollover: ${esc(fx.rollover_window||"")} ${fx.in_rollover?"ACTIVE":("in "+fmtDur(fx.minutes_to_rollover))}</span>
      <span class="badge ${idx.in_rth?"ok":"info"}">index RTH: ${esc(idx.rth_state||"n/a")}</span>
      <span class="badge ${nHigh?"bad":(nMed?"warn":"ok")}">alerts: ${nHigh} high / ${nMed} med</span>
      <span class="badge info" title="updated ${esc(STATE.generated_at_utc||"")}">updated ${esc(STATE.generated_at_utc||"")}</span>
      <span class="badge info"><span class="live-dot ${isHttp?"":"offline"}"></span>${isHttp?"live "+esc(STATE.refresh_sec||5)+"s":"file auto-refresh"}</span>
    </div>
    <div class="sub" style="margin-top:4px">${esc(f.dir||"")} · v${esc(STATE.version||"")} · no auto-trading / no order placement</div>
  `;
}

function renderAlerts(){
  const alerts = STATE.alerts || [];
  const el = $("#alerts");
  if(!alerts.length){ el.innerHTML = `<div class="panel"><span class="badge ok">No active alerts</span></div>`; return; }
  const shownAlerts = alerts.slice(0,12);
  el.innerHTML = `<div class="panel"><h3>Alerts (${alerts.length})</h3><div class="alert-list">
    ${shownAlerts.map(a=>`<div class="alert ${esc(a.severity)}"><b>${esc(a.severity.toUpperCase())}</b>${a.symbol?" · <b>"+esc(a.symbol)+"</b>":""} — ${esc(a.text)}</div>`).join("")}
    ${alerts.length>shownAlerts.length?`<div class="small muted">+ ${alerts.length-shownAlerts.length} more…</div>`:""}
  </div></div>`;
}

function renderTopPanels(){
  const news = STATE.news || {};
  const up = news.upcoming || [];
  const usd = STATE.usd_strength || {};
  const calib = STATE.calibration || {};
  const f = STATE.feed || {};
  const st = f.status || {};
  const hz = usd.horizons || {};
  const hkeys = Object.keys(hz).sort((a,b)=>Number(a)-Number(b));
  const usdHtml = `
    <div class="panel">
      <h2>Cross-pair USD strength <span class="badge ${usd.summary_label==="strong"?"ok":(usd.summary_label==="weak"?"bad":"info")}">${esc((usd.summary_label||"n/a").toUpperCase())}</span></h2>
      <div class="scroll-x"><table><thead><tr><th>Horizon</th><th>USD bps</th><th>Breadth</th><th>Label</th><th>Contributions (pair: bps)</th></tr></thead><tbody>
      ${hkeys.map(k=>{
        const h = hz[k];
        const contrib = Object.entries(h.contributions||{}).map(([p,c])=>`<span class="tag ${c.usd_contribution_bps>=0?"green":"red"}">${esc(p)} ${fmt(c.usd_contribution_bps,2)}</span>`).join("");
        return `<tr><td>${esc(k)}m</td><td class="nums">${fmt(h.usd_bps,2)}</td><td class="nums">${h.breadth_positive}/${h.n_pairs}</td>
          <td><span class="badge ${h.label==="strong"?"ok":(h.label==="weak"?"bad":"info")}">${esc(h.label)}</span></td><td>${contrib}</td></tr>`;
      }).join("")}
      </tbody></table></div>
      <div class="small muted" style="margin-top:4px">USD = average of -XXXUSD and +USDXXX returns across FX7 (bps); breadth = pairs agreeing with USD bid.</div>
    </div>`;
  const newsHtml = `
    <div class="panel">
      <h2>High-impact news countdown <span class="badge info">${up.length} upcoming</span></h2>
      ${up.length? `<div class="scroll-x"><table><thead><tr><th>Countdown</th><th>Time NY</th><th>Cur</th><th>Imp</th><th>Kind</th><th>Event</th></tr></thead><tbody>
        ${up.map(n=>{
          const m = n.minutes_until;
          const cls = (m<=5 && m>=-5)?"bad":((m<=30 && m>=-10)?"warn":"info");
          return `<tr><td><span class="badge ${cls}">${m>=0?"in "+fmtDur(m):fmtDur(-m)+" ago"}</span></td><td class="nums">${esc(n.ny_time||"")}</td><td>${esc(n.currency)}</td><td>${esc(n.importance)}</td><td>${esc(n.kind||"—")}</td><td>${esc(n.event_name)}</td></tr>`;
        }).join("")}
      </tbody></table></div>` : `<div class="muted">No scheduled high-impact events in lookahead window (or news.csv missing).</div>`}
      <div class="small muted" style="margin-top:4px">Source: MT5 economic calendar export (news.csv), importance ≥3. Calendar timestamps converted server→UTC→NY.</div>
    </div>`;
  const modelRows = (calib.models||[]).map(m=>{
    const ok = m.exists && m.mr5b_ok && (m.own_history_ok!==false);
    const badge = !m.exists ? `<span class="badge warn">no model</span>` : (ok?`<span class="badge ok">calibrated</span>`:`<span class="badge warn">partial</span>`);
    const extra = m.exists ? `MR5b R²1h ${m.mr5b_r2_1h!=null?fmt(m.mr5b_r2_1h,3):"—"}${m.own_auc_val!=null?` · own AUC ${fmt(m.own_auc_val,3)} (n=${m.own_n_events})`:""}` : "";
    return `<div class="row" style="display:flex;justify-content:space-between;gap:6px;border-bottom:1px solid #1e293b;padding:2px 0">
      <span><b>${esc(m.logical)}</b> ${badge}</span><span class="small muted nums">${esc(extra)}</span></div>`;
  }).join("");
  const healthHtml = `
    <div class="panel">
      <h2>Data health & calibration</h2>
      <div class="kv">
        <span class="k">Feed dir</span><span class="nums" style="word-break:break-all">${esc(f.dir||"")}</span>
        <span class="k">Heartbeat age</span><span>${esc(fmtAge(f.heartbeat_age_sec))} ${f.level==="ok"?"":`<span class="badge ${sevClass(f.level)}">${esc(f.level)}</span>`}</span>
        <span class="k">Server</span><span>${esc(st.server||"—")} · ${esc(st.company||"—")} · build ${esc(st.terminal_build||st.build||"—")}</span>
        <span class="k">Server time</span><span class="nums">${esc(st.server_time||"—")} (${esc(st.server_minus_gmt_min!=null?st.server_minus_gmt_min+"m":"—")} vs GMT)</span>
        <span class="k">Server offset</span><span>configured ${esc(STATE.config_summary?.server_tz||"")} / NY ${esc(STATE.config_summary?.ny_tz||"")}</span>
        <span class="k">History pending</span><span>${esc(st.history_pending!=null?st.history_pending:"—")} · queue ${esc(st.history_queue_len!=null?st.history_queue_len:"—")} · done ${esc(st.history_done!=null?st.history_done:"—")}</span>
        <span class="k">News rows</span><span>${esc(news.rows!=null?news.rows:"—")} · updated ${esc(news.updated?new Date(Number(news.updated)*1000).toLocaleString():"—")}</span>
        <span class="k">Calibration</span><span>${calib.running?`<span class="badge warn">running</span> ${esc(calib.progress||"")}`:`<span class="badge ok">idle</span>`}</span>
      </div>
      ${Object.keys(calib.errors||{}).length?`<div class="warn-list">${Object.entries(calib.errors).map(([k,v])=>`<li><b>${esc(k)}</b>: ${esc(v)}</li>`).join("")}</div>`:""}
      <div class="small" style="margin-top:6px">${modelRows}</div>
      ${(f.warnings||[]).length?`<div class="warn-list">${f.warnings.map(w=>`<li>${esc(w)}</li>`).join("")}</div>`:""}
    </div>`;
  $("#top-panels").innerHTML = `<div class="grid cols3">${newsHtml}${usdHtml}${healthHtml}</div>`;
}

function renderSymbolCards(){
  const list = STATE.symbols || [];
  const sel = selectedSymbol();
  const el = $("#symbol-cards");
  el.innerHTML = `<div class="sym-grid">${list.map(s=>{
    const q = s.quote || {}, mr = s.mr5b || {}, clk = s.clock || {};
    const badgeCls = q.level==="crit"?"bad":(q.level==="warn"?"warn":"ok");
    const warn = mr.warning_range_vs_spread ? `<span class="badge bad" title="expected 1h range < 3x spread">range&lt;3×spread</span>` : "";
    const nAlerts = (STATE.alerts||[]).filter(a=>a.symbol===s.logical && a.severity!=="info").length;
    const healthWarns = (s.health?.warnings||[]).length;
    return `<div class="sym-card ${sel&&sel.logical===s.logical?"selected":""}" onclick="setSelected('${esc(s.logical)}')">
      <div class="sym-head"><span class="sym-name">${esc(s.logical)}</span><span class="badge ${badgeCls}">${esc(s.broker_symbol)}</span></div>
      <div class="row"><span class="muted">Mid</span><span class="nums">${fmtPrice(q.mid, s.digits)}</span></div>
      <div class="row"><span class="muted">Spread</span><span class="nums">${fmt(q.spread_points,1)} pts / ${fmtPrice(q.spread_price, s.digits+1)}</span></div>
      <div class="row"><span class="muted">Exp 1h / 1d</span><span class="nums">${fmt(mr.expected_1h_points,1)} / ${fmt(mr.expected_1d_points,1)} pts</span></div>
      <div class="row"><span class="muted">Mood</span><span><span class="pill ${moodClass(mr.mood)}">${esc(mr.mood||"N/A")}</span></div>
      <div class="row"><span class="muted">Cost / range</span><span class="nums">${mr.cost_to_range!=null?fmt(mr.cost_to_range*100,1)+"%":"—"}</span></div>
      <div class="row"><span class="muted">${esc((clk.session||"").toUpperCase())} ${clk.in_rth?"· RTH":""}</span><span>${[warn,
        nAlerts?`<span class="badge medium">${nAlerts} alert</span>`:"",
        healthWarns?`<span class="badge warn" title="${esc((s.health?.warnings||[]).join("; "))}">${healthWarns} health</span>`:"",
        q.level==="ok"?"":`<span class="badge ${q.level==="crit"?"bad":"warn"}">quote ${esc(q.level)}</span>`
      ].join(" ")}</span></div>
    </div>`;
  }).join("")}</div>`;
}

function levelFilterMatch(lv){
  if(LEVEL_FILTER==="all") return true;
  if(LEVEL_FILTER==="pre") return !lv.post_break;
  if(LEVEL_FILTER==="post") return !!lv.post_break;
  if(LEVEL_FILTER==="swing") return lv.family==="swing";
  if(LEVEL_FILTER==="confluence") return !!lv.confluent;
  return true;
}

function riskHtml(risk){
  if(!risk) return `<span class="muted small">—</span>`;
  if(!risk.available) return `<span class="badge warn" title="${esc(risk.reason||"unavailable")}">n/a</span>`;
  return `<span class="badge ${riskClass(risk.label)}" title="${esc(risk.provenance||"")}">${esc(risk.label)} p=${fmt(risk.p,3)}</span>`;
}

function renderLevels(sym){
  const levels = sym.levels || [];
  const shown = levels.filter(levelFilterMatch);
  const filters = [["all","All"],["pre","Pre-break"],["post","Post-break"],["confluence","Confluence"],["swing","M15 swings"]];
  return `
    <div class="filters">
      ${filters.map(([k,label])=>`<button class="${LEVEL_FILTER===k?"active":""}" onclick="setLevelFilter('${k}')">${label} (${levels.filter(l=>k==="all"?true:(k==="pre"?!l.post_break:(k==="post"?!!l.post_break:(k==="confluence"?!!l.confluent:l.family==="swing")))).length})</button>`).join("")}
    </div>
    <div class="table-wrap"><table class="levels-table">
      <colgroup>
        <col style="width:13%"><col style="width:9%"><col style="width:10%">
        <col style="width:11%"><col style="width:29%"><col style="width:15%"><col style="width:13%">
      </colgroup>
      <thead><tr><th>Level</th><th>Price</th><th>Distance</th><th>State / freshness</th><th>Touch / break context</th><th>Reversal risk</th><th>Confluence / pre-break</th></tr></thead>
      <tbody>
      ${shown.map(lv=>{
        const pb = lv.post_break;
        const ex = lv.exhaustion;
        const dist = lv.side==="above"?"+":"";
        const sel = SELECTED_LEVEL_ID===lv.id;
        let stateTags = `<span class="tag ${stateColor(lv.freshness)}">${esc(lv.freshness)}</span>`;
        if(lv.clean_first_touch) stateTags += `<span class="tag green">clean first touch</span>`;
        if(lv.already_wicked) stateTags += `<span class="tag orange">already wicked</span>`;
        let ctx = "";
        if(pb){
          ctx += `<span class="tag ${pb.clean_break?"green":"orange"}">${pb.clean_break?"clean break (0 prior wicks)":`${pb.touches_before_break} wick(s) before break`}</span> `;
          ctx += `<span class="tag ${(pb.state==="holding_outside"||pb.state==="holding_outside_long")?"red":(pb.state.includes("back_inside")?"purple":"blue")}">${esc(pb.label)}</span> `;
          ctx += `<span class="small muted">break ${fmtDur(pb.age_min)} ago · ${esc(pb.key_ny||"")}</span>`;
        } else {
          ctx += `<span class="small muted">touches ${lv.touches} · ${lv.touches===0?"untouched":(lv.touches===1?"first touch":"wicked")} · avail ${esc(lv.avail_ny||"")} (${fmtDur(lv.avail_age_min)})</span>`;
          if(ex) ctx += `<br><span class="tag ${ex.state==="exhausted"?"red":(ex.state==="extended"?"orange":(ex.state==="fresh"?"green":"blue"))}">${esc(ex.label)}</span>`;
        }
        const conf = lv.confluent ? `<span class="tag purple">confluence ×${lv.confluence_count}</span> <span class="small muted">${esc((lv.confluence_types||[]).join(", "))}</span>` : `<span class="small muted">—</span>`;
        return `<tr class="clickable ${sel?"selected":""}" onclick="selectLevel('${esc(lv.id)}')">
          <td><b>${esc(lv.level_type)}</b><br><span class="small muted">${esc(lv.family)}${lv.risk_eligible?"":" · no risk"}</span></td>
          <td class="nums">${esc(lv.price_str)}</td>
          <td class="nums">${dist}${fmt(lv.distance_points,1)} pts<br><span class="small muted">${dist}${fmt(lv.distance_bps,1)} bps</span></td>
          <td>${stateTags}</td>
          <td>${ctx}</td>
          <td>${riskHtml(lv.risk)}${lv.risk&&lv.risk.available?`<br><span class="small muted">${esc(lv.risk.model||"")}</span>`:""}</td>
          <td>${conf}</td>
        </tr>`;
      }).join("")}
      ${shown.length?"":`<tr><td colspan="7" class="muted">No levels in this filter.</td></tr>`}
      </tbody>
    </table></div>
    <div class="small muted" style="margin-top:4px">Click a level to load it into the read-only trade-plan calculator. Risk labels are model outputs, not trade signals.</div>
  `;
}

function winfo(sym, side, entry, mult, risk){
  const spec = sym.spec || {}, mr = sym.mr5b || {}, q = sym.quote || {};
  const point = Number(spec.point)||0, tickSize = Number(spec.tick_size)||0, tickVal = Number(spec.tick_value)||0;
  const volMin = Number(spec.volume_min)||0, volStep = Number(spec.volume_step)||0, volMax = Number(spec.volume_max)||0;
  const stops = Number(spec.stops_level)||0;
  const spread = Number(q.spread_price)||0;
  const exp1 = mr.expected_1h_price!=null ? Number(mr.expected_1h_price) : 0;
  const minStop = Math.max(stops*point, 2*spread);
  const slDist = Math.max(exp1*mult, minStop, point);
  const sign = side==="long"?1:-1;
  const sl = entry - sign*slDist;
  const riskPerLot = tickSize>0 ? (slDist/tickSize)*tickVal : 0;
  let lot=0, warns=[];
  if(riskPerLot>0 && volStep>0){
    const raw = risk / riskPerLot;
    lot = Math.floor(raw/volStep + 1e-9)*volStep;
    if(lot < volMin){ lot = volMin; warns.push(`min lot ${volMin} risks $${(lot*riskPerLot).toFixed(2)} vs target $${risk.toFixed(2)}`); }
    if(volMax>0 && lot>volMax){ lot=volMax; warns.push(`clamped to volume_max ${volMax}`); }
  } else warns.push("tick spec invalid / sizing unavailable");
  if(stops>0 && point>0 && slDist/point < stops) warns.push(`SL below stops_level ${stops} pts`);
  if(mr.warning_range_vs_spread) warns.push("expected 1h range < 3x spread");
  const tps = (STATE.config_summary?.tp_r_multiples||[1,2]).map(m=>({r:m, price: entry + sign*slDist*m}));
  return {side, entry, sl, slDist, slPts: point>0?slDist/point:0, tps, lot, actualRisk: lot*riskPerLot, riskPerLot, warns, spread, digits: sym.digits};
}

function renderPlans(sym){
  const plans = sym.trade_plans || {};
  const def = ["long","short"].map(side=>{
    const p = plans[side];
    if(!p) return `<div class="small muted">${side.toUpperCase()}: no level ${side==="long"?"below":"above"} current price.</div>`;
    return `<div style="margin-bottom:6px"><b>${side.toUpperCase()}</b> · ${esc(p.level_type)} @ ${fmtPrice(p.entry, sym.digits)} <span class="tag ${p.risk_label?riskClass(p.risk_label):"blue"}">${esc(p.risk_label||"pre-break")}</span>
      <div class="plan-box">${esc(p.formatted)}</div>
      ${(p.warnings||[]).length?`<ul class="warn-list">${p.warnings.map(w=>`<li>${esc(w)}</li>`).join("")}</ul>`:""}
    </div>`;
  }).join("");
  const spec = sym.spec || {}, mr = sym.mr5b || {};
  const selLevel = (sym.levels||[]).find(l=>l.id===SELECTED_LEVEL_ID);
  const defaultEntry = selLevel ? selLevel.price : (sym.quote?.mid || 0);
  if(CALC.entry===null) CALC.entry = defaultEntry;
  if(CALC.mult===null) CALC.mult = Number(STATE.config_summary?.sl_expected_range_mult||1);
  if(CALC.risk===null) CALC.risk = Number(STATE.config_summary?.risk_usd||100);
  if(selLevel && CALC.side!==undefined) { /* keep side */ }
  return {def, selLevel};
}

function renderDetail(){
  const sym = selectedSymbol();
  const el = $("#detail");
  if(!sym){ el.innerHTML = `<div class="panel muted">No symbols configured / feed not ready.</div>`; return; }
  const q = sym.quote || {}, mr = sym.mr5b || {}, spec = sym.spec || {}, clk = sym.clock || {};
  const nw = sym.news || {}, active = nw.active || {};
  const clock = clk;
  const health = sym.health || {};
  const selLevel = (sym.levels||[]).find(l=>l.id===SELECTED_LEVEL_ID);
  if(CALC.entry===null || (selLevel && CALC.entry !== selLevel.price)) { /* default only */ }
  const plans = renderPlans(sym);
  const prov = sym.provenance || {};
  const recent = sym.recent_events || [];
  el.innerHTML = `
    <div class="panel" style="margin-bottom:10px">
      <div class="hrow" style="justify-content:space-between">
        <div><h2 style="display:inline">${esc(sym.logical)} <span class="small muted">(${esc(sym.broker_symbol)} · ${esc(sym.class)})</span></h2></div>
        <div class="hrow">
          <span class="badge ${qLevelClass(q.level)}">quote ${esc(q.level||"n/a")} · age ${esc(fmtAge(q.age_sec))}</span>
          <span class="badge info">NY ${esc(q.time_ny||"—")}</span>
          <span class="badge ${spec.ok?"ok":"bad"}">spec guardian ${spec.ok?"OK":"FAIL"}</span>
          <span class="badge info">bars ${esc(health.bars??"—")} · last ${esc(health.last_bar_ny||"—")}</span>
        </div>
      </div>
      <div class="grid cols4" style="margin-top:8px">
        <div><h3>Quote & cost</h3><div class="kv">
          <span class="k">Bid / Ask</span><span class="nums">${fmtPrice(q.bid, sym.digits)} / ${fmtPrice(q.ask, sym.digits)}</span>
          <span class="k">Mid</span><span class="nums">${fmtPrice(q.mid, sym.digits)}</span>
          <span class="k">Spread</span><span class="nums">${fmt(q.spread_points,1)} pts = ${fmtPrice(q.spread_price, sym.digits+1)}</span>
          <span class="k">Quote age</span><span>${esc(fmtAge(q.age_sec))}</span>
        </div></div>
        <div><h3>Storm (MR-5b)</h3><div class="kv">
          <span class="k">Mood</span><span><span class="pill ${moodClass(mr.mood)}">${esc(mr.mood||"N/A")}</span> ${mr.warning_range_vs_spread?'<span class="badge bad">1h range &lt; 3× spread</span>':""}</span>
          <span class="k">Exp 1h RV</span><span class="nums">${fmt(mr.expected_1h_bps,2)} bps · ${fmt(mr.expected_1h_points,1)} pts</span>
          <span class="k">Exp 1d RV</span><span class="nums">${fmt(mr.expected_1d_bps,2)} bps · ${fmt(mr.expected_1d_points,1)} pts</span>
          <span class="k">Range/spread</span><span class="nums">${mr.range_spread_multiple!=null?fmt(mr.range_spread_multiple,2)+"×":"—"}</span>
          <span class="k">Cost/range</span><span class="nums">${mr.cost_to_range!=null?fmt(mr.cost_to_range*100,2)+"%":"—"}</span>
        </div></div>
        <div><h3>Fixed-risk sizing ($${fmt(mr.risk_usd,0)})</h3><div class="kv">
          <span class="k">SL distance</span><span class="nums">${fmt(mr.sl_distance_points,1)} pts = ${fmtPrice(mr.sl_distance_price, sym.digits+1)}</span>
          <span class="k">SL basis</span><span class="small">${esc(mr.sl_binding||"")}</span>
          <span class="k">Lot</span><span class="nums">${mr.sizing&&mr.sizing.ok?esc(fmtLot(mr.sizing.lot, spec.volume_step)):"—"}</span>
          <span class="k">Actual risk</span><span class="nums">${mr.sizing&&mr.sizing.ok?"$"+fmt(mr.sizing.actual_risk,2):"—"}</span>
          <span class="k">Cost/stop</span><span class="nums">${mr.cost_to_stop!=null?fmt(mr.cost_to_stop*100,2)+"%":"—"}</span>
        </div></div>
        <div><h3>D1.2 clock / sessions</h3><div class="kv">
          <span class="k">NY time</span><span class="nums">${esc(clock.ny_iso||"—")}</span>
          <span class="k">Session</span><span>${esc((clock.session||"").toUpperCase())} · session date ${esc(clock.session_date||"—")}</span>
          <span class="k">RTH</span><span>${esc(clock.rth_state||"n/a")}</span>
          <span class="k">Rollover</span><span>${clock.in_rollover?"<b>ACTIVE</b>":"in "+esc(fmtDur(clock.minutes_to_rollover))} (${esc(clock.rollover_window||"")})</span>
          <span class="k">Session range</span><span class="nums">${fmt(clock.session_range_points,1)} pts${clock.session_range_vs_spread!=null?" ("+fmt(clock.session_range_vs_spread,1)+"× spread)":""}</span>
        </div></div>
      </div>
      <div class="grid cols4" style="margin-top:8px">
        <div><h3>News (${esc(sym.currencies.join("/"))})</h3>
          <div>Active window: <span class="badge ${active.label==="clear"?"ok":"warn"}">${esc(active.label||"clear")}</span></div>
          ${(nw.next||[]).length?`<ul class="tight small" style="margin-top:4px">${nw.next.map(n=>`<li>${esc(n.currency)} <b>${esc(n.event_name)}</b> · ${n.minutes_until>=0?"in "+fmtDur(n.minutes_until):fmtDur(-n.minutes_until)+" ago"}</li>`).join("")}</ul>`:`<div class="small muted">No relevant high-impact events soon.</div>`}
        </div>
        <div><h3>Contract / spec guard</h3><div class="kv small">
          <span class="k">Broker</span><span>${esc(spec.broker_symbol||"—")} · trade_mode ${esc(spec.trade_mode??"—")}</span>
          <span class="k">Digits/Point</span><span class="nums">${esc(spec.digits??"—")} / ${esc(spec.point??"—")}</span>
          <span class="k">Tick size/value</span><span class="nums">${esc(spec.tick_size??"—")} / ${esc(spec.tick_value??"—")}</span>
          <span class="k">Volume min/step/max</span><span class="nums">${esc(spec.volume_min??"—")} / ${esc(spec.volume_step??"—")} / ${esc(spec.volume_max??"—")}</span>
          <span class="k">Stops level</span><span class="nums">${esc(spec.stops_level??"—")} pts · ${esc(spec.currency_profit||"")}</span>
        </div></div>
        <div><h3>Model provenance</h3><div class="small">
          <div><b>Volatility:</b> ${esc(prov.mr5b||mr.provenance||"")}</div>
          <div style="margin-top:3px"><b>Reversal risk:</b> ${esc(prov.reversal||"")}</div>
          <div class="muted">${esc(prov.reversal_detail||"")}</div>
          <div class="muted" style="margin-top:3px">${mr.calibration?`MR5b rows ${esc(mr.calibration.n_rows)} · train R² 1h ${fmt(mr.calibration.r2_1h,3)} / 1d ${fmt(mr.calibration.r2_1d,3)} · calibrated ${esc(mr.calibration.calibrated_at||"")}`:""}</div>
        </div></div>
        <div><h3>Health / warnings</h3>
          ${(health.warnings||[]).length?`<ul class="warn-list" style="color:var(--warn)">${health.warnings.map(w=>`<li>${esc(w)}</li>`).join("")}</ul>`:`<span class="badge ok">no local warnings</span>`}
          ${(sym.spec_baseline_warnings||[]).length?`<ul class="warn-list"><li>${sym.spec_baseline_warnings.map(esc).join("</li><li>")}</li></ul>`:""}
        </div>
      </div>
    </div>
    <div class="panel" style="margin-bottom:10px">
      <h2>Reference levels <span class="badge info">${(sym.levels||[]).length} active</span></h2>
      ${renderLevels(sym)}
    </div>
    <div class="grid cols2" style="margin-bottom:10px">
      <div class="panel">
        <h2>Trade-plan helper <span class="badge readonly">READ-ONLY</span></h2>
        <div class="small muted" style="margin-bottom:6px">Nearest support/resistance plans computed from the configured fixed-risk model. No order buttons; copy-only manual helper.</div>
        ${plans.def}
      </div>
      <div class="panel">
        <h2>Interactive plan calculator <span class="badge readonly">READ-ONLY</span></h2>
        <div class="calc-grid">
          <div class="field"><label>Side</label><select id="calc-side"><option value="long" ${CALC.side==="long"?"selected":""}>Long</option><option value="short" ${CALC.side==="short"?"selected":""}>Short</option></select></div>
          <div class="field"><label>Entry price</label><input id="calc-entry" type="number" step="any" value="${esc(CALC.entry??defaultEntryFor(sym))}"></div>
          <div class="field"><label>SL = ${esc(STATE.config_summary?.sl_expected_range_mult||1)}× Exp 1h RV (mult)</label><input id="calc-mult" type="number" step="0.1" value="${esc(CALC.mult)}"></div>
          <div class="field"><label>Risk USD</label><input id="calc-risk" type="number" step="1" value="${esc(CALC.risk)}"></div>
        </div>
        <div class="hrow" style="margin-top:8px">
          <button class="primary" onclick="updateCalc()">Recalculate (local)</button>
          <button onclick="copyPlan()">Copy plan text</button>
          ${plans.selLevel?`<span class="badge info">selected: ${esc(plans.selLevel.level_type)} @ ${esc(plans.selLevel.price_str)}</span>`:`<span class="small muted">Click a level row to load its price</span>`}
        </div>
        <div id="calc-result"></div>
      </div>
    </div>
    <div class="panel">
      <h2>Recent break events <span class="badge info">${recent.length}</span></h2>
      ${recent.length?`<div class="table-wrap"><table><thead><tr><th>Time NY</th><th>Level</th><th>Price</th><th>Side</th><th>Break context</th><th>Reversal risk</th></tr></thead><tbody>
        ${recent.map(ev=>`<tr><td class="nums small">${esc(ev.time_ny)}</td><td>${esc(ev.level_type)}</td><td class="nums">${esc(ev.price_str)}</td>
          <td>${ev.side>0?"above ↑":"below ↓"}</td>
          <td>${ev.touches_before_break===0?"<span class='tag green'>clean (0 prior wicks)</span>":`<span class='tag orange'>${ev.touches_before_break} prior wick(s)</span>`} <span class="small muted">${fmtDur(ev.age_min)} ago</span></td>
          <td>${riskHtml(ev.risk)}</td></tr>`).join("")}
      </tbody></table></div>`:`<div class="muted">No primary break events yet in loaded history.</div>`}
    </div>
  `;
  // recalc result box after DOM inserted
  updateCalc(true);
}

function defaultEntryFor(sym){ return sym?.quote?.mid || 0; }
function setLevelFilter(f){ LEVEL_FILTER = f; renderDetail(); }
function selectLevel(id){
  const sym = selectedSymbol(); if(!sym) return;
  SELECTED_LEVEL_ID = id;
  const lv = (sym.levels||[]).find(l=>l.id===id);
  if(lv){ CALC.entry = lv.price; }
  renderDetail();
}
function updateCalc(initial){
  const sym = selectedSymbol(); if(!sym) return;
  if(!initial){
    CALC.side = $("#calc-side")?.value || CALC.side;
    CALC.entry = Number($("#calc-entry")?.value);
    CALC.mult = Number($("#calc-mult")?.value);
    CALC.risk = Number($("#calc-risk")?.value);
  }
  const el = $("#calc-result"); if(!el) return;
  const calc = winfo(sym, CALC.side, Number(CALC.entry)||0, Number(CALC.mult)||1, Number(CALC.risk)||100);
  const lotS = fmtLot(calc.lot, sym.spec?.volume_step);
  el.innerHTML = `
    <div class="plan-box">${esc(`${calc.side.toUpperCase()} ${sym.logical} @ ${fmtPrice(calc.entry, sym.digits)} | SL ${fmtPrice(calc.sl, sym.digits)} (${calc.slPts.toFixed(1)} pts) | TP1 ${fmtPrice(calc.tps[0]?.price, sym.digits)} | TP2 ${fmtPrice(calc.tps[1]?.price, sym.digits)} | lot ${lotS} | risk $${calc.actualRisk.toFixed(2)}`)}</div>
    <div class="small muted" style="margin-top:4px">SL distance = max(Exp 1h RV × ${Number(CALC.mult)||1}, broker min stop, 2× spread); tick_size=${esc(sym.spec?.tick_size)} tick_value=${esc(sym.spec?.tick_value)}.</div>
    ${calc.warns.length?`<ul class="warn-list">${calc.warns.map(w=>`<li>${esc(w)}</li>`).join("")}</ul>`:""}
  `;
  window.__lastPlanText = `${calc.side.toUpperCase()} ${sym.logical} @ ${fmtPrice(calc.entry, sym.digits)} | SL ${fmtPrice(calc.sl, sym.digits)} (${calc.slPts.toFixed(1)} pts) | TP1 ${fmtPrice(calc.tps[0]?.price, sym.digits)} | TP2 ${fmtPrice(calc.tps[1]?.price, sym.digits)} | lot ${lotS} | risk $${calc.actualRisk.toFixed(2)}`;
}
function copyPlan(){
  const text = window.__lastPlanText || "";
  if(!text) return;
  if(navigator.clipboard){ navigator.clipboard.writeText(text).catch(()=>{}); }
  else {
    const ta=document.createElement("textarea"); ta.value=text; document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove();
  }
  const btn = event?.target; if(btn){ const old=btn.textContent; btn.textContent="Copied"; setTimeout(()=>btn.textContent=old, 800); }
}

function renderFooter(){
  $("#footer").innerHTML = `
    <div class="footer">
      <b>Read-only monitor.</b> No order placement, no trade execution, no modification of the frozen PV-1b lockbox.
      FX reversal-risk labels come from the frozen PV-1b CE-2 all8e OLS linear-probability model (calibrated on 2020–2026 FX data; uncalibrated probabilities, not a signal).
      Non-FX reversal-risk labels come from per-symbol own-history MT5 M1 calibrations (OLS linear-probability on RL-1-style level events; check n/AUC shown in tooltips).
      MR-5b volatility forecasts (HAR4 + quadratic + causal db4 wavelets) are per-symbol risk/regime estimates (RV bps), not directional alpha; expected range below 3× live spread is flagged.
      Expected range (RV) is converted to price/points with the live mid and broker point; position sizing uses live TickSize/TickValue/volume step, never FX pip assumptions for indices/oil/metals.
      D1.2 clock uses America/New_York with DST via zoneinfo; broker server times use configured server zone (${esc(STATE.config_summary?.server_tz||"")}).
    </div>`;
}

function render(){
  renderHeader();
  renderAlerts();
  renderTopPanels();
  renderSymbolCards();
  renderDetail();
  renderFooter();
}

async function poll(){
  if(!isHttp) return;
  try{
    const r = await fetch("./storm_radar_state.json?ts="+Date.now(), {cache:"no-store"});
    if(r.ok){
      const st = await r.json();
      STATE = st;
      render();
    }
  }catch(e){ /* keep previous state */ }
}

window.addEventListener("DOMContentLoaded", ()=>{
  render();
  // event delegation for calculator inputs (both http and file modes)
  document.addEventListener("change", (e)=>{
    if(["calc-side","calc-entry","calc-mult","calc-risk"].includes(e.target?.id)) updateCalc();
  });
  if(isHttp){
    const rs = Math.max(1000, (Number(STATE.refresh_sec)||5)*1000);
    setInterval(poll, rs);
  } else {
    const rs = Math.max(8000, (Number(STATE.refresh_sec)||5)*2000);
    setTimeout(()=>location.reload(), rs);
  }
});
window.addEventListener("hashchange", ()=>{ SELECTED = decodeURIComponent(location.hash.replace("#","")); render(); });
"""


def render_dashboard(state: dict[str, Any], serve_mode: bool = False) -> str:
    state_json = json.dumps(state, separators=(",", ":"), allow_nan=False)
    # protect against closing script tags inside JSON
    state_json = state_json.replace("</", "<\\/")
    html = _TEMPLATE
    html = html.replace("__TITLE__", "Storm Radar + Level Monitor — read-only")
    html = html.replace("__CSS__", _CSS)
    html = html.replace("__STATE_JSON__", state_json)
    html = html.replace("__JS__", _JS)
    return html


_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:,">
<title>__TITLE__</title>
<style>__CSS__</style>
</head>
<body>
<header id="header"></header>
<main>
  <section id="alerts"></section>
  <section id="top-panels"></section>
  <section>
    <h2>Symbols — click to inspect levels &amp; plans</h2>
    <div id="symbol-cards"></div>
  </section>
  <section id="detail"></section>
  <div id="footer"></div>
</main>
<script>
window.__STATE__ = __STATE_JSON__;
__JS__
</script>
</body>
</html>
"""
