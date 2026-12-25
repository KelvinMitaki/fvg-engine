//+------------------------------------------------------------------+
//|  FVG Engine — Order block for SL anchor (RULES §3.6, §7.2)       |
//|  Bullish OB = down candle (close<open); bearish OB = up candle.  |
//|  SL below body of the LOWEST bullish OB (long) / above body of   |
//|  the HIGHEST bearish OB (short) formed in the SL window.         |
//+------------------------------------------------------------------+
#ifndef FVG_OB_MQH
#define FVG_OB_MQH

#include "Types.mqh"
#include "Utils.mqh"

// Search window [windowStartTime, toIdx] (inclusive), closed bars.
// dir > 0: lowest bullish OB; dir < 0: highest bearish OB.
bool FindSlOb(MqlRates &r[], const int dir, const datetime windowStartTime,
              const int toIdx, const ENUM_OB_RANK rank, ObInfo &out)
{
   out.found = false;
   int n = ArraySize(r);
   if(n <= 0) return false;
   int last = MathMin(toIdx, n - 1);
   if(last < 0) return false;

   double bestRank = (dir > 0) ? DBL_MAX : -DBL_MAX;
   for(int i = 0; i <= last; i++)
     {
      if(r[i].time < windowStartTime) continue;
      bool isOb = (dir > 0) ? (r[i].close < r[i].open) : (r[i].close > r[i].open);
      if(!isOb) continue;

      double bHigh = BodyHigh(r[i].open, r[i].close);
      double bLow = BodyLow(r[i].open, r[i].close);
      double metric = (rank == OB_RANK_CANDLE)
                      ? ((dir > 0) ? r[i].low : r[i].high)
                      : ((dir > 0) ? bLow : bHigh);

      bool better = (dir > 0) ? (metric < bestRank) : (metric > bestRank);
      if(!better) continue;
      bestRank = metric;
      out.found = true;
      out.barIndex = i;
      out.time = r[i].time;
      out.bodyLow = bLow;
      out.bodyHigh = bHigh;
      out.low = r[i].low;
      out.high = r[i].high;
     }
   return out.found;
}

#endif // FVG_OB_MQH
