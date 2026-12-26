//+------------------------------------------------------------------+
//|  FVG Engine — bar data helpers                                   |
//+------------------------------------------------------------------+
#ifndef FVG_BARS_MQH
#define FVG_BARS_MQH

#include "Utils.mqh"

// Copies the last `count` CLOSED bars (index 1 = last closed; forming bar 0 excluded).
// Output is chronological: out[0] oldest ... out[n-1] last closed.
int LoadClosedRates(const string sym, const ENUM_TIMEFRAMES tf, const int count, MqlRates &out[])
{
   ArraySetAsSeries(out, false);
   int copied = CopyRates(sym, tf, 1, count, out);
   if(copied <= 0)
      return copied;
   ArrayResize(out, copied);
   EnsureAscending(out);
   return copied;
}

// Latest available bar (usually the forming bar) for one timeframe.
bool GetLatestBar(const string sym, const ENUM_TIMEFRAMES tf, MqlRates &bar)
{
   MqlRates tmp[];
   ArraySetAsSeries(tmp, false);
   int copied = CopyRates(sym, tf, 0, 1, tmp);
   if(copied <= 0)
      return false;
   bar = tmp[0];
   return true;
}

// Number of closed bars to load so that a window starting at sinceServer is covered.
int BarsNeededSince(const datetime nowServer, const datetime sinceServer,
                    const long periodSec, const int minBars, const int maxBars)
{
   if(sinceServer <= 0 || nowServer <= sinceServer || periodSec <= 0)
      return minBars;
   long diff = (long)nowServer - (long)sinceServer;
   long b = diff / periodSec + 20;
   if(b < minBars) b = minBars;
   if(b > maxBars) b = maxBars;
   return (int)b;
}

// Closed bars in [startTime, stopTime) (server timestamps).
int LoadRatesRange(const string sym, const ENUM_TIMEFRAMES tf,
                   const datetime startTime, const datetime stopTime, MqlRates &out[])
{
   ArraySetAsSeries(out, false);
   int copied = CopyRates(sym, tf, startTime, stopTime, out);
   if(copied <= 0)
      return copied;
   ArrayResize(out, copied);
   EnsureAscending(out);
   return copied;
}

#endif // FVG_BARS_MQH
