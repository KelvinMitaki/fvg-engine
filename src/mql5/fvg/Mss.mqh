//+------------------------------------------------------------------+
//|  FVG Engine — MSS / BOS (RULES §3.4-3.5, ENT-2)                  |
//|  Pivot: 1-bar (parameterized) swing high/low; MSS confirmed by a |
//|  later candle CLOSE beyond the swing wick. No expiry.            |
//+------------------------------------------------------------------+
#ifndef FVG_MSS_MQH
#define FVG_MSS_MQH

#include "Types.mqh"

bool IsPivotHigh(MqlRates &r[], const int p, const int side)
{
   int n = ArraySize(r);
   if(p - side < 0 || p + side >= n) return false;
   for(int k = 1; k <= side; k++)
     {
      if(r[p].high <= r[p - k].high) return false;
      if(r[p].high <= r[p + k].high) return false;
     }
   return true;
}

bool IsPivotLow(MqlRates &r[], const int p, const int side)
{
   int n = ArraySize(r);
   if(p - side < 0 || p + side >= n) return false;
   for(int k = 1; k <= side; k++)
     {
      if(r[p].low >= r[p - k].low) return false;
      if(r[p].low >= r[p + k].low) return false;
     }
   return true;
}

// Latest MSS confirmed by a close after afterCloseTime (close time > afterCloseTime).
bool FindLatestMss(MqlRates &r[], const ENUM_TIMEFRAMES tf, const int dir,
                   const int pivotSide, const datetime afterCloseTime, MssEvent &out)
{
   out.found = false;
   int n = ArraySize(r);
   if(n < 3) return false;
   long period = PeriodSeconds(tf);
   int bestConfirm = -1;

   for(int p = pivotSide; p + pivotSide < n; p++)
     {
      if(dir > 0 && !IsPivotHigh(r, p, pivotSide)) continue;
      if(dir < 0 && !IsPivotLow(r, p, pivotSide)) continue;

      double level = (dir > 0) ? r[p].high : r[p].low;
      for(int j = p + 1; j < n; j++)
        {
         bool confirmed = (dir > 0) ? (r[j].close > level) : (r[j].close < level);
         if(!confirmed) continue;
         datetime closeTime = (datetime)((long)r[j].time + period);
         if(closeTime <= afterCloseTime) break; // first break happened before the tap; not valid
         if(j > bestConfirm)
           {
            bestConfirm = j;
            out.found = true;
            out.dir = dir;
            out.swingIndex = p;
            out.confirmIndex = j;
            out.swingTime = r[p].time;
            out.swingPrice = level;
            out.confirmTime = r[j].time;
            out.confirmClose = closeTime;
            out.confirmClosePrice = r[j].close;
           }
         break; // first closing break is the MSS bar
        }
     }
   return out.found;
}

#endif // FVG_MSS_MQH
