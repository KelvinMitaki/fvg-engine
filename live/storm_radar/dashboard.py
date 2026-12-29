"""Self-contained local HTML dashboard renderer for Storm Radar."""
from __future__ import annotations

import json
from typing import Any


_CSS = r"""
:root{
  --bg:#080d15; --bg2:#0d1421; --panel:#111a29; --panel2:#162234; --line:#22324a;
  --text:#eaf1fb; --muted:#8ea3be; --dim:#667b96; --accent:#4da3ff; --accent2:#8b7cff;
  --ok:#3ad29f; --warn:#ffb020; --bad:#ff6161; --info:#6cb6ff;
  --calm:#3ad29f; --normal:#6cb6ff; --storm:#ff6161;
  --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
}
*{box-sizing:border-box}
html,body{max-width:100%}
body{margin:0;background:radial-gradient(1200px 600px at 20% -10%,#12233b 0%,var(--bg) 55%) no-repeat,var(--bg);color:var(--text);font-family:var(--sans);font-size:13px;line-height:1.35}
a{color:var(--accent)}
header{position:sticky;top:0;z-index:20;background:rgba(8,13,21,.94);backdrop-filter:blur(10px);border-bottom:1px solid var(--line);padding:9px 16px}
.topbar{display:flex;gap:8px 12px;align-items:center;flex-wrap:wrap;max-width:1600px;margin:0 auto}
.brand{display:flex;align-items:center;gap:8px;margin-right:4px}
h1{font-size:16px;margin:0;letter-spacing:.2px;white-space:nowrap}
h2{font-size:14px;margin:0 0 8px 0}
h3{font-size:11px;margin:0 0 6px 0;color:var(--muted);text-transform:uppercase;letter-spacing:.7px}
h4{font-size:12px;margin:10px 0 5px 0;color:#cbd9ec}
.sub{color:var(--muted);font-size:11px;overflow-wrap:anywhere}
.muted{color:var(--muted)}
.dim{color:var(--dim)}
.small{font-size:11px}
.mono,.nums{font-family:var(--mono);font-variant-numeric:tabular-nums}
.badge{display:inline-flex;align-items:center;gap:5px;padding:2px 8px;border-radius:999px;border:1px solid var(--line);background:var(--panel2);font-size:11px;white-space:nowrap;line-height:1.25}
.badge.ok{border-color:#1f6b55;color:var(--ok);background:#0d2a23}
.badge.warn{border-color:#7a5a12;color:var(--warn);background:#2b2109}
.badge.bad{border-color:#7a2525;color:var(--bad);background:#341416}
.badge.info{border-color:#28527a;color:var(--info);background:#10243a}
.badge.na{border-color:#2c3b52;color:var(--muted);background:var(--panel2)}
.badge.readonly{border-color:#3b5bdb;color:#a9beff;font-weight:700;background:#111c3f}
.badge.accent{border-color:#51448f;color:#c2b8ff;background:#1b1740}
.pill{display:inline-flex;align-items:center;padding:1px 8px;border-radius:999px;font-size:11px;font-weight:700}
.pill.Calm{background:#0f3328;color:var(--calm)}
.pill.Normal{background:#112d49;color:var(--normal)}
.pill.Stormy{background:#431819;color:var(--storm)}
.pill.NA{background:#243044;color:var(--muted)}
main{padding:12px 16px 42px;max-width:1600px;margin:0 auto}
section{margin-bottom:12px}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:11px 13px;box-shadow:0 8px 24px rgba(0,0,0,.16)}
.grid{display:grid;gap:10px}
.grid>*{min-width:0}
.cols2{grid-template-columns:repeat(2,minmax(0,1fr))}
.cols3{grid-template-columns:repeat(3,minmax(0,1fr))}
.cols4{grid-template-columns:repeat(4,minmax(0,1fr))}
@media(max-width:1100px){.cols4{grid-template-columns:repeat(2,minmax(0,1fr))}.cols3{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:900px){.cols2{grid-template-columns:1fr}}
.kv{display:grid;grid-template-columns:minmax(105px,auto) 1fr;gap:4px 10px;font-size:12px}
.kv .k{color:var(--muted)}
.watch-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:8px}
.asset-card{position:relative;background:linear-gradient(180deg,var(--panel2),var(--panel));border:1px solid var(--line);border-radius:11px;padding:10px 11px;cursor:pointer;transition:border-color .12s,transform .12s,box-shadow .12s}
.asset-card:hover{border-color:#3c5e8a;transform:translateY(-1px)}
.asset-card.selected{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent) inset,0 8px 22px rgba(0,0,0,.25)}
.asset-top{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px}
.asset-sym{font-size:15px;font-weight:800;letter-spacing:.2px}
.asset-price{font-size:15px;font-weight:700}
.asset-row{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-top:5px;font-size:12px}
.asset-label{color:var(--muted)}
.asset-card .break-flag{position:absolute;top:-7px;right:8px}
.tabs{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px}
.tab{background:var(--panel2);color:var(--muted);border:1px solid var(--line);border-radius:9px;padding:6px 12px;font-size:12px;font-weight:650;cursor:pointer}
.tab:hover{color:var(--text)}
.tab.active{border-color:var(--accent);color:#fff;background:#122a49}
.tab .count{color:var(--dim);font-weight:500;margin-left:4px}
.tab.active .count{color:#a9c7ee}
.person-head{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px}
.person-title{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.person-title .name{font-size:18px;font-weight:800}
.hero-move{font-size:22px;font-weight:750;letter-spacing:-.2px;line-height:1.15}
.hero-sub{font-size:11px;color:var(--muted);margin-top:2px}
.plan-ready{background:#0b1320;border:1px dashed #2e4463;border-radius:9px;padding:9px 10px;margin-top:7px}
.plan-ready .plan-text{font-family:var(--mono);font-size:11.5px;color:#d9e6f7;white-space:pre-wrap;overflow-wrap:anywhere}
.plan-row{display:flex;justify-content:space-between;align-items:flex-start;gap:8px}
.warn-box{margin-top:8px;border:1px solid #6b4a12;background:#241b0b;color:var(--warn);border-radius:8px;padding:7px 9px;font-size:12px}
.warn-list{margin:4px 0 0;padding-left:18px;color:var(--warn);font-size:11px}
.filters{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px;align-items:center}
.filters button{background:var(--panel2);color:var(--muted);border:1px solid var(--line);border-radius:8px;padding:5px 9px;font-size:11.5px;cursor:pointer}
.filters button.active{border-color:var(--accent);color:#fff;background:#122a49}
.filters button:hover{color:var(--text)}
.table-wrap{max-height:560px;overflow:auto;border:1px solid #1d2b40;border-radius:9px}
table{width:100%;border-collapse:collapse;font-size:12px}
th,td{padding:5px 7px;border-bottom:1px solid #1c293c;text-align:left;vertical-align:top}
th{color:var(--muted);font-weight:650;font-size:10.5px;text-transform:uppercase;letter-spacing:.4px;position:sticky;top:0;background:var(--panel);z-index:1}
tr.clickable{cursor:pointer}
tr.clickable:hover{background:#152238}
tr.selected{background:#152a45}
.levels-table{table-layout:fixed}
.levels-table th,.levels-table td{overflow-wrap:anywhere;word-break:break-word}
.levels-table td .nums{white-space:nowrap}
.tag{display:inline-block;padding:1px 6px;border-radius:5px;background:#1b283a;border:1px solid #2d4160;font-size:10px;margin:1px 2px 1px 0;white-space:normal}
.tag.green{border-color:#1f6b55;color:var(--ok)}
.tag.blue{border-color:#28527a;color:var(--info)}
.tag.orange{border-color:#7a5a12;color:var(--warn)}
.tag.red{border-color:#7a2525;color:var(--bad)}
.tag.purple{border-color:#4b3a8a;color:#c0b0ff}
.tag.gray{border-color:#2c3b52;color:var(--muted)}
.alert-row{display:flex;gap:9px;align-items:flex-start;padding:8px 9px;border:1px solid #1e2d43;border-radius:9px;background:var(--panel2);margin-bottom:6px;flex-wrap:wrap}
.alert-row .main{flex:1 1 260px;min-width:0}
.alert-row .title{font-weight:650}
.alert-row .meta{color:var(--muted);font-size:11px;margin-top:2px}
details.acc{margin-top:9px;background:var(--panel);border:1px solid var(--line);border-radius:11px;padding:0}
details.acc>summary{cursor:pointer;list-style:none;padding:10px 13px;font-weight:700;font-size:13px;display:flex;align-items:center;justify-content:space-between;gap:8px}
details.acc>summary::-webkit-details-marker{display:none}
details.acc>summary::after{content:"▸";color:var(--muted);font-size:12px;transition:transform .12s}
details.acc[open]>summary::after{transform:rotate(90deg)}
details.acc>summary:hover{background:#131f30;border-radius:11px}
details.acc>.acc-body{padding:0 13px 12px 13px;border-top:1px solid #1c2a3e}
details.sub-acc{margin-top:7px;border:1px solid #203049;border-radius:8px;padding:0;background:#0e1726}
details.sub-acc>summary{cursor:pointer;padding:8px 10px;font-weight:600;font-size:12px;list-style:none}
details.sub-acc>summary::-webkit-details-marker{display:none}
details.sub-acc>summary::after{content:" +";color:var(--muted);font-size:11px}
details.sub-acc[open]>summary::after{content:" −"}
details.sub-acc>.sub-body{padding:0 10px 10px 10px}
.calc-grid{display:grid;grid-template-columns:repeat(4,minmax(90px,1fr));gap:8px;align-items:end}
@media(max-width:760px){.calc-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
.field{display:flex;flex-direction:column;gap:3px;min-width:0}
.field label{font-size:11px;color:var(--muted)}
input,select,button{background:var(--panel2);color:var(--text);border:1px solid var(--line);border-radius:7px;padding:6px 8px;font-size:12px;font-family:var(--sans)}
input,select{width:100%;min-width:0}
button{cursor:pointer}
button.primary{background:#1d4ed8;border-color:#2f65ff;color:#fff;font-weight:700}
button.ghost{background:#132136}
button:hover{filter:brightness(1.1)}
.contrib-list{display:flex;flex-wrap:wrap;gap:5px}
.contrib-chip{display:inline-flex;align-items:center;gap:5px;padding:2px 7px;border-radius:6px;border:1px solid #2c3d56;background:#111c2d;font-size:11px;white-space:nowrap}
.contrib-chip .cur{font-weight:700;color:#dbe7f7}
.contrib-chip .val{font-family:var(--mono)}
.contrib-chip.pos{border-color:#1f6b55}
.contrib-chip.pos .val{color:var(--ok)}
.contrib-chip.neg{border-color:#7a2525}
.contrib-chip.neg .val{color:var(--bad)}
.news-list{display:flex;flex-direction:column;gap:4px}
.news-row{display:flex;gap:8px;align-items:baseline;flex-wrap:wrap;padding:4px 0;border-bottom:1px solid #1b293c}
.empty-box{padding:14px;text-align:center;color:var(--muted);border:1px dashed #2a3c57;border-radius:9px}
.footer{margin-top:14px;color:var(--dim);font-size:11px;line-height:1.55}
.live-dot{width:7px;height:7px;border-radius:50%;background:var(--ok);display:inline-block}
.live-dot.offline{background:var(--bad)}
.hidden{display:none!important}
.divider{height:1px;background:#1c2a3e;margin:10px 0}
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
  const st = Number(step)||0.01;
  let dec = 0; let x = st;
  while(x < 1 && dec < 8){ x *= 10; dec++; }
  return Number(lot).toFixed(Math.min(8, Math.max(0, dec)));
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
const truncate = (s, n) => {
  s = String(s||"");
  return s.length > n ? s.slice(0, Math.max(0,n-1)) + "…" : s;
};
const signed = (v, d=1) => {
  if(v===null||v===undefined||Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  return (n>0?"+":"") + fmt(n, d);
};
const fmtPct = (v, d=1) => {
  if(v===null||v===undefined||Number.isNaN(Number(v))) return "—";
  return fmt(Number(v)*100, d) + "%";
};

//--- unit / plain-English helpers ------------------------------------------
function pipMult(sym){
  const d = Number(sym?.digits ?? 5);
  return (sym?.class === "fx" && (d === 5 || d === 3)) ? 10 : 1;
}
function moveUnit(sym){ return sym?.class === "fx" ? "pips" : "pts"; }
function fmtPlainMove(sym, brokerPoints, digits=1){
  if(brokerPoints===null||brokerPoints===undefined||Number.isNaN(Number(brokerPoints))) return "—";
  const v = Number(brokerPoints) / (sym?.class === "fx" ? pipMult(sym) : 1);
  return `${fmt(v, digits)} ${moveUnit(sym)}`;
}
function fmtPlainPriceMove(sym, priceMove, digits=1){
  const pt = Number(sym?.spec?.point || 0);
  if(!(pt>0) || priceMove===null || priceMove===undefined) return "—";
  return fmtPlainMove(sym, Number(priceMove)/pt, digits);
}

const LEVEL_NAMES = {
  prev_day_high:"Previous Day High", prev_day_low:"Previous Day Low",
  prev_day_open:"Previous Day Open", prev_day_close:"Previous Day Close",
  day_open:"Today's Open",
  prev_week_high:"Last Week High", prev_week_low:"Last Week Low",
  prev_week_close:"Last Week Close", week_open:"This Week's Open",
  prev_month_high:"Last Month High", prev_month_low:"Last Month Low",
  prev_month_close:"Last Month Close", month_open:"This Month's Open",
  asia_high:"Asia High", asia_low:"Asia Low",
  london_high:"London High", london_low:"London Low",
  ny_high:"New York High", ny_low:"New York Low",
  rth_open:"US Cash Open (09:30 NY)",
  m15_swing_high:"15m Swing High", m15_swing_low:"15m Swing Low"
};
function plainLevelName(lt){
  if(LEVEL_NAMES[lt]) return LEVEL_NAMES[lt];
  return String(lt||"").replace(/_/g," ").replace(/\b\w/g, c=>c.toUpperCase());
}
function plainFamily(f){
  const map = {daily:"Daily", weekly:"Weekly", monthly:"Monthly", session:"Session", swing:"15m Swing"};
  return map[String(f||"").toLowerCase()] || String(f||"");
}
const MOOD_TEXT = {
  Calm:"Quiet movement expected",
  Normal:"Normal movement expected",
  Stormy:"Wide swings expected",
  "N/A":"Forecast pending"
};

function plainRisk(risk, hasBreak){
  if(!hasBreak) return {text:"Scored after break", cls:"na", tip:"Reversal risk is scored when a level breaks."};
  if(!risk) return {text:"Risk pending", cls:"warn", tip:"Reversal model is still scoring this break."};
  if(!risk.available) return {text:"Risk pending", cls:"warn", tip:"The reversal model is not available for this asset yet."};
  const p = Number(risk.p);
  if(risk.label === "High"){
    const capped = (Number.isFinite(p) && p >= 0.85) ? "~85%+" : "~80%+";
    return {
      text:`High Reversal Risk (${capped})`, cls:"bad",
      tip:"Calibrated probability at or above ~78% (display capped at ~80%+/~85%+). High chance of a pullback after this break — never a guarantee."
    };
  }
  if(risk.label === "Medium"){
    return {
      text:"Moderate / Mixed Risk", cls:"warn",
      tip:"Calibrated probability roughly 40–78% — mixed odds of a pullback versus holding beyond the level."
    };
  }
  return {
    text:"Low Reversal Risk", cls:"ok",
    tip:"Calibrated probability below ~40% — lower-than-typical reversal risk. Not a guarantee."
  };
}
function riskBadge(risk, hasBreak){
  const r = plainRisk(risk, hasBreak);
  return `<span class="badge ${r.cls}" title="${esc(r.tip)}">${esc(r.text)}</span>`;
}

function plainLevelStatus(lv){
  if(!lv) return "—";
  const pb = lv.post_break;
  if(!pb){
    if((lv.touches||0) === 0) return "Untouched";
    if((lv.touches||0) === 1) return "First Touch";
    return `Previously Wicked (${lv.touches}×)`;
  }
  const age = Math.max(0, Math.round(Number(pb.age_min)||0));
  const back = (pb.back_inside_first_min!==null && pb.back_inside_first_min!==undefined)
    ? Math.max(0, Math.round(Number(pb.back_inside_first_min))) : null;
  switch(pb.state){
    case "just_broke": return `Just Broke (${age}m)`;
    case "holding_outside":
    case "holding_outside_long": return `Holding Outside (${age}m)`;
    case "back_inside": return `Snapped Back Inside (${back!==null?back:age}m)`;
    case "back_inside_then_outside": return "Pulled Back, Now Outside Again";
    case "quick_reclaim": return `Snapped Back Inside (${back!==null?back:age}m)`;
    case "quick_reclaim_then_outside": return "Snapped Back Inside, Now Outside Again";
    case "late_reclaim": return back!==null ? `Pulled Back Inside (${back}m)` : "Pulled Back Inside";
    case "late_reclaim_then_outside": return "Pulled Back, Now Outside Again";
    default: return "Broke Level";
  }
}
function plainBreakType(lv){
  if(!lv) return "";
  const pb = lv.post_break;
  if(pb){
    const n = Number(pb.touches_before_break||0);
    return n === 0 ? "First Touch Break" : `Previously Wicked (${n}×)`;
  }
  const n = Number(lv.touches||0);
  if(n === 0) return "Untouched";
  if(n === 1) return "First Touch";
  return `Previously Wicked (${n}×)`;
}
function plainExhaustion(ex){
  if(!ex) return null;
  switch(ex.state){
    case "exhausted": return {text:"Move stretched before break", cls:"red", tip:`Price already moved ${fmt(ex.travel_r60,2)}× the recent 60m range into the level.`};
    case "extended": return {text:"Extended approach", cls:"orange", tip:`Price already moved ${fmt(ex.travel_r60,2)}× the recent 60m range into the level.`};
    case "fresh": return {text:"Fresh approach", cls:"green", tip:"Price has not run far into the level."};
    case "normal": return {text:"Normal approach", cls:"blue", tip:"Approach is within a normal distance."};
    default: return null;
  }
}
function plainWarning(w){
  let s = String(w||"");
  if(!s) return "";
  s = s.replace(/m15_swing_(high|low)/gi, (m,a)=>plainLevelName("m15_swing_"+a.toLowerCase()));
  const lvlNames = Object.keys(LEVEL_NAMES).sort((a,b)=>b.length-a.length);
  for(const k of lvlNames){
    s = s.replace(new RegExp(k,"gi"), LEVEL_NAMES[k]);
  }
  s = s.replace(/expected 1h range < 3x live spread/gi, "Spread is expensive versus the expected 1h move");
  s = s.replace(/expected 1h range < 3x spread/gi, "Spread is expensive versus the expected 1h move");
  s = s.replace(/news window:\s*([a-z0-9]+)/gi, (_m,x)=>{
    const map = {pre30:"high-impact news within 30 minutes after", post30:"high-impact news just released", pre60:"high-impact news within 60 minutes", post60:"high-impact news recently released"};
    return map[String(x).toLowerCase()] || "high-impact news window";
  });
  s = s.replace(/rollover window/gi, "Rollover window — spreads can widen");
  s = s.replace(/level already wicked before break/gi, "Level had prior wicks before the break");
  s = s.replace(/pre-break exhausted\s*\(([^)]+)\)/gi,
    (_m, x)=>`Price stretched before the break (${String(x).replace(/R60/gi,"× recent 60m range")})`);
  s = s.replace(/pre-break extended\s*\(([^)]+)\)/gi,
    (_m, x)=>`Price already extended into the level (${String(x).replace(/R60/gi,"× recent 60m range")})`);
  s = s.replace(/lot clamped to volume_max ([0-9.]+)/gi,
    (_m, v)=>`Lot size capped at broker maximum ${v}`);
  s = s.replace(/R60/gi, "recent 60m range");
  s = s.replace(/minimum lot ([0-9.]+) risks \$([0-9.]+) \(target \$([0-9.]+)\)/gi,
    (_m, lot, risk, target)=>`Minimum lot ${lot} risks $${risk} (target $${target})`);
  s = s.replace(/SL distance below broker stops_level (\d+) points/gi,
    (_m, pts)=>`Stop-loss is tighter than the broker minimum (${pts} points)`);
  s = s.replace(/SL below stops_level (\d+) pts/gi,
    (_m, pts)=>`Stop-loss is tighter than the broker minimum (${pts} points)`);
  s = s.replace(/min lot ([0-9.]+) risks \$([0-9.]+) vs target \$([0-9.]+)/gi,
    (_m, lot, risk, target)=>`Minimum lot ${lot} risks $${risk} versus target $${target}`);
  s = s.replace(/expected 1h RV/gi, "expected 1h move");
  s = s.replace(/\s+/g," ").trim();
  return s;
}
function plainAlertText(a){
  let t = String(a?.text || "");
  t = t.replace(/p=[0-9.]+/gi, "").replace(/\s+/g," ").trim();
  const lvlNames = Object.keys(LEVEL_NAMES).sort((a,b)=>b.length-a.length);
  for(const k of lvlNames){
    t = t.replace(new RegExp(k,"gi"), LEVEL_NAMES[k]);
  }
  t = t.replace(/reversal risk High/gi, "High Reversal Risk");
  t = t.replace(/reversal risk Medium/gi, "Moderate Reversal Risk");
  t = t.replace(/reversal risk Low/gi, "Low Reversal Risk");
  t = t.replace(/Storm mood: expected 1h RV ([0-9.]+) bps/gi, "Storm mood: wide 1h move expected");
  t = t.replace(/expected 1h range ([0-9.]+) pts is < 3x spread \(([0-9.]+)x\)/gi,
    "expected 1h move is less than 3× the spread");
  t = t.replace(/quote stale \(([^)]*)\) or missing/gi, "price quote is missing or stale ($1)");
  t = t.replace(/quote age /gi, "price quote age ");
  t = t.replace(/EA heartbeat age/gi, "MT5 feed heartbeat age");
  t = t.replace(/EA busy seeding history/gi, "MT5 feed is seeding history");
  t = t.replace(/news window (pre30|post30|pre60|post60)/gi, "high-impact news window ($1)");
  t = t.replace(/history seeding pending/gi, "History seeding pending");
  t = t.replace(/ break /gi, " broke at ");
  t = t.replace(/HIGH/gi,"High").replace(/MEDIUM/gi,"Medium");
  t = t.replace(/\(\)/g,"").replace(/\s+,/g,",").replace(/\s+/g," ").trim();
  return t;
}
function feedLabel(){
  const f = STATE.feed || {};
  const lvl = f.level || "crit";
  if(lvl === "ok") return {text:`Feed OK · ${fmtAge(f.heartbeat_age_sec)}`, cls:"ok"};
  if(lvl === "warn") return {text:`Feed WARN · ${fmtAge(f.heartbeat_age_sec)}`, cls:"warn"};
  return {text:`Feed STALE · ${fmtAge(f.heartbeat_age_sec)}`, cls:"bad"};
}
function costClass(mr){
  if(!mr) return "na";
  if(mr.warning_range_vs_spread) return "bad";
  const c = mr.cost_to_range;
  if(c===null||c===undefined||Number.isNaN(Number(c))) return "na";
  if(Number(c) <= 0.10) return "ok";
  if(Number(c) <= 0.25) return "warn";
  return "bad";
}
function costText(mr){
  if(!mr || mr.cost_to_range===null || mr.cost_to_range===undefined) return "—";
  return fmtPct(mr.cost_to_range, 1);
}
function shortCurrency(pair){
  pair = String(pair||"").toUpperCase();
  if(pair.length === 6){
    const b = pair.slice(0,3), q = pair.slice(3,6);
    return b === "USD" ? q : b;
  }
  return pair;
}
function contribChips(contrib){
  const items = Object.entries(contrib||{}).sort((a,b)=>Math.abs(Number(b[1]?.usd_contribution_bps||0))-Math.abs(Number(a[1]?.usd_contribution_bps||0)));
  if(!items.length) return `<span class="muted small">—</span>`;
  return `<div class="contrib-list">${items.map(([pair,c])=>{
    const v = Number(c?.usd_contribution_bps || 0);
    return `<span class="contrib-chip ${v>=0?"pos":"neg"}" title="${esc(pair)} contribution to USD strength: ${signed(v,2)} bps"><span class="cur">${esc(shortCurrency(pair))}</span><span class="val">${signed(v,1)}</span></span>`;
  }).join("")}</div>`;
}

//--- app state -------------------------------------------------------------
function uiGet(key){
  try{ const v = localStorage.getItem(key); if(v!==null) return v; }catch(e){}
  try{ return sessionStorage.getItem(key); }catch(e){ return null; }
}
function uiSet(key, val){
  try{ localStorage.setItem(key, val); }catch(e){}
  try{ sessionStorage.setItem(key, val); }catch(e){}
}
function loadOpenDetails(){
  try{
    const raw = uiGet("storm_open_details_v1");
    if(!raw) return new Set();
    const arr = JSON.parse(raw);
    return new Set(Array.isArray(arr) ? arr.filter(x=>typeof x === "string") : []);
  }catch(e){ return new Set(); }
}
function saveOpenDetails(){
  uiSet("storm_open_details_v1", JSON.stringify(Array.from(OPEN_DETAILS)));
}

let STATE = window.__STATE__ || {};
let SELECTED = uiGet("storm_selected") || null;
let ACTIVE_TAB = ["prep","levels","breaks"].includes(uiGet("storm_active_tab")) ? uiGet("storm_active_tab") : "prep";
let LEVEL_FILTER = ["all","untouched","broke","stacked"].includes(uiGet("storm_level_filter")) ? uiGet("storm_level_filter") : "all";
let SHOW_ALL_SWINGS = uiGet("storm_show_all_swings") === "1";
let SELECTED_LEVEL_ID = null;
let CALC = {side:"long", entry:null, mult:null, risk:null};
const OPEN_DETAILS = loadOpenDetails();
let isHttp = location.protocol === "http:" || location.protocol === "https:";

function isDetailOpen(id){ return OPEN_DETAILS.has(id); }
function toggleDetail(id, open){
  if(open) OPEN_DETAILS.add(id); else OPEN_DETAILS.delete(id);
  saveOpenDetails();
}
function setSelected(sym){
  if(SELECTED === sym) return;
  SELECTED = sym; SELECTED_LEVEL_ID = null;
  ACTIVE_TAB = "prep"; LEVEL_FILTER = "all"; SHOW_ALL_SWINGS = false;
  uiSet("storm_selected", sym);
  uiSet("storm_active_tab", ACTIVE_TAB);
  uiSet("storm_level_filter", LEVEL_FILTER);
  uiSet("storm_show_all_swings", "0");
  CALC = {side:"long", entry:null, mult:CALC.mult, risk:CALC.risk};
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
function setTab(tab){
  ACTIVE_TAB = tab;
  uiSet("storm_active_tab", tab);
  renderDetail();
}
function setLevelFilter(f){
  LEVEL_FILTER = f;
  uiSet("storm_level_filter", f);
  renderDetail();
}
function toggleSwings(){
  SHOW_ALL_SWINGS = !SHOW_ALL_SWINGS;
  uiSet("storm_show_all_swings", SHOW_ALL_SWINGS ? "1" : "0");
  renderDetail();
}
function selectLevel(id){
  const sym = selectedSymbol(); if(!sym) return;
  SELECTED_LEVEL_ID = id;
  const lv = (sym.levels||[]).find(l=>l.id===id);
  if(lv){ CALC.entry = lv.price; }
  renderDetail();
}

//--- header ----------------------------------------------------------------
function renderHeader(){
  const f = STATE.feed || {};
  const st = f.status || {};
  const clocks = STATE.clocks || {};
  const fx = clocks.fx || {};
  const fl = feedLabel();
  const alerts = STATE.alerts || [];
  const nHigh = alerts.filter(a=>a.severity==="high").length;
  const nMed = alerts.filter(a=>a.severity==="medium").length;
  const newsUp = STATE.news?.upcoming || [];
  const nextNews = newsUp.find(n => n.minutes_until === null || Number(n.minutes_until) >= -5);
  const newsText = nextNews
    ? `Next news: ${esc(nextNews.currency)} ${esc(truncate(nextNews.event_name, 28))} · ${Number(nextNews.minutes_until)<=0 ? "now" : "in "+fmtDur(nextNews.minutes_until)}`
    : "No high-impact news soon";
  const usdLabel = String(STATE.usd_strength?.summary_label || "n/a").toUpperCase();
  const usdCls = usdLabel === "STRONG" ? "ok" : (usdLabel === "WEAK" ? "bad" : "info");
  const rollCls = fx.in_rollover ? "warn" : "info";
  const rollText = fx.in_rollover ? "Rollover ACTIVE" : `Rollover in ${fmtDur(fx.minutes_to_rollover)}`;
  const liveDot = `<span class="live-dot ${isHttp?"":"offline"}"></span>`;
  const sessionName = ({asia:"ASIA", london:"LONDON", ny:"NEW YORK"})[fx.session] || String(fx.session||"").toUpperCase();
  $("#header").innerHTML = `
    <div class="topbar">
      <div class="brand"><h1>Storm Radar</h1><span class="badge readonly">READ-ONLY</span></div>
      <span class="badge info">NY ${esc(fx.ny_hhmm||"—")} · ${esc(sessionName)}</span>
      <span class="badge ${rollCls}">${esc(rollText)}</span>
      <span class="badge info" title="${esc(nextNews?.ny_time||"")}">${newsText}</span>
      <span class="badge ${usdCls}">USD Strength: ${esc(usdLabel)}</span>
      <span class="badge ${fl.cls}">${esc(fl.text)}</span>
      ${(nHigh||nMed) ? `<span class="badge ${nHigh?"bad":"warn"}">${nHigh?nHigh+" high · ":""}${nMed} alerts</span>` : ""}
      <span class="badge info"><span class="live-dot ${isHttp?"":"offline"}"></span>${isHttp?`live ${esc(STATE.refresh_sec||5)}s`:"auto-refresh"}</span>
    </div>
  `;
}

//--- watchlist -------------------------------------------------------------
function findRecentBreak(sym, maxAgeMin=15){
  const evs = sym?.recent_events || [];
  return evs.find(e => e.age_min!==null && e.age_min!==undefined && Number(e.age_min) <= maxAgeMin) || null;
}
function renderWatchlist(){
  const list = STATE.symbols || [];
  const sel = selectedSymbol();
  const html = list.map(s=>{
    const q = s.quote || {}, mr = s.mr5b || {};
    const recentBreak = findRecentBreak(s, 15);
    const costCls = costClass(mr);
    const price = fmtPrice(q.mid, s.digits);
    const move = fmtPlainMove(s, mr.expected_1h_points, 1);
    return `<div class="asset-card ${sel && sel.logical===s.logical ? "selected":""}" onclick="setSelected('${esc(s.logical)}')" title="${esc(s.broker_symbol)} · click for trade prep">
      ${recentBreak ? `<span class="badge bad break-flag">Level just broke</span>` : ""}
      <div class="asset-top">
        <span class="asset-sym">${esc(s.logical)}</span>
        <span class="asset-price nums">${price}</span>
      </div>
      <div class="asset-row">
        <span class="asset-label">Mood</span>
        <span class="pill ${["Calm","Normal","Stormy"].includes(mr.mood)?mr.mood:"NA"}" title="${esc(MOOD_TEXT[mr.mood]||"")}">${esc(mr.mood||"N/A")}</span>
      </div>
      <div class="asset-row">
        <span class="asset-label">Expected 1h move</span>
        <span class="nums">${move}</span>
      </div>
      <div class="asset-row">
        <span class="asset-label">Spread cost</span>
        <span class="badge ${costCls}" title="Live spread as a percentage of the expected 1h move">${costText(mr)}</span>
      </div>
    </div>`;
  }).join("");
  $("#watchlist").innerHTML = `
    <div class="panel">
      <div class="person-head" style="margin-bottom:8px">
        <h2 style="margin:0">15-Asset Watchlist</h2>
        <span class="small muted">Click an asset for trade prep · levels, risk and sizing</span>
      </div>
      <div class="watch-grid">${html}</div>
    </div>`;
}

//--- trade prep tab --------------------------------------------------------
function planPlainText(sym, p){
  if(!p) return "";
  const side = String(p.side||"").toUpperCase();
  const digits = sym.digits;
  const tp1 = p.tp1?.price, tp2 = p.tp2?.price;
  const slMove = fmtPlainPriceMove(sym, p.sl_distance_price, 1);
  const lot = fmtLot(p.lot, sym.spec?.volume_step);
  const parts = [
    `${side} ${sym.logical} at ${fmtPrice(p.entry, digits)}`,
    `Stop ${fmtPrice(p.sl, digits)} (${slMove})`,
    tp1!==undefined && tp1!==null ? `Target 1 ${fmtPrice(tp1, digits)}` : null,
    tp2!==undefined && tp2!==null ? `Target 2 ${fmtPrice(tp2, digits)}` : null,
    `Lot ${lot}`,
    `Risk $${fmt(p.actual_risk_usd,2)}`
  ].filter(Boolean);
  return parts.join(" · ");
}
function copyFromBox(id){
  const el = document.getElementById(id);
  if(el) copyText(el.innerText || el.textContent || "");
}
function copyText(text){
  if(!text) return;
  if(navigator.clipboard){ navigator.clipboard.writeText(text).catch(()=>{}); }
  else {
    const ta=document.createElement("textarea"); ta.value=text; document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove();
  }
  const btn = event?.target;
  if(btn){ const old = btn.textContent; btn.textContent = "Copied"; setTimeout(()=>btn.textContent=old, 800); }
}

function renderPlanBoxes(sym){
  const plans = sym.trade_plans || {};
  const cards = ["long","short"].map(side=>{
    const p = plans[side];
    if(!p){
      return `<div class="plan-ready"><div class="small muted">No clear ${side==="long"?"support level below":"resistance level above"} current price.</div></div>`;
    }
    const text = planPlainText(sym, p);
    const boxId = `plan-${side}-${sym.logical}`;
    const warns = (p.warnings||[]).map(w=>plainWarning(w)).filter(Boolean);
    const lvl = plainLevelName(p.level_type);
    return `<div class="plan-ready">
      <div class="plan-row">
        <div><b>${side==="long"?"LONG":"SHORT"}</b> <span class="small muted">from ${esc(lvl)}</span></div>
        <button class="ghost" onclick="copyFromBox('${esc(boxId)}')">Copy</button>
      </div>
      <div class="plan-text" id="${esc(boxId)}">${esc(text)}</div>
      ${warns.length ? `<ul class="warn-list">${warns.map(w=>`<li>${esc(w)}</li>`).join("")}</ul>` : ""}
    </div>`;
  }).join("");
  return cards;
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
    if(lot < volMin){ lot = volMin; warns.push(`Minimum lot ${volMin} risks $${(lot*riskPerLot).toFixed(2)} versus target $${risk.toFixed(2)}`); }
    if(volMax>0 && lot>volMax){ lot=volMax; warns.push(`Lot size capped at broker maximum ${volMax}`); }
  } else warns.push("Contract details are incomplete — sizing unavailable");
  if(stops>0 && point>0 && slDist/point < stops) warns.push(`Stop-loss is tighter than the broker minimum (${stops} points)`);
  if(mr.warning_range_vs_spread) warns.push("Spread is expensive versus the expected 1h move");
  const tps = (STATE.config_summary?.tp_r_multiples||[1,2]).map(m=>({r:m, price: entry + sign*slDist*m}));
  return {side, entry, sl, slDist, tps, lot, actualRisk: lot*riskPerLot, riskPerLot, warns, digits: sym.digits};
}
function updateCalc(initial){
  const sym = selectedSymbol(); if(!sym) return;
  if($("#calc-side")) CALC.side = $("#calc-side").value || CALC.side;
  if($("#calc-entry")) CALC.entry = Number($("#calc-entry").value);
  if($("#calc-mult")) CALC.mult = Number($("#calc-mult").value);
  if($("#calc-risk")) CALC.risk = Number($("#calc-risk").value);
  const el = $("#calc-result"); if(!el) return;
  const calc = winfo(sym, CALC.side, Number(CALC.entry)||0, Number(CALC.mult)||1, Number(CALC.risk)||100);
  const lotS = fmtLot(calc.lot, sym.spec?.volume_step);
  const slMove = fmtPlainPriceMove(sym, calc.slDist, 1);
  const text = `${calc.side.toUpperCase()} ${sym.logical} at ${fmtPrice(calc.entry, sym.digits)} · Stop ${fmtPrice(calc.sl, sym.digits)} (${slMove}) · Target 1 ${fmtPrice(calc.tps[0]?.price, sym.digits)} · Target 2 ${fmtPrice(calc.tps[1]?.price, sym.digits)} · Lot ${lotS} · Risk $${calc.actualRisk.toFixed(2)}`;
  el.innerHTML = `
    <div class="plan-ready"><div class="plan-text">${esc(text)}</div></div>
    <div class="small muted" style="margin-top:4px">Stop = max(expected 1h move × ${Number(CALC.mult)||1}, broker minimum stop, 2× spread). Sizing uses live contract tick size and tick value.</div>
    ${calc.warns.length?`<ul class="warn-list">${calc.warns.map(w=>`<li>${esc(w)}</li>`).join("")}</ul>`:""}
  `;
  window.__lastPlanText = text;
}
function copyCalculatedPlan(){
  copyText(window.__lastPlanText || "");
}

function renderTradePrepTab(sym){
  const mr = sym.mr5b || {}, q = sym.quote || {}, clk = sym.clock || {};
  const sizing = mr.sizing || {};
  const costCls = costClass(mr);
  const unit = moveUnit(sym);
  const exp1 = fmtPlainMove(sym, mr.expected_1h_points, 1);
  const exp1d = fmtPlainMove(sym, mr.expected_1d_points, 1);
  const spreadWarn = mr.warning_range_vs_spread;
  const costPct = costText(mr);
  const rangeMult = mr.range_spread_multiple!=null
    ? `${fmt(mr.range_spread_multiple,1)}× current spread`
    : ((Number(q.spread_price||0) === 0) ? "no spread right now" : "—");
  const slPlain = fmtPlainMove(sym, mr.sl_distance_points, 1);
  const basePlain = String(mr.sl_binding||"").includes("1h expected range")
    ? "Stop based on the expected 1h move"
    : (String(mr.sl_binding||"").includes("broker min")
       ? "Stop widened to broker minimum / 2× spread"
       : "Stop based on recent 60-minute range (forecast pending)");
  const moodHint = MOOD_TEXT[mr.mood] || "";
  const newsActive = sym.news?.active || {};
  const symbolAlerts = (STATE.alerts||[]).filter(a=>a.symbol===sym.logical && ["high","medium"].includes(a.severity));
  const quoteLine = `${fmtPrice(q.bid, sym.digits)} / ${fmtPrice(q.ask, sym.digits)} · spread ${fmt(q.spread_points,1)} pts · quote age ${fmtAge(q.age_sec)}`;
  return `
    <div class="grid cols2">
      <div class="panel">
        <h2>Quick Summary</h2>
        <div class="small muted">${esc(quoteLine)}</div>
        <div class="divider"></div>
        <div class="kv">
          <span class="k">Mood</span>
          <span><span class="pill ${["Calm","Normal","Stormy"].includes(mr.mood)?mr.mood:"NA"}">${esc(mr.mood||"N/A")}</span> <span class="small muted">${esc(moodHint)}</span></span>
          <span class="k">Expected 1h move</span>
          <span><span class="hero-move">${esc(exp1)}</span><div class="hero-sub">${fmt(mr.expected_1h_bps,1)} bps volatility forecast</div></span>
          <span class="k">Expected 24h move</span>
          <span><span class="hero-move" style="font-size:17px">${esc(exp1d)}</span><div class="hero-sub">${fmt(mr.expected_1d_bps,1)} bps volatility forecast</div></span>
          <span class="k">Spread cost</span>
          <span><span class="badge ${costCls}">${esc(costPct)} of expected 1h move</span> <span class="small muted">Move is ${esc(rangeMult)}</span></span>
          <span class="k">News window</span>
          <span><span class="badge ${newsActive.label==="clear"?"ok":"warn"}">${esc(newsActive.label==="clear"?"No high-impact news window":plainWarning("news window: "+newsActive.label))}</span></span>
          <span class="k">Session</span>
          <span>${esc(({asia:"ASIA",london:"LONDON",ny:"NEW YORK"})[clk.session]||String(clk.session||"").toUpperCase())}${clk.in_rth?" · US cash session open":""}${clk.in_rollover?" · <b>Rollover active</b>":""}</span>
        </div>
        ${spreadWarn ? `<div class="warn-box"><b>Spread warning:</b> the expected 1h move is less than 3× the current spread. Costs are expensive for a ${esc(unit)}-sized move.</div>` : ""}
        ${symbolAlerts.length ? `<div class="small" style="margin-top:8px"><b>Heads-up:</b> ${symbolAlerts.slice(0,2).map(a=>esc(plainAlertText(a))).join(" · ")}</div>` : ""}
      </div>
      <div class="panel">
        <h2>$100 Risk Sizing</h2>
        <div class="grid cols2" style="gap:8px">
          <div class="kv">
            <span class="k">Lot size</span><span class="nums" style="font-size:18px;font-weight:750">${esc(fmtLot(sizing.lot, sym.spec?.volume_step))}</span>
            <span class="k">Actual risk</span><span class="nums">${sizing.ok?"$"+fmt(sizing.actual_risk,2):"—"}</span>
            <span class="k">Stop distance</span><span class="nums">${esc(slPlain)}</span>
            <span class="k">Stop basis</span><span class="small muted">${esc(basePlain)}</span>
          </div>
          <div class="kv">
            <span class="k">Target risk</span><span class="nums">$${fmt(mr.risk_usd,0)}</span>
            <span class="k">Spread / stop</span><span class="nums">${mr.cost_to_stop!=null?fmtPct(mr.cost_to_stop,1):"—"}</span>
            <span class="k">1h move</span><span class="nums">${esc(exp1)}</span>
            <span class="k">24h move</span><span class="nums">${esc(exp1d)}</span>
          </div>
        </div>
        ${(sizing.warnings||[]).length ? `<ul class="warn-list">${sizing.warnings.map(w=>`<li>${esc(plainWarning(w))}</li>`).join("")}</ul>` : ""}
        <h3 style="margin-top:10px">Ready-to-copy plans</h3>
        <div class="small muted" style="margin-bottom:2px">Nearest support (long) and resistance (short), sized to lose about $${fmt(mr.risk_usd,0)} if stopped.</div>
        ${renderPlanBoxes(sym)}
        <details id="calc-details" class="sub-acc" ${isDetailOpen("calc-details")?"open":""} ontoggle="toggleDetail('calc-details', this.open)">
          <summary>Custom plan calculator</summary>
          <div class="sub-body">
            <div class="calc-grid">
              <div class="field"><label>Direction</label><select id="calc-side"><option value="long" ${CALC.side==="long"?"selected":""}>Long</option><option value="short" ${CALC.side==="short"?"selected":""}>Short</option></select></div>
              <div class="field"><label>Entry price</label><input id="calc-entry" type="number" step="any" value="${esc(CALC.entry??(q.mid||0))}"></div>
              <div class="field"><label>Stop = expected 1h move ×</label><input id="calc-mult" type="number" step="0.1" value="${esc(CALC.mult??(STATE.config_summary?.sl_expected_range_mult||1))}"></div>
              <div class="field"><label>Risk $</label><input id="calc-risk" type="number" step="1" value="${esc(CALC.risk??(STATE.config_summary?.risk_usd||100))}"></div>
            </div>
            <div class="hrow" style="display:flex;gap:7px;margin-top:8px;flex-wrap:wrap">
              <button class="primary" onclick="updateCalc()">Recalculate</button>
              <button class="ghost" onclick="copyCalculatedPlan()">Copy plan text</button>
              ${SELECTED_LEVEL_ID ? `<span class="badge info">Using selected level price</span>` : ""}
            </div>
            <div id="calc-result"></div>
          </div>
        </details>
      </div>
    </div>`;
}

//--- key levels tab --------------------------------------------------------
function levelMatchesFilter(lv, f){
  if(f === "all") return true;
  if(f === "untouched") return !lv.post_break && Number(lv.touches||0) === 0;
  if(f === "broke") return !!lv.post_break;
  if(f === "stacked") return !!lv.confluent;
  return true;
}
function renderLevelsTab(sym){
  const all = sym.levels || [];
  const swings = all.filter(l=>l.family === "swing");
  const nonSwings = all.filter(l=>l.family !== "swing");
  const base = SHOW_ALL_SWINGS ? all : nonSwings.concat(swings.slice(0,2));
  const counts = {
    all: base.length,
    untouched: base.filter(l=>levelMatchesFilter(l,"untouched")).length,
    broke: base.filter(l=>levelMatchesFilter(l,"broke")).length,
    stacked: base.filter(l=>levelMatchesFilter(l,"stacked")).length
  };
  const shown = base.filter(l=>levelMatchesFilter(l, LEVEL_FILTER));
  const filters = [["all","All"],["untouched","Untouched"],["broke","Just Broke"],["stacked","Stacked Levels"]];
  const swingBtn = swings.length > 2
    ? `<button class="${SHOW_ALL_SWINGS?"active":""}" onclick="toggleSwings()">${SHOW_ALL_SWINGS?`Show nearest 2 swings`:`Show all ${swings.length} 15m swings`}</button>`
    : "";
  const rows = shown.map(lv=>{
    const hasBreak = !!lv.post_break;
    const pb = lv.post_break;
    const status = plainLevelStatus(lv);
    const breakType = plainBreakType(lv);
    const ex = plainExhaustion(lv.exhaustion);
    const riskCell = hasBreak ? riskBadge(lv.risk, true) : `<span class="small muted" title="Reversal risk is scored when a level breaks">Scored after break</span>`;
    const stacked = lv.confluent
      ? `<span class="tag purple">Stacked with ${Math.max(0,(lv.confluence_count||1)-1)} other${(lv.confluence_count||1)>2?"s":""}</span><div class="small muted">${esc((lv.confluence_types||[]).filter(t=>t!==lv.level_type).slice(0,3).map(plainLevelName).join(", "))}</div>`
      : `<span class="small muted">—</span>`;
    const specTag = hasBreak && pb && pb.clean_break
      ? `<span class="tag green">${esc(breakType)}</span>`
      : (hasBreak ? `<span class="tag orange">${esc(breakType)}</span>` : `<span class="tag ${(lv.touches||0)===0?"green":"orange"}">${esc(breakType)}</span>`);
    const exTag = ex ? `<span class="tag ${ex.cls}" title="${esc(ex.tip)}">${esc(ex.text)}</span>` : "";
    const breakDetail = hasBreak && pb
      ? `<div class="small muted">Broke ${pb.side>0?"above":"below"} ${esc(lv.price_str)} · ${esc(pb.key_ny||"")}</div>`
      : `<div class="small muted">Available since ${esc(lv.avail_ny||"—")}</div>`;
    return `<tr class="clickable ${SELECTED_LEVEL_ID===lv.id?"selected":""}" onclick="selectLevel('${esc(lv.id)}')">
      <td><b>${esc(plainLevelName(lv.level_type))}</b><br><span class="small muted">${esc(plainFamily(lv.family))}</span></td>
      <td class="nums">${esc(fmtPrice(lv.price, sym.digits))}</td>
      <td class="nums">${lv.side==="above"?"▲":"▼"} ${esc(fmtPlainMove(sym, lv.distance_points, 1))}<br><span class="small muted">${lv.side==="above"?"above":"below"} current price</span></td>
      <td><span class="badge ${hasBreak?"bad":((lv.touches||0)===0?"ok":"warn")}">${esc(status)}</span></td>
      <td>${specTag}${exTag}${breakDetail}</td>
      <td>${riskCell}</td>
      <td>${stacked}</td>
    </tr>`;
  }).join("");
  return `
    <div class="panel">
      <div class="filters">
        ${filters.map(([k,label])=>`<button class="${LEVEL_FILTER===k?"active":""}" onclick="setLevelFilter('${k}')">${label} (${counts[k]})</button>`).join("")}
        ${swingBtn}
      </div>
      <div class="small muted" style="margin-bottom:6px">Showing ${shown.length} of ${all.length} active levels${!SHOW_ALL_SWINGS && swings.length>2 ? " (only the 2 nearest 15m swings)" : ""}. Click a level to load its price into the plan calculator.</div>
      <div class="table-wrap"><table class="levels-table">
        <colgroup>
          <col style="width:15%"><col style="width:9%"><col style="width:12%">
          <col style="width:13%"><col style="width:23%"><col style="width:15%"><col style="width:13%">
        </colgroup>
        <thead><tr><th>Key Level</th><th>Price</th><th>Distance</th><th>Status</th><th>What Happened</th><th>Reversal Risk</th><th>Stacked?</th></tr></thead>
        <tbody>${rows || `<tr><td colspan="7" class="muted">No levels match this filter.</td></tr>`}</tbody>
      </table></div>
    </div>`;
}

//--- recent breaks tab -----------------------------------------------------
function renderBreaksTab(sym){
  const events = sym.recent_events || [];
  const rows = events.slice(0, 10).map(ev=>{
    const ctx = Number(ev.touches_before_break||0) === 0
      ? "First Touch Break"
      : `Previously Wicked (${ev.touches_before_break}×)`;
    const side = ev.side > 0 ? "broke above" : "broke below";
    return `<div class="alert-row">
      <div class="main">
        <div class="title">${esc(plainLevelName(ev.level_type))} ${esc(side)} ${esc(fmtPrice(ev.price, sym.digits))}</div>
        <div class="meta">${esc(ev.time_ny||"")} · ${fmtDur(ev.age_min)} ago · ${esc(ctx)}</div>
      </div>
      <div>${riskBadge(ev.risk, true)}</div>
    </div>`;
  }).join("");
  const otherAlerts = (STATE.alerts||[]).filter(a=>a.symbol===sym.logical && !String(a.key||"").includes(":risk:"));
  const otherHtml = otherAlerts.length ? `
    <div class="divider"></div>
    <h3>Other alerts for ${esc(sym.logical)}</h3>
    <div class="alert-list">${otherAlerts.slice(0,6).map(a=>`<div class="alert-row"><div class="main"><div class="title">${esc(plainAlertText(a))}</div></div><span class="badge ${a.severity==="high"?"bad":"warn"}">${esc(a.severity==="high"?"High":"Notice")}</span></div>`).join("")}</div>` : "";
  return `<div class="grid cols2">
    <div class="panel">
      <h2>Recent Break Alerts</h2>
      <div class="small muted" style="margin-bottom:6px">Most recent primary breaks of active levels for ${esc(sym.logical)}, newest first.</div>
      ${rows || `<div class="empty-box">No recent breaks for this asset.</div>`}
    </div>
    <div class="panel">
      <h2>Actionable Notes</h2>
      <div class="small muted" style="margin-bottom:6px">Other live warnings for ${esc(sym.logical)} — spread, news windows, rollover and contract checks.</div>
      ${otherHtml || `<div class="empty-box">No other active warnings for this asset.</div>`}
    </div>
  </div>`;
}

//--- collapsed details -----------------------------------------------------
function calibrationDetail(sym){
  const calib = (STATE.calibration?.models||[]).find(m=>m.logical===sym.logical) || {};
  if(calib.provenance === "fx_ce2"){
    const c = STATE.ce2_calibration;
    if(c && c.method === "platt"){
      const v = c.val_metrics || {}, l = c.legacy_check || {};
      return `<span class="k">Probability calibration</span><span>Platt scaling (fit 2024–25: Brier ${fmt(v.brier_raw,4)}→${fmt(v.brier_calibrated,4)}; 2026 check ${fmt(l.brier_raw,4)}→${fmt(l.brier_calibrated,4)}; AUC unchanged ${fmt(v.auc,3)})</span>`;
    }
    return "";
  }
  const c = calib.own_calibration, m = calib.own_calibration_metrics || {};
  if(c && c.method === "platt"){
    return `<span class="k">Probability calibration</span><span>Platt scaling on chronological out-of-fold scores (n=${esc(c.n_oof)}; Brier ${fmt(m.brier_oof_raw,4)}→${fmt(m.brier_oof_calibrated,4)}; logloss ${fmt(m.logloss_oof_raw,4)}→${fmt(m.logloss_oof_calibrated,4)})</span>`;
  }
  return "";
}
function renderTechDetails(sym){
  const mr = sym.mr5b || {}, prov = sym.provenance || {}, model = sym.model || {};
  const calib = (STATE.calibration?.models||[]).find(m=>m.logical===sym.logical) || {};
  const cal = mr.calibration || {};
  const ownAuc = calib.own_auc_val;
  const ownN = calib.own_n_events;
  const th = mr.mood_thresholds_bps;
  return `<details id="acc-tech" class="acc" ${isDetailOpen("acc-tech")?"open":""} ontoggle="toggleDetail('acc-tech', this.open)">
    <summary>Technical Details &amp; Model Accuracy</summary>
    <div class="acc-body">
      <div class="grid cols2">
        <div>
          <h4>Move forecast</h4>
          <div class="kv">
            <span class="k">Method</span><span>${esc(prov.mr5b||mr.provenance||"—")}</span>
            <span class="k">Forecast accuracy (R²)</span><span>1h ${fmt(cal.r2_1h,3)} · 24h ${fmt(cal.r2_1d,3)}</span>
            <span class="k">Expected 1h move (bps)</span><span class="nums">${fmt(mr.expected_1h_bps,2)} bps</span>
            <span class="k">Expected 24h move (bps)</span><span class="nums">${fmt(mr.expected_1d_bps,2)} bps</span>
            <span class="k">Mood thresholds</span><span>${th ? `Calm ≤ ${fmt(th[0],1)} bps · Stormy ≥ ${fmt(th[1],1)} bps` : "—"}</span>
            <span class="k">Training rows</span><span>${cal.n_rows!=null?esc(cal.n_rows):"—"}</span>
            <span class="k">Last 15m feature</span><span class="nums">${esc(mr.feature_interval_ny||"—")}</span>
            <span class="k">Calibrated</span><span>${esc(cal.calibrated_at||model.calibrated_at||"—")}</span>
          </div>
        </div>
        <div>
          <h4>Reversal risk model</h4>
          <div class="kv">
            <span class="k">Model family</span><span>${esc(prov.reversal||"—")}</span>
            <span class="k">Provenance</span><span>${esc(prov.reversal_detail||"—")}</span>
            ${ownAuc!=null ? `<span class="k">Validation AUC</span><span class="nums">${fmt(ownAuc,3)}${ownN!=null?` (n=${esc(ownN)})`:""}</span>` : ""}
            <span class="k">Model state</span><span>${model.exists ? (model.stale?`Needs recalibration${model.stale_reason?" — "+esc(model.stale_reason):""}`:"Ready") : "Not calibrated"}</span>
            <span class="k">Display note</span><span>Probabilities are Platt-calibrated. Bands: Low &lt;40%, Moderate/Mixed 40–78%, High ≥78% (display capped at ~80%+/~85%+). Raw probability scores are intentionally hidden.</span>
            ${calibrationDetail(sym)}
          </div>
        </div>
      </div>
    </div>
  </details>`;
}

function plainSpecWarnings(list){
  return (list||[]).map(w=>{
    let s = String(w||"");
    s = s.replace(/zero live spread/gi,"Zero spread right now");
    s = s.replace(/zero spread/gi,"Zero spread right now");
    s = s.replace(/quote missing\/invalid bid\/ask/gi,"Price quote is missing or invalid");
    s = s.replace(/quote age /gi,"Price quote age ");
    s = s.replace(/quote stale/gi,"Price quote is stale");
    s = s.replace(/tick_value <= 0 \(cannot size risk\)/gi,"Tick value is invalid — position sizing unavailable");
    s = s.replace(/point <= 0/gi,"Broker point size is missing");
    s = s.replace(/tick_size <= 0/gi,"Broker tick size is missing");
    s = s.replace(/volume_min <= 0/gi,"Minimum lot size is missing");
    s = s.replace(/volume_step <= 0/gi,"Lot step is missing");
    s = s.replace(/trade_mode=(\d+) \(not FULL=4\)/gi,"Trading is not fully enabled for this symbol (mode $1)");
    s = s.replace(/FX point unexpectedly large \(([^)]+)\)/gi,"FX point size looks unusually large ($1)");
    s = s.replace(/minimum lot/gi,"Minimum lot");
    s = s.replace(/expected 1h range/gi,"expected 1h move");
    return s;
  }).filter(Boolean);
}
function plainHealthWarnings(list){
  return (list||[]).map(w=>{
    let s = String(w||"");
    s = s.replace(/no M1 bars/gi,"No 1-minute price history yet");
    s = s.replace(/last M1 bar (\d+)m old/gi,"Last 1-minute bar is $1 minutes old");
    s = s.replace(/zero live spread/gi,"Zero spread right now");
    s = s.replace(/zero spread/gi,"Zero spread right now");
    s = s.replace(/quote stale\/critical/gi,"Price quote is stale");
    s = s.replace(/quote stale/gi,"Price quote is delayed");
    s = s.replace(/terminal disconnected/gi,"MT5 terminal is disconnected");
    s = s.replace(/model calibration pending/gi,"Forecast model is not calibrated yet");
    s = s.replace(/model stale: ([^\"]+)/gi,"Forecast model needs recalibration ($1)");
    s = s.replace(/spec changed:/gi,"Broker contract detail changed:");
    s = s.replace(/no clear|expected 1h range/gi,"expected 1h move");
    return s;
  }).filter(Boolean);
}
function renderDataHealthDetails(sym){
  const f = STATE.feed || {};
  const st = f.status || {};
  const spec = sym.spec || {};
  const health = sym.health || {};
  const news = STATE.news || {};
  const alerts = STATE.alerts || [];
  const calib = STATE.calibration || {};
  const models = calib.models || [];
  const feedWarns = (f.warnings||[]).map(w=>String(w)
    .replace(/EA heartbeat age/gi,"MT5 feed heartbeat age")
    .replace(/EA busy seeding history/gi,"MT5 feed is seeding history")
    .replace(/history seeding pending/gi,"History seeding pending"));
  const symHealthWarns = plainHealthWarnings(health.warnings);
  const specWarns = plainSpecWarnings([...(spec.critical||[]), ...(spec.warnings||[]), ...(sym.spec_baseline_warnings||[])]);
  const trainCell = (m) => {
    const th = m.training_history;
    if(!th || !th.start_date){
      return `<span class="small muted">Training range unknown</span>`;
    }
    const years = Number(th.span_years||0);
    const months = Number(th.span_months||years*12);
    const s = th.start_date, e = th.end_date;
    const y1 = s.slice(0,4), y2 = e.slice(0,4);
    const warnYears = Number(m.short_history_threshold||1.0);
    const isShort = !!m.short_history || years < warnYears;
    let main, sub;
    if(years >= 1){
      main = `${years.toFixed(1)}y (${y1}–${y2})`;
      sub = `${s} → ${e} · ${months.toFixed(1)} months`;
    } else {
      main = `${months.toFixed(1)}m (${s} → ${e})`;
      sub = `${years.toFixed(2)} years${th.m1_rows!=null?` · ${Number(th.m1_rows).toLocaleString()} M1 bars`:""}`;
    }
    const rows = (years >= 1 && th.m1_rows!=null)
      ? `<div class="small muted">${Number(th.m1_rows).toLocaleString()} M1 bars</div>` : "";
    const src = th.source_summary ? `<div class="small muted" style="margin-top:2px">${esc(th.source_summary)}</div>` : "";
    const warn = isShort
      ? `<div style="margin-top:3px"><span class="badge warn" title="Training history shorter than ${warnYears} year — estimates may be unstable">Short history &lt;${warnYears}y</span></div>`
      : "";
    return `<div class="nums">${esc(main)}</div><div class="small muted">${esc(sub)}</div>${rows}${warn}${src}`;
  };
  const modelRows = models.map(m=>{
    const isFx = m.provenance === "fx_ce2";
    const r2h = m.mr5b_r2_1h, r2d = m.mr5b_r2_1d;
    const forecastCell = m.exists && m.mr5b_ok && r2h!=null
      ? `<div class="nums"><b>${fmt(r2h,3)}</b></div><div class="small muted">1h R²${r2d!=null?` · 24h ${fmt(r2d,3)}`:""}</div>`
      : `<span class="small muted">${m.exists?"Pending":"Not calibrated"}</span>`;
    let revCell;
    if(isFx){
      revCell = `<div class="nums"><b>~0.80 (6y frozen)</b></div><div class="small muted">frozen PV-1b model</div>`;
    } else if(m.own_history_ok && m.own_auc_val!=null){
      revCell = `<div class="nums"><b>${fmt(m.own_auc_val,3)}</b></div><div class="small muted">own-history AUC${m.own_n_events!=null?` · n=${esc(m.own_n_events)}`:""}</div>`;
    } else {
      revCell = `<span class="small muted">${m.exists?"Pending":"Not calibrated"}</span>`;
    }
    const shortRow = m.exists && m.short_history ? " style=\"background:#241b0b\"" : "";
    return `<tr${shortRow}><td><b>${esc(m.logical)}</b></td><td>${forecastCell}</td><td>${revCell}</td><td>${trainCell(m)}</td><td class="small muted">${esc(m.calibrated_at||"—")}</td></tr>`;
  }).join("");
  const shortModelNames = models.filter(m=>m.exists && m.short_history).map(m=>m.logical);
  const shortNote = shortModelNames.length
    ? `<div class="warn-box" style="margin:0 0 7px 0"><b>Short training history warning:</b> ${esc(shortModelNames.join(", "))} — under 1 year of training data. Treat their forecasts with extra caution.</div>`
    : "";
  const upcoming = news.upcoming || [];
  const newsRows = upcoming.map(n=>{
    const m = n.minutes_until;
    const cls = (m<=5 && m>=-5)?"bad":((m<=30 && m>=-10)?"warn":"info");
    return `<tr><td><span class="badge ${cls}">${m>=0?"in "+fmtDur(m):fmtDur(-m)+" ago"}</span></td><td class="nums">${esc(n.ny_time||"")}</td><td>${esc(n.currency)}</td><td>${esc(n.importance)}</td><td>${esc(n.kind||"—")}</td><td>${esc(n.event_name)}</td></tr>`;
  }).join("");
  const allAlerts = alerts.map(a=>`<div class="alert-row"><div class="main"><div class="title">${esc(plainAlertText(a))}</div></div><span class="badge ${a.severity==="high"?"bad":(a.severity==="medium"?"warn":"info")}">${esc(a.severity==="high"?"High":(a.severity==="medium"?"Notice":"Info"))}</span></div>`).join("");
  const own = calib.models.find(m=>m.logical===sym.logical);
  return `<details id="acc-health" class="acc" ${isDetailOpen("acc-health")?"open":""} ontoggle="toggleDetail('acc-health', this.open)">
    <summary>Data Health, Server Info &amp; Broker Contract Specs</summary>
    <div class="acc-body">
      <div class="grid cols2">
        <div>
          <h4>Live feed &amp; server</h4>
          <div class="kv">
            <span class="k">Feed folder</span><span class="mono small">${esc(f.dir||"—")}</span>
            <span class="k">Feed status</span><span>${esc((f.level||"n/a").toUpperCase())} · heartbeat ${esc(fmtAge(f.heartbeat_age_sec))}</span>
            <span class="k">MT5 terminal</span><span>${st.connected?"Connected":"Disconnected"} · ${esc(st.company||"—")} · ${esc(st.server||"—")}</span>
            <span class="k">Server time</span><span class="nums">${esc(st.server_time||"—")}</span>
            <span class="k">Server vs GMT</span><span>${st.server_minus_gmt_min!=null?esc(st.server_minus_gmt_min)+" min":"—"} · configured ${esc(STATE.config_summary?.server_tz||"")}</span>
            <span class="k">Build / account</span><span>${esc(st.terminal_build||"—")} · ${esc(st.account_login||"—")} (${esc(st.account_currency||"")})</span>
            <span class="k">History seeding</span><span>${st.history_pending!=null?esc(st.history_pending)+" pending":"—"} · ${st.history_done!=null?esc(st.history_done)+" done":"—"}</span>
            <span class="k">News file</span><span>${esc(news.rows!=null?news.rows:"—")} rows · updated ${esc(news.updated?new Date(Number(news.updated)*1000).toLocaleString():"—")}</span>
            <span class="k">Calibration</span><span>${calib.running?`Running — ${esc(calib.progress||"")}`:"Idle"}</span>
          </div>
          ${feedWarns.length ? `<ul class="warn-list">${feedWarns.map(w=>`<li>${esc(w)}</li>`).join("")}</ul>` : ""}
          <h4>Selected asset health — ${esc(sym.logical)}</h4>
          <div class="kv">
            <span class="k">1-minute bars</span><span>${esc(health.bars??"—")} · last ${esc(health.last_bar_ny||"—")}</span>
            <span class="k">Model</span><span>${sym.model?.exists?(sym.model.stale?"Needs recalibration":"Ready"):"Not calibrated"}${sym.model?.stale_reason?" — "+esc(sym.model.stale_reason):""}</span>
          </div>
          ${symHealthWarns.length ? `<ul class="warn-list">${symHealthWarns.map(w=>`<li>${esc(w)}</li>`).join("")}</ul>` : `<div class="small muted" style="margin-top:4px">No local warnings.</div>`}
        </div>
        <div>
          <h4>Broker contract specs — ${esc(spec.broker_symbol||sym.broker_symbol||"")}</h4>
          <div class="kv">
            <span class="k">Symbol / class</span><span>${esc(spec.broker_symbol||"—")} · ${esc(sym.class||"—")} · trade mode ${esc(spec.trade_mode??"—")}</span>
            <span class="k">Digits / point</span><span class="nums">${esc(spec.digits??"—")} / ${esc(spec.point??"—")}</span>
            <span class="k">Tick size / value</span><span class="nums">${esc(spec.tick_size??"—")} / ${esc(spec.tick_value??"—")}</span>
            <span class="k">Contract size</span><span class="nums">${esc(spec.contract_size??"—")}</span>
            <span class="k">Volume min / step / max</span><span class="nums">${esc(spec.volume_min??"—")} / ${esc(spec.volume_step??"—")} / ${esc(spec.volume_max??"—")}</span>
            <span class="k">Stops / freeze level</span><span class="nums">${esc(spec.stops_level??"—")} / ${esc(spec.freeze_level??"—")} pts</span>
            <span class="k">Profit / margin currency</span><span>${esc(spec.currency_profit||"—")} / ${esc(spec.currency_margin||"—")}</span>
            <span class="k">Live bid / ask</span><span class="nums">${fmtPrice(sym.quote?.bid, sym.digits)} / ${fmtPrice(sym.quote?.ask, sym.digits)}</span>
            <span class="k">Live spread</span><span class="nums">${fmt(sym.quote?.spread_points,1)} pts</span>
            <span class="k">Quote age</span><span>${fmtAge(sym.quote?.age_sec)} · ${esc(sym.quote?.time_ny||"—")}</span>
          </div>
          ${specWarns.length ? `<ul class="warn-list">${specWarns.map(w=>`<li>${esc(w)}</li>`).join("")}</ul>` : ""}
        </div>
      </div>
      <div class="divider"></div>
      <h4>Calibration status — all assets</h4>
      ${shortNote}
      <div class="table-wrap" style="max-height:420px"><table>
        <thead><tr><th>Asset</th><th>Move Forecast (R²)</th><th>Reversal Model (AUC)</th><th>Training History</th><th>Last calibrated</th></tr></thead>
        <tbody>${modelRows}</tbody>
      </table></div>
      <div class="divider"></div>
      <h4>Upcoming high-impact news</h4>
      ${upcoming.length ? `<div class="table-wrap" style="max-height:240px"><table>
        <thead><tr><th>Countdown</th><th>Time NY</th><th>Cur</th><th>Imp</th><th>Kind</th><th>Event</th></tr></thead>
        <tbody>${newsRows}</tbody></table></div>` : `<div class="small muted">No scheduled high-impact events in the lookahead window (or news file missing).</div>`}
      <div class="divider"></div>
      <h4>All system alerts</h4>
      ${allAlerts || `<div class="small muted">No active alerts.</div>`}
    </div>
  </details>`;
}

function horizonLabel(min){
  const m = Number(min);
  if(m === 15) return "15 minutes";
  if(m === 60) return "1 hour";
  if(m === 240) return "4 hours";
  if(m === 1440) return "24 hours";
  return fmtDur(m);
}
function renderUsdDetails(){
  const usd = STATE.usd_strength || {};
  const hz = usd.horizons || {};
  const keys = Object.keys(hz).sort((a,b)=>Number(a)-Number(b));
  const rows = keys.map(k=>{
    const h = hz[k];
    const contrib = Object.entries(h.contributions||{}).sort((a,b)=>Math.abs(Number(b[1]?.usd_contribution_bps||0))-Math.abs(Number(a[1]?.usd_contribution_bps||0)));
    return `<tr>
      <td>${esc(horizonLabel(k))}</td>
      <td class="nums">${signed(h.usd_bps,2)} bps</td>
      <td class="nums">${esc(h.breadth_positive)}/${esc(h.n_pairs)} pairs agree</td>
      <td><span class="badge ${h.label==="strong"?"ok":(h.label==="weak"?"bad":"info")}">${esc(String(h.label||"n/a").toUpperCase())}</span></td>
      <td>${contribChips(h.contributions)}</td>
    </tr>`;
  }).join("");
  return `<details id="acc-usd" class="acc" ${isDetailOpen("acc-usd")?"open":""} ontoggle="toggleDetail('acc-usd', this.open)">
    <summary>Full USD Strength Breakdown (15m / 1h / 4h / 24h)</summary>
    <div class="acc-body">
      <div class="small muted" style="margin-bottom:6px">USD strength = average of −XXXUSD and +USDXXX moves across FX7. Positive = USD stronger; chips show each currency's contribution in bps (higher = larger move).</div>
      <div class="table-wrap"><table>
        <thead><tr><th>Horizon</th><th>USD strength</th><th>Agreement</th><th>Bias</th><th>Contributions</th></tr></thead>
        <tbody>${rows || `<tr><td colspan="5" class="muted">No FX strength data yet.</td></tr>`}</tbody>
      </table></div>
    </div>
  </details>`;
}

//--- selected asset view ---------------------------------------------------
function renderDetail(){
  const sym = selectedSymbol();
  const el = $("#detail");
  if(!sym){ el.innerHTML = `<div class="panel muted">No assets configured or feed not ready.</div>`; return; }
  // remember open/closed accordions across refreshes/reloads/tab switches
  el.querySelectorAll("details[id]").forEach(d=>{
    if(d.open) OPEN_DETAILS.add(d.id); else OPEN_DETAILS.delete(d.id);
  });
  saveOpenDetails();
  const q = sym.quote || {}, mr = sym.mr5b || {}, spec = sym.spec || {}, clk = sym.clock || {};
  const tabs = [
    ["prep","Trade Prep", null],
    ["levels","Key Levels", (sym.levels||[]).length],
    ["breaks","Break Alerts", (sym.recent_events||[]).length]
  ];
  const tabHtml = tabs.map(([k,label,count])=>`<button class="tab ${ACTIVE_TAB===k?"active":""}" onclick="setTab('${k}')">${esc(label)}${count!==null?` <span class="count">${esc(count)}</span>`:""}</button>`).join("");
  let body = "";
  if(ACTIVE_TAB === "levels") body = renderLevelsTab(sym);
  else if(ACTIVE_TAB === "breaks") body = renderBreaksTab(sym);
  else body = renderTradePrepTab(sym);
  el.innerHTML = `
    <div class="panel" style="padding-bottom:11px">
      <div class="person-head">
        <div class="person-title">
          <span class="name">${esc(sym.logical)}</span>
          <span class="small muted">${esc(sym.broker_symbol)} · ${esc(sym.class==="fx"?"Forex":(sym.class==="index"?"Index":(sym.class==="metal"?"Metal":"Oil")))}</span>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
          <span class="badge ${q.level==="ok"?"ok":(q.level==="warn"?"warn":"bad")}">Quote ${esc(q.level||"n/a")} · ${fmtAge(q.age_sec)} ago</span>
          <span class="badge ${spec.ok?"ok":"bad"}">Contract check ${spec.ok?"OK":"issue"}</span>
          <span class="badge info">${esc((clk.session||"").toUpperCase())}${clk.in_rth?" · US cash open":""}</span>
        </div>
      </div>
      <div class="tabs">${tabHtml}</div>
      ${body}
      ${renderTechDetails(sym)}
      ${renderDataHealthDetails(sym)}
      ${renderUsdDetails()}
    </div>`;
  if(ACTIVE_TAB === "prep") updateCalc(true);
}

function renderFooter(){
  $("#footer").innerHTML = `
    <div class="footer">
      <b>Read-only trading cockpit.</b> No order placement, no trade execution, and no modification of the frozen PV-1b lockbox.
      Move forecasts are risk/regime estimates, not directional advice; reversal probabilities are Platt-calibrated and shown as capped plain-English risk bands (Low &lt;40%, Moderate/Mixed 40–78%, High ≥78%).
      Expected moves are shown in pips for FX and broker points for indices/oil/metals; bps appear only as small secondary detail.
      Position sizing uses live broker TickSize/TickValue/volume rules — never FX pip math on indices, oil or metals.
      <span class="dim">Updated ${esc(STATE.generated_at_utc||"")} · v${esc(STATE.version||"")}</span>
    </div>`;
}

function render(){
  renderHeader();
  renderWatchlist();
  renderDetail();
  renderFooter();
}

async function poll(){
  if(!isHttp) return;
  try{
    const r = await fetch("./storm_radar_state.json?ts="+Date.now(), {cache:"no-store"});
    if(r.ok){ STATE = await r.json(); render(); }
  }catch(e){ /* keep previous state */ }
}

function saveScroll(){
  uiSet("storm_scroll_y", String(Math.max(0, Math.round(window.scrollY || 0))));
}
let lastScrollSave = 0;
window.addEventListener("scroll", ()=>{
  const now = Date.now();
  if(now - lastScrollSave > 400){ lastScrollSave = now; saveScroll(); }
}, {passive:true});
window.addEventListener("beforeunload", saveScroll);
window.addEventListener("pagehide", saveScroll);

window.addEventListener("DOMContentLoaded", ()=>{
  render();
  if(!isHttp){
    const y = Number(uiGet("storm_scroll_y") || 0);
    if(y > 0){ requestAnimationFrame(()=>window.scrollTo(0, y)); }
  }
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
window.addEventListener("hashchange", ()=>{
  const h = decodeURIComponent(location.hash.replace("#",""));
  if(h && h !== SELECTED){ SELECTED = h; SELECTED_LEVEL_ID = null; ACTIVE_TAB = "prep"; render(); }
});
"""


def render_dashboard(state: dict[str, Any], serve_mode: bool = False) -> str:
    state_json = json.dumps(state, separators=(",", ":"), allow_nan=False)
    state_json = state_json.replace("</", "<\\/")
    html = _TEMPLATE
    html = html.replace("__TITLE__", "Storm Radar — Trade Cockpit (read-only)")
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
  <section id="watchlist"></section>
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
