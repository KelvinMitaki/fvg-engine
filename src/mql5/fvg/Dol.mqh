//+------------------------------------------------------------------+
//|  FVG Engine — ADR & DOL candidates (RULES §3.8, §5, §7.2)        |
//|  DOL = weekly / monthly highs & lows plus untaken valid opposing  |
//|  HTF FVG near edges (v0.3.4; appended in Engine.mqh).            |
//|  Candidate set: current+prev week high/low, current+prev month   |
//|  high/low. Bucketing uses D1 bars (server dates; verified later). |
//+------------------------------------------------------------------+
#ifndef FVG_DOL_MQH
#define FVG_DOL_MQH

#include "Types.mqh"
#include "Utils.mqh"
#include "Bars.mqh"
#include "NyTime.mqh"

// Average daily range (high-low) over the last `days` completed D1 bars.
bool ComputeAdr(const string sym, const int days, double &adr)
{
   adr = 0.0;
   if(days <= 0) return false;
   MqlRates d1[];
   int n = LoadClosedRates(sym, PERIOD_D1, days + 2, d1);
   if(n <= 0) return false;
   int use = MathMin(days, n);
   double sum = 0.0;
   for(int i = n - use; i < n; i++)
      sum += (d1[i].high - d1[i].low);
   adr = sum / use;
   return true;
}

// Monday 00:00 of the week containing the given server timestamp.
datetime WeekStartOf(const datetime t)
{
   MqlDateTime dt;
   TimeToStruct(t, dt);
   datetime day = MakeDate(dt.year, dt.mon, dt.day);
   int dow = dt.day_of_week; // 0=Sun
   int daysSinceMon = (dow == 0) ? 6 : dow - 1;
   return (datetime)((long)day - (long)daysSinceMon * 86400);
}

datetime MonthStartOf(const datetime t)
{
   MqlDateTime dt;
   TimeToStruct(t, dt);
   return MakeDate(dt.year, dt.mon, 1);
}

datetime NextMonthStart(const datetime monthStart)
{
   MqlDateTime dt;
   TimeToStruct(monthStart, dt);
   int y = dt.year, m = dt.mon + 1;
   if(m > 12) { m = 1; y++; }
   return MakeDate(y, m, 1);
}

void AddDolCandidate(DolLevel &out[], const double price, const datetime anchor,
                     const string label, const bool untaken)
{
   int k = ArraySize(out);
   ArrayResize(out, k + 1);
   out[k].price = price;
   out[k].anchorTime = anchor;
   out[k].label = label;
   out[k].untaken = untaken;
}

// Computes the 8 candidate levels at the current moment (closed D1 + forming D1).
void ComputeDolCandidates(const string sym, const datetime nowServer, DolLevel &out[])
{
   ArrayFree(out);
   MqlRates d1[];
   int n = LoadClosedRates(sym, PERIOD_D1, 80, d1);
   // include today's forming D1 bar for current-period extremes
   MqlRates forming;
   if(GetLatestBar(sym, PERIOD_D1, forming) && forming.high >= forming.low && forming.time > 0)
     {
      ArrayResize(d1, n + 1);
      d1[n] = forming;
      n = n + 1;
     }
   if(n <= 0) return;

   datetime nowNy = ServerToNy(nowServer);
   datetime curWeek = WeekStartOf(nowServer);
   datetime curMonth = MonthStartOf(nowServer);
   datetime prevWeek = (datetime)((long)curWeek - 7 * 86400);
   MqlDateTime cm;
   TimeToStruct(curMonth, cm);
   int pmy = cm.year, pmm = cm.mon - 1;
   if(pmm < 1) { pmm = 12; pmy--; }
   datetime prevMonth = MakeDate(pmy, pmm, 1);

   // aggregate highs/lows per key
   double cwH = -DBL_MAX, cwL = DBL_MAX, pwH = -DBL_MAX, pwL = DBL_MAX;
   double cmH = -DBL_MAX, cmL = DBL_MAX, pmH = -DBL_MAX, pmL = DBL_MAX;
   bool hasCW = false, hasPW = false, hasCM = false, hasPM = false;

   for(int i = 0; i < n; i++)
     {
      datetime wk = WeekStartOf(d1[i].time);
      datetime mo = MonthStartOf(d1[i].time);
      if(wk == curWeek)
        {
         hasCW = true;
         cwH = MathMax(cwH, d1[i].high);
         cwL = MathMin(cwL, d1[i].low);
        }
      else if(wk == prevWeek)
        {
         hasPW = true;
         pwH = MathMax(pwH, d1[i].high);
         pwL = MathMin(pwL, d1[i].low);
        }
      if(mo == curMonth)
        {
         hasCM = true;
         cmH = MathMax(cmH, d1[i].high);
         cmL = MathMin(cmL, d1[i].low);
        }
      else if(mo == prevMonth)
        {
         hasPM = true;
         pmH = MathMax(pmH, d1[i].high);
         pmL = MathMin(pmL, d1[i].low);
        }
     }

   // "Untaken": no D1 bar after the candidate's period traded through the level.
   // Highs: bad if any later bar high >= level; lows: bad if later bar low <= level.
   bool cwHTaken = false, cwLTaken = false, pwHTaken = false, pwLTaken = false;
   bool cmHTaken = false, cmLTaken = false, pmHTaken = false, pmLTaken = false;
   for(int i = 0; i < n; i++)
     {
      // previous week levels: check bars in current week
      if(hasPW && d1[i].time >= curWeek)
        {
         if(d1[i].high >= pwH) pwHTaken = true;
         if(d1[i].low <= pwL) pwLTaken = true;
        }
      // previous month levels: check bars in current month
      if(hasPM && MonthStartOf(d1[i].time) == curMonth)
        {
         if(d1[i].high >= pmH) pmHTaken = true;
         if(d1[i].low <= pmL) pmLTaken = true;
        }
     }

   if(hasCW) { AddDolCandidate(out, cwH, curWeek, "CW_H", !cwHTaken); AddDolCandidate(out, cwL, curWeek, "CW_L", !cwLTaken); }
   if(hasPW) { AddDolCandidate(out, pwH, prevWeek, "PW_H", !pwHTaken); AddDolCandidate(out, pwL, prevWeek, "PW_L", !pwLTaken); }
   if(hasCM) { AddDolCandidate(out, cmH, curMonth, "CM_H", !cmHTaken); AddDolCandidate(out, cmL, curMonth, "CM_L", !cmLTaken); }
   if(hasPM) { AddDolCandidate(out, pmH, prevMonth, "PM_H", !pmHTaken); AddDolCandidate(out, pmL, prevMonth, "PM_L", !pmLTaken); }
}

// Long: nearest untaken HIGH above refPrice. Short: nearest untaken LOW below refPrice.
bool SelectDol(DolLevel &levels[], const int dir, const double refPrice, DolLevel &best)
{
   bool found = false;
   int n = ArraySize(levels);
   for(int i = 0; i < n; i++)
     {
      if(!levels[i].untaken) continue;
      if(dir > 0)
        {
         if(levels[i].price <= refPrice) continue;
         if(!found || levels[i].price < best.price)
           {
            best = levels[i];
            found = true;
           }
        }
      else
        {
         if(levels[i].price >= refPrice) continue;
         if(!found || levels[i].price > best.price)
           {
            best = levels[i];
            found = true;
           }
        }
     }
   return found;
}

#endif // FVG_DOL_MQH
