//+------------------------------------------------------------------+
//|  FVG Engine — signal evaluation & setup state machine (RULES §4-§7) |
//|  Phase 2: adds pre-window watch, post-news M1/M1 (V4), re-entry    |
//|  rules, news/session gate and execution candidate queue.           |
//+------------------------------------------------------------------+
#ifndef FVG_ENGINE_MQH
#define FVG_ENGINE_MQH

#include "Types.mqh"
#include "Utils.mqh"
#include "NyTime.mqh"
#include "Sessions.mqh"
#include "Config.mqh"
#include "Bars.mqh"
#include "Fvg.mqh"
#include "Mss.mqh"
#include "Ob.mqh"
#include "Dol.mqh"
#include "NewsClass.mqh"
#include "News.mqh"
#include "Risk.mqh"
#include "Log.mqh"

struct SymState
  {
   string           symbol;
   bool             initialized;
   datetime         lastM5BarOpen;      // last processed closed M5 bar open time
   datetime         lastM1BarOpen;      // last processed closed M1 bar open time
   // active HTF setup
   bool             setupActive;
   int              setupDir;
   ENUM_TIMEFRAMES  setupTf;
   datetime         setupFvgFormTime;
   double           setupTop;
   double           setupBottom;
   datetime         setupTapTime;
   datetime         setupArmTime;
   double           setupDolPrice;
   string           setupDolLabel;
   datetime         noArmBefore;        // invalidation time; new tap must start at/after
   datetime         lastTriggerLogged;
   int              setupsArmed;
   int              triggersSeen;
   int              lastOppLong;
   int              lastOppShort;
   string           lastOppLongDetail;
   string           lastOppShortDetail;
   // post-DOL-purge continuation: latest high/low DOL purge times
   datetime         lastBullPurgeTime;
   datetime         lastBearPurgeTime;
   // re-entry (ENT-6): last stop-out while setup remains valid
   datetime         lastStopoutTime;
   // pre-window trigger waiting for the next allowed window (ENT-5)
   bool             preWinActive;
   datetime         preWinTriggerServer;
   int              preWinDir;
   double           preWinRef;
   double           preWinSl;
   double           preWinScore;
   ENUM_TIMEFRAMES  preWinMssTf;
   ENUM_TIMEFRAMES  preWinFvgTf;
   datetime         preWinFvgFormTime;
   double           preWinFvgTop;
   double           preWinFvgBottom;
  };

// Account-wide symbol universe and per-symbol state (defined once, shared
// with Execution.mqh).
string    g_symbols[];
SymState  g_states[];
int       g_symbolCount = 0;

struct TouchedHtf
  {
   FvgZone          z;
   ENUM_TIMEFRAMES  tf;
   datetime         tapTime;
  };

// Execution candidate queue (resolved by ResolveCandidates in Execution.mqh).
ExecCandidate g_candQueue[];
LogRecord     g_candLogs[];
int           g_candCount = 0;

void QueueCandidate(ExecCandidate &c, LogRecord &r)
  {
   int k = g_candCount;
   ArrayResize(g_candQueue, k + 1);
   ArrayResize(g_candLogs, k + 1);
   g_candQueue[k] = c;
   g_candLogs[k] = r;
   g_candCount = k + 1;
  }

void InitSymState(SymState &s, const string sym)
  {
   s.symbol = sym;
   s.initialized = false;
   s.lastM5BarOpen = 0;
   s.lastM1BarOpen = 0;
   s.setupActive = false;
   s.setupDir = 0;
   s.setupTf = PERIOD_H4;
   s.setupFvgFormTime = 0;
   s.setupTop = 0;
   s.setupBottom = 0;
   s.setupTapTime = 0;
   s.setupArmTime = 0;
   s.setupDolPrice = 0;
   s.setupDolLabel = "";
   s.noArmBefore = 0;
   s.lastTriggerLogged = 0;
   s.setupsArmed = 0;
   s.triggersSeen = 0;
   s.lastOppLong = 0;
   s.lastOppShort = 0;
   s.lastOppLongDetail = "";
   s.lastOppShortDetail = "";
   s.lastBullPurgeTime = 0;
   s.lastBearPurgeTime = 0;
   s.lastStopoutTime = 0;
   s.preWinActive = false;
   s.preWinTriggerServer = 0;
   s.preWinDir = 0;
   s.preWinRef = 0;
   s.preWinSl = 0;
   s.preWinScore = 0;
   s.preWinMssTf = PERIOD_M5;
   s.preWinFvgTf = PERIOD_M5;
   s.preWinFvgFormTime = 0;
   s.preWinFvgTop = 0;
   s.preWinFvgBottom = 0;
  }

string NyFromServer(const datetime srv)
  {
   if(srv <= 0) return "";
   return NyTimeStr(ServerToNy(srv));
  }

bool SameZone(const FvgZone &a, const FvgZone &b)
  {
   return (a.dir == b.dir && a.formTime == b.formTime &&
           MathAbs(a.top - b.top) < 1e-12 && MathAbs(a.bottom - b.bottom) < 1e-12);
  }

bool GateAllows(const string gateReason)
  {
   return (gateReason == "OK" || gateReason == "NEWS_DISABLED" || gateReason == "NEWS_FAIL_OPEN");
  }

void FillContextLog(LogRecord &r, const string sym, const datetime evalNy,
                    const string gateReason)
  {
   r.newsState = gateReason;
   r.newsEvents = NewsDayEventsStr(sym, evalNy);
   r.dayLosses = IntegerToString(g_day.losses);
   r.dayPnlPct = (g_day.startEquity > 0.0)
                 ? DoubleToString(g_day.realizedPnl / g_day.startEquity * 100.0, 3) : "0";
   r.dayStopped = g_day.stopped ? g_day.stopReason : "0";
  }

// Does the stored entry FVG zone remain valid (no same-TF close beyond it)?
bool FvgStillValid(const string sym, const ENUM_TIMEFRAMES tf, const int dir,
                   const datetime formTime, const double top, const double bottom,
                   const datetime nowServer)
  {
   long period = PeriodSeconds(tf);
   int need = BarsNeededSince(nowServer, formTime, period, 20, 4000);
   MqlRates r[];
   int n = LoadClosedRates(sym, tf, need, r);
   if(n < 2) return false;
   int fi = FindBarIndexByTime(r, formTime);
   if(fi < 0)
     {
      // formTime fell out of the loaded window: treat as invalid if no proof
      if(r[0].time > formTime) return false;
      fi = -1;
     }
   for(int j = fi + 1; j < n; j++)
     {
      if(dir > 0 && r[j].close < bottom) return false;
      if(dir < 0 && r[j].close > top) return false;
     }
   return true;
  }

// Asian session check for a server-time touch stamp (NY 17:00-00:59).
bool IsAsianTouchServer(const datetime srv)
{
   int m = NyMinutesOfDay(ServerToNy(srv));
   return (m >= 17 * 60 || m < 60);
}

// Post-DOL-purge continuation (RULES §4.4): refresh purge times when price
// takes out previous-week/month DOL levels. Current-period DOL reaches are
// captured when an active setup is invalidated by DOL_REACHED.
void DetectDolPurges(const string sym, SymState &st, const datetime barClose,
                     MqlRates &m5[], const int n5)
{
   if(!g_cfg.postDolPurgeRule) return;
   if(n5 < 2) return;
   DolLevel levels[];
   ComputeDolCandidates(sym, barClose, levels);
   MqlRates prev = m5[n5 - 2];
   MqlRates last = m5[n5 - 1];
   for(int i = 0; i < ArraySize(levels); i++)
     {
      string lbl = levels[i].label;
      bool prevPeriod = (StringFind(lbl, "PW_") == 0 || StringFind(lbl, "PM_") == 0);
      if(!prevPeriod) continue;
      bool isLow = (StringFind(lbl, "_L") > 0);
      if(isLow)
        {
         if(prev.low > levels[i].price && last.low <= levels[i].price)
           {
            st.lastBearPurgeTime = barClose;
            if(g_cfg.verbose)
               PrintFormat("%s: DOL purge LOW %s %.5f at %s", sym, lbl, levels[i].price,
                           NyTimeStr(ServerToNy(barClose)));
           }
        }
      else
        {
         if(prev.high < levels[i].price && last.high >= levels[i].price)
           {
            st.lastBullPurgeTime = barClose;
            if(g_cfg.verbose)
               PrintFormat("%s: DOL purge HIGH %s %.5f at %s", sym, lbl, levels[i].price,
                           NyTimeStr(ServerToNy(barClose)));
           }
        }
     }
}

bool PostPurgeAllows(const SymState &st, const int dir, const datetime formTime)
{
   if(!g_cfg.postDolPurgeRule) return true;
   datetime purge = (dir > 0) ? st.lastBullPurgeTime : st.lastBearPurgeTime;
   return (purge == 0 || formTime > purge);
}

// ------------------------------------------------------------------
// DOL candidates: week/month highs & lows plus untaken valid opposing
// HTF FVGs (v0.3.4, toggle InpHtfFvgAsDol). A valid bearish HTF FVG
// above price is a DOL candidate at its near edge (bottom); a valid
// bullish HTF FVG below price is a DOL candidate at its near edge
// (top). Zones already tapped are excluded so the DOL is always the
// next untouched draw.
// ------------------------------------------------------------------
void AddFvgDolCandidate(const FvgZone &z, const ENUM_TIMEFRAMES tf,
                        const double refPrice, DolLevel &out[])
{
   if(!g_cfg.htfFvgAsDol) return;
   if(!z.validNow) return;
   if(z.touches > 0) return; // next draw must be untouched
   if(z.dir > 0)
     {
      if(z.top < refPrice)
         AddDolCandidate(out, z.top, z.formTime, "FVG_" + TfName(tf) + "_BULL", true);
     }
   else if(z.dir < 0)
     {
      if(z.bottom > refPrice)
         AddDolCandidate(out, z.bottom, z.formTime, "FVG_" + TfName(tf) + "_BEAR", true);
     }
}

void AddHtfFvgDolCandidates(const string sym, const datetime nowServer,
                            const double refPrice, DolLevel &out[])
{
   ENUM_TIMEFRAMES tfs[4] = {PERIOD_H4, PERIOD_H3, PERIOD_H2, PERIOD_H1};
   for(int t = 0; t < 4; t++)
     {
      MqlRates hr[];
      int hn = LoadClosedRates(sym, tfs[t], g_cfg.htfLookbackBars + 5, hr);
      if(hn < 10) continue;
      datetime lookStart = hr[0].time;
      if(hn > g_cfg.htfLookbackBars)
         lookStart = hr[hn - g_cfg.htfLookbackBars].time;

      FvgZone zs[];
      ScanFvgs(sym, hr, tfs[t], g_cfg, lookStart, zs);
      for(int k = 0; k < ArraySize(zs); k++)
        {
         if(zs[k].formTime < lookStart) continue;
         AddFvgDolCandidate(zs[k], tfs[t], refPrice, out);
        }
     }
}

void ComputeAllDolCandidates(const string sym, const datetime nowServer,
                             const double refPrice, DolLevel &out[])
{
   ComputeDolCandidates(sym, nowServer, out);
   AddHtfFvgDolCandidates(sym, nowServer, refPrice, out);
}

// ------------------------------------------------------------------
// One variant (MSS TF + FVG TF). True if a trigger fires at barClose.
// ------------------------------------------------------------------
bool TryVariant(const string sym, SymState &st,
                const ENUM_TIMEFRAMES mssTf, const ENUM_TIMEFRAMES fvgTf,
                const datetime barClose, MssEvent &mssOut, FvgZone &fvgOut,
                MqlRates &mssRatesOut[])
  {
   long mssPeriod = PeriodSeconds(mssTf);
   int maxNeed = (mssTf == PERIOD_M1) ? 2000 : 6000;
   int need = BarsNeededSince(barClose, st.setupTapTime, mssPeriod, 320, maxNeed);
   int mssN = LoadClosedRates(sym, mssTf, need, mssRatesOut);
   if(mssN < 5) return false;

   if(!FindLatestMss(mssRatesOut, mssTf, st.setupDir, g_cfg.mssPivotSideBars,
                     st.setupTapTime, mssOut))
      return false;

   long fvgPeriod = PeriodSeconds(fvgTf);
   int fvgMax = (fvgTf == PERIOD_M1) ? 2000 : 6000;
   int fvgNeed = BarsNeededSince(barClose, st.setupTapTime, fvgPeriod, 320, fvgMax);
   MqlRates fvgRates[];
   int fvgN = LoadClosedRates(sym, fvgTf, fvgNeed, fvgRates);
   if(fvgN < 5) return false;

   datetime minForm = 0;
   if(g_cfg.entryFvgWindow == EFVG_SINCE_HTF_TAP)
      minForm = st.setupTapTime;
   else if(g_cfg.entryFvgWindow == EFVG_SINCE_MSS_SWING)
      minForm = mssOut.swingTime;
   else
      minForm = fvgRates[0].time;

   FvgZone zones[];
   ScanFvgs(sym, fvgRates, fvgTf, g_cfg, minForm, zones);

   bool found = false;
   datetime bestForm = 0;
   for(int i = 0; i < ArraySize(zones); i++)
     {
      FvgZone z = zones[i];
      if(z.dir != st.setupDir) continue;
      if(!z.validNow) continue;
      if(z.confirmTime <= st.setupTapTime) continue;
      if(g_cfg.entryFvgWindow == EFVG_SINCE_MSS_SWING && z.formTime < mssOut.swingTime) continue;
      // Re-entry (ENT-6): a new qualifying FVG must have formed after the stop-out.
      if(st.lastStopoutTime > 0 && z.confirmTime <= st.lastStopoutTime) continue;
      datetime trig = (mssOut.confirmClose > z.confirmTime) ? mssOut.confirmClose : z.confirmTime;
      if(trig != barClose) continue;
      if(!found || z.formTime > bestForm)
        {
         found = true;
         bestForm = z.formTime;
         fvgOut = z;
        }
     }
   return found;
  }

void FillSetupLog(LogRecord &r, const string sym, SymState &st, const datetime barClose,
                  const string sess, const int opposing, const string eventName)
  {
   InitLogRecord(r);
   r.tsServer = barClose;
   r.eventName = eventName;
   r.symbol = sym;
   r.direction = DirName(st.setupDir);
   r.session = sess;
   r.htfTf = TfName(st.setupTf);
   r.htfFormNy = NyFromServer(st.setupFvgFormTime);
   r.htfTapNy = NyFromServer(st.setupTapTime);
   r.htfTop = NumStr(st.setupTop);
   r.htfBottom = NumStr(st.setupBottom);
   r.htfLookback = IntegerToString(g_cfg.htfLookbackBars);
   r.opposingCount = IntegerToString(opposing);
   r.opposingDetail = (st.setupDir > 0) ? st.lastOppLongDetail
                      : ((st.setupDir < 0) ? st.lastOppShortDetail : "");
   r.dolPrice = NumStr(st.setupDolPrice);
   r.dolLabel = st.setupDolLabel;
  }

void LogPreWinCancel(const string sym, SymState &st, const datetime barClose,
                     const string sess, const int opposing, const string reason)
  {
   LogRecord lr;
   FillSetupLog(lr, sym, st, barClose, sess, opposing, "PREWIN_CANCEL");
   lr.triggerNy = NyFromServer(st.preWinTriggerServer);
   lr.reason = reason;
   lr.decision = "CANCEL";
   FillContextLog(lr, sym, ServerToNy(barClose), "OK");
   LogWrite(lr);
  }

// ------------------------------------------------------------------
// Trigger decision: OB SL, ADR filter, DOL room, retracement, session,
// news gate and queueing to the execution layer.
// ------------------------------------------------------------------
void ProcessTrigger(const string sym, SymState &st,
                    const ENUM_TIMEFRAMES mssTf, const ENUM_TIMEFRAMES fvgTf,
                    const MssEvent &mss, const FvgZone &fvg,
                    MqlRates &mssRates[],
                    const datetime barClose, const double refClose,
                    const datetime evalNy, const string sess, const int opposingCount,
                    DolLevel &dolCands[], const bool isPostNewsM1 = false)
  {
   LogRecord r;
   InitLogRecord(r);
   r.tsServer = barClose;
   r.eventName = "TRIGGER";
   r.symbol = sym;
   r.direction = DirName(st.setupDir);
   r.session = sess;
   r.htfTf = TfName(st.setupTf);
   r.htfFormNy = NyFromServer(st.setupFvgFormTime);
   r.htfTop = NumStr(st.setupTop);
   r.htfBottom = NumStr(st.setupBottom);
   r.htfTapNy = NyFromServer(st.setupTapTime);
   r.opposingCount = IntegerToString(opposingCount);
   r.opposingDetail = (st.setupDir > 0) ? st.lastOppLongDetail
                      : ((st.setupDir < 0) ? st.lastOppShortDetail : "");
   r.htfLookback = IntegerToString(g_cfg.htfLookbackBars);
   r.entryTf = TfName(mssTf);
   r.mssTf = TfName(mssTf);
   r.fvgTf = TfName(fvgTf);
   r.mssSwingNy = NyFromServer(mss.swingTime);
   r.mssSwingPrice = NumStr(mss.swingPrice);
   r.mssConfirmNy = NyFromServer(mss.confirmTime);
   r.fvgFormNy = NyFromServer(fvg.formTime);
   r.fvgTop = NumStr(fvg.top);
   r.fvgBottom = NumStr(fvg.bottom);
   r.fvgTouches = IntegerToString(fvg.touches);
   r.triggerNy = NyFromServer(barClose);
   r.entryRef = NumStr(refClose);
   r.dolMinRR = NumStr(g_cfg.dolMinRR, 2);
   if(isPostNewsM1) r.notes = "post_news_m1=1";

   string gateReason = "", gateDetail = "";
   bool gateAllowed = NewsEntryAllowed(sym, evalNy, g_day.dayWin, gateReason, gateDetail);
   FillContextLog(r, sym, evalNy, gateReason);

   if(opposingCount > 0)
     {
      r.decision = "REJECT";
      r.reason = "BIAS_OPPOSING_FVG";
      r.execAction = "REJECT";
      r.execReason = "BIAS_OPPOSING_FVG";
      LogWrite(r);
      return;
     }

   double pip = PipSize(sym);
   if(pip <= 0.0) pip = 0.0001;

   // --- OB / SL (window since HTF tap, or since stop-out on a re-entry)
   datetime obFrom = (g_cfg.obWindowStart == OB_WINDOW_HTF_TAP) ? st.setupTapTime : mss.swingTime;
   if(st.lastStopoutTime > 0 && st.lastStopoutTime > obFrom)
      obFrom = st.lastStopoutTime;
   int obNeed = BarsNeededSince(barClose, obFrom, PeriodSeconds(mssTf), 100, 6000);
   MqlRates obRates[];
   int obN = LoadClosedRates(sym, mssTf, obNeed, obRates);
   int toIdx = (obN > 0) ? (obN - 1) : (ArraySize(mssRates) - 1);
   if(obN > 0)
     {
      int ci = FindBarIndexByTime(obRates, mss.confirmTime);
      if(ci >= 0) toIdx = ci;
     }
   ObInfo ob;
   bool obFound = (obN > 0) && FindSlOb(obRates, st.setupDir, obFrom, toIdx, g_cfg.obRank, ob);
   if(!obFound)
     {
      r.decision = "REJECT";
      r.reason = "NO_OB";
      r.execAction = "REJECT";
      r.execReason = "NO_OB";
      LogWrite(r);
      return;
     }
   double buffer = g_cfg.slBufferPips * pip;
   double sl = (st.setupDir > 0) ? (ob.bodyLow - buffer) : (ob.bodyHigh + buffer);
   r.sl = NumStr(sl);
   r.notes = (r.notes != "" ? r.notes + ";" : "") +
             "ob_bar=" + TimeToString(ob.time, TIME_DATE | TIME_MINUTES);

   double slDist = (st.setupDir > 0) ? (refClose - sl) : (sl - refClose);
   if(slDist <= 0.0)
     {
      r.decision = "REJECT";
      r.reason = "SL_WRONG_SIDE";
      r.execAction = "REJECT";
      r.execReason = "SL_WRONG_SIDE";
      LogWrite(r);
      return;
     }
   r.slDistPips = NumStr(slDist / pip, 2);

   // --- ADR / planned SL
   double adr = 0;
   if(!ComputeAdr(sym, g_cfg.adrLookbackDays, adr) || adr <= 0)
     {
      r.decision = "REJECT";
      r.reason = "NO_ADR";
      r.execAction = "REJECT";
      r.execReason = "NO_ADR";
      LogWrite(r);
      return;
     }
   double planned = g_cfg.slAdrMultiplier * adr;
   r.adr = NumStr(adr);
   r.adrN = IntegerToString(g_cfg.adrLookbackDays);
   r.slAdrMult = NumStr(g_cfg.slAdrMultiplier, 4);
   r.slPlanned = NumStr(planned);
   r.slTolPips = NumStr(g_cfg.slTolerancePips, 2);

   double score = MathAbs(refClose - mss.swingPrice) / adr;
   r.score = NumStr(score, 4);

   // --- DOL at signal
   DolLevel dol;
   bool hasDol = SelectDol(dolCands, st.setupDir, refClose, dol);
   if(!hasDol)
     {
      r.decision = "REJECT";
      r.reason = "NO_DOL";
      r.execAction = "REJECT";
      r.execReason = "NO_DOL";
      LogWrite(r);
      return;
     }
   r.dolPrice = NumStr(dol.price);
   r.dolLabel = dol.label;
   double dolDist = (st.setupDir > 0) ? (dol.price - refClose) : (refClose - dol.price);
   r.dolDist = NumStr(dolDist / pip, 2);
   double roomR = dolDist / slDist;
   r.dolRoomR = NumStr(roomR, 3);

   bool caseDol = (roomR < g_cfg.dolMinRR);
   double tolPrice = g_cfg.slTolerancePips * pip;
   bool caseSl = (slDist > planned + tolPrice);
   r.slDistOk = caseSl ? "0" : "1";
   bool needRetrace = caseDol || caseSl;
   string caseReason = (caseDol && caseSl) ? "CASE_1_2"
                       : (caseDol ? "CASE_1_DOL_ROOM" : "CASE_2_SL_DIST");
   string caseCode = (caseDol && caseSl) ? "1+2" : (caseDol ? "1" : "2");

   double limit = refClose;
   if(needRetrace)
     {
      bool haveLimit = false;
      if(caseDol)
        {
         double R = g_cfg.dolMinRR;
         limit = (dol.price + R * sl) / (1.0 + R);
         haveLimit = true;
        }
      if(caseSl)
        {
         double p2 = (st.setupDir > 0) ? (sl + planned) : (sl - planned);
         if(!haveLimit) limit = p2;
         else limit = (st.setupDir > 0) ? MathMin(limit, p2) : MathMax(limit, p2);
        }
      r.limitPrice = NumStr(limit);
      r.retraceCase = caseCode;
     }

   // --- Daily limits (RULES §7.5)
   if(g_day.stopped)
     {
      r.decision = "REJECT";
      r.reason = "DAILY_STOPPED";
      r.execAction = "REJECT";
      r.execReason = g_day.stopReason;
      LogWrite(r);
      return;
     }

   // --- Session / news gate
   bool sessionOutside = (gateReason == "OUTSIDE_SESSION" || gateReason == "FOMC_BLACKOUT");
   if(!gateAllowed && sessionOutside)
     {
      r.decision = needRetrace ? "WAIT_WINDOW_RETRACE" : "WAIT_WINDOW";
      r.reason = needRetrace ? caseReason : gateReason;
      r.execAction = "WAIT_WINDOW";
      r.execReason = gateReason;
      // store the pre-window signal; re-checked on the next allowed bar close
      st.preWinActive = true;
      st.preWinTriggerServer = barClose;
      st.preWinDir = st.setupDir;
      st.preWinRef = refClose;
      st.preWinSl = sl;
      st.preWinScore = score;
      st.preWinMssTf = mssTf;
      st.preWinFvgTf = fvgTf;
      st.preWinFvgFormTime = fvg.formTime;
      st.preWinFvgTop = fvg.top;
      st.preWinFvgBottom = fvg.bottom;
      LogWrite(r);
      return;
     }
   if(!gateAllowed)
     {
      r.decision = "REJECT";
      r.reason = gateReason;
      r.execAction = "REJECT";
      r.execReason = gateDetail != "" ? gateDetail : gateReason;
      LogWrite(r);
      return;
     }

   r.decision = needRetrace ? "WAIT_RETRACEMENT" : "ENTER";
   r.reason = needRetrace ? caseReason : "OK";

   ExecCandidate c;
   c.valid = true;
   c.symbol = sym;
   c.dir = st.setupDir;
   c.enterNow = !needRetrace;
   c.refPrice = refClose;
   c.sl = sl;
   c.limitPrice = limit;
   c.score = score;
   c.mssTf = (int)mssTf;
   c.fvgTf = (int)fvgTf;
   c.reason = r.reason;
   c.triggerServer = barClose;
   c.adr = adr;
   c.plannedSl = planned;
   c.dolPrice = dol.price;
   c.dolRoomR = roomR;
   c.dolLabel = dol.label;
   c.setupTapTime = st.setupTapTime;
   c.setupFormTime = st.setupFvgFormTime;
   c.setupTop = st.setupTop;
   c.setupBottom = st.setupBottom;
   c.setupTf = (int)st.setupTf;
   c.preWin = false;
   c.newsState = gateReason;
   c.newsEvents = r.newsEvents;
   QueueCandidate(c, r);
  }

// ------------------------------------------------------------------
// Pre-window trigger activation at the next allowed bar close (ENT-5,
// default retracement_entry branch).
// ------------------------------------------------------------------
void TryActivatePreWin(const string sym, SymState &st, const datetime barClose,
                       const double refClose, const datetime evalNy, const string sess,
                       const int opposingCount, DolLevel &dolCands[])
  {
   if(!st.preWinActive) return;
   if(!st.setupActive || st.setupDir != st.preWinDir)
     {
      LogPreWinCancel(sym, st, barClose, sess, opposingCount, "SETUP_INVALIDATED");
      st.preWinActive = false;
      return;
     }

   // Entry FVG must still be valid at the window open.
   if(!FvgStillValid(sym, st.preWinFvgTf, st.preWinDir, st.preWinFvgFormTime,
                     st.preWinFvgTop, st.preWinFvgBottom, barClose))
     {
      LogPreWinCancel(sym, st, barClose, sess, opposingCount, "ENTRY_FVG_INVALIDATED");
      st.preWinActive = false;
      return;
     }

   string gateReason = "", gateDetail = "";
   bool gateAllowed = NewsEntryAllowed(sym, evalNy, g_day.dayWin, gateReason, gateDetail);
   if(!gateAllowed)
     {
      if(g_day.stopped)
        {
         LogPreWinCancel(sym, st, barClose, sess, opposingCount, "DAILY_" + g_day.stopReason);
         st.preWinActive = false;
        }
      // otherwise keep watching for the next allowed bar close
      return;
     }

   double pip = PipSize(sym);
   if(pip <= 0.0) pip = 0.0001;

   double sl = st.preWinSl;
   double slDist = (st.setupDir > 0) ? (refClose - sl) : (sl - refClose);
   if(slDist <= 0.0)
     {
      LogPreWinCancel(sym, st, barClose, sess, opposingCount, "SL_WRONG_SIDE");
      st.preWinActive = false;
      return;
     }
   double adr = 0;
   if(!ComputeAdr(sym, g_cfg.adrLookbackDays, adr) || adr <= 0)
     {
      LogPreWinCancel(sym, st, barClose, sess, opposingCount, "NO_ADR");
      st.preWinActive = false;
      return;
     }
   double planned = g_cfg.slAdrMultiplier * adr;

   DolLevel dol;
   if(!SelectDol(dolCands, st.setupDir, refClose, dol))
     {
      LogPreWinCancel(sym, st, barClose, sess, opposingCount, "NO_DOL");
      st.preWinActive = false;
      return;
     }
   double dolDist = (st.setupDir > 0) ? (dol.price - refClose) : (refClose - dol.price);
   double roomR = dolDist / slDist;
   bool caseDol = (roomR < g_cfg.dolMinRR);
   double tolPrice = g_cfg.slTolerancePips * pip;
   bool caseSl = (slDist > planned + tolPrice);
   bool needRetrace = caseDol || caseSl;
   string caseReason = (caseDol && caseSl) ? "CASE_1_2"
                       : (caseDol ? "CASE_1_DOL_ROOM" : "CASE_2_SL_DIST");
   string caseCode = (caseDol && caseSl) ? "1+2" : (caseDol ? "1" : "2");
   double limit = refClose;
   if(needRetrace)
     {
      bool haveLimit = false;
      if(caseDol)
        {
         double R = g_cfg.dolMinRR;
         limit = (dol.price + R * sl) / (1.0 + R);
         haveLimit = true;
        }
      if(caseSl)
        {
         double p2 = (st.setupDir > 0) ? (sl + planned) : (sl - planned);
         if(!haveLimit) limit = p2;
         else limit = (st.setupDir > 0) ? MathMin(limit, p2) : MathMax(limit, p2);
        }
     }

   LogRecord r;
   FillSetupLog(r, sym, st, barClose, sess, opposingCount, "PREWIN_TRIGGER");
   r.entryTf = "M5";
   r.mssTf = TfName(st.preWinMssTf);
   r.fvgTf = TfName(st.preWinFvgTf);
   r.fvgFormNy = NyFromServer(st.preWinFvgFormTime);
   r.fvgTop = NumStr(st.preWinFvgTop);
   r.fvgBottom = NumStr(st.preWinFvgBottom);
   r.triggerNy = NyFromServer(barClose);
   r.entryRef = NumStr(refClose);
   r.sl = NumStr(sl);
   r.slDistPips = NumStr(slDist / pip, 2);
   r.adr = NumStr(adr);
   r.adrN = IntegerToString(g_cfg.adrLookbackDays);
   r.slAdrMult = NumStr(g_cfg.slAdrMultiplier, 4);
   r.slPlanned = NumStr(planned);
   r.slTolPips = NumStr(g_cfg.slTolerancePips, 2);
   r.dolMinRR = NumStr(g_cfg.dolMinRR, 2);
   r.dolPrice = NumStr(dol.price);
   r.dolLabel = dol.label;
   r.dolDist = NumStr(dolDist / pip, 2);
   r.dolRoomR = NumStr(roomR, 3);
   r.slDistOk = caseSl ? "0" : "1";
   r.score = NumStr(st.preWinScore, 4);
   r.limitPrice = needRetrace ? NumStr(limit) : "";
   r.retraceCase = needRetrace ? caseCode : "";
   r.notes = "prewin=1;origin_trigger=" + NyFromServer(st.preWinTriggerServer);
   r.decision = needRetrace ? "WAIT_RETRACEMENT" : "ENTER";
   r.reason = needRetrace ? caseReason : "OK";
   FillContextLog(r, sym, evalNy, gateReason);

   ExecCandidate c;
   c.valid = true;
   c.symbol = sym;
   c.dir = st.setupDir;
   c.enterNow = !needRetrace;
   c.refPrice = refClose;
   c.sl = sl;
   c.limitPrice = limit;
   c.score = st.preWinScore;
   c.mssTf = (int)st.preWinMssTf;
   c.fvgTf = (int)st.preWinFvgTf;
   c.reason = r.reason;
   c.triggerServer = barClose;
   c.adr = adr;
   c.plannedSl = planned;
   c.dolPrice = dol.price;
   c.dolRoomR = roomR;
   c.dolLabel = dol.label;
   c.setupTapTime = st.setupTapTime;
   c.setupFormTime = st.setupFvgFormTime;
   c.setupTop = st.setupTop;
   c.setupBottom = st.setupBottom;
   c.setupTf = (int)st.setupTf;
   c.preWin = true;
   c.newsState = gateReason;
   c.newsEvents = r.newsEvents;
   QueueCandidate(c, r);
   st.preWinActive = false;
  }

// ------------------------------------------------------------------
// Main per-symbol evaluation, called when a new M5 bar has closed.
// ------------------------------------------------------------------
void EvaluateSymbol(const string sym, SymState &st)
  {
   MqlRates m5[];
   int n5 = LoadClosedRates(sym, PERIOD_M5, 400, m5);
   if(n5 < 60)
     {
      if(g_cfg.verbose) PrintFormat("%s: insufficient M5 history (%d)", sym, n5);
      return;
     }
   datetime lastBarOpen = m5[n5 - 1].time;
   if(st.lastM5BarOpen == lastBarOpen) return;
   st.lastM5BarOpen = lastBarOpen;
   st.initialized = true;

   datetime barClose = (datetime)((long)lastBarOpen + 300);
   datetime evalNy = ServerToNy(barClose);
   string sess = SessionName(SessionAt(NyMinutesOfDay(evalNy)));
   double refClose = m5[n5 - 1].close;

   // --- HTF scan: blocking opposing counts + touched aligned zones
   // Default scope (v0.3.3): an opposing FVG blocks only while price is
   // trading at it (latest closed M5 bar overlaps the zone) and it remains
   // valid on its own timeframe within the per-TF lookback window.
   int oppBull = 0, oppBear = 0;
   string oppBullDetail = "", oppBearDetail = "";
   double pipRef = PipSize(sym);
   if(pipRef <= 0.0) pipRef = 0.0001;
   MqlRates curM5 = m5[n5 - 1];
   DolLevel dolCands[];
   ComputeDolCandidates(sym, barClose, dolCands);
   DetectDolPurges(sym, st, barClose, m5, n5);
   DolLevel dolLong, dolShort;
   bool hasDolLong = false, hasDolShort = false;
   if(g_cfg.htfScope == HTF_SCOPE_ON_PATH)
     {
      DolLevel onPathDols[];
      ComputeDolCandidates(sym, barClose, onPathDols);
      hasDolLong = SelectDol(onPathDols, 1, refClose, dolLong);
      hasDolShort = SelectDol(onPathDols, -1, refClose, dolShort);
     }
   TouchedHtf touched[];
   ArrayFree(touched);
   ENUM_TIMEFRAMES tfs[4] = {PERIOD_H4, PERIOD_H3, PERIOD_H2, PERIOD_H1};

   for(int t = 0; t < 4; t++)
     {
      MqlRates hr[];
      int hn = LoadClosedRates(sym, tfs[t], g_cfg.htfLookbackBars + 5, hr);
      if(hn < 10) continue;
      datetime lookStart = hr[0].time;
      if(hn > g_cfg.htfLookbackBars)
         lookStart = hr[hn - g_cfg.htfLookbackBars].time;

      double atrTf = 0.0;
      if(g_cfg.htfScope == HTF_SCOPE_WITHIN_ATR)
        {
         int cnt = MathMin(14, hn);
         for(int q = hn - cnt; q < hn; q++)
            atrTf += (hr[q].high - hr[q].low);
         if(cnt > 0) atrTf /= cnt;
        }

      FvgZone zs[];
      ScanFvgs(sym, hr, tfs[t], g_cfg, lookStart, zs);
      MqlRates forming;
      ZeroMemory(forming);
      bool hasForming = GetLatestBar(sym, tfs[t], forming);

      for(int k = 0; k < ArraySize(zs); k++)
        {
         if(!zs[k].validNow) continue;
         if(zs[k].formTime < lookStart) continue;
         AddFvgDolCandidate(zs[k], tfs[t], refClose, dolCands);

         bool blocking = true;
         if(g_cfg.htfScope == HTF_SCOPE_AT_PRICE)
            blocking = ZoneOverlapsBar(zs[k], curM5);
         else if(g_cfg.htfScope == HTF_SCOPE_WITHIN_ATR)
            blocking = (atrTf > 0.0 &&
                        DistanceToZone(refClose, zs[k]) <= g_cfg.htfWithinAtrK * atrTf);
         else if(g_cfg.htfScope == HTF_SCOPE_ON_PATH)
           {
            blocking = false;
            if(zs[k].dir < 0 && hasDolLong)
               blocking = (zs[k].bottom <= dolLong.price && zs[k].top >= refClose);
            else if(zs[k].dir > 0 && hasDolShort)
               blocking = (zs[k].top >= dolShort.price && zs[k].bottom <= refClose);
           }
         if(blocking)
           {
            int fi = FindBarIndexByTime(hr, zs[k].formTime);
            int age = (fi >= 0) ? (hn - 1 - fi)
                                : (int)(((long)barClose - (long)zs[k].formTime) / PeriodSeconds(tfs[t]));
            if(age < 0) age = 0;
            double distPips = DistanceToZone(refClose, zs[k]) / pipRef;
            string tag = TfName(tfs[t]) + ":" + (zs[k].dir > 0 ? "bull" : "bear") +
                         ":" + NumStr(zs[k].bottom) + "-" + NumStr(zs[k].top) +
                         ":age" + IntegerToString(age) +
                         ":dist" + NumStr(distPips, 1) + "p";
            if(zs[k].dir > 0)
              {
               oppBull++;
               oppBullDetail = (oppBullDetail == "") ? tag : oppBullDetail + ";" + tag;
              }
            else
              {
               oppBear++;
               oppBearDetail = (oppBearDetail == "") ? tag : oppBearDetail + ";" + tag;
              }
           }

         datetime tapBar = 0;
         if(!LatestTouchEpisodeStart(hr, forming, zs[k], tapBar)) continue;
         if(g_cfg.wickPolicy == WICK_WAIT_HTF_CLOSE && hasForming)
           {
            if(zs[k].dir > 0 && forming.close < zs[k].bottom) continue;
            if(zs[k].dir < 0 && forming.close > zs[k].top) continue;
           }
         datetime tapTime = RefineTapTimeM5(sym, zs[k], tapBar, tfs[t]);
         if(tapTime <= 0 || tapTime > barClose) tapTime = tapBar;

         TouchedHtf th;
         th.z = zs[k];
         th.tf = tfs[t];
         th.tapTime = tapTime;
         int idx = ArraySize(touched);
         ArrayResize(touched, idx + 1);
         touched[idx] = th;
        }
     }

   int oppLong = oppBear;
   int oppShort = oppBull;
   st.lastOppLong = oppLong;
   st.lastOppShort = oppShort;
   st.lastOppLongDetail = oppBearDetail;
   st.lastOppShortDetail = oppBullDetail;

   // --- validate active setup
   if(st.setupActive)
     {
      FvgZone setupZ;
      setupZ.dir = st.setupDir;
      setupZ.formTime = st.setupFvgFormTime;
      setupZ.top = st.setupTop;
      setupZ.bottom = st.setupBottom;
      setupZ.tf = (int)st.setupTf;

      int matchIdx = -1;
      datetime newTap = 0;
      for(int i = 0; i < ArraySize(touched); i++)
        {
         if(touched[i].tf != st.setupTf) continue;
         if(!SameZone(touched[i].z, setupZ)) continue;
         matchIdx = i;
         newTap = touched[i].tapTime;
         break;
        }

      bool invalid = false;
      string invReason = "";
      if(matchIdx < 0)
        {
         invalid = true;
         invReason = "HTF_FVG_INVALIDATED";
        }
      else if(st.setupDolPrice > 0)
        {
         bool hit = (st.setupDir > 0) ? (m5[n5 - 1].high >= st.setupDolPrice)
                                     : (m5[n5 - 1].low <= st.setupDolPrice);
         if(hit)
           {
            invalid = true;
            invReason = "DOL_REACHED";
            if(st.setupDir > 0) st.lastBullPurgeTime = barClose;
            else st.lastBearPurgeTime = barClose;
           }
        }
      if(!invalid && !PostPurgeAllows(st, st.setupDir, st.setupFvgFormTime))
        {
         invalid = true;
         invReason = "POST_DOL_PURGE_STALE_FVG";
        }

      if(invalid)
        {
         int opp = (st.setupDir > 0) ? oppLong : oppShort;
         LogRecord lr;
         FillSetupLog(lr, sym, st, barClose, sess, opp, "SETUP_INVALID");
         lr.reason = invReason;
         LogWrite(lr);
         st.setupActive = false;
         st.setupDir = 0;
         st.noArmBefore = barClose;
         st.preWinActive = false;
         st.lastStopoutTime = 0;
        }
      else if(newTap > st.setupTapTime &&
              !(g_cfg.requireRetapAfterAsian && IsAsianTouchServer(newTap)))
        {
         st.setupTapTime = newTap;
         st.preWinActive = false;
         DolLevel d;
         if(SelectDol(dolCands, st.setupDir, refClose, d))
           {
            st.setupDolPrice = d.price;
            st.setupDolLabel = d.label;
           }
         int opp = (st.setupDir > 0) ? oppLong : oppShort;
         LogRecord lr;
         FillSetupLog(lr, sym, st, barClose, sess, opp, "SETUP_REARM");
         LogWrite(lr);
        }
     }

   // --- arm a new setup
   if(!st.setupActive)
     {
      int bestIdx = -1;
      int bestDir = 0;
      datetime bestTap = 0;
      for(int i = 0; i < ArraySize(touched); i++)
        {
         int d = touched[i].z.dir;
         int opp = (d > 0) ? oppLong : oppShort;
         if(opp > 0) continue;
         datetime tp = touched[i].tapTime;
         if(g_cfg.requireRetapAfterAsian && IsAsianTouchServer(tp)) continue;
         if(!PostPurgeAllows(st, d, touched[i].z.formTime)) continue;
         if(tp < st.noArmBefore) continue;
         if(bestIdx < 0 || tp > bestTap)
           {
            bestIdx = i;
            bestDir = d;
            bestTap = tp;
           }
        }
      if(bestIdx >= 0)
        {
         st.setupActive = true;
         st.setupDir = bestDir;
         st.setupTf = touched[bestIdx].tf;
         st.setupFvgFormTime = touched[bestIdx].z.formTime;
         st.setupTop = touched[bestIdx].z.top;
         st.setupBottom = touched[bestIdx].z.bottom;
         st.setupTapTime = bestTap;
         st.setupArmTime = barClose;
         st.preWinActive = false;
         st.lastStopoutTime = 0;

         st.setupDolPrice = 0;
         st.setupDolLabel = "";
         DolLevel d;
         if(SelectDol(dolCands, st.setupDir, refClose, d))
           {
            st.setupDolPrice = d.price;
            st.setupDolLabel = d.label;
           }

         st.setupsArmed++;
         int opp = (st.setupDir > 0) ? oppLong : oppShort;
         LogRecord lr;
         FillSetupLog(lr, sym, st, barClose, sess, opp, "SETUP_ARM");
         lr.decision = "ARMED";
         LogWrite(lr);
        }
     }

   // --- LTF trigger check
   if(!st.setupActive)
     {
      st.preWinActive = false;
      return;
     }
   if(st.lastTriggerLogged == barClose) return;

   int opp = (st.setupDir > 0) ? oppLong : oppShort;
   bool postM1 = NewsPostM1Active(sym, evalNy);

   bool fired = false;
   MssEvent mss;
   ZeroMemory(mss);
   FvgZone fvg;
   ZeroMemory(fvg);
   MqlRates mssRates[];
   ENUM_TIMEFRAMES mssTf = PERIOD_M5;
   ENUM_TIMEFRAMES fvgTf = PERIOD_M5;

   if(!postM1)
     {
      if(!fired && g_cfg.enableV1 &&
         TryVariant(sym, st, PERIOD_M5, PERIOD_M5, barClose, mss, fvg, mssRates))
        {
         fired = true;
         mssTf = PERIOD_M5;
         fvgTf = PERIOD_M5;
        }
      if(!fired && g_cfg.enableV2 &&
         TryVariant(sym, st, PERIOD_M5, PERIOD_M15, barClose, mss, fvg, mssRates))
        {
         fired = true;
         mssTf = PERIOD_M5;
         fvgTf = PERIOD_M15;
        }
      if(!fired && g_cfg.enableV3 &&
         TryVariant(sym, st, PERIOD_M15, PERIOD_M15, barClose, mss, fvg, mssRates))
        {
         fired = true;
         mssTf = PERIOD_M15;
         fvgTf = PERIOD_M15;
        }
     }

   if(fired)
     {
      st.preWinActive = false;
      ProcessTrigger(sym, st, mssTf, fvgTf, mss, fvg, mssRates,
                     barClose, refClose, evalNy, sess, opp, dolCands, false);
      st.lastTriggerLogged = barClose;
      st.triggersSeen++;
      return;
     }

   // No new trigger: try activating a pre-window signal now that the window may be open.
   if(!postM1 && st.preWinActive)
     {
      TryActivatePreWin(sym, st, barClose, refClose, evalNy, sess, opp, dolCands);
     }
  }

// ------------------------------------------------------------------
// Post-news M1/M1 (V4) trigger evaluation on each newly closed M1 bar.
// ------------------------------------------------------------------
void EvaluateSymbolM1(const string sym, SymState &st)
  {
   datetime m1Open = iTime(sym, PERIOD_M1, 1);
   if(m1Open <= 0) return;
   if(st.lastM1BarOpen == 0)
     {
      st.lastM1BarOpen = m1Open;
      return;
     }
   if(m1Open == st.lastM1BarOpen) return;
   st.lastM1BarOpen = m1Open;

   if(!st.setupActive) return;
   datetime barClose = (datetime)((long)m1Open + 60);
   datetime evalNy = ServerToNy(barClose);
   if(!NewsPostM1Active(sym, evalNy)) return;
   if(st.lastTriggerLogged == barClose) return;

   MssEvent mss;
   ZeroMemory(mss);
   FvgZone fvg;
   ZeroMemory(fvg);
   MqlRates mssRates[];
   if(!TryVariant(sym, st, PERIOD_M1, PERIOD_M1, barClose, mss, fvg, mssRates))
      return;
   int n = ArraySize(mssRates);
   if(n < 2) return;
   double refClose = mssRates[n - 1].close;
   string sess = SessionName(SessionAt(NyMinutesOfDay(evalNy)));
   int opp = (st.setupDir > 0) ? st.lastOppLong : st.lastOppShort;
   DolLevel dolCands[];
   ComputeAllDolCandidates(sym, barClose, refClose, dolCands);
   ProcessTrigger(sym, st, PERIOD_M1, PERIOD_M1, mss, fvg, mssRates,
                  barClose, refClose, evalNy, sess, opp, dolCands, true);
   st.lastTriggerLogged = barClose;
   st.triggersSeen++;
  }

#endif // FVG_ENGINE_MQH
