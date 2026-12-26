//+------------------------------------------------------------------+
//|  FVG Engine — FVG detection / invalidation / touch (RULES §3.1-3.3) |
//+------------------------------------------------------------------+
#ifndef FVG_FVG_MQH
#define FVG_FVG_MQH

#include "Types.mqh"
#include "Utils.mqh"
#include "Bars.mqh"

// A new server day (00:00 server) starts here: session/rollover gap.
bool IsServerDayStartBar(const datetime t)
{
   return ((long)t % 86400) == 0;
}

// Three-candle window straddles a session break / opening gap.
bool HasSessionGap(MqlRates &r[], const int i, const ENUM_TIMEFRAMES tf)
{
   if(i < 2) return false;
   long period = PeriodSeconds(tf);
   if((long)r[i].time - (long)r[i - 1].time > period) return true;
   if((long)r[i - 1].time - (long)r[i - 2].time > period) return true;
   if(IsServerDayStartBar(r[i].time) || IsServerDayStartBar(r[i - 1].time)) return true;
   return false;
}

// Detect an FVG completed at closed bar i (chronological array, i >= 2).
bool DetectFvgAt(MqlRates &r[], const int i, const EaConfig &cfg,
                 const int dir, double &top, double &bottom)
{
   if(i < 2) return false;
   double c1Low = r[i - 2].low, c1High = r[i - 2].high;
   double c3Low = r[i].low, c3High = r[i].high;
   if(cfg.fvgZoneBounds == FVG_BODY)
     {
      c1Low = BodyLow(r[i - 2].open, r[i - 2].close);
      c1High = BodyHigh(r[i - 2].open, r[i - 2].close);
      c3Low = BodyLow(r[i].open, r[i].close);
      c3High = BodyHigh(r[i].open, r[i].close);
     }

   if(cfg.fvgRequireSameColour)
     {
      for(int k = i - 2; k <= i; k++)
        {
         if(dir > 0 && r[k].close <= r[k].open) return false;
         if(dir < 0 && r[k].close >= r[k].open) return false;
        }
     }

   if(dir > 0)
     {
      if(c3Low <= c1High) return false;
      bottom = c1High;
      top = c3Low;
     }
   else
     {
      if(c3High >= c1Low) return false;
      top = c1Low;
      bottom = c3High;
     }

   return true;
}

// Scan all closed bars for FVGs whose c3 open time >= minFormTime, with
// invalidation (same-TF close beyond zone) and touch episodes evaluated to the end.
void ScanFvgs(const string sym, MqlRates &r[], const ENUM_TIMEFRAMES tf, const EaConfig &cfg,
              const datetime minFormTime, FvgZone &out[])
{
   ArrayFree(out);
   int n = ArraySize(r);
   if(n < 3) return;
   long period = PeriodSeconds(tf);

   for(int i = 2; i < n; i++)
     {
      if(r[i].time < minFormTime) continue;
      if(cfg.fvgExcludeSessionGap && HasSessionGap(r, i, tf)) continue;

      for(int d = 1; d >= -1; d -= 2)
        {
         double top = 0, bottom = 0;
         if(!DetectFvgAt(r, i, cfg, d, top, bottom)) continue;
         if(top <= bottom) continue;
         if(cfg.fvgMinGapTicks > 0)
           {
            double point = SymbolInfoDouble(sym, SYMBOL_POINT);
            if(point > 0.0 && (top - bottom) < cfg.fvgMinGapTicks * point) continue;
           }

         FvgZone z;
         z.dir = d;
         z.tf = (int)tf;
         z.formTime = r[i].time;
         z.confirmTime = (datetime)((long)r[i].time + period);
         z.top = top;
         z.bottom = bottom;
         z.validNow = true;
         z.invalidTime = 0;
         z.touches = 0;
         z.firstTouchTime = 0;
         z.lastTouchTime = 0;
         z.reclaimed = false;

         bool inZone = false;
         for(int j = i + 1; j < n; j++)
           {
            // invalidation: same-TF close beyond the zone (wick-through OK)
            if(d > 0 && r[j].close < z.bottom)
              {
               z.validNow = false;
               z.invalidTime = r[j].time;
               break;
              }
            if(d < 0 && r[j].close > z.top)
              {
               z.validNow = false;
               z.invalidTime = r[j].time;
               break;
              }
            // touch episodes
            bool touching = (d > 0) ? (r[j].low <= z.top) : (r[j].high >= z.bottom);
            if(touching && !inZone)
              {
               z.touches++;
               if(z.firstTouchTime == 0) z.firstTouchTime = r[j].time;
               z.lastTouchTime = r[j].time;
              }
            inZone = touching;
           }
         z.reclaimed = z.validNow && z.touches >= 2;

         int k = ArraySize(out);
         ArrayResize(out, k + 1);
         out[k] = z;
        }
     }
}

int FindBarIndexByTime(MqlRates &r[], const datetime t)
{
   int n = ArraySize(r);
   for(int i = 0; i < n; i++)
      if(r[i].time == t) return i;
   return -1;
}

// True when the bar's range overlaps the zone (price traded at/through it).
bool ZoneOverlapsBar(const FvgZone &z, const MqlRates &bar)
{
   if(bar.high < bar.low) return false;
   return (bar.low <= z.top && bar.high >= z.bottom);
}

// Distance from price to the nearest zone edge (0 when inside the zone).
double DistanceToZone(const double price, const FvgZone &z)
{
   if(price < z.bottom) return z.bottom - price;
   if(price > z.top) return price - z.top;
   return 0.0;
}

// Latest touch-episode start (HTF bar time) for a valid zone, using closed
// HTF bars plus the currently forming HTF bar. Formation bar itself excluded.
bool LatestTouchEpisodeStart(MqlRates &closed[], const MqlRates &forming,
                             const FvgZone &z, datetime &startBarTime)
{
   startBarTime = 0;
   int n = ArraySize(closed);
   int fi = FindBarIndexByTime(closed, z.formTime);
   if(fi < 0) return false;

   bool prevTouched = false;
   bool found = false;
   for(int j = fi + 1; j < n; j++)
     {
      bool touched = (z.dir > 0) ? (closed[j].low <= z.top) : (closed[j].high >= z.bottom);
      if(touched && !prevTouched)
        {
         startBarTime = closed[j].time;
         found = true;
        }
      prevTouched = touched;
     }
   // currently forming HTF bar may tap the zone before closing
   if(forming.time > 0 && forming.high >= forming.low && forming.time >= z.confirmTime)
     {
      bool touched = (z.dir > 0) ? (forming.low <= z.top) : (forming.high >= z.bottom);
      if(touched && !prevTouched)
        {
         startBarTime = forming.time;
         found = true;
        }
     }
   return found;
}

// Refine an HTF touch to the first M5 bar inside that HTF bar window.
datetime RefineTapTimeM5(const string sym, const FvgZone &z,
                         const datetime htfBarTime, const ENUM_TIMEFRAMES htfTf)
{
   datetime stopTime = htfBarTime + PeriodSeconds(htfTf);
   MqlRates m5[];
   int n = LoadRatesRange(sym, PERIOD_M5, htfBarTime, stopTime, m5);
   if(n <= 0) return htfBarTime;
   for(int i = 0; i < n; i++)
     {
      bool touched = (z.dir > 0) ? (m5[i].low <= z.top) : (m5[i].high >= z.bottom);
      if(touched) return m5[i].time;
     }
   return htfBarTime;
}

#endif // FVG_FVG_MQH
