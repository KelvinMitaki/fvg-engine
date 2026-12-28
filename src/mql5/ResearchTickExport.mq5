//+------------------------------------------------------------------+
//| ResearchTickExport.mq5 — export MT5 tick history (UTC-server ms) |
//| Writes MQL5/Files/<prefix>_<symbol>.csv with:                    |
//| ts_server_ms,bid,ask,last,volume,flags                          |
//+------------------------------------------------------------------+
#property copyright "FVG Engine"
#property version   "1.00"
#property script_show_inputs

#include "fvg/Utils.mqh"

input string InpSymbols  = "EURUSD,GBPUSD";
input string InpFromDate = "2026.10.05";
input string InpToDate   = "2026.10.17"; // exclusive
input string InpPrefix   = "mt5_ticks";

string TrimStr(const string s)
  {
   string out = s;
   StringTrimLeft(out);
   StringTrimRight(out);
   return out;
  }

void OnStart()
  {
   string syms[];
   int ns = StringSplit(InpSymbols, ',', syms);
   datetime from = StringToTime(InpFromDate);
   datetime to = StringToTime(InpToDate);
   if(from <= 0 || to <= from)
     {
      PrintFormat("ResearchTickExport: invalid range %s .. %s", InpFromDate, InpToDate);
      return;
     }

   for(int si = 0; si < ns; si++)
     {
      string sym = UpperStr(TrimStr(syms[si]));
      if(sym == "") continue;
      if(!SymbolSelect(sym, true))
        {
         PrintFormat("ResearchTickExport: SymbolSelect failed %s err=%d", sym, GetLastError());
         continue;
        }
      string fname = InpPrefix + "_" + sym + ".csv";
      int h = FileOpen(fname, FILE_WRITE | FILE_TXT | FILE_ANSI);
      if(h == INVALID_HANDLE)
        {
         PrintFormat("ResearchTickExport: cannot open %s err=%d", fname, GetLastError());
         continue;
        }
      FileWriteString(h, "ts_server_ms,bid,ask,last,volume,flags\n");

      long total = 0;
      string buf = "";
      for(datetime day = from; day < to; day += 86400)
        {
         long from_ms = (long)day * 1000;
         long to_ms = (long)(day + 86400) * 1000;
         MqlTick ticks[];
         ArraySetAsSeries(ticks, false);
         int n = CopyTicksRange(sym, ticks, COPY_TICKS_ALL, from_ms, to_ms);
         if(n <= 0)
            continue;
         for(int i = 0; i < n; i++)
           {
            if(ticks[i].bid <= 0 || ticks[i].ask <= 0) continue;
            long ms = (long)ticks[i].time * 1000 + (long)(ticks[i].time_msc % 1000);
            buf += (string)ms + "," +
                   DoubleToString(ticks[i].bid, 8) + "," +
                   DoubleToString(ticks[i].ask, 8) + "," +
                   DoubleToString(ticks[i].last, 8) + "," +
                   (string)ticks[i].volume + "," +
                   (string)ticks[i].flags + "\n";
            total++;
            if((total % 4096) == 0)
              {
               FileWriteString(h, buf);
               buf = "";
              }
           }
         if(buf != "")
           {
            FileWriteString(h, buf);
            buf = "";
           }
        }
      FileClose(h);
      PrintFormat("ResearchTickExport: %s ticks=%lld -> %s", sym, total, fname);
     }
   PrintFormat("ResearchTickExport: done");
  }
//+------------------------------------------------------------------+
