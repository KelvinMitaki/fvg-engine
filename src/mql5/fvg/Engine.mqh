//+------------------------------------------------------------------+
//|  FVG Engine — signal evaluation & state machine (RULES §4-§7)    |
//|  Phase 1: detection + candidate logging (dry run, no orders).   |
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
#include "Log.mqh"

struct SymState
  {
   string           symbol;
   bool             initialized;
   datetime         lastM5BarOpen;      // last processed closed M5 bar open time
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
  };

struct TouchedHtf
  {
   FvgZone          z;
   ENUM_TIMEFRAMES  tf;
   datetime         tapTime;
  };

void InitSymState(SymState &s, const string sym)
  {
   s.symbol = sym;
   s.initialized = false;
   s.lastM5BarOpen = 0;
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

// ------------------------------------------------------------------
// One variant (MSS TF + FVG TF). True if a trigger fires at barClose.
// ------------------------------------------------------------------
bool TryVariant(const string sym, SymState &st,
                const ENUM_TIMEFRAMES mssTf, const ENUM_TIMEFRAMES fvgTf,
                const datetime barClose, MssEvent &mssOut, FvgZone &fvgOut,
                MqlRates &mssRatesOut[])
  {
   int need = 320;
   int mssN = LoadClosedRates(sym, mssTf, need, mssRatesOut);
   if(mssN < 5) return false;

   if(!FindLatestMss(mssRatesOut, mssTf, st.setupDir, g_cfg.mssPivotSideBars,
                     st.setupTapTime, mssOut))
      return false;

   MqlRates fvgRates[];
   int fvgN = LoadClosedRates(sym, fvgTf, need, fvgRates);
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
   r.dolPrice = NumStr(st.setupDolPrice);
   r.dolLabel = st.setupDolLabel;
  }

// ------------------------------------------------------------------
// Trigger decision: OB SL, ADR filter, DOL room, retracement, session
// ------------------------------------------------------------------
void ProcessTrigger(const string sym, SymState &st,
                    const ENUM_TIMEFRAMES mssTf, const ENUM_TIMEFRAMES fvgTf,
                    const MssEvent &mss, const FvgZone &fvg,
                    MqlRates &mssRates[],
                    const datetime barClose, const double refClose,
                    const datetime evalNy, const string sess, const int opposingCount)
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

   if(opposingCount > 0)
     {
      r.decision = "REJECT";
      r.reason = "BIAS_OPPOSING_FVG";
      r.notes = "news=not_checked";
      LogWrite(r);
      return;
     }

   double pip = PipSize(sym);
   if(pip <= 0.0) pip = 0.0001;

   // --- OB / SL
   datetime obFrom = (g_cfg.obWindowStart == OB_WINDOW_HTF_TAP) ? st.setupTapTime : mss.swingTime;
   ObInfo ob;
   if(!FindSlOb(mssRates, st.setupDir, obFrom, mss.confirmIndex, g_cfg.obRank, ob))
     {
      r.decision = "REJECT";
      r.reason = "NO_OB";
      r.notes = "news=not_checked";
      LogWrite(r);
      return;
     }
   double buffer = g_cfg.slBufferPips * pip;
   double sl = (st.setupDir > 0) ? (ob.bodyLow - buffer) : (ob.bodyHigh + buffer);
   r.sl = NumStr(sl);
   r.notes = "ob_bar=" + TimeToString(ob.time, TIME_DATE | TIME_MINUTES) + ";news=not_checked";

   double slDist = (st.setupDir > 0) ? (refClose - sl) : (sl - refClose);
   if(slDist <= 0.0)
     {
      r.decision = "REJECT";
      r.reason = "SL_WRONG_SIDE";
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
      LogWrite(r);
      return;
     }
   double planned = g_cfg.slAdrMultiplier * adr;
   r.adr = NumStr(adr);
   r.adrN = IntegerToString(g_cfg.adrLookbackDays);
   r.slAdrMult = NumStr(g_cfg.slAdrMultiplier, 4);
   r.slPlanned = NumStr(planned);
   r.slTolPips = NumStr(g_cfg.slTolerancePips, 2);

   // --- DOL at signal
   DolLevel cands[];
   ComputeDolCandidates(sym, barClose, cands);
   DolLevel dol;
   bool hasDol = SelectDol(cands, st.setupDir, refClose, dol);
   if(!hasDol)
     {
      r.decision = "REJECT";
      r.reason = "NO_DOL";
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

   int minNy = NyMinutesOfDay(evalNy);
   bool inWindow = InRegularEntryWindow(minNy, g_cfg.sessionEndInclusive);

   if(caseDol || caseSl)
     {
      double limit = refClose;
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
         haveLimit = true;
        }
      r.decision = inWindow ? "WAIT_RETRACEMENT" : "WAIT_WINDOW_RETRACE";
      r.reason = (caseDol && caseSl) ? "CASE_1_2" : (caseDol ? "CASE_1_DOL_ROOM" : "CASE_2_SL_DIST");
      r.retraceCase = (caseDol && caseSl) ? "1+2" : (caseDol ? "1" : "2");
      r.limitPrice = NumStr(limit);
      LogWrite(r);
      return;
     }

   if(!inWindow)
     {
      r.decision = "WAIT_WINDOW";
      r.reason = "OUTSIDE_SESSION";
      LogWrite(r);
      return;
     }

   r.decision = "ENTER";
   r.reason = "OK";
   LogWrite(r);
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

   // --- HTF scan: valid opposing counts + touched aligned zones
   int validBull = 0, validBear = 0;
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

      FvgZone zs[];
      ScanFvgs(sym, hr, tfs[t], g_cfg, lookStart, zs);
      MqlRates forming;
      bool hasForming = GetLatestBar(sym, tfs[t], forming);

      for(int k = 0; k < ArraySize(zs); k++)
        {
         if(!zs[k].validNow) continue;
         if(zs[k].formTime < lookStart) continue;
         if(zs[k].dir > 0) validBull++;
         else validBear++;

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

   int oppLong = validBear;
   int oppShort = validBull;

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
           }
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
        }
      else if(newTap > st.setupTapTime)
        {
         st.setupTapTime = newTap;
         DolLevel cands[];
         ComputeDolCandidates(sym, barClose, cands);
         DolLevel d;
         if(SelectDol(cands, st.setupDir, refClose, d))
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

         st.setupDolPrice = 0;
         st.setupDolLabel = "";
         DolLevel cands[];
         ComputeDolCandidates(sym, barClose, cands);
         DolLevel d;
         if(SelectDol(cands, st.setupDir, refClose, d))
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
   if(!st.setupActive) return;
   if(st.lastTriggerLogged == barClose) return;

   int opp = (st.setupDir > 0) ? oppLong : oppShort;

   bool fired = false;
   MssEvent mss;
   FvgZone fvg;
   MqlRates mssRates[];
   ENUM_TIMEFRAMES mssTf = PERIOD_M5;
   ENUM_TIMEFRAMES fvgTf = PERIOD_M5;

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

   if(fired)
     {
      ProcessTrigger(sym, st, mssTf, fvgTf, mss, fvg, mssRates,
                     barClose, refClose, evalNy, sess, opp);
      st.lastTriggerLogged = barClose;
      st.triggersSeen++;
     }
  }

#endif // FVG_ENGINE_MQH
